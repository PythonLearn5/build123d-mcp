"""Overlay inspect_window segments on a scan using three labelled control points."""

import argparse
import json
import math
from pathlib import Path

from PIL import Image, ImageDraw


def render_overlay(image, segments, controls, *, check_px=3):
    if len(controls) != 3 or not math.isfinite(check_px) or check_px <= 0:
        raise ValueError("need three controls and a positive pixel residual limit")
    model = [complex(*c["xy"]).conjugate() for c in controls]
    pixels = [complex(*c["pixel"]) for c in controls]
    if abs(model[1] - model[0]) < 1e-9 or abs(pixels[1] - pixels[0]) < 1:
        raise ValueError("coincident registration points")
    scale = (pixels[1] - pixels[0]) / (model[1] - model[0])
    vector = (model[2] - model[0]) / (model[1] - model[0])
    if abs(vector.imag) * abs(pixels[1] - pixels[0]) <= check_px:
        raise ValueError("third control too near baseline to disambiguate reflection")

    def project(p):
        return pixels[0] + scale * (p.conjugate() - model[0])

    residual = abs(project(model[2].conjugate()) - pixels[2])
    if residual > check_px:
        raise ValueError("view registration mismatch; verify scale, side and handedness")
    out = image.convert("RGB")
    draw = ImageDraw.Draw(out)
    for segment in segments:
        a, m, b = [complex(*p) for p in segment["points"]]
        if segment["kind"] == "line":
            path = [a, b]
        elif segment["kind"] == "arc":
            u, v = m - a, b - a
            cross = (u.conjugate() * v).imag
            if abs(cross) < 1e-12:
                raise ValueError("degenerate arc")
            center = a + 1j * (abs(v) ** 2 * u - abs(u) ** 2 * v) / (2 * cross)
            start, mid, end = [math.atan2((p - center).imag, (p - center).real) for p in (a, m, b)]
            sweep = (end - start) % math.tau
            if (mid - start) % math.tau > sweep:
                sweep -= math.tau
            n = min(4096, max(2, math.ceil(abs(sweep) * math.sqrt(abs(a - center) * abs(scale)))))
            path = [
                center
                + abs(a - center)
                * complex(math.cos(start + sweep * i / n), math.sin(start + sweep * i / n))
                for i in range(n + 1)
            ]
        else:
            raise ValueError("unsupported overlay segment")
        pp = [project(p) for p in path]
        draw.line([(p.real, p.imag) for p in pp], fill="red", width=2)
    return out, residual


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
