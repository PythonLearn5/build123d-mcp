"""对局部特征取证；仅把可从当前实体复测的量放入 measured。"""

import math
from statistics import mean

from build123d import Axis, GeomType, Plane, Vector


def _section(shape, point, axis):
    origin = Vector(point)
    hits = shape.find_intersection_points(Axis(origin, axis))
    distances = sorted((((p - origin).dot(axis), p) for p, _ in hits), key=lambda row: row[0])
    lo = [p for d, p in distances if d < -1e-6]
    hi = [p for d, p in distances if d > 1e-6]
    if any(abs(d) <= 1e-6 for d, _ in distances):
        raise ValueError("probe lies on a boundary")
    return lo, hi


def _plane_at(shape, point, axis):
    faces = [f for f in shape.faces() if f.distance_to(point) < 1e-5]
    if (
        len(faces) != 1
        or faces[0].geom_type != GeomType.PLANE
        or abs(faces[0].normal_at().dot(axis)) < 0.999999
    ):
        raise ValueError("probe must meet one perpendicular planar face")
    return faces[0]


def _linear(shape, kind, point):
    x, z = Vector(1, 0, 0), Vector(0, 0, 1)
    if shape.is_inside(point) != (kind == "wall"):
        raise ValueError("place the probe inside material for wall, inside the void for pocket")
    lo, hi = _section(shape, point, x)
    if not lo or not hi:
        raise ValueError("no pair of opposing faces")
    left, right = (_plane_at(shape, p, x) for p in (lo[-1], hi[0]))
    if left.normal_at().dot(right.normal_at()) > -0.999999:
        raise ValueError("faces do not oppose each other")
    width = hi[0].X - lo[-1].X
    if kind == "wall":
        return {"wall_mm": width}
    below, above = _section(shape, point, z)
    if above or not below:
        raise ValueError("expected an open pocket above a floor")
    _plane_at(shape, below[-1], z)
    a, b = left.bounding_box(), right.bounding_box()
    if max(abs(a.min.Z - below[-1].Z), abs(b.min.Z - below[-1].Z), abs(a.max.Z - b.max.Z)) > 1e-4:
        raise ValueError("side walls do not share a floor and rim")
    return {"width_mm": width, "depth_mm": a.max.Z - below[-1].Z}


def _helix(shape):
    box = shape.bounding_box()
    tracks = []
    for edge in shape.edges():
        a, b = edge @ 0, edge @ 1
        if abs(a.Z - b.Z) < 1e-5:
            continue
        if max(abs(min(a.Z, b.Z) - box.min.Z), abs(max(a.Z, b.Z) - box.max.Z)) > 0.001:
            raise ValueError("split or partial crest edges")
        # 原生曲线参数直接取点；不根据输入螺距选采样间隔。
        curve = edge.geom_adaptor()
        lo, hi = curve.FirstParameter(), curve.LastParameter()
        pts = [Vector(curve.Value(lo + (hi - lo) * i / 96)) for i in range(97)]
        if pts[0].Z > pts[-1].Z:
            pts.reverse()
        radii = [math.hypot(p.X, p.Y) for p in pts]
        angles = [math.atan2(p.Y, p.X) for p in pts]
        changes = [math.remainder(v - u, 2 * math.pi) for u, v in zip(angles, angles[1:])]
        total = sum(changes)
        predicted_length = math.hypot(pts[-1].Z - pts[0].Z, mean(radii) * total)
        if (
            max(radii) - min(radii) > 0.001
            or abs(total) < 0.05
            or abs(predicted_length - edge.length) > max(0.002, edge.length * 0.0001)
            or max(map(abs, changes)) > math.pi / 2
        ):
            raise ValueError("not a supported constant-radius helix")
        rate = total / (pts[-1].Z - pts[0].Z)
        angle = 0.0
        for p, q, delta in zip(pts, pts[1:], changes):
            angle += delta
            if q.Z <= p.Z or abs(angle - rate * (q.Z - pts[0].Z)) * max(radii) > 0.002:
                raise ValueError("non-uniform helix")
        tracks.append((mean(radii), rate, angles[0]))
    if not tracks or len(tracks) % 4 or len(tracks) > 48:
        raise ValueError("expected four full-height radial edges per start")
    tracks.sort()
    starts = len(tracks) // 4
    inner, outer = tracks[: 2 * starts], tracks[2 * starts :]
    rate = tracks[0][1]
    if outer[0][0] - inner[-1][0] < 0.001 or any(abs(t[1] / rate - 1) > 0.001 for t in tracks):
        raise ValueError("inconsistent helical edges")
    for group in (inner, outer):
        angles = sorted(t[2] % (2 * math.pi) for t in group)
        if group[-1][0] - group[0][0] > 0.001 or (
            starts > 1
            and any(
                abs((angles[(i + 2) % len(angles)] - a) % (2 * math.pi) - 2 * math.pi / starts)
                > 0.001
                for i, a in enumerate(angles)
            )
        ):
            raise ValueError("unequal start spacing or more than two radii")
    if any(
        min(abs(math.remainder(t[2] - u[2], 2 * math.pi)) for u in outer) > 0.001 for t in inner
    ):
        raise ValueError("start flanks do not share radial boundaries")
    lead = 2 * math.pi / abs(rate)
    return {
        "starts": starts,
        "lead_mm": lead,
        "pitch_mm": lead / starts,
        "hand": "right" if rate > 0 else "left",
    }


def measure_feature(shape, kind, *, point=(0, 0, 0), frame=Plane.XY, declared=None, tol_mm=0.01):
    """对简单槽腔、平行壁或恒导程矩形螺旋轴取证。point 是局部坐标。"""
    if kind not in ("wall", "pocket", "helix"):
        raise ValueError("kind must be wall, pocket or helix")
    if type(tol_mm) not in (float, int) or not math.isfinite(tol_mm) or tol_mm < 0:
        raise ValueError("tol_mm must be finite and nonnegative")
    if declared is not None and not isinstance(declared, dict):
        raise ValueError("declared must be a dictionary")
    result = {
        "kind": kind,
        "basis": "B-rep",
        "declared": dict(declared or {}),
        "measured": {},
        "checks": {},
    }
    try:
        if len(shape.solids()) != 1 or not shape.is_valid:
            raise ValueError("expected one valid solid")
        local = frame.to_local_coords(shape)
        result["measured"] = _helix(local) if kind == "helix" else _linear(local, kind, point)
        result["status"] = "measured"
    except (ValueError, RuntimeError) as exc:
        result.update(status="unverified", reason=str(exc))
    for key, expected in result["declared"].items():
        actual = result["measured"].get(key)
        if actual is None:
            verdict = "unverified"
        else:
            if key.endswith("_mm"):
                matches = type(expected) in (int, float) and abs(actual - expected) <= tol_mm
            else:
                matches = type(actual) is type(expected) and actual == expected
            verdict = "pass" if matches else "mismatch"
        result["checks"][key] = verdict
    return result
