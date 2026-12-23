import math

import pytest
from build123d import Axis, Plane, Pos, Solid, export_step, import_step

from build123d_mcp.drawing_features import (
    drawing_holes,
    drawing_pocket,
    inspect_hole_table,
    inspect_regions,
    inspect_window,
)
from build123d_mcp.geometry_helpers import involute_spur_gear
from build123d_mcp.sector_evidence import inspect_sector

FRAME = Plane(origin=(4, 20, -1), x_dir=(0, 1, 0), z_dir=(1, 0, 0))
META = {"view": "fixture plan", "datum": "O", "source": "fixture", "target": "web"}


def profile(radius=100, top=-120):
    corners = [(0, top - 180), (400, top - 180), (400, top), (0, top)]
    rows = [
        dict(META, kind="line", points=[p, q]) for p, q in zip(corners, corners[1:] + corners[:1])
    ]
    rows[1]["end_fillet"] = radius
    rows[2]["end_fillet"] = 50
    return rows


def coupon(radius=100, top=-120, depth=12):
    host = Pos(-10, -340, 0) * Solid.make_box(420, 240, 12)
    tool = drawing_pocket(profile(radius, top), dict(META, mode="blind", depth=depth))
    return FRAME * host.cut(tool)


def inspection(shape):
    checks = [
        ("horizontal_y", (160, -120), -120),
        ("radius", (371, -149), 100),
        ("radius", (14.6, -134.6), 50),
        ("depth", (160, -120), 12),
        ("tangent_deg", (300, -120), 0),
        ("join_error", (300, -120), 0),
    ]
    return inspect_window(
        shape,
        4,
        (200, -200),
        [
            {"metric": m, "at": p, "target": v, "tol": 0.01, "source": "fixture"}
            for m, p, v in checks
        ],
        frame=FRAME,
    )


def test_window_step(tmp_path):
    shape = coupon()
    assert shape.is_valid and len(shape.solids()) == 1
    assert export_step(shape, tmp_path / "window.step")
    for s in (shape, import_step(tmp_path / "window.step")):
        report = inspection(s)
        assert report["status"] == "pass", report
        assert sorted(
            r["radius"] for r in report["segments"] if r["kind"] == "arc"
        ) == pytest.approx([50, 100])


@pytest.mark.parametrize("change", [{"radius": 50}, {"top": -124}, {"depth": 8}])
def test_wrong_window(change):
    assert inspection(coupon(**change))["status"] == "mismatch"


def test_face_and_arc():
    host = Pos(-10, -10, 0) * Solid.make_box(20, 20, 8)
    faces = host.faces().sort_by(Axis.Z)
    termination = dict(META, mode="through_web", start_face=faces[0], face=faces[-1])
    rows = [
        dict(META, kind="arc", points=[(-3, 0), (0, 3), (3, 0)]),
        dict(META, kind="line", points=[(3, 0), (-3, 0)]),
    ]
    tool = drawing_pocket(rows, termination)
    assert tool.volume == pytest.approx(36 * math.pi)
    with pytest.raises(ValueError):
        drawing_pocket(rows, dict(termination, face=faces[-1].translate((30, 0, 0))))
    with pytest.raises(ValueError, match="unverified"):
        drawing_pocket([dict(rows[0], source="pending"), rows[1]], termination)
    with pytest.raises(ValueError, match="open"):
        drawing_pocket([rows[0], dict(rows[1], points=[(3, 0), (-2, 0)])], termination)
    with pytest.raises(ValueError):
        drawing_pocket(profile(401), termination)


def test_hole_table_and_protected_material():
    base = Pos(-45, -45, 0) * Solid.make_box(90, 90, 8)

    def bore(x, y, r=2, h=8):
        return Pos(x, y, 0) * Solid.make_cylinder(r, h)

    def pattern(angles):
        return [(30 * math.cos(math.radians(a)), 30 * math.sin(math.radians(a))) for a in angles]

    centers = pattern([90, 0, -45, -135, 180]) + [(0, 0), (0, -15)]
    rows = [
        dict(META, target=str(i), xy=c, diameter=d)
        for i, (c, d) in enumerate(zip(centers, [4] * 5 + [12, 6]))
    ]
    tools = drawing_holes([dict(r, termination=dict(META, mode="blind", depth=8)) for r in rows])
    model = base.cut(*tools.values())
    assert inspect_hole_table(FRAME * model, 3, rows, frame=FRAME)["status"] == "pass"
    wrong = base.cut(
        *(bore(*c) for c in pattern(range(0, 360, 72))), bore(0, 0, 6), bore(0, -15, 3)
    )
    assert wrong.is_valid and inspect_hole_table(wrong, 3, rows)["status"] == "mismatch"
    clear = [("main bore", "clear", bore(0, 0, 5.99))]
    assert inspect_regions(model, clear)["status"] == "pass"
    plugged = model.fuse(Pos(-2, 0, 0) * Solid.make_box(4, 7, 8))
    assert plugged.is_valid and inspect_regions(plugged, clear)["status"] == "mismatch"
    keep = [("back wall", "material", Pos(15, 15, 6) * Solid.make_cylinder(1, 1))]
    assert inspect_regions(model.cut(bore(15, 15, h=5)), keep)["status"] == "pass"
    assert inspect_regions(model.cut(bore(15, 15)), keep)["status"] == "mismatch"


