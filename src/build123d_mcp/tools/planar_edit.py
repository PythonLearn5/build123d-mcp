"""由 edit_feature 调用的保守加深操作。候选体不进入真实对象表，直至验收通过。"""

import json
import math
from collections import Counter
from types import SimpleNamespace

from build123d import GeomType, Solid

from build123d_mcp.tools._recognition import build_evidence, session_cache
from build123d_mcp.tools.diff_step import _signature, diff_step
from build123d_mcp.tools.measure import _resolve_shape


def deepen_feature(session, feature_id, distance, object_name, result_name, protected_refs):
    if type(distance) not in (float, int) or not math.isfinite(distance) or distance <= 0.001:
        raise ValueError("deepen_by must be finite and > 0.001 mm")
    refs = json.loads(protected_refs)
    if not isinstance(refs, list) or not all(isinstance(ref, str) for ref in refs):
        raise ValueError("protected_refs must be a JSON list of bound ids")
    source = _resolve_shape(session, object_name)
    if len(source.solids()) != 1 or not source.is_valid:
        raise ValueError("source must be one valid solid")
    ev = build_evidence(source, session)
    fid = ev.analysis.resolve_id(feature_id)
    protected = [ev.analysis.resolve_id(ref) for ref in refs]
    if fid in protected:
        raise ValueError("target is protected")
    family = ev.family(fid)
    indices = ev.constituent_faces(fid)
    if family == "section_recesses":
        row = ev.record(fid).to_dict()
        ends = row["geometry"]["ends"]
        if row["classification"] != {
            "feature_kind": "channel",
            "section_shape": "rectangular",
        } or not all(ends[k]["condition"] == "open" for k in ("low", "high")):
            raise ValueError("only open rectangular channels are supported")
        indices = row["evidence"]["constituent_faces"]
    elif family != "through_steps":
        raise ValueError("deepen_by requires an open rectangular channel or through step")
    faces = {index: ev.face(index) for index in indices}
    floors = [
        i for i, f in faces.items() if f.geom_type == GeomType.PLANE and f.normal_at().Z > 0.999999
    ]
    if len(floors) != 1:
        raise ValueError("expected one +Z planar floor")
    floor_id = floors[0]
    floor = faces.pop(floor_id)
    if (
        len(faces) != (2 if family == "section_recesses" else 1)
        or any(f.geom_type != GeomType.PLANE or abs(f.normal_at().Z) > 1e-6 for f in faces.values())
        or len(floor.wires()) != 1
        or len(floor.edges()) != 4
        or any(e.geom_type != GeomType.LINE for e in floor.edges())
    ):
        raise ValueError("dependent or non-rectangular floor")
    directions = [e.tangent_at(0) for e in floor.edges()]
    if any(sum(abs(v.dot(w)) < 1e-6 for w in directions) != 2 for v in directions):
        raise ValueError("floor must be rectangular")
    if any(f.bounding_box().max.Z <= floor.center().Z + 0.001 for f in faces.values()):
        raise ValueError("selected face is not below its sidewalls")
    touched = {floor_id} | ev.analysis.adjacency.get(floor_id, set())
    if any(set(ev.constituent_faces(ref)) & touched for ref in protected):
        raise ValueError("protected feature touches the edit")
    name = result_name or object_name or "edited"
    if name != object_name and name in session.objects:
        raise ValueError("result_name already exists")
    # 比请求深度多探测 0.01 mm，拒绝穿透到底面或内腔。
    probe = Solid.extrude(floor, (0, 0, -distance - 0.01))
    if (probe - source).volume > min(1e-5, floor.area * 0.001):
        raise ValueError("insufficient material below the floor")
    tool = Solid.extrude(floor, (0, 0, -distance))
    candidate = source - tool
    expected = floor.area * distance
    tol = max(1e-7, expected * 1e-6)
    if (
        not candidate.is_valid
        or len(candidate.solids()) != 1
        or abs(source.volume - candidate.volume - expected) > tol
        or (candidate - source).volume > tol
        or ((source - candidate) - tool).volume > tol
    ):
        raise ValueError("edit changed material outside predicted floor prism")
    after = build_evidence(candidate, session)
    remaining = Counter(_signature(f) for f in after.analysis.document["faces"])
    required = Counter(
        _signature(f) for f in ev.analysis.document["faces"] if f["id"] not in touched
    )
    if required - remaining:
        raise ValueError("non-target face changed")
    # 使用和 diff_step 相同的完整比较，在独立名称视图中进行，不注册临时对象。
    view = SimpleNamespace(
        objects={"before": source, "after": candidate}, _step_analysis_cache=session_cache(session)
    )
    report = json.loads(diff_step(view, "before", "after"))
    if (
        "error" in report
        or report.get("unchanged_faces", 0) < sum(required.values())
        or report.get("truncated")
        or report.get("features_truncated")
    ):
        raise ValueError("diff_step could not confirm unaffected faces")
    session.namespace["show"](candidate, name)
    session.source_provenance = None
    return json.dumps(
        {
            "committed": True,
            "result_name": name,
            **session.object_access(name),
            "feature_id": feature_id,
            "deepen_by": distance,
            "protected_refs_checked": refs,
            "removed_mm3": source.volume - candidate.volume,
            "diff_step": {
                "unchanged_faces": report["unchanged_faces"],
                "feature_changes_count": report["feature_changes_count"],
            },
        }
    )
