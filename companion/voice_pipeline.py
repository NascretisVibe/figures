"""Composable voice pipeline: [Text] -> [Phoneme/IPA Layer] -> [Synth Layer] -> [Audio FX Layer]."""

from __future__ import annotations

import re
import shutil
import subprocess
from typing import Any, Dict, List, Optional, Tuple

_ESPEAK_CACHE: Dict[str, str] = {}
_WORD_OR_OTHER_RE = re.compile(r"[A-Za-z']+|[^A-Za-z']+")

# Compact built-in English IPA pronunciation dictionary (irregulars + common + desktop/creative terms).
_IPA_DICT: Dict[str, str] = {
    "a": "ə", "about": "əbaʊt", "action": "ækʃən", "add": "æd", "after": "ɑːftər",
    "again": "əɡɛn", "all": "ɔːl", "also": "ɔːlsoʊ", "always": "ɔːlweɪz", "am": "æm",
    "an": "æn", "and": "ænd", "animation": "ænɪmeɪʃən", "another": "ənʌðər", "any": "ɛni",
    "app": "æp", "are": "ɑːr", "around": "əraʊnd", "art": "ɑːrt", "as": "æz",
    "ask": "æsk", "at": "æt", "audio": "ɔːdioʊ", "auto": "ɔːtoʊ", "away": "əweɪ",
    "back": "bæk", "bad": "bæd", "base": "beɪs", "be": "biː", "beat": "biːt",
    "because": "bɪkɒz", "been": "bɪn", "before": "bɪfɔːr", "best": "bɛst", "better": "bɛtər",
    "big": "bɪɡ", "blender": "blɛndər", "blend": "blɛnd", "blue": "bluː", "both": "boʊθ",
    "bridge": "brɪdʒ", "bright": "braɪt", "brush": "brʌʃ", "build": "bɪld", "busy": "bɪzi",
    "but": "bʌt", "by": "baɪ", "byte": "baɪt", "cache": "kæʃ", "call": "kɔːl",
    "can": "kæn", "canvas": "kænvəs", "care": "kɛər", "change": "tʃeɪndʒ", "chat": "tʃæt",
    "check": "tʃɛk", "choose": "tʃuːz", "clean": "kliːn", "click": "klɪk", "clip": "klɪp",
    "close": "kloʊz", "code": "koʊd", "color": "kʌlər", "colour": "kʌlər", "come": "kʌm",
    "companion": "kəmpænjən", "cool": "kuːl", "copy": "kɒpi", "core": "kɔːr", "could": "kʊd",
    "create": "krieɪt", "curve": "kɜːrv", "custom": "kʌstəm", "cut": "kʌt", "dark": "dɑːrk",
    "data": "deɪtə", "day": "deɪ", "debug": "diːbʌɡ", "default": "dɪfɔːlt", "desk": "dɛsk",
    "did": "dɪd", "do": "duː", "does": "dʌz", "done": "dʌn", "dont": "doʊnt",
    "down": "daʊn", "draw": "drɔː", "drive": "draɪv", "each": "iːtʃ", "easy": "iːzi",
    "edit": "ɛdɪt", "eight": "eɪt", "else": "ɛls", "engine": "ɛndʒɪn", "enough": "ɪnʌf",
    "error": "ɛrər", "even": "iːvən", "every": "ɛvri", "export": "ɛkspɔːrt", "eye": "aɪ",
    "eyes": "aɪz", "face": "feɪs", "fast": "fæst", "feel": "fiːl", "few": "fjuː",
    "figure": "fɪɡjər", "figures": "fɪɡjərz", "file": "faɪl", "filter": "fɪltər", "find": "faɪnd",
    "fine": "faɪn", "firefox": "faɪərfɒks", "first": "fɜːrst", "fix": "fɪks", "focus": "foʊkəs",
    "folder": "foʊldər", "font": "fɒnt", "for": "fɔːr", "frame": "freɪm", "free": "friː",
    "friend": "frɛnd", "from": "frɒm", "full": "fʊl", "fun": "fʌn", "game": "ɡeɪm",
    "get": "ɡɛt", "gimp": "ɡɪmp", "give": "ɡɪv", "glow": "ɡloʊ", "gnome": "noʊm",
    "go": "ɡoʊ", "godot": "ɡədoʊ", "good": "ɡʊd", "got": "ɡɒt", "great": "ɡreɪt",
    "green": "ɡriːn", "group": "ɡruːp", "guide": "ɡaɪd", "had": "hæd", "hand": "hænd",
    "happy": "hæpi", "hard": "hɑːrd", "has": "hæz", "have": "hæv", "he": "hiː",
    "hello": "həloʊ", "help": "hɛlp", "her": "hɜːr", "here": "hɪər", "hey": "heɪ",
    "hi": "haɪ", "high": "haɪ", "history": "hɪstəri", "home": "hoʊm", "hope": "hoʊp",
    "hour": "aʊər", "how": "haʊ", "i": "aɪ", "idea": "aɪdiːə", "idle": "aɪdəl",
    "if": "ɪf", "image": "ɪmɪdʒ", "import": "ɪmpɔːrt", "in": "ɪn", "inkscape": "ɪŋkskeɪp",
    "into": "ɪntuː", "is": "ɪz", "it": "ɪt", "its": "ɪts", "jazz": "dʒæz",
    "just": "dʒʌst", "kami": "kɑːmi", "keep": "kiːp", "key": "kiː", "kiki": "kiːki",
    "kind": "kaɪnd", "kit": "kɪt", "knife": "naɪf", "knight": "naɪt", "know": "noʊ",
    "kori": "kɔːri", "krita": "kriːtə", "late": "leɪt", "laugh": "læf", "layer": "leɪər",
    "layers": "leɪərz", "learn": "lɜːrn", "left": "lɛft", "let": "lɛt", "life": "laɪf",
    "light": "laɪt", "like": "laɪk", "line": "laɪn", "link": "lɪŋk", "linux": "lɪnəks",
    "list": "lɪst", "little": "lɪtəl", "live": "lɪv", "load": "loʊd", "local": "loʊkəl",
    "long": "lɒŋ", "look": "lʊk", "loop": "luːp", "loud": "laʊd", "love": "lʌv",
    "low": "loʊ", "made": "meɪd", "make": "meɪk", "many": "mɛni", "mask": "mæsk",
    "may": "meɪ", "me": "miː", "menu": "mɛnjuː", "mode": "moʊd", "model": "mɒdəl",
    "mood": "muːd", "more": "mɔːr", "most": "moʊst", "mouse": "maʊs", "move": "muːv",
    "much": "mʌtʃ", "music": "mjuːzɪk", "my": "maɪ", "name": "neɪm", "need": "niːd",
    "never": "nɛvər", "new": "njuː", "next": "nɛkst", "nice": "naɪs", "night": "naɪt",
    "no": "noʊ", "node": "noʊd", "noise": "nɔɪz", "none": "nʌn", "not": "nɒt",
    "note": "noʊt", "now": "naʊ", "of": "ɒv", "off": "ɔːf", "oh": "oʊ",
    "ok": "oʊkeɪ", "okay": "oʊkeɪ", "old": "oʊld", "on": "ɒn", "once": "wʌns",
    "one": "wʌn", "only": "oʊnli", "open": "oʊpən", "or": "ɔːr", "oscilloscope": "ɒsɪləskoʊp",
    "other": "ʌðər", "our": "aʊər", "out": "aʊt", "over": "oʊvər", "own": "oʊn",
    "pack": "pæk", "page": "peɪdʒ", "paint": "peɪnt", "paper": "peɪpər", "part": "pɑːrt",
    "path": "pæθ", "people": "piːpəl", "phase": "feɪz", "phone": "foʊn", "phoneme": "foʊniːm",
    "pitch": "pɪtʃ", "pixel": "pɪksəl", "play": "pleɪ", "please": "pliːz", "plugin": "plʌɡɪn",
    "point": "pɔɪnt", "pose": "poʊz", "preset": "priːsɛt", "pretty": "prɪti", "profile": "proʊfaɪl",
    "project": "prɒdʒɛkt", "psychology": "saɪkɒlədʒi", "puppet": "pʌpɪt", "push": "pʊʃ",
    "put": "pʊt", "quick": "kwɪk", "quiet": "kwaɪət", "range": "reɪndʒ", "read": "riːd",
    "ready": "rɛdi", "real": "riːəl", "record": "rɪkɔːrd", "red": "rɛd", "render": "rɛndər",
    "right": "raɪt", "room": "ruːm", "rough": "rʌf", "run": "rʌn", "safe": "seɪf",
    "said": "sɛd", "same": "seɪm", "save": "seɪv", "say": "seɪ", "says": "sɛz",
    "scale": "skeɪl", "scene": "siːn", "scope": "skoʊp", "screen": "skriːn", "search": "sɜːrtʃ",
    "see": "siː", "seem": "siːm", "set": "sɛt", "shader": "ʃeɪdər", "shadow": "ʃædoʊ",
    "shape": "ʃeɪp", "she": "ʃiː", "should": "ʃʊd", "show": "ʃoʊ", "side": "saɪd",
    "signal": "sɪɡnəl", "sleep": "sliːp", "slow": "sloʊ", "small": "smɔːl", "smooth": "smuːð",
    "so": "soʊ", "soft": "sɒft", "some": "sʌm", "something": "sʌmθɪŋ", "soon": "suːn",
    "sound": "saʊnd", "source": "sɔːrs", "space": "speɪs", "speak": "spiːk", "speed": "spiːd",
    "sphere": "sfɪər", "sprite": "spraɪt", "stage": "steɪdʒ", "start": "stɑːrt", "state": "steɪt",
    "step": "stɛp", "still": "stɪl", "stop": "stɒp", "style": "staɪl", "such": "sʌtʃ",
    "sudo": "suːduː", "sure": "ʃʊər", "switch": "swɪtʃ", "sync": "sɪŋk", "synth": "sɪnθ",
    "system": "sɪstəm", "tab": "tæb", "take": "teɪk", "talk": "tɔːk", "tell": "tɛl",
    "test": "tɛst", "text": "tɛkst", "than": "ðæn", "thanks": "θæŋks", "that": "ðæt",
    "the": "ðə", "their": "ðɛər", "them": "ðɛm", "theme": "θiːm", "then": "ðɛn",
    "there": "ðɛər", "these": "ðiːz", "they": "ðeɪ", "thing": "θɪŋ", "think": "θɪŋk",
    "this": "ðɪs", "those": "ðoʊz", "though": "ðoʊ", "thought": "θɔːt", "three": "θriː",
    "through": "θruː", "time": "taɪm", "to": "tuː", "today": "tədeɪ", "tone": "toʊn",
    "too": "tuː", "tool": "tuːl", "track": "træk", "try": "traɪ", "tune": "tuːn",
    "turn": "tɜːrn", "two": "tuː", "type": "taɪp", "undo": "ʌnduː", "up": "ʌp",
    "update": "ʌpdeɪt", "us": "ʌs", "use": "juːz", "user": "juːzər", "very": "vɛri",
    "video": "vɪdioʊ", "view": "vjuː", "voice": "vɔɪs", "wait": "weɪt", "want": "wɒnt",
    "warm": "wɔːrm", "was": "wɒz", "watch": "wɒtʃ", "wave": "weɪv", "way": "weɪ",
    "we": "wiː", "weird": "wɪərd", "well": "wɛl", "were": "wɜːr", "what": "wɒt",
    "when": "wɛn", "where": "wɛər", "which": "wɪtʃ", "while": "waɪl", "white": "waɪt",
    "who": "huː", "why": "waɪ", "will": "wɪl", "window": "wɪndoʊ", "with": "wɪð",
    "word": "wɜːrd", "work": "wɜːrk", "world": "wɜːrld", "would": "wʊd", "write": "raɪt",
    "wrong": "rɒŋ", "yeah": "jæ", "yes": "jɛs", "yet": "jɛt", "you": "juː",
    "your": "jɔːr", "zoom": "zuːm",
}

