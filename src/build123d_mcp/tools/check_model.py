"""check_model — one call for a graded, *measured* verdict on a shape.

Unlike validate() (is the solid well-formed?), this returns the full evidence a
check needs in a single shot: the pre-export validity gate, measured numbers,
exact B-rep diagnostics and recognised features, each tagged with its evidence
tier, plus optional tolerance checks against a declared expectation. Every
verdict is read off the geometry — never inferred from "the modelling code ran".

Evidence tiers (mirroring verify_spec):
  structural — read off topology the kernel guarantees (BRepCheck, edge-face map)
  measured   — a number integrated/queried from the B-rep (volume, bbox, distances)
  recognised — derived from feature recognition (holes, bosses, patterns)

The result contract matches the DFM/check tools: ``status`` in
``{ok, failed, not_checked}`` and a ``findings``-style ``conformance`` list.
"""

from __future__ import annotations

import json
from typing import Any

# Same tolerance convention as verify_spec: dimension matches within
# max(0.1 mm, 1%), so a drawing callout of 40 reads as met at 40.05.
_TOL_MM = 0.1
_TOL_FRAC = 0.01


def _resolve_shape(session, object_name: str):
    if object_name:
        if object_name not in session.objects:
            raise ValueError(
                f"Unknown object '{object_name}'. Registered: {list(session.objects.keys())}"
            )
        return session.objects[object_name]
    if session.current_shape is None:
        raise ValueError("No shape in session. Execute code to create geometry first.")
    return session.current_shape


def _in_band(actual: float, lo: float | None, hi: float | None) -> bool:
    if lo is not None and actual < lo - max(_TOL_MM, abs(lo) * _TOL_FRAC):
        return False
    if hi is not None and actual > hi + max(_TOL_MM, abs(hi) * _TOL_FRAC):
        return False
    return True


def _require(
    name: str, status: str, tier: str, actual: Any = None, expected: Any = None, hint: str = ""
) -> dict[str, Any]:
    item: dict[str, Any] = {"requirement": name, "status": status, "tier": tier}
    if actual is not None:
        item["actual"] = actual
    if expected is not None:
        item["expected"] = expected
    if hint and status != "PASS":
        item["hint"] = hint
    return item


def _features(shape) -> dict:
    """Recognised feature counts; each recogniser is optional (never fatal)."""
    counts: dict[str, Any] = {}
    try:
        from build123d_drafting import find_holes

        holes = list(find_holes(shape))
        counts["holes"] = len(holes)
        try:
            from build123d_drafting import find_hole_patterns

            counts["hole_patterns"] = len(list(find_hole_patterns(holes)))
        except Exception:
            pass
    except Exception:
        pass
    try:
        from build123d_drafting import find_bosses

        counts["bosses"] = len(list(find_bosses(shape)))
    except Exception:
        pass
    try:
        from build123d_mcp.tools.recognizers.countersink import recognise_countersinks

        counts["countersinks"] = len(recognise_countersinks(shape))
    except Exception:
        pass
    return counts


def _expected_checks(expect: dict, measured: dict, out: list) -> None:
    """A declared expectation: envelope/volume ranges. An unrecognised key is
    UNVERIFIED, never a silent pass."""
    bbox = measured.get("bbox", {})
    for axis in ("x", "y", "z"):
        band = (expect.get("envelope_mm") or {}).get(axis)
        if band is None:
            continue
        size = bbox.get(f"{axis}size")
        lo, hi = (
            (band[0], band[1])
            if isinstance(band, (list, tuple))
            else (band.get("min"), band.get("max"))
        )
        ok = size is not None and _in_band(float(size), lo, hi)
        out.append(
            _require(
                f"envelope_mm.{axis} in [{lo}, {hi}]",
                "PASS" if ok else "FAIL",
                "measured",
                actual=size,
                expected=band,
                hint="resize the driving feature/sketch to land the bounding box in range",
            )
        )
    vol = expect.get("volume_mm3")
    if vol is not None:
        lo, hi = (
            (vol[0], vol[1]) if isinstance(vol, (list, tuple)) else (vol.get("min"), vol.get("max"))
        )
        actual = measured.get("volume")
        ok = actual is not None and _in_band(float(actual), lo, hi)
        out.append(
            _require(
                f"volume_mm3 in [{lo}, {hi}]",
                "PASS" if ok else "FAIL",
                "measured",
                actual=actual,
                expected=vol,
                hint="the solid's volume is off — check wall thickness / feature sizes",
            )
        )
    known = {"envelope_mm", "volume_mm3", "solid_count"}
    for key in expect:
        if key not in known:
            out.append(
                _require(
                    f"unrecognised expectation '{key}'",
                    "UNVERIFIED",
                    "unverified",
                    hint="check_model understands envelope_mm, volume_mm3, solid_count",
                )
            )


