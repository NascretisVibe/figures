"""Lightweight real-time 3D mesh loader, compact GLB repacker, and Cairo/PIL renderer.

Pure Python + NumPy + Pillow + Cairo — zero OpenGL/Blender runtime dependencies.
Supports glTF 2.0 binary (.glb) and Wavefront (.obj) meshes for spinning companion
furniture (e.g., Godette 3D plushie) and the interactive ``mesh_3d`` sprite engine.
"""

from __future__ import annotations

from dataclasses import dataclass
import io
import json
import math
from pathlib import Path
import struct
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw


@dataclass
class Mesh3D:
    """Normalized triangle mesh centered at origin with max radius ~1.0 (Y-up)."""

    verts: np.ndarray        # (V, 3) float32
    faces: np.ndarray        # (F, 3) int32
    face_normals: np.ndarray # (F, 3) float32 (unit outward)
    face_rgb: np.ndarray     # (F, 3) float32 in [0.0, 1.0]
    name: str = "mesh"


_COMP_DTYPE = {
    5120: np.int8,
    5121: np.uint8,
    5122: np.int16,
    5123: np.uint16,
    5125: np.uint32,
    5126: np.float32,
}
_TYPE_COMPONENTS = {
    "SCALAR": 1,
    "VEC2": 2,
    "VEC3": 3,
    "VEC4": 4,
    "MAT2": 4,
    "MAT3": 9,
    "MAT4": 16,
}


def _compute_face_normals(verts: np.ndarray, faces: np.ndarray) -> np.ndarray:
    v0 = verts[faces[:, 0]]
    v1 = verts[faces[:, 1]]
    v2 = verts[faces[:, 2]]
    n = np.cross(v1 - v0, v2 - v0)
    lens = np.linalg.norm(n, axis=1, keepdims=True)
    lens = np.where(lens > 1e-8, lens, 1.0)
    return (n / lens).astype(np.float32)


def _normalize_mesh(
    verts: np.ndarray,
    faces: np.ndarray,
    face_rgb: np.ndarray,
    name: str = "mesh",
) -> Mesh3D:
    if len(verts) == 0 or len(faces) == 0:
        return create_demo_prism_mesh()
    v = np.asarray(verts, dtype=np.float32)
    f = np.asarray(faces, dtype=np.int32)
    rgb = np.asarray(face_rgb, dtype=np.float32)
    mn = v.min(axis=0)
    mx = v.max(axis=0)
    center = (mn + mx) * 0.5
    v = v - center
    radii = np.linalg.norm(v, axis=1)
    max_r = float(radii.max()) if len(radii) else 1.0
    if max_r > 1e-6:
        v = v / max_r
    normals = _compute_face_normals(v, f)
    rgb = np.clip(rgb, 0.0, 1.0)
    return Mesh3D(verts=v, faces=f, face_normals=normals, face_rgb=rgb, name=name)


def create_demo_prism_mesh() -> Mesh3D:
    """Create a crisp 16-triangle faceted diamond/crystal mascot fallback (zero assets needed)."""
    top = [0.0, 0.95, 0.0]
    bot = [0.0, -0.95, 0.0]
    ring_hi = []
    ring_lo = []
    n = 4
    for i in range(n):
        ang = (i * math.tau / n) + math.pi * 0.25
        ring_hi.append([math.cos(ang) * 0.68, 0.26, math.sin(ang) * 0.68])
        ang2 = ang + math.pi / n
        ring_lo.append([math.cos(ang2) * 0.56, -0.28, math.sin(ang2) * 0.56])
    verts = np.array([top, bot] + ring_hi + ring_lo, dtype=np.float32)
    faces = []
    colors = []
    pal_top = [(0.34, 0.86, 1.0), (0.45, 0.92, 0.95), (0.28, 0.72, 0.98), (0.58, 0.80, 1.0)]
    pal_mid = [(0.26, 0.64, 0.92), (0.42, 0.78, 0.96), (0.22, 0.55, 0.88), (0.52, 0.70, 0.96)]
    pal_bot = [(0.18, 0.42, 0.76), (0.28, 0.54, 0.84), (0.16, 0.36, 0.70), (0.34, 0.48, 0.82)]
    for i in range(n):
        ni = (i + 1) % n
        hi_a, hi_b = 2 + i, 2 + ni
        lo_a, lo_b = 2 + n + i, 2 + n + ni
        faces.append([0, hi_b, hi_a])
        colors.append(pal_top[i % len(pal_top)])
        faces.append([hi_a, hi_b, lo_a])
        colors.append(pal_mid[i % len(pal_mid)])
        faces.append([hi_b, lo_b, lo_a])
        colors.append(pal_mid[(i + 1) % len(pal_mid)])
        faces.append([1, lo_a, lo_b])
        colors.append(pal_bot[i % len(pal_bot)])
    return _normalize_mesh(
        verts,
        np.array(faces, dtype=np.int32),
        np.array(colors, dtype=np.float32),
        name="demo_prism",
    )