_SILENT_E_MAP: Dict[str, str] = {
    "a": "eɪ",
    "e": "iː",
    "i": "aɪ",
    "o": "oʊ",
    "u": "juː",
}
_IPA_MULTI_TOKENS: Tuple[str, ...] = (
    "tʃ", "dʒ", "eɪ", "aɪ", "aʊ", "ɔɪ", "oʊ", "iː", "uː", "ɑː", "ɔː", "ɜː", "ɪə", "ɛə", "ʊə",
)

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

_VOWEL_CHARS = set("aeiouæɛɪɒʌəɑɔɜʊː")
_PUNCT_PAUSE = set(".,!?;:—-")


def get_ipa_backend_name() -> str:
    """Return active IPA backend identifier ('espeak-ng' when installed, else 'builtin-dict')."""
    return "espeak-ng" if shutil.which("espeak-ng") else "builtin-dict"


def _word_to_ipa_rules(word: str) -> str:
    low = word.lower().strip("'")
    if not low:
        return ""
    if low in _IPA_DICT:
        return _IPA_DICT[low]

    # Simple suffix stripping fallback when root exists in dictionary
    if low.endswith("ing") and len(low) > 4:
        stem = low[:-3]
        if stem in _IPA_DICT:
            return _IPA_DICT[stem] + "ɪŋ"
        if (stem + "e") in _IPA_DICT:
            return _IPA_DICT[stem + "e"] + "ɪŋ"
    if low.endswith("s") and len(low) > 3 and low[:-1] in _IPA_DICT:
        return _IPA_DICT[low[:-1]] + "z"

    # Silent-prefix & suffix pre-normalization
    w = low
    if w.startswith(("kn", "gn", "pn")):
        w = w[1:]
    elif w.startswith(("wr", "ps")):
        w = w[1:]
    w = w.replace("ough", "oʊ").replace("igh", "aɪ").replace("wh", "w")
    if w.endswith("ing") and len(w) > 4:
        w = w[:-3] + "ɪŋ"

    # Silent trailing -e detection (e.g., make, time, note, cute)
    silent_e_idx = -1
    if (
        len(w) >= 4
        and w.endswith("e")
        and w[-2] not in "aeiouyæɛɪɒʌəɑɔɜʊː"
        and w[-3] in _SILENT_E_MAP
        and (len(w) == 4 or w[-4] not in "aeiou")
    ):
        silent_e_idx = len(w) - 3
        w = w[:-1]

    out: List[str] = []
    idx = 0
    n = len(w)
    while idx < n:
        if idx == silent_e_idx and w[idx] in _SILENT_E_MAP:
            out.append(_SILENT_E_MAP[w[idx]])
            idx += 1
            continue
        matched = False
        for pat, ipa in _DIGRAPHS:
            if w.startswith(pat, idx):
                out.append(ipa)
                idx += len(pat)
                matched = True
                break
        if matched:
            continue
        ch = w[idx]
        nxt = w[idx + 1] if (idx + 1 < n) else ""
        if ch == "c" and nxt in "eiy":
            out.append("s")
        elif ch == "g" and nxt in "eiy" and idx > 0:
            out.append("dʒ")
        elif ch in _SINGLE_MAP:
            out.append(_SINGLE_MAP[ch])
        else:
            out.append(ch)
        idx += 1
    return "".join(out)


