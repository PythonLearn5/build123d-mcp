"""逐样件隔离运行；全部验收成功才输出可保存的 JSON。"""

import argparse
import json
import math
import platform
import subprocess
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path
from time import perf_counter


def run_case(name):
    import psutil
    from build123d import export_step, import_step
    from reference_accuracy import accuracy
    from reference_parts import CASES, measure_case

    from build123d_mcp.tools.validate import _gate_report

    def inspect(shape):
        gate = _gate_report(shape)
        if not gate["passes_gate"]:
            raise ValueError(f"{name}: {gate['reasons']}")
        return {
            "solids": gate["n_solids"],
            "faces": len(shape.faces()),
            "volume_mm3": shape.volume,
            "gate_passed": True,
            "mesh_check": gate["mesh_check"],
            "dimensions_mm": measure_case(name, shape),
            "accuracy": accuracy(name, shape),
        }

    process = psutil.Process()
    before = process.memory_info().rss
    start = perf_counter()
    shape = CASES[name][0]()
    elapsed = perf_counter() - start
    after = process.memory_info().rss
    built = inspect(shape)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "part.step"
        if not export_step(shape, path):
            raise ValueError(f"{name}: STEP 导出失败")
        readback = inspect(import_step(path))
    if not math.isclose(built["volume_mm3"], readback["volume_mm3"], rel_tol=1e-4, abs_tol=0.001):
        raise ValueError(f"{name}: STEP 回读体积超差")
    return {
        "name": name,
        "build_s": round(elapsed, 5),
        "rss_before_bytes": before,
        "rss_after_bytes": after,
        "built": built,
        "step_readback": readback,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", help="仅运行指定的基准样件")
    parser.add_argument("--output", type=Path, help="写入 JSON（默认打印）")
    parser.add_argument("--worker", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        print(json.dumps(run_case(args.worker)))
        return

    import OCP
    from reference_parts import CASES

    if args.case and args.case not in CASES:
        parser.error(f"未知样件，可选：{', '.join(CASES)}")
    records = []
    for name in [args.case] if args.case else CASES:
        child = subprocess.run(
            [sys.executable, __file__, "--worker", name],
            stdout=subprocess.PIPE,
            text=True,
            timeout=120,
            check=True,
        )
        records.append(json.loads(child.stdout))
    data = {
        "schema": 1,
        "environment": {
            "platform": platform.platform(),
            "python": platform.python_version(),
            "build123d": version("build123d"),
            "ocp": OCP.__version__,
        },
        "cases": records,
    }
    text = json.dumps(data, indent=2) + "\n"
    if args.output:
        args.output.write_text(text, encoding="utf-8")
    else:
        print(text, end="")


if __name__ == "__main__":
    main()
