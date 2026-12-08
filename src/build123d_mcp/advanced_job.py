"""本地离线 CLI 和 execute() 共用的有界几何作业。临时目录仅在成功后发布。"""

import argparse
import json
import math
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import psutil

SOLID_NAMES = ("variable_screw", "helical_gear", "internal_gear", "gear_rack", "twisted_blade")
MESH_NAMES = ("honeycomb", "lattice", "gyroid")


def _compute(name, params, path):
    if name in MESH_NAMES:
        from build123d_mcp.porous_mesh import write_porous

        return write_porous(path, name, **params)
    from build123d import export_brep, import_step

    from build123d_mcp.advanced_solids import SOLIDS
    from build123d_mcp.tools.export import _write_step
    from build123d_mcp.tools.validate import _gate_report

    solid = SOLIDS[name](**params)
    gate = _gate_report(solid, exact=True)
    if not gate["passes_gate"] or gate["mesh_check"] != "exact" or len(solid.solids()) != 1:
        raise ValueError(f"invalid solid: {gate['reasons']}")
    if path.suffix == ".brep":
        if not export_brep(solid, path):
            raise ValueError("BREP export failed")
    else:
        _write_step(solid, str(path))
        restored = import_step(path)
        restored_gate = _gate_report(restored, exact=True)
        if (
            len(restored.solids()) != 1
            or not restored_gate["passes_gate"]
            or restored_gate["mesh_check"] != "exact"
            or not math.isclose(restored.volume, solid.volume, rel_tol=2e-4, abs_tol=0.001)
        ):
            raise ValueError("STEP readback failed")
    return {
        "volume_mm3": solid.volume,
        "faces": len(solid.faces()),
        "mesh_check": gate["mesh_check"],
    }


def _run(name, params, target, *, timeout=60, memory_mb=1536):
    if type(name) is not str or name not in SOLID_NAMES + MESH_NAMES:
        raise ValueError("unknown advanced geometry")
    if len(params) > 12 or any(
        type(k) is not str
        or not k.isidentifier()
        or len(k) > 32
        or type(v) not in (int, float)
        or not -1e8 < v < 1e8
        for k, v in params.items()
    ):
        raise ValueError("expected a small dictionary of finite numeric parameters")
    if timeout <= 0:
        raise TimeoutError("no geometry budget remaining")
    start = time.monotonic()
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".b123d_job_") as directory:
        work = Path(directory)
        staged = work / ("part" + target.suffix)
        (work / "request.json").write_text(
            json.dumps([name, params, staged.name]), encoding="utf-8"
        )
        with (work / "log").open("wb") as log:
            child = subprocess.Popen(
                [sys.executable, "-m", "build123d_mcp.advanced_job", "--worker", str(work)],
                stdout=log,
                stderr=log,
            )
            peak = 0
            try:
                proc = psutil.Process(child.pid)
                while child.poll() is None:
                    try:
                        peak = max(peak, proc.memory_info().rss)
                    except psutil.NoSuchProcess:
                        break
                    if peak > memory_mb * 1024**2:
                        raise MemoryError(f"{name}: exceeded {memory_mb} MiB RSS budget")
                    left = timeout - (time.monotonic() - start)
                    if left <= 0:
                        raise TimeoutError(f"{name}: exceeded {timeout:g} s job budget")
                    try:
                        child.wait(timeout=min(left, 0.1))
                    except subprocess.TimeoutExpired:
                        pass
            finally:
                if child.poll() is None:
                    child.kill()
                child.wait()
        if child.returncode:
            detail = (work / "log").read_bytes()[-1600:].decode(errors="replace")
            raise ValueError(f"{name}: job failed ({child.returncode}): {detail}")
        report = json.loads((work / "report.json").read_text(encoding="utf-8"))
        if not 0 < staged.stat().st_size <= 128 * 1024**2:
            raise ValueError("output size outside 128 MiB budget")
        os.replace(staged, target)
        return dict(
            report, job=name, elapsed_s=round(time.monotonic() - start, 3), sampled_peak_bytes=peak
        )


def session_solid(name, params, remaining):
    from build123d import import_brep

    if name not in SOLID_NAMES:
        raise ValueError(
            f"advanced_solid supports {SOLID_NAMES}; porous meshes are offline STL only"
        )
    with tempfile.TemporaryDirectory() as directory:
        target = Path(directory) / "result.brep"
        _run(name, params, target, timeout=min(60, remaining - 3))
        return import_brep(target).solids()[0]


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--worker":
        work = Path(sys.argv[2])
        name, params, file = json.loads((work / "request.json").read_text(encoding="utf-8"))
        report = _compute(name, params, work / file)
        (work / "report.json").write_text(json.dumps(report), encoding="utf-8")
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", choices=SOLID_NAMES + MESH_NAMES)
    parser.add_argument("output", type=Path)
    parser.add_argument("parameters", nargs="*", metavar="key=number")
    args = parser.parse_args()
    ext = ".stl" if args.name in MESH_NAMES else ".step"
    if args.output.suffix.lower() != ext:
        parser.error(f"expected {ext} output")
    try:
        params = {k: json.loads(v) for k, v in (item.split("=", 1) for item in args.parameters)}
        print(json.dumps(_run(args.name, params, args.output.resolve()), indent=2))
    except (ValueError, OSError, MemoryError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