def text_to_ipa(text: str, use_espeak: bool = False) -> str:
    """Convert English/Latin text to IPA via built-in dict + G2P rules (or optional espeak-ng)."""
    raw = str(text or "")
    if not raw.strip():
        return ""
    if use_espeak and shutil.which("espeak-ng"):
        key = raw.strip().lower()[:300]
        cached = _ESPEAK_CACHE.get(key)
        if cached is not None:
            return cached
        try:
            proc = subprocess.run(
                ["espeak-ng", "--ipa", "-q", "-v", "en-us", raw[:300]],
                capture_output=True,
                text=True,
                timeout=2.0,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                cleaned = " ".join(ln.strip() for ln in proc.stdout.splitlines() if ln.strip())
                if len(_ESPEAK_CACHE) > 128:
                    _ESPEAK_CACHE.clear()
                _ESPEAK_CACHE[key] = cleaned
                return cleaned
        except (OSError, subprocess.SubprocessError):
            pass

    out: List[str] = []
    for seg in _WORD_OR_OTHER_RE.findall(raw):
        if seg and any(c.isalpha() for c in seg):
            out.append(_word_to_ipa_rules(seg))
        else:
            out.append(seg)
    return "".join(out)


def text_to_phoneme_tokens(text: str, use_espeak: bool = False) -> List[Dict[str, Any]]:
    """Tokenize text through text_to_ipa() into vowel/consonant/pause events."""
    ipa = text_to_ipa(text, use_espeak=use_espeak)
    tokens: List[Dict[str, Any]] = []
    idx = 0
    n = len(ipa)
    while idx < n:
        ch = ipa[idx]
        if ch in "ˈˌ":
            idx += 1
            continue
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
        matched_multi = False
        for mtok in _IPA_MULTI_TOKENS:
            if ipa.startswith(mtok, idx):
                sym = mtok
                idx += len(mtok)
                matched_multi = True
                break
        if not matched_multi:
            if idx + 1 < n and ipa[idx + 1] == "ː":
                sym = ch + "ː"
                idx += 2
            else:
                idx += 1
        is_vowel = any(c in _VOWEL_CHARS for c in sym)
        tokens.append(
            {
                "ipa": sym,
                "kind": "vowel" if is_vowel else "consonant",
                "pitch_hint": 1.08 if is_vowel else 0.96,
                "duration_ms": 88 if ("ː" in sym or len(sym) > 1) else (68 if is_vowel else 42),
            }
        )
    return tokens


_IPA_TO_ANIMALESE: Dict[str, str] = {
    "iː": "ee", "ɪ": "i", "eɪ": "ai", "ɛ": "e", "æ": "a", "ɑː": "a",
    "ɒ": "o", "ɔː": "o", "ɔɪ": "oi", "oʊ": "oo", "uː": "oo", "ʊ": "u",
    "ʌ": "u", "ə": "e", "ɜː": "er", "aɪ": "ai", "aʊ": "au",
    "ɪə": "ea", "ɛə": "ea", "ʊə": "oo",
    "ʃ": "sh", "ʒ": "z", "tʃ": "ch", "dʒ": "j", "θ": "th", "ð": "d",
    "ŋ": "n", "ɡ": "g", "j": "y", "r": "r", "ɹ": "r",
}


def ipa_to_animalese_letters(text: str, use_espeak: bool = False) -> str:
    """Convert text through IPA into phonetic ASCII letters for Animalese/synth engines."""
    parts: List[str] = []
    for tok in text_to_phoneme_tokens(text, use_espeak=use_espeak):
        sym = str(tok.get("ipa") or "")
        if tok.get("kind") == "pause":
            parts.append(sym if sym in _PUNCT_PAUSE else " ")
        elif sym in _IPA_TO_ANIMALESE:
            parts.append(_IPA_TO_ANIMALESE[sym])
        else:
            ascii_part = "".join(c for c in sym.lower() if "a" <= c <= "z")
            if ascii_part:
                parts.append(ascii_part)
    res = "".join(parts)
    return " ".join(res.split()) if res.strip() else str(text or "")


_IPA_VOWEL_TO_JP = {
    "iː": "i", "ɪ": "i", "ɪə": "i",
    "eɪ": "e", "ɛ": "e", "ɛə": "e", "ə": "e", "ɜː": "e",
    "æ": "a", "ɑː": "a", "aɪ": "a", "aʊ": "a", "ʌ": "a",
    "ɒ": "o", "ɔː": "o", "ɔɪ": "o", "oʊ": "o",
    "uː": "u", "ʊ": "u", "ʊə": "u",
}
_IPA_CONS_TO_JP = {
    "k": "k", "ɡ": "g", "s": "s", "z": "z", "ʃ": "sh", "ʒ": "j",
    "t": "t", "d": "d", "tʃ": "ch", "dʒ": "j", "θ": "s", "ð": "d",
    "n": "n", "ŋ": "n", "h": "h", "f": "f", "v": "b", "p": "p", "b": "b",
    "m": "m", "j": "y", "r": "r", "ɹ": "r", "l": "r", "w": "w",
}


def ipa_to_utau_syllables(text: str, use_espeak: bool = False) -> List[Tuple[str, str]]:
    """Convert IPA phoneme tokens into clean Japanese-style CV romaji (syllable, inflection) tuples."""
    raw = str(text or "").strip()
    inf = "question" if raw.endswith("?") else ("exclaim" if raw.endswith("!") else "statement")
    toks = text_to_phoneme_tokens(raw, use_espeak=use_espeak)
    syllables: List[Tuple[str, str]] = []
    pending_c = ""
    for tok in toks:
        kind = tok.get("kind")
        sym = str(tok.get("ipa") or "")
        if kind == "pause":
            if pending_c:
                syllables.append(("n" if pending_c == "n" else f"{pending_c}u", inf))
                pending_c = ""
            if sym in ".!?":
                syllables.append((".", inf))
            elif sym in ",;:":
                syllables.append((",", inf))
            else:
                syllables.append((" ", inf))
            continue
        if kind == "vowel":
            v = _IPA_VOWEL_TO_JP.get(sym, "a")
            if pending_c == "sh" and v == "i":
                syllables.append(("shi", inf))
            elif pending_c == "ch" and v == "i":
                syllables.append(("chi", inf))
            elif pending_c == "t" and v == "u":
                syllables.append(("tsu", inf))
            elif pending_c:
                syllables.append((f"{pending_c}{v}", inf))
            else:
                syllables.append((v, inf))
            pending_c = ""
        else:
            mapped = _IPA_CONS_TO_JP.get(sym, "")
            if pending_c:
                syllables.append(("n" if pending_c == "n" else f"{pending_c}u", inf))
            pending_c = mapped
    if pending_c:
        syllables.append(("n" if pending_c == "n" else f"{pending_c}u", inf))
    return syllables


# (F1 Hz, F2 Hz, F3 Hz, voiced, noise, nasal, dur_scale)
_IPA_SAMUEL_FORMANTS: Dict[str, Tuple[float, float, float, float, float, float, float]] = {
    "iː": (270.0, 2290.0, 3010.0, 1.0, 0.02, 0.05, 1.30),
    "ɪ": (390.0, 1990.0, 2550.0, 1.0, 0.02, 0.06, 0.92),
    "eɪ": (480.0, 2100.0, 2600.0, 1.0, 0.02, 0.06, 1.25),
    "ɛ": (530.0, 1840.0, 2480.0, 1.0, 0.02, 0.06, 0.96),
    "æ": (660.0, 1720.0, 2410.0, 1.0, 0.02, 0.08, 1.10),
    "ɑː": (730.0, 1090.0, 2440.0, 1.0, 0.02, 0.08, 1.30),
    "ɒ": (570.0, 840.0, 2410.0, 1.0, 0.02, 0.08, 1.05),
    "ɔː": (500.0, 810.0, 2420.0, 1.0, 0.02, 0.08, 1.28),
    "ɔɪ": (520.0, 1550.0, 2460.0, 1.0, 0.02, 0.07, 1.30),
    "oʊ": (440.0, 820.0, 2320.0, 1.0, 0.02, 0.08, 1.28),
    "uː": (300.0, 870.0, 2240.0, 1.0, 0.02, 0.06, 1.30),
    "ʊ": (440.0, 1020.0, 2240.0, 1.0, 0.02, 0.06, 0.95),
    "ʌ": (640.0, 1190.0, 2390.0, 1.0, 0.02, 0.08, 0.95),
    "ə": (500.0, 1480.0, 2460.0, 0.95, 0.03, 0.09, 0.80),
    "ɜː": (490.0, 1350.0, 1690.0, 1.0, 0.04, 0.08, 1.25),
    "aɪ": (690.0, 1780.0, 2500.0, 1.0, 0.02, 0.07, 1.35),
    "aʊ": (650.0, 960.0, 2340.0, 1.0, 0.02, 0.07, 1.35),
    "ʃ": (310.0, 2320.0, 3100.0, 0.04, 0.92, 0.0, 0.95),
    "ʒ": (310.0, 2250.0, 2980.0, 0.45, 0.72, 0.0, 0.92),
    "θ": (340.0, 1620.0, 2680.0, 0.04, 0.78, 0.0, 0.85),
    "ð": (340.0, 1580.0, 2620.0, 0.55, 0.45, 0.05, 0.82),
    "tʃ": (300.0, 2100.0, 2900.0, 0.08, 0.85, 0.0, 0.90),
    "dʒ": (300.0, 2000.0, 2820.0, 0.52, 0.52, 0.05, 0.92),
    "ŋ": (270.0, 1300.0, 2300.0, 0.85, 0.02, 0.78, 0.85),
    "m": (260.0, 1050.0, 2200.0, 0.85, 0.02, 0.72, 0.82),
    "n": (280.0, 1650.0, 2500.0, 0.85, 0.03, 0.68, 0.80),
    "l": (360.0, 1200.0, 2450.0, 0.90, 0.04, 0.14, 0.78),
    "r": (420.0, 1300.0, 1680.0, 0.90, 0.06, 0.10, 0.78),
    "w": (300.0, 700.0, 2200.0, 0.95, 0.04, 0.05, 0.75),
    "j": (290.0, 2200.0, 2900.0, 0.95, 0.04, 0.05, 0.75),
    "s": (320.0, 2650.0, 3850.0, 0.04, 0.92, 0.0, 0.88),
    "z": (320.0, 2450.0, 3550.0, 0.45, 0.65, 0.0, 0.85),
    "f": (380.0, 1500.0, 2800.0, 0.04, 0.78, 0.0, 0.82),
    "v": (360.0, 1450.0, 2650.0, 0.55, 0.48, 0.05, 0.80),
    "h": (550.0, 1500.0, 2500.0, 0.10, 0.72, 0.0, 0.70),
    "t": (300.0, 1800.0, 2900.0, 0.10, 0.68, 0.0, 0.62),
    "d": (300.0, 1750.0, 2750.0, 0.55, 0.35, 0.08, 0.65),
    "k": (320.0, 1400.0, 2400.0, 0.12, 0.66, 0.0, 0.65),
    "ɡ": (310.0, 1380.0, 2350.0, 0.58, 0.30, 0.08, 0.68),
    "p": (290.0, 980.0, 2200.0, 0.10, 0.58, 0.0, 0.62),
    "b": (290.0, 980.0, 2200.0, 0.58, 0.28, 0.08, 0.65),
}


def ipa_to_samuel_frames(
    text: str,
    nasal: float = 0.18,
    use_espeak: bool = False,
) -> List[Tuple[float, float, float, float, float, float, float]]:
    """Convert text via IPA into (F1, F2, F3, voiced, noise, nasal, dur_scale) frames for Samuel."""
    frames: List[Tuple[float, float, float, float, float, float, float]] = []
    for tok in text_to_phoneme_tokens(text, use_espeak=use_espeak):
        sym = str(tok.get("ipa") or "")
        if tok.get("kind") == "pause":
            dur = 1.4 if sym in _PUNCT_PAUSE else 0.75
            frames.append((420.0, 1200.0, 2400.0, 0.0, 0.0, 0.0, dur))
        elif sym in _IPA_SAMUEL_FORMANTS:
            frames.append(_IPA_SAMUEL_FORMANTS[sym])
        else:
            frames.append((480.0, 1450.0, 2500.0, 0.72, 0.20, float(nasal), 0.80))
    return frames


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
