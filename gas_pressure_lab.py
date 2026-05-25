import argparse
import math
import random
from collections import defaultdict, deque
from dataclasses import dataclass, field

import pygame


WINDOW_WIDTH = 1500
WINDOW_HEIGHT = 900
PANEL_WIDTH = 380
SIM_WIDTH = WINDOW_WIDTH - PANEL_WIDTH

BG = (7, 11, 15)
SIM_BG = (10, 16, 22)
PANEL_BG = (19, 26, 31)
PANEL_BG_2 = (30, 38, 45)
TEXT = (238, 244, 246)
MUTED = (165, 181, 188)
ACCENT = (71, 223, 193)
ACCENT_2 = (255, 207, 112)
LINE = (57, 72, 81)
WHITE = (255, 255, 255)
WARN = (255, 119, 86)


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


@dataclass
class Slider:
    rect: pygame.Rect
    label: str
    minimum: float
    maximum: float
    value: float
    step: float = 1.0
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
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and self.rect.inflate(0, 20).collidepoint(event.pos):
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
        draw_text(surface, label_font, self.label, MUTED, (self.rect.left, self.rect.top - 34))
        pygame.draw.line(surface, (74, 87, 95), (self.rect.left, self.rect.centery), (self.rect.right, self.rect.centery), 6)
        t = (self.value - self.minimum) / (self.maximum - self.minimum)
        knob_x = int(self.rect.left + t * self.rect.width)
        pygame.draw.line(surface, ACCENT, (self.rect.left, self.rect.centery), (knob_x, self.rect.centery), 6)
        pygame.draw.circle(surface, WHITE, (knob_x, self.rect.centery), 11)
        draw_text(surface, value_font, self.format_value(), TEXT, (self.rect.left, self.rect.bottom + 6))


@dataclass
class Button:
    rect: pygame.Rect
    label: str
    action: str
    primary: bool = False
    active: bool = False

    def hit(self, pos):
        return self.rect.collidepoint(pos)

    def draw(self, surface, font):
        fill = (31, 188, 162) if self.primary else PANEL_BG_2
        border = (72, 225, 196) if self.primary else ACCENT_2 if self.active else LINE
        text_color = (7, 18, 17) if self.primary else TEXT
        pygame.draw.rect(surface, fill, self.rect, border_radius=10)
        pygame.draw.rect(surface, border, self.rect, width=2, border_radius=10)
        surf = font.render(self.label, True, text_color)
        surface.blit(surf, surf.get_rect(center=self.rect.center))


@dataclass
class Molecule:
    x: float
    y: float
    vx: float
    vy: float
    radius: float
    trail: deque = field(default_factory=lambda: deque(maxlen=7))


