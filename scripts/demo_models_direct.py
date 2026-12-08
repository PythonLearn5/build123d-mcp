"""Generate demo 3D models directly with build123d (no MCP layer).

Shows what kinds of 3D parts the build123d-mcp server can produce,
since the server wraps this same library. Outputs STEP + STL files
you can open in any CAD viewer (FreeCAD, Blender, etc.).
"""

import math
import os
import time

OUT = os.path.join(os.path.dirname(__file__), "..", "demo_output")
os.makedirs(OUT, exist_ok=True)

print("Importing build123d (first load ~10s)...", flush=True)
t0 = time.time()
from build123d import (
    Align,
    Axis,
    Box,
    BuildLine,
    BuildPart,
    BuildSketch,
    Cylinder,
    Locations,
    Mode,
    Plane,
    Polyline,
    Torus,
    export_step,
    export_stl,
    extrude,
    fillet,
    make_face,
)

print(f"  ready in {time.time() - t0:.1f}s\n", flush=True)


def build_plate():
    """Mounting plate: 60x40x6mm box with two 5mm through holes + fillets."""
    with BuildPart() as bp:
        Box(60, 40, 6)
        with Locations((10, 0, 0), (50, 0, 0)):
            Cylinder(2.5, 20, mode=Mode.SUBTRACT)
        fillet(bp.edges().filter_by(Axis.Z), radius=2)
    return bp.part


def build_housing():
    """Bearing housing: base block + cylindrical boss + bore + 4 mount holes."""
    with BuildPart() as bp:
        Box(50, 50, 8)
        Cylinder(15, 25, align=(Align.CENTER, Align.CENTER, Align.MIN))
        Cylinder(10, 40, align=(Align.CENTER, Align.CENTER, Align.MIN), mode=Mode.SUBTRACT)
        with Locations((20, 20, 0), (20, -20, 0), (-20, 20, 0), (-20, -20, 0)):
            Cylinder(2.5, 12, mode=Mode.SUBTRACT)
    return bp.part


def build_gear():
    """Gear-like wheel: 12-tooth extruded sketch with central hub hole."""
    teeth, r_out, r_in, r_hub, thick = 12, 20, 17, 6, 5
    with BuildPart() as bp:
        with BuildSketch(Plane.XY):
            with BuildLine():
                for i in range(teeth):
                    a0 = 2 * math.pi * i / teeth
                    a1 = 2 * math.pi * (i + 0.35) / teeth
                    a2 = 2 * math.pi * (i + 0.65) / teeth
                    a3 = 2 * math.pi * (i + 1) / teeth
                    Polyline(
                        (r_in * math.cos(a0), r_in * math.sin(a0)),
                        (r_out * math.cos(a1), r_out * math.sin(a1)),
                        (r_out * math.cos(a2), r_out * math.sin(a2)),
                        (r_in * math.cos(a3), r_in * math.sin(a3)),
                    )
            make_face()
        extrude(amount=thick)
        Cylinder(r_hub, thick + 2, mode=Mode.SUBTRACT)
    return bp.part


def build_bracket():
    """L-bracket: horizontal base + vertical wall + slots + fillets + chamfers."""
    with BuildPart() as bp:
        Box(60, 30, 5)
        with Locations((0, 0, 5)):
            Box(60, 5, 35)
        # Mounting slots in base (circular holes)
        with Locations((15, 0, 0), (45, 0, 0)):
            Cylinder(3, 10, mode=Mode.SUBTRACT)
        with Locations((30, 0, 22)):
            Cylinder(5, 12, mode=Mode.SUBTRACT, align=(Align.CENTER, Align.CENTER, Align.CENTER))
        fillet(bp.edges().filter_by(Axis.X, tolerance=30).group_by(Axis.Z)[-1], radius=2)
    return bp.part


def build_pulley():
    """Pulley wheel: torus groove + hub + web with set-screw hole."""
    with BuildPart() as bp:
        Cylinder(20, 12)
        # Groove (torus subtract)
        Torus(17, 3, align=(Align.CENTER, Align.CENTER, Align.CENTER), mode=Mode.SUBTRACT)
        # Hub
        with Locations((0, 0, 0)):
            Cylinder(8, 14)
        # Center bore
        Cylinder(5, 30, mode=Mode.SUBTRACT)
        # Set-screw hole (radial)
        with Locations((20, 0, 6)):
            Box(20, 5, 5, mode=Mode.SUBTRACT)
    return bp.part


models = [
    ("plate", "Mounting plate (60x40x6, 2 holes)", build_plate),
    ("housing", "Bearing housing (boss + bore + 4 mounts)", build_housing),
    ("gear", "Gear wheel (12 teeth, hub hole)", build_gear),
    ("bracket", "L-bracket (slots + fillets + chamfers)", build_bracket),
    ("pulley", "Pulley wheel (torus groove + set screw)", build_pulley),
]

for name, desc, builder in models:
    print(f"--- {desc} ---", flush=True)
    t = time.time()
    part = builder()
    print(f"  built in {time.time() - t:.2f}s", flush=True)
    print(f"  volume = {part.volume:,.1f} mm3", flush=True)
    print(f"  faces  = {len(part.faces())}", flush=True)
    step = os.path.join(OUT, f"{name}.step")
    stl = os.path.join(OUT, f"{name}.stl")
    export_step(part, step)
    export_stl(part, stl)
    print(f"  STEP -> {step}", flush=True)
    print(f"  STL  -> {stl}\n", flush=True)

print("=" * 50)
print(f"All {len(models)} models exported to:")
print(f"  {os.path.abspath(OUT)}")
for f in sorted(os.listdir(OUT)):
    sz = os.path.getsize(os.path.join(OUT, f))
    print(f"    {f:25s} {sz:>10,} bytes")
