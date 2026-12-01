"""Construction and boolean-hygiene helpers injected into execute().

These are *in-``execute()`` primitives* (see ``Session._inject_builtins`` and
issue #366), not MCP tools: they return real Python shapes an agent can compose
over, and they keep the advertised MCP tool surface small.

  * :func:`involute_spur_gear` — a standard spur gear without re-deriving the
    involute maths (correct winding, root/tip arcs, optional toothless sector).
  * :func:`safe_fuse` / :func:`safe_cut` — fuzz-tolerant booleans that turn the
    coincident-face failure the kernel otherwise hides into a loud, actionable
    error.
  * :func:`clean_shape` — heal a boolean result (ShapeFix + same-domain
    unification) so overlaps stop leaving redundant internal faces.
"""

from __future__ import annotations

import copy
import math

from build123d import (
    Polyline,
    Vector,
    extrude,
    make_face,
)

_GEOM_TOL = 1e-6


# --------------------------------------------------------------------------- #
# Spur gear
# --------------------------------------------------------------------------- #


def _involute(a: float) -> float:
    """Involute function: tan(a) - a."""
    return math.tan(a) - a


def _toothless_predicate(toothless):
    """Wrap-aware ``centre_angle_deg -> bool`` for a ``(start, end)`` sector."""
    if toothless is None:
        return lambda _a: False
    start = float(toothless[0]) % 360.0
    end = float(toothless[1]) % 360.0
    if end <= start:
        end += 360.0
    if end - start >= 360.0:
        raise ValueError("toothless sector must span less than 360°")

    def removed(centre_deg: float) -> bool:
        a = centre_deg % 360.0
        if a < start:
            a += 360.0
        return start <= a <= end

    return removed


def _gear_flank_points(
    module: float,
    teeth: int,
    pressure_angle: float,
    addendum: float,
    dedendum: float,
    samples: int,
    toothless=None,
) -> list[Vector]:
    """Closed point loop (counter-clockwise) for one full involute spur gear.

    The points are returned in order but NOT closed — the caller appends the
    first point. Tracing counter-clockwise keeps the extruded face's normal +Z,
    which the boolean path needs (a clockwise loop yields a negative-volume
    solid).

    Whole teeth whose centre angle falls inside ``toothless`` are simply left
    off the profile, so the rim stays intact at the root radius — a true
    toothless sector, not a pie-slice cut through the whole gear.
    """
    pa = math.radians(pressure_angle)
    r_p = module * teeth / 2.0
    r_b = r_p * math.cos(pa)
    r_a = r_p + addendum
    r_f = r_p - dedendum
    inv_pa = _involute(pa)
    # Involute only exists outside the base circle; below it (a low tooth count)
    # fall back to the root so the flank stays continuous.
    a_root = math.acos(min(1.0, r_b / r_f)) if r_b < r_f else 0.0
    a_tip = math.acos(min(1.0, r_b / r_a))
    inv_root = _involute(a_root)
    inv_tip = _involute(a_tip)
    half_pitch = math.pi / (2 * teeth)
    c = half_pitch + inv_pa  # angular half-width constant at the pitch circle
    pitch = 2 * math.pi / teeth
    root_half = c - inv_root  # angular half-width of a root arc
    tip_half = c - inv_tip
    is_toothless = _toothless_predicate(toothless)

    pts: list[Vector] = []

    def add(r: float, ang: float) -> None:
        pts.append(Vector(r * math.cos(ang), r * math.sin(ang), 0))

    for k in range(teeth):
        tk = k * pitch
        if is_toothless(math.degrees(tk)):
            # No tooth here: sweep a smooth root arc across this whole pitch.
            ang0 = tk - root_half
            ang1 = (k + 1) * pitch - root_half
            for i in range(1, 4):
                add(r_f, ang0 + (ang1 - ang0) * i / 3)
            continue
        # Left flank, root -> tip (angle increasing).
        for i in range(samples + 1):
            a = a_root + (a_tip - a_root) * i / samples
            add(r_b / math.cos(a), tk - (c - _involute(a)))
        # Tip arc, left -> right.
        for i in range(1, 4):
            add(r_a, tk - tip_half + 2 * tip_half * i / 4)
        # Right flank, tip -> root.
        for i in range(samples + 1):
            a = a_tip + (a_root - a_tip) * i / samples
            add(r_b / math.cos(a), tk + (c - _involute(a)))
        # Root arc, this tooth's right root -> next tooth's left root.
        ang_rr = tk + root_half
        ang_lrn = (k + 1) * pitch - root_half
        for i in range(1, 4):
            add(r_f, ang_rr + (ang_lrn - ang_rr) * i / 4)

    return pts


