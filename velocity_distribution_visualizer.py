import argparse
import math
import random
from collections import defaultdict, deque
from dataclasses import dataclass

import pygame


WINDOW_WIDTH = 1500
WINDOW_HEIGHT = 900
PANEL_WIDTH = 430
SIM_WIDTH = WINDOW_WIDTH - PANEL_WIDTH

BG = (7, 11, 16)
SIM_BG = (9, 15, 21)
PANEL_BG = (17, 24, 30)
PANEL_BG_2 = (29, 38, 46)
TEXT = (238, 245, 247)
MUTED = (164, 181, 188)
LINE = (58, 73, 84)
ACCENT = (47, 212, 183)
ACCENT_2 = (255, 204, 102)
HOT = (255, 125, 102)
COLD = (114, 195, 255)
WHITE = (255, 255, 255)

K_B = 1.380649e-23
ATOMIC_MASS_UNIT = 1.6605390666e-27
N2_MOLECULE_MASS = 28.0134 * ATOMIC_MASS_UNIT
SIM_SPEED_SCALE = 0.00064
MAX_MOLECULES = 420
MOLECULE_RADIUS_M = 0.024
BASE_CHAMBER = (2.05, 1.28, 1.12)
HISTOGRAM_BINS = 34


def clamp(value, low, high):
    return max(low, min(high, value))


def lerp(a, b, t):
    return a + (b - a) * t


def mix_color(a, b, t):
    return (
        int(lerp(a[0], b[0], t)),
        int(lerp(a[1], b[1], t)),
        int(lerp(a[2], b[2], t)),
    )


def draw_text(surface, font, text, color, pos):
    surface.blit(font.render(text, True, color), pos)


def thermal_sigma(temperature_k):
    return math.sqrt((K_B * temperature_k) / N2_MOLECULE_MASS)


def speed_stats(temperature_k):
    return {
        "most_probable": math.sqrt((2 * K_B * temperature_k) / N2_MOLECULE_MASS),
        "mean": math.sqrt((8 * K_B * temperature_k) / (math.pi * N2_MOLECULE_MASS)),
        "rms": math.sqrt((3 * K_B * temperature_k) / N2_MOLECULE_MASS),
    }


def maxwell_pdf(speed, temperature_k):
    m = N2_MOLECULE_MASS
    factor = 4 * math.pi * (m / (2 * math.pi * K_B * temperature_k)) ** 1.5
    return factor * speed * speed * math.exp((-m * speed * speed) / (2 * K_B * temperature_k))


def gaussian_random():
    u = random.random() or 1e-9
    v = random.random() or 1e-9
    return math.sqrt(-2 * math.log(u)) * math.cos(2 * math.pi * v)


@dataclass
class Slider:
    rect: pygame.Rect
    label: str
    minimum: float
    maximum: float
    value: float
    step: float
    suffix: str = ""
    decimals: int = 0
    dragging: bool = False

    def set_from_mouse(self, mx):
        t = clamp((mx - self.rect.left) / max(1, self.rect.width), 0.0, 1.0)
        raw = lerp(self.minimum, self.maximum, t)
        snapped = round(raw / self.step) * self.step
        self.value = clamp(snapped, self.minimum, self.maximum)

    def handle(self, event):
        changed = False
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.rect.inflate(0, 24).collidepoint(event.pos):
                self.dragging = True
                self.set_from_mouse(event.pos[0])
                changed = True
        elif event.type == pygame.MOUSEMOTION and self.dragging:
            self.set_from_mouse(event.pos[0])
            changed = True
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            self.dragging = False
        return changed

    def draw(self, surface, label_font, value_font):
        draw_text(surface, label_font, self.label, MUTED, (self.rect.left, self.rect.top - 30))
        pygame.draw.line(surface, (76, 90, 100), self.rect.midleft, self.rect.midright, 6)
        t = (self.value - self.minimum) / max(0.001, self.maximum - self.minimum)
        knob_x = int(self.rect.left + t * self.rect.width)
        pygame.draw.line(surface, ACCENT, self.rect.midleft, (knob_x, self.rect.centery), 6)
        pygame.draw.circle(surface, WHITE, (knob_x, self.rect.centery), 10)
        pygame.draw.circle(surface, ACCENT, (knob_x, self.rect.centery), 5)
        draw_text(surface, value_font, f"{self.value:.{self.decimals}f}{self.suffix}", TEXT, (self.rect.left, self.rect.bottom + 7))


