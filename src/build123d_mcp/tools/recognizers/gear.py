"""Gear tooth recognition (in-house, Apache).

``involute_spur_gear`` samples each involute flank into a Polyline, so a tooth's
tip is a short chain of chords, not a cylindrical face — there is no "tip
cylinder" to key on with ``GeomType``. We instead count teeth from the *vertices
at the addendum radius*: each tooth's tip arc and both flank-top corners sit at
exactly ``r_tip`` (the maximum vertex radius), while the valleys between teeth
sit at the root radius. Clustering those top vertices by angle gives the tooth
count, and a between-teeth gap wider than one pitch reveals a toothless sector.

``recognise_teeth(part)`` is pure (build123d only) so it can move to a shared
recognition package unchanged; ``find_teeth(session, ...)`` is the thin MCP
tool wrapper.

Heuristic limits (``recognised`` tier): the gear rim must be the outermost
feature about ``axis`` (a hub or crank arm reaching past the tips would be
mistaken for the maximum radius); a smooth axisymmetric body (a plain cylinder,
a turned blank) is rejected as having no radial tooth relief; and a gear whose
tip is a true cylinder face (an imported STEP) still clusters on its two
tip-arc corners per tooth, but a spatially-neglected or deformed tip can split
one tooth into two clusters. When those limits are violated the results collapse
into a self-contradiction (the height-implied module no longer matches the
tip-radius module, or the tooth spacing is non-uniform); ``recognise_teeth``
detects that and returns ``{"error": ...}`` instead of plausible-looking numbers.
"""

import json
import math

# Angle about the gear axis and radius in the perpendicular plane, for each
# supported axis. Handedness does not matter for counting or clustering.
_AXES = {
    "Z": lambda x, y, z: (math.hypot(x, y), math.atan2(y, x)),
    "X": lambda x, y, z: (math.hypot(y, z), math.atan2(z, y)),
    "Y": lambda x, y, z: (math.hypot(x, z), math.atan2(x, z)),
}

# A gear rim's root radius is r_f/r_a ≈ 0.75–0.95 across z = 8…100, so any vertex
# below this fraction of the tip radius is interior geometry (bore, hub, keyway),
# not the tooth valley.
_ROOT_FLOOR = 0.6
# Tip band: vertices within this fraction of the tooth height of r_tip count as
# tip vertices. The exact addendum vertices sit dead on r_tip.
_TIP_BAND = 0.15
# A between-teeth gap is ≥ ~2× a within-tooth tip-vertex gap for every standard
# tooth count; the first ratio jump this large in the sorted gaps marks the
# boundary between intra-tooth and between-tooth gaps.
_GAP_JUMP = 1.8


def _vertex_polar(part, axis: str) -> list[tuple[float, float]]:
    proj = _AXES[axis]
    polar = []
    for v in part.vertices():
        r, a = proj(float(v.X), float(v.Y), float(v.Z))
        polar.append((r, a))
    return polar


def _cluster_threshold(gaps: list[float]) -> float:
    """Merge threshold = the first significant ratio jump in the sorted gaps.

    Within a tooth the tip vertices are packed (gaps of ~half the tip-arc step);
    between teeth the gap is ~one pitch. Scanning the sorted gaps for the first
    ratio jump ≥ ``_GAP_JUMP`` places the threshold between the two classes. If
    no such jump exists the gaps are uniform, so split at every gap.
    """
    positive = sorted(g for g in gaps if g > 1e-12)
    if len(positive) < 2:
        return 0.0
    for lo, hi in zip(positive, positive[1:]):
        if hi / lo >= _GAP_JUMP:
            return math.sqrt(lo * hi)
    return positive[0] * 0.5


def _cluster_angles(angles: list[float], threshold: float) -> list[list[float]]:
    """Group ascending angles, merging across the 0/2π seam when they are close."""
    clusters: list[list[float]] = [[angles[0]]]
    for prev, cur in zip(angles, angles[1:]):
        if cur - prev <= threshold:
            clusters[-1].append(cur)
        else:
            clusters.append([cur])
    if len(clusters) > 1 and angles[0] + 2 * math.pi - angles[-1] <= threshold:
        clusters[0] = clusters[-1] + clusters[0]
        clusters.pop()
    return clusters


def _circular_mean(angles: list[float]) -> float:
    s = sum(math.sin(a) for a in angles)
    c = sum(math.cos(a) for a in angles)
    return math.atan2(s, c)


