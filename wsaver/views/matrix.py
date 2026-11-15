"""Matrix digital rain screensaver view."""

from __future__ import annotations

from dataclasses import dataclass
import random
import time

import cairo
import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, Gtk, GLib, Pango, PangoCairo


# Candidate characters: half-width Katakana + digits + Matrix symbols + Greek/Latin
_CANDIDATE_CHARS: str = (
    "ｦｱｳｴｵｶｷｹｺｻｼｽｾｿﾀﾂﾃﾅﾆﾇﾈﾊﾋﾎﾏﾐﾑﾒﾓﾔﾕﾗﾘﾜ"
    "0123456789"
    "Z:.\"=*+-<>¦|"
    "ΛΔΘΞΠΣΦΨΩ"
)

# Color tiers from head (tier 0) down to dim tail (tier 9): (r, g, b, alpha)
_COLOR_TIERS: tuple[tuple[float, float, float, float], ...] = (
    (0.86, 1.00, 0.90, 0.98),  # 0: glowing white-mint head
    (0.22, 0.98, 0.40, 0.92),  # 1: bright phosphor green
    (0.05, 0.88, 0.28, 0.84),  # 2
    (0.00, 0.80, 0.24, 0.72),  # 3
    (0.00, 0.75, 0.22, 0.58),  # 4
    (0.00, 0.70, 0.20, 0.45),  # 5
    (0.00, 0.65, 0.18, 0.33),  # 6
    (0.00, 0.60, 0.16, 0.22),  # 7
    (0.00, 0.55, 0.14, 0.13),  # 8
    (0.00, 0.50, 0.12, 0.07),  # 9: faint tail tip
)


def _build_glyph_table(
    cell_w: int, cell_h: int, font_desc_str: str
) -> list[list[cairo.ImageSurface]]:
    """Pre-render valid characters via Pango across all color tiers into ARGB32 surfaces."""
    font_desc = Pango.font_description_from_string(font_desc_str)
    # table[tier_idx][glyph_idx] -> cairo.ImageSurface
    table: list[list[cairo.ImageSurface]] = [[] for _ in _COLOR_TIERS]

    for ch in _CANDIDATE_CHARS:
        # Check once if installed system fonts have a real glyph (no tofu squares)
        probe = cairo.ImageSurface(cairo.FORMAT_ARGB32, cell_w, cell_h)
        probe_cr = cairo.Context(probe)
        probe_layout = PangoCairo.create_layout(probe_cr)
        probe_layout.set_font_description(font_desc)
        probe_layout.set_text(ch, -1)
        if probe_layout.get_unknown_glyphs_count() > 0:
            continue
        ink_rect, logical_rect = probe_layout.get_pixel_extents()
        if ink_rect.width <= 0 or ink_rect.height <= 0:
            continue

        x = (cell_w - logical_rect.width) * 0.5
        y = (cell_h - logical_rect.height) * 0.5

        for tier_idx, (r, g, b, a) in enumerate(_COLOR_TIERS):
            surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, cell_w, cell_h)
            cr = cairo.Context(surface)
            layout = PangoCairo.create_layout(cr)
            layout.set_font_description(font_desc)
            layout.set_text(ch, -1)
            cr.set_source_rgba(r, g, b, a)
            cr.move_to(x, y)
            PangoCairo.show_layout(cr, layout)
            table[tier_idx].append(surface)

    return table


@dataclass
class _DropStream:
    col_x: int
    head_row: float
    speed: float
    trail_len: int
    dim_offset: int

    def respawn(self, rows: int) -> None:
        self.trail_len = random.randint(18, max(24, min(46, rows - 2)))
        self.speed = random.uniform(9.0, 25.0)
        self.dim_offset = random.choice((0, 0, 1, 2))
        self.head_row = -random.uniform(1.0, 14.0)