def _quat_to_mat4(q: Sequence[float]) -> np.ndarray:
    x, y, z, w = float(q[0]), float(q[1]), float(q[2]), float(q[3])
    xx, yy, zz = x * x, y * y, z * z
    xy, xz, yz = x * y, x * z, y * z
    wx, wy, wz = w * x, w * y, w * z
    return np.array(
        [
            [1.0 - 2.0 * (yy + zz), 2.0 * (xy - wz), 2.0 * (xz + wy), 0.0],
            [2.0 * (xy + wz), 1.0 - 2.0 * (xx + zz), 2.0 * (yz - wx), 0.0],
            [2.0 * (xz - wy), 2.0 * (yz + wx), 1.0 - 2.0 * (xx + yy), 0.0],
            [0.0, 0.0, 0.0, 1.0],
        ],
        dtype=np.float32,
    )


def _node_local_matrix(node: dict) -> np.ndarray:
    if "matrix" in node:
        return np.array(node["matrix"], dtype=np.float32).reshape(4, 4).T
    mat = np.eye(4, dtype=np.float32)
    t = node.get("translation")
    if t is not None:
        tm = np.eye(4, dtype=np.float32)
        tm[:3, 3] = np.array(t, dtype=np.float32)
        mat = mat @ tm
    r = node.get("rotation")
    if r is not None:
        mat = mat @ _quat_to_mat4(r)
    s = node.get("scale")
    if s is not None:
        sm = np.diag([float(s[0]), float(s[1]), float(s[2]), 1.0]).astype(np.float32)
        mat = mat @ sm
    return mat


def _parse_glb(raw: bytes) -> Tuple[dict, bytes]:
    if len(raw) < 20:
        raise ValueError("GLB file is truncated.")
    magic, version, _length = struct.unpack_from("<4sII", raw, 0)
    if magic != b"glTF" or version != 2:
        raise ValueError("Unsupported GLB header (expected glTF 2.0).")
    offset = 12
    gltf_json: Optional[dict] = None
    bin_chunk = b""
    while offset + 8 <= len(raw):
        chunk_len, chunk_type = struct.unpack_from("<II", raw, offset)
        offset += 8
        chunk_data = raw[offset : offset + chunk_len]
        offset += chunk_len
        if chunk_type == 0x4E4F534A:  # JSON
            gltf_json = json.loads(chunk_data.decode("utf-8"))
        elif chunk_type == 0x004E4942:  # BIN
            bin_chunk = chunk_data
    if gltf_json is None:
        raise ValueError("GLB missing JSON chunk.")
    return gltf_json, bin_chunk


