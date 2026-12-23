"""Composable voice pipeline: [Text] -> [Phoneme/IPA Layer] -> [Synth Layer] -> [Audio FX Layer]."""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Tuple

_DIGRAPHS: Tuple[Tuple[str, str], ...] = (
    ("tious", "ʃəs"),
    ("tion", "ʃən"),
    ("sion", "ʒən"),
    ("tch", "tʃ"),
    ("dge", "dʒ"),
    ("ch", "tʃ"),
    ("sh", "ʃ"),
    ("th", "θ"),
    ("ng", "ŋ"),
    ("ph", "f"),
    ("qu", "kw"),
    ("ee", "iː"),
    ("ea", "iː"),
    ("oo", "uː"),
    ("ai", "eɪ"),
    ("ay", "eɪ"),
    ("ou", "aʊ"),
    ("ow", "aʊ"),
    ("oi", "ɔɪ"),
    ("oy", "ɔɪ"),
    ("ar", "ɑːr"),
    ("er", "ɜːr"),
    ("ir", "ɜːr"),
    ("ur", "ɜːr"),
)

_SINGLE_MAP: Dict[str, str] = {
    "a": "æ",
    "b": "b",
    "c": "k",
    "d": "d",
    "e": "ɛ",
    "f": "f",
    "g": "ɡ",
    "h": "h",
    "i": "ɪ",
    "j": "dʒ",
    "k": "k",
    "l": "l",
    "m": "m",
    "n": "n",
    "o": "ɒ",
    "p": "p",
    "q": "k",
    "r": "r",
    "s": "s",
    "t": "t",
    "u": "ʌ",
    "v": "v",
    "w": "w",
    "x": "ks",
    "y": "j",
    "z": "z",
}

_VOWEL_CHARS = set("aeiouæɛɪɒʌəɑɔɜː")
_PUNCT_PAUSE = set(".,!?;:—-")


def text_to_ipa(text: str) -> str:
    """Convert English/Latin text to a lightweight rule-based IPA string."""
    src = str(text or "").lower()
    out: List[str] = []
    idx = 0
    n = len(src)
    while idx < n:
        matched = False
        for pat, ipa in _DIGRAPHS:
            if src.startswith(pat, idx):
                out.append(ipa)
                idx += len(pat)
                matched = True
                break
        if matched:
            continue
        ch = src[idx]
        if ch in _SINGLE_MAP:
            out.append(_SINGLE_MAP[ch])
        else:
            out.append(ch)
        idx += 1
    return "".join(out)


def text_to_phoneme_tokens(text: str) -> List[Dict[str, Any]]:
    """Tokenize text through text_to_ipa() into vowel/consonant/pause events."""
    ipa = text_to_ipa(text)
    tokens: List[Dict[str, Any]] = []
    idx = 0
    n = len(ipa)
    while idx < n:
        ch = ipa[idx]
        if ch.isspace() or ch in _PUNCT_PAUSE:
            tokens.append(
                {
                    "ipa": ch,
                    "kind": "pause",
                    "pitch_hint": 0.0,
                    "duration_ms": 110 if ch in _PUNCT_PAUSE else 45,
                }
            )
            idx += 1
            continue
        sym = ch
        if idx + 1 < n and ipa[idx + 1] == "ː":
            sym = ch + "ː"
            idx += 2
        elif idx + 1 < n and ipa[idx : idx + 2] in ("tʃ", "dʒ", "eɪ", "aʊ", "ɔɪ"):
            sym = ipa[idx : idx + 2]
            idx += 2
        else:
            idx += 1
        is_vowel = any(c in _VOWEL_CHARS for c in sym)
        tokens.append(
            {
                "ipa": sym,
                "kind": "vowel" if is_vowel else "consonant",
                "pitch_hint": 1.08 if is_vowel else 0.96,
                "duration_ms": 85 if ("ː" in sym or len(sym) > 1) else (68 if is_vowel else 42),
            }
        )
    return tokens


def _phoneme_none(text: str, _ctx: Dict[str, Any]) -> Dict[str, Any]:
    return {"ipa": "", "tokens": []}


