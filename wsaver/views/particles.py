"""OLED-safe glowing particle screensaver with constellation, swarm, and fireflies styles."""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field
import math
import random
import time

import cairo
import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk

from wsaver.config import ParticlesConfig


PARTICLE_STYLES: tuple[str, ...] = ("constellation", "swarm", "fireflies")
STYLE_CHOICES: tuple[str, ...] = (*PARTICLE_STYLES, "random")

PALETTES: dict[str, tuple[tuple[float, float, float], ...]] = {
    "aurora": (
        (0.20, 0.95, 0.85),  # aqua-mint
        (0.28, 0.72, 1.00),  # sky cyan
        (0.58, 0.45, 1.00),  # soft violet
        (0.35, 0.98, 0.62),  # emerald glow
    ),
    "ember": (
        (1.00, 0.78, 0.28),  # warm gold
        (1.00, 0.52, 0.18),  # amber orange
        (0.98, 0.32, 0.22),  # coral ember
        (1.00, 0.90, 0.55),  # pale spark
    ),
    "ocean": (
        (0.12, 0.85, 0.98),  # bright cyan
        (0.15, 0.55, 0.98),  # deep azure
        (0.28, 0.96, 0.80),  # seafoam
        (0.48, 0.78, 1.00),  # ice blue
    ),
    "cyber": (
        (1.00, 0.22, 0.72),  # neon magenta
        (0.15, 0.95, 1.00),  # electric cyan
        (0.68, 0.30, 1.00),  # ultraviolet
        (1.00, 0.48, 0.85),  # hot pink
    ),
    "mono": (
        (0.95, 0.97, 1.00),  # cool white
        (0.76, 0.84, 0.95),  # silver-blue
        (0.98, 0.94, 0.88),  # warm pearl
        (0.65, 0.74, 0.88),  # muted slate
    ),
}
PALETTE_CHOICES: tuple[str, ...] = (*PALETTES.keys(), "random")

_SPRITE_SIZE = 48
_SPRITE_HALF = _SPRITE_SIZE * 0.5
_REF_AREA = 1920.0 * 1080.0


def _make_glow_sprite(r: float, g: float, b: float) -> cairo.ImageSurface:
    """Pre-render a soft radial glow sprite into an ARGB32 Cairo surface."""
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, _SPRITE_SIZE, _SPRITE_SIZE)
    cr = cairo.Context(surface)
    cx = _SPRITE_HALF
    cy = _SPRITE_HALF

    grad = cairo.RadialGradient(cx, cy, 0.0, cx, cy, _SPRITE_HALF)
    # Bright slightly desaturated core fading into a rich colored halo
    core_r = min(1.0, r * 0.55 + 0.45)
    core_g = min(1.0, g * 0.55 + 0.45)
    core_b = min(1.0, b * 0.55 + 0.45)
    grad.add_color_stop_rgba(0.00, core_r, core_g, core_b, 1.0)
    grad.add_color_stop_rgba(0.18, r, g, b, 0.85)
    grad.add_color_stop_rgba(0.45, r, g, b, 0.30)
    grad.add_color_stop_rgba(0.75, r, g, b, 0.07)
    grad.add_color_stop_rgba(1.00, r, g, b, 0.00)

    cr.set_source(grad)
    cr.arc(cx, cy, _SPRITE_HALF, 0.0, math.tau)
    cr.fill()
    return surface


@dataclass
class _Particle:
    x: float
    y: float
    vx: float
    vy: float
    radius: float
    color_idx: int
    depth: float
    phase: float
    pulse_speed: float
    wander_phase: float
    wander_freq: float
    trail: deque[tuple[float, float]] = field(default_factory=deque)


@dataclass
class _Attractor:
    x: float
    y: float
    base_x: float
    base_y: float
    amp_x: float
    amp_y: float
    freq_x: float
    freq_y: float
    phase_x: float
    phase_y: float
    swirl_dir: float
    strength: float