def _read_accessor(gltf: dict, bin_chunk: bytes, acc_idx: int) -> np.ndarray:
    acc = gltf["accessors"][acc_idx]
    bv = gltf["bufferViews"][acc["bufferView"]]
    base_off = int(bv.get("byteOffset", 0)) + int(acc.get("byteOffset", 0))
    dtype = _COMP_DTYPE[int(acc["componentType"])]
    n_comp = _TYPE_COMPONENTS[acc["type"]]
    count = int(acc["count"])
    stride = bv.get("byteStride")
    elem_size = np.dtype(dtype).itemsize * n_comp
    if stride is None or stride == elem_size:
        arr = np.frombuffer(bin_chunk, dtype=dtype, count=count * n_comp, offset=base_off)
        return arr.reshape((count, n_comp)) if n_comp > 1 else arr.copy()
    out = np.empty((count, n_comp), dtype=dtype)
    for i in range(count):
        off = base_off + i * int(stride)
        out[i] = np.frombuffer(bin_chunk, dtype=dtype, count=n_comp, offset=off)
    return out if n_comp > 1 else out.reshape(count)


def _decode_glb_image(gltf: dict, bin_chunk: bytes, image_idx: int) -> Optional[Image.Image]:
    imgs = gltf.get("images") or []
    if not (0 <= image_idx < len(imgs)):
        return None
    img_def = imgs[image_idx]
    bv_idx = img_def.get("bufferView")
    if bv_idx is None:
        return None
    bv = gltf["bufferViews"][bv_idx]
    off = int(bv.get("byteOffset", 0))
    length = int(bv["byteLength"])
    try:
        im = Image.open(io.BytesIO(bin_chunk[off : off + length])).convert("RGB")
        return im
    except Exception:
        return None


def _sample_face_colors(
    uvs: Optional[np.ndarray],
    faces: np.ndarray,
    tex_arr: Optional[np.ndarray],
    factor_rgb: Sequence[float],
) -> np.ndarray:
    base = np.array(factor_rgb[:3], dtype=np.float32)
    if uvs is None or tex_arr is None or tex_arr.size == 0:
        return np.broadcast_to(base, (len(faces), 3)).copy()
    th, tw = tex_arr.shape[:2]
    # Sample centroid UV + slight blend of vertex UVs to keep eyes/stripes crisp
    uv0 = uvs[faces[:, 0]]
    uv1 = uvs[faces[:, 1]]
    uv2 = uvs[faces[:, 2]]
    uv_c = (uv0 + uv1 + uv2) / 3.0
    acc = np.zeros((len(faces), 3), dtype=np.float32)
    for uv_s, w in ((uv_c, 0.55), (uv0, 0.15), (uv1, 0.15), (uv2, 0.15)):
        u = np.mod(uv_s[:, 0], 1.0)
        v = np.mod(uv_s[:, 1], 1.0)
        px = np.clip((u * (tw - 1)).astype(np.int32), 0, tw - 1)
        py = np.clip((v * (th - 1)).astype(np.int32), 0, th - 1)
        acc += (tex_arr[py, px, :3].astype(np.float32) / 255.0) * w
    return np.clip(acc * base, 0.0, 1.0)


