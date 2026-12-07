"""Injection molding: the checks ported from text-to-cad's molding rules.

Measured along one pull (``pull``), on exact geometry alone. The ported rules: the draft of the part's walls
(the recommended 0.5 and 2 degrees, and cad's own floor for a deep shell wall with no draft), the wall
thickness against the resin's recommended range and cad's own thin- and thick-wall floors, an internal corner's
radius against the wall, and cad's own clamp-force estimate against the presses built. Rules that need feature
and tool-access analysis (undercuts and what releases them, ribs and bosses, snap arms, wall transitions,
parting and projected-area detail) are listed in the note, not run.
"""

from __future__ import annotations

import dataclasses
from typing import Any

from . import geometry as geo
from . import materials
from .rules import OWN, Rule, Source, check_rule, result

__all__ = ["DEFAULT_PULL", "check"]

#: The pull measured along when none is given: named, so the note says the default was used.
DEFAULT_PULL = "z"
#: A pass of the walls: a face this many nominal walls wide or wider across the pull is a wall of the part's
#: shell, the kind cad's own draft and thickness floors judge (a boss, a pin, a rib or a tooth is not one).
BROAD_WALLS = 10.0
#: The depth (mm) a shell wall may run along the pull in one mold half with no draft at all, and the draft
#: (deg per mm past it) it needs beyond, at most ``DRAFT_FLOOR_MOST_DEG``: cad's own floor (half the least any
#: guide recommends, so a wall a guide passes never fails here). Under it the wall drags on the steel.
DRAFT_FLOOR_DEPTH_MM = 10.0
DRAFT_FLOOR_DEG_PER_MM = 0.01
DRAFT_FLOOR_MOST_DEG = 0.25
#: A broad shell wall under this share of the resin's recommended minimum does not fill (cad's own floor;
#: Protolabs' table gives the recommended range alone); over ``WALL_CEILING_MULTIPLE`` times its recommended
#: maximum a section sinks and voids, said louder than the recommendation but still a warning.
WALL_FLOOR_SHARE = 0.5
WALL_CEILING_MULTIPLE = 2.0
#: The press a part needs, cad's own (no guide states one): a clamp force past ``CLAMP_LARGE_TONS`` (US tons)
#: needs a large-tonnage press few general molders run (a warning); no press built clamps
#: ``CLAMP_LARGEST_TONS``, and the error is kept for a part whose projected area takes that much even at
#: ``CLAMP_LEAST_FACTOR`` ton/in2 with no margin.
CLAMP_LARGE_TONS = 1000.0
CLAMP_LARGEST_TONS = 10000.0
CLAMP_LEAST_FACTOR = 1.0
#: Moldminds' default safety margin (10-15% general; 20-25% thin-wall, optical, medical).
CLAMP_SAFETY = 0.15
#: A resin the clamp table lacks: RJC Mold's usual range, estimated at its starting point.
CLAMP_RANGE = (2.0, 5.0)
CLAMP_START = 3.0
_KN_PER_TON = 8.896443
_IN = 25.4

_HUBS = Source(
    "hubs-im",
    "Protolabs Network (Hubs)",
    "Injection molding design guide",
    "https://www.hubs.com/guides/injection-molding/",
)
_PROTOLABS = Source(
    "protolabs-im",
    "Protolabs",
    "Plastic injection molding design guidelines",
    "https://www.protolabs.com/services/injection-molding/"
    "plastic-injection-molding/design-guidelines/",
)
_MOLDMINDS = Source(
    "moldminds-clamp",
    "Moldminds",
    "Clamp force calculator (material tonnage factors)",
    "https://moldminds.com/clamp-force-calculator/",
)
_OWN = "cad's own floor, no guide's: "

