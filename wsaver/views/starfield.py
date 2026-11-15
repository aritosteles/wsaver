"""3D perspective starfield view with per-monitor stars/nebulae and cross-monitor comets/spaceships."""

from __future__ import annotations

from dataclasses import dataclass
import math
import os
from pathlib import Path
import random
import time

import cairo
import gi

gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GdkPixbuf, Gtk, GLib


_STAR_TINTS: list[tuple[float, float, float]] = [
    (1.00, 1.00, 1.00),  # pure white
    (0.86, 0.93, 1.00),  # cool blue-white
    (1.00, 0.95, 0.86),  # warm white
    (0.78, 0.88, 1.00),  # pale azure
]

_SUPPORTED_IMAGE_EXTS = {".svg", ".png", ".webp", ".jpg", ".jpeg", ".gif", ".avif"}


@dataclass
class _Sprite:
    name: str
    surface: cairo.ImageSurface
    width: int
    height: int


@dataclass
class _Star:
    x: float
    y: float
    z: float
    base_brightness: float
    twinkle_phase: float
    twinkle_speed: float
    twinkle_amp: float
    tint: tuple[float, float, float]


@dataclass
class _DeepSpaceObject:
    sprite: _Sprite
    dir_x: float
    dir_y: float
    start_dist: float
    end_dist: float
    z: float
    start_size: float
    end_size: float
    max_alpha: float


@dataclass
class _Comet:
    x: float
    y: float
    vx: float
    vy: float
    tail_length: float
    age: float
    max_age: float


@dataclass
class _Spaceship:
    sprite: _Sprite
    x: float
    y: float
    vx: float
    vy: float
    scale_start: float
    scale_end: float
    wobble_freq: float
    wobble_amp: float
    age: float
    max_age: float


def _load_sprites(subdir: str, max_dim: int) -> list[_Sprite]:
    """Load all image files from built-in and user asset directories into Cairo surfaces."""
    package_dir = Path(__file__).resolve().parent.parent
    xdg_data = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    search_dirs = [
        package_dir / "assets" / subdir,
        xdg_data / "wsaver" / subdir,
    ]

    sprites: list[_Sprite] = []
    for directory in search_dirs:
        if not directory.is_dir():
            continue
        for path in sorted(directory.iterdir()):
            if path.suffix.lower() not in _SUPPORTED_IMAGE_EXTS:
                continue
            try:
                pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(
                    str(path), max_dim, max_dim, True
                )
                if pixbuf is None:
                    continue
                w = pixbuf.get_width()
                h = pixbuf.get_height()
                surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
                ctx = cairo.Context(surface)
                Gdk.cairo_set_source_pixbuf(ctx, pixbuf, 0, 0)
                ctx.paint()
                sprites.append(_Sprite(name=path.stem, surface=surface, width=w, height=h))
            except Exception:
                continue
    return sprites


def _prerotate_sprite(sprite: _Sprite, angle: float) -> _Sprite:
    """Pre-rotate a sprite surface once at spawn time so per-frame drawing is axis-aligned SIMD."""
    dim = max(sprite.width, sprite.height)
    out = cairo.ImageSurface(cairo.FORMAT_ARGB32, dim, dim)
    ctx = cairo.Context(out)
    ctx.translate(dim * 0.5, dim * 0.5)
    ctx.rotate(angle)
    ctx.set_source_surface(sprite.surface, -sprite.width * 0.5, -sprite.height * 0.5)
    ctx.paint()
    return _Sprite(name=sprite.name, surface=out, width=dim, height=dim)