class ParticlesWorld:
    """Shared particle simulation spanning all connected monitors."""

    def __init__(
        self,
        total_width: int,
        total_height: int,
        config: ParticlesConfig | None = None,
    ) -> None:
        self.total_width: int = max(1, total_width)
        self.total_height: int = max(1, total_height)
        self.config: ParticlesConfig = config or ParticlesConfig()

        # Resolve 'random' style and palette once per activation
        if self.config.style in PARTICLE_STYLES:
            self.style: str = self.config.style
        else:
            self.style = random.choice(PARTICLE_STYLES)

        if self.config.palette in PALETTES:
            self.palette_name: str = self.config.palette
        else:
            self.palette_name = random.choice(tuple(PALETTES.keys()))

        self.colors: tuple[tuple[float, float, float], ...] = PALETTES[self.palette_name]
        self.sprites: list[cairo.ImageSurface] = [
            _make_glow_sprite(r, g, b) for r, g, b in self.colors
        ]

        self.speed: float = max(0.1, min(5.0, float(self.config.speed)))
        self.brightness: float = max(0.1, min(1.0, float(self.config.brightness)))
        self.link_distance: float = max(40.0, min(400.0, float(self.config.link_distance)))
        self.trails: bool = bool(self.config.trails)

        self.particles: list[_Particle] = []
        self.attractors: list[_Attractor] = []
        self.links: list[tuple[int, int, float]] = []
        self.link_counts: list[int] = []

        self._elapsed: float = 0.0
        self._last_update: float = 0.0
        self._trail_accum: float = 0.0

        self._init_simulation()

    def _default_count(self) -> int:
        area_scale = max(0.5, (self.total_width * self.total_height) / _REF_AREA)
        if self.style == "constellation":
            base = 115
        elif self.style == "swarm":
            base = 220
        else:  # fireflies
            base = 140
        return max(25, min(600, int(round(base * area_scale))))

    def _trail_capacity(self) -> int:
        if not self.trails:
            return 0
        if self.style == "swarm":
            return 14
        if self.style == "fireflies":
            return 7
        return 0

    def _init_simulation(self) -> None:
        count = (
            max(10, min(1000, int(self.config.count)))
            if self.config.count is not None and self.config.count > 0
            else self._default_count()
        )
        trail_cap = self._trail_capacity()
        w = float(self.total_width)
        h = float(self.total_height)
        num_colors = len(self.colors)

        if self.style == "swarm":
            self.attractors = self._build_attractors(w, h)

        self.particles = []
        for _ in range(count):
            depth = random.uniform(0.38, 1.0)
            color_idx = random.randrange(num_colors)
            x = random.uniform(0.0, w)
            y = random.uniform(0.0, h)

            if self.style == "constellation":
                angle = random.uniform(0.0, math.tau)
                spd = random.uniform(14.0, 42.0) * depth
                vx = math.cos(angle) * spd
                vy = math.sin(angle) * spd
                radius = random.uniform(4.5, 9.5) * (0.65 + 0.35 * depth)
                pulse_speed = random.uniform(0.7, 1.9)
            elif self.style == "swarm":
                angle = random.uniform(0.0, math.tau)
                spd = random.uniform(35.0, 95.0) * depth
                vx = math.cos(angle) * spd
                vy = math.sin(angle) * spd
                radius = random.uniform(3.5, 7.5) * (0.6 + 0.4 * depth)
                pulse_speed = random.uniform(1.0, 2.4)
            else:  # fireflies
                vx = random.uniform(-14.0, 14.0) * depth
                vy = -random.uniform(10.0, 32.0) * depth
                radius = random.uniform(6.0, 14.5) * (0.55 + 0.45 * depth)
                pulse_speed = random.uniform(0.55, 1.45)

            self.particles.append(
                _Particle(
                    x=x,
                    y=y,
                    vx=vx,
                    vy=vy,
                    radius=radius,
                    color_idx=color_idx,
                    depth=depth,
                    phase=random.uniform(0.0, math.tau),
                    pulse_speed=pulse_speed,
                    wander_phase=random.uniform(0.0, math.tau),
                    wander_freq=random.uniform(0.35, 1.1),
                    trail=deque(maxlen=trail_cap),
                )
            )

        self.link_counts = [0] * len(self.particles)
        if self.style == "constellation":
            self._rebuild_links()

    @staticmethod
    def _build_attractors(w: float, h: float) -> list[_Attractor]:
        num = 3
        attractors: list[_Attractor] = []
        for i in range(num):
            frac = (i + 0.5) / num
            attractors.append(
                _Attractor(
                    x=w * frac,
                    y=h * 0.5,
                    base_x=w * (0.22 + 0.56 * frac),
                    base_y=h * random.uniform(0.35, 0.65),
                    amp_x=w * random.uniform(0.16, 0.30),
                    amp_y=h * random.uniform(0.20, 0.34),
                    freq_x=random.uniform(0.09, 0.17),
                    freq_y=random.uniform(0.08, 0.15),
                    phase_x=random.uniform(0.0, math.tau),
                    phase_y=random.uniform(0.0, math.tau),
                    swirl_dir=1.0 if i % 2 == 0 else -1.0,
                    strength=random.uniform(65.0, 105.0),
                )
            )
        return attractors

    def update(self, now: float) -> None:
        """Advance the shared simulation once per frame across all monitors."""
        if self._last_update <= 0.0:
            self._last_update = now
            return

        dt = now - self._last_update
        if dt < 0.004:
            # Another monitor's tick callback already stepped this frame
            return

        dt = min(0.05, dt)
        self._last_update = now
        sim_dt = dt * self.speed
        self._elapsed += sim_dt

        record_trail = False
        if self._trail_capacity() > 0:
            self._trail_accum += dt
            if self._trail_accum >= 0.022:
                self._trail_accum = 0.0
                record_trail = True

        if self.style == "constellation":
            self._step_constellation(sim_dt)
        elif self.style == "swarm":
            self._step_swarm(sim_dt, record_trail)
        else:
            self._step_fireflies(sim_dt, record_trail)

    def _step_constellation(self, dt: float) -> None:
        w = float(self.total_width)
        h = float(self.total_height)
        margin = 24.0
        t = self._elapsed

        for p in self.particles:
            p.phase += p.pulse_speed * dt
            # Subtle organic drift so trajectories gently curve over time
            drift_angle = p.wander_phase + t * p.wander_freq
            p.vx += math.cos(drift_angle) * 4.5 * dt
            p.vy += math.sin(drift_angle) * 4.5 * dt

            # Soft speed clamp
            spd = math.hypot(p.vx, p.vy)
            max_spd = 46.0 * p.depth
            min_spd = 10.0 * p.depth
            if spd > max_spd:
                scale = max_spd / spd
                p.vx *= scale
                p.vy *= scale
            elif spd < min_spd and spd > 1e-4:
                scale = min_spd / spd
                p.vx *= scale
                p.vy *= scale

            p.x += p.vx * dt
            p.y += p.vy * dt

            if p.x < -margin:
                p.x += w + margin * 2.0
            elif p.x > w + margin:
                p.x -= w + margin * 2.0

            if p.y < -margin:
                p.y += h + margin * 2.0
            elif p.y > h + margin:
                p.y -= h + margin * 2.0

        self._rebuild_links()

    def _rebuild_links(self) -> None:
        """Use a spatial hash grid to find nearby particle pairs in ~O(N) time."""
        cell_size = self.link_distance
        inv_cell = 1.0 / cell_size
        max_dist_sq = cell_size * cell_size
        inv_max_dist = 1.0 / cell_size

        grid: dict[tuple[int, int], list[int]] = defaultdict(list)
        particles = self.particles
        for idx, p in enumerate(particles):
            gx = int(math.floor(p.x * inv_cell))
            gy = int(math.floor(p.y * inv_cell))
            grid[(gx, gy)].append(idx)

        links: list[tuple[int, int, float]] = []
        counts = [0] * len(particles)

        for (gx, gy), bucket in grid.items():
            # Pairs within the same cell
            n = len(bucket)
            for a_pos in range(n):
                i = bucket[a_pos]
                pi = particles[i]
                for b_pos in range(a_pos + 1, n):
                    j = bucket[b_pos]
                    pj = particles[j]
                    dx = pi.x - pj.x
                    dy = pi.y - pj.y
                    d2 = dx * dx + dy * dy
                    if d2 < max_dist_sq:
                        strength = 1.0 - math.sqrt(d2) * inv_max_dist
                        links.append((i, j, strength * strength))
                        counts[i] += 1
                        counts[j] += 1

            # Pairs with the 4 forward neighbor cells (avoids duplicate checks)
            for nx, ny in ((gx + 1, gy), (gx - 1, gy + 1), (gx, gy + 1), (gx + 1, gy + 1)):
                neighbor = grid.get((nx, ny))
                if not neighbor:
                    continue
                for i in bucket:
                    pi = particles[i]
                    for j in neighbor:
                        pj = particles[j]
                        dx = pi.x - pj.x
                        dy = pi.y - pj.y
                        d2 = dx * dx + dy * dy
                        if d2 < max_dist_sq:
                            strength = 1.0 - math.sqrt(d2) * inv_max_dist
                            links.append((i, j, strength * strength))
                            counts[i] += 1
                            counts[j] += 1

        self.links = links
        self.link_counts = counts

    def _step_swarm(self, dt: float, record_trail: bool) -> None:
        w = float(self.total_width)
        h = float(self.total_height)
        t = self._elapsed
        margin = 32.0

        # Move wandering attractors smoothly so no region stays static (OLED-safe)
        for att in self.attractors:
            att.x = att.base_x + math.sin(t * att.freq_x + att.phase_x) * att.amp_x
            att.y = att.base_y + math.cos(t * att.freq_y + att.phase_y) * att.amp_y

        damping = math.pow(0.985, dt * 60.0)
        flow_scale = 0.0022

        for p in self.particles:
            p.phase += p.pulse_speed * dt
            ax = 0.0
            ay = 0.0

            for att in self.attractors:
                dx = att.x - p.x
                dy = att.y - p.y
                dist_sq = dx * dx + dy * dy + 1600.0
                dist = math.sqrt(dist_sq)
                inv_dist = 1.0 / dist

                # Gentle pull + tangential swirl; soft core repulsion prevents bright clumping
                pull = (att.strength * 140.0) / dist_sq
                if dist < 95.0:
                    pull -= (95.0 - dist) * 1.4
                swirl = (att.strength * 125.0 * att.swirl_dir) / (dist + 60.0)

                nx = dx * inv_dist
                ny = dy * inv_dist
                ax += nx * pull - ny * swirl
                ay += ny * pull + nx * swirl

            # Smooth curl-like background flow field
            flow_angle = (
                math.sin(p.x * flow_scale + t * 0.25)
                + math.cos(p.y * flow_scale - t * 0.21)
            ) * math.pi
            ax += math.cos(flow_angle) * 28.0
            ay += math.sin(flow_angle) * 28.0

            p.vx = (p.vx + ax * dt) * damping
            p.vy = (p.vy + ay * dt) * damping

            spd = math.hypot(p.vx, p.vy)
            max_spd = 195.0 * (0.65 + 0.35 * p.depth)
            if spd > max_spd:
                scale = max_spd / spd
                p.vx *= scale
                p.vy *= scale

            p.x += p.vx * dt
            p.y += p.vy * dt

            wrapped = False
            if p.x < -margin:
                p.x += w + margin * 2.0
                wrapped = True
            elif p.x > w + margin:
                p.x -= w + margin * 2.0
                wrapped = True

            if p.y < -margin:
                p.y += h + margin * 2.0
                wrapped = True
            elif p.y > h + margin:
                p.y -= h + margin * 2.0
                wrapped = True

            if wrapped:
                p.trail.clear()
            elif record_trail:
                p.trail.append((p.x, p.y))

    def _step_fireflies(self, dt: float, record_trail: bool) -> None:
        w = float(self.total_width)
        h = float(self.total_height)
        t = self._elapsed
        margin = 28.0

        for p in self.particles:
            p.phase += p.pulse_speed * dt
            # Gentle horizontal sway + subtle vertical bobbing
            sway_x = math.sin(t * p.wander_freq + p.wander_phase) * 24.0 * p.depth
            sway_y = math.cos(t * p.wander_freq * 0.7 + p.wander_phase) * 8.0 * p.depth

            p.x += (p.vx + sway_x) * dt
            p.y += (p.vy + sway_y) * dt

            wrapped = False
            if p.x < -margin:
                p.x += w + margin * 2.0
                wrapped = True
            elif p.x > w + margin:
                p.x -= w + margin * 2.0
                wrapped = True

            if p.y < -margin:
                p.y = h + margin
                p.x = random.uniform(0.0, w)
                wrapped = True
            elif p.y > h + margin:
                p.y = -margin
                wrapped = True

            if wrapped:
                p.trail.clear()
            elif record_trail:
                p.trail.append((p.x, p.y))


