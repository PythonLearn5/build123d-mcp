"""3D printing: the checks ported from text-to-cad's printing rules.

Measured on a build123d shape as it stands on the plate (Z up) for one technology. The rules are general
practice, per technology the figure of a published design guide; a limit keyed by the technology gives no
figure for a technology no guide covers (the rule is recorded not judged). The ported rules: the minimum
wall, the minimum round hole (and the smallest one that stays round), the minimum pin, a knife edge, the
build volume fit and FDM's horizontal round hole. Rules that need measurement this engine does not make
(overhangs, bridges, trapped volumes, warp and stair-stepping) are listed in the note, not run.
"""

from __future__ import annotations

from typing import Any

from . import geometry as geo
from .rules import OWN, Rule, Source, check_rule, result

__all__ = ["TECHNOLOGIES", "BUILD_VOLUMES", "DEFAULT_ANGLE", "DEFAULT_LAYER", "check"]

TECHNOLOGIES = ("fdm", "sls", "sla", "mjf", "pbf")
#: The overhang angle (from horizontal) each technology counts as needing support when none is given.
DEFAULT_ANGLE = {"fdm": 45.0, "sla": 19.0, "sls": 0.0, "mjf": 0.0, "pbf": 45.0}
#: The layer height each technology's stair-stepping is measured with when none is given, mm.
DEFAULT_LAYER = {"fdm": 0.2, "sla": 0.1, "sls": 0.1, "mjf": 0.08, "pbf": 0.03}
#: A typical machine per technology, mm: the build volume the fit is measured against when none is given.
BUILD_VOLUMES = {
    "fdm": (200.0, 200.0, 200.0),
    "sla": (145.0, 145.0, 175.0),
    "sls": (300.0, 300.0, 300.0),
    "mjf": (380.0, 285.0, 380.0),
    "pbf": (250.0, 150.0, 150.0),
}
#: The largest machine the same page lists per technology, mm: over it, in every orientation, no machine of
#: the technology makes the part.
LARGEST_VOLUMES = {
    "fdm": (900.0, 600.0, 900.0),
    "sla": (1500.0, 750.0, 500.0),
    "sls": (750.0, 550.0, 550.0),
    "mjf": (380.0, 285.0, 380.0),
    "pbf": (500.0, 280.0, 360.0),
}
#: FDM's horizontal round holes print unsupported up to this diameter, mm (cad's own threshold).
HORIZONTAL_HOLE_MM = 10.0
KNIFE_DEG = 45.0

_HUBS = Source(
    "hubs",
    "Protolabs Network (Hubs)",
    "3D printing design guides",
    "https://www.hubs.com/knowledge-base/",
)

#: The unsupported-wall minimum per technology (a wall joined to the part on one side or none), mm.
WALL_FREE = {"fdm": 0.8, "sla": 1.0, "sls": 1.0, "mjf": 1.0, "pbf": 0.8}
#: The hole diameter per technology: below it the hole closes off (error) or loses its shape (warning), mm.
HOLE_ERROR = {"sla": 0.5, "sls": 1.5, "pbf": 1.5}
HOLE_WARNING = {"fdm": 1.0, "sla": 0.8}
#: The pin diameter per technology: below it a pin is not made, mm.
PIN = {"fdm": 1.0, "sla": 0.5, "sls": 0.8, "mjf": 0.5, "pbf": 0.6}

