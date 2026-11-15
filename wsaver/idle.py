"""GNOME Mutter IdleMonitor + Ubuntu Power Settings integration."""

from __future__ import annotations

import sys
import time
from typing import Callable

import gi

from gi.repository import Gio, GLib

SESSION_SCHEMA = "org.gnome.desktop.session"
IDLE_DELAY_KEY = "idle-delay"

IDLE_MONITOR_BUS_NAME = "org.gnome.Mutter.IdleMonitor"
IDLE_MONITOR_OBJECT_PATH = "/org/gnome/Mutter/IdleMonitor/Core"
IDLE_MONITOR_INTERFACE = "org.gnome.Mutter.IdleMonitor"

SESSION_MANAGER_BUS_NAME = "org.gnome.SessionManager"
SESSION_MANAGER_OBJECT_PATH = "/org/gnome/SessionManager"
SESSION_MANAGER_INTERFACE = "org.gnome.SessionManager"
SESSION_INHIBIT_IDLE_FLAG = 8


class IdleMonitorController:
    """Watches user idle time via Mutter D-Bus and syncs with Ubuntu Power Settings."""

    def __init__(
        self,
        on_idle: Callable[[], None],
        on_active: Callable[[], None],
        override_timeout_sec: int | None = None,
        respect_inhibitors: bool = False,
    ) -> None:
        self._on_idle = on_idle
        self._on_active = on_active
        self._override_timeout_sec = override_timeout_sec
        self._respect_inhibitors = respect_inhibitors

        self._idle_proxy: Gio.DBusProxy | None = None
        self._sm_proxy: Gio.DBusProxy | None = None
        self._settings: Gio.Settings | None = None

        self._idle_watch_id: int = 0
        self._active_watch_id: int = 0
        self._activated_at: float = 0.0

    def start(self) -> None:
        """Connect to Mutter IdleMonitor and configure the initial idle watch."""
        self._idle_proxy = Gio.DBusProxy.new_for_bus_sync(
            Gio.BusType.SESSION,
            Gio.DBusProxyFlags.NONE,
            None,
            IDLE_MONITOR_BUS_NAME,
            IDLE_MONITOR_OBJECT_PATH,
            IDLE_MONITOR_INTERFACE,
            None,
        )
        self._idle_proxy.connect("g-signal", self._on_dbus_signal)

        if self._respect_inhibitors:
            self._sm_proxy = Gio.DBusProxy.new_for_bus_sync(
                Gio.BusType.SESSION,
                Gio.DBusProxyFlags.NONE,
                None,
                SESSION_MANAGER_BUS_NAME,
                SESSION_MANAGER_OBJECT_PATH,
                SESSION_MANAGER_INTERFACE,
                None,
            )

        if self._override_timeout_sec is None:
            schema_source = Gio.SettingsSchemaSource.get_default()
            if schema_source and schema_source.lookup(SESSION_SCHEMA, True):
                self._settings = Gio.Settings.new(SESSION_SCHEMA)
                self._settings.connect(
                    f"changed::{IDLE_DELAY_KEY}", self._on_settings_changed
                )

        self.rearm_idle_watch(log_status=True)

    def stop(self) -> None:
        """Remove any registered D-Bus watches."""
        self._clear_idle_watch()
        self._clear_active_watch()

    def _effective_timeout_ms(self) -> int:
        if self._override_timeout_sec is not None:
            return max(1, self._override_timeout_sec) * 1000

        if self._settings is not None:
            idle_delay = self._settings.get_uint(IDLE_DELAY_KEY)
            if idle_delay == 0:
                return 0
            # Fire 2 seconds before GNOME's own screen blanker so wsaver
            # inhibits session idle before GNOME blanks or locks the screen.
            adjusted = max(1, idle_delay - 2) if idle_delay > 3 else idle_delay
            return adjusted * 1000

        # Fallback to 5 minutes if GNOME schema is unavailable
        return 300 * 1000

    def rearm_idle_watch(self, log_status: bool = False) -> None:
        """Register (or replace) the idle watch with the current timeout."""
        self._clear_idle_watch()
        self._clear_active_watch()

        if self._idle_proxy is None:
            return

        timeout_ms = self._effective_timeout_ms()
        if timeout_ms <= 0:
            if log_status:
                print(
                    "wsaver daemon: Ubuntu 'Screen Blank' is set to Never (0). "
                    "Waiting for setting changes...",
                    file=sys.stderr,
                )
            return

        if log_status:
            source = (
                f"--timeout ({self._override_timeout_sec}s)"
                if self._override_timeout_sec is not None
                else f"Ubuntu Power Settings ({timeout_ms / 1000:.0f}s)"
            )
            print(
                f"wsaver daemon: watching for idle via {source}",
                file=sys.stderr,
            )

        result = self._idle_proxy.call_sync(
            "AddIdleWatch",
            GLib.Variant("(t)", (timeout_ms,)),
            Gio.DBusCallFlags.NONE,
            -1,
            None,
        )
        self._idle_watch_id = result.unpack()[0]

    def arm_active_watch(self) -> None:
        """Register a one-shot watch that fires as soon as the user moves/types."""
        self._clear_active_watch()
        if self._idle_proxy is None:
            return

        self._activated_at = time.monotonic()
        result = self._idle_proxy.call_sync(
            "AddUserActiveWatch",
            None,
            Gio.DBusCallFlags.NONE,
            -1,
            None,
        )
        self._active_watch_id = result.unpack()[0]

    def _clear_idle_watch(self) -> None:
        if self._idle_watch_id and self._idle_proxy is not None:
            try:
                self._idle_proxy.call_sync(
                    "RemoveWatch",
                    GLib.Variant("(u)", (self._idle_watch_id,)),
                    Gio.DBusCallFlags.NONE,
                    -1,
                    None,
                )
            except GLib.Error:
                pass
            self._idle_watch_id = 0

    def _clear_active_watch(self) -> None:
        if self._active_watch_id and self._idle_proxy is not None:
            try:
                self._idle_proxy.call_sync(
                    "RemoveWatch",
                    GLib.Variant("(u)", (self._active_watch_id,)),
                    Gio.DBusCallFlags.NONE,
                    -1,
                    None,
                )
            except GLib.Error:
                pass
            self._active_watch_id = 0

    def _is_session_inhibited(self) -> bool:
        if not self._respect_inhibitors or self._sm_proxy is None:
            return False
        try:
            res = self._sm_proxy.call_sync(
                "IsInhibited",
                GLib.Variant("(u)", (SESSION_INHIBIT_IDLE_FLAG,)),
                Gio.DBusCallFlags.NONE,
                -1,
                None,
            )
            return bool(res.unpack()[0])
        except GLib.Error:
            return False

    def _on_settings_changed(self, _settings: Gio.Settings, _key: str) -> None:
        self.rearm_idle_watch(log_status=True)

    def _on_dbus_signal(
        self,
        _proxy: Gio.DBusProxy,
        _sender_name: str | None,
        signal_name: str,
        parameters: GLib.Variant,
    ) -> None:
        if signal_name != "WatchFired":
            return

        watch_id = parameters.unpack()[0]
        if watch_id == self._idle_watch_id:
            if self._is_session_inhibited():
                # Session is inhibited by another app; re-arm when user moves again.
                self.arm_active_watch()
                return
            self._on_idle()
            self.arm_active_watch()
        elif watch_id == self._active_watch_id:
            # Mutter automatically removes UserActiveWatch once it fires.
            self._active_watch_id = 0
            # Guard against immediate synthetic input bounce right on window map
            if time.monotonic() - self._activated_at < 0.5:
                self.arm_active_watch()
                return
            self._on_active()
