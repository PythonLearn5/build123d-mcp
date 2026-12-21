"""Overlay inspect_window segments on a scan using three labelled control points."""

import argparse
import json
from pathlib import Path

from PIL import Image

from build123d_mcp.tools.profile_overlay import draw_profiles


def render_overlay(image, segments, controls, *, check_px=3):
    out, report = draw_profiles(image, [{"name": "profile", "segments": segments}], controls, check_px)
    return out, report["registration_residual_px"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("scan", "spec", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    if args.output.resolve() in (args.scan.resolve(), args.spec.resolve()):
        parser.error("output must not replace input")
    spec = json.loads(args.spec.read_text(encoding="utf-8"))
    with Image.open(args.scan) as scan:
        result, error = render_overlay(scan, spec["segments"], spec["controls"])
    result.save(args.output, format="PNG")
    print(f"visual reference only; independent control residual {error:.2f} px")
