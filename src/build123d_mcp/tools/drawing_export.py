"""Opt-in single-part export; evaluate drawing requirements before opening any file."""

import json
import tempfile
from pathlib import Path
from time import perf_counter
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from build123d_mcp.tools._paths import safe_output_path
from build123d_mcp.tools.export import export_file
from build123d_mcp.tools.verify_spec import verify_spec


class _Requirement(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)
    id: str = Field(min_length=1)
    source: str = Field(min_length=1)


class _HoleCount(_Requirement):
    kind: Literal["hole_count"]
    diameter_mm: float = Field(gt=0)
    count: int = Field(ge=0)


class _Window(_Requirement):
    kind: Literal["window"]
    z: float
    inside: list[float] = Field(min_length=2, max_length=2)
    at: list[float] = Field(min_length=2, max_length=2)
    metric: Literal["radius", "horizontal_y", "depth", "position_error", "join_error", "tangent_deg"]
    target: float
    tol: float = Field(ge=0)


class _Pending(_Requirement):
    kind: Literal["unresolved", "not_built"]


_XY = Annotated[list[float], Field(min_length=2, max_length=2)]


class _Sector(_Requirement):
    kind: Literal["sector"]
    z: float
    teeth: int = Field(ge=6, le=500)
    phase: float
    root: float = Field(gt=0)
    tip: float = Field(gt=0)
    tol_mm: float = Field(gt=0)
    expected_count: int = Field(ge=0)
    expected_end_centers_deg: _XY | None = None
    tol_deg: float = Field(default=0, ge=0)


class _Hole(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)
    target: str = Field(min_length=1)
    xy: _XY
    diameter: float = Field(gt=0)


class _HoleTable(_Requirement):
    kind: Literal["hole_table"]
    z: float
    holes: list[_Hole] = Field(min_length=1, max_length=256)
    tol_mm: float = Field(ge=0)


class _Axial(_Requirement):
    kind: Literal["axial_span"]
    xy: _XY
    z_min: float
    z_max: float
    tol_mm: float = Field(ge=0)


def _axial_span(part, check):
    from build123d import Axis, GeomType, Vertex

    if check.z_max <= check.z_min:
        raise ValueError("z_max must exceed z_min")
    axis = Axis((*check.xy, 0), (0, 0, 1))
    faces = part.faces_intersected_by_axis(axis, tol=1e-7)
    if len(faces) != 2 or any(f.geom_type != GeomType.PLANE for f in faces):
        return {"status": "UNVERIFIED", "reason": "need one material interval between two face interiors normal to Z"}
    bottom, top = sorted(faces, key=lambda f: f.center().Z)
    if ((bottom.normal_at() + axis.direction).length > 1e-8
            or (top.normal_at() - axis.direction).length > 1e-8):
        return {"status": "UNVERIFIED", "reason": "probe must cross two horizontal step faces"}
    lo, hi = bottom.center().Z, top.center().Z
    for face, z in ((bottom, lo), (top, hi)):
        witness = Vertex(*check.xy, z)
        if any(edge.distance_to(witness) < 1e-6 for edge in face.edges()):
            return {"status": "UNVERIFIED", "reason": "probe lies on step boundary"}
    ok = max(abs(lo - check.z_min), abs(hi - check.z_max)) <= check.tol_mm
    return {"status": "PASS" if ok else "FAIL", "measured_z": [lo, hi], "thickness_mm": hi - lo}


_CHECKS = TypeAdapter(Annotated[list[Annotated[_HoleCount | _Window | _Pending | _Sector | _HoleTable | _Axial,
                                               Field(discriminator="kind")]],
                                Field(min_length=1, max_length=128)])