def recognise_teeth(part, axis: str = "Z") -> dict:
    """Return the gear's tooth count and radii about ``axis`` (default Z).

    Keys: teeth (total, including a toothless sector's removed teeth),
    present_teeth, tip_radius, root_radius, pitch_radius, module, and either
    ``toothless`` = {start_deg, end_deg, center_deg, span_deg, missing_teeth}
    or null. Returns ``{"error": ...}`` when the part is not a toothed body.
    """
    axis = str(axis).upper()
    if axis not in _AXES:
        raise ValueError(f"find_teeth: unknown axis {axis!r}; use X, Y or Z")
    polar = _vertex_polar(part, axis)
    if len(polar) < 3:
        return {"error": "find_teeth: too few vertices to be a toothed part"}

    r_tip = max(r for r, _ in polar)
    if r_tip <= 0:
        return {"error": "find_teeth: degenerate shape (zero radius)"}
    r_root = min(r for r, _ in polar if r >= _ROOT_FLOOR * r_tip)
    height = r_tip - r_root
    if height <= 1e-6:
        return {"error": "find_teeth: no radial tooth relief found (not a toothed part)"}

    tip_tol = max(1e-6, _TIP_BAND * height)
    tip_angles = sorted(a for r, a in polar if r >= r_tip - tip_tol)
    if len(tip_angles) < 3:
        return {"error": "find_teeth: no repeating tip vertices found (not a toothed part)"}

    gaps = [tip_angles[i + 1] - tip_angles[i] for i in range(len(tip_angles) - 1)]
    gaps.append(tip_angles[0] + 2 * math.pi - tip_angles[-1])
    clusters = _cluster_angles(tip_angles, _cluster_threshold(gaps))
    present = len(clusters)
    centers = sorted(_circular_mean(c) for c in clusters)

    center_gaps = [centers[i + 1] - centers[i] for i in range(len(centers) - 1)]
    center_gaps.append(centers[0] + 2 * math.pi - centers[-1])
    pitch = min(center_gaps)
    if pitch <= 0:
        return {"error": "find_teeth: could not determine the tooth pitch"}
    total = max(present, int(round(2 * math.pi / pitch)))

    toothless = None
    big = [(gap, i) for i, gap in enumerate(center_gaps) if gap > 1.5 * pitch]
    if big:
        gap, i = max(big)
        start = math.degrees(centers[i] + pitch / 2.0) % 360.0
        end = math.degrees(centers[(i + 1) % present] - pitch / 2.0) % 360.0
        span = math.degrees(gap) - math.degrees(pitch)
        toothless = {
            "start_deg": round(start, 3),
            "end_deg": round(end, 3),
            "center_deg": round((start + span / 2.0) % 360.0, 3),
            "span_deg": round(span, 3),
            "missing_teeth": int(round(gap / pitch)) - 1,
        }

    # r_a - r_f = addendum + dedendum = m + 1.25m for a standard gear.
    module = height / 2.25

    # Sanity gate. Everything above rests on two assumptions that only hold when
    # the gear rim really is the outermost feature: r_tip = max(vertex radius) and
    # the root is the smallest radius above the floor. On a complex solid (a crank
    # arm or hub reaching past the tips, or a bore below the root floor) both break
    # and the radii — and every value derived from them — can be wildly wrong while
    # still looking like valid JSON. Reject rather than return a plausible lie.
    #
    # For a standard gear r_a = m * (z / 2 + 1), so the module implied by the
    # measured tooth height (r_a - r_f = 2.25 m) must match the module implied by
    # the tip radius and the tooth count. A gross mismatch means the outermost
    # radius is not the tooth tip.
    module_from_tip = r_tip / (total / 2.0 + 1.0)
    ratio = module / module_from_tip if module_from_tip > 0 else 0.0
    if not 0.5 <= ratio <= 1.5:
        return {
            "error": (
                f"find_teeth: inconsistent gear geometry (height-derived module "
                f"{module:.3f} disagrees with tip-radius module {module_from_tip:.3f}); "
                f"the outermost radius is likely not the tooth tip — a hub or crank arm "
                f"may reach past the tips, or a bore sits below the root. Count teeth "
                f"visually instead of trusting this result."
            )
        }
    # Absent a toothless sector the teeth are equally spaced; irregular centre gaps
    # mean the tip vertices did not cluster cleanly (a deformed tip or a non-rim
    # feature counted as tips), which also invalidates the count.
    if toothless is None:
        positive_gaps = [g for g in center_gaps if g > 1e-9]
        if positive_gaps:
            spread = max(positive_gaps) / min(positive_gaps)
            if spread > 2.0:
                return {
                    "error": (
                        f"find_teeth: non-uniform tooth spacing (max/min centre gap "
                        f"ratio {spread:.2f}); tip vertices did not cluster evenly, so "
                        f"the tooth count is unreliable. Count teeth visually instead."
                    )
                }

    return {
        "teeth": total,
        "present_teeth": present,
        "tip_radius": round(r_tip, 4),
        "root_radius": round(r_root, 4),
        "pitch_radius": round(module * total / 2.0, 4),
        "module": round(module, 4),
        "toothless": toothless,
    }


def find_teeth(session, object_name: str = "", axis: str = "Z") -> str:
    """Recognise a gear's tooth count and radii on a named session object."""
    from build123d_mcp.tools.measure import _resolve_shape

    try:
        shape = _resolve_shape(session, object_name)
    except ValueError as exc:
        return json.dumps({"error": str(exc)})
    return json.dumps(recognise_teeth(shape, axis=axis))
