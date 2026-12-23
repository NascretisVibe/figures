"""Lightweight persistent markdown scratchpad memory for the Companion."""

import os
from pathlib import Path

DEFAULT_MEMORY_PATH = Path.home() / ".config" / "ai_gimp_addons" / "companion_memory.md"

STARTER_MEMORY = (
    "# Companion Memory\n"
    "- OS: CachyOS Linux\n"
    "- Learning GIMP, Krita, Inkscape, and Audacity workflows\n"
)


def load_memory(path=None):
    """Load markdown memory scratchpad, returning starter text if missing."""
    mem_path = Path(path) if path else DEFAULT_MEMORY_PATH
    if not mem_path.exists():
        return STARTER_MEMORY
    try:
        text = mem_path.read_text(encoding="utf-8")
        return text if text.strip() else STARTER_MEMORY
    except OSError:
        return STARTER_MEMORY


def save_memory(text, path=None):
    """Atomically write markdown memory scratchpad to disk."""
    mem_path = Path(path) if path else DEFAULT_MEMORY_PATH
    mem_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = mem_path.with_suffix(".tmp")
    content = (text or "").rstrip() + "\n"
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, mem_path)
    return mem_path


def append_memory_note(note, path=None):
    """Append a concise bullet note if not already present (case-insensitive)."""
    clean = " ".join((note or "").split()).lstrip("-* ").strip()
    if not clean:
        return False
    current = load_memory(path=path)
    existing_lines = {
        line.lstrip("-* ").strip().lower()
        for line in current.splitlines()
        if line.strip()
    }
    if clean.lower() in existing_lines:
        return False
    updated = current.rstrip() + f"\n- {clean}\n"
    save_memory(updated, path=path)
    return True