def _load_glb(path: Path) -> Mesh3D:
    raw = path.read_bytes()
    gltf, bin_chunk = _parse_glb(raw)

    # Cache decoded baseColor images by image index
    tex_cache: Dict[int, Optional[np.ndarray]] = {}
    mats = gltf.get("materials") or []
    textures = gltf.get("textures") or []

    def get_mat_color_and_tex(mat_idx: Optional[int]) -> Tuple[Tuple[float, float, float], Optional[np.ndarray]]:
        if mat_idx is None or not (0 <= mat_idx < len(mats)):
            return (0.82, 0.84, 0.88), None
        pbr = mats[mat_idx].get("pbrMetallicRoughness") or {}
        bcf = pbr.get("baseColorFactor") or [1.0, 1.0, 1.0, 1.0]
        factor = (float(bcf[0]), float(bcf[1]), float(bcf[2]))
        bct = pbr.get("baseColorTexture")
        if bct is None:
            return factor, None
        t_idx = int(bct.get("index", -1))
        if not (0 <= t_idx < len(textures)):
            return factor, None
        img_idx = textures[t_idx].get("source")
        if img_idx is None:
            return factor, None
        img_idx = int(img_idx)
        if img_idx not in tex_cache:
            im = _decode_glb_image(gltf, bin_chunk, img_idx)
            tex_cache[img_idx] = np.array(im, dtype=np.uint8) if im is not None else None
        return factor, tex_cache[img_idx]

    nodes = gltf.get("nodes") or []
    meshes = gltf.get("meshes") or []
    scenes = gltf.get("scenes") or []
    root_indices: List[int]
    if scenes:
        sc_idx = int(gltf.get("scene", 0))
        root_indices = list(scenes[sc_idx].get("nodes") or [])
    else:
        children_set = {c for nd in nodes for c in (nd.get("children") or [])}
        root_indices = [i for i in range(len(nodes)) if i not in children_set]

    all_verts: List[np.ndarray] = []
    all_faces: List[np.ndarray] = []
    all_rgbs: List[np.ndarray] = []
    vert_offset = 0

    def visit(node_idx: int, parent_mat: np.ndarray) -> None:
        nonlocal vert_offset
        if not (0 <= node_idx < len(nodes)):
            return
        nd = nodes[node_idx]
        world_mat = parent_mat @ _node_local_matrix(nd)
        m_idx = nd.get("mesh")
        if m_idx is not None and 0 <= int(m_idx) < len(meshes):
            mesh_def = meshes[int(m_idx)]
            for prim in mesh_def.get("primitives") or []:
                attrs = prim.get("attributes") or {}
                if "POSITION" not in attrs:
                    continue
                pos = _read_accessor(gltf, bin_chunk, int(attrs["POSITION"])).astype(np.float32)
                if pos.ndim != 2 or pos.shape[1] < 3 or len(pos) == 0:
                    continue
                ones = np.ones((len(pos), 1), dtype=np.float32)
                pos_h = np.concatenate([pos[:, :3], ones], axis=1)
                pos_w = (world_mat @ pos_h.T).T[:, :3]

                if "indices" in prim:
                    idx = _read_accessor(gltf, bin_chunk, int(prim["indices"])).reshape(-1).astype(np.int32)
                else:
                    idx = np.arange(len(pos_w), dtype=np.int32)
                n_tri = len(idx) // 3
                if n_tri <= 0:
                    continue
                faces = idx[: n_tri * 3].reshape((n_tri, 3))

                uvs = None
                if "TEXCOORD_0" in attrs:
                    uvs_raw = _read_accessor(gltf, bin_chunk, int(attrs["TEXCOORD_0"])).astype(np.float32)
                    if uvs_raw.ndim == 2 and uvs_raw.shape[1] >= 2:
                        uvs = uvs_raw[:, :2]
                factor, tex_arr = get_mat_color_and_tex(prim.get("material"))
                rgbs = _sample_face_colors(uvs, faces, tex_arr, factor)

                all_verts.append(pos_w)
                all_faces.append(faces + vert_offset)
                all_rgbs.append(rgbs)
                vert_offset += len(pos_w)

        for c_idx in nd.get("children") or []:
            visit(int(c_idx), world_mat)

    for r_idx in root_indices:
        visit(int(r_idx), np.eye(4, dtype=np.float32))

    if not all_verts or not all_faces:
        return create_demo_prism_mesh()
    return _normalize_mesh(
        np.concatenate(all_verts, axis=0),
        np.concatenate(all_faces, axis=0),
        np.concatenate(all_rgbs, axis=0),
        name=path.stem,
    )


