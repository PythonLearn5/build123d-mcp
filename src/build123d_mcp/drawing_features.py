"""Drawing-based local features. All coordinates in a recipe are local millimetres."""

import math

from build123d import Edge, Face, GeomType, Plane, Solid, Vector, Wire

EPS = 1e-6  # Construction tolerance, not a drawing tolerance.


def _xy(p):
    if len(p) != 2 or not all(type(v) in (int, float) and math.isfinite(v) for v in p):
        raise ValueError("expected finite XY coordinates")
    return Vector(*p, 0)


def _evidence(row):
    if not all(row.get(k) for k in ("view", "datum", "target")):
        raise ValueError("unverified: missing view, datum or target")
    if row.get("source") not in ("drawing", "derived", "fixture"):
        raise ValueError(f"unverified: unresolved constraint on {row['target']}")


def drawing_pocket(segments, termination, *, frame=Plane.XY):
    """Single ordered loop of line/three-point arc constraints, positive local Z."""
    if not 2 <= len(segments) <= 128:
        raise ValueError("expected 2..128 ordered segments")
    edges = []
    for row in segments:
        _evidence(row)
        points = [_xy(p) for p in row["points"]]
        if row["kind"] == "line" and len(points) == 2:
            edge = Edge.make_line(*points)
        elif row["kind"] == "arc" and len(points) == 3:
            edge = Edge.make_three_point_arc(*points)
        else:
            raise ValueError("line needs two points, directed arc needs start, via, end")
        edges.append(edge)
    if any(((e @ 1) - (n @ 0)).length > EPS for e, n in zip(edges, edges[1:] + edges[:1])):
        raise ValueError("open or unordered contour")
    face = Face(Wire(edges))
    if not face.is_valid or face.area < EPS**2:
        raise ValueError("self-intersecting or degenerate contour")
    for row in segments:
        if "end_fillet" not in row:
            continue
        radius = row["end_fillet"]
        if not math.isfinite(radius) or radius <= EPS:
            raise ValueError("invalid end fillet")
        corner = _xy(row["points"][-1])
        vertices = [v for v in face.vertices() if (v.center() - corner).length < EPS]
        if len(vertices) != 1:
            raise ValueError("unverified: no unique untrimmed corner")
        try:
            face = face.fillet_2d(radius, vertices)
        except (RuntimeError, ValueError) as exc:
            raise ValueError("fillet exceeds adjacent boundaries") from exc
        if not face.is_valid or not any(
            e.geom_type == GeomType.CIRCLE and abs(e.radius - radius) < EPS for e in face.edges()
        ):
            raise ValueError("fillet did not produce the required arc")
    return _terminated_tool(face, termination, frame)


def _terminated_tool(face, termination, frame):
    _evidence(termination)
    if termination["mode"] == "blind":
        depth = termination["depth"]
    elif termination["mode"] in ("to_face", "through_web"):
        end = frame.to_local_coords(termination["face"])
        start = frame.to_local_coords(termination["start_face"])
        for surface in (start, end):
            if surface.geom_type != GeomType.PLANE or abs(surface.normal_at().Z) < 1 - 1e-9:
                raise ValueError("expected parallel planar support and terminal faces")
            flat = surface.translate((0, 0, -surface.center().Z))
            if face.cut(flat).area > EPS * max(1, face.outer_wire().length):
                raise ValueError("profile not covered by the named face")
        if abs(start.center().Z) > EPS:
            raise ValueError("frame origin is not on the support face")
        depth = end.center().Z
    else:
        raise ValueError("unverified: missing termination")
    if not math.isfinite(depth) or depth <= EPS:
        raise ValueError("end must be ahead of the start plane")
    return frame * Solid.extrude(face, (0, 0, depth))


def drawing_holes(holes, *, frame=Plane.XY):
    """Create independent named tools, never interpolate or array missing coordinates."""
    if not 1 <= len(holes) <= 128:
        raise ValueError("expected 1..128 named holes")
    tools = {}
    for row in holes:
        _evidence(row)
        name = row["target"]
        if name in tools or not math.isfinite(row["diameter"]) or row["diameter"] <= EPS:
            raise ValueError("duplicate hole ID or invalid diameter")
        face = Face(Wire.make_circle(row["diameter"] / 2)).translate(_xy(row["xy"]))
        tools[name] = _terminated_tool(face, row["termination"], row.get("frame", frame))
    return tools


def _section(shape, z):
    if not math.isfinite(z):
        raise ValueError("invalid section height")
    # STEP readers often return a Compound containing a single located solid.
    solids = shape.solids()
    if len(solids) != 1:
        return []
    section = solids[0].intersect(Plane.XY.offset(z))
    return [] if section is None else section.faces()


def _check(value, target, tol, source):
    if not math.isfinite(target) or not math.isfinite(tol) or tol < 0 or not source:
        raise ValueError("expected finite target, tolerance and tolerance source")
    delta = value - target
    return {
        "measured": value,
        "target": target,
        "delta": delta,
        "tolerance": tol,
        "source": source,
        "status": "pass" if abs(delta) <= tol else "mismatch",
    }


