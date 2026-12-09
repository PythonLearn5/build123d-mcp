"""In-namespace geometry helpers (#366 pattern): spur_gear / safe_fuse / safe_cut /
clean_shape are callable INSIDE execute() so an agent need not re-derive involute
maths, and the coincident-face boolean trap fails loudly instead of silently.
"""

import math

import pytest
from build123d import Box

from build123d_mcp.geometry_helpers import _finish_boolean
from build123d_mcp.session import _INJECTED, Session


@pytest.fixture
def session():
    s = Session()
    s.execute("from build123d import *")
    return s


# --- spur_gear ------------------------------------------------------------- #


def test_spur_gear_builds_a_valid_single_solid(session):
    session.execute("g = spur_gear(module=2, teeth=20, thickness=10)")
    gear = session.namespace["g"]
    assert len(gear.solids()) == 1
    assert gear.is_valid


def test_spur_gear_volume_tracks_the_pitch_circle(session):
    # A gear's volume is close to (but under) the pitch cylinder's: the teeth add
    # at the tip and the gaps remove at the root, roughly cancelling out.
    module, teeth, thickness = 2.0, 20, 10.0
    session.execute(f"g = spur_gear(module={module}, teeth={teeth}, thickness={thickness})")
    pitch_volume = math.pi * (module * teeth / 2.0) ** 2 * thickness
    ratio = session.namespace["g"].volume / pitch_volume
    assert 0.9 < ratio < 1.1


def test_spur_gear_tip_diameter_matches_the_standard(session):
    # Tip diameter = (Z + 2) * module for standard (non-profile-shifted) gears.
    session.execute("g = spur_gear(module=3, teeth=30, thickness=6)")
    size = session.namespace["g"].bounding_box().size
    assert size.X == pytest.approx(32 * 3, abs=0.05)
    assert size.Z == pytest.approx(6, abs=1e-6)


def test_spur_gear_toothless_sector_removes_only_teeth(session):
    session.execute("full = spur_gear(module=18, teeth=102, thickness=196)")
    session.execute("gap = spur_gear(module=18, teeth=102, thickness=196, toothless=(330, 30))")
    full, gap = session.namespace["full"], session.namespace["gap"]
    assert len(gap.solids()) == 1 and gap.is_valid
    assert gap.volume < full.volume
    # Only the ~17 teeth inside the 60° sector are dropped (85 of 102 remain), so
    # the rim stays intact: a small volume change, NOT a 60° pie slice (which
    # would be a full sixth of the volume — the "Pac-Man" bug).
    assert 0.0 < (full.volume - gap.volume) / full.volume < 0.05
    # The +X diameter is where the sector is centred: it now ends at the root
    # circle, while a toothed direction still reaches the tip circle.
    assert gap.bounding_box().size.X < full.bounding_box().size.X


def test_spur_gear_rejects_nonsense_arguments(session):
    assert "Error" in session.execute("spur_gear(module=0, teeth=20, thickness=5)")
    assert "Error" in session.execute("spur_gear(module=2, teeth=2, thickness=5)")
    assert "Error" in session.execute("spur_gear(module=2, teeth=20, thickness=-1)")


# --- safe_fuse / safe_cut -------------------------------------------------- #


def test_safe_fuse_merges_into_one_solid(session):
    session.execute("b = safe_fuse(Box(40, 40, 20), Box(20, 20, 20).moved(Pos(0, 0, 20)))")
    b = session.namespace["b"]
    assert len(b.solids()) == 1
    assert b.volume == pytest.approx(40 * 40 * 20 + 20 * 20 * 20)


def test_safe_cut_removes_material(session):
    session.execute("c = safe_cut(Box(40, 40, 20), Cylinder(5, 60).moved(Pos(0, 0, -20)))")
    c = session.namespace["c"]
    assert len(c.solids()) == 1
    assert c.volume < 40 * 40 * 20
    assert c.is_valid


def test_safe_cut_warns_on_a_noop_cut(session):
    # A cut tool that misses the base entirely removes nothing: a loud warning, not
    # a silent success and not an error (a deliberate no-op is legitimate).
    out = session.execute("c = safe_cut(Box(10, 10, 10), Cylinder(2, 5).moved(Pos(50, 0, 0)))")
    assert "Error" not in out
    assert "no material removed" in out
    assert session.namespace["c"].volume == pytest.approx(1000.0)


# --- toothed_rim ----------------------------------------------------------- #