_WALL = Rule(
    "printing.wall",
    "wall_thickness",
    "thickness_mm",
    "min",
    WALL_FREE,
    "mm",
    "wall thickness",
    _HUBS,
    severity="error",
    by="technology",
    note="the unsupported minimum (a wall joined on two or more sides takes a thinner one), Hubs's "
    "thin-walls guide; whether a wall is supported is not read here, so it is judged as free",
    fix="thicken the wall, or join it to the part on a second side",
)
_HOLE = Rule(
    "printing.hole_diameter",
    "holes",
    "diameter_mm",
    "min",
    HOLE_ERROR,
    "mm",
    "hole diameter",
    _HUBS,
    severity="error",
    by="technology",
    fix="open the hole, or drill it after printing",
)
_HOLE_WARN = Rule(
    "printing.hole_diameter",
    "holes",
    "diameter_mm",
    "min",
    HOLE_WARNING,
    "mm",
    "hole diameter",
    _HUBS,
    severity="warning",
    by="technology",
    fix="open the hole, or turn it vertical: a small round hole closes off or loses its shape",
)
_PIN = Rule(
    "printing.pin_diameter",
    "pins",
    "diameter_mm",
    "min",
    PIN,
    "mm",
    "pin diameter",
    _HUBS,
    severity="warning",
    by="technology",
    fix="thicken the pin",
)
_FIT_GIVEN = Rule(
    "printing.build_volume",
    "build_volume",
    "fill_ratio",
    "max",
    1.0,
    "ratio",
    "part size over the build volume (the best orientation)",
    _HUBS,
    severity="error",
    fix="split the part, or print it on a larger machine",
)
_FIT_TYPICAL = Rule(
    "printing.build_volume",
    "build_volume",
    "fill_ratio",
    "max",
    1.0,
    "ratio",
    "part size over an assumed typical machine (the best orientation)",
    _HUBS,
    severity="warning",
    by="technology",
    fix="give the machine it prints on (build_volume XxYxZ), or split the part",
)
_FIT_LARGEST = Rule(
    "printing.build_volume",
    "build_volume",
    "largest_fill_ratio",
    "max",
    1.0,
    "ratio",
    "part size over the largest machine listed (the best orientation)",
    _HUBS,
    severity="error",
    fix="split the part into pieces a machine holds, or check the model's units",
)
_KNIFE = Rule(
    "printing.knife_edge",
    "knife_edges",
    "thickness_mm",
    "min",
    WALL_FREE,
    "mm",
    "material at a knife edge (a convex edge under 45 deg)",
    OWN,
    severity="warning",
    by="technology",
    note="the material thins to nothing at an acute edge: judged against the "
    "unsupported-wall minimum; the tip prints rounded",
    fix="blunt it, or open its angle to 45 deg or more",
)
_HORIZONTAL_HOLE = Rule(
    "printing.horizontal_hole",
    "holes",
    "diameter_mm",
    "max",
    HORIZONTAL_HOLE_MM,
    "mm",
    "horizontal round hole diameter",
    OWN,
    severity="warning",
    by="technology",
    note="cad's own threshold: Hubs gives no figure, only that a horizontal hole's support "
    "is hard to remove",
    fix="give it a teardrop or flat top, or turn the part",
)

SOURCE_LIST = (
    Source(
        "hubs-thin-walls",
        "Protolabs Network (Hubs)",
        "DFM tips for 3D printed parts with thin walls",
    ),
    Source("hubs-sla", "Protolabs Network (Hubs)", "How to design parts for SLA 3D printing"),
)


def _fit_ratio(part: tuple[float, float, float], volume: tuple[float, float, float]) -> float:
    """The largest part side over the matching volume side, both sorted longest first: over 1 does not fit."""
    part_sorted = sorted(part, reverse=True)
    volume_sorted = sorted(volume, reverse=True)
    return max(p / v for p, v in zip(part_sorted, volume_sorted))