class GasPressureLab:
    def __init__(self, smoke_test=False):
        pygame.init()
        flags = pygame.HIDDEN if smoke_test else 0
        self.screen = pygame.display.set_mode((WINDOW_WIDTH, WINDOW_HEIGHT), flags)
        pygame.display.set_caption("Gas Pressure Lab - Python")
        self.clock = pygame.time.Clock()
        self.smoke_test = smoke_test

        self.font_small = pygame.font.SysFont("Segoe UI", 16)
        self.font = pygame.font.SysFont("Segoe UI", 20)
        self.font_big = pygame.font.SysFont("Segoe UI", 34, bold=True)
        self.font_title = pygame.font.SysFont("Segoe UI", 42, bold=True)

        self.panel_rect = pygame.Rect(SIM_WIDTH, 0, PANEL_WIDTH, WINDOW_HEIGHT)
        self.viewport = pygame.Rect(28, 92, SIM_WIDTH - 56, WINDOW_HEIGHT - 140)
        self.chamber_center = (self.viewport.centerx, self.viewport.centery + 26)
        self.base_chamber_size = (730, 520)
        self.chamber_size = list(self.base_chamber_size)

        self.temperature = 1.1
        self.target_molecules = 220
        self.volume_scale = 0.92
        self.paused = False
        self.show_trails = True
        self.particle_collisions_total = 0
        self.wall_collisions_total = 0
        self.wall_collisions_second = 0
        self.particle_collisions_second = 0
        self.wall_collisions_bucket = 0
        self.particle_collisions_bucket = 0
        self.second_timer = 0.0
        self.pressure = 0.0
        self.pressure_history = deque([0.0] * 180, maxlen=180)
        self.wall_impulse_accumulator = 0.0

        self.buttons = []
        self.sliders = []
        self.build_ui()

        self.molecules = []
        self.reset_simulation()

    def build_ui(self):
        x = SIM_WIDTH + 28
        w = PANEL_WIDTH - 56

        self.temp_slider = Slider(pygame.Rect(x, 160, w, 16), "Temperature", 0.2, 4.0, self.temperature, 0.05, "x", 2)
        self.count_slider = Slider(pygame.Rect(x, 262, w, 16), "Molecules", 40, 520, self.target_molecules, 5, "", 0)
        self.volume_slider = Slider(pygame.Rect(x, 364, w, 16), "Container volume", 0.45, 1.0, self.volume_scale, 0.01, "x", 2)
        self.sliders = [self.temp_slider, self.count_slider, self.volume_slider]

        self.pause_button = Button(pygame.Rect(x + 224, 28, 92, 40), "Pause", "pause")
        self.reset_button = Button(pygame.Rect(x, 454, 150, 42), "Reset", "reset")
        self.trails_button = Button(pygame.Rect(x + 162, 454, 150, 42), "Trails On", "trails", primary=True)
        self.buttons = [self.pause_button, self.reset_button, self.trails_button]

    def chamber_rect(self):
        width = int(self.base_chamber_size[0] * self.volume_scale)
        height = int(self.base_chamber_size[1] * self.volume_scale)
        rect = pygame.Rect(0, 0, width, height)
        rect.center = self.chamber_center
        return rect

    def target_speed(self):
        return 85.0 * math.sqrt(self.temperature)

    def molecule_radius(self):
        return clamp(5.8 - (self.target_molecules - 40) * 0.0045, 2.8, 5.8)

    def color_for_speed(self, speed):
        t = clamp(speed / max(1.0, self.target_speed() * 1.7), 0.0, 1.0)
        cold = (89, 191, 255)
        warm = (255, 189, 86)
        hot = (255, 118, 96)
        if t < 0.55:
            return mix_color(cold, warm, t / 0.55)
        return mix_color(warm, hot, (t - 0.55) / 0.45)

    def thermalize_velocity(self):
        angle = random.random() * math.tau
        speed = self.target_speed() * random.uniform(0.72, 1.28)
        return math.cos(angle) * speed, math.sin(angle) * speed

    def reset_simulation(self):
        self.molecules.clear()
        chamber = self.chamber_rect().inflate(-24, -24)
        radius = self.molecule_radius()
        attempts = 0
        target = int(self.count_slider.value)
        while len(self.molecules) < target and attempts < target * 80:
            attempts += 1
            x = random.uniform(chamber.left + radius, chamber.right - radius)
            y = random.uniform(chamber.top + radius, chamber.bottom - radius)
            if any((m.x - x) ** 2 + (m.y - y) ** 2 < (m.radius + radius + 2) ** 2 for m in self.molecules):
                continue
            vx, vy = self.thermalize_velocity()
            molecule = Molecule(x, y, vx, vy, radius)
            molecule.trail.append((x, y))
            self.molecules.append(molecule)
        self.particle_collisions_total = 0
        self.wall_collisions_total = 0
        self.wall_collisions_second = 0
        self.particle_collisions_second = 0
        self.wall_collisions_bucket = 0
        self.particle_collisions_bucket = 0
        self.pressure = 0.0
        self.pressure_history.clear()
        self.pressure_history.extend([0.0] * 180)
        self.wall_impulse_accumulator = 0.0

    def apply_ui(self):
        old_target = self.target_molecules
        old_volume = self.volume_scale
        self.temperature = self.temp_slider.value
        self.target_molecules = int(self.count_slider.value)
        self.volume_scale = self.volume_slider.value
        self.sync_molecule_count()
        if abs(self.volume_scale - old_volume) > 1e-6:
            self.scale_container(old_volume, self.volume_scale)
        if old_target != self.target_molecules:
            self.resize_molecules()

    def scale_container(self, old_scale, new_scale):
        if old_scale <= 0:
            return
        old_rect = pygame.Rect(0, 0, int(self.base_chamber_size[0] * old_scale), int(self.base_chamber_size[1] * old_scale))
        old_rect.center = self.chamber_center
        new_rect = self.chamber_rect()
        for mol in self.molecules:
            nx = (mol.x - old_rect.centerx) / max(1.0, old_rect.width * 0.5)
            ny = (mol.y - old_rect.centery) / max(1.0, old_rect.height * 0.5)
            mol.x = new_rect.centerx + nx * new_rect.width * 0.5
            mol.y = new_rect.centery + ny * new_rect.height * 0.5
            mol.x = clamp(mol.x, new_rect.left + mol.radius, new_rect.right - mol.radius)
            mol.y = clamp(mol.y, new_rect.top + mol.radius, new_rect.bottom - mol.radius)

    def sync_molecule_count(self):
        target = self.target_molecules
        radius = self.molecule_radius()
        chamber = self.chamber_rect().inflate(-24, -24)
        if len(self.molecules) > target:
            self.molecules = self.molecules[:target]
        while len(self.molecules) < target:
            placed = False
            for _ in range(200):
                x = random.uniform(chamber.left + radius, chamber.right - radius)
                y = random.uniform(chamber.top + radius, chamber.bottom - radius)
                if any((m.x - x) ** 2 + (m.y - y) ** 2 < (m.radius + radius + 1) ** 2 for m in self.molecules):
                    continue
                vx, vy = self.thermalize_velocity()
                mol = Molecule(x, y, vx, vy, radius)
                mol.trail.append((x, y))
                self.molecules.append(mol)
                placed = True
                break
            if not placed:
                break

    def resize_molecules(self):
        radius = self.molecule_radius()
        chamber = self.chamber_rect().inflate(-18, -18)
        for mol in self.molecules:
            mol.radius = radius
            mol.x = clamp(mol.x, chamber.left + radius, chamber.right - radius)
            mol.y = clamp(mol.y, chamber.top + radius, chamber.bottom - radius)

    def thermostat(self, dt):
        if not self.molecules:
            return
        total = 0.0
        for mol in self.molecules:
            total += mol.vx * mol.vx + mol.vy * mol.vy
        rms = math.sqrt(total / len(self.molecules))
        target = self.target_speed()
        if rms < 1e-6:
            return
        adjust = clamp((target / rms - 1.0) * dt * 1.2, -0.08, 0.08)
        scale = 1.0 + adjust
        for mol in self.molecules:
            mol.vx *= scale
            mol.vy *= scale

    def update_molecules(self, dt):
        chamber = self.chamber_rect().inflate(-12, -12)
        self.wall_impulse_accumulator = 0.0
        radius = self.molecule_radius()
        for mol in self.molecules:
            mol.radius = radius
            mol.x += mol.vx * dt
            mol.y += mol.vy * dt

            if mol.x - mol.radius < chamber.left:
                mol.x = chamber.left + mol.radius
                self.wall_impulse_accumulator += abs(mol.vx) * 2.0
                mol.vx *= -1.0
                self.wall_collisions_total += 1
                self.wall_collisions_bucket += 1
            elif mol.x + mol.radius > chamber.right:
                mol.x = chamber.right - mol.radius
                self.wall_impulse_accumulator += abs(mol.vx) * 2.0
                mol.vx *= -1.0
                self.wall_collisions_total += 1
                self.wall_collisions_bucket += 1

            if mol.y - mol.radius < chamber.top:
                mol.y = chamber.top + mol.radius
                self.wall_impulse_accumulator += abs(mol.vy) * 2.0
                mol.vy *= -1.0
                self.wall_collisions_total += 1
                self.wall_collisions_bucket += 1
            elif mol.y + mol.radius > chamber.bottom:
                mol.y = chamber.bottom - mol.radius
                self.wall_impulse_accumulator += abs(mol.vy) * 2.0
                mol.vy *= -1.0
                self.wall_collisions_total += 1
                self.wall_collisions_bucket += 1

            if self.show_trails:
                mol.trail.append((mol.x, mol.y))
            else:
                mol.trail.clear()
                mol.trail.append((mol.x, mol.y))

    def solve_collisions(self):
        cell_size = max(8.0, self.molecule_radius() * 3.0)
        grid = defaultdict(list)
        for idx, mol in enumerate(self.molecules):
            cell = (int(mol.x // cell_size), int(mol.y // cell_size))
            grid[cell].append(idx)

        checked = set()
        for cell, indices in grid.items():
            neighbors = [
                cell,
                (cell[0] + 1, cell[1]),
                (cell[0], cell[1] + 1),
                (cell[0] + 1, cell[1] + 1),
                (cell[0] - 1, cell[1] + 1),
            ]
            candidate_indices = []
            for key in neighbors:
                candidate_indices.extend(grid.get(key, []))
            for i in indices:
                for j in candidate_indices:
                    if i >= j or (i, j) in checked:
                        continue
                    checked.add((i, j))
                    a = self.molecules[i]
                    b = self.molecules[j]
                    dx = b.x - a.x
                    dy = b.y - a.y
                    dist_sq = dx * dx + dy * dy
                    min_dist = a.radius + b.radius
                    if dist_sq <= 1e-8 or dist_sq > min_dist * min_dist:
                        continue
                    dist = math.sqrt(dist_sq)
                    nx = dx / dist
                    ny = dy / dist
                    overlap = min_dist - dist
                    a.x -= nx * overlap * 0.5
                    a.y -= ny * overlap * 0.5
                    b.x += nx * overlap * 0.5
                    b.y += ny * overlap * 0.5

                    rvx = a.vx - b.vx
                    rvy = a.vy - b.vy
                    speed_along_normal = rvx * nx + rvy * ny
                    if speed_along_normal > 0:
                        continue

                    impulse = -speed_along_normal
                    a.vx += -impulse * nx
                    a.vy += -impulse * ny
                    b.vx += impulse * nx
                    b.vy += impulse * ny
                    self.particle_collisions_total += 1
                    self.particle_collisions_bucket += 1

    def update_pressure(self, dt):
        chamber = self.chamber_rect()
        perimeter = max(1.0, 2.0 * (chamber.width + chamber.height))
        frame_pressure = self.wall_impulse_accumulator / max(1e-5, dt * perimeter)
        self.pressure = lerp(self.pressure, frame_pressure, 0.18)
        self.pressure_history.append(self.pressure)

    def update_collision_counters(self, dt):
        self.second_timer += dt
        if self.second_timer >= 1.0:
            self.second_timer -= 1.0
            self.wall_collisions_second = self.wall_collisions_bucket
            self.particle_collisions_second = self.particle_collisions_bucket
            self.wall_collisions_bucket = 0
            self.particle_collisions_bucket = 0

    def update(self, dt):
        if self.paused:
            return
        self.apply_ui()
        self.update_molecules(dt)
        self.solve_collisions()
        self.thermostat(dt)
        self.update_pressure(dt)
        self.update_collision_counters(dt)

    def molecule_draw_radius(self, molecule):
        return int(molecule.radius)

    def draw_background(self):
        self.screen.fill(BG)
        pygame.draw.rect(self.screen, SIM_BG, self.screen.get_rect())
        pygame.draw.rect(self.screen, PANEL_BG, self.panel_rect)
        pygame.draw.line(self.screen, LINE, (SIM_WIDTH, 0), (SIM_WIDTH, WINDOW_HEIGHT), 2)

        glow = pygame.Surface((SIM_WIDTH, WINDOW_HEIGHT), pygame.SRCALPHA)
        pygame.draw.circle(glow, (34, 79, 104, 70), (self.viewport.centerx - 140, self.viewport.top + 180), 260)
        pygame.draw.circle(glow, (24, 162, 138, 55), (self.viewport.centerx + 180, self.viewport.bottom - 120), 240)
        self.screen.blit(glow, (0, 0))

    def draw_chamber(self):
        chamber = self.chamber_rect()
        shell = chamber.inflate(40, 40)
        pygame.draw.rect(self.screen, (16, 22, 29), shell, border_radius=28)
        pygame.draw.rect(self.screen, (45, 61, 72), shell, width=2, border_radius=28)

        glass = pygame.Surface(chamber.size, pygame.SRCALPHA)
        pygame.draw.rect(glass, (30, 54, 69, 80), glass.get_rect(), border_radius=24)
        self.screen.blit(glass, chamber.topleft)

        inner = chamber.inflate(-12, -12)
        fill_surface = pygame.Surface(inner.size, pygame.SRCALPHA)
        for y in range(inner.height):
            t = y / max(1, inner.height - 1)
            left = mix_color((24, 44, 58), (11, 18, 26), t)
            pygame.draw.line(fill_surface, (*left, 255), (0, y), (inner.width, y))
        self.screen.blit(fill_surface, inner.topleft)

        for i in range(0, inner.width, 36):
            alpha = 18 + int(14 * math.sin(pygame.time.get_ticks() * 0.0013 + i * 0.03))
            pygame.draw.line(self.screen, (255, 255, 255, alpha), (inner.left + i, inner.top), (inner.left + i + 22, inner.bottom), 1)

        pygame.draw.rect(self.screen, (182, 214, 229), chamber, width=3, border_radius=24)
        pygame.draw.rect(self.screen, (255, 255, 255), pygame.Rect(chamber.left + 18, chamber.top + 14, 90, 8), border_radius=4)
        pygame.draw.rect(self.screen, (215, 236, 246), pygame.Rect(chamber.left + 22, chamber.top + 30, 42, chamber.height - 60), width=1, border_radius=16)

    def draw_molecules(self):
        trail_layer = pygame.Surface((SIM_WIDTH, WINDOW_HEIGHT), pygame.SRCALPHA)
        glow_layer = pygame.Surface((SIM_WIDTH, WINDOW_HEIGHT), pygame.SRCALPHA)
        for mol in self.molecules:
            if self.show_trails and len(mol.trail) > 1:
                for i in range(1, len(mol.trail)):
                    a = mol.trail[i - 1]
                    b = mol.trail[i]
                    fade = i / len(mol.trail)
                    color = (*self.color_for_speed(math.hypot(mol.vx, mol.vy)), int(80 * fade))
                    pygame.draw.line(trail_layer, color, a, b, max(1, int(mol.radius * 0.45)))

        self.screen.blit(trail_layer, (0, 0))

        ordered = sorted(self.molecules, key=lambda m: math.hypot(m.vx, m.vy))
        for mol in ordered:
            speed = math.hypot(mol.vx, mol.vy)
            color = self.color_for_speed(speed)
            radius = self.molecule_draw_radius(mol)

            pygame.draw.circle(glow_layer, (*color, 34), (int(mol.x), int(mol.y)), radius * 2)

            pygame.draw.circle(self.screen, mix_color(color, (0, 0, 0), 0.08), (int(mol.x), int(mol.y)), radius)
            pygame.draw.circle(self.screen, mix_color(color, WHITE, 0.2), (int(mol.x - radius * 0.18), int(mol.y - radius * 0.18)), max(2, int(radius * 0.82)))
            pygame.draw.circle(self.screen, mix_color(color, WHITE, 0.55), (int(mol.x - radius * 0.32), int(mol.y - radius * 0.32)), max(2, int(radius * 0.26)))
        self.screen.blit(glow_layer, (0, 0))

    def draw_pressure_graph(self):
        rect = pygame.Rect(self.viewport.left, self.viewport.bottom + 20, self.viewport.width, 76)
        pygame.draw.rect(self.screen, PANEL_BG_2, rect, border_radius=14)
        pygame.draw.rect(self.screen, LINE, rect, width=1, border_radius=14)

        if len(self.pressure_history) > 1:
            high = max(1e-5, max(self.pressure_history))
            points = []
            for i, value in enumerate(self.pressure_history):
                x = rect.left + 10 + i * (rect.width - 20) / max(1, len(self.pressure_history) - 1)
                y = rect.bottom - 10 - (value / high) * (rect.height - 20)
                points.append((x, y))
            pygame.draw.lines(self.screen, ACCENT, False, points, 2)

        draw_text(self.screen, self.font_small, "Pressure history", MUTED, (rect.left + 12, rect.top + 8))

    def draw_hud(self):
        draw_text(self.screen, self.font_small, "KINETIC GAS LAB", ACCENT, (30, 24))
        title = self.font_title.render("Pressure From Molecular Collisions", True, TEXT)
        self.screen.blit(title, (30, 44))

        metrics = [
            (SIM_WIDTH - 266, f"{int(self.clock.get_fps())} fps"),
            (SIM_WIDTH - 178, f"{len(self.molecules)} mol"),
            (SIM_WIDTH - 88, f"{self.pressure:.3f}"),
        ]
        for x, label in metrics:
            rect = pygame.Rect(x, 28, 76, 38)
            pygame.draw.rect(self.screen, (17, 24, 28), rect, border_radius=10)
            pygame.draw.rect(self.screen, LINE, rect, width=1, border_radius=10)
            draw_text(self.screen, self.font_small, label, TEXT, (rect.left + 10, rect.top + 11))

    def info_line(self, surface, x, y, label, value):
        draw_text(surface, self.font_small, label, MUTED, (x, y))
        draw_text(surface, self.font_small, value, TEXT, (x + 166, y))

    def draw_panel(self):
        draw_text(self.screen, self.font_small, "CONTROLS", ACCENT, (SIM_WIDTH + 28, 24))
        draw_text(self.screen, self.font_big, "Simulation Lab", TEXT, (SIM_WIDTH + 28, 42))
        self.pause_button.label = "Resume" if self.paused else "Pause"
        self.trails_button.label = "Trails On" if self.show_trails else "Trails Off"
        self.trails_button.primary = self.show_trails

        for button in self.buttons:
            button.draw(self.screen, self.font_small)
        for slider in self.sliders:
            slider.draw(self.screen, self.font_small, self.font_small)

        info_rect = pygame.Rect(SIM_WIDTH + 28, 536, PANEL_WIDTH - 56, 282)
        pygame.draw.rect(self.screen, PANEL_BG_2, info_rect, border_radius=12)
        pygame.draw.rect(self.screen, LINE, info_rect, width=1, border_radius=12)

        draw_text(self.screen, self.font_small, "Live readout", ACCENT_2, (info_rect.left + 12, info_rect.top + 12))
        self.info_line(self.screen, info_rect.left + 12, info_rect.top + 42, "Pressure", f"{self.pressure:.4f}")
        self.info_line(self.screen, info_rect.left + 12, info_rect.top + 66, "Avg speed", f"{self.target_speed():.1f} px/s")
        self.info_line(self.screen, info_rect.left + 12, info_rect.top + 90, "Wall hits / s", str(self.wall_collisions_second))
        self.info_line(self.screen, info_rect.left + 12, info_rect.top + 114, "Particle hits / s", str(self.particle_collisions_second))
        self.info_line(self.screen, info_rect.left + 12, info_rect.top + 138, "Wall hits total", str(self.wall_collisions_total))
        self.info_line(self.screen, info_rect.left + 12, info_rect.top + 162, "Particle hits total", str(self.particle_collisions_total))

        mood = "cool" if self.temperature < 0.9 else "warm" if self.temperature < 2.0 else "hot"
        texture = {
            "cool": "tight blue motion",
            "warm": "amber active flow",
            "hot": "red fast turbulence",
        }[mood]
        self.info_line(self.screen, info_rect.left + 12, info_rect.top + 186, "Visual state", texture)
        self.info_line(self.screen, info_rect.left + 12, info_rect.top + 210, "Container scale", f"{self.volume_scale:.2f}x")
        self.info_line(self.screen, info_rect.left + 12, info_rect.top + 234, "Molecule radius", f"{self.molecule_radius():.1f}px")

    def draw(self):
        self.draw_background()
        self.draw_chamber()
        self.draw_molecules()
        self.draw_pressure_graph()
        self.draw_hud()
        self.draw_panel()
        pygame.display.flip()

    def handle_event(self, event):
        changed = False
        for slider in self.sliders:
            if slider.handle(event):
                changed = True

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for button in self.buttons:
                if button.hit(event.pos):
                    if button.action == "pause":
                        self.paused = not self.paused
                    elif button.action == "reset":
                        self.apply_ui()
                        self.reset_simulation()
                    elif button.action == "trails":
                        self.show_trails = not self.show_trails
                    return

        if changed:
            self.apply_ui()

    def run(self):
        frames = 0
        running = True
        while running:
            dt = self.clock.tick(60) / 1000.0
            frames += 1
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                    break
                self.handle_event(event)

            self.update(dt)
            self.draw()

            if self.smoke_test and frames > 14:
                running = False

        pygame.quit()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke-test", action="store_true")
    args = parser.parse_args()
    GasPressureLab(smoke_test=args.smoke_test).run()


if __name__ == "__main__":
    main()
