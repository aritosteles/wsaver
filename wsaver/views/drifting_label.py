"""Drifting text label view to prevent OLED burn-in."""

import random
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GLib


class DriftingLabelView(Gtk.Fixed):
    """A fullscreen container that gently drifts a status label every few seconds."""

    DEFAULT_TEXT = "wsaver active — Press ESC or click anywhere to exit"

    def __init__(self, text: str = DEFAULT_TEXT, drift_interval_ms: int = 5000) -> None:
        super().__init__()
        self._drift_interval_ms = drift_interval_ms
        self._pos = [100, 100]
        self._initial_timer_id: int | None = None
        self._drift_timer_id: int | None = None

        self._label = Gtk.Label(label=text)
        self.put(self._label, self._pos[0], self._pos[1])

        self.connect("map", self._on_map)
        self.connect("unmap", self._on_unmap)

    def _on_map(self, _widget: Gtk.Widget) -> None:
        if self._initial_timer_id is None:
            self._initial_timer_id = GLib.timeout_add(100, self._place_initial)
        if self._drift_timer_id is None:
            self._drift_timer_id = GLib.timeout_add(
                self._drift_interval_ms, self._move_label
            )

    def _on_unmap(self, _widget: Gtk.Widget) -> None:
        if self._initial_timer_id is not None:
            GLib.source_remove(self._initial_timer_id)
            self._initial_timer_id = None
        if self._drift_timer_id is not None:
            GLib.source_remove(self._drift_timer_id)
            self._drift_timer_id = None

    def _place_initial(self) -> bool:
        sw = self.get_allocated_width()
        sh = self.get_allocated_height()
        if sw <= 1 or sh <= 1:
            return True  # allocation not ready yet; retry next tick

        lw = self._label.get_allocated_width()
        lh = self._label.get_allocated_height()
        self._pos[0] = max(0, (sw - lw) // 2)
        self._pos[1] = max(0, sh - lh - 70)
        self.move(self._label, self._pos[0], self._pos[1])
        self._initial_timer_id = None
        return False

    def _move_label(self) -> bool:
        sw = self.get_allocated_width()
        sh = self.get_allocated_height()
        if sw <= 1 or sh <= 1:
            return True

        lw = self._label.get_allocated_width()
        lh = self._label.get_allocated_height()
        margin = 40
        dx = random.randint(-25, 25)
        dy = random.randint(-25, 25)

        max_x = max(margin, sw - lw - margin)
        max_y = max(margin, sh - lh - margin)
        self._pos[0] = max(margin, min(max_x, self._pos[0] + dx))
        self._pos[1] = max(margin, min(max_y, self._pos[1] + dy))
        self.move(self._label, self._pos[0], self._pos[1])
        return True
