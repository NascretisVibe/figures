"""Modular GTK3 UI components extracted from companion.app for cleaner core updates."""

from .dialogs import (
    open_asset_finder_dialog,
    open_audacity_finder_dialog,
    open_commissions_dialog,
    open_decor_dialog,
    open_fx_motion_opts_dialog,
    open_jdownloader_dialog,
    open_kami_hub_dialog,
    open_kdenlive_effects_dialog,
    open_room_hub_dialog,
    open_theme_creator_dialog,
)
from .game_night_dialog import open_game_night_dialog
from .mascot_menu import QUICK_LOOK_PRESETS, build_mascot_context_menu
from .peer_hub_dialog import open_peer_hub_dialog
from .schema_widgets import build_schema_grid
from .studio_dialog import open_companion_studio_dialog

__all__ = [
    "QUICK_LOOK_PRESETS",
    "build_mascot_context_menu",
    "build_schema_grid",
    "open_asset_finder_dialog",
    "open_audacity_finder_dialog",
    "open_commissions_dialog",
    "open_companion_studio_dialog",
    "open_decor_dialog",
    "open_fx_motion_opts_dialog",
    "open_game_night_dialog",
    "open_jdownloader_dialog",
    "open_kami_hub_dialog",
    "open_kdenlive_effects_dialog",
    "open_peer_hub_dialog",
    "open_room_hub_dialog",
    "open_theme_creator_dialog",
]
