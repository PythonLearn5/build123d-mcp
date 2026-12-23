import json
from unittest.mock import patch

import pytest
from build123d import Box, Cylinder

from build123d_mcp import drawing_features as df
from build123d_mcp._shape_op_subprocess import _run
from build123d_mcp.session import Session
from build123d_mcp.tools.drawing_export import export_drawing


@pytest.fixture
def plate():
    plate = Box(80, 60, 8)
    for x in (-20, -5, 10, 25):
        plate = plate - Cylinder(3, 12).translate((x, 0, 0))
    session = Session()
    session.objects["plate"] = plate
    return session


def test_shared_section(plate):
    shape = plate.objects["plate"]
    pts = {str(x): [x, 0] for x in (-20, -5, 10, 25)}
    with patch.object(df, "_section", wraps=df._section) as section:
        report = json.loads(_run("section_loops", {"": shape}, {
            "z": 0, "inside": None, "region": None, "witnesses": pts}))
        assert section.call_count == 1
    assert report["status"] == "measured"
    for k, xy in pts.items():
        assert report["features"][k]["loops"][0]["center"] == pytest.approx(xy)
    pts.update(duplicate=[10, 0], outside=[100, 0])
    result = df.section_loops(shape, 0, witnesses=pts)["features"]
    assert all(result[k]["status"] == "unverified" for k in ("10", "duplicate", "outside"))
    assert result["25"]["status"] == "measured"


HOLES = {"id": "F1", "source": "front view", "kind": "hole_count", "diameter_mm": 6, "count": 4}
RADIUS = {"id": "R1", "source": "detail A", "kind": "window", "metric": "radius", "z": 0,
          "at": [-17, 0], "inside": [-20, 0], "target": 3, "tol": 0.01}


def test_missing_hole_preserves_previous_files(plate, tmp_path):
    plate.objects["plate"] = Box(80, 60, 8) - Cylinder(3, 12)
    step = tmp_path / "release.step"
    step.write_bytes(b"previous release")
    result = json.loads(export_drawing(plate, str(tmp_path / "release"), "plate", [HOLES]))
    assert result["preflight"] == "blocked"
    assert all(r["status"] == "PASS" for r in result["entity"])
    assert result["checks"][0]["found"] == 1
    assert step.read_bytes() == b"previous release"
    assert not step.with_suffix(".stl").exists()


@pytest.mark.parametrize("checks", [
    [], [HOLES, HOLES], [dict(HOLES, passed=True)], [{"id": "D2", "kind": "unresolved", "source": "A-A"}],
])
def test_invalid_or_pending_does_not_export(plate, tmp_path, checks):
    result = json.loads(export_drawing(plate, str(tmp_path / "release"), "plate", checks))
    assert result["preflight"] == "blocked"
    assert not list(tmp_path.iterdir())


def test_polygon_is_not_a_radius(plate, tmp_path):
    plate.objects["plate"] = Box(80, 60, 8) - Box(6, 6, 12).translate((-20, 0, 0))
    result = json.loads(export_drawing(plate, str(tmp_path / "release"), "plate", [RADIUS]))
    assert result["checks"][0]["status"] == "UNVERIFIED"
    assert not list(tmp_path.iterdir())


def test_verified_part_exports_both(plate, tmp_path):
    result = json.loads(export_drawing(plate, str(tmp_path / "release"), "plate", [HOLES, RADIUS]))
    assert result["preflight"] == "passed", result
    assert result["released"] is True
    assert result["checks"][1]["measurements"][0]["measured"] == pytest.approx(3)
    for ext in ("step", "stl"):
        assert (tmp_path / f"release.{ext}").stat().st_size > 0


def test_post_write_gate_blocks_publication(plate, tmp_path):
    previous = tmp_path / "release.step"
    previous.write_bytes(b"previous")
    with patch("build123d_mcp.tools.drawing_export.export_file", return_value="VALIDITY GATE FAIL"):
        r = json.loads(export_drawing(plate, str(tmp_path / "release"), "plate", [HOLES]))
    assert r["preflight"] == "passed" and not r["released"]
    assert list(tmp_path.iterdir()) == [previous] and previous.read_bytes() == b"previous"


def test_whole_part_evidence(plate, tmp_path):
    axial = dict(id="web", source="A-A", kind="axial_span", xy=[0, 10],
                 z_min=-4, z_max=4, tol_mm=0.01)
    holes = dict(id="holes", source="front", kind="hole_table", z=0, tol_mm=0.01,
                 holes=[dict(target=str(x), xy=[x, 0], diameter=6) for x in (-20, -5, 10, 25)])
    req = [axial, holes, dict(axial, id="shift", z_min=-3, z_max=5),
           dict(axial, id="bore", xy=[10, 0]), dict(holes, id="omitted", holes=holes["holes"][:-1]),
           dict(id="crank", source="A-A", kind="not_built")]
    r = json.loads(export_drawing(plate, str(tmp_path / "release"), "plate", req))
    assert [c["status"] for c in r["checks"]] == ["PASS", "PASS", "FAIL", "UNVERIFIED", "FAIL", "NOT_BUILT"]
    assert r["checks"][0]["thickness_mm"] == pytest.approx(8)
    assert all(0 <= c["row_ms"] <= r["elapsed_ms"] for c in r["checks"])
    assert not r["released"] and not list(tmp_path.iterdir())


def test_strict_overlay_stops_before_scan_io(tmp_path):
    from build123d_mcp.server import overlay_section_loops

    r = json.loads(overlay_section_loops("missing.png", [{"name": "W1"}], [],
                                         str(tmp_path / "unused.png"), require_reference_px=True))
    assert r["status"] == "unverified" and r["missing_reference_px"] == ["W1"]
    assert not list(tmp_path.iterdir())
