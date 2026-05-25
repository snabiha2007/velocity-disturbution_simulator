import argparse
import math
import random
from dataclasses import dataclass

import pygame


WINDOW_WIDTH = 1440
WINDOW_HEIGHT = 860
PANEL_WIDTH = 380
SIM_WIDTH = WINDOW_WIDTH - PANEL_WIDTH

BG = (7, 10, 13)
SIM_BG = (10, 16, 20)
PANEL_BG = (20, 26, 31)
PANEL_BG_2 = (28, 36, 41)
TEXT = (238, 244, 246)
MUTED = (162, 178, 186)
ACCENT = (52, 219, 189)
ACCENT_2 = (255, 204, 110)
LINE = (56, 70, 78)
WHITE = (255, 255, 255)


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
class Vec3:
    x: float
    y: float
    z: float

    def __add__(self, other):
        return Vec3(self.x + other.x, self.y + other.y, self.z + other.z)

    def __sub__(self, other):
        return Vec3(self.x - other.x, self.y - other.y, self.z - other.z)

    def __mul__(self, scalar):
        return Vec3(self.x * scalar, self.y * scalar, self.z * scalar)

    __rmul__ = __mul__

    def dot(self, other):
        return self.x * other.x + self.y * other.y + self.z * other.z

    def cross(self, other):
        return Vec3(
            self.y * other.z - self.z * other.y,
            self.z * other.x - self.x * other.z,
            self.x * other.y - self.y * other.x,
        )

    def length(self):
        return math.sqrt(self.x * self.x + self.y * self.y + self.z * self.z)

    def normalized(self):
        l = self.length()
        if l < 1e-7:
            return Vec3(0.0, 0.0, 0.0)
        return self * (1.0 / l)


@dataclass
class FluidPreset:
    name: str
    density: float
    viscosity: float
    base_color: tuple[int, int, int]
    top_color: tuple[int, int, int]
    drag: float
    mood: str


FLUIDS = {
    "water": FluidPreset("Water", 998, 0.001, (42, 132, 214), (111, 216, 255), 0.92, "water"),
    "oil": FluidPreset("Oil", 870, 0.065, (104, 78, 36), (191, 152, 88), 1.55, "oil"),
    "honey": FluidPreset("Honey", 1420, 6.5, (165, 106, 26), (244, 190, 86), 7.4, "honey"),
    "lava": FluidPreset("Lava", 3100, 14.0, (128, 26, 12), (255, 112, 46), 9.5, "lava"),
    "gas": FluidPreset("Air-like gas", 1.2, 0.000018, (120, 154, 184), (202, 229, 245), 0.08, "gas"),
}


class Button:
    def __init__(self, rect, label, action, kind="normal"):
        self.rect = pygame.Rect(rect)
        self.label = label
        self.action = action
        self.kind = kind
        self.active = False

    def draw(self, surface, font):
        if self.kind == "primary":
            fill = (31, 188, 162)
            border = (67, 221, 191)
            text_color = (6, 18, 18)
        else:
            fill = PANEL_BG_2
            border = ACCENT_2 if self.active else LINE
            text_color = TEXT
        pygame.draw.rect(surface, fill, self.rect, border_radius=10)
        pygame.draw.rect(surface, border, self.rect, width=2, border_radius=10)
        text_surf = font.render(self.label, True, text_color)
        surface.blit(text_surf, text_surf.get_rect(center=self.rect.center))

    def hit(self, pos):
        return self.rect.collidepoint(pos)


class Slider:
    def __init__(self, rect, label, minimum, maximum, value, step=1.0, suffix="", decimals=0):
        self.rect = pygame.Rect(rect)
        self.label = label
        self.minimum = minimum
        self.maximum = maximum
        self.value = value
        self.step = step
        self.suffix = suffix
        self.decimals = decimals
        self.dragging = False

    def set_from_mouse(self, mx):
        t = clamp((mx - self.rect.left) / max(1, self.rect.width), 0.0, 1.0)
        raw = lerp(self.minimum, self.maximum, t)
        snapped = round(raw / self.step) * self.step
        self.value = clamp(snapped, self.minimum, self.maximum)

    def format_value(self):
        return f"{self.value:.{self.decimals}f}{self.suffix}"

    def handle(self, event):
        changed = False
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and self.rect.inflate(0, 18).collidepoint(event.pos):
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
        draw_text(surface, label_font, self.label, MUTED, (self.rect.left, self.rect.top - 32))
        pygame.draw.line(surface, (70, 84, 92), (self.rect.left, self.rect.centery), (self.rect.right, self.rect.centery), 6)
        t = (self.value - self.minimum) / (self.maximum - self.minimum)
        knob_x = int(self.rect.left + t * self.rect.width)
        pygame.draw.line(surface, ACCENT, (self.rect.left, self.rect.centery), (knob_x, self.rect.centery), 6)
        pygame.draw.circle(surface, WHITE, (knob_x, self.rect.centery), 10)
        draw_text(surface, value_font, self.format_value(), TEXT, (self.rect.left, self.rect.bottom + 6))


@dataclass
class Particle:
    pos: Vec3
    vel: Vec3
    seed: float


@dataclass
class Ripple:
    x: float
    z: float
    age: float
    strength: float


@dataclass
class Impulse:
    pos: Vec3
    vec: Vec3
    age: float = 0.0


class Body:
    def __init__(self, shape, radius, density, pos):
        self.shape = shape
        self.radius = radius
        self.density = density
        self.pos = pos
        self.vel = Vec3(0.0, 0.0, 0.0)
        self.spin = Vec3(random.uniform(-0.6, 0.6), random.uniform(-0.6, 0.6), random.uniform(-0.6, 0.6))
        self.rot = Vec3(random.random(), random.random(), random.random())
        self.selected = False
        self.dragged = False
        self.drag_offset = Vec3(0.0, 0.0, 0.0)
        self.drag_history = []
        self.refresh()

    def refresh(self):
        if self.shape == "box":
            side = self.radius * 2.05
            self.volume = side ** 3
        elif self.shape == "capsule":
            cyl_h = self.radius * 2.1
            self.volume = math.pi * self.radius * self.radius * cyl_h + (4.0 / 3.0) * math.pi * self.radius ** 3
        else:
            self.volume = (4.0 / 3.0) * math.pi * self.radius ** 3


class Obstacle:
    def __init__(self, x, z):
        self.pos = Vec3(x, 0.9, z)
        self.radius = 0.24
        self.height = 1.75


