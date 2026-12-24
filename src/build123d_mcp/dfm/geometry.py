"""Geometry analysis helpers for the DFM engine, on top of build123d shapes and OCP.

Every helper takes a build123d shape and returns plain Python figures (floats, tuples, dicts), so the process
modules carry no OCP code of their own. Wall thickness comes from ``augura`` (a build123d shape's thickness
field); faces, edges, curvature and normals come from OCP's B-rep analysis (``BRepAdaptor_Surface``,
``GeomLProp_SLProps``, ``TopExp``), all from modules the project's security allowlist permits.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

import augura
from build123d import Face
from build123d_mcp._ocp_compat import IndexedDataMapOfShapeListOfShape, to_face
from build123d_mcp.occt.BRepAdaptor import BRepAdaptor_Surface
from build123d_mcp.occt.GeomAbs import GeomAbs_SurfaceType
from build123d_mcp.occt.TopAbs import TopAbs_EDGE, TopAbs_FACE
from build123d_mcp.occt.TopExp import TopExp

__all__ = [
    "bbox_size",
    "bends",
    "cylindrical_faces",
    "diagonal",
    "draft_faces",
    "holes",
    "internal_corners",
    "is_measurable",
    "knife_edges",
    "min_wall",
    "nominal_wall",
    "projected_area",
    "pull_vector",
    "sheet_thickness",
    "wall_at",
]

_AXIS = {"x": (1.0, 0.0, 0.0), "y": (0.0, 1.0, 0.0), "z": (0.0, 0.0, 1.0)}


def _xyz(p: Any) -> tuple[float, float, float]:
    """A point or direction as ``(x, y, z)``: a build123d Vector (attributes) or an OCP gp_Pnt/gp_Dir (methods)."""
    return (
        p.X() if callable(p.X) else p.X,
        p.Y() if callable(p.Y) else p.Y,
        p.Z() if callable(p.Z) else p.Z,
    )


def _sub(a: Sequence[float], b: Sequence[float]) -> tuple[float, float, float]:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _dot(a: Sequence[float], b: Sequence[float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _norm(a: Sequence[float]) -> float:
    return math.sqrt(_dot(a, a))


def _angle_deg(a: Sequence[float], b: Sequence[float]) -> float:
    na, nb = _norm(a), _norm(b)
    if na == 0.0 or nb == 0.0:
        return 0.0
    return math.degrees(math.acos(max(-1.0, min(1.0, _dot(a, b) / (na * nb)))))


def pull_vector(spec: Any) -> tuple[float, float, float]:
    """``"z"``, ``"-y"``, ``"+x"`` or ``"1,0,0"``: the unit pull direction a molding check measures along."""
    if spec is None:
        return _AXIS["z"]
    text = str(spec).strip().lower()
    bare = text[1:] if text[:1] in "+-" else text
    if bare in _AXIS:
        sign = -1.0 if text.startswith("-") else 1.0
        return tuple(sign * value for value in _AXIS[bare])  # type: ignore[return-value]
    try:
        parts = [float(value) for value in text.split(",")]
    except ValueError:
        parts = []
    if len(parts) == 3 and _norm(parts) > 0.0:
        length = _norm(parts)
        return (parts[0] / length, parts[1] / length, parts[2] / length)
    raise ValueError(
        f"pull is an axis (x, y, z, -z) or three comma-separated components, not {spec!r}"
    )


def is_measurable(shape: Any) -> bool:
    """A shape with faces and a positive volume, safe to measure."""
    if shape is None:
        return False
    try:
        return len(shape.faces()) > 0 and float(shape.volume) > 0.0
    except Exception:
        return False


def bbox_size(shape: Any) -> tuple[float, float, float]:
    """The bounding box's three side lengths in mm."""
    box = shape.bounding_box()
    return (float(box.size.X), float(box.size.Y), float(box.size.Z))


