"""check_model / inspect_interference — measured model checks.

Every verdict these tools return is read off the geometry (volume, bbox, exact
intersection), so each test builds real solids and asserts the *measured* result,
including a negative case that must be caught.
"""

import json

from build123d_mcp.session import Session
from build123d_mcp.tools.check_model import check_model
from build123d_mcp.tools.diff_step import diff_step
from build123d_mcp.tools.execute_file import execute_file_code, read_source
from build123d_mcp.tools.inspect_interference import inspect_interference


def _session_with(*code_lines: str) -> Session:
    session = Session()
    session.execute("from build123d import *\n" + "\n".join(code_lines))
    return session


def _payload(text: str) -> dict:
    """Return the JSON object a digest-prefixed tool result carries."""
    return json.loads(text.split("\n\n", 1)[1])


# --------------------------------------------------------------------------- #
# check_model
# --------------------------------------------------------------------------- #


def test_check_model_passes_a_clean_box():
    session = _session_with("show(Box(10, 10, 5), 'part')")
    report = _payload(check_model(session, "part"))
    assert report["status"] == "ok"
    assert report["summary"]["conforms"] is True
    assert report["measurements"]["volume"] > 0
    assert report["measurements"]["bbox"]["xsize"] == 10.0
    # Structural tiers are all present and passing.
    tiers = {c["requirement"]: c for c in report["conformance"]}
    assert tiers["passes validity gate"]["status"] == "PASS"
    assert tiers["single body"]["status"] == "PASS"


def test_check_model_fails_a_declared_envelope_miss():
    session = _session_with("show(Box(10, 10, 5), 'part')")
    # Ask for a 20 mm X envelope the 10 mm box cannot meet — a measured FAIL.
    report = _payload(check_model(session, "part", expect='{"envelope_mm": {"x": [19, 21]}}'))
    assert report["status"] == "failed"
    assert report["summary"]["conforms"] is False
    miss = next(c for c in report["conformance"] if c["requirement"].startswith("envelope_mm.x"))
    assert miss["status"] == "FAIL" and miss["actual"] == 10.0


def test_check_model_marks_unknown_expectation_unverified():
    session = _session_with("show(Box(10, 10, 5), 'part')")
    report = _payload(check_model(session, "part", expect='{"colour": "red"}'))
    unknown = next(c for c in report["conformance"] if "unrecognised" in c["requirement"])
    assert unknown["status"] == "UNVERIFIED"
    # UNVERIFIED is not a pass: a spec made only of unknown keys never conforms.
    assert "colour" in unknown["requirement"]


def test_check_model_rejects_malformed_expectation():
    session = _session_with("show(Box(10, 10, 5), 'part')")
    assert "not valid JSON" in check_model(session, "part", expect="{not json}")


# --------------------------------------------------------------------------- #
# inspect_interference
# --------------------------------------------------------------------------- #


def test_inspect_interference_flags_an_overlap():
    session = _session_with(
        "show(Box(10, 10, 10), 'a')",
        "show(Box(10, 10, 10).move(Location((5, 0, 0))), 'b')",
    )
    report = _payload(inspect_interference(session))
    assert report["status"] == "failed"
    assert report["summary"]["interferences"] == 1
    assert report["findings"][0]["code"] == "interference.overlap"
    assert report["findings"][0]["value"] > 0


def test_inspect_interference_reports_a_clear_gap_as_ok():
    session = _session_with(
        "show(Box(10, 10, 10), 'a')",
        "show(Box(10, 10, 10).move(Location((20, 0, 0))), 'b')",
    )
    report = _payload(inspect_interference(session))
    assert report["status"] == "ok"
    assert report["summary"]["clear"] == 1 and report["findings"] == []


def test_inspect_interference_fit_whitelist_excuses_a_pair():
    session = _session_with(
        "show(Box(10, 10, 10), 'a')",
        "show(Box(10, 10, 10).move(Location((5, 0, 0))), 'b')",
    )
    report = _payload(inspect_interference(session, fit="a:b"))
    assert report["status"] == "ok"  # the only overlap is an intentional fit
    assert report["summary"]["allowed"] == 1 and report["findings"] == []


def test_inspect_interference_needs_two_objects():
    session = _session_with("show(Box(1, 1, 1), 'solo')")
    report = _payload(inspect_interference(session))
    assert report["status"] == "not_checked" and report["summary"]["pairs"] == 0


# --------------------------------------------------------------------------- #
# diff_step carries the design-ledger context (folded in from compare_revisions)
# --------------------------------------------------------------------------- #


def test_diff_step_attaches_design_history(tmp_path):
    session = Session()
    path = tmp_path / "model.py"
    path.write_text(
        "from build123d import *\nresult = Box(4, 3, 2)\nshow(result, 'base')\n",
        encoding="utf-8",
    )
    resolved, code, digest = read_source(str(path))
    promoted = json.loads(execute_file_code(session, code, resolved, digest, result_name="base"))
    assert promoted["ok"] is True

    # Diff the recorded revision against a differently sized registered object;
    # the design-ledger row for `base` rides along in revisions[].
    session.execute("from build123d import *\nshow(Box(4, 3, 6), 'taller')")
    report = json.loads(diff_step(session, "base", "taller"))

    assert "error" not in report
    assert report["revisions"][0]["revision"] == 0
    assert report["revisions"][0]["sha256"] == digest
    assert report["revisions"][0]["volume"] == 24.0