_DRAFT_MIN = Rule(
    "molding.draft_min",
    "draft",
    "draft_deg",
    "min",
    0.5,
    "deg",
    "wall draft",
    _PROTOLABS,
    severity="warning",
    note='Protolabs\' draft table: "VERTICAL FACES 0.5 deg", "MOST SITUATIONS 2 deg"; only its '
    '"MINIMUM FOR SHUT OFF 3 deg" and texture rows are minimums, so this is a recommendation',
    fix="draft this wall at least 0.5 deg: it eases ejection and wears the steel less",
)
_DRAFT = Rule(
    "molding.draft",
    "draft",
    "draft_deg",
    "min",
    2.0,
    "deg",
    "wall draft",
    _HUBS,
    severity="warning",
    note='Hubs: "A minimum draft angle of 2 deg is recommended."; Protolabs: "Most situations: 2 deg"',
    fix="draft this wall 2 deg if the design allows: it ejects cleanly and wears less",
)
_DRAFT_ZERO = Rule(
    "molding.draft_zero",
    "draft",
    "draft_deg",
    "min",
    DRAFT_FLOOR_DEG_PER_MM,
    "deg",
    "draft of a deep shell wall",
    OWN,
    severity="error",
    note=_OWN + f"a wall of the part's shell (at least {BROAD_WALLS:g} nominal walls wide across "
    f"the pull) may run {DRAFT_FLOOR_DEPTH_MM:g} mm along the pull in one mold half with no draft, "
    f"and needs {DRAFT_FLOOR_DEG_PER_MM:g} deg for every millimetre past that, "
    f"{DRAFT_FLOOR_MOST_DEG:g} deg at most (half the least a guide recommends); with less it drags "
    "on the steel its whole way out and the part sticks",
    fix="draft this wall along the pull: it has no draft to speak of for its depth",
)
_WALL_TOO_THIN = Rule(
    "molding.wall_too_thin",
    "thickness",
    "thickness_mm",
    "min",
    0.5,
    "mm",
    "thickness of a broad wall",
    OWN,
    severity="error",
    note=_OWN + f"a broad wall under {WALL_FLOOR_SHARE:g} of the resin's recommended minimum "
    "does not fill (Protolabs' table gives the recommended range, no limit)",
    fix="thicken this wall, or name the resin it is molded in (--material)",
)
_WALL_MIN = Rule(
    "molding.wall_min",
    "thickness",
    "thickness_mm",
    "min",
    1.0,
    "mm",
    "wall thickness",
    _PROTOLABS,
    severity="warning",
    fix="thicken this wall to at least the resin's recommended minimum, or choose an easier-flowing "
    "resin",
)
_WALL_MAX = Rule(
    "molding.wall_max",
    "thickness",
    "thickness_mm",
    "max",
    1.0,
    "mm",
    "wall thickness",
    _PROTOLABS,
    severity="warning",
    fix="core this section out to the resin's recommended maximum or less, keeping the wall uniform",
)
_WALL_TOO_THICK = Rule(
    "molding.wall_too_thick",
    "thickness",
    "thickness_mm",
    "max",
    1.0,
    "mm",
    "wall thickness",
    OWN,
    severity="warning",
    note=_OWN + f"over {WALL_CEILING_MULTIPLE:g} times the resin's recommended maximum a "
    "section sinks, voids and cools slowly; it is molded all the same, so a warning",
    fix="core this section out, keeping the wall uniform",
)
_CORNER = Rule(
    "molding.inside_corner_radius",
    "corners",
    "ratio_to_wall",
    "min",
    0.5,
    "ratio",
    "internal corner radius over the wall",
    _HUBS,
    severity="warning",
    fix="round this internal corner to at least half its wall: a sharp one concentrates stress and "
    "stalls the flow",
)
_CLAMP_BEYOND = Rule(
    "molding.clamp_beyond_press",
    "clamp",
    "tons_least",
    "max",
    CLAMP_LARGEST_TONS,
    "US tons",
    "least clamp force the part needs",
    OWN,
    note=_OWN + f"no injection press built clamps {CLAMP_LARGEST_TONS:g} US tons, and a part "
    f"fails where its projected area takes that much even at {CLAMP_LEAST_FACTOR:g} ton/in2 with "
    "no margin, half of the lowest factor published",
    fix="no injection press clamps this: check the units, split the part, or choose another "
    "process",
)
_CLAMP_LARGE = Rule(
    "molding.clamp_large_press",
    "clamp",
    "tons",
    "max",
    CLAMP_LARGE_TONS,
    "US tons",
    "clamp force the part needs",
    OWN,
    severity="warning",
    note=_OWN + f"a clamp force past {CLAMP_LARGE_TONS:g} US tons needs a large-tonnage press, "
    "which few general molders run",
    fix="a large-tonnage press: few molders run one, so ask before designing for it, or cut the "
    "projected area",
)


def _wall_faces(shape: Any, pull: tuple[float, float, float]) -> list[dict[str, Any]]:
    """The part's wall faces along ``pull``: planar faces more parallel to the pull than square to it."""
    return [face for face in geo.draft_faces(shape, pull) if face["from_pull_deg"] < 45.0]


def _limited(rule: Rule, limit: float) -> Rule:
    """``rule`` with ``limit`` the figure measured here."""
    return dataclasses.replace(rule, limit=limit)


