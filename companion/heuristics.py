"""Cheap local heuristic rules with per-rule cooldowns for unprompted reactions."""

import time


class HeuristicEngine:
    """Evaluate structured app state and emit cooldown-gated alerts."""

    DEFAULT_COOLDOWNS = {
        "hidden_active_layer": 90.0,
        "shadow_normal_mode": 300.0,
        "unsaved_dirty": 600.0,
        "undo_burst": 120.0,
    }

    def __init__(self, clock_fn=None):
        self._clock = clock_fn or time.monotonic
        self._last_fired = {}

    def _can_fire(self, app_id, rule_id, now):
        key = (app_id, rule_id)
        cooldown = self.DEFAULT_COOLDOWNS.get(rule_id, 120.0)
        prev = self._last_fired.get(key)
        if prev is not None and (now - prev) < cooldown:
            return False
        self._last_fired[key] = now
        return True

    def evaluate_state(self, state_dict, now=None):
        """Return list of triggered local alerts for state_dict."""
        if not isinstance(state_dict, dict):
            return []
        ts = self._clock() if now is None else float(now)
        app_id = (state_dict.get("app") or "gimp").strip().lower()
        alerts = []

        layers = state_dict.get("layers") or []
        selected_names = set(state_dict.get("selected_layers") or [])

        active_layers = [
            ly
            for ly in layers
            if isinstance(ly, dict) and ly.get("name") in selected_names
        ]
        if not active_layers and layers and isinstance(layers[0], dict):
            active_layers = [layers[0]]

        # 1. Hidden or near-zero opacity active layer
        for ly in active_layers:
            visible = ly.get("visible", True)
            opacity = float(ly.get("opacity", 100.0))
            if (visible is False or opacity <= 1.0) and self._can_fire(
                app_id, "hidden_active_layer", ts
            ):
                alerts.append(
                    {
                        "rule": "hidden_active_layer",
                        "mood": "alert",
                        "hint": (
                            f"Heads up: active layer '{ly.get('name', 'Layer')}' is hidden "
                            f"or at {opacity:.0f}% opacity—you won't see strokes on it!"
                        ),
                    }
                )
                break

        # 2. Shadow layer left in Normal mode at high opacity
        for ly in active_layers:
            lname = (ly.get("name") or "").lower()
            mode = (ly.get("mode") or "").lower()
            opacity = float(ly.get("opacity", 100.0))
            if (
                ("shadow" in lname or "shade" in lname)
                and mode == "normal"
                and opacity >= 90.0
                and self._can_fire(app_id, "shadow_normal_mode", ts)
            ):
                alerts.append(
                    {
                        "rule": "shadow_normal_mode",
                        "mood": "thinking",
                        "hint": (
                            f"Tip: '{ly.get('name')}' is set to Normal at {opacity:.0f}% opacity. "
                            "Try Multiply at 25-45% opacity so underlying textures show through!"
                        ),
                    }
                )
                break

        # 3. Unsaved dirty canvas reminder
        dirty = bool(state_dict.get("dirty", False))
        unsaved_mins = float(state_dict.get("unsaved_minutes", 0.0))
        event_type = (state_dict.get("event_type") or "").strip().lower()
        if (
            (dirty and unsaved_mins >= 15.0) or event_type == "unsaved_reminder"
        ) and self._can_fire(app_id, "unsaved_dirty", ts):
            doc_name = state_dict.get("image_name") or "your document"
            alerts.append(
                {
                    "rule": "unsaved_dirty",
                    "mood": "alert",
                    "hint": f"Don't forget to save '{doc_name}' (Ctrl+S) before trying something wild!",
                }
            )

        # 4. Undo burst
        undo_count = int(state_dict.get("undo_count", 0) or 0)
        if event_type == "undo_burst" and undo_count >= 5 and self._can_fire(
            app_id, "undo_burst", ts
        ):
            alerts.append(
                {
                    "rule": "undo_burst",
                    "mood": "thinking",
                    "hint": (
                        f"I saw {undo_count} quick undos—want to describe what you're aiming for "
                        "or send a snapshot?"
                    ),
                }
            )

        return alerts