def inspect_window(shape, z, inside, checks, *, frame=Plane.XY):
    """Measure an internal loop selected by an interior XY witness on a B-rep section."""
    local = frame.to_local_coords(shape)
    query = _xy(inside) + Vector(0, 0, z)
    loops = [w for f in _section(local, z) for w in f.inner_wires() if Face(w).is_inside(query)]
    if len(loops) != 1:
        return {"status": "unverified", "reason": "no unique inner loop at witness"}
    edges = list(loops[0].edges())
    rows, results = [], []
    for e in edges:
        if e.geom_type not in (GeomType.LINE, GeomType.CIRCLE):
            return {"status": "unverified", "reason": "non line/arc profile"}
        pts = [tuple(e @ t)[:2] for t in (0, 0.5, 1)]
        rows.append(
            {
                "kind": "arc" if e.geom_type == GeomType.CIRCLE else "line",
                "points": pts,
                "radius": e.radius if e.geom_type == GeomType.CIRCLE else None,
            }
        )
    for spec in checks:
        point = _xy(spec["at"]) + Vector(0, 0, z)
        ranked = sorted(edges, key=lambda e: e.distance_to(point))
        e = ranked[0]
        kind = spec["metric"]
        if kind in ("tangent_deg", "join_error"):
            # Find the actual join nearest the independent nominal tangent point.
            joins = [(e @ t, e, t) for e in edges for t in (0, 1)]
            p, first, t = min(joins, key=lambda j: (j[0] - point).length)
            mates = [(other, u) for q, other, u in joins if other != first and (q - p).length < EPS]
            if len(mates) != 1:
                return {"status": "unverified", "reason": "ambiguous tangent join"}
            other, u = mates[0]
            dot = first.tangent_at(t).dot(other.tangent_at(u)) * (1 if t != u else -1)
            value = (
                (p - point).length
                if kind == "join_error"
                else math.degrees(math.acos(max(-1, min(1, dot))))
            )
        elif kind == "position_error":
            value = e.distance_to(point)
        elif kind == "radius" and e.geom_type == GeomType.CIRCLE:
            value = e.radius
        elif (
            kind == "horizontal_y" and e.geom_type == GeomType.LINE and abs(e.tangent_at().Y) < EPS
        ):
            value = (e @ 0.5).Y
        elif kind == "depth":
            sides = [f for f in local.faces() if f.distance_to(e @ 0.5) < EPS]
            if len(sides) != 1 or sides[0].geom_type not in (GeomType.PLANE, GeomType.CYLINDER):
                return {"status": "unverified", "reason": "ambiguous prismatic wall"}
            bbox = sides[0].bounding_box()
            if abs(sides[0].normal_at(e @ 0.5).Z) > EPS or any(
                min(abs(v.center().Z - bbox.min.Z), abs(v.center().Z - bbox.max.Z)) > EPS
                for v in sides[0].vertices()
            ):
                return {"status": "unverified", "reason": "not a constant-depth vertical wall"}
            value = bbox.size.Z
        else:
            return {"status": "unverified", "reason": f"unsupported or missing {kind} boundary"}
        results.append(
            dict(metric=kind, **_check(value, spec["target"], spec["tol"], spec["source"]))
        )
    return {
        "status": (
            "mismatch"
            if any(r["status"] != "pass" for r in results)
            else "pass"
            if results
            else "measured"
        ),
        "segments": rows,
        "checks": results,
    }


def inspect_regions(shape, regions, *, tol_mm3=1e-5):
    """Check the entire volume of independent material/clearance gauges."""
    if not math.isfinite(tol_mm3) or tol_mm3 < 0 or not regions:
        raise ValueError("expected regions and a nonnegative volume tolerance")
    checks = []
    for name, mode, gauge in regions:
        if mode not in ("material", "clear") or gauge.volume <= tol_mm3:
            raise ValueError("expected material/clear and a positive volume gauge")
        common = shape.intersect(gauge)
        occupied = 0 if common is None else sum(s.volume for s in common.solids())
        checks.append(
            dict(
                name=name,
                **_check(occupied, gauge.volume if mode == "material" else 0, tol_mm3, "gauge mm3"),
            )
        )
    return {
        "status": "pass" if all(r["status"] == "pass" for r in checks) else "mismatch",
        "checks": checks,
    }


def inspect_hole_table(shape, z, holes, *, frame=Plane.XY, tol_mm=0.01):
    """One-to-one comparison to all complete circular openings at a named section."""
    if not holes or not math.isfinite(tol_mm) or tol_mm < 0:
        raise ValueError("expected a nonempty reference table and nonnegative tolerance")
    faces = _section(frame.to_local_coords(shape), z)
    if not faces:
        return {"status": "unverified", "reason": "no solid section at requested height"}
    measured = []
    for f in faces:
        for w in f.inner_wires():
            e = w.edges()[0]
            if e.geom_type != GeomType.CIRCLE:
                continue
            center = e.arc_center
            if (
                all(
                    a.geom_type == GeomType.CIRCLE
                    and (a.arc_center - center).length < EPS
                    and abs(a.radius - e.radius) < EPS
                    for a in w.edges()
                )
                and abs(w.length - 2 * math.pi * e.radius) < EPS
            ):
                measured.append((center.X, center.Y, 2 * e.radius))
    remaining = list(measured)
    checks = []
    for row in holes:
        _evidence(row)
        xy = _xy(row["xy"])
        candidates = [h for h in remaining if math.hypot(h[0] - xy.X, h[1] - xy.Y) <= tol_mm]
        if len(candidates) == 1:
            h = candidates[0]
            remaining.remove(h)
            checks.append(
                dict(
                    name=row["target"],
                    xy=h[:2],
                    **_check(h[2], row["diameter"], tol_mm, row["source"]),
                )
            )
        else:
            checks.append({"name": row["target"], "status": "mismatch", "candidates": candidates})
    return {
        "status": "mismatch" if remaining or any(c["status"] != "pass" for c in checks) else "pass",
        "checks": checks,
        "unexpected": remaining,
    }
