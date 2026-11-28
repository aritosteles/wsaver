"""Persistent XDG configuration for wsaver (~/.config/wsaver/config.json)."""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, field
import json
import os
from pathlib import Path
import sys
import tempfile


@dataclass
class PicturesConfig:
    """Persistent settings for the 'pictures' slideshow mode."""

    directory: str | None = None
    duration: float = 8.0
    transition_duration: float = 1.2
    transition: str = "random"
    brightness: float = 0.85
    fit: str = "contain"
    ken_burns: bool = True
    recursive: bool = True
    mirror: bool = False


@dataclass
class WsaverConfig:
    """Top-level wsaver configuration."""

    pictures: PicturesConfig = field(default_factory=PicturesConfig)


def get_config_path() -> Path:
    """Return the path to wsaver's persistent JSON config file."""
    xdg_config = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return xdg_config / "wsaver" / "config.json"


def _clamp_float(value: object, default: float, min_val: float, max_val: float) -> float:
    try:
        num = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return max(min_val, min(max_val, num))


def load_config(path: Path | None = None) -> WsaverConfig:
    """Load saved configuration from disk, returning defaults if missing or invalid."""
    cfg_path = path or get_config_path()
    cfg = WsaverConfig()
    if not cfg_path.is_file():
        return cfg

    try:
        raw = json.loads(cfg_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"Warning: could not read config {cfg_path}: {exc}", file=sys.stderr)
        return cfg

    if not isinstance(raw, dict):
        return cfg

    pic_raw = raw.get("pictures")
    if isinstance(pic_raw, dict):
        p = cfg.pictures
        if isinstance(pic_raw.get("directory"), str) and pic_raw["directory"].strip():
            p.directory = pic_raw["directory"]
        if "duration" in pic_raw:
            p.duration = _clamp_float(pic_raw["duration"], p.duration, 1.0, 3600.0)
        if "transition_duration" in pic_raw:
            p.transition_duration = _clamp_float(
                pic_raw["transition_duration"], p.transition_duration, 0.0, 30.0
            )
        if isinstance(pic_raw.get("transition"), str):
            p.transition = pic_raw["transition"]
        if "brightness" in pic_raw:
            p.brightness = _clamp_float(pic_raw["brightness"], p.brightness, 0.05, 1.0)
        if pic_raw.get("fit") in ("contain", "cover"):
            p.fit = pic_raw["fit"]
        if isinstance(pic_raw.get("ken_burns"), bool):
            p.ken_burns = pic_raw["ken_burns"]
        if isinstance(pic_raw.get("recursive"), bool):
            p.recursive = pic_raw["recursive"]
        if isinstance(pic_raw.get("mirror"), bool):
            p.mirror = pic_raw["mirror"]

    return cfg


def save_config(config: WsaverConfig, path: Path | None = None) -> Path:
    """Atomically write configuration to disk."""
    cfg_path = path or get_config_path()
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(asdict(config), indent=2) + "\n"

    fd, tmp_name = tempfile.mkstemp(
        prefix=".config-", suffix=".tmp", dir=str(cfg_path.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
        os.replace(tmp_name, cfg_path)
    except OSError:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return cfg_path


def apply_cli_overrides(
    config: WsaverConfig,
    args: argparse.Namespace,
    path: Path | None = None,
) -> bool:
    """Apply explicitly-passed CLI picture options to config and persist if changed.

    Also attaches the resolved ``PicturesConfig`` onto ``args.pictures_config``.
    Returns True if the config was modified and saved.
    """
    p = config.pictures
    changed = False

    if getattr(args, "pictures_dir", None) is not None:
        resolved = str(Path(args.pictures_dir).expanduser().resolve())
        if p.directory != resolved:
            p.directory = resolved
            changed = True

    if getattr(args, "pictures_duration", None) is not None:
        val = float(args.pictures_duration)
        if p.duration != val:
            p.duration = val
            changed = True

    if getattr(args, "pictures_transition_duration", None) is not None:
        val = float(args.pictures_transition_duration)
        if p.transition_duration != val:
            p.transition_duration = val
            changed = True

    if getattr(args, "pictures_transition", None) is not None:
        val = str(args.pictures_transition)
        if p.transition != val:
            p.transition = val
            changed = True

    if getattr(args, "pictures_brightness", None) is not None:
        val = float(args.pictures_brightness)
        if p.brightness != val:
            p.brightness = val
            changed = True

    if getattr(args, "pictures_fit", None) is not None:
        val = str(args.pictures_fit)
        if p.fit != val:
            p.fit = val
            changed = True

    if getattr(args, "ken_burns", None) is not None:
        val = bool(args.ken_burns)
        if p.ken_burns != val:
            p.ken_burns = val
            changed = True

    if getattr(args, "pictures_recursive", None) is not None:
        val = bool(args.pictures_recursive)
        if p.recursive != val:
            p.recursive = val
            changed = True

    if getattr(args, "pictures_mirror", None) is not None:
        val = bool(args.pictures_mirror)
        if p.mirror != val:
            p.mirror = val
            changed = True

    if changed:
        try:
            save_config(config, path=path)
        except OSError as exc:
            print(f"Warning: could not save config: {exc}", file=sys.stderr)

    args.pictures_config = p
    return changed
