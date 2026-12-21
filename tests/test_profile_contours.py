import math

import pytest
from build123d import Box, Cylinder, Face, Pos
from PIL import Image

from build123d_mcp.drawing_features import section_loops, wire_from_segments
from build123d_mcp.tools.profile_overlay import draw_profiles


def test_select_each_window_without_aligning_it():
    plate = Box(30, 16, 4) - Pos(-7, 0) * Cylinder(3, 8) - Pos(6, 1) * Cylinder(2, 8)
    assert section_loops(plate, 0, region=[-14, -7, 14, 7])["status"] == "unverified"
    assert section_loops(plate, 0, [0, 0])["status"] == "unverified"
    for x, y, radius in [(-7, 0, 3), (6, 1, 2)]:
        report = section_loops(plate, 0, [x, y])
        arc, = report["loops"][0]["segments"]
        assert arc["center"] == pytest.approx([x, y])
        assert arc["radius"] == pytest.approx(radius)
        assert abs(arc["sweep_deg"]) == pytest.approx(360)


def test_wire_preserves_end_shape_and_refuses_wrong_tangency():
    meta = dict(source="fixture", view="front", datum="O", target="window")
    rows = [
        dict(meta, kind="arc", points=[(-3, 0), (0, 3), (3, 0)]),
        dict(meta, kind="line", points=[(3, 0), (-3, 0)]),
    ]
    assert Face(wire_from_segments(rows)).area == pytest.approx(math.pi*4.5)
    with pytest.raises(ValueError, match="segment 0: non-tangent"):
        wire_from_segments(rows, [{"kind": "tangent", "after": 0}])


def test_overlay_reports_worst_sample_not_global_tolerance():
    controls = [{"xy": xy, "pixel": px} for xy, px in [
        ((0, 0), (20, 20)), ((8, 0), (36, 20)), ((0, 6), (20, 8))
    ]]
    segments = section_loops(Box(10, 10, 4)-Cylinder(2, 6), 0, [0, 0])["loops"][0]["segments"]
    features = [{"name": "A", "segments": segments, "reference_px": [[20, 16], [26, 20]]}]
    _, report = draw_profiles(Image.new("RGB", (48, 48)), features, controls)
    assert report["features"]["A"]["max_sample_error_px"] == pytest.approx(2)
    assert report["features"]["A"]["worst_reference_px"] == [26, 20]
    assert report["visual_only"] is True


def test_polar_report_separates_rotation_length_and_radial_width():
    controls = [{"xy": xy, "pixel": px} for xy, px in [
        ((1, 2), (30, 30)), ((6, 2), (30, 20)), ((1, 7), (20, 30))
    ]]

    def xy(r, angle):
        t = math.radians(angle)
        return [1 + r * math.cos(t), 2 + r * math.sin(t)]

    def pixel(p):
        return [30 - 2 * (p[1] - 2), 30 - 2 * (p[0] - 1)]

    segments = [{"kind": "arc", "points": [xy(8, a) for a in (-15, 5, 25)]},
                {"kind": "line", "points": [xy(8, 25), xy(6, 25)]},
                {"kind": "arc", "points": [xy(6, a) for a in (25, 5, -15)]},
                {"kind": "line", "points": [xy(6, -15), xy(8, -15)]}]
    feature = {"name": "window", "segments": segments,
               "reference_px": [pixel(xy(r, a)) for r in [5, 8] for a in [-10, 10]]}
    image = Image.new("RGB", (64, 64))
    _, report = draw_profiles(image, [feature], controls, polar_origin_xy=[1, 2])
    bounds = report["features"]["window"]["polar_samples"]
    assert report["scale_px_per_mm"] == pytest.approx(2)
    assert bounds["drawing"] == pytest.approx(dict(start_deg=350, end_deg=10, span_deg=20,
                                                  r_min_mm=5, r_max_mm=8))
    assert bounds["section"] == pytest.approx(dict(start_deg=345, end_deg=25, span_deg=40,
                                                  r_min_mm=6, r_max_mm=8))
    feature["reference_px"] = []
    _, report = draw_profiles(image, [feature], controls, polar_origin_xy=[1, 2])
    assert report["features"]["window"]["polar_samples"]["drawing"] is None
    controls[2]["pixel"] = (10, 30)
    with pytest.raises(ValueError, match="registration mismatch"):
        draw_profiles(image, [feature], controls, polar_origin_xy=[1, 2])