def check(shape: Any, **options: Any) -> dict[str, Any]:
    """The printing checks on ``shape`` (see the module)."""
    technology = str(options.get("technology", "fdm")).lower()
    build_volume = options.get("build_volume")
    nozzle = options.get("nozzle")
    layer_height = options.get("layer_height")
    if technology not in TECHNOLOGIES:
        raise ValueError(f"technology is one of {', '.join(TECHNOLOGIES)}, not {technology!r}")
    if isinstance(build_volume, str):
        build_volume = tuple(
            float(part) for part in build_volume.replace("x", ",").replace("X", ",").split(",")
        )
    normalized = {
        "technology": technology,
        "build_volume": list(build_volume) if build_volume else None,
        "nozzle": float(nozzle) if nozzle is not None else None,
        "layer_height": float(layer_height) if layer_height is not None else None,
    }
    context = {"technology": technology}

    if not geo.is_measurable(shape):
        return result(
            "printing",
            [],
            {},
            normalized,
            "the shape could not be measured (no faces or no volume)",
            checked=False,
        )

    findings: list[dict[str, Any]] = []
    size = geo.bbox_size(shape)
    wall = geo.min_wall(shape)
    holes = geo.holes(shape)
    knife = geo.knife_edges(shape, KNIFE_DEG)
    measurements: dict[str, Any] = {
        "bbox_mm": list(size),
        "diagonal_mm": round(geo.diagonal(shape), 4),
        "min_wall_mm": wall,
        "hole_count": len(holes),
        "knife_edge_count": len(knife),
    }
    judged: list[str] = []

    if wall is not None:
        found = check_rule(_WALL, wall, context)
        judged.append("printing.wall")
        if found:
            findings.append(found)

    if holes:
        smallest = min(holes, key=lambda hole: hole["diameter_mm"])
        refs = [hole["index"] for hole in holes]
        for rule in (_HOLE, _HOLE_WARN):
            found = check_rule(rule, smallest["diameter_mm"], context, refs=refs)
            if found:
                findings.append(found)
        judged.append("printing.hole_diameter")
        horizontal = [hole for hole in holes if abs(hole["axis"][2]) < 0.5]
        if horizontal:
            widest = max(hole["diameter_mm"] for hole in horizontal)
            found = check_rule(
                _HORIZONTAL_HOLE, widest, context, refs=[hole["index"] for hole in horizontal]
            )
            if found:
                findings.append(found)
            judged.append("printing.horizontal_hole")

    pins = [cyl for cyl in geo.cylindrical_faces(shape) if not cyl["internal"]]
    if pins:
        smallest_pin = min(cyl["diameter_mm"] for cyl in pins)
        found = check_rule(_PIN, smallest_pin, context, refs=[cyl["index"] for cyl in pins])
        if found:
            findings.append(found)
        judged.append("printing.pin_diameter")

    for edge in knife:
        found = check_rule(_KNIFE, 0.0, context, refs=[edge["xyz"]])
        if found:
            findings.append(found)
    if knife:
        judged.append("printing.knife_edge")

    volume = tuple(build_volume) if build_volume else None
    ratio_part = None
    if volume:
        ratio_part = _fit_ratio(size, volume)
        measurements["build_volume_mm"] = list(volume)
        measurements["fill_ratio"] = round(ratio_part, 4)
        found = check_rule(_FIT_GIVEN, ratio_part, context) if ratio_part > 1.0 else None
        if found:
            findings.append(found)
        judged.append("printing.build_volume")
    else:
        typical = BUILD_VOLUMES[technology]
        largest = LARGEST_VOLUMES[technology]
        ratio = _fit_ratio(size, typical)
        ratio_largest = _fit_ratio(size, largest)
        measurements["assumed_build_volume_mm"] = list(typical)
        measurements["fill_ratio"] = round(ratio, 4)
        measurements["largest_fill_ratio"] = round(ratio_largest, 4)
        found = check_rule(_FIT_LARGEST, ratio_largest, context) if ratio_largest > 1.0 else None
        if found:
            findings.append(found)
        else:
            found = check_rule(_FIT_TYPICAL, ratio, context) if ratio > 1.0 else None
            if found:
                findings.append(found)
        judged.append("printing.build_volume")

    note = (
        "judged: "
        + ", ".join(dict.fromkeys(judged))
        + ". Not judged: overhangs, bridges, cantilevers, "
        "trapped volumes and escape holes, clearances and gaps between parts, warping, stair-stepping and "
        "sections (these need overhang, ray and multi-body measurements this engine does not make); a "
        "printer's own build volume is assumed where none is given."
    )
    return result("printing", findings, measurements, normalized, note)