def _load_obj(path: Path) -> Mesh3D:
    verts: List[List[float]] = []
    uvs: List[List[float]] = []
    faces: List[List[int]] = []
    face_uvs: List[List[int]] = []
    for raw_ln in path.read_text(encoding="utf-8", errors="replace").splitlines():
        ln = raw_ln.strip()
        if not ln or ln.startswith("#"):
            continue
        parts = ln.split()
        cmd = parts[0]
        if cmd == "v" and len(parts) >= 4:
            verts.append([float(parts[1]), float(parts[2]), float(parts[3])])
        elif cmd == "vt" and len(parts) >= 3:
            uvs.append([float(parts[1]), 1.0 - float(parts[2])])
        elif cmd == "f" and len(parts) >= 4:
            vi_list: List[int] = []
            vti_list: List[int] = []
            for tok in parts[1:]:
                segs = tok.split("/")
                vi = int(segs[0])
                vi = vi - 1 if vi > 0 else len(verts) + vi
                vi_list.append(vi)
                if len(segs) >= 2 and segs[1]:
                    vti = int(segs[1])
                    vti = vti - 1 if vti > 0 else len(uvs) + vti
                    vti_list.append(vti)
                else:
                    vti_list.append(-1)
            for k in range(1, len(vi_list) - 1):
                faces.append([vi_list[0], vi_list[k], vi_list[k + 1]])
                face_uvs.append([vti_list[0], vti_list[k], vti_list[k + 1]])

    if not verts or not faces:
        return create_demo_prism_mesh()

    v_arr = np.array(verts, dtype=np.float32)
    f_arr = np.array(faces, dtype=np.int32)
    tex_arr = None
    for ext in (".png", ".jpg", ".jpeg"):
        cand = path.with_suffix(ext)
        if cand.is_file():
            try:
                tex_arr = np.array(Image.open(cand).convert("RGB"), dtype=np.uint8)
                break
            except Exception:
                pass
    if tex_arr is not None and uvs and all(i >= 0 for tri in face_uvs for i in tri):
        uv_arr = np.array(uvs, dtype=np.float32)
        fuv_arr = np.array(face_uvs, dtype=np.int32)
        th, tw = tex_arr.shape[:2]
        uv_c = (uv_arr[fuv_arr[:, 0]] + uv_arr[fuv_arr[:, 1]] + uv_arr[fuv_arr[:, 2]]) / 3.0
        px = np.clip((np.mod(uv_c[:, 0], 1.0) * (tw - 1)).astype(np.int32), 0, tw - 1)
        py = np.clip((np.mod(uv_c[:, 1], 1.0) * (th - 1)).astype(np.int32), 0, th - 1)
        rgbs = tex_arr[py, px, :3].astype(np.float32) / 255.0
    else:
        rgbs = np.full((len(f_arr), 3), (0.76, 0.84, 0.96), dtype=np.float32)
    return _normalize_mesh(v_arr, f_arr, rgbs, name=path.stem)


def load_mesh_3d(path: str | Path) -> Mesh3D:
    """Load a normalized ``Mesh3D`` from a ``.glb`` or ``.obj`` file."""
    p = Path(path)
    ext = p.suffix.lower()
    if ext == ".glb":
        return _load_glb(p)
    if ext == ".obj":
        return _load_obj(p)
    raise ValueError(f"Unsupported 3D mesh format: {p.suffix}")


