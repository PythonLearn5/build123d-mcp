"""inspect_interference — exact assembly interference / clearance between parts.

Where validate() reports pairwise overlap *within* one shape and compare(kind='fit')
answers one explicit pair, this tool scans the whole registered assembly: it measures
the exact intersection volume (and closest distance) of every relevant pair of named
objects and flags the pairs that genuinely interpenetrate. It is measurement, not
guesswork: a 0.3 mm air gap, an exact face contact and a wall-piercing overlap are
distinguished by number, not by eye.

A ``fit`` whitelist marks pairs whose contact/overlap is intentional (a press fit, a
keyed joint); those are reported but never counted as failures. ``min_volume`` sets the
intersection volume (mm³) above which an overlap is a real interference rather than
tolerance noise at a shared face.
"""

from __future__ import annotations

import json
from itertools import combinations
from typing import Any

_SOURCE = "cad"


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


def _parse_fit(fit: str) -> set[frozenset[str]]:
    """Parse ``fit`` as comma-separated ``a:b`` pairs (order-insensitive)."""
    allowed: set[frozenset[str]] = set()
    for token in fit.split(","):
        token = token.strip()
        if not token:
            continue
        if ":" not in token:
            raise ValueError(f"fit entry {token!r} must be 'name:name'")
        left, _, right = token.partition(":")
        allowed.add(frozenset((left.strip(), right.strip())))
    return allowed


def _overlap_and_distance(a: Any, b: Any) -> tuple[float | None, float | None]:
    from build123d_mcp.diagnostics import GeometryError, closest_points, overlap_volume

    overlap: float | None = None
    try:
        overlap = overlap_volume(a, b)
    except (GeometryError, TypeError, ValueError):
        overlap = None
    distance: float | None = None
    try:
        distance = closest_points(a, b)["distance"]
    except (GeometryError, TypeError, ValueError):
        distance = None
    return overlap, distance


def _classify(overlap: float | None, distance: float | None, min_volume: float) -> str:
    if overlap is not None and overlap > min_volume:
        return "interfering"
    if overlap is not None and overlap > 0:
        return "touching"
    if distance is not None and distance <= 1e-9:
        return "touching"
    if distance is None and overlap is None:
        return "not_checked"
    return "clear"


def _pairs(session, object_name: str, against: str) -> list[tuple[str, str]]:
    names = list(session.objects)
    if against:
        left = object_name or next(
            (n for n, s in session.objects.items() if s is session.current_shape), ""
        )
        if not left:
            raise ValueError("against= needs an object_name (or a current shape) to compare from.")
        if left not in session.objects:
            raise ValueError(f"Unknown object '{left}'. Registered: {names}")
        if against not in session.objects:
            raise ValueError(f"Unknown object '{against}'. Registered: {names}")
        return [(left, against)]
    if object_name:
        return [(object_name, other) for other in names if other != object_name]
    return [(a, b) for a, b in combinations(names, 2)]


def inspect_interference(
    session,
    object_name: str = "",
    against: str = "",
    fit: str = "",
    min_volume: float = 0.001,
) -> str:
    """Check assembly interference across the session's named objects."""
    allowed = _parse_fit(fit)
    pairs = _pairs(session, object_name, against)
    if not pairs:
        empty_report: dict[str, Any] = {
            "status": "not_checked",
            "findings": [],
            "pairs": [],
            "summary": {"pairs": 0},
            "note": "No object pairs to compare — register two or more objects with show().",
        }
        return "inspect_interference: not_checked — no object pairs to compare\n\n" + json.dumps(
            empty_report, indent=2
        )

    findings: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    counts = {"interfering": 0, "touching": 0, "clear": 0, "not_checked": 0, "allowed": 0}
    for left, right in pairs:
        overlap, distance = _overlap_and_distance(session.objects[left], session.objects[right])
        kind = _classify(overlap, distance, min_volume)
        is_allowed = frozenset((left, right)) in allowed
        row = {
            "a": left,
            "b": right,
            "overlap_volume": overlap,
            "distance": distance,
            "status": kind,
            "allowed": is_allowed,
        }
        rows.append(row)
        if kind == "not_checked":
            counts["not_checked"] += 1
            continue
        if is_allowed:
            counts["allowed"] += 1
            continue
        counts[kind] += 1
        if kind == "interfering":
            findings.append(
                {
                    "code": "interference.overlap",
                    "severity": "error",
                    "message": (
                        f"{left} and {right} interpenetrate by {overlap:.4g} mm³ "
                        f"(over the {min_volume:.4g} mm³ threshold)"
                    ),
                    "refs": {"a": left, "b": right},
                    "value": overlap,
                    "limit": min_volume,
                    "unit": "mm3",
                    "source": _SOURCE,
                }
            )

    if counts["interfering"]:
        status = "failed"
    elif counts["clear"] + counts["touching"] + counts["allowed"] == 0 and counts["not_checked"]:
        status = "not_checked"
    else:
        status = "ok"

    summary = {"pairs": len(pairs), "interferences": counts["interfering"], **counts}
    if status == "failed":
        digest = f"inspect_interference: FAILED — {counts['interfering']} interfering pair(s)"
    elif status == "not_checked":
        digest = "inspect_interference: not_checked — no pair could be measured"
    else:
        digest = (
            f"inspect_interference: ok — {len(pairs)} pair(s), "
            f"{counts['clear']} clear, {counts['touching']} touching, {counts['allowed']} allowed"
        )
    report = {
        "status": status,
        "findings": findings,
        "pairs": rows,
        "summary": summary,
        "note": (
            "Overlap volume is exact intersection (solid interiors); distance 0 with no "
            "overlap is an exact face contact. Mark intentional contacts with fit='a:b'."
        ),
    }
    return digest + "\n\n" + json.dumps(report, indent=2)