class ParticlesView(Gtk.DrawingArea):
    """Per-monitor GTK viewport rendering a slice of the shared ParticlesWorld."""

    def __init__(
        self,
        world: ParticlesWorld,
        offset_x: int = 0,
        offset_y: int = 0,
    ) -> None:
        super().__init__()
        self._world: ParticlesWorld = world
        self._offset_x: int = offset_x
        self._offset_y: int = offset_y
        self._tick_id: int | None = None

        self.connect("draw", self._on_draw)
        self.connect("map", self._on_map)
        self.connect("unmap", self._on_unmap)

    def _on_map(self, _widget: Gtk.Widget) -> None:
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

        world = self._world
        ox = self._offset_x
        oy = self._offset_y
        brightness = world.brightness
        colors = world.colors
        sprites = world.sprites
        particles = world.particles

        min_x = ox - 40.0
        max_x = ox + width + 40.0
        min_y = oy - 40.0
        max_y = oy + height + 40.0

        cr.save()
        cr.translate(-ox, -oy)
        cr.set_operator(cairo.OPERATOR_ADD)

        # 1. Constellation connecting edges
        if world.style == "constellation" and world.links:
            edge_min_x = ox - world.link_distance
            edge_max_x = ox + width + world.link_distance
            edge_min_y = oy - world.link_distance
            edge_max_y = oy + height + world.link_distance

            cr.set_line_width(1.1)
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            for i, j, strength in world.links:
                pi = particles[i]
                pj = particles[j]
                if (
                    (pi.x < edge_min_x and pj.x < edge_min_x)
                    or (pi.x > edge_max_x and pj.x > edge_max_x)
                    or (pi.y < edge_min_y and pj.y < edge_min_y)
                    or (pi.y > edge_max_y and pj.y > edge_max_y)
                ):
                    continue
                alpha = strength * 0.42 * brightness
                if alpha <= 0.01:
                    continue
                ci = colors[pi.color_idx]
                cj = colors[pj.color_idx]
                cr.set_source_rgba(
                    (ci[0] + cj[0]) * 0.5,
                    (ci[1] + cj[1]) * 0.5,
                    (ci[2] + cj[2]) * 0.5,
                    alpha,
                )
                cr.move_to(pi.x, pi.y)
                cr.line_to(pj.x, pj.y)
                cr.stroke()

        # 2. Motion trails (swarm & fireflies)
        if world.trails and world.style in ("swarm", "fireflies"):
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            base_trail_alpha = 0.34 if world.style == "swarm" else 0.16
            for p in particles:
                trail = p.trail
                tlen = len(trail)
                if tlen < 2:
                    continue
                if p.x < min_x - 80.0 or p.x > max_x + 80.0 or p.y < min_y - 80.0 or p.y > max_y + 80.0:
                    continue

                r, g, b = colors[p.color_idx]
                inv_tlen = 1.0 / tlen
                prev_x, prev_y = trail[0]
                for idx in range(1, tlen):
                    cur_x, cur_y = trail[idx]
                    frac = idx * inv_tlen
                    seg_alpha = frac * frac * base_trail_alpha * p.depth * brightness
                    if seg_alpha > 0.01:
                        cr.set_line_width(max(0.7, p.radius * 0.32 * frac))
                        cr.set_source_rgba(r, g, b, seg_alpha)
                        cr.move_to(prev_x, prev_y)
                        cr.line_to(cur_x, cur_y)
                        cr.stroke()
                    prev_x, prev_y = cur_x, cur_y

        # 3. Glowing particle sprites
        link_counts = world.link_counts
        is_constellation = world.style == "constellation"
        is_fireflies = world.style == "fireflies"

        for idx, p in enumerate(particles):
            if p.x < min_x or p.x > max_x or p.y < min_y or p.y > max_y:
                continue

            if is_fireflies:
                # Slow organic breathing / firefly glow pulse
                wave = 0.5 + 0.5 * math.sin(p.phase)
                pulse = 0.14 + 0.86 * (wave * wave * wave)
                alpha = pulse * (0.45 + 0.55 * p.depth) * brightness
                rad = p.radius * (0.78 + 0.36 * wave)
            elif is_constellation:
                pulse = 0.78 + 0.22 * math.sin(p.phase)
                degree_boost = min(0.35, link_counts[idx] * 0.05)
                alpha = min(1.0, (0.58 + 0.32 * p.depth + degree_boost) * pulse) * brightness
                rad = p.radius * (1.0 + degree_boost * 0.6)
            else:  # swarm
                pulse = 0.82 + 0.18 * math.sin(p.phase)
                alpha = (0.48 + 0.48 * p.depth) * pulse * brightness
                rad = p.radius

            if alpha <= 0.015:
                continue

            scale = rad / _SPRITE_HALF
            cr.save()
            cr.translate(p.x, p.y)
            cr.scale(scale, scale)
            cr.set_source_surface(sprites[p.color_idx], -_SPRITE_HALF, -_SPRITE_HALF)
            cr.paint_with_alpha(alpha)
            cr.restore()

        cr.restore()
        return False
