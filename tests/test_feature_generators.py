import math
import re
from pathlib import Path

import pytest
from build123d import Plane, Solid, export_step, import_step

from build123d_mcp import feature_generators as fg
from build123d_mcp.tools.validate import _gate_report

FRAME = Plane((9, -4, 12), x_dir=(0, 1, 0), z_dir=(1, 0, 0))
POCKET = [(0, 0), (5, 0), (5, 2), (2, 2), (2, 4), (0, 4)]
MECHANICAL = [
    (fg.keyway_tool, (10, 4, 3, 24), 576),
    (fg.ring_groove_tool, (10, 2, 3), 240 * math.pi),
    (fg.stepped_hole_tool, (6, 12, 10, 4), 198 * math.pi),
    (fg.pocket_tool, (POCKET, 3), 42),
    (fg.gusset_rib, (8, 7, 2), 56),
]


@pytest.mark.parametrize("fn,args,volume", MECHANICAL)
def test_mechanical(fn, args, volume):
    local = fn(*args)
    installed = FRAME.to_local_coords(fn(*args, frame=FRAME))
    assert installed.volume == pytest.approx(volume)
    assert (installed & local).volume == pytest.approx(volume)


def test_mechanical_features_in_stock():
    shaft = Solid.make_cylinder(10, 40)
    shaft = shaft.cut(
        fg.keyway_tool(10, 4, 3, 24), fg.ring_groove_tool(10, 2, 3, frame=Plane.XY.offset(30))
    )
    assert shaft.distance_to((8, 0, 10)) == pytest.approx(1)
    assert shaft.distance_to((0, 9, 31.5)) == pytest.approx(1)
    assert len(shaft.solids()) == 1
    plate = Solid.make_cylinder(15, 10).cut(fg.stepped_hole_tool(6, 12, 10, 4))
    assert plate.distance_to((0, 0, 1)) == pytest.approx(3)
    assert plate.distance_to((0, 0, 10)) == pytest.approx(5)
    assert not fg.pocket_tool(POCKET, 3).is_inside((4, 3, 1))
    rib = fg.gusset_rib(8, 7, 2)
    assert rib.is_inside((1, 0, 5)) and not rib.is_inside((7, 0, 5))


@pytest.mark.parametrize(
    "fn,args",
    [
        (fg.keyway_tool, (10, 5, 0.1, 24)),
        (fg.keyway_tool, (10, 4, 10, 24)),
        (fg.ring_groove_tool, (10, 10, 3)),
        (fg.stepped_hole_tool, (6, 5, 10, 4)),
        (fg.stepped_hole_tool, (6, 12, 10, 10)),
        (fg.pocket_tool, (POCKET + [POCKET[0]], 3)),
        (fg.pocket_tool, ([(0, 0), (2, 2), (0, 2), (2, 0)], 3)),
        (fg.gusset_rib, (2, True, 1)),
        (fg.gusset_rib, (2, float("nan"), 1)),
        (fg.helical_shaft, (6, 6, 14, 7)),
        (fg.helical_shaft, (6, 2, 14, 7, True)),
        (fg.helical_shaft, (6, 2, 100, 1)),
        (fg.transition_tube, (10, 12, 4, 5)),
        (fg.transition_tube, (10, 12, 0, 2)),
    ],
)
def test_invalid(fn, args):
    with pytest.raises(ValueError):
        fn(*args)


def test_near_limit_dimensions():
    for shape in [
        fg.ring_groove_tool(10, 9.99, 1),
        fg.keyway_tool(10, 5.99, 0.461, 2),
        fg.stepped_hole_tool(6, 6.01, 10, 9.99),
        fg.pocket_tool(POCKET[::-1], 0.01),
        fg.gusset_rib(8, 7, 0.01),
        fg.transition_tube(12, 10, 8, 4.99),
    ]:
        assert shape.is_valid and len(shape.solids()) == 1


@pytest.mark.parametrize("hand,sign", [("right", 1), ("left", -1)])
@pytest.mark.parametrize("kind", ["ridge", "groove"])
def test_helical_pitch_and_phase(hand, sign, kind):
    starts, pitch, phase = 3, 4, 26
    shaft = FRAME.to_local_coords(
        fg.helical_shaft(6, 2, 15, pitch, starts, phase=phase, hand=hand, kind=kind, frame=FRAME)
    )
    assert shaft.bounding_box().min.Z == pytest.approx(0, abs=1e-4)
    assert shaft.bounding_box().max.Z == pytest.approx(15, abs=1e-4)
    for z in (0.1, 1.1, 1.1 + pitch, 14.9):
        for k in range(starts):
            for offset, inside in [(0, kind == "ridge"), (60, kind != "ridge")]:
                angle = math.radians(phase + k * 120 + sign * 360 * z / (starts * pitch) + offset)
                assert shaft.is_inside((5 * math.cos(angle), 5 * math.sin(angle), z)) == inside


def test_transition_open_ends():
    tube = FRAME.to_local_coords(fg.transition_tube(24, 18, 24, 2, frame=FRAME))
    assert tube.distance_to((0, 0, 24)) == pytest.approx(7)
    for z in (0.1, 12, 23.9):
        assert not tube.is_inside((0, 0, z))
    assert tube.is_inside((11, 0, 0.1))
    assert tube.is_inside((8, 0, 23.9))
    assert tube.bounding_box().size.Z == pytest.approx(24, abs=1e-4)


@pytest.mark.parametrize(
    "fn,args",
    [(f, a) for f, a, _ in MECHANICAL]
    + [(fg.helical_shaft, (6, 2, 14, 7, 2)), (fg.transition_tube, (24, 18, 24, 2))],
)
def test_step_round_trip(fn, args, tmp_path):
    shape = fn(*args)
    path = tmp_path / "feature.step"
    assert _gate_report(shape)["passes_gate"]
    assert export_step(shape, path)
    restored = import_step(path)
    assert _gate_report(restored)["passes_gate"] and len(restored.solids()) == 1
    assert restored.volume == pytest.approx(shape.volume, rel=1e-4)


def test_published_recipes_in_default_worker():
    from build123d_mcp.worker import WorkerSession

    doc = Path(__file__).resolve().parents[1] / "docs" / "feature-generators.md"
    recipes = re.findall(r"```python\n(.*?)\n```", doc.read_text(encoding="utf-8"), re.S)
    assert len(recipes) == 3
    worker = WorkerSession()
    try:
        for code in recipes:
            assert "recipe_passed" in worker.execute(code + "\nprint('recipe_passed')")
    finally:
        worker._kill_worker()