def diagonal(shape: Any) -> float:
    """The bounding box's diagonal in mm."""
    return math.sqrt(sum(side * side for side in bbox_size(shape)))


def min_wall(shape: Any) -> float | None:
    """The shape's thinnest wall in mm (``augura``), or None."""
    try:
        value = augura.min_wall_thickness(shape)
    except Exception:
        return None
    return None if value is None else float(value)


def wall_at(shape: Any, point: Sequence[float], direction: Sequence[float]) -> float | None:
    """The wall thickness at ``point`` along ``direction`` in mm (``augura``), or None."""
    try:
        value = augura.wall_thickness_at(shape, tuple(point), tuple(direction))
    except Exception:
        return None
    return float(value) if value is not None else None


def _span_depth(face: Any, axis: Sequence[float]) -> float:
    """The face's extent along ``axis`` in mm."""
    box = face.bounding_box()
    size = (float(box.size.X), float(box.size.Y), float(box.size.Z))
    return abs(axis[0]) * size[0] + abs(axis[1]) * size[1] + abs(axis[2]) * size[2]


def cylindrical_faces(shape: Any) -> list[dict[str, Any]]:
    """Every cylindrical face: its radius, axis, a point on its axis, whether it bounds a hole (internal) or a
    boss (external), its area, its extent along its axis and its angular span (a full bore spans 360, a bend or
    a fillet less)."""
    found: list[dict[str, Any]] = []
    for index, face in enumerate(shape.faces()):
        adaptor = BRepAdaptor_Surface(to_face(face.wrapped))
        if adaptor.GetType() != GeomAbs_SurfaceType.GeomAbs_Cylinder:
            continue
        cylinder = adaptor.Cylinder()
        radius = float(cylinder.Radius())
        location = _xyz(cylinder.Location())
        axis = _xyz(cylinder.Axis().Direction())
        centre = _xyz(face.center())
        normal = _xyz(face.normal_at())
        internal = _dot(normal, _sub(centre, location)) < 0.0
        depth = _span_depth(face, axis)
        span = (
            math.degrees(float(face.area) / (radius * depth))
            if radius > 0.0 and depth > 0.0
            else 360.0
        )
        found.append(
            {
                "index": index,
                "radius_mm": radius,
                "diameter_mm": 2.0 * radius,
                "axis": axis,
                "axis_location": location,
                "center": centre,
                "internal": internal,
                "area_mm2": float(face.area),
                "depth_mm": depth,
                "span_deg": span,
            }
        )
    return found


def holes(shape: Any) -> list[dict[str, Any]]:
    """The part's holes: internal cylindrical faces, each with its diameter, depth and least depth-to-diameter."""
    found = []
    for index, cyl in enumerate(cylindrical_faces(shape)):
        if cyl["internal"]:
            ratio = cyl["depth_mm"] / cyl["diameter_mm"] if cyl["diameter_mm"] > 0.0 else None
            found.append(
                {
                    "index": index,
                    "diameter_mm": cyl["diameter_mm"],
                    "depth_mm": cyl["depth_mm"],
                    "depth_to_diameter": ratio,
                    "axis": cyl["axis"],
                    "xyz": list(cyl["center"]),
                }
            )
    return found


def _edges(shape: Any) -> list[Any]:
    return list(shape.edges())


def _edge_faces(shape: Any) -> IndexedDataMapOfShapeListOfShape:
    mapping = IndexedDataMapOfShapeListOfShape()
    TopExp.MapShapesAndAncestors_s(shape.wrapped, TopAbs_EDGE, TopAbs_FACE, mapping)
    return mapping


def _adjacent(edge: Any, mapping: IndexedDataMapOfShapeListOfShape) -> list[Any] | None:
    if not mapping.Contains(edge.wrapped):
        return None
    faces = [Face(shape) for shape in mapping.FindFromKey(edge.wrapped)]
    return faces if len(faces) == 2 else None


