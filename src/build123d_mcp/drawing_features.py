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
    return _terminated_tool(_profile_face(segments), termination, frame)


def wire_from_segments(segments, constraints=(), *, frame=Plane.XY):
    """构造带证据的有序线弧闭环；可声明某段末端须与下一段相切。"""
    return frame * _profile_face(segments, constraints).outer_wire()


def _profile_face(segments, constraints=()):
    if not 2 <= len(segments) <= 128:
        raise ValueError("expected 2..128 ordered segments")
    edges = []
    for i, row in enumerate(segments):
        try:
            _evidence(row)
            points = [_xy(p) for p in row["points"]]
            if row["kind"] == "line" and len(points) == 2:
                edge = Edge.make_line(*points)
            elif row["kind"] == "arc" and len(points) == 3:
                edge = Edge.make_three_point_arc(*points)
            else:
                raise ValueError("line needs two points, directed arc needs start, via, end")
        except (ValueError, RuntimeError, KeyError, TypeError) as exc:
            raise ValueError(f"segment {i}: {exc}") from exc
        edges.append(edge)
    for i, (e, n) in enumerate(zip(edges, edges[1:] + edges[:1])):
        if ((e @ 1) - (n @ 0)).length > EPS:
            raise ValueError(f"segment {i}: open or unordered contour")
    for constraint in constraints:
        i = constraint["after"]
        if constraint["kind"] != "tangent" or type(i) is not int or not 0 <= i < len(edges):
            raise ValueError(f"unsupported constraint: {constraint}")
        if (edges[i].tangent_at(1) - edges[(i + 1) % len(edges)].tangent_at(0)).length > EPS:
            raise ValueError(f"segment {i}: non-tangent join")
    face = Face(Wire(edges))
    if not face.is_valid or face.area < EPS**2:
        raise ValueError("self-intersecting or degenerate contour")
    for i, row in enumerate(segments):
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
            raise ValueError(f"segment {i}: fillet exceeds adjacent boundaries") from exc
        if not face.is_valid or not any(
            e.geom_type == GeomType.CIRCLE and abs(e.radius - radius) < EPS for e in face.edges()
        ):
            raise ValueError("fillet did not produce the required arc")
    return face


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


def section_loops(shape, z, inside=None, region=None, *, frame=Plane.XY, witnesses=None):
    """测量单实体指定截面内环；坐标为 frame 内毫米，region 为包含整环的 XY 矩形。"""
    from build123d_mcp.occt.BRepTools import BRepTools_WireExplorer
    from build123d import Vertex

    if region is not None:
        lo, hi = _xy(region[:2]), _xy(region[2:])
        if lo.X >= hi.X or lo.Y >= hi.Y:
            raise ValueError("region must be [xmin, ymin, xmax, ymax]")
    if witnesses is not None:
        if not witnesses or len(witnesses) > 128 or inside is not None or region is not None:
            raise ValueError("use 1..128 named witnesses instead of inside/region")
        points = {k: _xy(p) + Vector(0, 0, z) for k, p in witnesses.items()}
        selected = {k: [] for k in points}
    witness = None if inside is None else _xy(inside) + Vector(0, 0, z)
    local = frame.to_local_coords(shape)
    if len(local.solids()) != 1:
        if witnesses is not None:
            return {"status": "unverified", "z": z, "features": {
                k: {"status": "unverified", "reason": "expected one solid", "loops": []}
                for k in points}}
        return {"status": "unverified", "reason": "expected one solid", "loops": []}
    loops = []
    for face in _section(local, z):
        for wire in face.clean().inner_wires():
            box = wire.bounding_box()
            if region is not None and (
                box.min.X < lo.X - EPS or box.max.X > hi.X + EPS
                or box.min.Y < lo.Y - EPS or box.max.Y > hi.Y + EPS
            ):
                continue
            disk = Face(wire)
            if witnesses is not None:
                names = [k for k, pt in points.items()
                         if disk.is_inside(pt) and wire.distance_to(pt) > EPS]
                if not names:
                    continue
            if witness is not None and (
                not disk.is_inside(witness) or wire.distance_to(witness) <= EPS
            ):
                continue
            rows = []
            walk = BRepTools_WireExplorer(wire.wrapped)
            while walk.More():
                e = Edge(walk.Current())
                reverse = (Vertex(walk.CurrentVertex()).center() - e @ 0).length > EPS
                a, m, b = [e @ (1 - t if reverse else t) for t in (0, 0.5, 1)]
                row = {"points": [tuple(p)[:2] for p in (a, m, b)]}
                if e.geom_type == GeomType.LINE:
                    row.update(kind="line", direction=tuple((b - a).normalized())[:2])
                elif e.geom_type == GeomType.CIRCLE:
                    c = e.arc_center
                    tangent = e.tangent_at(0.5) * (-1 if reverse else 1)
                    sweep = math.copysign(math.degrees(e.length / e.radius), (m-c).cross(tangent).Z)
                    row.update(kind="arc", center=tuple(c)[:2], radius=e.radius, sweep_deg=sweep)
                else:
                    row.update(kind=e.geom_type.name, reason="unsupported curve")
                rows.append(row)
                walk.Next()
            loops.append({"segments": rows, "area": disk.area, "center": tuple(disk.center())[:2]})
            if witnesses is not None:
                for k in names:
                    selected[k].append((loops[-1], len(names)))
    if witnesses is not None:
        features = {}
        for k, matches in selected.items():
            reason = None
            if len(matches) != 1:
                reason = f"selector matched {len(matches)} loops"
            elif matches[0][1] != 1:
                reason = "multiple witnesses selected the same loop"
            elif any("reason" in s for s in matches[0][0]["segments"]):
                reason = "unsupported boundary"
            features[k] = ({"status": "unverified", "reason": reason, "loops": []}
                           if reason else {"status": "measured", "loops": [matches[0][0]]})
        ok = all(row["status"] == "measured" for row in features.values())
        return {"status": "measured" if ok else "unverified", "z": z, "features": features}
    report = {"status": "measured", "loops": loops, "z": z}
    if (region is not None or witness is not None) and len(loops) != 1:
        report.update(status="unverified", reason=f"selector matched {len(loops)} loops")
    elif any("reason" in s for loop in loops for s in loop["segments"]):
        report.update(status="unverified", reason="unsupported boundary")
    return report


def inspect_window(shape, z, inside, checks, *, frame=Plane.XY):
    """Measure an internal loop selected by an interior XY witness on a B-rep section."""
    local = frame.to_local_coords(shape)
    return _inspect_window_faces(local, _section(local, z), z, inside, checks)


def _inspect_window_faces(local, faces, z, inside, checks):
    query = _xy(inside) + Vector(0, 0, z)
    loops = [w for f in faces for w in f.inner_wires()
             if Face(w).is_inside(query) and w.distance_to(query) > EPS]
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