def involute_spur_gear(
    module: float,
    teeth: int,
    thickness: float,
    pressure_angle: float = 20.0,
    addendum: float | None = None,
    dedendum: float | None = None,
    samples: int = 3,
    toothless: tuple[float, float] | None = None,
):
    """Standard involute spur gear as a Solid (axis = +Z, z = 0 .. thickness).

    Args:
        module: gear module in mm.
        teeth: number of teeth (>= 3).
        thickness: face width in mm.
        pressure_angle: pressure angle in degrees (default 20).
        addendum: addendum in mm (default ``module``).
        dedendum: dedendum in mm (default ``1.25 * module``).
        samples: involute samples per flank — higher is smoother but slower;
            3 is a good default.
        toothless: optional ``(start_deg, end_deg)`` sector whose teeth are
            removed (wrap-aware, e.g. ``(330, 30)`` → a 60° gap centred on 0°),
            for e.g. a crank-gear with a toothless arc.

    Returns:
        A build123d Solid. Subtract a bore/other features yourself, or fuse it
        onto a hub with :func:`safe_fuse`.
    """
    module = float(module)
    teeth = int(teeth)
    thickness = float(thickness)
    pressure_angle = float(pressure_angle)
    if module <= 0:
        raise ValueError("spur_gear: module must be > 0")
    if teeth < 3:
        raise ValueError("spur_gear: teeth must be >= 3")
    if thickness <= 0:
        raise ValueError("spur_gear: thickness must be > 0")
    if not 0.0 < pressure_angle < 45.0:
        raise ValueError("spur_gear: pressure_angle must be between 0 and 45 degrees")
    if addendum is None:
        addendum = module
    if dedendum is None:
        dedendum = 1.25 * module
    if samples < 1:
        raise ValueError("spur_gear: samples must be >= 1")

    pts = _gear_flank_points(
        module,
        teeth,
        pressure_angle,
        float(addendum),
        float(dedendum),
        int(samples),
        toothless,
    )
    # Drop consecutive duplicates: a toothless tooth's root arc ends exactly on
    # the next tooth's start point, and a zero-length edge makes make_face fail.
    clean = [pts[0]]
    for p in pts[1:]:
        if (p - clean[-1]).length > _GEOM_TOL:
            clean.append(p)
    if (clean[0] - clean[-1]).length <= _GEOM_TOL:
        clean.pop()
    wire = Polyline(*(clean + [clean[0]]))
    return extrude(make_face(wire), thickness)


# --------------------------------------------------------------------------- #
# Boolean hygiene
# --------------------------------------------------------------------------- #


def clean_shape(shape, fix: bool = True):
    """Return a healed *copy* of ``shape`` (the input is left untouched).

    Runs ShapeFix when the shape is invalid, then same-domain unification
    (``ShapeUnifySameDomain``): merges faces that an earlier boolean split and
    drops the redundant internal edges/faces that overlap-based fusing leaves
    behind.
    """
    result = copy.deepcopy(shape)
    if fix:
        try:
            if not result.is_valid:
                result = result.fix()
        except Exception:
            pass
    try:
        result = result.clean()
    except Exception:
        pass
    return result


def _finish_boolean(result, opname: str, heal: bool, lower_bound=None, upper_bound=None):
    """Heal, sanity-check, and report a boolean result.

    Raises ``ValueError`` with an actionable diagnosis when the result is a
    degenerate or silently-truncated body — the failure the plain ``+``/``-``
    path hides behind a still-plausible-looking shape.
    """
    if heal:
        result = clean_shape(result)

    try:
        n_solids = len(result.solids())
        vol = result.volume
        valid = bool(result.is_valid)
    except Exception as exc:  # noqa: BLE001 - surface any kernel hiccup clearly
        raise ValueError(f"safe_{opname}: could not evaluate the result shape ({exc}).") from exc

    problems: list[str] = []
    if n_solids == 0 or vol <= 0:
        problems.append(
            "the result carries no solid volume (the boolean failed — operands may "
            "not intersect, or share a coincident face)"
        )
    if lower_bound is not None and vol < lower_bound - _GEOM_TOL:
        problems.append(
            f"volume {vol:.6g} is below the largest operand ({lower_bound:.6g}) — "
            "a body was silently dropped by a coincident face"
        )
    if upper_bound is not None and vol > upper_bound + _GEOM_TOL:
        problems.append(
            f"volume {vol:.6g} exceeds the base ({upper_bound:.6g}) — unexpected material was added"
        )
    if not valid:
        problems.append("the result B-rep is not valid (BRepCheck failed)")

    if problems:
        raise ValueError(
            f"safe_{opname}: " + "; ".join(problems) + ". Fix: rebuild one operand so it "
            "overlaps the other by ~0.5–5 mm (nudge a radius, or extend its height past "
            "the shared face), then retry."
        )

    print(f"safe_{opname}: {n_solids} solid(s), volume={vol:.6g} mm³, valid={valid}")
    return result


def safe_fuse(base, *others, tol: float = 1e-4, heal: bool = True):
    """Fuse shapes with a fuzzy tolerance, then heal and validate the result.

    Use instead of ``+`` whenever the operands may share a face. ``tol`` is the
    OCC fuzzy value in mm (default 1e-4). Raises ``ValueError`` when a body is
    dropped or the result is non-manifold, rather than returning it broken.
    """
    if not others:
        raise ValueError("safe_fuse(): at least one shape to fuse is required")
    result = base.fuse(*others, tol=tol)
    largest = max((base, *others), key=lambda s: getattr(s, "volume", 0.0) or 0.0)
    return _finish_boolean(result, "fuse", heal, lower_bound=getattr(largest, "volume", None))


def safe_cut(base, *tools, tol: float = 1e-4, heal: bool = True):
    """Cut ``tools`` from ``base`` with a fuzzy tolerance, then heal and validate.

    build123d's ``Shape.cut`` exposes no tolerance, so this drives the OCC
    ``BRepAlgoAPI_Cut`` directly through build123d's boolean wrapper. Raises
    ``ValueError`` on the coincident-face failure mode instead of returning a
    silently-truncated body.
    """
    if not tools:
        raise ValueError("safe_cut(): at least one tool to cut is required")

    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut

    op = BRepAlgoAPI_Cut()
    op.SetFuzzyValue(float(tol))
    if hasattr(base, "_bool_op"):
        result = base._bool_op((base,), tuple(tools), op)
    else:  # pragma: no cover - defensive; every build123d Shape has _bool_op
        result = base.cut(*tools)
    return _finish_boolean(result, "cut", heal, upper_bound=getattr(base, "volume", None))
