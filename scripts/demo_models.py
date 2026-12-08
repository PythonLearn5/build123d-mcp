"""Directly test build123d-mcp's CAD capabilities without an AI app.

Runs build123d code through the in-process session, renders PNG previews,
measures geometry, and exports STEP/STL files — so you can see what kinds of
3D models the MCP server can produce.

Usage:
    uv run python scripts/demo_models.py
"""

import json
import os
import sys

# Ensure src is importable when running from the repo checkout.
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from build123d_mcp import server
from build123d_mcp.worker import InProcessSession

OUT_DIR = os.path.join(os.path.dirname(__file__), "..", "demo_output")
os.makedirs(OUT_DIR, exist_ok=True)


def section(title: str) -> None:
    print("\n" + "=" * 60)
    print(f"  {title}")
    print("=" * 60)


def main() -> int:
    # Use in-process session (no subprocess — works reliably on Windows).
    session = InProcessSession(exec_timeout=60)
    server.configure(session)

    # ---- Health check -------------------------------------------------------
    section("Health Check")
    hc = json.loads(server.health_check())
    print(json.dumps(hc, indent=2))
    if not hc.get("ok"):
        print("\nWARNING: some capabilities failed. Rendering/export may not work.")

    # ---- Model 1: Mounting plate with through holes -------------------------
    section("Model 1 — Mounting Plate (60x40x6 mm, two 5 mm holes)")
    code1 = """
from build123d import *

with BuildPart() as bp:
    Box(60, 40, 6)
    with Locations((10, 0, 0), (50, 0, 0)):
        Cylinder(2.5, 20, mode=Mode.SUBTRACT)
    fillet(bp.edges().group_by(Axis.X)[-1], radius=3)
result = bp.part
show(result, "plate")
"""
    print(server.execute(code1))
    m = json.loads(server.measure("plate"))
    print(f"  volume  = {m['volume']:.1f} mm³")
    print(f"  faces   = {m['topology']['faces']}")
    print(f"  bbox    = {m['bounding_box']['overall_size']} mm")
    r1 = server.render_view(direction="iso", save_to=os.path.join(OUT_DIR, "plate.png"))
    print(f"  render  -> {r1}")
    server.export(os.path.join(OUT_DIR, "plate.step"), format="step", object_name="plate")
    print(f"  STEP    -> {OUT_DIR}\\plate.step")

    # ---- Model 2: Bearing housing ------------------------------------------
    section("Model 2 — Bearing Housing (cylindrical bore + flange)")
    session.reset()
    code2 = """
from build123d import *

with BuildPart() as bp:
    # Base block
    Box(50, 50, 8)
    # Central cylindrical boss
    Cylinder(15, 25, align=(Align.CENTER, Align.CENTER, Align.MIN))
    # Bearing bore (through hole)
    Cylinder(10, 40, align=(Align.CENTER, Align.CENTER, Align.MIN), mode=Mode.SUBTRACT)
    # Four mounting holes
    with Locations((20, 20, 0), (20, -20, 0), (-20, 20, 0), (-20, -20, 0)):
        Cylinder(2.5, 12, mode=Mode.SUBTRACT)
result = bp.part
show(result, "housing")
"""
    print(server.execute(code2))
    m2 = json.loads(server.measure("housing"))
    print(f"  volume  = {m2['volume']:.1f} mm³")
    print(f"  faces   = {m2['topology']['faces']}")
    print(f"  through holes (genus) = {m2['topology'].get('through_openings')}")
    r2 = server.render_view(direction="iso", save_to=os.path.join(OUT_DIR, "housing.png"))
    print(f"  render  -> {r2}")
    r2c = server.render_view(
        direction="iso", clip_plane="z", save_to=os.path.join(OUT_DIR, "housing_clip.png")
    )
    print(f"  clip    -> {r2c}")

    # ---- Model 3: Gear-like wheel ------------------------------------------
    section("Model 3 — Gear-like Wheel (extruded sketch with teeth)")
    session.reset()
    code3 = """
from build123d import *
import math

teeth = 12
r_out, r_in, r_hub = 20, 17, 6
thickness = 5

with BuildPart() as bp:
    with BuildSketch(Plane.XY) as s:
        with BuildLine():
            for i in range(teeth):
                a0 = 2 * math.pi * i / teeth
                a1 = 2 * math.pi * (i + 0.35) / teeth
                a2 = 2 * math.pi * (i + 0.65) / teeth
                a3 = 2 * math.pi * (i + 1) / teeth
                l = Polyline(
                    (r_in*math.cos(a0), r_in*math.sin(a0)),
                    (r_out*math.cos(a1), r_out*math.sin(a1)),
                    (r_out*math.cos(a2), r_out*math.sin(a2)),
                    (r_in*math.cos(a3), r_in*math.sin(a3)),
                )
        make_face()
    extrude(amount=thickness)
    # Central hub hole
    Cylinder(r_hub, thickness + 2, mode=Mode.SUBTRACT)
result = bp.part
show(result, "gear")
"""
    print(server.execute(code3))
    m3 = json.loads(server.measure("gear"))
    print(f"  volume  = {m3['volume']:.1f} mm³")
    print(f"  faces   = {m3['topology']['faces']}")
    print(f"  bbox    = {m3['bounding_box']['overall_size']} mm")
    r3 = server.render_view(direction="iso", save_to=os.path.join(OUT_DIR, "gear.png"))
    print(f"  render  -> {r3}")
    server.export(os.path.join(OUT_DIR, "gear.stl"), format="stl", object_name="gear")
    print(f"  STL     -> {OUT_DIR}\\gear.stl")

    # ---- Model 4: Bracket with fillets and chamfers ------------------------
    section("Model 4 — L-Bracket with fillets and chamfers")
    session.reset()
    code4 = """
from build123d import *

with BuildPart() as bp:
    # Horizontal base
    Box(60, 30, 5)
    # Vertical wall
    with Locations((0, 0, 5)):
        Box(60, 5, 35)
    # Mounting slots in base
    with Locations((15, 0, 0), (45, 0, 0)):
        SlotOverall(10, 4, 10, mode=Mode.SUBTRACT)
    # Hole in vertical wall
    with Locations((30, 0, 22)):
        Cylinder(5, 12, mode=Mode.SUBTRACT, align=(Align.CENTER, Align.CENTER, Align.CENTER))
    # Fillet the vertical wall top edges
    fillet(bp.edges().filter_by(Axis.Z, tolerance=30).group_by(Axis.Z)[-1], radius=2)
    # Chamfer the base bottom edges
    chamfer(bp.edges().filter_by(Axis.Z, tolerance=30).group_by(Axis.Z)[0], length=1)
result = bp.part
show(result, "bracket")
"""
    print(server.execute(code4))
    m4 = json.loads(server.measure("bracket"))
    print(f"  volume  = {m4['volume']:.1f} mm³")
    print(f"  faces   = {m4['topology']['faces']}")
    r4 = server.render_view(direction="front", save_to=os.path.join(OUT_DIR, "bracket.png"))
    print(f"  render  -> {r4}")
    server.export(os.path.join(OUT_DIR, "bracket.step"), format="step", object_name="bracket")
    print(f"  STEP    -> {OUT_DIR}\\bracket.step")

    # ---- Summary ------------------------------------------------------------
    section("Output Files")
    out_abs = os.path.abspath(OUT_DIR)
    print(f"\nAll outputs are in: {out_abs}")
    for name in sorted(os.listdir(OUT_DIR)):
        size = os.path.getsize(os.path.join(OUT_DIR, name))
        print(f"  {name:30s}  {size:>10,} bytes")

    session._kill_worker()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
