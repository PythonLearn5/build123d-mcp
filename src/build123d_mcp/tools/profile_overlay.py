"""以共享的三个控制点配准正视图；只对人工指定的轮廓证据点测像素距离。"""

import cmath
import json
import math
from pathlib import Path

from PIL import Image, ImageDraw

from build123d_mcp.tools._paths import check_input_size, safe_input_path, safe_output_path


def _point(pair):
    if len(pair) != 2 or not all(math.isfinite(v) for v in pair):
        raise ValueError("expected a finite coordinate pair")
    return complex(*pair)


def _arc(segment, a, m, b):
    if "sweep_deg" in segment:
        center = _point(segment["center"])
        sweep = math.radians(segment["sweep_deg"])
    else:
        u, v = m - a, b - a
        cross = (u.conjugate() * v).imag
        if abs(cross) < 1e-12:
            raise ValueError("degenerate arc")
        center = a + 1j * (abs(v)**2 * u - abs(u)**2 * v) / (2 * cross)
        start, mid, end = [cmath.phase(p - center) for p in (a, m, b)]
        sweep = (end - start) % math.tau
        if (mid - start) % math.tau > sweep:
            sweep -= math.tau
    if not 0 < abs(sweep) <= math.tau + 1e-8 or abs(a-center) == 0:
        raise ValueError("invalid circular sweep")
    return center, sweep


def _projector(controls, check_px):
    if len(controls) != 3 or not math.isfinite(check_px) or check_px <= 0:
        raise ValueError("need three controls and a positive pixel residual limit")
    model = [_point(c["xy"]).conjugate() for c in controls]
    pixels = [_point(c["pixel"]) for c in controls]
    if abs(model[1]-model[0]) < 1e-9 or abs(pixels[1]-pixels[0]) < 1:
        raise ValueError("coincident registration points")
    scale = (pixels[1]-pixels[0]) / (model[1]-model[0])
    baseline = (model[2]-model[0]) / (model[1]-model[0])
    if abs(baseline.imag) * abs(pixels[1]-pixels[0]) <= check_px:
        raise ValueError("third control too near baseline")

    def project(p):
        return pixels[0] + scale * (p.conjugate()-model[0])

    residual = abs(project(model[2].conjugate()) - pixels[2])
    if residual > check_px:
        raise ValueError("view registration mismatch; verify scale, side and handedness")
    def unproject(p):
        return (model[0] + (p - pixels[0]) / scale).conjugate()

    return project, unproject, abs(scale), residual


def _polar_samples(points, origin):
    """Smallest containing sector for samples of a localized window, including across zero."""
    rays = [p - origin for p in points]
    if len(set(rays)) < 3 or any(abs(p) < 1e-9 for p in rays):
        return None
    angles = sorted(math.degrees(cmath.phase(p)) % 360 for p in rays)
    gaps = [b - a for a, b in zip(angles, angles[1:] + [angles[0] + 360])]
    i = max(range(len(gaps)), key=gaps.__getitem__)
    span = 360 - gaps[i]
    if span >= 180:
        return None
    return {"start_deg": angles[(i + 1) % len(angles)], "end_deg": angles[i],
            "span_deg": span, "r_min_mm": min(map(abs, rays)), "r_max_mm": max(map(abs, rays))}


def draw_profiles(image, features, controls, check_px=3, polar_origin_xy=None):
    project, unproject, scale, residual = _projector(controls, check_px)
    origin = None if polar_origin_xy is None else _point(polar_origin_xy)
    out = image.convert("RGB")
    draw = ImageDraw.Draw(out)
    report = {}
    if not 1 <= len(features) <= 128:
        raise ValueError("expected 1..128 named features")
    for feature in features:
        name = feature["name"]
        if not name or name in report:
            raise ValueError("expected unique feature names")
        probes = [_point(p) for p in feature.get("reference_px", [])]
        if len(probes) > 256 or not 1 <= len(feature["segments"]) <= 256:
            raise ValueError("expected at most 256 probes and 1..256 segments per feature")
        distances = [math.inf] * len(probes)
        model_samples = []
        for s in feature["segments"]:
            pts = [_point(p) for p in s["points"]]
            a, b = pts[0], pts[-1]
            if s["kind"] == "line":
                start, end = project(a), project(b)
                v = end - start
                if not abs(v):
                    raise ValueError("zero-length line")
                for j, p in enumerate(probes):
                    t = min(1, max(0, ((p-start)/v).real))
                    distances[j] = min(distances[j], abs(p-start-t*v))
                path = [start, end]
                if origin is not None:
                    t = min(1, max(0, ((origin-a)/(b-a)).real))
                    model_samples.extend((a, a+t*(b-a), b))
            elif s["kind"] == "arc":
                c, sweep = _arc(s, *pts)
                center, ray = project(c), project(a)-project(c)
                for j, p in enumerate(probes):
                    # 图像 Y 轴向下，投影后圆弧的旋向与模型相反。
                    angle = (cmath.phase((p-center)/ray) * -math.copysign(1, sweep)) % math.tau
                    d = (abs(abs(p-center)-abs(ray)) if angle <= abs(sweep)
                         else min(abs(p-project(a)), abs(p-project(b))))
                    distances[j] = min(distances[j], d)
                n = min(4096, max(2, math.ceil(abs(sweep)*math.sqrt(abs(a-c)*scale))))
                path = [center + ray * cmath.exp(-1j*sweep*i/n) for i in range(n+1)]
                if origin is not None:
                    model_samples.extend(unproject(p) for p in path)
            else:
                raise ValueError(f"{name}: unsupported overlay segment")
            draw.line([(p.real, p.imag) for p in path], fill="red", width=2)
        for p in probes:
            draw.ellipse((p.real-2, p.imag-2, p.real+2, p.imag+2), outline="blue")
        worst = max(range(len(probes)), key=distances.__getitem__) if probes else None
        report[name] = {
            "sample_count": len(probes),
            "max_sample_error_px": None if worst is None else distances[worst],
            "worst_reference_px": None if worst is None else feature["reference_px"][worst],
        }
        if origin is not None:
            report[name]["polar_samples"] = {
                "drawing": _polar_samples([unproject(p) for p in probes], origin),
                "section": _polar_samples(model_samples, origin),
            }
    return out, {"registration_residual_px": residual, "scale_px_per_mm": scale,
                 "polar_origin_xy": polar_origin_xy, "features": report, "visual_only": True}


def overlay_section_loops(image_path, features, controls, output_path, check_px=3, polar_origin_xy=None,
                          require_reference_px=False):
    missing = [f.get("name") for f in features if not f.get("reference_px")]
    if require_reference_px and missing:
        return json.dumps({"status": "unverified", "visual_only": True, "missing_reference_px": missing,
                           "reason": "only a visual overlay is possible without drawing samples; no PNG written"})
    source = safe_input_path(image_path)
    check_input_size(source, "raster")
    dest = Path(safe_output_path(output_path))
    if dest.suffix.lower() != ".png" or dest == Path(source):
        raise ValueError("output must be a separate PNG")
    with Image.open(source) as image:
        if image.width * image.height > 32_000_000:
            raise ValueError("scan exceeds 32 megapixels")
        out, report = draw_profiles(image, features, controls, check_px, polar_origin_xy)
    dest.parent.mkdir(parents=True, exist_ok=True)
    out.save(dest, format="PNG")
    return json.dumps(dict(report, missing_reference_px=missing, output=str(dest)))
