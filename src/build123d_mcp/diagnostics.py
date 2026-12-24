"""Exact geometry diagnostics for build123d shapes.

These are the small, exact queries a Python *check* needs — is this solid
sound, where are its topology faults, does it self-intersect, how much do two
bodies overlap, how close are they — computed on the B-rep itself rather than
inferred from whether the modelling code happened to run. They are ported from
text-to-cad (MIT, https://github.com/earthtojake/text-to-cad)'s
``build123d/_geometry.py``, stripped of its package coupling so they operate on
a plain build123d ``Shape``.

Nothing here selects assembly parts, assigns tolerances, repairs inputs or
decides whether a design passes: a kernel failure raises :class:`GeometryError`
rather than returning a misleading zero. The results are the *measurements* a
caller (``check_model`` / ``verify_spec``) turns into a verdict.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    pass

__all__ = [
    "GeometryError",
    "closest_points",
    "diagnose",
    "is_sound",
    "overlap_volume",
    "self_intersections",
    "topology_errors",
]


class GeometryError(RuntimeError):
    """The kernel could not establish the requested geometric result."""


def _wrapped(shape: Any, expected: Any = None) -> Any:
    """The native TopoDS object of a non-empty build123d shape."""
    from build123d import Shape
    from build123d_mcp.occt.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_VERTEX
    from build123d_mcp.occt.TopExp import TopExp_Explorer

    if not isinstance(shape, expected or Shape):
        raise TypeError(f"expected {(expected or Shape).__name__}, got {type(shape).__name__}")
    try:
        wrapped = shape.wrapped
    except AssertionError as exc:  # build123d's empty wrappers have no TopoDS object
        raise ValueError("geometry must be nonempty") from exc
    if (
        wrapped is None
        or wrapped.IsNull()
        or not any(
            TopExp_Explorer(wrapped, kind).More()
            for kind in (TopAbs_FACE, TopAbs_EDGE, TopAbs_VERTEX)
        )
    ):
        raise ValueError("geometry must be nonempty")
    return wrapped


def _copy(shape: Any) -> Any:
    from build123d_mcp.occt.BRepBuilderAPI import BRepBuilderAPI_Copy

    copier = BRepBuilderAPI_Copy(shape, True, False)
    if not copier.IsDone() or copier.Shape().IsNull():
        raise GeometryError("could not copy geometry")
    return copier.Shape()


def _cast(shape: Any) -> Any:
    from build123d import Compound

    return Compound.cast(shape)


def _items(collection: Any) -> list:
    """An OCCT list's elements, taking exactly ``Size()`` from its iterator.

    Exhausting the binding's iterator ends in a C++ exception that pybind turns
    into StopIteration; unwinding it is slow when paid once per issue, per
    status list, per sub-shape.
    """
    iterator = iter(collection)
    return [next(iterator) for _ in range(collection.Size())]


def _properties(shape: Any) -> Any:
    from build123d_mcp.occt.BRepGProp import BRepGProp
    from build123d_mcp.occt.GProp import GProp_GProps

    props = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, props, False, False, False)
    if not math.isfinite(props.Mass()):
        raise GeometryError("volume integration returned a nonfinite result")
    return props


def _point_of(entity: Any) -> tuple[float, float, float] | None:
    """A representative 3D point for an entity (its center), or None."""
    try:
        center = _cast(entity).center()
        return (round(float(center.X), 4), round(float(center.Y), 4), round(float(center.Z), 4))
    except Exception:
        return None


# --------------------------------------------------------------------------- #
# Soundness / topology
# --------------------------------------------------------------------------- #


def is_sound(shape: Any) -> bool:
    """The boolean kernel's argument check passes the shape.

    ``BRepAlgoAPI_Check`` verifies BRepCheck-validity, absence of
    self-intersections and of too-small edges, and an argument type a boolean
    accepts — what a fuse or cut demands of an operand. This is expensive. A
    null or empty shape is *not* sound (the kernel rejects it as an argument
    type), a verdict rather than an error. Closure, solid count and signed
    volume are separate questions; the faulty entities are
    :func:`self_intersections`'s.
    """
    from build123d import Shape
    from build123d_mcp.occt.BOPAlgo import BOPAlgo_CheckStatus
    from build123d_mcp.occt.BRepAlgoAPI import BRepAlgoAPI_Check

    if not isinstance(shape, Shape):
        raise TypeError(f"expected Shape, got {type(shape).__name__}")
    wrapped = shape.wrapped
    if wrapped is None or wrapped.IsNull():
        return False
    inconclusive = (
        BOPAlgo_CheckStatus.BOPAlgo_CheckUnknown,
        BOPAlgo_CheckStatus.BOPAlgo_OperationAborted,
    )
    try:
        checker = BRepAlgoAPI_Check(wrapped)  # the constructor performs the check
        if checker.HasErrors():
            raise GeometryError("boolean argument checker failed")
        for result in _items(checker.Result()):
            if result.GetCheckStatus() in inconclusive:
                raise GeometryError(
                    f"boolean argument check was inconclusive: {result.GetCheckStatus().name}"
                )
        return bool(checker.IsValid())
    except GeometryError:
        raise
    except Exception as exc:
        raise GeometryError(f"soundness check failed: {exc}") from exc


def _probed_statuses(entity: Any) -> list:
    """Per-type BRepCheck statuses when OCP cannot hand over the status list.

    OCP 8 binds no ``NCollection_List<BRepCheck_Status>``; the per-type checkers
    answer one question each, naming the faults they can. Edges and vertices
    have no such checker — their owning shell/face reports the fault.
    """
    from build123d_mcp.occt.BRepCheck import (
        BRepCheck_Face,
        BRepCheck_NoError,
        BRepCheck_Shell,
        BRepCheck_UnorientableShape,
    )
    from build123d_mcp.occt.TopAbs import TopAbs_FACE, TopAbs_SHELL
    from build123d_mcp.occt.TopoDS import TopoDS

    kind = entity.ShapeType()
    statuses: list = []
    if kind == TopAbs_SHELL:
        checker = BRepCheck_Shell(TopoDS.Shell(entity))
        statuses += [checker.Closed(False), checker.Orientation(False)]
        if checker.IsUnorientable():
            statuses.append(BRepCheck_UnorientableShape)
    elif kind == TopAbs_FACE:
        checker = BRepCheck_Face(TopoDS.Face(entity))
        statuses += [
            checker.IntersectWires(False),
            checker.ClassifyWires(False),
            checker.OrientationOfWires(False),
        ]
        if checker.IsUnorientable():
            statuses.append(BRepCheck_UnorientableShape)
    return [status for status in statuses if status != BRepCheck_NoError]


def topology_errors(shape: Any) -> list[dict]:
    """BRepCheck topology/geometry faults, with affected owned entities.

    Codes are OCCT's ``BRepCheck_*`` status names; ``entities`` are the affected
    sub-shapes. Open shells and reversed solids can have valid topology; closure,
    signed volume and self-intersection are separate questions.
    """
    from build123d_mcp._ocp_compat import IndexedMapOfShape
    from build123d_mcp.occt.BRepCheck import BRepCheck_Analyzer
    from build123d_mcp.occt.TopExp import TopExp

    private = _copy(_wrapped(shape))
    analyzer = BRepCheck_Analyzer(private)
    if analyzer.IsValid():
        return []
    entities = IndexedMapOfShape()
    TopExp.MapShapes_s(private, entities)
    issues: list[dict] = []
    try:
        for i in range(1, entities.Extent() + 1):
            entity = entities.FindKey(i)
            result = analyzer.Result(entity)
            if result is None:
                continue
            seen: set = set()
            for status in _probed_statuses(entity):
                if int(status) not in seen:
                    seen.add(int(status))
                    issues.append({"code": status.name, "entities": [_cast(entity)]})
    except Exception as exc:
        raise GeometryError(f"topology check failed: {exc}") from exc
    if not issues:
        raise GeometryError("topology is invalid but the kernel provided no diagnostic")
    return issues


def self_intersections(shape: Any) -> list[dict]:
    """Explicit boolean self-intersection check in the supplied placement.

    Codes are OCCT's ``BOPAlgo_SelfIntersect``; affected entities are owned
    copies. An inconclusive/failed check raises :class:`GeometryError`.
    """
    from build123d_mcp.occt.BOPAlgo import BOPAlgo_CheckStatus
    from build123d_mcp.occt.BRepAlgoAPI import BRepAlgoAPI_Check

    private = _copy(_wrapped(shape))
    try:
        checker = BRepAlgoAPI_Check(private, False, True)  # constructor performs the check
        if checker.HasErrors():
            raise GeometryError("self-intersection checker failed")
        issues: list[dict] = []
        for result in _items(checker.Result()):
            status = result.GetCheckStatus()
            if status != BOPAlgo_CheckStatus.BOPAlgo_SelfIntersect:
                raise GeometryError(f"self-intersection check was inconclusive: {status.name}")
            entities = _items(result.GetFaultyShapes1()) + _items(result.GetFaultyShapes2())
            issues.append(
                {"code": status.name, "entities": [_cast(s) for s in entities or [private]]}
            )
        if not checker.IsValid() and not issues:
            raise GeometryError("self-intersection check failed without diagnostics")
        return issues
    except GeometryError:
        raise
    except Exception as exc:
        raise GeometryError(f"self-intersection check failed: {exc}") from exc


# --------------------------------------------------------------------------- #
# Pair measurements
# --------------------------------------------------------------------------- #


def _distance_members(shape: Any) -> list:
    """Unpack containers without turning solid interiors into boundaries."""
    from build123d_mcp.occt.TopAbs import TopAbs_COMPOUND, TopAbs_COMPSOLID
    from build123d_mcp.occt.TopoDS import TopoDS_Iterator

    members, pending = [], [shape]
    while pending:
        current = pending.pop()
        if current.ShapeType() in (TopAbs_COMPOUND, TopAbs_COMPSOLID):
            children = TopoDS_Iterator(current, True, True)
            while children.More():
                pending.append(children.Value())
                children.Next()
        else:
            members.append(current)
    return members


def closest_points(a: Any, b: Any) -> dict:
    """Minimum set distance and one minimizing pair, in the input frame.

    Solid interiors count: contact, overlap and containment have distance zero.
    This is not penetration depth. Returns
    ``{"distance", "point_a", "point_b"}``.
    """
    from build123d import Vector
    from build123d_mcp.occt.BRepExtrema import BRepExtrema_DistShapeShape

    def measure(left: Any, right: Any) -> dict:
        query = BRepExtrema_DistShapeShape(left, right)
        if not query.IsDone() or query.NbSolution() < 1:
            raise GeometryError("closest point computation did not complete")
        distance = float(query.Value())
        pa, pb = Vector(query.PointOnShape1(1)), Vector(query.PointOnShape2(1))
        if not all(math.isfinite(v) for v in (distance, *pa, *pb)) or distance < 0:
            raise GeometryError("closest point computation returned an invalid result")
        return {
            "distance": round(distance, 6),
            "point_a": (round(pa.X, 4), round(pa.Y, 4), round(pa.Z, 4)),
            "point_b": (round(pb.X, 4), round(pb.Y, 4), round(pb.Z, 4)),
        }

    left, right = _wrapped(a), _wrapped(b)
    try:
        left_members, right_members = _distance_members(left), _distance_members(right)
        if len(left_members) == len(right_members) == 1:
            return measure(left_members[0], right_members[0])

        from build123d_mcp.occt.Bnd import Bnd_Box
        from build123d_mcp.occt.BRepBndLib import BRepBndLib

        def bounds(shape: Any) -> Any:
            box = Bnd_Box()
            BRepBndLib.Add_s(shape, box, False)
            return box

        right_bounds = [bounds(member) for member in right_members]
        best: dict | None = None
        for member in left_members:
            box = bounds(member)
            candidates = sorted((box.Distance(other), i) for i, other in enumerate(right_bounds))
            for lower_bound, i in candidates:
                if best is not None and lower_bound >= best["distance"]:
                    break
                result = measure(member, right_members[i])
                if best is None or result["distance"] < best["distance"]:
                    best = result
                    if best["distance"] == 0:
                        return best
        if best is None:
            raise GeometryError("closest point computation found no geometry members")
        return best
    except GeometryError:
        raise
    except Exception as exc:
        raise GeometryError(f"closest point computation failed: {exc}") from exc


def _solids(shape: Any) -> list:
    """A Solid's native solid, or a Compound's solids, each with the compound's
    placement; ``TypeError`` for anything else or an empty compound."""
    from build123d import Compound, Solid
    from build123d_mcp.occt.TopAbs import TopAbs_SOLID
    from build123d_mcp.occt.TopExp import TopExp_Explorer

    if isinstance(shape, Solid):
        return [_wrapped(shape, Solid)]
    if not isinstance(shape, Compound):
        raise TypeError(f"expected Solid or Compound, got {type(shape).__name__}")
    explorer, found = TopExp_Explorer(_wrapped(shape, Compound), TopAbs_SOLID), []
    while explorer.More():
        found.append(explorer.Current())
        explorer.Next()
    if not found:
        raise TypeError(f"expected Solid or a Compound of solids, got a {type(shape).__name__}")
    return found


def _overlap(left: Any, right: Any) -> float:
    from build123d_mcp.occt.Bnd import Bnd_Box
    from build123d_mcp.occt.BRepAlgoAPI import BRepAlgoAPI_Common
    from build123d_mcp.occt.BRepBndLib import BRepBndLib
    from build123d_mcp.occt.BRepCheck import BRepCheck_Analyzer

    try:
        if _properties(left).Mass() <= 0 or _properties(right).Mass() <= 0:
            raise ValueError(
                "overlap_volume requires positively oriented solids with positive volume"
            )
        boxes = (Bnd_Box(), Bnd_Box())
        for shape, bounds in zip((left, right), boxes):
            BRepBndLib.Add_s(shape, bounds, False)
        if boxes[0].IsOut(boxes[1]):
            return 0.0
        boolean = BRepAlgoAPI_Common(_copy(left), _copy(right))
        if not boolean.IsDone():
            raise GeometryError("intersection boolean did not complete")
        common = boolean.Shape()
        if common.IsNull() or not BRepCheck_Analyzer(common).IsValid():
            raise GeometryError("intersection boolean returned invalid geometry")
        volume = float(_properties(common).Mass())
        if volume < 0:
            raise GeometryError("intersection boolean returned negative volume")
        return volume
    except ValueError:
        raise
    except GeometryError:
        raise
    except Exception as exc:
        raise GeometryError(f"intersection computation failed: {exc}") from exc


def overlap_volume(a: Any, b: Any) -> float:
    """Intersection volume of two positively oriented solids (or compounds of them).

    A compound is its solids, each placed as the compound places it; the result
    is the sum of every pair's overlap. Contact has zero volume. Inputs are
    never fused or modified; a failed boolean raises, never a zero-volume answer.
    """
    lefts, rights = _solids(a), _solids(b)
    return round(sum(_overlap(left, right) for left in lefts for right in rights), 6)


# --------------------------------------------------------------------------- #
# Combined summary (JSON-safe)
# --------------------------------------------------------------------------- #


def _issue_summary(issues: Iterable[dict]) -> list[dict]:
    """Collapse ``{code, entities}`` issues to JSON-safe counts + locations."""
    by_code: dict[str, dict] = {}
    for issue in issues:
        entry = by_code.setdefault(
            issue["code"], {"code": issue["code"], "count": 0, "locations": []}
        )
        entry["count"] += 1
        for entity in issue.get("entities", ()):
            point = _point_of(entity)
            if point is not None and point not in entry["locations"]:
                entry["locations"].append(point)
    for entry in by_code.values():
        entry["locations"] = entry["locations"][:8]
    return list(by_code.values())


def diagnose(shape: Any) -> dict:
    """A JSON-safe structural diagnosis of ``shape``.

    Returns ``{"brep_valid", "sound", "topology_errors", "self_intersections",
    "boundary_edges"}``. ``sound``/``topology_errors``/``self_intersections`` are
    ``None`` where the kernel could not complete the check (an inconclusive
    result is reported as such, never as a pass).
    """
    from build123d_mcp.occt.BRepCheck import BRepCheck_Analyzer

    result: dict[str, Any] = {
        "brep_valid": None,
        "sound": None,
        "topology_errors": [],
        "self_intersections": [],
        "boundary_edges": 0,
    }
    try:
        result["brep_valid"] = bool(BRepCheck_Analyzer(_wrapped(shape)).IsValid())
    except Exception:
        result["brep_valid"] = False
    try:
        result["sound"] = is_sound(shape)
    except (GeometryError, ValueError, TypeError):
        result["sound"] = None
    if result["brep_valid"] is False:
        try:
            result["topology_errors"] = _issue_summary(topology_errors(shape))
        except (GeometryError, ValueError, TypeError):
            result["topology_errors"] = None
    try:
        result["self_intersections"] = _issue_summary(self_intersections(shape))
    except (GeometryError, ValueError, TypeError):
        result["self_intersections"] = None
    try:
        result["boundary_edges"] = _count_free_edges(shape)
    except Exception:
        result["boundary_edges"] = None
    return result


def _count_free_edges(shape: Any) -> int:
    """Edges incident to exactly one face (open/boundary edges)."""
    from build123d_mcp._ocp_compat import IndexedDataMapOfShapeListOfShape
    from build123d_mcp.occt.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from build123d_mcp.occt.TopExp import TopExp

    mapping: Any = IndexedDataMapOfShapeListOfShape()
    TopExp.MapShapesAndAncestors_s(_wrapped(shape), TopAbs_EDGE, TopAbs_FACE, mapping)
    count = 0
    for i in range(1, mapping.Extent() + 1):
        ancestors = mapping.FindFromIndex(i)
        if ancestors.Extent() == 1:
            count += 1
    return count
