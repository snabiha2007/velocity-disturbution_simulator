import argparse
import math
import random
from collections import defaultdict, deque
from dataclasses import dataclass, field

import pygame


WINDOW_WIDTH = 1500
WINDOW_HEIGHT = 900
PANEL_WIDTH = 390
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
HOT = (255, 116, 88)
COLD = (114, 195, 255)
WHITE = (255, 255, 255)

R = 8.314
PACKET_MOLES = 0.26
MAX_MOLECULES = 360
BASE_CHAMBER = (1.8, 1.2, 1.0)
MOLECULE_RADIUS_M = 0.026
GRAPH_SAMPLES = 180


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


def format_pressure(kpa):
    if kpa >= 1000:
        return f"{kpa / 1000:.2f} MPa"
    return f"{kpa:.1f} kPa"


def draw_text(surface, font, text, color, pos):
    surface.blit(font.render(text, True, color), pos)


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

    def format_value(self):
        return f"{self.value:.{self.decimals}f}{self.suffix}"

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
        draw_text(surface, label_font, self.label, MUTED, (self.rect.left, self.rect.top - 31))
        pygame.draw.line(
            surface,
            (76, 90, 100),
            (self.rect.left, self.rect.centery),
            (self.rect.right, self.rect.centery),
            6,
        )
        t = (self.value - self.minimum) / (self.maximum - self.minimum)
        knob_x = int(self.rect.left + t * self.rect.width)
        pygame.draw.line(surface, ACCENT, (self.rect.left, self.rect.centery), (knob_x, self.rect.centery), 6)
        pygame.draw.circle(surface, WHITE, (knob_x, self.rect.centery), 11)
        pygame.draw.circle(surface, ACCENT, (knob_x, self.rect.centery), 5)
        draw_text(surface, value_font, self.format_value(), TEXT, (self.rect.left, self.rect.bottom + 7))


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
        active = self.flash > 0
        fill = (31, 190, 164) if self.primary else PANEL_BG_2
        if active:
            fill = mix_color(fill, ACCENT_2, 0.28)
        border = (78, 232, 200) if self.primary else ACCENT_2 if active else LINE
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
    vx: float
    vy: float
    vz: float
    radius: float = MOLECULE_RADIUS_M
    trail: deque = field(default_factory=lambda: deque(maxlen=10))