def check_model(
    session,
    object_name: str = "",
    expect: str = "",
) -> str:
    """Run the unified check on a named session object and return JSON."""
    shape = _resolve_shape(session, object_name)

    from build123d_mcp.diagnostics import diagnose as _diagnose
    from build123d_mcp.tools.measure import _measure_report
    from build123d_mcp.tools.validate import _gate_report

    gate = _gate_report(shape)
    measured = json.loads(_measure_report(shape, 0.0))
    diagnostics = _diagnose(shape)
    features = _features(shape)

    conformance: list[dict[str, Any]] = []

    # --- structural tier (the validity gate) ---
    conformance.append(
        _require(
            "passes validity gate",
            "PASS" if gate["passes_gate"] else "FAIL",
            "structural",
            actual=gate["passes_gate"],
            hint="; ".join(gate.get("reasons", [])) or "run locate_gate_defects() to localize",
        )
    )
    conformance.append(
        _require(
            "B-rep is well-formed",
            "PASS" if gate["brep_valid"] else "FAIL",
            "structural",
            actual=gate["brep_valid"],
        )
    )
    conformance.append(
        _require(
            "watertight and manifold",
            "PASS" if gate["watertight_manifold"] else "FAIL",
            "structural",
            actual=gate["watertight_manifold"],
            hint=f"{gate['open_edges']} open edge(s), {gate['nonmanifold_edges']} non-manifold edge(s)",
        )
    )
    conformance.append(
        _require(
            "single body",
            "PASS" if gate["n_solids"] == 1 else "FAIL",
            "structural",
            actual=gate["n_solids"],
            hint="expected exactly one solid; fuse/disjoint parts or pick one object",
        )
    )
    conformance.append(
        _require(
            "volume > 0",
            "PASS" if measured.get("volume", 0) > 0 else "FAIL",
            "measured",
            actual=measured.get("volume"),
        )
    )
    overlap_vol = gate.get("pairwise_overlap_volume", 0.0)
    conformance.append(
        _require(
            "no overlapping solids",
            "PASS" if overlap_vol <= 1e-6 else "FAIL",
            "measured",
            actual=overlap_vol,
            hint="solids within the shape interpenetrate; they double-count volume",
        )
    )

    # --- measured tier (exact B-rep diagnostics) ---
    for key, label, hint in (
        (
            "topology_errors",
            "no BRepCheck topology errors",
            "inspect topology_errors(shape) for the bad entities",
        ),
        (
            "self_intersections",
            "no self-intersections",
            "the B-rep crosses itself; rebuild the offending face/boolean",
        ),
    ):
        value = diagnostics.get(key)
        if value is None:
            conformance.append(
                _require(
                    label, "UNVERIFIED", "measured", hint="the kernel could not complete this check"
                )
            )
        elif value:
            conformance.append(_require(label, "FAIL", "measured", actual=value, hint=hint))
        else:
            conformance.append(_require(label, "PASS", "measured"))
    boundary = diagnostics.get("boundary_edges")
    if boundary is not None:
        conformance.append(
            _require(
                "no boundary (free) edges",
                "PASS" if boundary == 0 else "FAIL",
                "measured",
                actual=boundary,
                hint="free edges mean an open shell",
            )
        )

    # --- optional declared expectation ---
    if expect.strip():
        try:
            data = json.loads(expect)
        except (TypeError, ValueError) as exc:
            return json.dumps({"error": f"expect is not valid JSON: {exc}"}, indent=2)
        want_count = data.get("solid_count")
        if want_count is not None:
            ok = gate["n_solids"] == int(want_count)
            conformance.append(
                _require(
                    f"solid_count == {want_count}",
                    "PASS" if ok else "FAIL",
                    "structural",
                    actual=gate["n_solids"],
                )
            )
        _expected_checks(data, measured, conformance)

    passes = sum(1 for c in conformance if c["status"] == "PASS")
    fails = sum(1 for c in conformance if c["status"] == "FAIL")
    unverified = sum(1 for c in conformance if c["status"] == "UNVERIFIED")
    if fails:
        status = "failed"
    elif unverified == len(conformance):
        status = "not_checked"
    else:
        status = "ok"

    report = {
        "status": status,
        "conformance": conformance,
        "summary": {
            "pass": passes,
            "fail": fails,
            "unverified": unverified,
            "conforms": fails == 0,
        },
        "measurements": {
            "volume": measured.get("volume"),
            "area": measured.get("area"),
            "bbox": measured.get("bbox"),
            "topology": measured.get("topology"),
        },
        "features": features,
        "diagnostics": diagnostics,
        "note": (
            "Measured off the B-rep, not inferred from code. UNVERIFIED is NOT a pass — "
            "it means the check was out of scope or inconclusive. compute an optional "
            'expectation via expect=\'{"envelope_mm": {"x": [lo, hi]}, ...}\'.'
        ),
    }

    if status == "failed":
        digest = f"check_model: FAILED — {fails} conformance failure(s), {unverified} unverified"
    elif status == "ok":
        digest = f"check_model: ok — all {passes} check(s) pass, {unverified} unverified"
    else:
        digest = "check_model: not_checked — nothing could be verified"
    return digest + "\n\n" + json.dumps(report, indent=2)