class StarfieldWorld:
    """Shared multi-monitor state for sprites, comets, and spaceships."""

    def __init__(self, total_width: int = 1920, total_height: int = 1080) -> None:
        self.total_width = max(1, total_width)
        self.total_height = max(1, total_height)
        self.deep_space_sprites = _load_sprites("deep_space", max_dim=560)
        self.ship_sprites = _load_sprites("ships", max_dim=260)

        self.comet: _Comet | None = None
        self.ship: _Spaceship | None = None
        self._next_comet_time: float = 0.0
        self._next_ship_time: float = 0.0
        self._last_update: float = 0.0
        self._started: bool = False

    def ensure_started(self, now: float) -> None:
        if not self._started:
            self._started = True
            self._last_update = now
            self._schedule_next_comet(now)
            self._schedule_next_ship(now, first=True)

    def _schedule_next_comet(self, now: float) -> None:
        self._next_comet_time = now + random.uniform(6.0, 14.0)

    def _schedule_next_ship(self, now: float, first: bool = False) -> None:
        delay = random.uniform(4.0, 9.0) if first else random.uniform(10.0, 22.0)
        self._next_ship_time = now + delay

    def _spawn_comet(self) -> _Comet:
        w, h = self.total_width, self.total_height
        start_x = random.uniform(w * 0.12, w * 0.88)
        start_y = random.uniform(h * 0.15, h * 0.85)
        angle = random.uniform(0.0, math.tau)
        speed = random.uniform(550.0, 900.0)
        vx = math.cos(angle) * speed
        vy = math.sin(angle) * speed
        tail_length = random.uniform(150.0, 260.0)
        max_age = random.uniform(1.6, 3.0)
        return _Comet(
            x=start_x,
            y=start_y,
            vx=vx,
            vy=vy,
            tail_length=tail_length,
            age=0.0,
            max_age=max_age,
        )

    def _spawn_ship(self) -> _Spaceship | None:
        if not self.ship_sprites:
            return None
        w, h = self.total_width, self.total_height
        sprite = random.choice(self.ship_sprites)
        from_left = random.choice([True, False])
        margin = 160.0
        start_x = -margin if from_left else w + margin
        end_x = w + margin if from_left else -margin

        start_y = random.uniform(h * 0.16, h * 0.84)
        end_y = random.uniform(h * 0.16, h * 0.84)
        max_dy = h * 0.45
        end_y = max(
            h * 0.12,
            min(h * 0.88, start_y + max(-max_dy, min(max_dy, end_y - start_y))),
        )

        speed = random.uniform(180.0, 290.0)
        dist = math.hypot(end_x - start_x, end_y - start_y)
        duration = max(3.5, dist / speed)
        vx = (end_x - start_x) / duration
        vy = (end_y - start_y) / duration

        scale_start = random.uniform(0.45, 0.82)
        scale_end = max(0.38, min(0.95, scale_start + random.uniform(-0.22, 0.25)))

        is_ufo = "ufo" in sprite.name.lower() or "saucer" in sprite.name.lower()
        return _Spaceship(
            sprite=sprite,
            x=start_x,
            y=start_y,
            vx=vx,
            vy=vy,
            scale_start=scale_start,
            scale_end=scale_end,
            wobble_freq=random.uniform(2.5, 4.0) if is_ufo else random.uniform(1.0, 1.8),
            wobble_amp=0.11 if is_ufo else 0.03,
            age=0.0,
            max_age=duration,
        )

    def update(self, now: float) -> None:
        """Advance shared comets and spaceships once per frame timestamp."""
        self.ensure_started(now)
        dt = now - self._last_update
        if dt <= 0.002:
            # Already updated by another monitor on this VSync tick
            return
        dt = min(0.05, dt)
        self._last_update = now

        w, h = self.total_width, self.total_height

        # Update or spawn comet across global desktop space
        if self.comet is not None:
            self.comet.age += dt
            self.comet.x += self.comet.vx * dt
            self.comet.y += self.comet.vy * dt
            margin = self.comet.tail_length + 50
            out_of_bounds = (
                self.comet.x < -margin
                or self.comet.x > w + margin
                or self.comet.y < -margin
                or self.comet.y > h + margin
            )
            if self.comet.age >= self.comet.max_age or out_of_bounds:
                self.comet = None
                self._schedule_next_comet(now)
        elif now >= self._next_comet_time:
            self.comet = self._spawn_comet()

        # Update or spawn spaceship across global desktop space
        if self.ship is not None:
            self.ship.age += dt
            self.ship.x += self.ship.vx * dt
            self.ship.y += self.ship.vy * dt
            if self.ship.age >= self.ship.max_age:
                self.ship = None
                self._schedule_next_ship(now, first=False)
        elif now >= self._next_ship_time:
            self.ship = self._spawn_ship()