class MatrixRainView(Gtk.DrawingArea):
    """Per-monitor Matrix digital rain animation on a pure black OLED background."""

    CELL_WIDTH = 15
    CELL_HEIGHT = 17
    FONT_DESC = "monospace bold 11"
    STREAMS_PER_COL = 2

    _glyph_table: list[list[cairo.ImageSurface]] | None = None

    def __init__(self) -> None:
        super().__init__()
        if MatrixRainView._glyph_table is None:
            MatrixRainView._glyph_table = _build_glyph_table(
                self.CELL_WIDTH, self.CELL_HEIGHT, self.FONT_DESC
            )
        self._table: list[list[cairo.ImageSurface]] = MatrixRainView._glyph_table
        self._num_glyphs: int = len(self._table[0]) if self._table else 0

        self._columns: list[list[_DropStream]] = []
        self._col_glyphs: list[list[int]] = []
        self._grid_cols: int = 0
        self._grid_rows: int = 0
        self._last_tick: float = 0.0
        self._tick_id: int | None = None

        self.connect("draw", self._on_draw)
        self.connect("map", self._on_map)
        self.connect("unmap", self._on_unmap)

    def _sync_grid(self, width: int, height: int) -> None:
        cols = max(1, width // self.CELL_WIDTH)
        rows = max(12, (height // self.CELL_HEIGHT) + 2)

        if cols != self._grid_cols or rows != self._grid_rows:
            self._columns = []
            self._col_glyphs = []
            span = (rows + 30) / self.STREAMS_PER_COL

            for c in range(cols):
                col_x = c * self.CELL_WIDTH
                drops: list[_DropStream] = []
                for s in range(self.STREAMS_PER_COL):
                    drop = _DropStream(
                        col_x=col_x,
                        head_row=0.0,
                        speed=14.0,
                        trail_len=28,
                        dim_offset=0,
                    )
                    drop.respawn(rows)
                    drop.head_row = random.uniform(-8.0, rows + 22.0) - s * span * 0.5
                    drops.append(drop)
                self._columns.append(drops)
                self._col_glyphs.append(
                    [random.randrange(self._num_glyphs) for _ in range(rows)]
                )

            self._grid_cols = cols
            self._grid_rows = rows

    def _on_map(self, _widget: Gtk.Widget) -> None:
        self._last_tick = 0.0
        if self._tick_id is None:
            self._tick_id = self.add_tick_callback(self._on_frame_tick)

    def _on_unmap(self, _widget: Gtk.Widget) -> None:
        if self._tick_id is not None:
            self.remove_tick_callback(self._tick_id)
            self._tick_id = None

    def _on_frame_tick(
        self, _widget: Gtk.Widget, frame_clock: Gdk.FrameClock
    ) -> bool:
        frame_time_us = frame_clock.get_frame_time()
        now = frame_time_us / 1_000_000.0 if frame_time_us > 0 else time.monotonic()
        if self._last_tick <= 0.0:
            self._last_tick = now
        dt = min(0.05, max(0.001, now - self._last_tick))
        self._last_tick = now

        width = self.get_allocated_width()
        height = self.get_allocated_height()
        if width <= 1 or height <= 1 or self._num_glyphs == 0:
            return GLib.SOURCE_CONTINUE

        self._sync_grid(width, height)
        rows = self._grid_rows
        num_glyphs = self._num_glyphs

        for c, drops in enumerate(self._columns):
            glyph_col = self._col_glyphs[c]
            if random.random() < 0.45:
                glyph_col[random.randrange(rows)] = random.randrange(num_glyphs)

            for drop in drops:
                old_head = int(drop.head_row)
                drop.head_row += drop.speed * dt
                new_head = int(drop.head_row)

                if new_head != old_head and 0 <= new_head < rows:
                    glyph_col[new_head] = random.randrange(num_glyphs)

                if drop.head_row - drop.trail_len > rows:
                    drop.respawn(rows)

        self.queue_draw()
        return GLib.SOURCE_CONTINUE

    def _on_draw(self, _widget: Gtk.Widget, cr: cairo.Context) -> bool:
        width = self.get_allocated_width()
        height = self.get_allocated_height()

        # Pure black background (OLED pixels off)
        cr.set_source_rgb(0.0, 0.0, 0.0)
        cr.paint()

        if width <= 1 or height <= 1 or self._num_glyphs == 0:
            return False

        self._sync_grid(width, height)

        cell_w = self.CELL_WIDTH
        cell_h = self.CELL_HEIGHT
        rows = self._grid_rows
        table = self._table
        max_tier = len(table) - 1
        trail_tiers = max_tier - 2  # tiers 2..max_tier

        for c, drops in enumerate(self._columns):
            glyph_col = self._col_glyphs[c]
            for drop in drops:
                head_idx = int(drop.head_row)
                start_row = max(0, head_idx - drop.trail_len)
                end_row = min(rows - 1, head_idx)
                if end_row < start_row:
                    continue

                x = drop.col_x
                dim = drop.dim_offset
                inv_len = 1.0 / max(1, drop.trail_len)

                for r in range(start_row, end_row + 1):
                    dist_from_head = head_idx - r
                    if dist_from_head == 0:
                        tier = min(max_tier, dim)
                    elif dist_from_head <= 2:
                        tier = min(max_tier, 1 + dim)
                    else:
                        frac = dist_from_head * inv_len
                        tier = min(max_tier, 2 + dim + int(frac * trail_tiers))

                    y = r * cell_h
                    cr.set_source_surface(table[tier][glyph_col[r]], x, y)
                    cr.rectangle(x, y, cell_w, cell_h)
                    cr.fill()

        return False