def _is_concave(f1: Any, f2: Any, point: Sequence[float]) -> bool:
    """Whether the edge between ``f1`` and ``f2`` at ``point`` is concave: both faces' centres lie inside the
    other's half-space (a projected-face test, calibrated on a box and an L-shape)."""
    n1, n2 = _xyz(f1.normal_at()), _xyz(f2.normal_at())
    c1, c2 = _xyz(f1.center()), _xyz(f2.center())
    return _dot(n1, _sub(c2, point)) > 0.0 and _dot(n2, _sub(c1, point)) > 0.0


def internal_corners(shape: Any) -> list[dict[str, Any]]:
    """Concave features: sharp internal corners (between two planar faces, radius 0) and internal fillets
    (concave cylindrical faces narrower than a bore)."""
    found: list[dict[str, Any]] = []
    mapping = _edge_faces(shape)
    for edge in _edges(shape):
        faces = _adjacent(edge, mapping)
        if faces is None:
            continue
        f1, f2 = faces
        point = _xyz(edge.center())
        if not (_is_concave(f1, f2, point)):
            continue
        if not (f1.is_planar and f2.is_planar):
            continue
        found.append({"radius_mm": 0.0, "sharp": True, "xyz": list(point), "dihedral_deg": 90.0})
    for cyl in cylindrical_faces(shape):
        if not cyl["internal"] or cyl["depth_mm"] <= 0.0:
            continue
        # angular span: a full bore is a hole (its rim is not an internal corner); a narrow arc is a fillet
        span_deg = (
            math.degrees(cyl["area_mm2"] / (cyl["radius_mm"] * cyl["depth_mm"]))
            if cyl["radius_mm"] > 0
            else 360.0
        )
        if span_deg < 180.0:
            found.append(
                {
                    "radius_mm": cyl["radius_mm"],
                    "sharp": False,
                    "xyz": list(cyl["center"]),
                    "dihedral_deg": None,
                }
            )
    return found


def knife_edges(shape: Any, knife_deg: float = 45.0) -> list[dict[str, Any]]:
    """Convex edges whose material angle (the interior dihedral) is under ``knife_deg``: the material thins to
    nothing there."""
    found: list[dict[str, Any]] = []
    mapping = _edge_faces(shape)
    for edge in _edges(shape):
        faces = _adjacent(edge, mapping)
        if faces is None:
            continue
        f1, f2 = faces
        point = _xyz(edge.center())
        if _is_concave(f1, f2, point):
            continue
        angle = 180.0 - _angle_deg(_xyz(f1.normal_at()), _xyz(f2.normal_at()))
        if angle < knife_deg:
            found.append({"angle_deg": angle, "xyz": list(point), "length_mm": float(edge.length)})
    return found


def nominal_wall(shape: Any) -> float | None:
    """A nominal wall thickness in mm: the shape's thinnest wall, None where it cannot be measured."""
    return min_wall(shape)


def sheet_thickness(shape: Any) -> dict[str, Any]:
    """A sheet part's thickness: the gauge (its thinnest wall, ``augura``) and the spread of the walls measured
    at the sheet faces' centres across the material (the faces square to the part's thinnest side, so a face
    that would read the part's length is not one). A spread over the gauge means the part is not one thickness
    throughout -- a boss, a pocket, a second layer."""
    size = bbox_size(shape)
    thin = min(range(3), key=lambda index: size[index])
    samples: list[dict[str, Any]] = []
    for face in shape.faces():
        if not face.is_planar:
            continue
        normal = _xyz(face.normal_at())
        if (
            abs(normal[thin]) < 0.9
        ):  # not a sheet face: a wall of the part's outline reads its length, not its gauge
            continue
        centre = _xyz(face.center())
        thickness = wall_at(shape, centre, (-normal[0], -normal[1], -normal[2]))
        if thickness is not None and thickness > 0.0:
            samples.append({"xyz": list(centre), "thickness_mm": thickness})
    values = [sample["thickness_mm"] for sample in samples]
    gauge = min_wall(shape)
    if gauge is None and values:
        gauge = min(values)
    most = max(values) if values else gauge
    return {
        "gauge_mm": gauge,
        "min_mm": min(values) if values else gauge,
        "max_mm": most,
        "spread_mm": (most - gauge) if (most is not None and gauge is not None) else None,
        "samples": samples,
    }


