"""Command-line interface for wsaver."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys

from wsaver import __version__
from wsaver.config import ParticlesConfig, PicturesConfig, apply_cli_overrides, load_config
from wsaver.views import MODES, available_mode_choices
from wsaver.views.drifting_label import DriftingLabelView
from wsaver.views.particles import PALETTE_CHOICES, STYLE_CHOICES
from wsaver.views.pictures import FIT_MODES, TRANSITION_CHOICES

_EPILOG = """\
examples:
  wsaver                                   Launch starfield screensaver immediately
  wsaver -m particles                      Launch particles screensaver (constellation by default)
  wsaver -m particles --particles-style swarm --particles-palette cyber
                                           Launch swirling particle swarm with cyber palette
  wsaver -m pictures --pictures-dir ~/Pictures
                                           Save ~/Pictures and launch photo slideshow
  wsaver -m pictures                       Launch slideshow using the remembered folder
  wsaver -m pictures --pictures-transition iris --pictures-brightness 0.75
                                           Lock transition to iris and set 75% brightness
  wsaver -m random                         Launch a random screensaver mode
  wsaver -d                                Run idle daemon synced with Ubuntu Power Settings
  wsaver -d -m random                      Run idle daemon picking a random mode each idle cycle
  wsaver -d -t 120                         Run idle daemon with a custom 120-second timeout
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

    pic_defaults = PicturesConfig()
    pic_group = parser.add_argument_group(
        "pictures mode options",
        "Settings passed here are automatically remembered in ~/.config/wsaver/config.json.",
    )
    pic_group.add_argument(
        "--pictures-dir",
        default=None,
        metavar="PATH",
        help="Folder containing images for 'pictures' mode (remembered once set)",
    )
    pic_group.add_argument(
        "--pictures-duration",
        type=float,
        default=None,
        metavar="SECONDS",
        help=f"Seconds each image is displayed (default: {pic_defaults.duration})",
    )
    pic_group.add_argument(
        "--pictures-transition-duration",
        type=float,
        default=None,
        metavar="SECONDS",
        help=(
            "Duration of transition animations in seconds, 0 to disable "
            f"(default: {pic_defaults.transition_duration})"
        ),
    )
    pic_group.add_argument(
        "--pictures-transition",
        choices=TRANSITION_CHOICES,
        default=None,
        help=(
            "Transition style between images, or 'random' to pick one each time "
            f"(default: {pic_defaults.transition})"
        ),
    )
    pic_group.add_argument(
        "--pictures-brightness",
        type=float,
        default=None,
        metavar="0.05..1.0",
        help=(
            "OLED brightness cap multiplier for photos "
            f"(default: {pic_defaults.brightness})"
        ),
    )
    pic_group.add_argument(
        "--pictures-fit",
        choices=FIT_MODES,
        default=None,
        help=(
            "Image scaling mode: 'contain' (full photo with black bars) or "
            f"'cover' (fill screen) (default: {pic_defaults.fit})"
        ),
    )
    pic_group.add_argument(
        "--ken-burns",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Enable or disable subtle Ken Burns pan & zoom motion (default: enabled)",
    )
    pic_group.add_argument(
        "--pictures-recursive",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Scan subfolders inside --pictures-dir (default: enabled)",
    )
    pic_group.add_argument(
        "--pictures-mirror",
        action=argparse.BooleanOptionalAction,
        default=None,
        help=(
            "Mirror the same photo across all monitors instead of showing "
            "independent photos per monitor (default: disabled)"
        ),
    )

    part_defaults = ParticlesConfig()
    part_group = parser.add_argument_group(
        "particles mode options",
        "Settings passed here are automatically remembered in ~/.config/wsaver/config.json.",
    )
    part_group.add_argument(
        "--particles-style",
        choices=STYLE_CHOICES,
        default=None,
        help=(
            "Particle simulation style, or 'random' to pick one each activation "
            f"(default: {part_defaults.style})"
        ),
    )
    part_group.add_argument(
        "--particles-palette",
        choices=PALETTE_CHOICES,
        default=None,
        help=(
            "Color palette for particles, or 'random' to pick one each activation "
            f"(default: {part_defaults.palette})"
        ),
    )
    part_group.add_argument(
        "--particles-count",
        type=int,
        default=None,
        metavar="N",
        help=(
            "Total number of particles across the desktop (10..1000, or 0 for "
            "auto-scaled default)"
        ),
    )
    part_group.add_argument(
        "--particles-speed",
        type=float,
        default=None,
        metavar="0.1..5.0",
        help=(
            "Simulation speed multiplier for 'particles' mode "
            f"(default: {part_defaults.speed})"
        ),
    )
    part_group.add_argument(
        "--particles-brightness",
        type=float,
        default=None,
        metavar="0.1..1.0",
        help=(
            "OLED brightness cap multiplier for particles "
            f"(default: {part_defaults.brightness})"
        ),
    )
    part_group.add_argument(
        "--particles-link-distance",
        type=float,
        default=None,
        metavar="PX",
        help=(
            "Max pixel distance for connecting lines in 'constellation' style "
            f"(40..400, default: {part_defaults.link_distance})"
        ),
    )
    part_group.add_argument(
        "--particles-trails",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Enable or disable motion trails in 'swarm' and 'fireflies' styles (default: enabled)",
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

    if args.pictures_dir is not None:
        pic_path = Path(args.pictures_dir).expanduser()
        if not pic_path.is_dir():
            parser.error(f"--pictures-dir does not exist or is not a directory: {pic_path}")

    if args.pictures_duration is not None and args.pictures_duration < 1.0:
        parser.error("--pictures-duration must be at least 1.0 second.")

    if args.pictures_transition_duration is not None and args.pictures_transition_duration < 0.0:
        parser.error("--pictures-transition-duration must be >= 0.0 seconds.")

    if args.pictures_brightness is not None and not (0.05 <= args.pictures_brightness <= 1.0):
        parser.error("--pictures-brightness must be between 0.05 and 1.0.")

    if args.particles_count is not None and args.particles_count != 0 and not (
        10 <= args.particles_count <= 1000
    ):
        parser.error("--particles-count must be between 10 and 1000 (or 0 for auto).")

    if args.particles_speed is not None and not (0.1 <= args.particles_speed <= 5.0):
        parser.error("--particles-speed must be between 0.1 and 5.0.")

    if args.particles_brightness is not None and not (0.1 <= args.particles_brightness <= 1.0):
        parser.error("--particles-brightness must be between 0.1 and 1.0.")

    if args.particles_link_distance is not None and not (40.0 <= args.particles_link_distance <= 400.0):
        parser.error("--particles-link-distance must be between 40 and 400 pixels.")

    config = load_config()
    apply_cli_overrides(config, args)

    if not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
        print(
            "Error: No graphical display found ($DISPLAY or $WAYLAND_DISPLAY not set).",
            file=sys.stderr,
        )
        return 1

    from wsaver.app import ScreensaverApp

    app = ScreensaverApp(args)
    return app.run([])
