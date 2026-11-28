"""Fullscreen black GTK window with hidden cursor and exit handlers."""

from __future__ import annotations

import time
from typing import Callable
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk

_CSS = b"""
window {
    background-color: #000000;
}
label {
    color: #00aa00;
    font-family: monospace;
    font-size: 11pt;
}
"""


class ScreensaverWindow(Gtk.ApplicationWindow):
    """Fullscreen OLED-safe black window that hides the cursor and closes on input."""

    def __init__(
        self,
        app: Gtk.Application,
        content_widget: Gtk.Widget,
        monitor_index: int | None = None,
        wake_on_motion: bool = False,
        on_exit_request: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(application=app, title="wsaver")
        self._wake_on_motion = wake_on_motion
        self._content_widget = content_widget
        self._on_exit_request = on_exit_request
        self._shown_at = time.monotonic()
        self._initial_pointer: tuple[float, float] | None = None

        screen = self.get_screen()
        if screen is not None and monitor_index is not None:
            self.fullscreen_on_monitor(screen, monitor_index)
        else:
            self.fullscreen()

        events = Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.KEY_PRESS_MASK
        if wake_on_motion:
            events |= Gdk.EventMask.POINTER_MOTION_MASK
        self.add_events(events)

        self._apply_css()
        self.add(content_widget)

        self.connect("realize", self._on_realize)
        self.connect("key-press-event", self._on_key_press)
        self.connect("button-press-event", self._on_button_press)
        if wake_on_motion:
            self.connect("motion-notify-event", self._on_motion_notify)

    def _apply_css(self) -> None:
        provider = Gtk.CssProvider()
        provider.load_from_data(_CSS)
        screen = self.get_screen()
        if screen is not None:
            Gtk.StyleContext.add_provider_for_screen(
                screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )

    def _request_exit(self) -> None:
        if self._on_exit_request is not None:
            self._on_exit_request()
        else:
            self.close()

    def _on_realize(self, _widget: Gtk.Widget) -> None:
        display = self.get_display()
        gdk_window = self.get_window()
        if display is None or gdk_window is None:
            return
        cursor = Gdk.Cursor.new_from_name(display, "none")
        if cursor is None:
            cursor = Gdk.Cursor.new_for_display(display, Gdk.CursorType.BLANK_CURSOR)
        gdk_window.set_cursor(cursor)

    def _on_key_press(self, _widget: Gtk.Widget, event: Gdk.EventKey) -> bool:
        if self._wake_on_motion or event.keyval == Gdk.KEY_Escape:
            self._request_exit()
            return True
        handler = getattr(self._content_widget, "handle_key_press", None)
        if callable(handler):
            return bool(handler(event))
        return False

    def _on_button_press(self, _widget: Gtk.Widget, _event: Gdk.EventButton) -> bool:
        self._request_exit()
        return True

    def _on_motion_notify(self, _widget: Gtk.Widget, event: Gdk.EventMotion) -> bool:
        if time.monotonic() - self._shown_at < 0.5:
            return False
        if self._initial_pointer is None:
            self._initial_pointer = (event.x_root, event.y_root)
            return False
        dx = abs(event.x_root - self._initial_pointer[0])
        dy = abs(event.y_root - self._initial_pointer[1])
        if dx > 5 or dy > 5:
            self._request_exit()
            return True
        return False
