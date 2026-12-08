"""阶段一基准：同一几何契约必须能发现尺寸与实体数回归。"""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from build123d import Box, Plane

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


@pytest.fixture
def parts(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    import reference_parts

    return reference_parts


@pytest.mark.parametrize(
    "name",
    ["keyed_shaft", "stepped_plate", "ribbed_housing", "twin_screw", "transition", "partial_rim"],
)
def test_local_dimensions(parts, name):
    frame = Plane((13, 2, 8), x_dir=(0, 1, 0), z_dir=(1, 0, 0))
    build, height, _ = parts.CASES[name]
    assert parts.measure_case(name, frame * build(), frame=frame)["height"] == pytest.approx(height)


@pytest.mark.parametrize("bad", [-1, 0, float("nan"), float("inf"), True])
def test_invalid_tolerance(parts, bad):
    with pytest.raises(ValueError, match="mm"):
        parts.measure_case("keyed_shaft", None, bad)


def test_missing_slot_fails_even_with_correct_height(parts):
    from build123d import Cylinder

    with pytest.raises(ValueError, match="above_slot_floor"):
        parts.measure_case("keyed_shaft", Cylinder(10, 40, align=parts.BASE))


def test_rejects_extra_body(parts):
    from build123d import Compound, Pos

    with pytest.raises(ValueError, match="实体"):
        parts.measure_case("keyed_shaft", Compound([Box(1, 1, 1), Pos(3, 0, 0) * Box(1, 1, 1)]))


def test_accuracy_budget(parts):
    from reference_accuracy import accuracy

    for name in ("partial_rim", "twin_screw"):
        assert accuracy(name, parts.CASES[name][0]())


def test_benchmark_cli(tmp_path):
    output = tmp_path / "report.json"
    subprocess.run(
        [
            sys.executable,
            str(SCRIPTS / "reference_benchmark.py"),
            "--case",
            "transition",
            "--output",
            str(output),
        ],
        check=True,
        timeout=150,
    )
    (record,) = json.loads(output.read_text(encoding="utf-8"))["cases"]
    assert record["built"]["gate_passed"] and record["step_readback"]["gate_passed"]
    assert record["built"]["volume_mm3"] == pytest.approx(
        record["step_readback"]["volume_mm3"], rel=1e-4
    )
    assert record["build_s"] > 0 and record["rss_after_bytes"] > 0