def _phoneme_ipa_basic(text: str, _ctx: Dict[str, Any]) -> Dict[str, Any]:
    return {"ipa": text_to_ipa(text), "tokens": text_to_phoneme_tokens(text)}


def _synth_passthrough(payload: Dict[str, Any], _ctx: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "engine": "passthrough",
        "text": payload.get("text", ""),
        "ipa": payload.get("ipa", ""),
        "token_count": len(payload.get("tokens") or ()),
    }


def _fx_none(synth_output: Any, _ctx: Dict[str, Any]) -> Any:
    return synth_output


PHONEME_LAYERS: Dict[str, Callable[[str, Dict[str, Any]], Dict[str, Any]]] = {
    "none": _phoneme_none,
    "ipa_basic": _phoneme_ipa_basic,
}
SYNTH_LAYERS: Dict[str, Callable[[Dict[str, Any], Dict[str, Any]], Any]] = {
    "passthrough": _synth_passthrough,
}
FX_LAYERS: Dict[str, Callable[[Any, Dict[str, Any]], Any]] = {
    "none": _fx_none,
}


def register_phoneme_layer(layer_id: str, fn: Callable[[str, Dict[str, Any]], Dict[str, Any]]) -> None:
    clean = str(layer_id or "").strip().lower()
    if not clean or not callable(fn):
        raise ValueError("Phoneme layer requires a non-empty layer_id and callable fn.")
    PHONEME_LAYERS[clean] = fn


def register_synth_layer(layer_id: str, fn: Callable[[Dict[str, Any], Dict[str, Any]], Any]) -> None:
    clean = str(layer_id or "").strip().lower()
    if not clean or not callable(fn):
        raise ValueError("Synth layer requires a non-empty layer_id and callable fn.")
    SYNTH_LAYERS[clean] = fn


def register_fx_layer(layer_id: str, fn: Callable[[Any, Dict[str, Any]], Any]) -> None:
    clean = str(layer_id or "").strip().lower()
    if not clean or not callable(fn):
        raise ValueError("FX layer requires a non-empty layer_id and callable fn.")
    FX_LAYERS[clean] = fn


def ensure_builtin_voice_layers() -> Dict[str, List[str]]:
    """Lazily import optional built-in voice layer modules so they register cleanly."""
    for mod_name in ("dandy_voice", "music_snippets"):
        try:
            __import__(f"{__package__}.{mod_name}", fromlist=["*"])
        except Exception:
            pass
    return list_voice_pipeline_layers()


def list_voice_pipeline_layers() -> Dict[str, List[str]]:
    return {
        "phoneme": list(PHONEME_LAYERS.keys()),
        "synth": list(SYNTH_LAYERS.keys()),
        "fx": list(FX_LAYERS.keys()),
    }


def run_voice_pipeline(
    text: str,
    phoneme_layer: str = "ipa_basic",
    synth_layer: str = "passthrough",
    fx_layer: str = "none",
    context: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Execute the composable voice pipeline across phoneme -> synth -> fx layers."""
    ctx = dict(context or {})
    p_id = str(phoneme_layer or "ipa_basic").strip().lower()
    s_id = str(synth_layer or "passthrough").strip().lower()
    f_id = str(fx_layer or "none").strip().lower()

    p_fn = PHONEME_LAYERS.get(p_id, _phoneme_none)
    s_fn = SYNTH_LAYERS.get(s_id, _synth_passthrough)
    f_fn = FX_LAYERS.get(f_id, _fx_none)

    p_res = p_fn(str(text or ""), ctx) or {}
    ipa = str(p_res.get("ipa") or "")
    tokens = list(p_res.get("tokens") or [])
    synth_in = {"text": str(text or ""), "ipa": ipa, "tokens": tokens}
    synth_out = s_fn(synth_in, ctx)
    final_out = f_fn(synth_out, ctx)
    return {
        "text": str(text or ""),
        "ipa": ipa,
        "tokens": tokens,
        "synth_output": final_out,
        "fx_applied": f_id if f_id in FX_LAYERS and f_id != "none" else "",
        "layers": {"phoneme": p_id, "synth": s_id, "fx": f_id},
    }
