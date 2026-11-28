"""Picture slideshow screensaver view with random Cairo transitions and Ken Burns effect."""

from __future__ import annotations

from dataclasses import dataclass
import math
import os
from pathlib import Path
import random
import threading
import time

import cairo
import gi

gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango, PangoCairo

from wsaver.config import PicturesConfig

SUPPORTED_IMAGE_EXTS: frozenset[str] = frozenset(
    {
        ".jpg",
        ".jpeg",
        ".png",
        ".webp",
        ".gif",
        ".bmp",
        ".avif",
        ".svg",
        ".tif",
        ".tiff",
    }
)

TRANSITIONS: tuple[str, ...] = (
    "crossfade",
    "fade_black",
    "slide",
    "push_cover",
    "wipe",
    "iris",
    "blinds",
    "tiles",
)

TRANSITION_CHOICES: tuple[str, ...] = ("random", *TRANSITIONS)
FIT_MODES: tuple[str, ...] = ("contain", "cover")


def _ease_in_out_cubic(t: float) -> float:
    if t <= 0.0:
        return 0.0
    if t >= 1.0:
        return 1.0
    if t < 0.5:
        return 4.0 * t * t * t
    f = -2.0 * t + 2.0
    return 1.0 - (f * f * f) * 0.5


def _ease_out_cubic(t: float) -> float:
    if t <= 0.0:
        return 0.0
    if t >= 1.0:
        return 1.0
    f = 1.0 - t
    return 1.0 - f * f * f


def scan_pictures_dir(
    directory: str | Path | None, recursive: bool = True
) -> list[Path]:
    """Return all supported image paths inside ``directory``."""
    if not directory:
        return []
    root = Path(directory).expanduser()
    if not root.is_dir():
        return []

    found: list[Path] = []
    if recursive:
        for dirpath, dirnames, filenames in os.walk(root, followlinks=True):
            # Skip hidden directories
            dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
            for fname in sorted(filenames):
                if fname.startswith("."):
                    continue
                if os.path.splitext(fname)[1].lower() in SUPPORTED_IMAGE_EXTS:
                    found.append(Path(dirpath) / fname)
    else:
        try:
            with os.scandir(root) as it:
                entries = sorted(it, key=lambda e: e.name)
                for entry in entries:
                    if entry.name.startswith("."):
                        continue
                    if (
                        entry.is_file()
                        and os.path.splitext(entry.name)[1].lower()
                        in SUPPORTED_IMAGE_EXTS
                    ):
                        found.append(Path(entry.path))
        except OSError:
            return []

    return found


def has_pictures(directory: str | Path | None, recursive: bool = True) -> bool:
    """Fast check returning True as soon as a single supported image is found."""
    if not directory:
        return False
    root = Path(directory).expanduser()
    if not root.is_dir():
        return False

    if recursive:
        for dirpath, dirnames, filenames in os.walk(root, followlinks=True):
            dirnames[:] = [d for d in dirnames if not d.startswith(".")]
            for fname in filenames:
                if fname.startswith("."):
                    continue
                if os.path.splitext(fname)[1].lower() in SUPPORTED_IMAGE_EXTS:
                    return True
    else:
        try:
            with os.scandir(root) as it:
                for entry in it:
                    if entry.name.startswith("."):
                        continue
                    if (
                        entry.is_file()
                        and os.path.splitext(entry.name)[1].lower()
                        in SUPPORTED_IMAGE_EXTS
                    ):
                        return True
        except OSError:
            return False

    return False


class PictureDeck:
    """Thread-safe shuffled bag of image paths shared across monitors."""

    def __init__(self, directory: str | Path | None, recursive: bool = True) -> None:
        self._directory = Path(directory).expanduser() if directory else None
        self._recursive = recursive
        self._lock = threading.Lock()
        self._all_paths: list[Path] = []
        self._bag: list[Path] = []
        self._last_popped: Path | None = None
        self._rescan_locked()

    @property
    def directory(self) -> Path | None:
        return self._directory

    def total_count(self) -> int:
        with self._lock:
            return len(self._all_paths)

    def _rescan_locked(self) -> None:
        self._all_paths = scan_pictures_dir(self._directory, self._recursive)
        self._bag = list(self._all_paths)
        random.shuffle(self._bag)
        if (
            len(self._bag) >= 2
            and self._last_popped is not None
            and self._bag[-1] == self._last_popped
        ):
            # Swap so we never immediately repeat the same image across a reshuffle
            swap_idx = random.randint(0, len(self._bag) - 2)
            self._bag[-1], self._bag[swap_idx] = self._bag[swap_idx], self._bag[-1]

    def next_path(self, exclude: set[Path] | None = None) -> Path | None:
        """Pop the next image path from the shuffled bag, rescanning when empty."""
        with self._lock:
            if not self._bag:
                self._rescan_locked()
            if not self._bag:
                return None

            if exclude and len(self._bag) > 1:
                # Prefer a path not currently excluded (e.g. shown on another monitor)
                for idx in range(len(self._bag) - 1, -1, -1):
                    if self._bag[idx] not in exclude:
                        path = self._bag.pop(idx)
                        self._last_popped = path
                        return path

            path = self._bag.pop()
            self._last_popped = path
            return path


