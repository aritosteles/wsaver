"""Command-line interface for wsaver."""

from __future__ import annotations

import argparse
import os
import sys

from wsaver import __version__
from wsaver.views import MODES, available_mode_choices
from wsaver.views.drifting_label import DriftingLabelView

_EPILOG = """\
examples:
  wsaver                    Launch starfield screensaver immediately
  wsaver -m random          Launch a random screensaver mode
  wsaver -m label           Launch drifting text label mode
  wsaver -d                 Run idle daemon synced with Ubuntu Power Settings
  wsaver -d -m random       Run idle daemon picking a random mode each idle cycle
  wsaver -d -t 120          Run idle daemon with a custom 120-second timeout
"""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="wsaver",
        description=(
            "OLED-safe Wayland/X11 screensaver for Ubuntu GNOME. "
            "Can be launched immediately or run as an idle daemon synced "
            "with Ubuntu Power Settings (Settings -> Power -> Screen Blank)."
        ),
        epilog=_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "-V",
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    parser.add_argument(
        "-m",
        "--mode",
        choices=available_mode_choices(),
        default="starfield",
        help="Screensaver display mode (default: %(default)s)",
    )
    parser.add_argument(
        "--list-modes",
        action="store_true",
        help="List all available screensaver modes and exit",
    )
    parser.add_argument(
        "-d",
        "--daemon",
        action="store_true",
        help=(
            "Run in the background and automatically start the screensaver when "
            "the system is idle (uses Ubuntu 'Screen Blank' timeout unless -t is set)"
        ),
    )
    parser.add_argument(
        "-t",
        "--timeout",
        type=int,
        default=None,
        metavar="SECONDS",
        help=(
            "Idle timeout in seconds before activating the screensaver "
            "(overrides Ubuntu Power Settings; implies --daemon)"
        ),
    )
    parser.add_argument(
        "--respect-inhibitors",
        action="store_true",
        help="Do not activate on idle if another application is inhibiting the GNOME session",
    )
    parser.add_argument(
        "--label",
        default=DriftingLabelView.DEFAULT_TEXT,
        help="Custom status label text for 'label' mode (default: '%(default)s')",
    )
    parser.add_argument(
        "--no-label",
        action="store_true",
        help="Show a pure black screen with no graphics or text (alias for --mode blank)",
    )
    parser.add_argument(
        "--drift-interval",
        type=float,
        default=5.0,
        metavar="SECONDS",
        help="Seconds between label position shifts in 'label' mode (default: %(default)s)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.list_modes:
        print("Available modes:")
        for name, (desc, _) in MODES.items():
            print(f"  {name:<12} {desc}")
        print(f"  {'random':<12} Randomly pick a visual mode on each activation")
        return 0

    if args.timeout is not None and args.timeout <= 0:
        parser.error("--timeout (-t) must be a positive integer (seconds).")

    if not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
        print(
            "Error: No graphical display found ($DISPLAY or $WAYLAND_DISPLAY not set).",
            file=sys.stderr,
        )
        return 1

    from wsaver.app import ScreensaverApp

    app = ScreensaverApp(args)
    return app.run([])