class KineticGasSimulator:
    def __init__(self, smoke_test=False):
        pygame.init()
        flags = pygame.HIDDEN if smoke_test else 0
        self.screen = pygame.display.set_mode((WINDOW_WIDTH, WINDOW_HEIGHT), flags)
        pygame.display.set_caption("Detailed Kinetic Gas Simulator")
        self.clock = pygame.time.Clock()
        self.smoke_test = smoke_test

        self.font_small = pygame.font.SysFont("Segoe UI", 15)
        self.font = pygame.font.SysFont("Segoe UI", 19)
        self.font_bold = pygame.font.SysFont("Segoe UI", 20, bold=True)
        self.font_big = pygame.font.SysFont("Segoe UI", 36, bold=True)
        self.font_title = pygame.font.SysFont("Segoe UI", 48, bold=True)

        self.viewport = pygame.Rect(24, 86, SIM_WIDTH - 48, WINDOW_HEIGHT - 130)
        self.center = pygame.Vector2(self.viewport.centerx, self.viewport.centery + 28)
        self.panel_rect = pygame.Rect(SIM_WIDTH, 0, PANEL_WIDTH, WINDOW_HEIGHT)

        self.temperature_k = 300.0
        self.target_count = 180
        self.volume_factor = 1.0
        self.time_scale = 1.0
        self.show_trails = False
        self.paused = False
        self.interaction = "change temperature / volume / molecules"

        self.molecules = []
        self.pressure_kpa = 0.0
        self.pressure_history = deque([0.0] * GRAPH_SAMPLES, maxlen=GRAPH_SAMPLES)
        self.wall_impulse = 0.0
        self.wall_collisions_bucket = 0
        self.particle_collisions_bucket = 0
        self.wall_collisions_s = 0
        self.particle_collisions_s = 0
        self.second_timer = 0.0

        self.sliders = []
        self.buttons = []
        self.build_ui()
        self.reset_simulation()

    def build_ui(self):
        x = SIM_WIDTH + 28
        w = PANEL_WIDTH - 56

        self.temp_slider = Slider(pygame.Rect(x, 158, w, 16), "Temperature", 120, 5000, 300, 20, " K")
        self.count_slider = Slider(pygame.Rect(x, 260, w, 16), "Molecules", 40, 360, 180, 10)
        self.volume_slider = Slider(pygame.Rect(x, 362, w, 16), "Container volume", 0.25, 1.6, 1.0, 0.01, "x", 2)
        self.time_slider = Slider(pygame.Rect(x, 464, w, 16), "Time scale", 0.08, 1.5, 1.0, 0.02, "x", 2)
        self.sliders = [self.temp_slider, self.count_slider, self.volume_slider, self.time_slider]

        self.pause_button = Button(pygame.Rect(x + 236, 28, 96, 40), "Pause", "pause")
        self.heat_button = Button(pygame.Rect(x, 544, 158, 44), "Heat Pulse", "heat", primary=True)
        self.cool_button = Button(pygame.Rect(x + 174, 544, 158, 44), "Cool Shot", "cool")
        self.trails_button = Button(pygame.Rect(x, 604, 158, 44), "Trails", "trails")
        self.reset_button = Button(pygame.Rect(x + 174, 604, 158, 44), "Reset", "reset")
        self.buttons = [
            self.pause_button,
            self.heat_button,
            self.cool_button,
            self.trails_button,
            self.reset_button,
        ]

    def chamber_dimensions(self):
        scale = self.volume_factor ** (1.0 / 3.0)
        return tuple(value * scale for value in BASE_CHAMBER)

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

    def chamber_volume(self):
        width, height, depth = self.chamber_dimensions()
        return width * height * depth

    def chamber_area(self):
        width, height, depth = self.chamber_dimensions()
        return 2 * (width * height + width * depth + height * depth)

    def target_speed(self, temperature_k=None):
        temperature = self.temperature_k if temperature_k is None else temperature_k
        ratio = max(1.0, temperature) / 300.0
        return clamp(0.18 * ratio, 0.07, 3.6)

    def random_velocity(self, temperature_k=None, multiplier=1.0):
        speed = self.target_speed(temperature_k) * random.uniform(0.82, 1.18) * multiplier
        theta = random.random() * math.tau
        u = random.uniform(-1.0, 1.0)
        r = math.sqrt(max(0.0, 1.0 - u * u))
        return speed * r * math.cos(theta), speed * u, speed * r * math.sin(theta)

    def ideal_pressure_kpa(self):
        return len(self.molecules) * PACKET_MOLES * R * self.temperature_k / max(0.001, self.chamber_volume()) / 1000

    def lattice_points(self):
        b = self.bounds()
        spacing = MOLECULE_RADIUS_M * 3.15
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

    def reset_simulation(self):
        self.temperature_k = float(self.temp_slider.value)
        self.target_count = int(self.count_slider.value)
        self.volume_factor = float(self.volume_slider.value)
        self.time_scale = float(self.time_slider.value)

        self.molecules.clear()
        for x, y, z in self.lattice_points()[: self.target_count]:
            vx, vy, vz = self.random_velocity()
            molecule = Molecule(x, y, z, vx, vy, vz)
            molecule.trail.append((x, y, z))
            self.molecules.append(molecule)

        if len(self.molecules) != self.target_count:
            self.target_count = len(self.molecules)
            self.count_slider.value = self.target_count

        self.wall_impulse = 0.0
        self.wall_collisions_bucket = 0
        self.particle_collisions_bucket = 0
        self.wall_collisions_s = 0
        self.particle_collisions_s = 0
        self.second_timer = 0.0
        self.pressure_kpa = self.ideal_pressure_kpa()
        self.pressure_history = deque([self.pressure_kpa] * GRAPH_SAMPLES, maxlen=GRAPH_SAMPLES)
        self.interaction = "simulation reset"

    def apply_slider_changes(self):
        old_temperature = self.temperature_k
        old_count = self.target_count
        old_volume = self.volume_factor

        self.temperature_k = float(self.temp_slider.value)
        self.target_count = int(self.count_slider.value)
        self.volume_factor = float(self.volume_slider.value)
        self.time_scale = float(self.time_slider.value)

        if old_count != self.target_count or abs(old_volume - self.volume_factor) > 1e-6:
            self.reset_simulation()
            return

        if abs(old_temperature - self.temperature_k) > 1e-6:
            self.rescale_speeds(old_temperature, self.temperature_k)
            self.pressure_kpa = self.ideal_pressure_kpa()
            self.pressure_history.append(self.pressure_kpa)
            self.interaction = f"{self.temperature_k:.0f} K thermal speed"

    def rescale_speeds(self, previous_k, next_k):
        scale = self.target_speed(next_k) / max(0.001, self.target_speed(previous_k))
        scale = clamp(scale, 0.35, 3.2)
        for molecule in self.molecules:
            molecule.vx *= scale
            molecule.vy *= scale
            molecule.vz *= scale
            molecule.trail.clear()
            molecule.trail.append((molecule.x, molecule.y, molecule.z))

    def set_speeds_for_temperature(self, multiplier=1.0):
        for molecule in self.molecules:
            vx, vy, vz = self.random_velocity(self.temperature_k, multiplier)
            molecule.vx = vx
            molecule.vy = vy
            molecule.vz = vz
            molecule.trail.clear()
            molecule.trail.append((molecule.x, molecule.y, molecule.z))

    def set_temperature_from_button(self, delta_k, label, speed_multiplier):
        next_temperature = clamp(self.temperature_k + delta_k, self.temp_slider.minimum, self.temp_slider.maximum)
        self.temp_slider.value = next_temperature
        old_temperature = self.temperature_k
        self.temperature_k = next_temperature

        if abs(old_temperature - next_temperature) > 1e-6:
            self.set_speeds_for_temperature(speed_multiplier)
            self.pressure_kpa = self.ideal_pressure_kpa()
            self.pressure_history = deque([self.pressure_kpa] * GRAPH_SAMPLES, maxlen=GRAPH_SAMPLES)

        self.interaction = f"{label}: {next_temperature:.0f} K"

    def handle_button(self, action):
        if action == "pause":
            self.paused = not self.paused
            self.pause_button.label = "Resume" if self.paused else "Pause"
            self.interaction = "paused" if self.paused else "resumed"
        elif action == "heat":
            self.set_temperature_from_button(700, "heat pulse", 1.08)
        elif action == "cool":
            self.set_temperature_from_button(-500, "cool shot", 0.9)
        elif action == "trails":
            self.show_trails = not self.show_trails
            self.trails_button.primary = self.show_trails
            self.interaction = "velocity trails on" if self.show_trails else "velocity trails off"
        elif action == "reset":
            self.reset_simulation()

    def handle_events(self):
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                return False

            for slider in self.sliders:
                if slider.handle(event):
                    self.apply_slider_changes()

            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                for button in self.buttons:
                    if button.hit(event.pos):
                        button.flash = 0.18
                        self.handle_button(button.action)

            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_SPACE:
                    self.handle_button("pause")
                elif event.key == pygame.K_r:
                    self.reset_simulation()
                elif event.key == pygame.K_h:
                    self.handle_button("heat")
                elif event.key == pygame.K_c:
                    self.handle_button("cool")
        return True

    def update(self, dt):
        for button in self.buttons:
            button.flash = max(0.0, button.flash - dt)

        if self.paused:
            return

        dt *= self.time_scale
        dt = min(dt, 0.03)
        self.wall_impulse = 0.0
        self.update_molecules(dt)
        self.solve_particle_collisions()
        self.thermalize(dt)
        self.update_pressure(dt)
        self.update_counters(dt)

    def update_molecules(self, dt):
        b = self.bounds()
        for molecule in self.molecules:
            molecule.x += molecule.vx * dt
            molecule.y += molecule.vy * dt
            molecule.z += molecule.vz * dt

            if molecule.x - molecule.radius < b["min_x"]:
                molecule.x = b["min_x"] + molecule.radius
                self.wall_impulse += abs(molecule.vx) * 2
                molecule.vx *= -1
                self.wall_collisions_bucket += 1
            elif molecule.x + molecule.radius > b["max_x"]:
                molecule.x = b["max_x"] - molecule.radius
                self.wall_impulse += abs(molecule.vx) * 2
                molecule.vx *= -1
                self.wall_collisions_bucket += 1

            if molecule.y - molecule.radius < b["min_y"]:
                molecule.y = b["min_y"] + molecule.radius
                self.wall_impulse += abs(molecule.vy) * 2
                molecule.vy *= -1
                self.wall_collisions_bucket += 1
            elif molecule.y + molecule.radius > b["max_y"]:
                molecule.y = b["max_y"] - molecule.radius
                self.wall_impulse += abs(molecule.vy) * 2
                molecule.vy *= -1
                self.wall_collisions_bucket += 1

            if molecule.z - molecule.radius < b["min_z"]:
                molecule.z = b["min_z"] + molecule.radius
                self.wall_impulse += abs(molecule.vz) * 2
                molecule.vz *= -1
                self.wall_collisions_bucket += 1
            elif molecule.z + molecule.radius > b["max_z"]:
                molecule.z = b["max_z"] - molecule.radius
                self.wall_impulse += abs(molecule.vz) * 2
                molecule.vz *= -1
                self.wall_collisions_bucket += 1

            molecule.trail.append((molecule.x, molecule.y, molecule.z))

    def solve_particle_collisions(self):
        cell_size = MOLECULE_RADIUS_M * 3.2
        grid = defaultdict(list)
        for index, molecule in enumerate(self.molecules):
            key = (
                math.floor(molecule.x / cell_size),
                math.floor(molecule.y / cell_size),
                math.floor(molecule.z / cell_size),
            )
            grid[key].append(index)

        offsets = [(x, y, z) for x in (-1, 0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1)]
        checked = set()

        for key, indices in grid.items():
            candidates = []
            for dx, dy, dz in offsets:
                candidates.extend(grid.get((key[0] + dx, key[1] + dy, key[2] + dz), []))

            for i in indices:
                a = self.molecules[i]
                for j in candidates:
                    if i >= j:
                        continue
                    pair = (i, j)
                    if pair in checked:
                        continue
                    checked.add(pair)

                    b = self.molecules[j]
                    dx = b.x - a.x
                    dy = b.y - a.y
                    dz = b.z - a.z
                    dist_sq = dx * dx + dy * dy + dz * dz
                    min_dist = a.radius + b.radius
                    if dist_sq <= 1e-10 or dist_sq > min_dist * min_dist:
                        continue

                    dist = math.sqrt(dist_sq)
                    nx = dx / dist
                    ny = dy / dist
                    nz = dz / dist
                    overlap = min_dist - dist

                    a.x -= nx * overlap * 0.5
                    a.y -= ny * overlap * 0.5
                    a.z -= nz * overlap * 0.5
                    b.x += nx * overlap * 0.5
                    b.y += ny * overlap * 0.5
                    b.z += nz * overlap * 0.5

                    rvx = b.vx - a.vx
                    rvy = b.vy - a.vy
                    rvz = b.vz - a.vz
                    along = rvx * nx + rvy * ny + rvz * nz
                    if along > 0:
                        continue

                    impulse = -along
                    a.vx -= nx * impulse
                    a.vy -= ny * impulse
                    a.vz -= nz * impulse
                    b.vx += nx * impulse
                    b.vy += ny * impulse
                    b.vz += nz * impulse
                    self.particle_collisions_bucket += 1

    def thermalize(self, dt):
        if not self.molecules:
            return
        rms_sq = sum(m.vx * m.vx + m.vy * m.vy + m.vz * m.vz for m in self.molecules) / len(self.molecules)
        rms = math.sqrt(max(1e-8, rms_sq))
        target = self.target_speed()
        adjust = clamp((target / rms - 1.0) * dt * 0.75, -0.018, 0.018)
        scale = 1.0 + adjust
        for molecule in self.molecules:
            molecule.vx *= scale
            molecule.vy *= scale
            molecule.vz *= scale

    def update_pressure(self, dt):
        measured = self.wall_impulse / max(0.0001, dt * self.chamber_area())
        reference = max(0.001, len(self.molecules) * self.target_speed() * 0.42 / self.chamber_area())
        collision_factor = clamp(measured / reference, 0.74, 1.2)
        target_pressure = self.ideal_pressure_kpa() * collision_factor
        self.pressure_kpa = lerp(self.pressure_kpa, target_pressure, 0.10)
        self.pressure_history.append(self.pressure_kpa)

    def update_counters(self, dt):
        self.second_timer += dt
        if self.second_timer >= 1.0:
            self.second_timer -= 1.0
            self.wall_collisions_s = self.wall_collisions_bucket
            self.particle_collisions_s = self.particle_collisions_bucket
            self.wall_collisions_bucket = 0
            self.particle_collisions_bucket = 0

    def project(self, x, y, z):
        width, height, depth = self.chamber_dimensions()
        sx = 430 / max(0.001, width)
        sy = 330 / max(0.001, height)
        sz = 170 / max(0.001, depth)
        px = self.center.x + x * sx + z * sz * 0.42
        py = self.center.y - y * sy - z * sz * 0.26
        return int(px), int(py)

    def depth_scale(self, z):
        _, _, depth = self.chamber_dimensions()
        t = (z + depth / 2) / max(0.001, depth)
        return 0.72 + 0.44 * t

    def molecule_color(self, molecule):
        speed = math.sqrt(molecule.vx * molecule.vx + molecule.vy * molecule.vy + molecule.vz * molecule.vz)
        speed_t = clamp(speed / max(0.001, self.target_speed() * 1.8), 0.0, 1.0)
        heat = clamp((self.temperature_k - 120) / 4880, 0.0, 1.0)
        cool_color = mix_color(COLD, ACCENT, speed_t * 0.45)
        hot_color = mix_color(ACCENT_2, HOT, heat)
        return mix_color(cool_color, hot_color, heat * 0.9)

    def draw_background(self):
        self.screen.fill(BG)
        pygame.draw.rect(self.screen, SIM_BG, self.viewport, border_radius=18)
        for i in range(90):
            t = i / 89
            color = mix_color((8, 14, 20), (13, 28, 33), t)
            y = self.viewport.top + int(t * self.viewport.height)
            pygame.draw.line(self.screen, color, (self.viewport.left, y), (self.viewport.right, y))

        draw_text(self.screen, self.font_small, "KINETIC GAS LAB - PYTHON", ACCENT, (28, 18))
        draw_text(self.screen, self.font_title, "Pressure From Molecular Collisions", TEXT, (28, 42))

    def draw_chamber(self):
        width, height, depth = self.chamber_dimensions()
        corners = []
        for x in (-width / 2, width / 2):
            for y in (-height / 2, height / 2):
                for z in (-depth / 2, depth / 2):
                    corners.append((x, y, z))

        projected = {corner: self.project(*corner) for corner in corners}
        edges = []
        for corner in corners:
            for axis in range(3):
                other = list(corner)
                other[axis] *= -1
                other = tuple(other)
                if corner < other:
                    edges.append((corner, other))

        back_poly = [
            self.project(-width / 2, -height / 2, -depth / 2),
            self.project(width / 2, -height / 2, -depth / 2),
            self.project(width / 2, height / 2, -depth / 2),
            self.project(-width / 2, height / 2, -depth / 2),
        ]
        pygame.draw.polygon(self.screen, (9, 19, 24), back_poly)

        floor_poly = [
            self.project(-width / 2, -height / 2, -depth / 2),
            self.project(width / 2, -height / 2, -depth / 2),
            self.project(width / 2, -height / 2, depth / 2),
            self.project(-width / 2, -height / 2, depth / 2),
        ]
        pygame.draw.polygon(self.screen, (15, 30, 34), floor_poly)

        for a, b in edges:
            pygame.draw.line(self.screen, (167, 194, 204), projected[a], projected[b], 3)

    def draw_molecules(self):
        if self.show_trails:
            for molecule in self.molecules:
                points = [self.project(*point) for point in molecule.trail]
                if len(points) > 1:
                    pygame.draw.lines(self.screen, (43, 202, 181), False, points, 1)

        for molecule in sorted(self.molecules, key=lambda m: m.z):
            px, py = self.project(molecule.x, molecule.y, molecule.z)
            radius = int(4 + self.depth_scale(molecule.z) * 4)
            color = self.molecule_color(molecule)
            pygame.draw.circle(self.screen, (2, 6, 9), (px + 2, py + 3), radius + 1)
            pygame.draw.circle(self.screen, color, (px, py), radius)
            pygame.draw.circle(self.screen, mix_color(color, WHITE, 0.45), (px - radius // 3, py - radius // 3), max(1, radius // 3))

    def draw_graph(self):
        graph = pygame.Rect(SIM_WIDTH + 28, 682, PANEL_WIDTH - 56, 118)
        pygame.draw.rect(self.screen, (8, 13, 18), graph, border_radius=8)
        pygame.draw.rect(self.screen, LINE, graph, width=1, border_radius=8)
        high = max(1.0, max(self.pressure_history))
        points = []
        for index, pressure in enumerate(self.pressure_history):
            x = graph.left + int(index / (GRAPH_SAMPLES - 1) * graph.width)
            y = graph.bottom - 10 - int((pressure / high) * (graph.height - 22))
            points.append((x, y))
        if len(points) > 1:
            pygame.draw.lines(self.screen, ACCENT, False, points, 2)
        draw_text(self.screen, self.font_small, "Pressure history", MUTED, (graph.left, graph.top - 24))

    def draw_panel(self):
        pygame.draw.rect(self.screen, PANEL_BG, self.panel_rect)
        pygame.draw.line(self.screen, LINE, (SIM_WIDTH, 0), (SIM_WIDTH, WINDOW_HEIGHT))
        draw_text(self.screen, self.font_small, "CONTROLS", ACCENT, (SIM_WIDTH + 28, 24))
        draw_text(self.screen, self.font_big, "Gas Chamber", TEXT, (SIM_WIDTH + 28, 48))

        for slider in self.sliders:
            slider.draw(self.screen, self.font_bold, self.font_small)

        for button in self.buttons:
            button.draw(self.screen, self.font_bold)

        self.draw_graph()

        y = 818
        readouts = [
            ("Pressure", format_pressure(self.pressure_kpa)),
            ("Wall collisions / s", str(self.wall_collisions_s)),
            ("Particle collisions / s", str(self.particle_collisions_s)),
            ("Interaction", self.interaction),
        ]
        for label, value in readouts:
            draw_text(self.screen, self.font_small, label, MUTED, (SIM_WIDTH + 28, y))
            draw_text(self.screen, self.font_small, value, TEXT, (SIM_WIDTH + 190, y))
            y += 22

    def draw_metrics(self):
        items = [
            f"{int(self.clock.get_fps())} fps",
            f"{len(self.molecules)} molecules",
            format_pressure(self.pressure_kpa),
            f"{self.temperature_k:.0f} K",
        ]
        x = 30
        y = 118
        for item in items:
            text = self.font.render(item, True, TEXT)
            rect = pygame.Rect(x, y, text.get_width() + 28, 38)
            pygame.draw.rect(self.screen, (10, 18, 24), rect, border_radius=8)
            pygame.draw.rect(self.screen, LINE, rect, width=1, border_radius=8)
            self.screen.blit(text, text.get_rect(center=rect.center))
            x += rect.width + 10

    def draw(self):
        self.draw_background()
        self.draw_chamber()
        self.draw_molecules()
        self.draw_metrics()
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
    parser = argparse.ArgumentParser(description="Detailed 3D-style kinetic gas pressure simulator.")
    parser.add_argument("--smoke-test", action="store_true", help="Run hidden for a few frames and exit.")
    args = parser.parse_args()
    KineticGasSimulator(smoke_test=args.smoke_test).run()


if __name__ == "__main__":
    main()