@dataclass
class _KenBurnsParams:
    start_scale: float
    end_scale: float
    start_pan_x: float
    end_pan_x: float
    start_pan_y: float
    end_pan_y: float

    @classmethod
    def random(cls) -> _KenBurnsParams:
        zoom_in = random.choice((True, False))
        zoom_max = random.uniform(1.06, 1.10)
        start_scale = 1.0 if zoom_in else zoom_max
        end_scale = zoom_max if zoom_in else 1.0
        start_pan_x = random.uniform(-0.85, 0.85)
        end_pan_x = random.uniform(-0.85, 0.85)
        start_pan_y = random.uniform(-0.85, 0.85)
        end_pan_y = random.uniform(-0.85, 0.85)
        return cls(
            start_scale=start_scale,
            end_scale=end_scale,
            start_pan_x=start_pan_x,
            end_pan_x=end_pan_x,
            start_pan_y=start_pan_y,
            end_pan_y=end_pan_y,
        )


@dataclass
class _LoadedSlide:
    path: Path
    surface: cairo.ImageSurface
    surf_w: int
    surf_h: int
    base_w: float
    base_h: float
    kb: _KenBurnsParams
    shown_at: float


@dataclass
class _TransitionSpec:
    kind: str
    direction: int
    grid_cols: int
    grid_rows: int
    tile_delays: list[float]

    @classmethod
    def create(cls, kind: str) -> _TransitionSpec:
        direction = random.randint(0, 5)
        grid_cols = 8
        grid_rows = 5
        total_tiles = grid_cols * grid_rows
        if random.choice((True, False)):
            # Diagonal wave across the grid
            max_dist = max(1, (grid_cols - 1) + (grid_rows - 1))
            flip_x = random.choice((True, False))
            flip_y = random.choice((True, False))
            tile_delays = []
            for r in range(grid_rows):
                rr = (grid_rows - 1 - r) if flip_y else r
                for c in range(grid_cols):
                    cc = (grid_cols - 1 - c) if flip_x else c
                    tile_delays.append(((cc + rr) / max_dist) * 0.55)
        else:
            # Random staggered tiles
            tile_delays = [random.uniform(0.0, 0.55) for _ in range(total_tiles)]
        return cls(
            kind=kind,
            direction=direction,
            grid_cols=grid_cols,
            grid_rows=grid_rows,
            tile_delays=tile_delays,
        )


@dataclass
class _ActiveTransition:
    spec: _TransitionSpec
    started_at: float
    duration: float


def _decode_pixbuf(
    path: Path,
    target_w: int,
    target_h: int,
    fit: str,
    ken_burns: bool,
) -> tuple[GdkPixbuf.Pixbuf, float, float] | None:
    """Decode, auto-orient (EXIF), and scale an image in a worker thread."""
    try:
        pixbuf = GdkPixbuf.Pixbuf.new_from_file(str(path))
    except GLib.Error:
        return None
    if pixbuf is None:
        return None

    oriented = pixbuf.apply_embedded_orientation()
    if oriented is not None:
        pixbuf = oriented

    orig_w = pixbuf.get_width()
    orig_h = pixbuf.get_height()
    if orig_w <= 0 or orig_h <= 0:
        return None

    tw = max(64, target_w)
    th = max(64, target_h)

    if fit == "cover":
        scale = max(tw / orig_w, th / orig_h)
    else:
        scale = min(tw / orig_w, th / orig_h)

    base_w = orig_w * scale
    base_h = orig_h * scale

    # Pre-scale with a small headroom for crisp Ken Burns zooming, without bloating RAM
    headroom = 1.12 if ken_burns else 1.0
    desired_w = int(round(base_w * headroom))
    desired_h = int(round(base_h * headroom))

    # Avoid upscaling small bitmaps unnecessarily while capping huge originals
    max_w = min(max(desired_w, 1), max(orig_w, desired_w) if orig_w < desired_w else desired_w)
    max_h = min(max(desired_h, 1), max(orig_h, desired_h) if orig_h < desired_h else desired_h)
    if orig_w < desired_w and orig_h < desired_h:
        # Keep native resolution for smaller images; Cairo scales smoothly on draw
        scaled = pixbuf
    else:
        scaled = pixbuf.scale_simple(
            max(1, max_w), max(1, max_h), GdkPixbuf.InterpType.BILINEAR
        )
        if scaled is None:
            return None

    return scaled, base_w, base_h