def check(shape: Any, **options: Any) -> dict[str, Any]:
    """The injection molding checks on ``shape`` (see the module)."""
    pull_spec = options.get("pull")
    material = materials.resolve(options.get("material"))
    if materials.material_class(material) == "metal":
        raise ValueError(f"material for molding is a resin, not a metal: {material!r}")
    normalized = {"pull": pull_spec, "material": material}
    if pull_spec is None:
        return result(
            "molding",
            [],
            {},
            normalized,
            "a pull is required (pull=z, pull=-y, or three comma-separated components): the draft is "
            "measured along it",
            checked=False,
        )
    pull = geo.pull_vector(pull_spec)
    if not geo.is_measurable(shape):
        return result(
            "molding",
            [],
            {},
            normalized,
            "the shape could not be measured (no faces or no volume)",
            checked=False,
        )

    findings: list[dict[str, Any]] = []
    size = geo.bbox_size(shape)
    wall = geo.min_wall(shape)
    resin_listed = material in materials.WALL_RANGES
    low, high = materials.WALL_RANGES.get(material or "", (None, None))
    walls = _wall_faces(shape, pull)
    corners = geo.internal_corners(shape)
    area = geo.projected_area(shape, pull)
    cavity_tones = None
    if area is not None:
        factor = materials.CLAMP_FACTORS.get(material or "")
        estimate = factor if factor is not None else CLAMP_START
        square_inches = area / (_IN * _IN)
        cavity_tones = square_inches * estimate * (1.0 + CLAMP_SAFETY)
    measurements: dict[str, Any] = {
        "pull": list(pull),
        "bbox_mm": list(size),
        "nominal_wall_mm": wall,
        "wall_face_count": len(walls),
        "internal_corner_count": len(corners),
        "projected_area_mm2": round(area, 4) if area else None,
        "clamp_tons": round(cavity_tones, 2) if cavity_tones is not None else None,
        "resin_listed": resin_listed,
    }
    judged: list[str] = []

    if walls:
        least = min(face["draft_deg"] for face in walls)
        worst = min(walls, key=lambda face: face["draft_deg"])
        for rule in (_DRAFT_MIN, _DRAFT):
            found = check_rule(rule, least, {}, refs=[worst["xyz"]])
            if found:
                findings.append(found)
        judged.append("molding.draft_min")
        judged.append("molding.draft")

        if wall:
            broad = [
                face
                for face in walls
                if face["width_mm"] >= BROAD_WALLS * wall
                and face["depth_mm"] > DRAFT_FLOOR_DEPTH_MM
            ]
            for face in broad:
                limit = min(
                    DRAFT_FLOOR_MOST_DEG,
                    DRAFT_FLOOR_DEG_PER_MM * (face["depth_mm"] - DRAFT_FLOOR_DEPTH_MM),
                )
                found = check_rule(
                    _limited(_DRAFT_ZERO, limit), face["draft_deg"], {}, refs=[face["xyz"]]
                )
                if found:
                    findings.append(found)
                    break  # one cause, one finding: the deep walls with no draft are one floor
            if broad:
                judged.append("molding.draft_zero")

    if wall is not None:
        if resin_listed and low is not None and high is not None:
            for rule, limit in ((_WALL_MIN, low), (_WALL_MAX, high)):
                found = check_rule(_limited(rule, limit), wall, {})
                if found:
                    findings.append(found)
            found = check_rule(_limited(_WALL_TOO_THIN, WALL_FLOOR_SHARE * low), wall, {})
            if found:
                findings.append(found)
            found = check_rule(_limited(_WALL_TOO_THICK, WALL_CEILING_MULTIPLE * high), wall, {})
            if found:
                findings.append(found)
        else:
            least_min = min(value[0] for value in materials.WALL_RANGES.values())
            greatest_max = max(value[1] for value in materials.WALL_RANGES.values())
            found = check_rule(_limited(_WALL_TOO_THIN, WALL_FLOOR_SHARE * least_min), wall, {})
            if found:
                findings.append(found)
            found = check_rule(
                _limited(_WALL_TOO_THICK, WALL_CEILING_MULTIPLE * greatest_max), wall, {}
            )
            if found:
                findings.append(found)
        judged.append("molding.wall_min")
        judged.append("molding.wall_max")
        judged.append("molding.wall_too_thin")
        judged.append("molding.wall_too_thick")

        if corners and wall:
            least_radius = min(corner["radius_mm"] for corner in corners)
            worst_corner = min(corners, key=lambda corner: corner["radius_mm"])
            found = check_rule(_CORNER, least_radius / wall, {}, refs=[worst_corner["xyz"]])
            if found:
                findings.append(found)
            judged.append("molding.inside_corner_radius")

    if area is not None:
        factor = materials.CLAMP_FACTORS.get(material or "")
        square_inches = area / (_IN * _IN)
        tons_least = square_inches * CLAMP_LEAST_FACTOR
        found = check_rule(_CLAMP_BEYOND, tons_least, {})
        if found:
            findings.append(found)
        if cavity_tones is not None:
            found = check_rule(_CLAMP_LARGE, cavity_tones, {})
            if found:
                findings.append(found)
        judged.append("molding.clamp")

    if not resin_listed:
        findings.append(
            {
                "code": "molding.resin_unknown",
                "severity": "info",
                "message": (
                    "no material given: "
                    if material is None
                    else f"{material} is not in the wall table by resin: "
                )
                + "the resin's recommended wall range is not evaluated",
                "refs": None,
                "value": None,
                "limit": None,
                "unit": "mm",
                "source": "cad",
            }
        )

    note = (
        "judged: "
        + ", ".join(dict.fromkeys(judged))
        + ". The wall thickness is the part's thinnest wall; "
        "the projected area is the part's volume over its extent along the pull (an estimate). Not judged: "
        "undercuts and what releases them, ribs and bosses, snap arms, wall transitions, the parting line "
        "and a full projected-area/silhouette analysis (these need ray-casting, feature recognition and "
        "tool-access measurements this engine does not make)."
    )
    return result("molding", findings, measurements, normalized, note)