def export_drawing(session, filename, object_name, requirements, format="step,stl"):
    """Return the measured release record. Never accept precomputed pass flags."""
    from build123d_mcp.drawing_features import _inspect_window_faces, _section, inspect_hole_table
    from build123d_mcp.sector_evidence import inspect_sector

    record = {"object": object_name, "preflight": "blocked", "released": False, "checks": []}
    start = perf_counter()

    def finish():
        return json.dumps({**record, "elapsed_ms": (perf_counter() - start) * 1000})

    try:
        checks = _CHECKS.validate_python(requirements)
        if len({c.id for c in checks}) != len(checks):
            raise ValueError("duplicate drawing requirement ID")
        if not object_name or object_name == "*" or object_name not in session.objects:
            raise ValueError("expected one explicitly registered final part")
        if not set(format.split(",")) <= {"step", "stl"}:
            raise ValueError("drawing release supports step and/or stl")
        holes = [c for c in checks if isinstance(c, _HoleCount)]
        spec = {"solid": {"count": 1, "valid": True}, "features": [
            {"kind": "hole", "diameter_mm": c.diameter_mm, "count": c.count} for c in holes]}
        shared_start = perf_counter()
        report = json.loads(verify_spec(session, spec=json.dumps(spec), object_name=object_name))
        record["entity_and_hole_count_ms"] = (perf_counter() - shared_start) * 1000
        rows = report["conformance"]
        if len(rows) != 2 + len(holes):
            raise ValueError("incomplete validity or recognition report")
        record["entity"] = rows[:2]
        found = dict(zip((c.id for c in holes), rows[2:], strict=True))
        sections = {}
        part = session.objects[object_name]
        for c in checks:
            row_start = perf_counter()
            if isinstance(c, _HoleCount):
                result = found[c.id]
            elif isinstance(c, _Window):
                if c.z not in sections:
                    sections[c.z] = _section(part, c.z)
                r = _inspect_window_faces(part, sections[c.z], c.z, c.inside,
                                          [c.model_dump(include={"at", "metric", "target", "tol", "source"})])
                result = {"status": {"pass": "PASS", "mismatch": "FAIL"}.get(r["status"], "UNVERIFIED"),
                          "measurements": r.get("checks", []), "reason": r.get("reason")}
            elif isinstance(c, (_Sector, _HoleTable)):
                if isinstance(c, _Sector):
                    r = inspect_sector(part, c.z, c.teeth, c.phase, c.root, c.tip, tol_mm=c.tol_mm,
                                       expected_count=c.expected_count, expected_ends=c.expected_end_centers_deg,
                                       tol_deg=c.tol_deg)
                else:
                    table = [dict(h.model_dump(), view="XY", datum="world", source="drawing") for h in c.holes]
                    r = inspect_hole_table(part, c.z, table, tol_mm=c.tol_mm)
                result = {"status": {"pass": "PASS", "mismatch": "FAIL"}.get(r["status"], "UNVERIFIED"),
                          "measurements": r}
            elif isinstance(c, _Axial):
                result = _axial_span(part, c)
            elif c.kind == "not_built":
                result = {"status": "NOT_BUILT", "reason": "declared feature not modelled"}
            else:
                result = {"status": "UNVERIFIED", "reason": "unresolved drawing requirement"}
            record["checks"].append({**c.model_dump(), **result, "row_ms": (perf_counter() - row_start) * 1000})
        if any(r["status"] != "PASS" for r in [*record["entity"], *record["checks"]]):
            return finish()
    except (ValidationError, ValueError, KeyError, RuntimeError, TypeError) as exc:
        record["reason"] = str(exc)
        return finish()

    record["preflight"] = "passed"
    # Plain export intentionally retains diagnostic files on a post-write gate warning.
    # Never publish those files as drawing releases.
    formats = list(dict.fromkeys(format.split(",")))
    destinations = {
        fmt: Path(safe_output_path(filename if filename.lower().endswith(
            (".step", ".stp") if fmt == "step" else (".stl",)) else filename + "." + fmt))
        for fmt in formats
    }
    parent = next(iter(destinations.values())).parent
    parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=parent, prefix="drawing-release-") as tmp:
        base = Path(tmp) / "candidate"
        report = export_file(session, str(base), ",".join(formats), object_name)
        if "VALIDITY GATE FAIL" in report or "mesh-level defect" in report:
            record.update(released=False, export_report=report)
            return finish()
        for fmt, dest in destinations.items():
            candidate = base.with_suffix("." + fmt)
            candidate.replace(dest)
            report = report.replace(str(candidate), str(dest))
    record.update(released=True, export_report=report)
    return finish()