def bends(shape: Any, thickness: float | None = None) -> list[dict[str, Any]]:
    """The bends: pairs of partial cylindrical faces (a span under half a turn) about one axis, a thickness
    apart -- an inside radius and an outside radius of one bend. A full bore (a tube's two cylinders) is not
    one. With ``thickness``, only pairs whose gap is that thickness (a tolerance about it); without, any thin
    shell about one axis."""
    partial = [cyl for cyl in cylindrical_faces(shape) if cyl["span_deg"] < 200.0]
    found: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for i in range(len(partial)):
        for j in range(i + 1, len(partial)):
            a, b = partial[i], partial[j]
            if abs(_dot(a["axis"], b["axis"])) < 1.0 - 1e-6:
                continue
            offset = _sub(b["axis_location"], a["axis_location"])
            along = _dot(offset, a["axis"])
            perp = _sub(offset, tuple(along * value for value in a["axis"]))
            if _norm(perp) > 1e-4:
                continue
            inside, outside = sorted((a["radius_mm"], b["radius_mm"]))
            gap = outside - inside
            if gap <= 0.0 or gap > 0.5 * outside:
                continue
            if thickness is not None and abs(gap - thickness) > max(0.05, 0.15 * thickness):
                continue
            key = (
                round(inside, 3),
                round(outside, 3),
                tuple(round(value, 3) for value in a["axis"]),
            )
            if key in seen:
                continue
            seen.add(key)
            found.append(
                {
                    "inside_radius_mm": inside,
                    "outside_radius_mm": outside,
                    "thickness_mm": gap,
                    "axis": a["axis"],
                    "center": list(a["axis_location"]),
                }
            )
    return found


def projected_area(shape: Any, pull: Sequence[float]) -> float | None:
    """The area the part projects along ``pull`` in mm2, estimated as its volume over the bounding box's
    extent along the pull (a mean cross-section), or None."""
    size = bbox_size(shape)
    depth = abs(pull[0]) * size[0] + abs(pull[1]) * size[1] + abs(pull[2]) * size[2]
    if depth <= 0.0:
        return None
    try:
        volume = float(shape.volume)
    except Exception:
        return None
    return volume / depth if volume > 0.0 else None


def draft_faces(shape: Any, pull: Sequence[float]) -> list[dict[str, Any]]:
    """Every planar face's draft along ``pull``: the angle it makes with the pull direction (0 for a wall
    parallel to it), its depth along the pull and its extent across it."""
    found: list[dict[str, Any]] = []
    across = (1 - abs(pull[0]), 1 - abs(pull[1]), 1 - abs(pull[2]))
    for index, face in enumerate(shape.faces()):
        if not face.is_planar:
            continue
        normal = _xyz(face.normal_at())
        from_pull = 90.0 - _angle_deg(
            normal, pull
        )  # 0 for a wall (normal across the pull), 90 square to it
        box = face.bounding_box()
        size = (float(box.size.X), float(box.size.Y), float(box.size.Z))
        depth = abs(pull[0]) * size[0] + abs(pull[1]) * size[1] + abs(pull[2]) * size[2]
        width = abs(across[0]) * size[0] + abs(across[1]) * size[1] + abs(across[2]) * size[2]
        found.append(
            {
                "index": index,
                "draft_deg": abs(90.0 - _angle_deg(normal, pull)),
                "from_pull_deg": from_pull,
                "depth_mm": depth,
                "width_mm": width,
                "area_mm2": float(face.area),
                "xyz": list(_xyz(face.center())),
            }
        )
    return found