def repack_glb_compact(src_glb: str | Path, dst_glb: str | Path, max_tex_size: int = 256) -> Path:
    """Repack a heavy glTF 2.0 binary (.glb) by dropping unused PBR maps & shrinking baseColor textures."""
    src = Path(src_glb)
    dst = Path(dst_glb)
    gltf, bin_chunk = _parse_glb(src.read_bytes())

    old_bvs = gltf.get("bufferViews") or []
    old_accs = gltf.get("accessors") or []
    old_mats = gltf.get("materials") or []
    old_texs = gltf.get("textures") or []
    old_imgs = gltf.get("images") or []
    old_meshes = gltf.get("meshes") or []

    # Collect geometry bufferViews referenced by mesh primitives
    keep_acc_indices = set()
    for m in old_meshes:
        for prim in m.get("primitives") or []:
            attrs = prim.get("attributes") or {}
            for k in ("POSITION", "TEXCOORD_0"):
                if k in attrs:
                    keep_acc_indices.add(int(attrs[k]))
            if "indices" in prim:
                keep_acc_indices.add(int(prim["indices"]))

    # Collect only baseColorTexture indices from materials
    keep_tex_indices = set()
    for mat in old_mats:
        pbr = mat.get("pbrMetallicRoughness") or {}
        bct = pbr.get("baseColorTexture")
        if isinstance(bct, dict) and "index" in bct:
            keep_tex_indices.add(int(bct["index"]))

    new_buf = bytearray()
    new_bvs: List[dict] = []

    def append_bytes(data: bytes, target: Optional[int] = None, stride: Optional[int] = None) -> int:
        pad = (4 - (len(new_buf) % 4)) % 4
        if pad:
            new_buf.extend(b"\x00" * pad)
        off = len(new_buf)
        new_buf.extend(data)
        bv: dict = {"buffer": 0, "byteOffset": off, "byteLength": len(data)}
        if target is not None:
            bv["target"] = target
        if stride is not None:
            bv["byteStride"] = stride
        idx = len(new_bvs)
        new_bvs.append(bv)
        return idx

    bv_remap: Dict[int, int] = {}
    acc_remap: Dict[int, int] = {}
    new_accs: List[dict] = []
    for old_idx in sorted(keep_acc_indices):
        acc = dict(old_accs[old_idx])
        old_bv_idx = int(acc["bufferView"])
        if old_bv_idx not in bv_remap:
            obv = old_bvs[old_bv_idx]
            start = int(obv.get("byteOffset", 0))
            end = start + int(obv["byteLength"])
            bv_remap[old_bv_idx] = append_bytes(
                bin_chunk[start:end],
                target=obv.get("target"),
                stride=obv.get("byteStride"),
            )
        acc["bufferView"] = bv_remap[old_bv_idx]
        acc_remap[old_idx] = len(new_accs)
        new_accs.append(acc)

    # Rebuild compact images & textures (baseColor only)
    new_imgs: List[dict] = []
    new_texs: List[dict] = []
    img_remap: Dict[int, int] = {}
    tex_remap: Dict[int, int] = {}
    cap = max(32, int(max_tex_size))

    for old_t_idx in sorted(keep_tex_indices):
        if not (0 <= old_t_idx < len(old_texs)):
            continue
        ot = old_texs[old_t_idx]
        old_i_idx = ot.get("source")
        if old_i_idx is None or not (0 <= int(old_i_idx) < len(old_imgs)):
            continue
        old_i_idx = int(old_i_idx)
        if old_i_idx not in img_remap:
            im = _decode_glb_image(gltf, bin_chunk, old_i_idx)
            if im is None:
                continue
            w, h = im.size
            if max(w, h) > cap:
                ratio = cap / float(max(w, h))
                im = im.resize(
                    (max(1, int(round(w * ratio))), max(1, int(round(h * ratio)))),
                    Image.Resampling.LANCZOS,
                )
            bio = io.BytesIO()
            im.save(bio, format="PNG", optimize=True)
            img_bv = append_bytes(bio.getvalue())
            img_remap[old_i_idx] = len(new_imgs)
            new_imgs.append(
                {
                    "bufferView": img_bv,
                    "mimeType": "image/png",
                    "name": old_imgs[old_i_idx].get("name", f"tex_{old_i_idx}"),
                }
            )
        new_tex: dict = {"source": img_remap[old_i_idx]}
        if "sampler" in ot and gltf.get("samplers"):
            new_tex["sampler"] = ot["sampler"]
        tex_remap[old_t_idx] = len(new_texs)
        new_texs.append(new_tex)

    new_mats: List[dict] = []
    for mat in old_mats:
        old_pbr = mat.get("pbrMetallicRoughness") or {}
        new_pbr: dict = {"metallicFactor": float(old_pbr.get("metallicFactor", 0.0))}
        if "baseColorFactor" in old_pbr:
            new_pbr["baseColorFactor"] = old_pbr["baseColorFactor"]
        bct = old_pbr.get("baseColorTexture")
        if isinstance(bct, dict) and int(bct.get("index", -1)) in tex_remap:
            new_pbr["baseColorTexture"] = {"index": tex_remap[int(bct["index"])]}
        nm = {"name": mat.get("name", "mat"), "pbrMetallicRoughness": new_pbr}
        if mat.get("doubleSided"):
            nm["doubleSided"] = True
        new_mats.append(nm)

    new_meshes: List[dict] = []
    for m in old_meshes:
        new_prims: List[dict] = []
        for prim in m.get("primitives") or []:
            old_attrs = prim.get("attributes") or {}
            if "POSITION" not in old_attrs:
                continue
            na = {"POSITION": acc_remap[int(old_attrs["POSITION"])]}
            if "TEXCOORD_0" in old_attrs:
                na["TEXCOORD_0"] = acc_remap[int(old_attrs["TEXCOORD_0"])]
            np_def: dict = {"attributes": na}
            if "indices" in prim:
                np_def["indices"] = acc_remap[int(prim["indices"])]
            if "material" in prim:
                np_def["material"] = prim["material"]
            if "mode" in prim:
                np_def["mode"] = prim["mode"]
            new_prims.append(np_def)
        new_meshes.append({"name": m.get("name", "mesh"), "primitives": new_prims})

    pad_end = (4 - (len(new_buf) % 4)) % 4
    if pad_end:
        new_buf.extend(b"\x00" * pad_end)

    out_gltf: dict = {
        "asset": {"version": "2.0", "generator": "Figures mesh3d compact repacker"},
        "scene": int(gltf.get("scene", 0)),
        "scenes": gltf.get("scenes") or [{"nodes": [0]}],
        "nodes": gltf.get("nodes") or [],
        "meshes": new_meshes,
        "materials": new_mats,
        "accessors": new_accs,
        "bufferViews": new_bvs,
        "buffers": [{"byteLength": len(new_buf)}],
    }
    if new_imgs:
        out_gltf["images"] = new_imgs
    if new_texs:
        out_gltf["textures"] = new_texs
    if gltf.get("samplers"):
        out_gltf["samplers"] = gltf["samplers"]

    json_bytes = json.dumps(out_gltf, separators=(",", ":")).encode("utf-8")
    json_pad = (4 - (len(json_bytes) % 4)) % 4
    if json_pad:
        json_bytes += b" " * json_pad

    total_len = 12 + 8 + len(json_bytes) + 8 + len(new_buf)
    dst.parent.mkdir(parents=True, exist_ok=True)
    with dst.open("wb") as fh:
        fh.write(struct.pack("<4sII", b"glTF", 2, total_len))
        fh.write(struct.pack("<II", len(json_bytes), 0x4E4F534A))
        fh.write(json_bytes)
        fh.write(struct.pack("<II", len(new_buf), 0x004E4942))
        fh.write(new_buf)
    return dst


