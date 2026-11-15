"""Screensaver visual views and multi-monitor mode registry."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import random
from typing import Callable

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk

from wsaver.views.drifting_label import DriftingLabelView
from wsaver.views.matrix import MatrixRainView
from wsaver.views.starfield import StarfieldView, StarfieldWorld


@dataclass
class MonitorRect:
    index: int
    x: int
    y: int
    width: int
    height: int


@dataclass
class DesktopLayout:
    monitors: list[MonitorRect]
    total_width: int
    total_height: int


def _build_starfield_views(
    _args: argparse.Namespace, layout: DesktopLayout
) -> list[Gtk.Widget]:
    world = StarfieldWorld(
        total_width=layout.total_width,
        total_height=layout.total_height,
    )
    return [
        StarfieldView(world=world, offset_x=m.x, offset_y=m.y)
        for m in layout.monitors
    ]


def _build_matrix_views(
    _args: argparse.Namespace, layout: DesktopLayout
) -> list[Gtk.Widget]:
    return [MatrixRainView() for _ in layout.monitors]


def _build_label_views(
    args: argparse.Namespace, layout: DesktopLayout
) -> list[Gtk.Widget]:
    return [
        DriftingLabelView(
            text=args.label,
            drift_interval_ms=int(args.drift_interval * 1000),
        )
        for _ in layout.monitors
    ]


def _build_blank_views(
    _args: argparse.Namespace, layout: DesktopLayout
) -> list[Gtk.Widget]:
    return [Gtk.DrawingArea() for _ in layout.monitors]


MODES: dict[str, tuple[str, Callable[[argparse.Namespace, DesktopLayout], list[Gtk.Widget]]]] = {
    "starfield": (
        "3D perspective starfield moving forward through space with twinkling stars and comets",
        _build_starfield_views,
    ),
    "matrix": (
        "Classic green Matrix digital rain on a pure black background",
        _build_matrix_views,
    ),
    "label": (
        "Pure black screen with a drifting status label",
        _build_label_views,
    ),
    "blank": (
        "Pure black screen with no text or graphics",
        _build_blank_views,
    ),
}

# Modes eligible when `--mode random` is used
RANDOM_MODES: tuple[str, ...] = ("starfield", "matrix", "label")


def available_mode_choices() -> list[str]:
    """Return all valid values for the --mode CLI flag."""
    return [*MODES.keys(), "random"]


def create_views(args: argparse.Namespace, layout: DesktopLayout) -> list[Gtk.Widget]:
    """Instantiate one GTK widget per monitor for the selected screensaver mode."""
    if getattr(args, "no_label", False) and args.mode == "starfield":
        return MODES["blank"][1](args, layout)

    mode = args.mode
    if mode == "random":
        mode = random.choice(RANDOM_MODES)

    _, factory = MODES[mode]
    return factory(args, layout)


def create_view(args: argparse.Namespace) -> Gtk.Widget:
    """Instantiate a single GTK widget (single-monitor helper)."""
    default_layout = DesktopLayout(
        monitors=[MonitorRect(index=0, x=0, y=0, width=1920, height=1080)],
        total_width=1920,
        total_height=1080,
    )
    return create_views(args, default_layout)[0]


__all__ = [
    "DesktopLayout",
    "DriftingLabelView",
    "MODES",
    "MatrixRainView",
    "MonitorRect",
    "RANDOM_MODES",
    "StarfieldView",
    "StarfieldWorld",
    "available_mode_choices",
    "create_view",
    "create_views",
]
