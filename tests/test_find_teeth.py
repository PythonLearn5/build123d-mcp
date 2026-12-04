"""find_teeth — in-house spur-gear tooth recognition (Apache, repatriable)."""

import json

import pytest
from build123d import Box

from build123d_mcp.session import Session
from build123d_mcp.tools.recognizers.gear import find_teeth, recognise_teeth


@pytest.fixture
def session():
    s = Session()
    s.execute("from build123d import *")
    return s


def test_recognises_all_teeth_and_radii(session):
    session.execute("show(spur_gear(module=4, teeth=24, thickness=10), 'gear')")
    r = recognise_teeth(session.current_shape)
    assert r["teeth"] == 24
    assert r["present_teeth"] == 24
    assert r["tip_radius"] == 52.0  # r_p + addendum = 48 + 4
    assert r["root_radius"] == 43.0  # r_p - dedendum = 48 - 5
    assert r["pitch_radius"] == 48.0
    assert r["module"] == 4.0
    assert r["toothless"] is None


def test_detects_toothless_sector(session):
    # (330, 60) removes the teeth centred at 330, 345, 0, 15, 30, 45, 60 → 7 teeth.
    session.execute("show(spur_gear(module=4, teeth=24, thickness=10, toothless=(330, 60)), 'g')")
    r = recognise_teeth(session.current_shape)
    assert r["teeth"] == 24
    assert r["present_teeth"] == 17
    tl = r["toothless"]
    assert tl["missing_teeth"] == 7
    assert tl["center_deg"] == 15.0
    assert tl["span_deg"] == 105.0


def test_axis_selects_the_rotation_plane(session):
    # The same gear rotated so its axis is +X must be counted about axis="X".
    session.execute("show(spur_gear(module=4, teeth=24, thickness=10).rotate(Axis.Y, 90), 'g')")
    assert recognise_teeth(session.current_shape, axis="X")["teeth"] == 24


def test_tool_wrapper_json(session):
    session.execute("show(spur_gear(module=4, teeth=24, thickness=10), 'gear')")
    r = json.loads(find_teeth(session, "gear"))
    assert r["teeth"] == 24 and r["present_teeth"] == 24


def test_tool_unknown_object_error(session):
    assert "error" in json.loads(find_teeth(session, "nope"))


def test_non_gear_is_rejected(session):
    assert "error" in recognise_teeth(Box(10, 10, 10))
    session.execute("show(Box(10, 10, 10), 'b')")
    assert "error" in json.loads(find_teeth(session, "b"))


def test_rejects_rim_that_is_not_the_outermost_feature(session):
    # A hub reaching past the tips hijacks r_tip, so the height-implied module no
    # longer matches the tip-radius module. The sanity gate must reject instead of
    # returning plausible-looking but wrong radii/module.
    session.execute(
        "show(spur_gear(module=4, teeth=24, thickness=10) + extrude(RegularPolygon(58, 6), 10), 'g')"
    )
    assert "error" in recognise_teeth(session.current_shape)


def test_bad_axis_raises(session):
    session.execute("show(spur_gear(module=4, teeth=12, thickness=5), 'g')")
    with pytest.raises(ValueError, match="unknown axis"):
        recognise_teeth(session.current_shape, axis="Q")