@dataclass
class Button:
    rect: pygame.Rect
    label: str
    action: str
    primary: bool = False
    flash: float = 0.0

    def hit(self, pos):
        return self.rect.collidepoint(pos)

    def draw(self, surface, font):
        fill = (31, 190, 164) if self.primary else PANEL_BG_2
        if self.flash > 0:
            fill = mix_color(fill, ACCENT_2, 0.22)
        border = (78, 232, 200) if self.primary else ACCENT_2 if self.flash > 0 else LINE
        text_color = (5, 18, 16) if self.primary else TEXT
        pygame.draw.rect(surface, fill, self.rect, border_radius=8)
        pygame.draw.rect(surface, border, self.rect, width=2, border_radius=8)
        text = font.render(self.label, True, text_color)
        surface.blit(text, text.get_rect(center=self.rect.center))


@dataclass
class Molecule:
    x: float
    y: float
    z: float
    vx_ms: float
    vy_ms: float
    vz_ms: float


class VelocityDistributionVisualizer:
    def __init__(self, smoke_test=False):
        pygame.init()
        flags = pygame.HIDDEN if smoke_test else 0
        self.screen = pygame.display.set_mode((WINDOW_WIDTH, WINDOW_HEIGHT), flags)
        pygame.display.set_caption("Velocity Distribution Visualizer")
        self.clock = pygame.time.Clock()
        self.smoke_test = smoke_test

        self.font_small = pygame.font.SysFont("Segoe UI", 15)
        self.font = pygame.font.SysFont("Segoe UI", 19)
        self.font_bold = pygame.font.SysFont("Segoe UI", 20, bold=True)
        self.font_big = pygame.font.SysFont("Segoe UI", 34, bold=True)
        self.font_title = pygame.font.SysFont("Segoe UI", 44, bold=True)

        self.viewport = pygame.Rect(24, 88, SIM_WIDTH - 48, WINDOW_HEIGHT - 132)
        self.center = pygame.Vector2(self.viewport.centerx, self.viewport.centery + 26)
        self.panel_rect = pygame.Rect(SIM_WIDTH, 0, PANEL_WIDTH, WINDOW_HEIGHT)

        self.temperature_k = 300.0
        self.target_count = 260
        self.time_scale = 1.0
        self.paused = False
        self.compare_curves = True
        self.explanation_visible = True
        self.explanation_index = 0
        self.interaction = "temperature broadens the curve"

        self.molecules = []
        self.collision_events = []
        self.last_collision = None
        self.graph_bins_display = [0.0] * HISTOGRAM_BINS
        self.graph_temperature_display = 300.0

        self.sliders = []
        self.buttons = []
        self.build_ui()
        self.reset_simulation()

    def build_ui(self):
        x = SIM_WIDTH + 24
        w = PANEL_WIDTH - 48

        self.temp_slider = Slider(pygame.Rect(x, 146, w, 16), "Temperature", 120, 2500, 300, 10, " K")
        self.count_slider = Slider(pygame.Rect(x, 238, w, 16), "Molecules", 80, 420, 260, 10)
        self.time_slider = Slider(pygame.Rect(x, 330, w, 16), "Time scale", 0.08, 1.4, 1.0, 0.02, "x", 2)
        self.sliders = [self.temp_slider, self.count_slider, self.time_slider]

        self.pause_button = Button(pygame.Rect(x + 278, 28, 96, 40), "Pause", "pause")
        self.cool_button = Button(pygame.Rect(x, 400, 180, 42), "Cool Gas", "cool")
        self.heat_button = Button(pygame.Rect(x + 194, 400, 180, 42), "Heat Gas", "heat", primary=True)
        self.reset_button = Button(pygame.Rect(x, 454, 180, 42), "Reset", "reset")
        self.resample_button = Button(pygame.Rect(x + 194, 454, 180, 42), "Resample", "resample")
        self.compare_button = Button(pygame.Rect(x, 508, 180, 42), "Compare On", "compare", primary=True)
        self.next_button = Button(pygame.Rect(0, 0, 90, 40), "Next", "next")
        self.close_button = Button(pygame.Rect(0, 0, 40, 40), "x", "close")
        self.buttons = [
            self.pause_button,
            self.cool_button,
            self.heat_button,
            self.reset_button,
            self.resample_button,
            self.compare_button,
        ]

    def chamber_dimensions(self):
        return BASE_CHAMBER

    def bounds(self):
        width, height, depth = self.chamber_dimensions()
        return {
            "min_x": -width / 2,
            "max_x": width / 2,
            "min_y": -height / 2,
            "max_y": height / 2,
            "min_z": -depth / 2,
            "max_z": depth / 2,
        }

    def sample_velocity(self):
        sigma = thermal_sigma(self.temperature_k)
        return gaussian_random() * sigma, gaussian_random() * sigma, gaussian_random() * sigma

    def world_velocity(self, molecule):
        return molecule.vx_ms * SIM_SPEED_SCALE, molecule.vy_ms * SIM_SPEED_SCALE, molecule.vz_ms * SIM_SPEED_SCALE

    def lattice_points(self):
        b = self.bounds()
        spacing = MOLECULE_RADIUS_M * 3.25
        points = []
        x = b["min_x"] + spacing
        while x <= b["max_x"] - spacing:
            y = b["min_y"] + spacing
            while y <= b["max_y"] - spacing:
                z = b["min_z"] + spacing
                while z <= b["max_z"] - spacing:
                    points.append((x, y, z))
                    z += spacing
                y += spacing
            x += spacing
        random.shuffle(points)
        return points

    def reset_simulation(self, keep_positions=False):
        self.temperature_k = float(self.temp_slider.value)
        self.target_count = int(self.count_slider.value)
        self.time_scale = float(self.time_slider.value)
        self.collision_events.clear()
        self.last_collision = None

        if keep_positions and len(self.molecules) == self.target_count:
            for molecule in self.molecules:
                molecule.vx_ms, molecule.vy_ms, molecule.vz_ms = self.sample_velocity()
            return

        self.molecules.clear()
        for x, y, z in self.lattice_points()[: min(self.target_count, MAX_MOLECULES)]:
            vx, vy, vz = self.sample_velocity()
            self.molecules.append(Molecule(x, y, z, vx, vy, vz))

    def apply_slider_changes(self):
        old_temperature = self.temperature_k
        old_count = self.target_count
        self.temperature_k = float(self.temp_slider.value)
        self.target_count = int(self.count_slider.value)
        self.time_scale = float(self.time_slider.value)
        if old_count != self.target_count:
            self.reset_simulation()
        elif abs(old_temperature - self.temperature_k) > 1e-6:
            self.reset_simulation(keep_positions=True)
            self.interaction = f"{self.temperature_k:.0f} K spreads the graph"

    def handle_button(self, action):
        if action == "pause":
            self.paused = not self.paused
            self.pause_button.label = "Resume" if self.paused else "Pause"
        elif action == "cool":
            self.temp_slider.value = clamp(self.temperature_k - 180, self.temp_slider.minimum, self.temp_slider.maximum)
            self.reset_simulation(keep_positions=True)
            self.interaction = f"cooled gas: {self.temperature_k:.0f} K"
        elif action == "heat":
            self.temp_slider.value = clamp(self.temperature_k + 260, self.temp_slider.minimum, self.temp_slider.maximum)
            self.reset_simulation(keep_positions=True)
            self.interaction = f"heated gas: {self.temperature_k:.0f} K"
        elif action == "reset":
            self.reset_simulation()
            self.interaction = "molecules reset"
        elif action == "resample":
            self.reset_simulation(keep_positions=True)
            self.interaction = "new Maxwell-Boltzmann sample"
        elif action == "compare":
            self.compare_curves = not self.compare_curves
            self.compare_button.label = "Compare On" if self.compare_curves else "Compare Off"
            self.compare_button.primary = self.compare_curves
        elif action == "next":
            self.explanation_index = (self.explanation_index + 1) % len(self.explanations())
        elif action == "close":
            self.explanation_visible = False

    def handle_events(self):
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                return False

            for slider in self.sliders:
                if slider.handle(event):
                    self.apply_slider_changes()

            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                buttons = self.buttons[:]
                if self.explanation_visible:
                    buttons.extend([self.next_button, self.close_button])
                for button in buttons:
                    if button.hit(event.pos):
                        button.flash = 0.18
                        self.handle_button(button.action)

            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_SPACE:
                    self.handle_button("pause")
                elif event.key == pygame.K_h:
                    self.handle_button("heat")
                elif event.key == pygame.K_c:
                    self.handle_button("cool")
                elif event.key == pygame.K_n:
                    self.handle_button("next")
                elif event.key == pygame.K_x:
                    self.handle_button("close")
        return True

    def update(self, dt):
        for button in self.buttons + [self.next_button, self.close_button]:
            button.flash = max(0.0, button.flash - dt)
        if self.paused:
            return
        sim_dt = min(dt * self.time_scale, 0.03)
        self.update_molecules(sim_dt)
        self.solve_collisions()
        for event in self.collision_events:
            event["age"] += dt
        self.collision_events = [event for event in self.collision_events if event["age"] < event["life"]]

    def update_molecules(self, dt):
        b = self.bounds()
        for molecule in self.molecules:
            vx, vy, vz = self.world_velocity(molecule)
            molecule.x += vx * dt
            molecule.y += vy * dt
            molecule.z += vz * dt

            if molecule.x - MOLECULE_RADIUS_M < b["min_x"]:
                molecule.x = b["min_x"] + MOLECULE_RADIUS_M
                molecule.vx_ms *= -1
            elif molecule.x + MOLECULE_RADIUS_M > b["max_x"]:
                molecule.x = b["max_x"] - MOLECULE_RADIUS_M
                molecule.vx_ms *= -1

            if molecule.y - MOLECULE_RADIUS_M < b["min_y"]:
                molecule.y = b["min_y"] + MOLECULE_RADIUS_M
                molecule.vy_ms *= -1
            elif molecule.y + MOLECULE_RADIUS_M > b["max_y"]:
                molecule.y = b["max_y"] - MOLECULE_RADIUS_M
                molecule.vy_ms *= -1

            if molecule.z - MOLECULE_RADIUS_M < b["min_z"]:
                molecule.z = b["min_z"] + MOLECULE_RADIUS_M
                molecule.vz_ms *= -1
            elif molecule.z + MOLECULE_RADIUS_M > b["max_z"]:
                molecule.z = b["max_z"] - MOLECULE_RADIUS_M
                molecule.vz_ms *= -1

    def solve_collisions(self):
        cell = MOLECULE_RADIUS_M * 3.3
        grid = defaultdict(list)
        for index, molecule in enumerate(self.molecules):
            grid[(math.floor(molecule.x / cell), math.floor(molecule.y / cell), math.floor(molecule.z / cell))].append(index)

        offsets = [(x, y, z) for x in (-1, 0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1)]
        checked = set()
        for key, indices in grid.items():
            candidates = []
            for dx, dy, dz in offsets:
                candidates.extend(grid.get((key[0] + dx, key[1] + dy, key[2] + dz), []))
            for i in indices:
                a = self.molecules[i]
                for j in candidates:
                    if i >= j or (i, j) in checked:
                        continue
                    checked.add((i, j))
                    b = self.molecules[j]
                    dx = b.x - a.x
                    dy = b.y - a.y
                    dz = b.z - a.z
                    dist_sq = dx * dx + dy * dy + dz * dz
                    min_dist = MOLECULE_RADIUS_M * 2
                    if dist_sq <= 1e-10 or dist_sq > min_dist * min_dist:
                        continue
                    dist = math.sqrt(dist_sq)
                    nx, ny, nz = dx / dist, dy / dist, dz / dist
                    overlap = min_dist - dist
                    a.x -= nx * overlap * 0.5
                    a.y -= ny * overlap * 0.5
                    a.z -= nz * overlap * 0.5
                    b.x += nx * overlap * 0.5
                    b.y += ny * overlap * 0.5
                    b.z += nz * overlap * 0.5

                    rvx = b.vx_ms - a.vx_ms
                    rvy = b.vy_ms - a.vy_ms
                    rvz = b.vz_ms - a.vz_ms
                    along = rvx * nx + rvy * ny + rvz * nz
                    if along > 0:
                        continue
                    impulse = -along
                    a.vx_ms -= nx * impulse
                    a.vy_ms -= ny * impulse
                    a.vz_ms -= nz * impulse
                    b.vx_ms += nx * impulse
                    b.vy_ms += ny * impulse
                    b.vz_ms += nz * impulse
                    self.record_collision(a, b, impulse)

    def record_collision(self, a, b, impulse):
        event = {
            "x": (a.x + b.x) * 0.5,
            "y": (a.y + b.y) * 0.5,
            "z": (a.z + b.z) * 0.5,
            "impulse": impulse,
            "speed_a": self.speed(a),
            "speed_b": self.speed(b),
            "age": 0.0,
            "life": 0.38,
        }
        self.collision_events.append(event)
        self.collision_events = self.collision_events[-36:]
        self.last_collision = event

    def speed(self, molecule):
        return math.sqrt(molecule.vx_ms * molecule.vx_ms + molecule.vy_ms * molecule.vy_ms + molecule.vz_ms * molecule.vz_ms)

    def project(self, x, y, z):
        width, height, depth = self.chamber_dimensions()
        sx = 440 / width
        sy = 330 / height
        sz = 175 / depth
        px = self.center.x + x * sx + z * sz * 0.42
        py = self.center.y - y * sy - z * sz * 0.26
        return int(px), int(py)

    def draw_background(self):
        self.screen.fill(BG)
        pygame.draw.rect(self.screen, SIM_BG, self.viewport, border_radius=18)
        draw_text(self.screen, self.font_small, "VELOCITY DISTRIBUTION VISUALIZER", ACCENT, (28, 18))
        draw_text(self.screen, self.font_title, "Why Gas Speeds Form a Curve", TEXT, (28, 42))

    def draw_chamber(self):
        width, height, depth = self.chamber_dimensions()
        corners = [(x, y, z) for x in (-width / 2, width / 2) for y in (-height / 2, height / 2) for z in (-depth / 2, depth / 2)]
        projected = {corner: self.project(*corner) for corner in corners}
        back = [
            self.project(-width / 2, -height / 2, -depth / 2),
            self.project(width / 2, -height / 2, -depth / 2),
            self.project(width / 2, height / 2, -depth / 2),
            self.project(-width / 2, height / 2, -depth / 2),
        ]
        floor = [
            self.project(-width / 2, -height / 2, -depth / 2),
            self.project(width / 2, -height / 2, -depth / 2),
            self.project(width / 2, -height / 2, depth / 2),
            self.project(-width / 2, -height / 2, depth / 2),
        ]
        pygame.draw.polygon(self.screen, (9, 19, 24), back)
        pygame.draw.polygon(self.screen, (15, 30, 34), floor)
        for corner in corners:
            for axis in range(3):
                other = list(corner)
                other[axis] *= -1
                other = tuple(other)
                if corner < other:
                    pygame.draw.line(self.screen, (160, 189, 199), projected[corner], projected[other], 3)

    def speed_color(self, speed):
        rms = speed_stats(self.temperature_k)["rms"]
        t = clamp(speed / max(1, rms * 1.8), 0, 1)
        if t < 0.45:
            return mix_color(COLD, ACCENT, t / 0.45)
        if t < 0.8:
            return mix_color(ACCENT, ACCENT_2, (t - 0.45) / 0.35)
        return mix_color(ACCENT_2, HOT, (t - 0.8) / 0.2)

    def draw_molecules(self):
        for molecule in sorted(self.molecules, key=lambda item: item.z):
            px, py = self.project(molecule.x, molecule.y, molecule.z)
            depth = (molecule.z + BASE_CHAMBER[2] / 2) / BASE_CHAMBER[2]
            radius = int(4 + depth * 4)
            color = self.speed_color(self.speed(molecule))
            pygame.draw.circle(self.screen, (2, 6, 9), (px + 2, py + 3), radius + 1)
            pygame.draw.circle(self.screen, color, (px, py), radius)
            pygame.draw.circle(self.screen, mix_color(color, WHITE, 0.35), (px - radius // 3, py - radius // 3), max(1, radius // 3))

        overlay = pygame.Surface(self.screen.get_size(), pygame.SRCALPHA)
        for event in self.collision_events:
            fade = clamp(1 - event["age"] / event["life"], 0, 1)
            px, py = self.project(event["x"], event["y"], event["z"])
            pygame.draw.circle(overlay, (*ACCENT_2, int(90 * fade)), (px, py), max(2, int(5 * fade)))
        self.screen.blit(overlay, (0, 0))

    def histogram_data(self, max_speed):
        bin_width = max_speed / HISTOGRAM_BINS
        bins = [0] * HISTOGRAM_BINS
        for molecule in self.molecules:
            index = min(HISTOGRAM_BINS - 1, int(self.speed(molecule) / bin_width))
            bins[index] += 1
        return [count / max(1, len(self.molecules) * bin_width) for count in bins]

    def draw_graph(self):
        rect = pygame.Rect(SIM_WIDTH + 24, 560, PANEL_WIDTH - 48, 220)
        pygame.draw.rect(self.screen, (8, 13, 18), rect, border_radius=8)
        pygame.draw.rect(self.screen, LINE, rect, width=1, border_radius=8)
        draw_text(self.screen, self.font_small, "3D speed histogram + Maxwell-Boltzmann curve", MUTED, (rect.left, rect.top - 24))

        self.graph_temperature_display = lerp(self.graph_temperature_display, self.temperature_k, 0.16)
        stats = speed_stats(self.graph_temperature_display)
        compare_max = speed_stats(1600)["rms"] * 2.2 if self.compare_curves else 0
        max_speed = math.ceil(max(900, stats["rms"] * 2.25, compare_max) / 100) * 100
        target_bins = self.histogram_data(max_speed)
        for i, value in enumerate(target_bins):
            self.graph_bins_display[i] = lerp(self.graph_bins_display[i], value, 0.2)

        samples = []
        for i in range(160):
            speed = (i / 159) * max_speed
            samples.append((speed, maxwell_pdf(speed, self.graph_temperature_display)))
        max_y = max(0.0001, max(self.graph_bins_display), max(y for _, y in samples))
        if self.compare_curves:
            max_y = max(max_y, max(maxwell_pdf((i / 159) * max_speed, 180) for i in range(160)))
            max_y = max(max_y, max(maxwell_pdf((i / 159) * max_speed, 1600) for i in range(160)))

        plot = rect.inflate(-54, -42)
        plot.y += 4
        depth_x, depth_y = 8, -6
        floor = [
            (plot.left, plot.bottom),
            (plot.left + depth_x * 2, plot.bottom + depth_y * 2),
            (plot.right + depth_x * 2, plot.bottom + depth_y * 2),
            (plot.right, plot.bottom),
        ]
        pygame.draw.polygon(self.screen, (18, 28, 33), floor)
        for i in range(5):
            y = plot.top + plot.height * i / 4
            pygame.draw.line(self.screen, (35, 47, 55), (plot.left, y), (plot.right + depth_x * 2, y + depth_y * 2))

        bar_w = plot.width / HISTOGRAM_BINS - 3
        for i, density in enumerate(self.graph_bins_display):
            x = plot.left + i * plot.width / HISTOGRAM_BINS
            h = density / max_y * plot.height
            self.draw_3d_bar(x, plot.bottom - h, bar_w, h, i / HISTOGRAM_BINS)

        if self.compare_curves:
            self.draw_curve(plot, max_speed, max_y, 180, COLD, 1)
            self.draw_curve(plot, max_speed, max_y, 1600, (240, 163, 94), 1)
        self.draw_curve(plot, max_speed, max_y, self.graph_temperature_display, WHITE, 2)
        self.draw_speed_marker(plot, max_speed, stats["most_probable"], "vp", ACCENT_2)
        self.draw_speed_marker(plot, max_speed, stats["mean"], "mean", ACCENT)
        self.draw_speed_marker(plot, max_speed, stats["rms"], "rms", HOT)

        draw_text(self.screen, self.font_small, "0", MUTED, (plot.left - 4, plot.bottom + 8))
        draw_text(self.screen, self.font_small, f"{int(max_speed)} m/s", MUTED, (plot.right - 60, plot.bottom + 8))

    def draw_3d_bar(self, x, y, width, height, t):
        if height < 0.5:
            return
        dx, dy = 7, -5
        color = mix_color(ACCENT, ACCENT_2, min(1, t / 0.65)) if t < 0.65 else mix_color(ACCENT_2, HOT, (t - 0.65) / 0.35)
        pygame.draw.rect(self.screen, (*color,), pygame.Rect(int(x), int(y), int(width), int(height)))
        side = mix_color(color, (5, 8, 10), 0.28)
        top = mix_color(color, WHITE, 0.18)
        pygame.draw.polygon(self.screen, side, [(x + width, y), (x + width + dx, y + dy), (x + width + dx, y + height + dy), (x + width, y + height)])
        pygame.draw.polygon(self.screen, top, [(x, y), (x + dx, y + dy), (x + width + dx, y + dy), (x + width, y)])

    def draw_curve(self, plot, max_speed, max_y, temperature, color, width):
        points = []
        for i in range(160):
            speed = (i / 159) * max_speed
            y = maxwell_pdf(speed, temperature)
            points.append((plot.left + speed / max_speed * plot.width, plot.bottom - y / max_y * plot.height))
        if len(points) > 1:
            pygame.draw.aalines(self.screen, color, False, points)
            if width > 1:
                pygame.draw.lines(self.screen, color, False, points, width)

    def draw_speed_marker(self, plot, max_speed, speed, label, color):
        x = int(plot.left + clamp(speed / max_speed, 0, 1) * plot.width)
        pygame.draw.line(self.screen, color, (x, plot.top), (x, plot.bottom), 1)
        draw_text(self.screen, self.font_small, label, color, (x + 4, plot.top + 8))

    def draw_closeup(self):
        rect = pygame.Rect(SIM_WIDTH + 24, 800, PANEL_WIDTH - 48, 76)
        pygame.draw.rect(self.screen, (8, 13, 18), rect, border_radius=8)
        pygame.draw.rect(self.screen, LINE, rect, width=1, border_radius=8)
        draw_text(self.screen, self.font_small, "Collision close-up", MUTED, (rect.left, rect.top - 20))
        event = self.last_collision
        phase = (pygame.time.get_ticks() / 1000.0 % 1.8) / 1.8
        approaching = phase < 0.5
        t = phase / 0.5 if approaching else (phase - 0.5) / 0.5
        distance = lerp(110, 50, t) if approaching else lerp(50, 108, t)
        y = rect.centery
        ax, bx = rect.centerx - distance / 2, rect.centerx + distance / 2
        pygame.draw.circle(self.screen, COLD, (int(ax), y), 15)
        pygame.draw.circle(self.screen, (240, 163, 94), (int(bx), y), 15)
        direction = 1 if approaching else -1
        pygame.draw.line(self.screen, COLD, (int(ax), y - 24), (int(ax + direction * 36), y - 24), 2)
        pygame.draw.line(self.screen, (240, 163, 94), (int(bx), y + 24), (int(bx - direction * 36), y + 24), 2)
        if event:
            label = f"{int(event['speed_a'])} and {int(event['speed_b'])} m/s"
        else:
            label = "waiting for collision"
        draw_text(self.screen, self.font_small, label, TEXT, (rect.left + 10, rect.top + 8))

    def explanations(self):
        return [
            ("Gas molecules have different speeds", "Some are slow, many are medium speed, and a few are very fast."),
            ("The peak is the common speed", "The tallest part shows the speed range with the most molecules."),
            ("The tail is rare fast molecules", "Only a few molecules get enough energy to move extremely fast."),
            ("Heating spreads the curve", "Higher temperature moves the peak right and makes the graph wider."),
            ("The markers are summaries", "vp is the peak, mean is the average, and RMS is pulled higher by fast molecules."),
        ]

    def draw_explanation(self):
        if not self.explanation_visible:
            return
        rect = pygame.Rect(24, WINDOW_HEIGHT - 112, SIM_WIDTH - 48, 86)
        pygame.draw.rect(self.screen, (8, 13, 18), rect, border_radius=8)
        pygame.draw.rect(self.screen, LINE, rect, width=1, border_radius=8)
        title, text = self.explanations()[self.explanation_index]
        draw_text(self.screen, self.font_small, f"Step {self.explanation_index + 1} of {len(self.explanations())}", ACCENT, (rect.left + 14, rect.top + 10))
        draw_text(self.screen, self.font_bold, title, TEXT, (rect.left + 14, rect.top + 30))
        draw_text(self.screen, self.font, text, MUTED, (rect.left + 14, rect.top + 55))
        self.close_button.rect = pygame.Rect(rect.right - 50, rect.top + 22, 34, 34)
        self.next_button.rect = pygame.Rect(rect.right - 150, rect.top + 22, 84, 34)
        self.next_button.draw(self.screen, self.font_bold)
        self.close_button.draw(self.screen, self.font_bold)

    def draw_panel(self):
        pygame.draw.rect(self.screen, PANEL_BG, self.panel_rect)
        pygame.draw.line(self.screen, LINE, (SIM_WIDTH, 0), (SIM_WIDTH, WINDOW_HEIGHT))
        draw_text(self.screen, self.font_small, "CONTROLS", ACCENT, (SIM_WIDTH + 24, 24))
        draw_text(self.screen, self.font_big, "Gas Chamber", TEXT, (SIM_WIDTH + 24, 48))
        for slider in self.sliders:
            slider.draw(self.screen, self.font_bold, self.font_small)
        for button in self.buttons:
            button.draw(self.screen, self.font_bold)
        self.draw_formulas()
        self.draw_readouts()
        self.draw_graph()
        self.draw_closeup()

    def draw_formulas(self):
        x = SIM_WIDTH + 24
        y = 562
        formulas = [
            ("Distribution", "f(v)=4pi(m/2pi kT)^(3/2)v^2 e^(-mv^2/2kT)"),
            ("Most probable", "vp=sqrt(2kT/m)"),
            ("Mean speed", "vbar=sqrt(8kT/pi m)"),
            ("RMS speed", "vrms=sqrt(3kT/m)"),
        ]
        # Formulas are shown above the graph label area in compact form on the left readout band.
        compact = pygame.Rect(x, 558, PANEL_WIDTH - 48, 1)
        _ = compact

    def draw_readouts(self):
        stats = speed_stats(self.temperature_k)
        x = SIM_WIDTH + 24
        y = 636
        readouts = [
            ("Most probable", f"{round(stats['most_probable'])} m/s"),
            ("Mean", f"{round(stats['mean'])} m/s"),
            ("RMS", f"{round(stats['rms'])} m/s"),
            ("Insight", self.interaction),
        ]
        # Readouts are compact because the graph is the main surface in this version.
        top = pygame.Rect(x, 508, PANEL_WIDTH - 48, 38)
        pygame.draw.rect(self.screen, (10, 17, 22), top, border_radius=8)
        pygame.draw.rect(self.screen, LINE, top, width=1, border_radius=8)
        draw_text(self.screen, self.font_small, f"vp {round(stats['most_probable'])} m/s", ACCENT_2, (top.left + 10, top.top + 10))
        draw_text(self.screen, self.font_small, f"mean {round(stats['mean'])} m/s", ACCENT, (top.left + 128, top.top + 10))
        draw_text(self.screen, self.font_small, f"rms {round(stats['rms'])} m/s", HOT, (top.left + 252, top.top + 10))

    def draw_metrics(self):
        items = [
            f"{int(self.clock.get_fps())} fps",
            f"{len(self.molecules)} molecules",
            f"{int(self.temperature_k)} K",
        ]
        x = 30
        y = 118
        for item in items:
            text = self.font.render(item, True, TEXT)
            rect = pygame.Rect(x, y, text.get_width() + 28, 36)
            pygame.draw.rect(self.screen, (10, 18, 24), rect, border_radius=8)
            pygame.draw.rect(self.screen, LINE, rect, width=1, border_radius=8)
            self.screen.blit(text, text.get_rect(center=rect.center))
            x += rect.width + 10

    def draw(self):
        self.draw_background()
        self.draw_chamber()
        self.draw_molecules()
        self.draw_metrics()
        self.draw_explanation()
        self.draw_panel()
        pygame.display.flip()

    def run(self):
        running = True
        frames = 0
        while running:
            dt = self.clock.tick(60) / 1000.0
            running = self.handle_events()
            self.update(dt)
            self.draw()
            frames += 1
            if self.smoke_test and frames > 8:
                running = False
        pygame.quit()


def main():
    parser = argparse.ArgumentParser(description="Velocity distribution visualizer in Python.")
    parser.add_argument("--smoke-test", action="store_true", help="Run hidden for a few frames and exit.")
    args = parser.parse_args()
    VelocityDistributionVisualizer(smoke_test=args.smoke_test).run()


if __name__ == "__main__":
    main()
