"""Configuration and API key management for AI Lab GIMP addons."""

from copy import deepcopy
import json
import os
from pathlib import Path

def resolve_figures_config_dir(home=None):
    """Resolve Figures config dir: FIGURES_CONFIG_DIR -> ~/.config/figures -> legacy ~/.config/ai_gimp_addons."""
    env_dir = (os.environ.get("FIGURES_CONFIG_DIR") or "").strip()
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    base_home = Path(home).expanduser().resolve() if home is not None else Path.home()
    fig_dir = base_home / ".config" / "figures"
    if fig_dir.exists():
        return fig_dir
    return base_home / ".config" / "ai_gimp_addons"


CONFIG_DIR = resolve_figures_config_dir()
CONFIG_PATH = CONFIG_DIR / "config.json"
CACHE_DIR = Path.home() / ".cache" / "ai_gimp_addons"

ENV_KEY_MAP = {
    "gemini": ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
    "openrouter": ("OPENROUTER_API_KEY",),
    "groq": ("GROQ_API_KEY",),
    "anthropic": ("ANTHROPIC_API_KEY",),
    "deepseek": ("DEEPSEEK_API_KEY",),
    "openai_compat": ("OPENAI_API_KEY",),
}

DEFAULT_CONFIG = {
    "provider": "gemini",
    "search_mode": "local",
    "chat_model": "gemini-helium",
    "embedding_model": "gemini-embedding-2",
    "segmentation_method": "image_matte",
    "segmentation_model": "gemini-3.1-flash-image",
    "layer_edit_model": "gemini-nano-banana-3",
    "companion_general_model": "gemma-4-31b-it",
    "companion_escalate_model": "gemini-helium",
    "companion_visual_narrator_model": "gemma-4-31b-it",
    "companion_audio_narrator_model": "gemini-2.5-flash",
    "companion_provider": "gemini",
    "companion_orchestrator_provider": "gemini",
    "companion_orchestrator_model": "gemini-4-neon",
    "companion_thinking_level": "auto",
    "companion_use_decision_router": False,
    "companion_decision_controls_mood": False,
    "companion_autostart_kami": False,
    "companion_autolink_follow_focus": True,
    "companion_autolink_background_apps": ["firefox", "antigravity_tan"],
    "companion_max_tool_steps": 32,
    "companion_auto_continue_turns": 1,
    "companion_use_thread_embeddings": False,
    "companion_vision_optimizer": True,
    "companion_storage_room_dir": "",
    "companion_full_access_mode": False,
    "companion_pack_server_url": "",
    "companion_pack_server_token": "",
    "disabled_companions": [],
    "force_enabled_extensions": [],
    "figures_theme": "default",
    "openai_compat_base_url": "http://127.0.0.1:11434/v1",
    "companion_mode": "auto",
    "companion_port": 18421,
    "comfy_url": "http://127.0.0.1:8188",
    "decision_model": "gemini-decision-2",
    "companion_auto_react": True,
    "companion_sound_enabled": True,
    "companion_allow_walkout": False,
    "companion_watch_interval_s": 60,
    "companion_watch_threshold_pct": 6.0,
    "use_embeddings_for_hybrid": False,
    "api_keys": {
        "gemini": "",
        "openrouter": "",
        "groq": "",
        "anthropic": "",
        "deepseek": "",
        "openai_compat": "",
    },
    "segmentation_presets": {
        "image_matte": [
            "gemini-3.1-flash-image",
            "gemini-3.1-flash-lite-image",
            "gemini-nano-banana-3",
            "gemini-nano-banana-2.1",
        ],
        "polygon": [
            "gemini-helium",
            "gemini-4-hydrogen",
            "gemini-3.5-flash-lite",
            "gemini-3.1-flash-lite",
            "gemma-4-31b-it",
        ],
    },
    "model_presets": {
        "gemini": [
            "gemini-4-neon",
            "gemini-4-carbon",
            "gemini-helium",
            "gemini-4-hydrogen",
            "gemini-3.5-flash-lite",
            "gemini-3.1-flash-lite",
            "gemini-3.8-flash",
            "gemma-4-31b-it",
        ],
        "openrouter": [
            "google/gemma-4-26b-a4b-it:free",
            "google/gemini-3.1-flash-lite",
        ],
        "groq": [
            "llama-3.3-70b-versatile",
            "qwen/qwen3-32b",
        ],
        "anthropic": [
            "claude-opus-4-6",
            "claude-sonnet-4-6",
        ],
        "deepseek": [
            "deepseek-flash",
            "deepseek-v4-pro",
        ],
        "openai_compat": [
            "llama3.2",
            "qwen2.5:14b",
        ],
    },
}


def _deep_merge(base, override):
    merged = deepcopy(base)
    if not isinstance(override, dict):
        return merged
    for key, val in override.items():
        if isinstance(val, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], val)
        else:
            merged[key] = val
    return merged


def load_config(config_path=None):
    """Load config merged with defaults from disk."""
    path = Path(config_path) if config_path else CONFIG_PATH
    if not path.exists():
        return deepcopy(DEFAULT_CONFIG)
    try:
        with path.open("r", encoding="utf-8") as fh:
            raw = json.load(fh)
        return _deep_merge(DEFAULT_CONFIG, raw)
    except (OSError, json.JSONDecodeError):
        return deepcopy(DEFAULT_CONFIG)


def save_config(cfg, config_path=None):
    """Atomically write config to disk with 0600 permissions."""
    path = Path(config_path) if config_path else CONFIG_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".tmp")
    merged = _deep_merge(DEFAULT_CONFIG, cfg)
    with tmp_path.open("w", encoding="utf-8") as fh:
        json.dump(merged, fh, indent=2)
        fh.write("\n")
    try:
        os.chmod(tmp_path, 0o600)
    except OSError:
        pass
    os.replace(tmp_path, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path


def get_api_key(cfg, provider):
    """Return saved API key for provider, falling back to environment variables."""
    if not provider or provider == "local":
        return ""
    saved = ((cfg or {}).get("api_keys") or {}).get(provider, "").strip()
    if saved:
        return saved
    for env_name in ENV_KEY_MAP.get(provider, ()):
        val = os.environ.get(env_name, "").strip()
        if val:
            return val
    return ""


def get_key_source(cfg, provider):
    """Describe where the active API key comes from ('saved', env var name, or '')."""
    if not provider or provider == "local":
        return ""
    saved = ((cfg or {}).get("api_keys") or {}).get(provider, "").strip()
    if saved:
        return "saved"
    for env_name in ENV_KEY_MAP.get(provider, ()):
        if os.environ.get(env_name, "").strip():
            return env_name
    return ""
