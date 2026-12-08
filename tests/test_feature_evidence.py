import hashlib
import json
from pathlib import Path

import pytest
from build123d import Box, Cylinder, Plane, Pos, export_step, import_step

from build123d_mcp.feature_evidence import measure_feature
from build123d_mcp.feature_generators import helical_shaft
from build123d_mcp.session import Session
from build123d_mcp.tools.edit_features import edit_feature
from build123d_mcp.tools.execute_file import execute_file_code
from build123d_mcp.tools.inspect_features import inspect_features
from build123d_mcp.worker import WorkerSession


@pytest.mark.parametrize("hand,starts", [("right", 1), ("left", 3)])
def test_imported_helix_without_generator_metadata(tmp_path, hand, starts):
    frame = Plane((5, 4, -2), x_dir=(0, 1, 0), z_dir=(1, 0, 0))
    shaft = helical_shaft(6, 2, 14, 4, starts, hand=hand, phase=41, frame=frame)
    path = tmp_path / "shaft.step"
    export_step(shaft, path)
    r = measure_feature(
        import_step(path),
        "helix",
        frame=frame,
        declared={"hand": hand, "starts": starts, "lead_mm": 777},
    )
    assert r["measured"]["lead_mm"] == pytest.approx(4 * starts, abs=0.001)
    assert r["measured"]["pitch_mm"] == pytest.approx(4, abs=0.001)
    assert r["checks"] == {"hand": "pass", "starts": "pass", "lead_mm": "mismatch"}


def test_probe_requires_evidence():
    stock = Box(40, 30, 10) - Pos(0, 0, 5) * Box(8, 32, 6)
    frame = Plane.YZ
    r = measure_feature(
        frame * stock,
        "pocket",
        point=(0, 0, 4),
        frame=frame,
        declared={"width_mm": 7, "depth_mm": 3, "other": 1},
    )
    assert r["measured"] == pytest.approx({"width_mm": 8, "depth_mm": 3})
    assert r["checks"] == {"width_mm": "mismatch", "depth_mm": "pass", "other": "unverified"}
    assert measure_feature(stock, "wall", point=(-12, 0, 4))["measured"][
        "wall_mm"
    ] == pytest.approx(16)
    for kind in ("pocket", "helix"):
        r = measure_feature(Box(1, 1, 1), kind, declared={"starts": 3})
        assert (
            r["status"] == "unverified"
            and not r["measured"]
            and r["checks"]["starts"] == "unverified"
        )


def test_parametric_source_dependencies_and_rollback():
    path = Path(__file__).resolve().parents[1] / "examples" / "editable_channel.py"
    template = path.read_text(encoding="utf-8")
    s = Session()
    for width in (7.9, 8.0, 8.1, 50):
        code = template.replace('"width_mm": 8.0', f'"width_mm": {width}', 1)
        digest = hashlib.sha256(code.encode()).hexdigest()
        previous = s.current_shape
        r = json.loads(execute_file_code(s, code, str(path), digest, result_name="result"))
        if width == 50:
            assert r["rolled_back"] and s.current_shape is previous
            break
        assert r["ok"] and s.source_provenance["declared_parameters"]["width_mm"] == width
        assert s.namespace["evidence"]["measured"]["width_mm"] == pytest.approx(width)
        holes = json.loads(inspect_features(s, "result", "holes"))["features"]
        assert holes[0]["location"][0] == pytest.approx(width / 2 + 6)
    assert len(s.design_history) == 3


@pytest.mark.parametrize(
    "family,x,span,removed", [("section_recesses", 0, 8, 360), ("through_steps", 18, 16, 450)]
)
def test_imported_planar_floor_edit(tmp_path, family, x, span, removed):
    src = Box(40, 30, 10) - Pos(x, 0, 5) * Box(span, 32, 6) - Pos(-13, 0, 0) * Cylinder(2, 12)
    path = tmp_path / "plate.step"
    export_step(src, path)
    s = Session()
    s.namespace["show"](import_step(path), "old")
    target = json.loads(inspect_features(s, "old", family))["features"][0]["id"]
    hole = json.loads(inspect_features(s, "old", "holes"))["features"][0]["id"]
    original = s.objects["old"]
    for kwargs in (
        {"deepen_by": 7.0},
        {"deepen_by": 10},
        {"deepen_by": 1, "protected_refs": json.dumps([target])},
        {"deepen_by": 1, "diameter": 2},
    ):
        r = json.loads(edit_feature(s, target, object_name="old", result_name="new", **kwargs))
        assert not r["committed"] and "new" not in s.objects and s.current_shape is original
    r = json.loads(
        edit_feature(
            s,
            target,
            object_name="old",
            result_name="new",
            deepen_by=1.5,
            protected_refs=json.dumps([hole]),
        )
    )
    assert r["committed"], r
    assert r["removed_mm3"] == pytest.approx(removed) and r["diff_step"]["unchanged_faces"] > 0
    assert s.objects["old"] is original
    assert s.objects["new"].distance_to((x, 0, 2)) == pytest.approx(1.5)
    assert "stale" in json.loads(edit_feature(s, target, object_name="new", deepen_by=1))["error"]


def test_diff_failure_is_atomic(monkeypatch):
    from build123d_mcp.tools import planar_edit

    s = Session()
    src = Box(40, 30, 10) - Pos(0, 0, 5) * Box(8, 32, 6)
    s.namespace["show"](src, "part")
    target = json.loads(inspect_features(s, "part", "section_recesses"))["features"][0]["id"]
    monkeypatch.setattr(planar_edit, "diff_step", lambda *args: '{"error":"unavailable"}')
    assert not json.loads(edit_feature(s, target, deepen_by=1))["committed"]
    assert s.current_shape is src and list(s.objects) == ["part"]


def test_phase_three_in_worker():
    w = WorkerSession()
    try:
        w.execute("from build123d import *\np=Box(40,30,10)-Pos(0,0,5)*Box(8,32,6)\nshow(p,'p')")
        target = json.loads(w.inspect_features("p", "section_recesses"))["features"][0]["id"]
        assert json.loads(w.edit_feature(target, object_name="p", deepen_by=1))["committed"]
        assert "4.0" in w.execute(
            "print(measure_feature(get_object('p'),'pocket',point=(0,0,4))['measured']['depth_mm'])"
        )
    finally:
        w._kill_worker()
