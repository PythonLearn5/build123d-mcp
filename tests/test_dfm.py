"""Tests for the self-contained DFM rule engine (``build123d_mcp.dfm``).

The engine ports text-to-cad's design-for-manufacture rules onto build123d shapes alone. These tests cover the
result contract every process shares, a printable part that passes, one negative case caught per process with
the code expected, and the "cannot measure -- never report ok" and "a check that needs an option says so" arms.
"""

import pytest
from build123d import Box, Cylinder, Rectangle, extrude

from build123d_mcp.dfm import MODULES, PROCESSES, check

# ---------------------------------------------------------------------------
# fixtures and helpers
# ---------------------------------------------------------------------------

#: The keys of the contract dict every process returns.
CONTRACT = {"process", "status", "findings", "measurements", "note", "options"}
#: The keys of every finding.
FINDING = {"code", "severity", "message", "refs", "value", "limit", "unit", "source"}


def _codes(report):
    return {found["code"] for found in report["findings"]}


def _printable_box():
    """A solid box thick enough for every process's wall minimum."""
    return Box(30, 30, 10)


def _thin_shell():
    """An open box with a 0.4 mm wall: too thin to mold in ABS and to print on FDM."""
    return Box(50, 50, 20) - Box(49.2, 49.2, 25)


# ---------------------------------------------------------------------------
# the result contract
# ---------------------------------------------------------------------------


def test_every_process_runs_and_returns_the_contract():
    for process in PROCESSES:
        options = {"pull": "z"} if process == "molding" else {}
        report = check(_printable_box(), process, **options)
        assert set(report) == CONTRACT
        assert report["process"] == process
        assert report["status"] in ("ok", "failed", "not_checked")
        for found in report["findings"]:
            assert set(found) == FINDING
            assert found["severity"] in ("error", "warning", "info")
        assert isinstance(report["measurements"], dict)
        assert isinstance(report["note"], str) and report["note"]


def test_processes_tuple_matches_the_modules():
    assert set(PROCESSES) == set(MODULES)
    for process, module in MODULES.items():
        assert callable(module.check)
        assert process in PROCESSES


def test_unknown_process_is_rejected():
    with pytest.raises(ValueError):
        check(_printable_box(), "welding")


# ---------------------------------------------------------------------------
# a printable part passes
# ---------------------------------------------------------------------------


def test_printable_box_passes_printing():
    report = check(_printable_box(), "printing", technology="fdm")
    assert report["status"] == "ok"
    assert report["findings"] == []


def test_a_drafted_wall_passes_the_molding_draft_rules():
    drafted = extrude(Rectangle(40, 40), amount=25, taper=5)  # ~5 deg of draft on the walls
    report = check(drafted, "molding", pull="z", material="abs")
    assert "molding.draft" not in _codes(report)
    assert "molding.draft_min" not in _codes(report)


# ---------------------------------------------------------------------------
# a negative case is caught per process
# ---------------------------------------------------------------------------


def test_thin_wall_fails_printing():
    report = check(_thin_shell(), "printing", technology="fdm")
    assert report["status"] == "failed"
    assert "printing.wall" in _codes(report)


def test_thin_wall_fails_cnc():
    report = check(_thin_shell(), "cnc", material="aluminum")
    assert report["status"] == "failed"
    assert "cnc.wall_thickness" in _codes(report)


def test_over_thick_plate_fails_sheet():
    report = check(Box(100, 60, 30), "sheet")
    assert report["status"] == "failed"
    assert "sheet.thickness_limit" in _codes(report)


def test_tiny_hole_warns_sheet():
    plate = Box(100, 60, 2) - Cylinder(0.3, 4)
    report = check(plate, "sheet")
    assert "sheet.hole_diameter" in _codes(report)
    assert report["status"] == "ok"  # a warning, not an error


def test_thin_wall_fails_molding():
    report = check(_thin_shell(), "molding", pull="z", material="abs")
    assert report["status"] == "failed"
    assert "molding.wall_too_thin" in _codes(report)


# ---------------------------------------------------------------------------
# "cannot measure -- never report ok" and option-gated checks
# ---------------------------------------------------------------------------


def test_unmeasurable_shape_is_not_checked():
    report = check(None, "printing")
    assert report["status"] == "not_checked"
    assert report["findings"] == []


def test_molding_without_a_pull_is_not_checked():
    report = check(_printable_box(), "molding")
    assert report["status"] == "not_checked"
    assert "pull" in report["note"]


def test_molding_rejects_a_metal():
    with pytest.raises(ValueError):
        check(_printable_box(), "molding", pull="z", material="aluminum")


def test_cnc_corner_radius_needs_tools():
    # A pocket with sharp internal vertical corners: the corner rule only runs with tools given.
    pocked = Box(40, 40, 20) - Box(20, 20, 25)
    without = check(pocked, "cnc", material="aluminum")
    assert "cnc.internal_corner_radius needs tools" in without["note"]
    with_tools = check(pocked, "cnc", material="aluminum", tools="3,6,10")
    assert "was skipped" not in with_tools["note"]