class _MirroredCoordinator:
    """Synchronizes photo order, transitions, and playback controls across all monitors."""

    def __init__(self, deck: PictureDeck, config: PicturesConfig) -> None:
        self._deck = deck
        self._config = config
        self._views: list[PicturesView] = []
        self._history: list[Path] = []
        self._history_idx: int = -1
        self._last_transition_kind: str | None = None
        self._paused: bool = False

    def register(self, view: PicturesView) -> None:
        self._views.append(view)

    def start(self) -> None:
        first = self._deck.next_path()
        if first is None:
            for v in self._views:
                v.set_empty_state()
            return
        self._history = [first]
        self._history_idx = 0
        for v in self._views:
            v.show_path(first, transition_spec=None)

    def _pick_transition_spec(self) -> _TransitionSpec:
        choice = self._config.transition
        if choice in TRANSITIONS:
            kind = choice
        else:
            candidates = [t for t in TRANSITIONS if t != self._last_transition_kind]
            kind = random.choice(candidates or list(TRANSITIONS))
        self._last_transition_kind = kind
        return _TransitionSpec.create(kind)

    def advance(self) -> None:
        if self._history_idx + 1 < len(self._history):
            self._history_idx += 1
            path = self._history[self._history_idx]
        else:
            path = self._deck.next_path()
            if path is None:
                return
            if self._history and path == self._history[-1] and self._deck.total_count() <= 1:
                return
            self._history.append(path)
            if len(self._history) > 100:
                self._history.pop(0)
            self._history_idx = len(self._history) - 1

        spec = self._pick_transition_spec()
        for v in self._views:
            v.show_path(path, transition_spec=spec)

    def go_previous(self) -> None:
        if self._history_idx <= 0:
            return
        self._history_idx -= 1
        path = self._history[self._history_idx]
        spec = self._pick_transition_spec()
        for v in self._views:
            v.show_path(path, transition_spec=spec)

    def toggle_pause(self) -> None:
        self._paused = not self._paused
        for v in self._views:
            v.set_paused(self._paused)


