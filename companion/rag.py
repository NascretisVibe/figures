"""Scoped per-app RAG retrieval for the multi-app Companion."""

import json
import math
from pathlib import Path
import re

from .profiles import get_profile  # noqa: E402
from .rooms import list_room_notes  # noqa: E402

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "can",
        "do",
        "for",
        "from",
        "how",
        "i",
        "in",
        "into",
        "is",
        "it",
        "me",
        "my",
        "of",
        "on",
        "or",
        "that",
        "the",
        "this",
        "to",
        "what",
        "with",
    }
)
_GIMP_CATALOG_PATH = Path.home() / ".cache" / "ai_gimp_addons" / "catalog.json"
_GIMP_DEPOT_DIR = Path.home() / ".config" / "ai_gimp_addons" / "gimp_depot"
_GIMP_MANIFEST_PATH = _GIMP_DEPOT_DIR / "installed_plugins.json"
_GIMP_METADATA_CACHE_PATH = _GIMP_DEPOT_DIR / "metadata_cache.json"


def tokenize(text, filter_stopwords=True):
    """Lowercase alphanumeric tokenizer with basic stopword filtering and singularization."""
    raw_matches = _TOKEN_RE.findall((text or "").lower())
    tokens = []
    for raw in raw_matches:
        if filter_stopwords and raw in _STOPWORDS:
            continue
        tokens.append(raw)
        if len(raw) > 4 and raw.endswith("ies"):
            tokens.append(raw[:-3] + "y")
        elif len(raw) > 4 and raw.endswith("s") and not raw.endswith("ss"):
            tokens.append(raw[:-1])
    if not tokens and filter_stopwords and raw_matches:
        return tokenize(text, filter_stopwords=False)
    return tokens


def _read_json_dict(path):
    p = Path(path)
    if not p.is_file():
        return {}
    try:
        with p.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _detect_gimp_user_dir():
    gimp_cfg = Path.home() / ".config" / "GIMP"
    if (gimp_cfg / "3.2").is_dir():
        return gimp_cfg / "3.2"
    if gimp_cfg.is_dir():
        candidates = sorted(
            (p for p in gimp_cfg.iterdir() if p.is_dir() and p.name.startswith("3.")),
            key=lambda p: p.name,
        )
        if candidates:
            return candidates[-1]
    return gimp_cfg / "3.2"


def load_catalog(catalog_path=None):
    """Read optional GIMP catalog JSON written by ai_gimp_addons."""
    path = Path(catalog_path) if catalog_path else _GIMP_CATALOG_PATH
    data = _read_json_dict(path)
    if not isinstance(data.get("items"), list):
        return None
    return data


def search_local(query, items, top_k=5):
    """Lightweight BM25 search over catalog item dicts."""
    if not items or not (query or "").strip():
        return []
    docs = []
    for it in items:
        if not isinstance(it, dict):
            continue
        name = it.get("name") or ""
        desc = (it.get("enriched_summary") or it.get("description") or "").strip()
        menu = " ".join(it.get("menu_paths") or [])
        tags = " ".join(it.get("depot_tags") or it.get("tags") or [])
        docs.append({"title": name, "text": f"{menu} {desc} {tags}", "item": it})
    ranked = _bm25_docs(query, docs, top_k=top_k)
    return [{"item": doc["item"]} for doc in ranked]