class SimulationApp:
    def __init__(self, smoke_test=False):
        pygame.init()
        flags = pygame.HIDDEN if smoke_test else 0
        self.screen = pygame.display.set_mode((WINDOW_WIDTH, WINDOW_HEIGHT), flags)
        pygame.display.set_caption("Liquid Physics World - Python 3D")
        self.clock = pygame.time.Clock()
        self.smoke_test = smoke_test

        self.font_small = pygame.font.SysFont("Segoe UI", 16)
        self.font = pygame.font.SysFont("Segoe UI", 20)
        self.font_big = pygame.font.SysFont("Segoe UI", 34, bold=True)
        self.font_title = pygame.font.SysFont("Segoe UI", 44, bold=True)

        self.sim_rect = pygame.Rect(0, 0, SIM_WIDTH, WINDOW_HEIGHT)
        self.panel_rect = pygame.Rect(SIM_WIDTH, 0, PANEL_WIDTH, WINDOW_HEIGHT)
        self.viewport = pygame.Rect(26, 82, SIM_WIDTH - 52, WINDOW_HEIGHT - 124)

        self.tank_half_w = 2.6
        self.tank_half_d = 1.8
        self.tank_height = 3.25
        self.fluid_height = 2.1

        self.camera_pos = Vec3(6.8, 4.8, 8.0)
        self.camera_target = Vec3(0.0, 1.45, 0.0)
        self.fov = math.radians(54)
        self.update_camera_basis()

        self.current_preset = "water"
        self.fluid = FluidPreset(**FLUIDS["water"].__dict__)
        self.gravity = 9.8
        self.time_scale = 1.0
        self.paused = False
        self.tool = "place_body"
        self.body_shape = "sphere"
        self.body_density = 720.0
        self.body_size = 0.32
        self.selected_body = None
        self.dragged_body = None
        self.mouse_in_view = False
        self.hover_point = Vec3(0.0, self.fluid_height + 0.4, 0.0)
        self.bodies = []
        self.obstacles = []
        self.impulses = []
        self.ripples = []
        self.particles = []
        self.last_energy = 0.0

        self.build_particles()
        self.build_ui()
        self.sync_selected_label()

    def update_camera_basis(self):
        self.forward = (self.camera_target - self.camera_pos).normalized()
        world_up = Vec3(0.0, 1.0, 0.0)
        self.right = self.forward.cross(world_up).normalized() * -1.0
        self.up = self.right.cross(self.forward).normalized()
        self.proj_scale = (self.viewport.height * 0.5) / math.tan(self.fov * 0.5)

    def project(self, point):
        rel = point - self.camera_pos
        cx = rel.dot(self.right)
        cy = rel.dot(self.up)
        cz = rel.dot(self.forward)
        if cz <= 0.1:
            return None
        sx = self.viewport.centerx + (cx / cz) * self.proj_scale
        sy = self.viewport.centery - (cy / cz) * self.proj_scale
        scale = self.proj_scale / cz
        return sx, sy, cz, scale

    def ray_from_screen(self, pos):
        nx = (pos[0] - self.viewport.centerx) / self.proj_scale
        ny = -(pos[1] - self.viewport.centery) / self.proj_scale
        ray = (self.forward + self.right * nx + self.up * ny).normalized()
        return self.camera_pos, ray

    def ray_plane_intersection(self, pos, plane_point, plane_normal):
        origin, ray = self.ray_from_screen(pos)
        denom = ray.dot(plane_normal)
        if abs(denom) < 1e-6:
            return None
        t = (plane_point - origin).dot(plane_normal) / denom
        if t <= 0.0:
            return None
        return origin + ray * t

    def build_particles(self):
        self.particles.clear()
        for _ in range(900):
            self.particles.append(
                Particle(
                    Vec3(
                        random.uniform(-self.tank_half_w * 0.92, self.tank_half_w * 0.92),
                        random.uniform(0.12, self.fluid_height - 0.06),
                        random.uniform(-self.tank_half_d * 0.92, self.tank_half_d * 0.92),
                    ),
                    Vec3(random.uniform(-0.05, 0.05), 0.0, random.uniform(-0.05, 0.05)),
                    random.random() * 100.0,
                )
            )

    def build_ui(self):
        x = SIM_WIDTH + 28
        w = PANEL_WIDTH - 56
        self.buttons = []
        self.preset_buttons = []
        row_w = (w - 10) // 2
        preset_y = 118
        keys = list(FLUIDS.keys())
        for i, key in enumerate(keys):
            bx = x + (i % 2) * (row_w + 10)
            by = preset_y + (i // 2) * 46
            btn = Button((bx, by, row_w, 38), FLUIDS[key].name, ("preset", key))
            self.buttons.append(btn)
            self.preset_buttons.append(btn)

        self.fluid_density_slider = Slider((x, 272, w, 16), "Fluid density", 1, 3600, self.fluid.density, 1, " kg/m3")
        self.shape_buttons = [
            Button((x, 354, 98, 38), "Sphere", ("shape", "sphere")),
            Button((x + 108, 354, 98, 38), "Box", ("shape", "box")),
            Button((x + 216, 354, 98, 38), "Capsule", ("shape", "capsule")),
        ]
        self.buttons.extend(self.shape_buttons)

        self.object_density_slider = Slider((x, 438, w, 16), "Object density", 120, 2400, self.body_density, 20, " kg/m3")
        self.object_size_slider = Slider((x, 522, w, 16), "Object size", 0.18, 0.52, self.body_size, 0.01, " m", decimals=2)
        self.gravity_slider = Slider((x, 606, w, 16), "Gravity", 0, 22, self.gravity, 0.2, " m/s2", decimals=1)
        self.time_slider = Slider((x, 690, w, 16), "Time scale", 0.08, 1.5, self.time_scale, 0.02, "x", decimals=2)
        self.sliders = [
            self.fluid_density_slider,
            self.object_density_slider,
            self.object_size_slider,
            self.gravity_slider,
            self.time_slider,
        ]

        self.place_button = Button((x, 748, 150, 42), "Place Selected", ("tool", "place_body"), "primary")
        self.obstacle_button = Button((x + 162, 748, 150, 42), "Place Obstacle", ("tool", "place_obstacle"))
        self.push_button = Button((x, 798, 150, 42), "Push Fluid", ("tool", "push_fluid"))
        self.reset_button = Button((x + 162, 798, 150, 42), "Reset", ("reset", None))
        self.pause_button = Button((x + 220, 28, 92, 40), "Pause", ("pause", None))
        self.buttons.extend([self.place_button, self.obstacle_button, self.push_button, self.reset_button, self.pause_button])

    def sync_selected_label(self):
        if self.selected_body:
            self.selected_label = f"{self.selected_body.shape} {self.selected_body.radius:.2f} m / {int(self.selected_body.density)} kg/m3"
        else:
            self.selected_label = f"preview {self.body_shape} {self.body_size:.2f} m / {int(self.body_density)} kg/m3"

    def set_preset(self, key):
        preset = FLUIDS[key]
        self.current_preset = key
        self.fluid = FluidPreset(preset.name, preset.density, preset.viscosity, preset.base_color, preset.top_color, preset.drag, preset.mood)
        self.fluid_density_slider.value = self.fluid.density
        self.refresh_bodies()

    def refresh_bodies(self):
        for body in self.bodies:
            body.refresh()

    def set_shape(self, shape):
        self.body_shape = shape
        if self.selected_body:
            self.selected_body.shape = shape
            self.selected_body.refresh()
        self.sync_selected_label()

    def apply_sliders(self):
        self.fluid.density = self.fluid_density_slider.value
        self.body_density = self.object_density_slider.value
        self.body_size = self.object_size_slider.value
        self.gravity = self.gravity_slider.value
        self.time_scale = self.time_slider.value
        if self.selected_body:
            self.selected_body.shape = self.body_shape
            self.selected_body.radius = self.body_size
            self.selected_body.density = self.body_density
            self.selected_body.refresh()
            self.clamp_body(self.selected_body)
        self.refresh_bodies()
        self.sync_selected_label()

    def reset_scene(self):
        self.bodies.clear()
        self.obstacles.clear()
        self.impulses.clear()
        self.ripples.clear()
        self.selected_body = None
        self.dragged_body = None
        self.tool = "place_body"
        self.sync_selected_label()

    def select_body(self, body):
        self.selected_body = body
        for item in self.bodies:
            item.selected = item is body
        if body:
            self.body_shape = body.shape
            self.body_density = body.density
            self.body_size = body.radius
            self.object_density_slider.value = body.density
            self.object_size_slider.value = body.radius
        self.sync_selected_label()

    def clamp_body(self, body):
        body.pos.x = clamp(body.pos.x, -self.tank_half_w + body.radius, self.tank_half_w - body.radius)
        body.pos.z = clamp(body.pos.z, -self.tank_half_d + body.radius, self.tank_half_d - body.radius)
        body.pos.y = clamp(body.pos.y, body.radius, self.tank_height - body.radius)

    def density_color(self, density):
        ratio = clamp(density / max(1.0, self.fluid.density), 0.0, 2.0)
        if ratio < 1.0:
            return mix_color((255, 206, 92), (147, 222, 196), ratio)
        return mix_color((147, 222, 196), (217, 225, 232), ratio - 1.0)

    def body_projected_radius(self, body):
        proj = self.project(body.pos)
        if not proj:
            return 0
        return max(2, int(body.radius * proj[3] * 1.1))

    def fluid_velocity(self, pos, time_now):
        vx = math.sin(pos.z * 1.8 + time_now * 0.9) * 0.26
        vy = math.sin(pos.x * 1.3 + pos.z * 0.6 + time_now * 0.45) * 0.04
        vz = math.cos(pos.x * 1.5 - time_now * 0.75) * 0.22
        flow = Vec3(vx, vy, vz)
        for body in self.bodies:
            delta = pos - body.pos
            d = max(1e-4, delta.length())
            if d < body.radius * 4.4:
                gain = max(0.0, 1.0 - d / (body.radius * 4.4))
                swirl = Vec3(-delta.z, 0.08, delta.x).normalized()
                flow = flow + swirl * ((body.vel.length() + 0.12) * gain * 0.42)
                flow = flow + body.vel * (gain * 0.16)
        for impulse in self.impulses:
            delta = pos - impulse.pos
            d = max(1e-4, delta.length())
            if d < 1.1:
                flow = flow + impulse.vec * max(0.0, 1.0 - d / 1.1)
        return flow

    def submerged_fraction(self, body):
        bottom = body.pos.y - body.radius
        top = body.pos.y + body.radius
        return clamp((self.fluid_height - bottom) / max(1e-4, top - bottom), 0.0, 1.0)

    def place_body(self, point):
        x = clamp(point.x, -self.tank_half_w + self.body_size, self.tank_half_w - self.body_size)
        z = clamp(point.z, -self.tank_half_d + self.body_size, self.tank_half_d - self.body_size)
        y = clamp(max(self.fluid_height + self.body_size * 1.05, point.y), self.body_size, self.tank_height - self.body_size)
        body = Body(self.body_shape, self.body_size, self.body_density, Vec3(x, y, z))
        self.bodies.append(body)
        self.select_body(body)
        self.ripples.append(Ripple(x, z, 0.0, 0.05))
        self.tool = "select"

    def place_obstacle(self, point):
        x = clamp(point.x, -self.tank_half_w + 0.35, self.tank_half_w - 0.35)
        z = clamp(point.z, -self.tank_half_d + 0.35, self.tank_half_d - 0.35)
        self.obstacles.append(Obstacle(x, z))
        self.tool = "select"

    def inject_force(self, point):
        impulse = Impulse(point, Vec3(random.uniform(0.16, 0.3), 0.03, random.uniform(-0.14, 0.14)))
        self.impulses.append(impulse)
        self.impulses = self.impulses[-18:]
        self.ripples.append(Ripple(point.x, point.z, 0.0, 0.07))
        for body in self.bodies:
            d = (body.pos - point).length()
            if d < 1.2:
                gain = max(0.0, 1.0 - d / 1.2)
                body.vel = body.vel + impulse.vec * (gain * 0.9)

    def pick_body(self, mouse_pos):
        best = None
        best_depth = -1e9
        for body in self.bodies:
            proj = self.project(body.pos)
            if not proj:
                continue
            sx, sy, depth, scale = proj
            pr = max(10, body.radius * scale * 1.18)
            if (mouse_pos[0] - sx) ** 2 + (mouse_pos[1] - sy) ** 2 <= pr ** 2 and depth > best_depth:
                best = body
                best_depth = depth
        return best

    def start_drag_body(self, body, mouse_pos):
        self.select_body(body)
        self.dragged_body = body
        body.dragged = True
        plane_point = body.pos
        plane_normal = self.forward
        hit = self.ray_plane_intersection(mouse_pos, plane_point, plane_normal)
        if hit is None:
            hit = body.pos
        body.drag_offset = hit - body.pos
        body.drag_history = [(body.pos.x, body.pos.y, body.pos.z, pygame.time.get_ticks())]
        body.vel = Vec3(0.0, 0.0, 0.0)

    def drag_body(self, mouse_pos):
        if not self.dragged_body:
            return
        body = self.dragged_body
        hit = self.ray_plane_intersection(mouse_pos, body.pos, self.forward)
        if hit is None:
            return
        body.pos = hit - body.drag_offset
        self.clamp_body(body)
        now = pygame.time.get_ticks()
        body.drag_history.append((body.pos.x, body.pos.y, body.pos.z, now))
        body.drag_history = body.drag_history[-6:]

    def end_drag_body(self):
        if not self.dragged_body:
            return
        body = self.dragged_body
        body.dragged = False
        if len(body.drag_history) >= 2:
            x0, y0, z0, t0 = body.drag_history[0]
            x1, y1, z1, t1 = body.drag_history[-1]
            dt = max(1, t1 - t0) / 1000.0
            body.vel = Vec3((x1 - x0) / dt * 0.18, (y1 - y0) / dt * 0.18, (z1 - z0) / dt * 0.18)
        body.drag_history.clear()
        self.dragged_body = None

    def update_body(self, body, dt, time_now):
        if body.dragged:
            return
        submerged = self.submerged_fraction(body)
        flow = self.fluid_velocity(body.pos, time_now)
        density_ratio = self.fluid.density / max(1.0, body.density)
        buoy_acc = self.gravity * density_ratio * submerged
        rel = body.vel - flow
        visc = 0.18 + self.fluid.drag * 0.06 + self.fluid.viscosity * 0.035
        drag = rel * (-visc * lerp(0.25, 1.55, submerged))
        lateral_current = flow * (submerged * 0.34)

        body.vel.y += (-self.gravity + buoy_acc) * dt
        body.vel = body.vel + drag * dt + lateral_current * dt
        damping = max(0.0, 1.0 - dt * lerp(0.06, 0.52, submerged))
        body.vel = body.vel * damping
        body.pos = body.pos + body.vel * dt

        if body.pos.x - body.radius < -self.tank_half_w:
            body.pos.x = -self.tank_half_w + body.radius
            body.vel.x *= -0.34
        if body.pos.x + body.radius > self.tank_half_w:
            body.pos.x = self.tank_half_w - body.radius
            body.vel.x *= -0.34
        if body.pos.z - body.radius < -self.tank_half_d:
            body.pos.z = -self.tank_half_d + body.radius
            body.vel.z *= -0.34
        if body.pos.z + body.radius > self.tank_half_d:
            body.pos.z = self.tank_half_d - body.radius
            body.vel.z *= -0.34
        if body.pos.y - body.radius < 0.0:
            body.pos.y = body.radius
            body.vel.y *= -0.12
            body.vel.x *= 0.92
            body.vel.z *= 0.92
        if body.pos.y + body.radius > self.tank_height:
            body.pos.y = self.tank_height - body.radius
            body.vel.y *= -0.14

        for obstacle in self.obstacles:
            dx = body.pos.x - obstacle.pos.x
            dz = body.pos.z - obstacle.pos.z
            d = math.hypot(dx, dz)
            limit = body.radius + obstacle.radius
            if d < limit and d > 1e-5 and body.pos.y < obstacle.height + body.radius:
                nx = dx / d
                nz = dz / d
                body.pos.x += nx * (limit - d + 0.01)
                body.pos.z += nz * (limit - d + 0.01)
                body.vel.x *= -0.24
                body.vel.z *= -0.24

        body.rot.x += body.spin.x * dt + body.vel.z * 0.35 * dt
        body.rot.y += body.spin.y * dt + body.vel.x * 0.35 * dt
        body.rot.z += body.spin.z * dt
        if submerged > 0.05 and abs((body.pos.y - body.radius) - self.fluid_height) < body.radius * 0.2:
            self.ripples.append(Ripple(body.pos.x, body.pos.z, 0.0, 0.015 + body.vel.length() * 0.012))
            self.ripples = self.ripples[-36:]

    def update_particles(self, dt, time_now):
        energy = 0.0
        for particle in self.particles:
            flow = self.fluid_velocity(particle.pos, time_now)
            particle.vel = Vec3(
                lerp(particle.vel.x, flow.x, min(1.0, dt * 3.2)),
                lerp(particle.vel.y, flow.y, min(1.0, dt * 2.1)),
                lerp(particle.vel.z, flow.z, min(1.0, dt * 3.2)),
            )
            particle.pos = particle.pos + particle.vel * dt
            energy += particle.vel.length() ** 2
            if (
                abs(particle.pos.x) > self.tank_half_w * 0.96
                or abs(particle.pos.z) > self.tank_half_d * 0.96
                or particle.pos.y < 0.06
                or particle.pos.y > self.fluid_height
            ):
                particle.pos = Vec3(
                    random.uniform(-self.tank_half_w * 0.92, self.tank_half_w * 0.92),
                    random.uniform(0.12, self.fluid_height - 0.06),
                    random.uniform(-self.tank_half_d * 0.92, self.tank_half_d * 0.92),
                )
                particle.vel = Vec3(random.uniform(-0.05, 0.05), 0.0, random.uniform(-0.05, 0.05))
        self.last_energy = energy / len(self.particles)

    def update(self, dt):
        if self.paused:
            return
        dt *= self.time_scale
        time_now = pygame.time.get_ticks() / 1000.0
        for body in self.bodies:
            self.update_body(body, dt, time_now)
        self.update_particles(dt, time_now)
        for ripple in self.ripples:
            ripple.age += dt
        self.ripples = [r for r in self.ripples if r.age < 2.8]
        for impulse in self.impulses:
            impulse.age += dt
            impulse.vec = impulse.vec * max(0.0, 1.0 - dt * 1.55)
        self.impulses = [imp for imp in self.impulses if imp.age < 1.4]

    def surface_offset(self, x, z):
        total = 0.0
        for ripple in self.ripples:
            d = math.hypot(x - ripple.x, z - ripple.z)
            total += math.sin(d * 5.4 - ripple.age * 10.0) * math.exp(-d * 1.8 - ripple.age * 1.8) * ripple.strength
        return total

    def tank_corner(self, x_sign, y, z_sign):
        return Vec3(self.tank_half_w * x_sign, y, self.tank_half_d * z_sign)

    def face_poly(self, points3d):
        pts = []
        depth = 0.0
        for point in points3d:
            proj = self.project(point)
            if not proj:
                return None
            pts.append((proj[0], proj[1]))
            depth += proj[2]
        return pts, depth / len(points3d)

    def draw_background(self):
        self.screen.fill(BG)
        pygame.draw.rect(self.screen, PANEL_BG, self.panel_rect)
        pygame.draw.rect(self.screen, SIM_BG, self.sim_rect)
        pygame.draw.line(self.screen, LINE, (SIM_WIDTH, 0), (SIM_WIDTH, WINDOW_HEIGHT), 2)

    def draw_floor_grid(self):
        for xi in range(-4, 5):
            start = self.project(Vec3(xi * 0.6, 0.0, -self.tank_half_d))
            end = self.project(Vec3(xi * 0.6, 0.0, self.tank_half_d))
            if start and end:
                pygame.draw.line(self.screen, (24, 36, 42), start[:2], end[:2], 1)
        for zi in range(-3, 4):
            start = self.project(Vec3(-self.tank_half_w, 0.0, zi * 0.6))
            end = self.project(Vec3(self.tank_half_w, 0.0, zi * 0.6))
            if start and end:
                pygame.draw.line(self.screen, (24, 36, 42), start[:2], end[:2], 1)

    def draw_tank(self):
        self.draw_floor_grid()
        corners = {
            "lbf": self.tank_corner(-1, 0.0, 1),
            "rbf": self.tank_corner(1, 0.0, 1),
            "lbb": self.tank_corner(-1, 0.0, -1),
            "rbb": self.tank_corner(1, 0.0, -1),
            "ltf": self.tank_corner(-1, self.tank_height, 1),
            "rtf": self.tank_corner(1, self.tank_height, 1),
            "ltb": self.tank_corner(-1, self.tank_height, -1),
            "rtb": self.tank_corner(1, self.tank_height, -1),
        }
        floor_face = self.face_poly([corners["lbb"], corners["rbb"], corners["rbf"], corners["lbf"]])
        if floor_face:
            pygame.draw.polygon(self.screen, (14, 21, 25), floor_face[0])

        edges = [
            ("lbf", "rbf"), ("rbf", "rbb"), ("rbb", "lbb"), ("lbb", "lbf"),
            ("ltf", "rtf"), ("rtf", "rtb"), ("rtb", "ltb"), ("ltb", "ltf"),
            ("lbf", "ltf"), ("rbf", "rtf"), ("rbb", "rtb"), ("lbb", "ltb"),
        ]
        for a, b in edges:
            pa = self.project(corners[a])
            pb = self.project(corners[b])
            if pa and pb:
                pygame.draw.line(self.screen, (103, 124, 136), pa[:2], pb[:2], 2)

    def face_quad(self, x0, x1, y0, y1, z0, z1, mode):
        if mode == "front":
            return [Vec3(x0, y1, z1), Vec3(x1, y1, z1), Vec3(x1, y0, z1), Vec3(x0, y0, z1)]
        if mode == "right":
            return [Vec3(x1, y1, z0), Vec3(x1, y1, z1), Vec3(x1, y0, z1), Vec3(x1, y0, z0)]
        return [Vec3(x0, y1, z0), Vec3(x1, y1, z0), Vec3(x1, y1, z1), Vec3(x0, y1, z1)]

    def draw_textured_front(self, poly, mood, top_color, base_color):
        if mood == "gas":
            for i in range(10):
                t = i / 9 if i else 0.0
                left = (lerp(poly[0][0], poly[3][0], t), lerp(poly[0][1], poly[3][1], t))
                right = (lerp(poly[1][0], poly[2][0], t), lerp(poly[1][1], poly[2][1], t))
                alpha = 36 + int(24 * math.sin(pygame.time.get_ticks() * 0.002 + i))
                pygame.draw.line(self.screen, (*mix_color(top_color, WHITE, 0.45), alpha), left, right, 2)
            return

        if mood == "water":
            for i in range(16):
                t = i / 15
                wobble = math.sin(pygame.time.get_ticks() * 0.003 + i * 0.55) * 0.018
                left = (lerp(poly[0][0], poly[3][0], t), lerp(poly[0][1], poly[3][1], clamp(t + wobble, 0.0, 1.0)))
                right = (lerp(poly[1][0], poly[2][0], t), lerp(poly[1][1], poly[2][1], clamp(t - wobble, 0.0, 1.0)))
                pygame.draw.line(self.screen, mix_color(top_color, WHITE, 0.35), left, right, 1)
        elif mood == "oil":
            for i in range(10):
                t = i / 9
                shift = math.sin(pygame.time.get_ticks() * 0.0018 + i * 0.8) * 0.05
                left = (lerp(poly[0][0], poly[3][0], clamp(t + shift, 0.0, 1.0)), lerp(poly[0][1], poly[3][1], t))
                right = (lerp(poly[1][0], poly[2][0], clamp(t - shift, 0.0, 1.0)), lerp(poly[1][1], poly[2][1], t))
                color = mix_color(base_color, (190, 160, 110), 0.35 + 0.2 * math.sin(i))
                pygame.draw.line(self.screen, color, left, right, 2)
        elif mood == "honey":
            for i in range(8):
                t = i / 7
                left = (lerp(poly[0][0], poly[3][0], t), lerp(poly[0][1], poly[3][1], t))
                right = (lerp(poly[1][0], poly[2][0], t), lerp(poly[1][1], poly[2][1], t))
                pygame.draw.line(self.screen, mix_color(top_color, WHITE, 0.18), left, right, 3)
                bead_x = lerp(left[0], right[0], (math.sin(pygame.time.get_ticks() * 0.001 + i) + 1.0) * 0.5)
                bead_y = lerp(left[1], right[1], 0.42)
                pygame.draw.circle(self.screen, mix_color(top_color, WHITE, 0.35), (int(bead_x), int(bead_y)), 3)
        elif mood == "lava":
            for i in range(14):
                t = i / 13
                left = (lerp(poly[0][0], poly[3][0], t), lerp(poly[0][1], poly[3][1], t))
                right = (lerp(poly[1][0], poly[2][0], t), lerp(poly[1][1], poly[2][1], t))
                crack = mix_color(top_color, (255, 225, 116), 0.3 + 0.2 * math.sin(pygame.time.get_ticks() * 0.003 + i))
                pygame.draw.line(self.screen, crack, left, right, 2)
                ember_x = lerp(left[0], right[0], random.random() * 0.8 + 0.1)
                ember_y = lerp(left[1], right[1], 0.4)
                pygame.draw.circle(self.screen, mix_color(top_color, WHITE, 0.2), (int(ember_x), int(ember_y)), 2)

    def draw_fluid(self):
        x0, x1 = -self.tank_half_w, self.tank_half_w
        z0, z1 = -self.tank_half_d, self.tank_half_d
        y0, y1 = 0.0, self.fluid_height
        front = self.face_poly(self.face_quad(x0, x1, y0, y1, z0, z1, "front"))
        right = self.face_poly(self.face_quad(x0, x1, y0, y1, z0, z1, "right"))
        top = self.face_poly(self.face_quad(x0, x1, y0, y1, z0, z1, "top"))

        base = self.fluid.base_color
        top_color = self.fluid.top_color
        front_fill = (*base, 90 if self.fluid.mood == "gas" else 116)
        side_fill = mix_color(base, (0, 0, 0), 0.28)
        top_fill = mix_color(top_color, WHITE, 0.14)

        if right:
            overlay = pygame.Surface((WINDOW_WIDTH, WINDOW_HEIGHT), pygame.SRCALPHA)
            pygame.draw.polygon(overlay, (*side_fill, 112), right[0])
            self.screen.blit(overlay, (0, 0))
        if front:
            overlay = pygame.Surface((WINDOW_WIDTH, WINDOW_HEIGHT), pygame.SRCALPHA)
            pygame.draw.polygon(overlay, front_fill, front[0])
            self.screen.blit(overlay, (0, 0))
            self.draw_textured_front(front[0], self.fluid.mood, top_color, base)
        if top:
            overlay = pygame.Surface((WINDOW_WIDTH, WINDOW_HEIGHT), pygame.SRCALPHA)
            pygame.draw.polygon(overlay, (*top_fill, 140 if self.fluid.mood != "gas" else 76), top[0])
            self.screen.blit(overlay, (0, 0))
            self.draw_surface_details(top[0])

    def draw_surface_details(self, top_poly):
        mood = self.fluid.mood
        if mood == "water":
            for i in range(12):
                t = i / 11
                a = (lerp(top_poly[0][0], top_poly[3][0], t), lerp(top_poly[0][1], top_poly[3][1], t))
                b = (lerp(top_poly[1][0], top_poly[2][0], t), lerp(top_poly[1][1], top_poly[2][1], t))
                pygame.draw.line(self.screen, mix_color(self.fluid.top_color, WHITE, 0.38), a, b, 1)
        elif mood == "oil":
            for i in range(9):
                t = i / 8
                a = (lerp(top_poly[0][0], top_poly[1][0], t), lerp(top_poly[0][1], top_poly[1][1], t))
                b = (lerp(top_poly[3][0], top_poly[2][0], t), lerp(top_poly[3][1], top_poly[2][1], t))
                sheen = mix_color(self.fluid.top_color, (138, 184, 202), 0.22 + 0.08 * math.sin(pygame.time.get_ticks() * 0.002 + i))
                pygame.draw.line(self.screen, sheen, a, b, 2)
        elif mood == "honey":
            for i in range(7):
                t = i / 6
                a = (lerp(top_poly[0][0], top_poly[1][0], t), lerp(top_poly[0][1], top_poly[1][1], t))
                b = (lerp(top_poly[3][0], top_poly[2][0], t), lerp(top_poly[3][1], top_poly[2][1], t))
                pygame.draw.line(self.screen, mix_color(self.fluid.top_color, WHITE, 0.15), a, b, 3)
        elif mood == "lava":
            for i in range(14):
                t = random.random()
                u = random.random()
                p = (
                    lerp(lerp(top_poly[0][0], top_poly[1][0], t), lerp(top_poly[3][0], top_poly[2][0], t), u),
                    lerp(lerp(top_poly[0][1], top_poly[1][1], t), lerp(top_poly[3][1], top_poly[2][1], t), u),
                )
                pygame.draw.circle(self.screen, mix_color(self.fluid.top_color, WHITE, 0.22), (int(p[0]), int(p[1])), 2)
        elif mood == "gas":
            for i in range(10):
                center = (
                    int(lerp(top_poly[0][0], top_poly[2][0], random.random())),
                    int(lerp(top_poly[0][1], top_poly[2][1], random.random())),
                )
                pygame.draw.circle(self.screen, mix_color(self.fluid.top_color, WHITE, 0.45), center, 4, 1)

    def draw_particle_field(self):
        for particle in self.particles:
            proj = self.project(particle.pos)
            if not proj:
                continue
            sx, sy, _, scale = proj
            speed = clamp(particle.vel.length() / 0.34, 0.0, 1.0)
            pressure = clamp((self.fluid_height - particle.pos.y) / max(0.1, self.fluid_height), 0.0, 1.0)
            if self.fluid.mood == "water":
                color = mix_color((62, 199, 255), (204, 247, 255), speed * 0.4 + pressure * 0.2)
            elif self.fluid.mood == "oil":
                color = mix_color((139, 112, 69), (205, 177, 114), speed * 0.35)
            elif self.fluid.mood == "honey":
                color = mix_color((198, 138, 42), (255, 215, 107), pressure * 0.5)
            elif self.fluid.mood == "lava":
                color = mix_color((201, 60, 26), (255, 184, 90), speed * 0.5 + 0.3)
            else:
                color = mix_color((176, 208, 229), (255, 255, 255), 0.25)
            radius = max(1, int(scale * 0.03))
            pygame.draw.circle(self.screen, color, (int(sx), int(sy)), radius)

    def draw_shadow(self, body):
        base = Vec3(body.pos.x, 0.02, body.pos.z)
        proj = self.project(base)
        if not proj:
            return
        sx, sy, _, scale = proj
        rx = max(8, int(body.radius * scale * 1.3))
        rz = max(4, int(body.radius * scale * 0.55))
        shadow = pygame.Surface((rx * 3, rz * 3), pygame.SRCALPHA)
        pygame.draw.ellipse(shadow, (0, 0, 0, 90), shadow.get_rect())
        self.screen.blit(shadow, (sx - shadow.get_width() / 2, sy - shadow.get_height() / 2))

    def draw_sphere(self, body):
        self.draw_shadow(body)
        proj = self.project(body.pos)
        if not proj:
            return
        sx, sy, _, scale = proj
        radius = max(7, int(body.radius * scale * 1.12))
        color = self.density_color(body.density)
        pygame.draw.circle(self.screen, mix_color(color, (0, 0, 0), 0.2), (int(sx), int(sy)), radius)
        pygame.draw.circle(self.screen, mix_color(color, WHITE, 0.12), (int(sx - radius * 0.18), int(sy - radius * 0.16)), int(radius * 0.82))
        pygame.draw.circle(self.screen, mix_color(color, WHITE, 0.45), (int(sx - radius * 0.35), int(sy - radius * 0.35)), max(2, int(radius * 0.24)))
        pygame.draw.circle(self.screen, ACCENT_2 if body.selected else WHITE, (int(sx), int(sy)), radius, 2)

    def draw_box(self, body):
        self.draw_shadow(body)
        r = body.radius * 1.1
        corners = [
            Vec3(body.pos.x - r, body.pos.y - r, body.pos.z - r),
            Vec3(body.pos.x + r, body.pos.y - r, body.pos.z - r),
            Vec3(body.pos.x + r, body.pos.y + r, body.pos.z - r),
            Vec3(body.pos.x - r, body.pos.y + r, body.pos.z - r),
            Vec3(body.pos.x - r, body.pos.y - r, body.pos.z + r),
            Vec3(body.pos.x + r, body.pos.y - r, body.pos.z + r),
            Vec3(body.pos.x + r, body.pos.y + r, body.pos.z + r),
            Vec3(body.pos.x - r, body.pos.y + r, body.pos.z + r),
        ]
        projected = [self.project(p) for p in corners]
        if any(p is None for p in projected):
            return
        pts = [p[:2] for p in projected]
        color = self.density_color(body.density)
        top = [pts[3], pts[2], pts[6], pts[7]]
        side = [pts[1], pts[2], pts[6], pts[5]]
        front = [pts[4], pts[5], pts[6], pts[7]]
        pygame.draw.polygon(self.screen, mix_color(color, WHITE, 0.16), top)
        pygame.draw.polygon(self.screen, mix_color(color, (0, 0, 0), 0.12), side)
        pygame.draw.polygon(self.screen, color, front)
        border = ACCENT_2 if body.selected else WHITE
        pygame.draw.polygon(self.screen, border, front, 2)
        pygame.draw.polygon(self.screen, border, top, 1)
        pygame.draw.polygon(self.screen, border, side, 1)

    def draw_capsule(self, body):
        self.draw_shadow(body)
        proj = self.project(body.pos)
        if not proj:
            return
        sx, sy, _, scale = proj
        radius = max(7, int(body.radius * scale * 0.92))
        height = max(radius * 2, int(body.radius * scale * 2.7))
        rect = pygame.Rect(0, 0, radius * 2, height)
        rect.center = (int(sx), int(sy))
        color = self.density_color(body.density)
        pygame.draw.rect(self.screen, mix_color(color, (0, 0, 0), 0.08), rect, border_radius=radius)
        inner = rect.inflate(-max(2, radius // 3), -max(2, radius // 4))
        pygame.draw.rect(self.screen, mix_color(color, WHITE, 0.12), inner, border_radius=max(6, radius // 2))
        pygame.draw.circle(self.screen, mix_color(color, WHITE, 0.42), (rect.left + radius // 2, rect.top + radius // 2), max(2, radius // 3))
        pygame.draw.rect(self.screen, ACCENT_2 if body.selected else WHITE, rect, width=2, border_radius=radius)

    def draw_obstacles(self):
        for obstacle in self.obstacles:
            base = [
                Vec3(obstacle.pos.x - obstacle.radius, 0.0, obstacle.pos.z - obstacle.radius),
                Vec3(obstacle.pos.x + obstacle.radius, 0.0, obstacle.pos.z - obstacle.radius),
                Vec3(obstacle.pos.x + obstacle.radius, obstacle.height, obstacle.pos.z - obstacle.radius),
                Vec3(obstacle.pos.x - obstacle.radius, obstacle.height, obstacle.pos.z - obstacle.radius),
                Vec3(obstacle.pos.x - obstacle.radius, 0.0, obstacle.pos.z + obstacle.radius),
                Vec3(obstacle.pos.x + obstacle.radius, 0.0, obstacle.pos.z + obstacle.radius),
                Vec3(obstacle.pos.x + obstacle.radius, obstacle.height, obstacle.pos.z + obstacle.radius),
                Vec3(obstacle.pos.x - obstacle.radius, obstacle.height, obstacle.pos.z + obstacle.radius),
            ]
            projected = [self.project(p) for p in base]
            if any(p is None for p in projected):
                continue
            pts = [p[:2] for p in projected]
            front = [pts[4], pts[5], pts[6], pts[7]]
            top = [pts[3], pts[2], pts[6], pts[7]]
            side = [pts[1], pts[2], pts[6], pts[5]]
            pygame.draw.polygon(self.screen, (76, 91, 102), side)
            pygame.draw.polygon(self.screen, (90, 106, 118), top)
            pygame.draw.polygon(self.screen, (70, 83, 93), front)
            pygame.draw.polygon(self.screen, (187, 202, 210), front, 2)

    def draw_bodies(self):
        draw_list = []
        for body in self.bodies:
            proj = self.project(body.pos)
            if proj:
                draw_list.append((proj[2], body))
        draw_list.sort(reverse=True)
        for _, body in draw_list:
            if body.shape == "box":
                self.draw_box(body)
            elif body.shape == "capsule":
                self.draw_capsule(body)
            else:
                self.draw_sphere(body)

    def draw_preview(self):
        if self.tool != "place_body" or not self.mouse_in_view or self.selected_body:
            return
        preview = Body(self.body_shape, self.body_size, self.body_density, self.hover_point)
        if preview.shape == "box":
            self.draw_box(preview)
        elif preview.shape == "capsule":
            self.draw_capsule(preview)
        else:
            self.draw_sphere(preview)

    def draw_push_marker(self):
        if self.tool not in {"push_fluid", "place_obstacle", "place_body"} or not self.mouse_in_view:
            return
        proj = self.project(self.hover_point if self.tool != "place_obstacle" else Vec3(self.hover_point.x, 0.0, self.hover_point.z))
        if not proj:
            return
        sx, sy = proj[0], proj[1]
        color = WARN if self.tool == "push_fluid" else (160, 216, 255) if self.tool == "place_obstacle" else ACCENT_2
        pygame.draw.circle(self.screen, color, (int(sx), int(sy)), 10, 2)

    def draw_hud(self):
        draw_text(self.screen, self.font_small, "LIQUID PHYSICS WORLD", ACCENT, (34, 22))
        title = self.font_title.render("Python 3D Fluid + Object Sandbox", True, TEXT)
        self.screen.blit(title, (34, 40))
        metrics = [
            (SIM_WIDTH - 256, f"{int(self.clock.get_fps())} fps"),
            (SIM_WIDTH - 168, f"{len(self.bodies)} bodies"),
            (SIM_WIDTH - 86, f"{self.last_energy:.2f}"),
        ]
        for x, label in metrics:
            rect = pygame.Rect(x, 24, 74, 38)
            pygame.draw.rect(self.screen, (16, 24, 28), rect, border_radius=10)
            pygame.draw.rect(self.screen, LINE, rect, width=1, border_radius=10)
            draw_text(self.screen, self.font_small, label, TEXT, (rect.left + 10, rect.top + 11))

    def current_interaction_text(self):
        if self.dragged_body:
            return "dragging selected object"
        if self.tool == "place_body":
            return "click tank to place selected"
        if self.tool == "place_obstacle":
            return "click tank to place obstacle"
        if self.tool == "push_fluid":
            return "click or drag to push fluid"
        return "drag objects in 3d"

    def draw_panel(self):
        draw_text(self.screen, self.font_small, "CONTROLS", ACCENT, (SIM_WIDTH + 28, 24))
        draw_text(self.screen, self.font_big, "Simulation Lab", TEXT, (SIM_WIDTH + 28, 42))
        self.pause_button.label = "Resume" if self.paused else "Pause"
        for button in self.preset_buttons:
            button.active = button.action[1] == self.current_preset
        for button in self.shape_buttons:
            button.active = button.action[1] == self.body_shape
        self.place_button.active = self.tool == "place_body"
        self.obstacle_button.active = self.tool == "place_obstacle"
        self.push_button.active = self.tool == "push_fluid"
        draw_text(self.screen, self.font_small, "Fluid preset", MUTED, (SIM_WIDTH + 28, 92))
        for button in self.buttons:
            button.draw(self.screen, self.font_small)
        for slider in self.sliders:
            slider.draw(self.screen, self.font_small, self.font_small)

        info_rect = pygame.Rect(SIM_WIDTH + 28, 742, PANEL_WIDTH - 56, 102)
        pygame.draw.rect(self.screen, PANEL_BG_2, info_rect, border_radius=12)
        pygame.draw.rect(self.screen, LINE, info_rect, width=1, border_radius=12)
        lines = [
            ("Selected", self.selected_label),
            ("Fluid density", f"{int(self.fluid.density)} kg/m3"),
            ("Viscosity", f"{self.fluid.viscosity} Pa s"),
            ("Interaction", self.current_interaction_text()),
        ]
        for i, (label, value) in enumerate(lines):
            draw_text(self.screen, self.font_small, label, MUTED, (info_rect.left + 12, info_rect.top + 8 + i * 22))
            draw_text(self.screen, self.font_small, value, TEXT, (info_rect.left + 134, info_rect.top + 8 + i * 22))

    def draw(self):
        self.draw_background()
        self.draw_tank()
        self.draw_fluid()
        self.draw_particle_field()
        self.draw_obstacles()
        self.draw_bodies()
        self.draw_preview()
        self.draw_push_marker()
        self.draw_hud()
        self.draw_panel()
        pygame.display.flip()

    def hover_from_mouse(self, pos):
        self.mouse_in_view = self.viewport.collidepoint(pos)
        if not self.mouse_in_view:
            return
        plane_y = self.fluid_height + max(0.18, self.body_size * 1.05) if self.tool == "place_body" else 0.0 if self.tool == "place_obstacle" else clamp(self.fluid_height * 0.72, 0.3, self.fluid_height)
        hit = self.ray_plane_intersection(pos, Vec3(0.0, plane_y, 0.0), Vec3(0.0, 1.0, 0.0))
        if hit:
            self.hover_point = Vec3(
                clamp(hit.x, -self.tank_half_w + self.body_size, self.tank_half_w - self.body_size),
                plane_y,
                clamp(hit.z, -self.tank_half_d + self.body_size, self.tank_half_d - self.body_size),
            )

    def handle_panel_event(self, event):
        for slider in self.sliders:
            if slider.handle(event):
                self.apply_sliders()
                return True
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for button in self.buttons:
                if button.hit(event.pos):
                    kind, value = button.action
                    if kind == "preset":
                        self.set_preset(value)
                    elif kind == "shape":
                        self.set_shape(value)
                    elif kind == "tool":
                        self.tool = value
                    elif kind == "reset":
                        self.reset_scene()
                    elif kind == "pause":
                        self.paused = not self.paused
                    self.apply_sliders()
                    return True
        return False

    def handle_view_event(self, event):
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and self.mouse_in_view:
            picked = self.pick_body(event.pos)
            if picked:
                self.start_drag_body(picked, event.pos)
                return
            if self.tool == "place_body":
                self.place_body(self.hover_point)
            elif self.tool == "place_obstacle":
                self.place_obstacle(self.hover_point)
            elif self.tool == "push_fluid":
                self.inject_force(Vec3(self.hover_point.x, clamp(self.hover_point.y, 0.16, self.fluid_height), self.hover_point.z))
            else:
                self.select_body(None)
        elif event.type == pygame.MOUSEMOTION:
            if self.dragged_body:
                self.drag_body(event.pos)
            elif self.tool == "push_fluid" and pygame.mouse.get_pressed()[0] and self.mouse_in_view:
                self.inject_force(Vec3(self.hover_point.x, clamp(self.hover_point.y, 0.16, self.fluid_height), self.hover_point.z))
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            self.end_drag_body()

    def run(self):
        running = True
        frames = 0
        while running:
            dt = self.clock.tick(60) / 1000.0
            frames += 1
            mouse_pos = pygame.mouse.get_pos()
            self.hover_from_mouse(mouse_pos)
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                    break
                self.handle_panel_event(event)
                if not self.panel_rect.collidepoint(mouse_pos):
                    self.handle_view_event(event)
            self.update(dt)
            self.draw()
            if self.smoke_test and frames > 14:
                running = False
        pygame.quit()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke-test", action="store_true")
    args = parser.parse_args()
    SimulationApp(smoke_test=args.smoke_test).run()


if __name__ == "__main__":
    main()