class PicturesView(Gtk.DrawingArea):
    """Fullscreen picture slideshow widget with transitions, Ken Burns, and OLED dimming."""

    def __init__(
        self,
        deck: PictureDeck,
        config: PicturesConfig,
        initial_width: int = 1920,
        initial_height: int = 1080,
        initial_delay: float = 0.0,
        coordinator: _MirroredCoordinator | None = None,
        is_primary: bool = True,
    ) -> None:
        super().__init__()
        self._deck = deck
        self._config = config
        self._coordinator = coordinator
        self._is_primary = is_primary

        self._target_w = max(64, initial_width)
        self._target_h = max(64, initial_height)
        self._initial_delay = max(0.0, initial_delay)

        self._current: _LoadedSlide | None = None
        self._previous: _LoadedSlide | None = None
        self._preloaded: _LoadedSlide | None = None
        self._preloading: bool = False

        self._transition: _ActiveTransition | None = None
        self._last_transition_kind: str | None = None

        self._history: list[Path] = []
        self._history_idx: int = -1
        self._load_generation: int = 0
        self._consecutive_failures: int = 0
        self._empty_message: str | None = None

        self._paused: bool = False
        self._pause_started_at: float | None = None
        self._slide_started_at: float = time.monotonic()

        self._tick_id: int = 0
        self._destroyed: bool = False

        self.set_app_paintable(True)
        self.connect("draw", self._on_draw)
        self.connect("size-allocate", self._on_size_allocate)
        self.connect("map", self._on_map)
        self.connect("unmap", self._on_unmap)
        self.connect("destroy", self._on_destroy)

        if self._coordinator is not None:
            self._coordinator.register(self)
        else:
            if self._deck.total_count() == 0:
                self.set_empty_state()
            else:
                self._request_initial_independent()

    def set_empty_state(self) -> None:
        if self._config.directory:
            self._empty_message = (
                f"No supported images found in:\n{self._config.directory}\n\n"
                "Set another folder with:  wsaver -m pictures --pictures-dir /path/to/photos"
            )
        else:
            self._empty_message = (
                "No pictures folder configured yet.\n\n"
                "Set one with:  wsaver -m pictures --pictures-dir ~/Pictures"
            )
        self.queue_draw()

    def _on_size_allocate(
        self, _widget: Gtk.Widget, allocation: Gdk.Rectangle
    ) -> None:
        if allocation.width > 1 and allocation.height > 1:
            self._target_w = allocation.width
            self._target_h = allocation.height

    def _on_map(self, _widget: Gtk.Widget) -> None:
        if self._tick_id == 0:
            self._tick_id = self.add_tick_callback(self._on_frame_tick)

    def _on_unmap(self, _widget: Gtk.Widget) -> None:
        if self._tick_id:
            self.remove_tick_callback(self._tick_id)
            self._tick_id = 0

    def _on_destroy(self, _widget: Gtk.Widget) -> None:
        self._destroyed = True
        if self._tick_id:
            self.remove_tick_callback(self._tick_id)
            self._tick_id = 0

    # ------------------------------------------------------------------
    # Manual keyboard controls (delegated by ScreensaverWindow when not in daemon mode)
    # ------------------------------------------------------------------

    def handle_key_press(self, event: Gdk.EventKey) -> bool:
        key = event.keyval
        if key in (Gdk.KEY_Right, Gdk.KEY_n, Gdk.KEY_N):
            if self._coordinator is not None:
                self._coordinator.advance()
            else:
                self._advance_independent()
            return True
        if key in (Gdk.KEY_Left, Gdk.KEY_p, Gdk.KEY_P):
            if self._coordinator is not None:
                self._coordinator.go_previous()
            else:
                self._go_previous_independent()
            return True
        if key == Gdk.KEY_space:
            if self._coordinator is not None:
                self._coordinator.toggle_pause()
            else:
                self.set_paused(not self._paused)
            return True
        return False

    def set_paused(self, paused: bool) -> None:
        if self._paused == paused:
            return
        now = time.monotonic()
        self._paused = paused
        if paused:
            self._pause_started_at = now
        elif self._pause_started_at is not None:
            delta = now - self._pause_started_at
            self._pause_started_at = None
            self._slide_started_at += delta
            if self._current is not None:
                self._current.shown_at += delta
            if self._previous is not None:
                self._previous.shown_at += delta
            if self._transition is not None:
                self._transition.started_at += delta
        self.queue_draw()

    # ------------------------------------------------------------------
    # Image loading & preloading
    # ------------------------------------------------------------------

    def _pick_transition_spec(self) -> _TransitionSpec:
        choice = self._config.transition
        if choice in TRANSITIONS:
            kind = choice
        else:
            candidates = [t for t in TRANSITIONS if t != self._last_transition_kind]
            kind = random.choice(candidates or list(TRANSITIONS))
        self._last_transition_kind = kind
        return _TransitionSpec.create(kind)

    def _spawn_decode(
        self,
        path: Path,
        generation: int,
        as_preload: bool,
        transition_spec: _TransitionSpec | None,
    ) -> None:
        tw = self._target_w
        th = self._target_h
        fit = self._config.fit
        kb = self._config.ken_burns

        def _worker() -> None:
            result = _decode_pixbuf(path, tw, th, fit, kb)
            GLib.idle_add(
                self._on_decode_complete,
                path,
                result,
                generation,
                as_preload,
                transition_spec,
            )

        thread = threading.Thread(target=_worker, daemon=True)
        thread.start()

    def _on_decode_complete(
        self,
        path: Path,
        result: tuple[GdkPixbuf.Pixbuf, float, float] | None,
        generation: int,
        as_preload: bool,
        transition_spec: _TransitionSpec | None,
    ) -> bool:
        if self._destroyed:
            return GLib.SOURCE_REMOVE

        if as_preload:
            self._preloading = False
            if generation != self._load_generation:
                return GLib.SOURCE_REMOVE
            if result is None:
                self._handle_failed_decode(as_preload=True)
                return GLib.SOURCE_REMOVE
            self._consecutive_failures = 0
            pixbuf, base_w, base_h = result
            surface = Gdk.cairo_surface_create_from_pixbuf(pixbuf, 1, None)
            self._preloaded = _LoadedSlide(
                path=path,
                surface=surface,
                surf_w=pixbuf.get_width(),
                surf_h=pixbuf.get_height(),
                base_w=base_w,
                base_h=base_h,
                kb=_KenBurnsParams.random(),
                shown_at=time.monotonic(),
            )
            return GLib.SOURCE_REMOVE

        # Immediate display decode
        if generation != self._load_generation:
            return GLib.SOURCE_REMOVE

        if result is None:
            self._handle_failed_decode(as_preload=False)
            return GLib.SOURCE_REMOVE

        self._consecutive_failures = 0
        self._empty_message = None
        pixbuf, base_w, base_h = result
        surface = Gdk.cairo_surface_create_from_pixbuf(pixbuf, 1, None)
        now = time.monotonic()
        slide = _LoadedSlide(
            path=path,
            surface=surface,
            surf_w=pixbuf.get_width(),
            surf_h=pixbuf.get_height(),
            base_w=base_w,
            base_h=base_h,
            kb=_KenBurnsParams.random(),
            shown_at=now,
        )
        self._activate_slide(slide, transition_spec=transition_spec)
        return GLib.SOURCE_REMOVE

    def _handle_failed_decode(self, as_preload: bool) -> None:
        self._consecutive_failures += 1
        max_retries = min(10, max(1, self._deck.total_count()))
        if self._consecutive_failures >= max_retries:
            if self._current is None:
                self._empty_message = (
                    "Could not decode images from the configured folder.\n\n"
                    f"Folder: {self._config.directory}"
                )
                self.queue_draw()
            return
        if self._coordinator is None:
            if as_preload:
                self._start_preload_independent()
            else:
                self._advance_independent()

    def _activate_slide(
        self, slide: _LoadedSlide, transition_spec: _TransitionSpec | None
    ) -> None:
        now = time.monotonic()
        slide.shown_at = now
        self._slide_started_at = now
        if self._current is not None and transition_spec is not None and self._config.transition_duration > 0:
            self._previous = self._current
            self._current = slide
            self._transition = _ActiveTransition(
                spec=transition_spec,
                started_at=now,
                duration=self._config.transition_duration,
            )
        else:
            self._previous = None
            self._current = slide
            self._transition = None

        self.queue_draw()

        if self._coordinator is None and self._deck.total_count() > 1:
            self._start_preload_independent()

    def show_path(
        self, path: Path, transition_spec: _TransitionSpec | None
    ) -> None:
        """Display a specific path (used by MirroredCoordinator)."""
        self._load_generation += 1
        self._spawn_decode(
            path=path,
            generation=self._load_generation,
            as_preload=False,
            transition_spec=transition_spec,
        )

    def _request_initial_independent(self) -> None:
        path = self._deck.next_path()
        if path is None:
            self.set_empty_state()
            return
        self._history = [path]
        self._history_idx = 0
        self._load_generation += 1
        self._spawn_decode(
            path=path,
            generation=self._load_generation,
            as_preload=False,
            transition_spec=None,
        )

    def _start_preload_independent(self) -> None:
        if self._preloading or self._preloaded is not None:
            return
        exclude = {self._current.path} if self._current is not None else None
        next_path = self._deck.next_path(exclude=exclude)
        if next_path is None:
            return
        if self._current is not None and next_path == self._current.path:
            return
        self._preloading = True
        self._spawn_decode(
            path=next_path,
            generation=self._load_generation,
            as_preload=True,
            transition_spec=None,
        )

    def _advance_independent(self) -> None:
        # If stepping forward through history after going backwards
        if self._history_idx + 1 < len(self._history):
            self._history_idx += 1
            path = self._history[self._history_idx]
            self._load_generation += 1
            self._preloaded = None
            self._preloading = False
            self._spawn_decode(
                path=path,
                generation=self._load_generation,
                as_preload=False,
                transition_spec=self._pick_transition_spec(),
            )
            return

        if self._preloaded is not None:
            slide = self._preloaded
            self._preloaded = None
            self._history.append(slide.path)
            if len(self._history) > 100:
                self._history.pop(0)
            self._history_idx = len(self._history) - 1
            self._activate_slide(slide, transition_spec=self._pick_transition_spec())
            return

        if self._deck.total_count() <= 1 and self._current is not None:
            return

        exclude = {self._current.path} if self._current is not None else None
        path = self._deck.next_path(exclude=exclude)
        if path is None:
            return
        self._history.append(path)
        if len(self._history) > 100:
            self._history.pop(0)
        self._history_idx = len(self._history) - 1
        self._load_generation += 1
        self._spawn_decode(
            path=path,
            generation=self._load_generation,
            as_preload=False,
            transition_spec=self._pick_transition_spec(),
        )

    def _go_previous_independent(self) -> None:
        if self._history_idx <= 0:
            return
        self._history_idx -= 1
        path = self._history[self._history_idx]
        self._load_generation += 1
        self._preloaded = None
        self._preloading = False
        self._spawn_decode(
            path=path,
            generation=self._load_generation,
            as_preload=False,
            transition_spec=self._pick_transition_spec(),
        )

    # ------------------------------------------------------------------
    # Frame tick & timing
    # ------------------------------------------------------------------

    def _on_frame_tick(
        self, _widget: Gtk.Widget, _frame_clock: Gdk.FrameClock
    ) -> bool:
        if self._paused or self._empty_message is not None:
            return GLib.SOURCE_CONTINUE

        now = time.monotonic()
        needs_redraw = False

        if self._transition is not None:
            elapsed = now - self._transition.started_at
            if elapsed >= self._transition.duration:
                self._transition = None
                self._previous = None
            needs_redraw = True

        if self._current is not None:
            if self._config.ken_burns:
                needs_redraw = True

            # Check whether it's time to advance to the next photo
            effective_duration = self._config.duration + self._initial_delay
            if (
                self._transition is None
                and (now - self._slide_started_at) >= effective_duration
            ):
                self._initial_delay = 0.0
                if self._coordinator is not None:
                    if self._is_primary:
                        self._coordinator.advance()
                else:
                    self._advance_independent()
                needs_redraw = True

        if needs_redraw:
            self.queue_draw()

        return GLib.SOURCE_CONTINUE

    # ------------------------------------------------------------------
    # Cairo rendering
    # ------------------------------------------------------------------

    def _draw_slide(
        self,
        cr: cairo.Context,
        slide: _LoadedSlide,
        w: int,
        h: int,
        now: float,
        *,
        extra_scale: float = 1.0,
        offset_x: float = 0.0,
        offset_y: float = 0.0,
        alpha: float = 1.0,
    ) -> None:
        if alpha <= 0.001:
            return

        total_life = max(1.0, self._config.duration + self._config.transition_duration)
        if self._config.ken_burns:
            # Smoothly oscillate if a single-image folder stays on one photo forever
            elapsed = max(0.0, now - slide.shown_at)
            cycle = elapsed / total_life
            if cycle <= 1.0:
                u = cycle
            else:
                # Ping-pong gently after first cycle
                mod = cycle % 2.0
                u = mod if mod <= 1.0 else (2.0 - mod)
            kb = slide.kb
            kb_scale = kb.start_scale + (kb.end_scale - kb.start_scale) * u
            scale = kb_scale * extra_scale
            disp_w = slide.base_w * scale
            disp_h = slide.base_h * scale
            if self._config.fit == "cover":
                max_pan_x = max(0.0, (disp_w - w) * 0.48)
                max_pan_y = max(0.0, (disp_h - h) * 0.48)
            else:
                max_pan_x = max(0.0, (disp_w - slide.base_w) * 0.42)
                max_pan_y = max(0.0, (disp_h - slide.base_h) * 0.42)
            pan_x = (kb.start_pan_x + (kb.end_pan_x - kb.start_pan_x) * u) * max_pan_x
            pan_y = (kb.start_pan_y + (kb.end_pan_y - kb.start_pan_y) * u) * max_pan_y
        else:
            disp_w = slide.base_w * extra_scale
            disp_h = slide.base_h * extra_scale
            pan_x = 0.0
            pan_y = 0.0

        cr.save()
        cr.translate(w * 0.5 + pan_x + offset_x, h * 0.5 + pan_y + offset_y)
        cr.scale(disp_w / slide.surf_w, disp_h / slide.surf_h)
        cr.translate(-slide.surf_w * 0.5, -slide.surf_h * 0.5)
        cr.set_source_surface(slide.surface, 0, 0)
        cr.get_source().set_filter(cairo.FILTER_BILINEAR)
        if alpha >= 0.999:
            cr.paint()
        else:
            cr.paint_with_alpha(alpha)
        cr.restore()

    def _draw_transition(
        self,
        cr: cairo.Context,
        prev: _LoadedSlide,
        curr: _LoadedSlide,
        trans: _ActiveTransition,
        w: int,
        h: int,
        now: float,
    ) -> None:
        raw_t = max(0.0, min(1.0, (now - trans.started_at) / max(0.001, trans.duration)))
        p = _ease_in_out_cubic(raw_t)
        kind = trans.spec.kind
        direction = trans.spec.direction

        if kind == "crossfade":
            self._draw_slide(cr, prev, w, h, now, alpha=1.0 - p)
            self._draw_slide(cr, curr, w, h, now, alpha=p)

        elif kind == "fade_black":
            if raw_t < 0.5:
                alpha = 1.0 - _ease_in_out_cubic(raw_t * 2.0)
                self._draw_slide(cr, prev, w, h, now, alpha=alpha)
            else:
                alpha = _ease_in_out_cubic((raw_t - 0.5) * 2.0)
                self._draw_slide(cr, curr, w, h, now, alpha=alpha)

        elif kind == "slide":
            d = direction % 4
            if d == 0:  # from right -> left
                prev_ox, prev_oy = -p * w, 0.0
                curr_ox, curr_oy = (1.0 - p) * w, 0.0
            elif d == 1:  # from left -> right
                prev_ox, prev_oy = p * w, 0.0
                curr_ox, curr_oy = -(1.0 - p) * w, 0.0
            elif d == 2:  # from bottom -> top
                prev_ox, prev_oy = 0.0, -p * h
                curr_ox, curr_oy = 0.0, (1.0 - p) * h
            else:  # from top -> bottom
                prev_ox, prev_oy = 0.0, p * h
                curr_ox, curr_oy = 0.0, -(1.0 - p) * h

            cr.save()
            cr.rectangle(prev_ox, prev_oy, w, h)
            cr.clip()
            self._draw_slide(cr, prev, w, h, now, offset_x=prev_ox, offset_y=prev_oy)
            cr.restore()

            cr.save()
            cr.rectangle(curr_ox, curr_oy, w, h)
            cr.clip()
            cr.set_source_rgb(0.0, 0.0, 0.0)
            cr.paint()
            self._draw_slide(cr, curr, w, h, now, offset_x=curr_ox, offset_y=curr_oy)
            cr.restore()

        elif kind == "push_cover":
            ep = _ease_out_cubic(raw_t)
            # Old photo recedes slightly and dims
            self._draw_slide(
                cr, prev, w, h, now, extra_scale=1.0 - 0.10 * ep, alpha=1.0 - 0.65 * ep
            )
            d = direction % 4
            if d == 0:
                curr_ox, curr_oy = (1.0 - ep) * w, 0.0
            elif d == 1:
                curr_ox, curr_oy = -(1.0 - ep) * w, 0.0
            elif d == 2:
                curr_ox, curr_oy = 0.0, (1.0 - ep) * h
            else:
                curr_ox, curr_oy = 0.0, -(1.0 - ep) * h

            cr.save()
            cr.rectangle(curr_ox, curr_oy, w, h)
            cr.clip()
            cr.set_source_rgb(0.0, 0.0, 0.0)
            cr.paint()
            self._draw_slide(cr, curr, w, h, now, offset_x=curr_ox, offset_y=curr_oy)
            cr.restore()

        elif kind == "wipe":
            self._draw_slide(cr, prev, w, h, now)
            cr.save()
            d = direction % 6
            if d == 0:  # left -> right
                cr.rectangle(0, 0, w * p, h)
            elif d == 1:  # right -> left
                cr.rectangle(w * (1.0 - p), 0, w * p, h)
            elif d == 2:  # top -> bottom
                cr.rectangle(0, 0, w, h * p)
            elif d == 3:  # bottom -> top
                cr.rectangle(0, h * (1.0 - p), w, h * p)
            elif d == 4:  # diagonal TL -> BR
                s = 2.0 * p
                cr.move_to(0, 0)
                cr.line_to(w * s, 0)
                cr.line_to(0, h * s)
                cr.close_path()
            else:  # diagonal TR -> BL
                s = 2.0 * p
                cr.move_to(w, 0)
                cr.line_to(w * (1.0 - s), 0)
                cr.line_to(w, h * s)
                cr.close_path()
            cr.clip()
            cr.set_source_rgb(0.0, 0.0, 0.0)
            cr.paint()
            self._draw_slide(cr, curr, w, h, now)
            cr.restore()

        elif kind == "iris":
            self._draw_slide(cr, prev, w, h, now)
            cx = w * 0.5
            cy = h * 0.5
            max_r = math.hypot(cx, cy) + 2.0
            cr.save()
            cr.arc(cx, cy, max_r * p, 0.0, math.tau)
            cr.clip()
            cr.set_source_rgb(0.0, 0.0, 0.0)
            cr.paint()
            self._draw_slide(cr, curr, w, h, now)
            cr.restore()

        elif kind == "blinds":
            self._draw_slide(cr, prev, w, h, now)
            horizontal = (direction % 2) == 0
            count = 10
            cr.save()
            for i in range(count):
                # Subtle progressive wave across slats
                delay = (i / max(1, count - 1)) * 0.25
                local_t = max(0.0, min(1.0, (raw_t - delay) / 0.75))
                lp = _ease_in_out_cubic(local_t)
                if lp <= 0.001:
                    continue
                if horizontal:
                    slat_h = h / count
                    y0 = i * slat_h
                    cr.rectangle(0, y0, w, slat_h * lp + 0.5)
                else:
                    slat_w = w / count
                    x0 = i * slat_w
                    cr.rectangle(x0, 0, slat_w * lp + 0.5, h)
            cr.clip()
            cr.set_source_rgb(0.0, 0.0, 0.0)
            cr.paint()
            self._draw_slide(cr, curr, w, h, now)
            cr.restore()

        elif kind == "tiles":
            self._draw_slide(cr, prev, w, h, now)
            cols = trans.spec.grid_cols
            rows = trans.spec.grid_rows
            tile_w = w / cols
            tile_h = h / rows
            delays = trans.spec.tile_delays
            cr.save()
            idx = 0
            for r in range(rows):
                cy = (r + 0.5) * tile_h
                for c in range(cols):
                    delay = delays[idx]
                    idx += 1
                    local_t = max(0.0, min(1.0, (raw_t - delay) / 0.45))
                    lp = _ease_out_cubic(local_t)
                    if lp <= 0.001:
                        continue
                    cx = (c + 0.5) * tile_w
                    rw = tile_w * lp + 0.8
                    rh = tile_h * lp + 0.8
                    cr.rectangle(cx - rw * 0.5, cy - rh * 0.5, rw, rh)
            cr.clip()
            cr.set_source_rgb(0.0, 0.0, 0.0)
            cr.paint()
            self._draw_slide(cr, curr, w, h, now)
            cr.restore()

        else:
            self._draw_slide(cr, prev, w, h, now, alpha=1.0 - p)
            self._draw_slide(cr, curr, w, h, now, alpha=p)

    def _draw_empty_message(self, cr: cairo.Context, w: int, h: int) -> None:
        if not self._empty_message:
            return
        layout = PangoCairo.create_layout(cr)
        layout.set_font_description(Pango.font_description_from_string("monospace 13"))
        layout.set_alignment(Pango.Alignment.CENTER)
        layout.set_text(self._empty_message, -1)
        _ink, logical = layout.get_pixel_extents()
        x = (w - logical.width) * 0.5
        y = (h - logical.height) * 0.5
        cr.set_source_rgba(0.65, 0.72, 0.68, 0.85)
        cr.move_to(x, y)
        PangoCairo.show_layout(cr, layout)

    def _draw_pause_indicator(self, cr: cairo.Context, w: int, h: int) -> None:
        margin = 28.0
        bar_w = 6.0
        bar_h = 20.0
        gap = 6.0
        x = w - margin - (bar_w * 2 + gap)
        y = h - margin - bar_h
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.35)
        cr.rectangle(x, y, bar_w, bar_h)
        cr.rectangle(x + bar_w + gap, y, bar_w, bar_h)
        cr.fill()

    def _on_draw(self, _widget: Gtk.Widget, cr: cairo.Context) -> bool:
        w = self.get_allocated_width()
        h = self.get_allocated_height()

        # Pure black OLED background
        cr.set_source_rgb(0.0, 0.0, 0.0)
        cr.paint()

        if w <= 1 or h <= 1:
            return False

        if self._empty_message is not None:
            self._draw_empty_message(cr, w, h)
            return False

        if self._current is None:
            return False

        now = self._pause_started_at if self._paused and self._pause_started_at else time.monotonic()

        if self._transition is not None and self._previous is not None:
            self._draw_transition(cr, self._previous, self._current, self._transition, w, h, now)
        else:
            self._draw_slide(cr, self._current, w, h, now)

        # OLED brightness cap: uniform black dimming veil preserves pure black #000000
        brightness = max(0.05, min(1.0, self._config.brightness))
        if brightness < 0.999:
            cr.set_source_rgba(0.0, 0.0, 0.0, 1.0 - brightness)
            cr.paint()

        if self._paused:
            self._draw_pause_indicator(cr, w, h)

        return False


def build_picture_views(
    config: PicturesConfig,
    monitor_sizes: list[tuple[int, int]],
) -> list[Gtk.Widget]:
    """Create one PicturesView per monitor (independent deck or mirrored)."""
    deck = PictureDeck(config.directory, recursive=config.recursive)
    views: list[Gtk.Widget] = []

    if config.mirror and len(monitor_sizes) > 1:
        coordinator = _MirroredCoordinator(deck=deck, config=config)
        for idx, (mw, mh) in enumerate(monitor_sizes):
            views.append(
                PicturesView(
                    deck=deck,
                    config=config,
                    initial_width=mw,
                    initial_height=mh,
                    coordinator=coordinator,
                    is_primary=(idx == 0),
                )
            )
        coordinator.start()
        return views

    for idx, (mw, mh) in enumerate(monitor_sizes):
        stagger = min(idx * 1.5, config.duration * 0.5) if len(monitor_sizes) > 1 else 0.0
        views.append(
            PicturesView(
                deck=deck,
                config=config,
                initial_width=mw,
                initial_height=mh,
                initial_delay=stagger,
            )
        )
    return views
