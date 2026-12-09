"""Sample a star-shaped spur rim on an interior section, not the hub vertices."""

import bisect
import math
from statistics import median

from build123d import GeomType, Plane

from .drawing_features import _section


def inspect_sector(
    shape,
    z,
    teeth,
    phase,
    root,
    tip,
    *,
    frame=Plane.XY,
    tol_mm=0.1,
    expected_count=None,
    expected_ends=None,
    tol_deg=0.1,
):
    """Repeated-profile check at declared pitch stations; not an involute/mesh certification."""
    if (
        type(teeth) is not int
        or not 6 <= teeth <= 500
        or not all(map(math.isfinite, (phase, root, tip, tol_mm)))
        or not 0 < root < tip
        or not 0 < tol_mm < (tip - root) / 5
    ):
        raise ValueError("invalid pitch stations, radii or profile tolerance")
    if expected_count is not None and (
        type(expected_count) is not int or not 0 <= expected_count <= teeth
    ):
        raise ValueError("expected_count must be an integer between zero and teeth")
    if expected_ends is not None and (
        len(expected_ends) != 2
        or not all(map(math.isfinite, expected_ends))
        or not math.isfinite(tol_deg)
        or tol_deg < 0
    ):
        raise ValueError("expected two end phases and a nonnegative angular tolerance")
    faces = _section(frame.to_local_coords(shape), z)
    if len(faces) != 1:
        return {"status": "unverified", "reason": "need one connected section face"}
    points = []
    for e in faces[0].outer_wire().order_edges():
        if e.geom_type == GeomType.LINE:
            n = 1
        elif e.geom_type == GeomType.CIRCLE:
            n = max(1, math.ceil(e.length / math.sqrt(e.radius * tol_mm)))
        else:
            return {"status": "unverified", "reason": "unsupported rim edge"}
        if len(points) + n > 30000:
            return {"status": "unverified", "reason": "rim sample budget"}
        # order_edges may return a reversed topological orientation.
        samples = [e @ (i / n) for i in range(n + 1)]
        if points and (points[-1] - samples[-1]).length < (points[-1] - samples[0]).length:
            samples.reverse()
        if points and (points[-1] - samples[0]).length > 1e-5:
            return {"status": "unverified", "reason": "disconnected rim traversal"}
        points.extend(samples[1:] if points else samples)
    polar = [(math.atan2(p.Y, p.X) % math.tau, math.hypot(p.X, p.Y)) for p in points[:-1]]
    deltas = [math.remainder(b[0] - a[0], math.tau) for a, b in zip(polar, polar[1:] + polar[:1])]
    if min(deltas) < -1e-8 and max(deltas) > 1e-8 or abs(abs(sum(deltas)) - math.tau) > 1e-6:
        return {"status": "unverified", "reason": "rim must be star-shaped about the datum"}
    polar.sort()
    angles = [a for a, _ in polar]

    def radius(angle):
        angle %= math.tau
        i = bisect.bisect_right(angles, angle)
        a, r = polar[i - 1]
        b, s = polar[i % len(polar)]
        span = (b - a) % math.tau
        # Ray/chord intersection in polar coordinates.
        return (
            r
            * s
            * math.sin(span)
            / (s * math.sin((b - angle) % math.tau) + r * math.sin((angle - a) % math.tau))
        )

    pitch = math.tau / teeth
    offsets = range(-32, 33)
    profiles = [
        [radius(math.radians(phase) + (k + i / 64) * pitch) for i in offsets] for k in range(teeth)
    ]
    candidates = [
        p
        for p in profiles
        if abs(p[32] - tip) <= tol_mm
        and max(p[0], p[-1]) <= root + tol_mm
        and max(abs(a - b) for a, b in zip(p, p[::-1])) <= tol_mm
    ]
    if len(candidates) < 3:
        return {"status": "unverified", "reason": "no repeated symmetric full-height reference"}
    reference = [median(v) for v in zip(*candidates)]
    complete, partial, lands = [], [], []
    for k, p in enumerate(profiles):
        if max(abs(a - b) for a, b in zip(p, reference)) <= tol_mm:
            complete.append(k)
        elif max(p) - min(p) <= tol_mm and max(p) < tip - tol_mm:
            lands.append(k)
        else:
            partial.append(k)
    # Phase from actual tip vertices, not the commanded station centre.
    crests = {}
    for a, r in polar:
        station = (a - math.radians(phase)) / pitch
        k = round(station)
        if abs(r - tip) <= tol_mm:
            crests.setdefault(k % teeth, []).append(station - k)
    centers = {
        k: (phase + (k + (min(crests[k]) + max(crests[k])) / 2) * 360 / teeth) % 360
        for k in complete
        if k in crests
    }
    ends = [
        centers[k]
        for k in complete
        if k in centers and ((k - 1) % teeth not in centers or (k + 1) % teeth not in centers)
    ]
    mismatched = bool(partial) or expected_count is not None and len(complete) != expected_count
    if expected_ends is not None:
        mismatched |= len(ends) != 2 or not any(
            all(abs(math.remainder(v - u, 360)) <= tol_deg for v, u in zip(pair, expected_ends))
            for pair in (ends, ends[::-1])
        )
    verified = expected_count is not None or expected_ends is not None
    return {
        "status": "mismatch" if mismatched else "pass" if verified else "measured",
        "complete": len(complete),
        "expected_count": expected_count,
        "expected_ends": expected_ends,
        "partial_stations": partial,
        "land_stations": lands,
        "end_centers_deg": ends,
        "samples_per_pitch": 64,
    }