def scan_installed_addons(
    gimp_user_dir=None,
    manifest_path=None,
    metadata_cache_path=None,
):
    """Read-only scan of GIMP plug-ins/scripts merged with optional GIMP Depot JSON caches."""
    user_dir = Path(gimp_user_dir) if gimp_user_dir else _detect_gimp_user_dir()
    manifest_plugins = _read_json_dict(manifest_path or _GIMP_MANIFEST_PATH).get("plugins") or {}
    metadata_addons = _read_json_dict(metadata_cache_path or _GIMP_METADATA_CACHE_PATH).get("addons") or {}

    addons = []
    for sub, kind in (("plug-ins", "plug-in"), ("scripts", "script")):
        base_dir = user_dir / sub
        if not base_dir.is_dir():
            continue
        for entry in sorted(base_dir.iterdir(), key=lambda p: p.name.lower()):
            if entry.name.startswith(".") or entry.name == "__pycache__":
                continue
            if kind == "script" and not entry.name.lower().endswith(".scm"):
                continue
            if kind == "plug-in" and entry.is_file() and entry.name.lower().endswith(
                (".txt", ".md", ".log", ".json")
            ):
                continue
            addon_id = entry.stem if kind == "script" else entry.name
            manifest_rec = manifest_plugins.get(addon_id) or (
                manifest_plugins.get(entry.name) if kind == "script" else None
            ) or {}
            meta = metadata_addons.get(addon_id) or {}
            origin = manifest_rec.get("origin") or (
                "AI Lab" if addon_id.startswith("ai-lab-") else "User"
            )
            addons.append(
                {
                    "id": addon_id,
                    "name": meta.get("name") or manifest_rec.get("name") or addon_id,
                    "kind": kind,
                    "enabled": True,
                    "origin": origin,
                    "ai_description": meta.get("ai_description") or "",
                    "summary": meta.get("summary") or manifest_rec.get("summary") or "",
                    "tags": meta.get("tags") or manifest_rec.get("tags") or [],
                    "use_cases": meta.get("use_cases") or [],
                    "menu_paths": meta.get("menu_paths") or manifest_rec.get("menu_paths") or [],
                }
            )
    return addons


def _bm25_docs(query, docs, top_k=4):
    if not docs or not (query or "").strip():
        return []
    q_tokens = tokenize(query)
    if not q_tokens:
        return docs[:top_k]

    tokenized = [tokenize(f"{d['title']} {d['text']}") for d in docs]
    df = {}
    for toks in tokenized:
        for t in set(toks):
            df[t] = df.get(t, 0) + 1
    n_docs = len(docs)
    avgdl = sum(len(t) for t in tokenized) / max(1, n_docs)

    scored = []
    for doc, doc_toks in zip(docs, tokenized):
        tf = {}
        for t in doc_toks:
            tf[t] = tf.get(t, 0) + 1
        score = 0.0
        dl = len(doc_toks)
        for qt in q_tokens:
            freq = tf.get(qt, 0)
            if freq > 0:
                idf = math.log(1.0 + (n_docs - df.get(qt, 0) + 0.5) / (df.get(qt, 0) + 0.5))
                denom = freq + 1.5 * (0.25 + 0.75 * dl / max(1.0, avgdl))
                score += idf * (freq * 2.5) / denom
        if score > 0:
            scored.append((score, doc))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    if not scored:
        return docs[: min(top_k, 3)]
    return [pair[1] for pair in scored[:top_k]]


def _match_installed_addon_snippets(
    query,
    top_k=2,
    gimp_user_dir=None,
    manifest_path=None,
    metadata_cache_path=None,
):
    q_tokens = set(tokenize(query or ""))
    if not q_tokens:
        return []
    try:
        addons = scan_installed_addons(
            gimp_user_dir=gimp_user_dir,
            manifest_path=manifest_path,
            metadata_cache_path=metadata_cache_path,
        )
    except Exception:
        return []

    addon_docs = []
    for addon in addons:
        if not addon.get("enabled", True):
            continue
        if addon.get("id") == "ai-lab-smoke-test" and "smoke" not in q_tokens:
            continue
        desc = (addon.get("ai_description") or addon.get("summary") or "").strip()
        if not desc:
            continue
        tags = addon.get("tags") or []
        use_cases = addon.get("use_cases") or []
        search_blob = " ".join(
            [
                addon.get("name") or "",
                addon.get("id") or "",
                desc,
                " ".join(tags),
                " ".join(use_cases),
            ]
        )
        doc_tokens = set(tokenize(search_blob))
        if not (q_tokens & doc_tokens):
            continue
        menu = "; ".join(addon.get("menu_paths") or []) or addon.get("kind", "plug-in")
        tag_str = f" [tags: {', '.join(tags[:4])}]" if tags else ""
        addon_docs.append(
            {
                "title": f"{addon.get('name') or addon['id']} ({addon.get('origin', 'GIMP')})",
                "text": f"{search_blob} {desc}",
                "snippet": (
                    f"[Installed Plug-in · {addon.get('origin', 'GIMP')}] "
                    f"{addon.get('name') or addon['id']} ({menu}): {desc[:140]}{tag_str}"
                ),
            }
        )

    if not addon_docs:
        return []
    ranked = _bm25_docs(query, addon_docs, top_k=top_k)
    return [doc["snippet"] for doc in ranked]