def _rotation_matrix(yaw: float, pitch: float, roll: float) -> np.ndarray:
    cy, sy = math.cos(yaw), math.sin(yaw)
    cx, sx = math.cos(pitch), math.sin(pitch)
    cz, sz = math.cos(roll), math.sin(roll)
    ry = np.array([[cy, 0.0, sy], [0.0, 1.0, 0.0], [-sy, 0.0, cy]], dtype=np.float32)
    rx = np.array([[1.0, 0.0, 0.0], [0.0, cx, -sx], [0.0, sx, cx]], dtype=np.float32)
    rz = np.array([[cz, -sz, 0.0], [sz, cz, 0.0], [0.0, 0.0, 1.0]], dtype=np.float32)
    return rz @ rx @ ry


def _project_and_shade(
    mesh: Mesh3D,
    cx: float,
    cy: float,
    size: float,
    yaw: float = 0.0,
    pitch: float = 0.18,
    roll: float = 0.0,
    scale_x: float = 1.0,
    scale_y: float = 1.0,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return sorted visible triangles: (tri_xy [K,3,2], shaded_rgb [K,3], order_z)."""
    rot = _rotation_matrix(yaw, pitch, roll)
    rv = mesh.verts @ rot.T
    rn = mesh.face_normals @ rot.T

    # Cull backfaces (keep slight margin so thin double-sided edges don't tear)
    vis = rn[:, 2] > -0.18
    if not np.any(vis):
        vis = np.ones(len(mesh.faces), dtype=bool)
    f_vis = mesh.faces[vis]
    n_vis = rn[vis]
    rgb_vis = mesh.face_rgb[vis]

    cam_z = 2.8
    denom = np.maximum(0.4, cam_z - rv[:, 2])
    persp = (cam_z * 0.48 * float(size)) / denom
    sx = cx + rv[:, 0] * persp * float(scale_x)
    sy = cy - rv[:, 1] * persp * float(scale_y)
    screen_xy = np.stack([sx, sy], axis=1)

    tri_xy = screen_xy[f_vis]  # (K, 3, 2)
    tri_z = rv[f_vis, 2].mean(axis=1)

    # 3-point soft Lambert shading (key warm + cool rim + ambient)
    key_dir = np.array([0.45, 0.55, 0.70], dtype=np.float32)
    key_dir /= np.linalg.norm(key_dir)
    rim_dir = np.array([-0.55, 0.35, -0.75], dtype=np.float32)
    rim_dir /= np.linalg.norm(rim_dir)
    n_abs = np.where(n_vis[:, 2:3] >= 0.0, n_vis, -n_vis)
    diff = np.clip(n_abs @ key_dir, 0.0, 1.0)[:, None]
    rim = np.clip(n_abs @ rim_dir, 0.0, 1.0)[:, None]
    shaded = rgb_vis * (0.48 + 0.56 * diff) + np.array([0.14, 0.22, 0.32], dtype=np.float32) * (0.28 * rim)
    shaded = np.clip(shaded, 0.0, 1.0)

    order = np.argsort(tri_z)  # back-to-front (smaller z first)
    return tri_xy[order], shaded[order], tri_z[order]


def render_mesh_cairo(
    cr,
    mesh: Mesh3D,
    cx: float,
    cy: float,
    size: float,
    yaw: float = 0.0,
    pitch: float = 0.18,
    roll: float = 0.0,
    scale_x: float = 1.0,
    scale_y: float = 1.0,
    wireframe: bool = False,
) -> None:
    """Render a normalized ``Mesh3D`` into a Cairo context using painter's-algorithm shading."""
    tri_xy, shaded_rgb, _z = _project_and_shade(
        mesh, cx, cy, size, yaw=yaw, pitch=pitch, roll=roll, scale_x=scale_x, scale_y=scale_y
    )
    cr.save()
    cr.set_line_width(0.6)
    for tri, col in zip(tri_xy, shaded_rgb):
        x0, y0 = float(tri[0, 0]), float(tri[0, 1])
        x1, y1 = float(tri[1, 0]), float(tri[1, 1])
        x2, y2 = float(tri[2, 0]), float(tri[2, 1])
        r, g, b = float(col[0]), float(col[1]), float(col[2])
        cr.move_to(x0, y0)
        cr.line_to(x1, y1)
        cr.line_to(x2, y2)
        cr.close_path()
        cr.set_source_rgb(r, g, b)
        if wireframe:
            cr.fill_preserve()
            cr.set_source_rgba(r * 0.45, g * 0.45, b * 0.45, 0.65)
            cr.stroke()
        else:
            cr.fill_preserve()
            # Micro-stroke same color hides hairline Cairo antialias seams between adjacent tris
            cr.stroke()
    cr.restore()


def render_mesh_pil(
    mesh: Mesh3D,
    size: int = 256,
    yaw: float = 0.0,
    pitch: float = 0.18,
    roll: float = 0.0,
    wireframe: bool = False,
) -> Image.Image:
    """Headless Pillow preview renderer returning an RGBA image."""
    sz = max(32, int(size))
    img = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    tri_xy, shaded_rgb, _z = _project_and_shade(
        mesh, sz * 0.5, sz * 0.52, sz * 0.92, yaw=yaw, pitch=pitch, roll=roll
    )
    for tri, col in zip(tri_xy, shaded_rgb):
        pts = [
            (float(tri[0, 0]), float(tri[0, 1])),
            (float(tri[1, 0]), float(tri[1, 1])),
            (float(tri[2, 0]), float(tri[2, 1])),
        ]
        rgb = (int(col[0] * 255), int(col[1] * 255), int(col[2] * 255), 255)
        outline = (int(col[0] * 115), int(col[1] * 115), int(col[2] * 115), 200) if wireframe else rgb
        draw.polygon(pts, fill=rgb, outline=outline)
    return img
