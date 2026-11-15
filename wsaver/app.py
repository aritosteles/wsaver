"""GTK Application managing multi-monitor fullscreen windows and D-Bus inhibitors."""

from __future__ import annotations

import argparse
import signal
import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, Gtk, Gio, GLib

from wsaver.idle import IdleMonitorController
from wsaver.views import DesktopLayout, MonitorRect, create_views
from wsaver.window import ScreensaverWindow


def _detect_desktop_layout() -> DesktopLayout:
    """Query Gdk.Display for all connected monitors and compute their combined bounds."""
    display = Gdk.Display.get_default()
    if display is None:
        return DesktopLayout(
            monitors=[MonitorRect(index=0, x=0, y=0, width=1920, height=1080)],
            total_width=1920,
            total_height=1080,
        )

    n = display.get_n_monitors()
    monitors: list[MonitorRect] = []
    min_x = 0
    min_y = 0
    max_x = 0
    max_y = 0

    for i in range(n):
        mon = display.get_monitor(i)
        if mon is None:
            continue
        geom = mon.get_geometry()
        monitors.append(
            MonitorRect(
                index=i,
                x=geom.x,
                y=geom.y,
                width=geom.width,
                height=geom.height,
            )
        )
        if len(monitors) == 1:
            min_x, min_y = geom.x, geom.y
            max_x, max_y = geom.x + geom.width, geom.y + geom.height
        else:
            min_x = min(min_x, geom.x)
            min_y = min(min_y, geom.y)
            max_x = max(max_x, geom.x + geom.width)
            max_y = max(max_y, geom.y + geom.height)

    if not monitors:
        return DesktopLayout(
            monitors=[MonitorRect(index=0, x=0, y=0, width=1920, height=1080)],
            total_width=1920,
            total_height=1080,
        )

    # Normalize offsets relative to top-left (min_x, min_y)
    for m in monitors:
        m.x -= min_x
        m.y -= min_y

    return DesktopLayout(
        monitors=monitors,
        total_width=max(1, max_x - min_x),
        total_height=max(1, max_y - min_y),
    )


class ScreensaverApp(Gtk.Application):
    """Main GTK application that manages fullscreen display and session inhibitors."""

    def __init__(self, args: argparse.Namespace) -> None:
        super().__init__(
            application_id="org.wsaver.app",
            flags=Gio.ApplicationFlags.NON_UNIQUE,
        )
        self._args = args
        self._inhibit_cookie: int = 0
        self._windows: list[ScreensaverWindow] = []
        self._closing_windows: bool = False
        self._idle_controller: IdleMonitorController | None = None
        self._held: bool = False

    @property
    def _is_daemon_mode(self) -> bool:
        return bool(self._args.daemon or self._args.timeout is not None)

    def do_startup(self) -> None:
        Gtk.Application.do_startup(self)
        for sig in (signal.SIGINT, signal.SIGTERM):
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, self._on_unix_signal)

    def do_activate(self) -> None:
        if self._is_daemon_mode:
            if not self._held:
                self.hold()
                self._held = True
                self._idle_controller = IdleMonitorController(
                    on_idle=self.show_screensaver,
                    on_active=self.hide_screensaver,
                    override_timeout_sec=self._args.timeout,
                    respect_inhibitors=self._args.respect_inhibitors,
                )
                self._idle_controller.start()
        else:
            self.show_screensaver()

    def show_screensaver(self) -> None:
        """Open a fullscreen screensaver window on every monitor and inhibit session idle/suspend."""
        if self._windows:
            for win in self._windows:
                win.present()
            return

        layout = _detect_desktop_layout()
        views = create_views(self._args, layout)
        self._closing_windows = False

        for mon, view in zip(layout.monitors, views):
            win = ScreensaverWindow(
                app=self,
                content_widget=view,
                monitor_index=mon.index,
                wake_on_motion=self._is_daemon_mode,
                on_exit_request=self.hide_screensaver,
            )
            win.connect("destroy", self._on_window_destroyed)
            win.show_all()
            self._windows.append(win)

        if self._windows:
            self._inhibit_cookie = self.inhibit(
                self._windows[0],
                Gtk.ApplicationInhibitFlags.IDLE | Gtk.ApplicationInhibitFlags.SUSPEND,
                "wsaver active",
            )

    def hide_screensaver(self) -> None:
        """Close all fullscreen screensaver windows if active."""
        if self._closing_windows or not self._windows:
            return
        self._closing_windows = True
        for win in list(self._windows):
            win.close()

    def _on_window_destroyed(self, widget: Gtk.Widget) -> None:
        if widget in self._windows:
            self._windows.remove(widget)  # type: ignore[arg-type]

        # If one window was closed externally (e.g. compositor shortcut), close the rest too
        if self._windows and not self._closing_windows:
            self.hide_screensaver()
            return

        if not self._windows:
            self._closing_windows = False
            self._release_inhibitor()
            if self._idle_controller is not None:
                self._idle_controller.rearm_idle_watch()

    def _release_inhibitor(self) -> None:
        if self._inhibit_cookie:
            self.uninhibit(self._inhibit_cookie)
            self._inhibit_cookie = 0

    def do_shutdown(self) -> None:
        if self._idle_controller is not None:
            self._idle_controller.stop()
            self._idle_controller = None
        self._release_inhibitor()
        Gtk.Application.do_shutdown(self)

    def _on_unix_signal(self) -> bool:
        self.quit()
        return GLib.SOURCE_REMOVE