def _match_room_note_snippets(app_id, query, top_k=2, rooms_dir=None):
    q_tokens = set(tokenize(query or ""))
    if not q_tokens:
        return []
    notes = list_room_notes(app_id, rooms_dir=rooms_dir)
    if not notes:
        return []

    filtered = []
    for note in notes:
        note_tokens = set(tokenize(f"{note['title']} {note['text']}"))
        if not (q_tokens & note_tokens):
            continue
        compact = " ".join(note["text"].split())
        filtered.append(
            {
                "title": note["title"],
                "text": note["text"],
                "snippet": f"[Room Note · {note['title']}] {compact[:220]}",
            }
        )
    if not filtered:
        return []
    ranked = _bm25_docs(query, filtered, top_k=top_k)
    return [doc["snippet"] for doc in ranked]


def _match_pack_rag_snippets(profile, query, top_k=2):
    pack_dir = profile.get("pack_dir")
    if not pack_dir:
        return []
    rag_dir = Path(pack_dir) / "rag_docs"
    if not rag_dir.is_dir():
        return []
    q_tokens = set(tokenize(query or ""))
    if not q_tokens:
        return []
    candidates = []
    for p in sorted(rag_dir.glob("*.md"), key=lambda x: x.name.lower())[:20]:
        try:
            body = p.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue
        if not body:
            continue
        title = p.stem.replace("_", " ").title()
        if not (q_tokens & set(tokenize(f"{title} {body}"))):
            continue
        compact = " ".join(body.split())[:220]
        candidates.append({"title": title, "text": body[:1600], "snippet": f"[Pack RAG · {title}] {compact}"})
    if not candidates:
        return []
    ranked = _bm25_docs(query, candidates, top_k=top_k)
    return [doc["snippet"] for doc in ranked]


def _build_antigravity_plugins_snippet(plugins_dir=None):
    """Read-only directory scan listing installed Antigravity plugin folder names."""
    pdir = Path(plugins_dir) if plugins_dir is not None else (Path.home() / ".gemini" / "config" / "plugins")
    if not pdir.is_dir():
        return None
    names = sorted(
        entry.name
        for entry in pdir.iterdir()
        if entry.is_dir() and not entry.name.startswith(".")
    )
    if not names:
        return None
    return f"[Installed Antigravity Plugins ({len(names)})] {', '.join(names[:30])}"


def _match_architecture_docs_snippets(query, top_k=2, docs_dir=None):
    """Search docs/ARCHITECTURE_MAP.md and docs/COMPANION_MAKER_GUIDE.md by '## ' section."""
    base = Path(docs_dir) if docs_dir is not None else (Path(__file__).resolve().parents[1] / "docs")
    if not base.is_dir():
        return []
    q_tokens = set(tokenize(query or ""))
    if not q_tokens:
        return []
    candidates = []
    for fname in ("ARCHITECTURE_MAP.md", "COMPANION_MAKER_GUIDE.md"):
        doc_path = base / fname
        if not doc_path.is_file():
            continue
        try:
            raw = doc_path.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue
        if not raw:
            continue
        sections = re.split(r"(?m)^##\s+", raw)
        for idx, sec in enumerate(sections):
            sec_clean = sec.strip()
            if not sec_clean:
                continue
            lines = sec_clean.splitlines()
            heading = lines[0].strip() if idx > 0 else doc_path.stem
            body = " ".join(lines[1:] if idx > 0 else lines).strip()
            blob = f"{heading} {body}"
            if not (q_tokens & set(tokenize(blob))):
                continue
            candidates.append(
                {
                    "title": f"{fname} · {heading}",
                    "text": blob[:1600],
                    "snippet": f"[Arch Doc · {fname} · {heading}] {blob[:240]}",
                }
            )
    if not candidates:
        return []
    ranked = _bm25_docs(query, candidates, top_k=top_k)
    return [doc["snippet"] for doc in ranked]