def test_sector_end(tmp_path):
    import json

    from build123d_mcp.session import Session
    from build123d_mcp.tools.drawing_export import export_drawing
    # Root above base circle: exact same nominal 102 -> 85 scenario at 1:9 scale.
    gear = involute_spur_gear(2, 102, 3, toothless=(241, 301))

    def inspect(s):
        return inspect_sector(
            s,
            1,
            102,
            0,
            99.5,
            104,
            tol_mm=0.08,
            expected_count=85,
            expected_ends=[68 * 360 / 102, 86 * 360 / 102],
            tol_deg=0.01,
        )

    report = inspect(gear)
    assert report["status"] == "pass" and report["complete"] == 85, report
    assert len(report["end_centers_deg"]) == 2
    k = round(report["end_centers_deg"][0] * 102 / 360)
    cutter = (Pos(101.9, 0, 0) * Solid.make_box(4, 2, 3)).rotate(Axis.Z, k * 360 / 102)
    chipped = gear.cut(cutter)
    damaged = inspect(chipped)
    assert damaged["complete"] == 84 and damaged["status"] == "mismatch", damaged

    session = Session()
    requirements = [dict(id="teeth", kind="sector", source="fixture", z=1, teeth=102,
                         phase=0, root=99.5, tip=104, tol_mm=0.08, expected_count=85,
                         expected_end_centers_deg=[68 * 360 / 102, 86 * 360 / 102], tol_deg=0.01),
                    dict(id="gap_boundary", kind="unresolved", source="physical boundary not measured")]
    for shape, expected in [(gear, "PASS"), (chipped, "FAIL")]:
        session.objects["rim"] = shape
        r = json.loads(export_drawing(session, str(tmp_path / "rim"), "rim", requirements))
        assert [c["status"] for c in r["checks"]] == [expected, "UNVERIFIED"]
        assert not r["released"] and not list(tmp_path.iterdir())


def test_overlay():
    from PIL import Image

    from scripts.drawing_overlay import render_overlay

    controls = [
        {"xy": a, "pixel": b}
        for a, b in [((0, 0), (50, 50)), ((20, 0), (70, 50)), ((0, 20), (50, 30))]
    ]
    scan = Image.new("RGB", (100, 100), "white")
    out, error = render_overlay(
        scan, [{"kind": "arc", "points": [(-20, 0), (0, 20), (20, 0)]}], controls
    )
    assert (
        error == 0
        and out.getpixel((50, 30)) == (255, 0, 0)
        and scan.getpixel((50, 30)) == (255, 255, 255)
    )
    with pytest.raises(ValueError, match="registration"):
        render_overlay(scan, [], controls[:2] + [{"xy": (0, 20), "pixel": (50, 70)}])


def test_worker_recipe():
    import re
    from pathlib import Path

    from build123d_mcp.worker import WorkerSession

    doc = Path(__file__).resolve().parents[1] / "docs" / "drawing-features.md"
    (recipe,) = re.findall(r"```python\n(.*?)\n```", doc.read_text(encoding="utf-8"), re.S)
    worker = WorkerSession()
    try:
        assert "fixture_passed" in worker.execute(recipe + "\nprint('fixture_passed')")
    finally:
        worker._kill_worker()


def test_reject_crossed_profile_and_unresolved_holes():
    points = [(0, 0), (4, 3), (0, 3), (3, 0)]
    rows = [dict(META, kind="line", points=[p, q]) for p, q in zip(points, points[1:] + points[:1])]
    with pytest.raises(ValueError):
        drawing_pocket(rows, dict(META, mode="blind", depth=3))
    with pytest.raises(ValueError, match="unverified"):
        drawing_holes([dict(META, source="pending")])
