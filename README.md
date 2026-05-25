# Liquid Physics World

A browser-based 3D prototype for a real-time fluid and rigid body interaction sandbox.

## Run

```powershell
python main.py
```

Open:

```text
http://127.0.0.1:8000
```

## Python Desktop Version

Run the standalone Python simulation:

```powershell
python fluid_sim_python.py
```

Run the kinetic gas / pressure lab:

```powershell
python gas_pressure_lab.py
```

Run the detailed 3D-style kinetic gas simulator:

```powershell
python kinetic_gas_simulator_detailed.py
```

Run the wall collision pressure analyzer:

```powershell
python wall_collision_pressure_analyzer.py
```

Run the velocity distribution visualizer:

```powershell
python velocity_distribution_visualizer.py
```

Controls:

- Click `Place Selected`, then click in the tank to drop the current preview object.
- Drag any existing object directly in the tank to reposition it.
- Use `Place Obstacle` or `Push Fluid`, then click in the tank to apply that tool.
- Change fluid density, object density, size, or gravity from the side panel.

## What It Includes

- 3D tank scene with orbit camera controls.
- Fluid presets for water, oil, honey, lava, and air-like gas.
- Approximate Navier-Stokes-style velocity field with vortices around moving bodies.
- Buoyancy using Archimedes principle.
- Drag, pressure, gravity, floor and wall collisions, and obstacle collisions.
- Object spawning with shape, density, and size controls.
- Force injection by button or by clicking in the fluid view.
- Particle flow visualization with velocity, pressure, and dye modes.
- Animated surface ripples when bodies enter the fluid.
- Pressure cross-section overlay.
- Pause and slow-motion time scaling.

## Notes

This is an interactive portfolio prototype rather than a full CFD solver. The fluid model is a real-time approximation designed to make the important forces visible and tunable in the browser. A deeper version could move the grid solve to compute shaders or a native engine such as Unreal with Niagara and Chaos.