def retrieve_scoped_context(
    app_id,
    query,
    top_k=6,
    catalog_path=None,
    gimp_user_dir=None,
    manifest_path=None,
    metadata_cache_path=None,
    rooms_dir=None,
    antigravity_plugins_dir=None,
    docs_dir=None,
):
    """Retrieve context strictly scoped to app_id (zero cross-app bleed)."""
    profile = get_profile(app_id)
    snippets = []

    docs = profile.get("builtin_docs") or []
    matched_docs = _bm25_docs(query, docs, top_k=min(4, top_k))
    for doc in matched_docs:
        snippets.append(f"[{profile['display_name']}] {doc['title']}: {doc['text']}")

    note_snippets = _match_room_note_snippets(
        profile["app_id"],
        query,
        top_k=min(2, max(1, top_k)),
        rooms_dir=rooms_dir,
    )
    if note_snippets:
        if len(snippets) + len(note_snippets) > top_k:
            keep_builtins = max(1, top_k - len(note_snippets))
            snippets = snippets[:keep_builtins]
        snippets.extend(note_snippets)

    pack_rag = _match_pack_rag_snippets(profile, query, top_k=min(2, max(1, top_k)))
    if pack_rag:
        if len(snippets) + len(pack_rag) > top_k:
            snippets = snippets[: max(1, top_k - len(pack_rag))]
        snippets.extend(pack_rag)

    if profile["app_id"] == "pepako_puppet":
        arch_snippets = _match_architecture_docs_snippets(
            query, top_k=min(2, max(1, top_k)), docs_dir=docs_dir
        )
        if arch_snippets:
            if len(snippets) + len(arch_snippets) > top_k:
                snippets = snippets[: max(1, top_k - len(arch_snippets))]
            snippets.extend(arch_snippets)

    if profile["app_id"] == "antigravity_tan":
        ag_plugins = _build_antigravity_plugins_snippet(plugins_dir=antigravity_plugins_dir)
        if ag_plugins:
            if len(snippets) >= top_k:
                snippets = snippets[: max(1, top_k - 1)]
            snippets.append(ag_plugins)

    if profile["app_id"] == "gimp":
        addon_snippets = _match_installed_addon_snippets(
            query,
            top_k=min(2, max(1, top_k)),
            gimp_user_dir=gimp_user_dir,
            manifest_path=manifest_path,
            metadata_cache_path=metadata_cache_path,
        )
        if addon_snippets and len(snippets) + len(addon_snippets) > top_k:
            # Trim excess lower-ranked builtin snippets so installed plugin matches fit.
            keep_prior = max(1, top_k - len(addon_snippets))
            snippets = snippets[:keep_prior]
        snippets.extend(addon_snippets)

    if profile["app_id"] == "gimp" and len(snippets) < top_k:
        cat = load_catalog(catalog_path=catalog_path)
        if cat and cat.get("items"):
            remaining = max(1, top_k - len(snippets))
            hits = search_local(query, cat["items"], top_k=remaining)
            for hit in hits:
                it = hit["item"]
                menu = "; ".join(it.get("menu_paths") or []) or it["kind"].upper()
                desc = (it.get("enriched_summary") or it.get("description") or "").strip()
                snippets.append(
                    f"[GIMP Tool] {it['name']} ({menu}): {desc[:120]}"
                )

    return snippets[:top_k]