def test_toothed_rim_cuts_teeth_into_a_blank(session):
    # A blank whose rim reaches the tip radius gains involute teeth; the toothless
    # sector keeps its material out to sector_base_radius rather than the root.
    # The blank must span the same z band the teeth are cut over (z0..z1).
    session.execute(
        "from build123d import *\n"
        "blank = Cylinder(52.5, 10, align=(Align.CENTER, Align.CENTER, Align.MIN))"
        " - Cylinder(8, 20, align=(Align.CENTER, Align.CENTER, Align.MIN))\n"
        "rim = toothed_rim(blank, module=4, teeth=24, z0=0, z1=10, "
        "toothless=(240, 300), sector_base_radius=50)"
    )
    rim = session.namespace["rim"]
    assert len(rim.solids()) == 1
    assert rim.is_valid
    session.execute("tr = find_teeth(rim)")
    tr = session.namespace["tr"]
    assert tr["teeth"] == 24
    assert tr["present_teeth"] < 24  # the sector's teeth are gone
    # The 240..300° sector drops the five teeth whose centres fall in it, so its
    # centre is 270° and the recognizer's wrap-aware span (75°) covers the whole
    # toothless arc, not a half-pitch-shifted approximation.
    assert tr["toothless"]["center_deg"] == pytest.approx(270.0, abs=0.5)
    assert tr["toothless"]["missing_teeth"] == 5


def test_toothed_rim_phase_rotates_the_toothless_sector_with_the_pattern(session):
    # phase_deg must rotate the retained toothless land together with the teeth:
    # half a pitch (180/teeth) moves a whole tooth onto 270°, so the 60° sector
    # now spans four teeth (not five) and stays centred on 270°. Feeding the
    # unshifted window instead would drop five teeth and skew the sector to 277.5°.
    session.execute(
        "from build123d import *\n"
        "blank = Cylinder(52.5, 10, align=(Align.CENTER, Align.CENTER, Align.MIN))"
        " - Cylinder(8, 20, align=(Align.CENTER, Align.CENTER, Align.MIN))\n"
        "rim = toothed_rim(blank, module=4, teeth=24, z0=0, z1=10, "
        "toothless=(240, 300), sector_base_radius=50, phase_deg=180/24)"
    )
    session.execute("tr = find_teeth(rim)")
    tr = session.namespace["tr"]
    assert tr["toothless"]["center_deg"] == pytest.approx(270.0, abs=0.5)
    assert tr["toothless"]["missing_teeth"] == 4


def test_toothed_rim_rejects_bad_bounds(session):
    assert "Error" in session.execute(
        "toothed_rim(Box(10, 10, 10), module=4, teeth=24, z0=5, z1=5)"
    )
    assert "Error" in session.execute(
        "toothed_rim(Box(10, 10, 10), module=4, teeth=24, z0=0, z1=10, margin=0)"
    )


def test_safe_fuse_requires_an_operand(session):
    assert "Error" in session.execute("safe_fuse(Box(1, 1, 1))")
    assert "Error" in session.execute("safe_cut(Box(1, 1, 1))")


def test_finish_boolean_raises_when_a_body_is_dropped():
    # The guard that turns a silent body-drop into a loud, actionable error.
    with pytest.raises(ValueError, match="below the largest operand"):
        _finish_boolean(Box(1, 1, 1), "fuse", heal=False, lower_bound=1000.0)


# --- clean_shape ----------------------------------------------------------- #


def test_clean_shape_returns_a_new_unmodified_input(session):
    session.execute("orig = Box(10, 10, 10)\ncleaned = clean_shape(orig)")
    orig, cleaned = session.namespace["orig"], session.namespace["cleaned"]
    assert cleaned is not orig
    assert cleaned.is_valid and cleaned.volume == pytest.approx(1000.0)
    assert orig.volume == pytest.approx(1000.0)


# --- namespace plumbing ---------------------------------------------------- #


def test_geometry_helpers_are_injected_not_user_variables(session):
    for name in ("spur_gear", "toothed_rim", "safe_fuse", "safe_cut", "clean_shape"):
        assert name in _INJECTED
        assert name in session.namespace


def test_geometry_helpers_work_via_real_worker_session():
    # They live on Session, so they must work in the real WORKER (a daemon
    # subprocess) under the normal sandbox, not just the in-process Session.
    from build123d_mcp.worker import WorkerSession

    ws = WorkerSession()
    try:
        ws.execute("from build123d import *")
        assert "OK 1" in ws.execute(
            "print('OK', len(spur_gear(module=2, teeth=20, thickness=10).solids()))"
        )
        assert "OK 1" in ws.execute(
            "print('OK', len(safe_fuse(Box(40, 40, 20), "
            "Box(20, 20, 20).moved(Pos(0, 0, 20))).solids()))"
        )
    finally:
        ws._kill_worker()