class StarfieldView(Gtk.DrawingArea):
    """Per-monitor 3D starfield + nebulae with shared cross-monitor ships & comets."""

    DEEP_SPACE_COUNT = 1

    def __init__(
        self,
        world: StarfieldWorld | None = None,
        offset_x: int = 0,
        offset_y: int = 0,
        num_stars: int = 220,
        speed: float = 0.11,
    ) -> None:
        super().__init__()
        self._world = world if world is not None else StarfieldWorld()
        self._offset_x = offset_x
        self._offset_y = offset_y
        self._num_stars = num_stars
        self._speed = speed
        self._next_quadrant: int = random.randint(0, 3)

        self._stars: list[_Star] = [
            self._make_star(initial=True) for _ in range(num_stars)
        ]
        self._deep_objects: list[_DeepSpaceObject] = self._init_deep_objects()
        self._last_tick: float = 0.0
        self._tick_id: int | None = None

        self.connect("draw", self._on_draw)
        self.connect("map", self._on_map)
        self.connect("unmap", self._on_unmap)

    @staticmethod
    def _make_star(initial: bool = False) -> _Star:
        angle = random.uniform(0.0, math.tau)
        radius = random.uniform(0.015, 0.85)
        x = math.cos(angle) * radius
        y = math.sin(angle) * radius
        z = random.uniform(0.06, 1.0) if initial else random.uniform(0.88, 1.0)
        return _Star(
            x=x,
            y=y,
            z=z,
            base_brightness=random.uniform(0.55, 1.0),
            twinkle_phase=random.uniform(0.0, math.tau),
            twinkle_speed=random.uniform(1.5, 4.2),
            twinkle_amp=random.uniform(0.12, 0.28),
            tint=random.choice(_STAR_TINTS),
        )

    def _init_deep_objects(self) -> list[_DeepSpaceObject]:
        if not self._world.deep_space_sprites:
            return []
        return [self._make_deep_object(initial_z=random.uniform(1.0, 1.12))]

    def _make_deep_object(
        self, initial_z: float | None = None
    ) -> _DeepSpaceObject:
        raw_sprite = random.choice(self._world.deep_space_sprites)
        rotated_sprite = _prerotate_sprite(raw_sprite, random.uniform(0.0, math.tau))
        # Alternate quadrants around the screen so consecutive objects appear in different areas
        self._next_quadrant = (self._next_quadrant + random.choice((1, 2, 3))) % 4
        base_angle = self._next_quadrant * (math.pi * 0.5) + random.uniform(-0.45, 0.45)
        start_dist = random.uniform(0.42, 0.52)
        end_dist = random.uniform(1.22, 1.38)
        return _DeepSpaceObject(
            sprite=rotated_sprite,
            dir_x=math.cos(base_angle),
            dir_y=math.sin(base_angle),
            start_dist=start_dist,
            end_dist=end_dist,
            z=initial_z if initial_z is not None else random.uniform(1.05, 1.18),
            start_size=random.uniform(0.55, 0.72),
            end_size=random.uniform(2.30, 2.85),
            max_alpha=random.uniform(0.72, 0.90),
        )

    @staticmethod
    def _deep_object_geometry(
        obj: _DeepSpaceObject, cx: float, cy: float, min_dim: int
    ) -> tuple[float, float, float]:
        """Return (sx, sy, target_px) for a deep-space object at its current depth."""
        progress = max(0.0, 1.0 - obj.z)
        radial_t = progress ** 1.45
        dist = obj.start_dist + (obj.end_dist - obj.start_dist) * radial_t
        sx = cx + obj.dir_x * dist * cx
        sy = cy + obj.dir_y * dist * cy

        size_t = (progress ** 1.15) if progress <= 1.0 else (1.0 + (progress - 1.0) * 0.20)
        target_px = (obj.start_size + (obj.end_size - obj.start_size) * size_t) * min_dim
        return sx, sy, target_px

    def _on_map(self, _widget: Gtk.Widget) -> None:
        now = time.monotonic()
        self._last_tick = now
        self._world.ensure_started(now)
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
        if width <= 1 or height <= 1:
            return GLib.SOURCE_CONTINUE

        cx = width * 0.5
        cy = height * 0.5
        scale = max(width, height) * 0.65
        min_dim = min(width, height)

        # Update per-monitor deep-space galaxies & nebulae
        deep_speed = self._speed * 0.09
        for i, obj in enumerate(self._deep_objects):
            obj.z -= deep_speed * dt

            if obj.z > 1.0:
                continue

            sx, sy, target_px = self._deep_object_geometry(obj, cx, cy, min_dim)
            rendered_radius = target_px * 0.52

            if (
                sx + rendered_radius < -40
                or sx - rendered_radius > width + 40
                or sy + rendered_radius < -40
                or sy - rendered_radius > height + 40
            ):
                self._deep_objects[i] = self._make_deep_object()

        # Update per-monitor foreground/midground stars
        for i, star in enumerate(self._stars):
            star.z -= self._speed * dt
            star.twinkle_phase = (star.twinkle_phase + star.twinkle_speed * dt) % math.tau

            if star.z <= 0.03:
                self._stars[i] = self._make_star(initial=False)
                continue

            sx = cx + (star.x / star.z) * scale
            sy = cy + (star.y / star.z) * scale
            if sx < -10 or sx > width + 10 or sy < -10 or sy > height + 10:
                self._stars[i] = self._make_star(initial=False)

        # Advance shared cross-monitor world (comets & spaceships)
        self._world.update(now)

        self.queue_draw()
        return GLib.SOURCE_CONTINUE

    def _on_draw(self, _widget: Gtk.Widget, cr: cairo.Context) -> bool:
        width = self.get_allocated_width()
        height = self.get_allocated_height()

        # Pure black background (OLED pixels off)
        cr.set_source_rgb(0.0, 0.0, 0.0)
        cr.paint()

        if width <= 1 or height <= 1:
            return False

        cx = width * 0.5
        cy = height * 0.5
        scale = max(width, height) * 0.65
        min_dim = min(width, height)

        # 1. Draw per-monitor distant galaxies and nebulae
        for obj in sorted(self._deep_objects, key=lambda o: o.z, reverse=True):
            self._draw_deep_object(cr, obj, cx, cy, min_dim)

        # 2. Draw per-monitor stars
        for star in self._stars:
            sx = cx + (star.x / star.z) * scale
            sy = cy + (star.y / star.z) * scale

            depth_factor = max(0.0, min(1.0, (1.0 - star.z) / 0.88))
            twinkle = 1.0 + math.sin(star.twinkle_phase) * star.twinkle_amp
            alpha = max(0.05, min(1.0, star.base_brightness * depth_factor * twinkle))

            radius = 0.65 + (1.0 - star.z) * 1.9
            r, g, b = star.tint

            cr.set_source_rgba(r, g, b, alpha)
            cr.arc(sx, sy, radius, 0.0, math.tau)
            cr.fill()

        # 3. Draw shared comet & spaceship offset by this monitor's global position
        if self._world.comet is not None or self._world.ship is not None:
            cr.save()
            cr.translate(-self._offset_x, -self._offset_y)
            if self._world.comet is not None:
                self._draw_comet(cr, self._world.comet)
            if self._world.ship is not None:
                self._draw_ship(cr, self._world.ship)
            cr.restore()

        return False

    @staticmethod
    def _draw_deep_object(
        cr: cairo.Context,
        obj: _DeepSpaceObject,
        cx: float,
        cy: float,
        min_dim: int,
    ) -> None:
        if obj.z >= 1.0:
            return

        if obj.z > 0.55:
            linear = max(0.0, min(1.0, (1.0 - obj.z) / 0.45))
            fade = linear * linear
        else:
            fade = 1.0

        alpha = obj.max_alpha * fade
        if alpha <= 0.005:
            return

        sx, sy, target_px = StarfieldView._deep_object_geometry(obj, cx, cy, min_dim)
        sprite_max = max(1, obj.sprite.width, obj.sprite.height)
        img_scale = target_px / sprite_max

        cr.save()
        cr.translate(sx, sy)
        cr.scale(img_scale, img_scale)
        cr.set_source_surface(
            obj.sprite.surface,
            -obj.sprite.width * 0.5,
            -obj.sprite.height * 0.5,
        )
        cr.paint_with_alpha(alpha)
        cr.restore()

    @staticmethod
    def _draw_ship(cr: cairo.Context, ship: _Spaceship) -> None:
        progress = max(0.0, min(1.0, ship.age / max(0.001, ship.max_age)))
        cur_scale = ship.scale_start + (ship.scale_end - ship.scale_start) * progress

        bob_y = math.sin(ship.age * ship.wobble_freq) * 6.0
        wobble_angle = math.sin(ship.age * ship.wobble_freq) * ship.wobble_amp
        pitch_angle = math.atan2(ship.vy, abs(ship.vx)) * 0.65

        cr.save()
        cr.translate(ship.x, ship.y + bob_y)
        if ship.vx < 0:
            cr.scale(-cur_scale, cur_scale)
            cr.rotate(-pitch_angle + wobble_angle)
        else:
            cr.scale(cur_scale, cur_scale)
            cr.rotate(pitch_angle + wobble_angle)

        cr.set_source_surface(
            ship.sprite.surface,
            -ship.sprite.width * 0.5,
            -ship.sprite.height * 0.5,
        )
        cr.paint_with_alpha(0.95)
        cr.restore()

    @staticmethod
    def _draw_comet(cr: cairo.Context, comet: _Comet) -> None:
        progress = comet.age / max(0.001, comet.max_age)
        if progress < 0.2:
            alpha = progress / 0.2
        elif progress > 0.65:
            alpha = max(0.0, (1.0 - progress) / 0.35)
        else:
            alpha = 1.0

        speed = math.hypot(comet.vx, comet.vy)
        if speed <= 1e-3 or alpha <= 0.01:
            return

        dir_x = comet.vx / speed
        dir_y = comet.vy / speed
        tail_x = comet.x - dir_x * comet.tail_length
        tail_y = comet.y - dir_y * comet.tail_length

        grad = cairo.LinearGradient(comet.x, comet.y, tail_x, tail_y)
        grad.add_color_stop_rgba(0.0, 0.92, 0.98, 1.0, 0.95 * alpha)
        grad.add_color_stop_rgba(0.3, 0.55, 0.85, 1.0, 0.45 * alpha)
        grad.add_color_stop_rgba(1.0, 0.20, 0.55, 1.0, 0.0)

        cr.save()
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_width(2.6)
        cr.set_source(grad)
        cr.move_to(comet.x, comet.y)
        cr.line_to(tail_x, tail_y)
        cr.stroke()

        halo = cairo.RadialGradient(comet.x, comet.y, 0.5, comet.x, comet.y, 7.0)
        halo.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 1.0 * alpha)
        halo.add_color_stop_rgba(0.4, 0.7, 0.92, 1.0, 0.55 * alpha)
        halo.add_color_stop_rgba(1.0, 0.3, 0.7, 1.0, 0.0)
        cr.set_source(halo)
        cr.arc(comet.x, comet.y, 7.0, 0.0, math.tau)
        cr.fill()
        cr.restore()
