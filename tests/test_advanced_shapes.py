import math

import pytest
from build123d import Vector, import_step

from build123d_mcp.advanced_job import _run
from build123d_mcp.advanced_solids import (
    gear_rack,
    helical_gear,
    internal_gear,
    twisted_blade,
    variable_screw,
)


@pytest.mark.parametrize("first,last", [(16, 24), (24, 16), (20, 20)])
def test_variable_lead(first, last):
    s = variable_screw(lead_start=first, lead_end=last)
    shell = s.shells()[0]
    for i in range(1, 20):
        u = i / 20
        angle = (
            2
            * math.pi
            * (
                18 * u / first
                if first == last
                else 18 * math.log1p(u * (last - first) / first) / (last - first)
            )
        )
        assert shell.distance_to((6 * math.cos(angle), 6 * math.sin(angle), 18 * u)) < 0.01
        assert not s.is_inside((-5.8 * math.sin(angle), 5.8 * math.cos(angle), 18 * u))
    assert s.volume == pytest.approx(math.pi * 6 * 4 * 18, rel=0.001)


@pytest.mark.parametrize("beta", [20, -20])
def test_helical_tooth_phase(beta):
    s = helical_gear(beta=beta)
    caps = sorted(
        (f for f in s.faces() if f.bounding_box().size.Z < 0.0001), key=lambda f: f.center().Z
    )
    lower, upper = caps
    twist = 4 * math.tan(math.radians(beta)) / 10
    p = max((v.center() for v in lower.vertices()), key=lambda v: v.length)
    target = (
        p.X * math.cos(twist) - p.Y * math.sin(twist),
        p.X * math.sin(twist) + p.Y * math.cos(twist),
        4,
    )
    assert min((v.center() - Vector(target)).length for v in upper.vertices()) < 0.002
    assert p.length == pytest.approx(11, abs=0.001)


def test_internal_and_rack_pitch():
    ring = internal_gear()
    base = 20 * math.cos(math.radians(20))
    inv_pa = math.tan(math.radians(20)) - math.radians(20)
    for i in range(17):
        r = 19 + (21.25 - 19) * i / 16
        a = math.acos(base / r)
        flank = math.pi / 80 + inv_pa - (math.tan(a) - a)
        assert ring.shells()[0].distance_to((r * math.cos(flank), r * math.sin(flank), 2)) < 0.012
    for i in range(40):
        for offset, material in [(0, False), (0.5, True)]:
            a = 2 * math.pi * (i + offset) / 40
            assert ring.is_inside((20 * math.cos(a), 20 * math.sin(a), 2)) == material
    rack = gear_rack()
    assert rack.bounding_box().size.X == pytest.approx(10 * math.pi)
    for i in range(10):
        assert rack.is_inside(((i + 0.5) * math.pi, 2, 2))
        assert not rack.is_inside(((i + 0.05) * math.pi, 2, 2))
    for y in (0.2, 1.25, 2.1):
        x = math.pi * 0.75 - (y - 1.25) * math.tan(math.radians(20))
        assert rack.shells()[0].distance_to((x, y, 2)) < 1e-5


@pytest.mark.parametrize("wall", [0, 0.4])
def test_blade_seams_and_intermediate_sections(wall):
    s = twisted_blade(wall=wall)
    shell = s.shells()[0]
    for u in (0.07, 0.31, 0.61, 0.94):
        c, t = math.cos(math.radians(35 * u)), math.sin(math.radians(35 * u))

        def point(a, inset=0):
            x = (10 * (1 - 0.35 * u) - inset) * math.cos(a)
            y = (2 * (1 - 0.35 * u) - inset) * math.sin(a)
            return Vector(5 * u * u + x * c - y * t, x * t + y * c, 30 * u)

        for a in (0, 0.3, 1.2, math.pi):
            assert shell.distance_to(point(a)) < 0.01
            if wall:
                assert shell.distance_to(point(a, wall)) < 0.01
        p = point(0)
        seam = sorted(s.faces(), key=lambda f: f.distance_to(p))[:2]
        assert seam[0].normal_at(p).dot(seam[1].normal_at(p)) > 0.999
        assert s.is_inside((5 * u * u, 0, 30 * u)) == (not wall)


@pytest.mark.parametrize(
    "name", ["variable_screw", "helical_gear", "internal_gear", "gear_rack", "twisted_blade"]
)
def test_solid_job_step_roundtrip(tmp_path, name):
    path = tmp_path / "result.step"
    report = _run(name, {"wall": 0.4} if name == "twisted_blade" else {}, path)
    assert import_step(path).volume == pytest.approx(report["volume_mm3"], rel=2e-4)


@pytest.mark.parametrize("kind", ["honeycomb", "lattice", "gyroid"])
def test_mesh_job(tmp_path, kind):
    path = tmp_path / "result.stl"
    r = _run(kind, {}, path)
    assert r["bounds_mm"] == pytest.approx([0, 16] * 3, abs=0.002)
    assert path.stat().st_size == 84 + 50 * r["triangles"]
    assert r["field_bytes"] == 4 * r["voxels"]


@pytest.mark.parametrize(
    "opts,error", [({"timeout": 0.001}, TimeoutError), ({"memory_mb": 0.001}, MemoryError)]
)
def test_killed_job_preserves_previous_file(tmp_path, opts, error):
    path = tmp_path / "part.step"
    path.write_bytes(b"old")
    with pytest.raises(error):
        _run("internal_gear", {}, path, **opts)
    assert path.read_bytes() == b"old" and list(tmp_path.iterdir()) == [path]


def test_limits_and_worker_reuse():
    from build123d_mcp.porous_mesh import write_porous
    from build123d_mcp.worker import WorkerSession

    with pytest.raises(ValueError, match="budget"):
        write_porous(None, "gyroid", cells=12, resolution=64)
    with pytest.raises(ValueError, match="budget"):
        variable_screw(length=200, lead_start=1)
    worker = WorkerSession()
    try:
        assert "rack_ok" in worker.execute(
            "rack=advanced_solid('gear_rack',teeth=5)\nprint('rack_ok')"
        )
        assert "error" in worker.execute("part=advanced_solid('internal_gear',teeth=1)").lower()
        assert "still_ok" in worker.execute("assert rack.volume>0\nprint('still_ok')")
    finally:
        worker._kill_worker()
