"""CNC machining: the checks ported from text-to-cad's milling rules.

Measured on exact geometry (a build123d B-rep). The rules are general practice: a published design guide's
number where it states one, a feasibility floor of the project's own where none does. The ported rules: wall
thickness, the internal corner radius (a sharp vertical corner no round tool makes, and the smallest tool's
radius), hole diameter and depth, a knife edge, the part's size and a stock it does not fit. Rules that need
tool-access or setup analysis (undercuts, pockets' depth-to-width, slitting saws, tall features, threads,
enclosed voids and turning) are listed in the note, not run.
"""

from __future__ import annotations

from typing import Any

from . import geometry as geo
from . import materials
from .rules import OWN, Rule, Source, check_rule, result

__all__ = ["check"]

#: Without ``tools``, the smallest tool there is, for holes, slots and corners alike (Hubs's minimum hole
#: diameter, "Feasible: 0.05 mm"): the project's own floor for a slot and a corner.
TOOL_FLOOR_MM = 0.05
#: Under this a hole warns: the guide's holes, "Feasible: any diameter larger than 1 mm".
MICRO_TOOL_MM = 1.0
#: The deepest hole the guide calls feasible, in its diameters ("Feasible: 40 times nominal diameter").
HOLE_REACH = 40.0
#: End mills typically cut to this many diameters deep (the guide's "3 to 4 times their diameter").
POCKET_REACH = 4.0
#: The largest part the cited network's mills take, mm ("2000 x 1500 x 200 mm").
PART_SIZE_MM = 2000.0

_HUBS = Source(
    "hubs-cnc",
    "Protolabs Network (Hubs)",
    "How to design parts for CNC machining",
    "https://www.hubs.com/knowledge-base/how-design-parts-cnc-machining/",
)
_HUBS_SERVICE = Source(
    "hubs-cnc-service", "Protolabs Network (Hubs)", "CNC machining service: maximum part size"
)
_FICTIV = Source("fictiv-cnc", "Fictiv", "CNC machining design guide")
_FLOOR_NOTE = (
    "cad's own floor: the smallest tool the cited guide calls feasible, said there of a hole (Hubs, "
    'minimum hole diameter: "Feasible: 0.05 mm (0.005 inches)"), held for a slot and a corner too'
)

_WALL = Rule(
    "cnc.wall_thickness",
    "walls",
    "thickness_mm",
    "min",
    {"metal": 0.5, "plastic": 1.0},
    "mm",
    "wall thickness",
    _HUBS,
    severity="error",
    by="wall_class",
    note="feasible minimum walls: 0.5 mm metal, 1.0 mm plastic",
    fix="thicken the wall",
)
_WALL_RECOMMENDED = Rule(
    "cnc.wall_thickness_recommended",
    "walls",
    "thickness_mm",
    "min",
    {"metal": 0.8, "plastic": 1.5},
    "mm",
    "wall thickness",
    _HUBS,
    severity="warning",
    by="wall_class",
    note="recommended minimum walls: 0.8 mm metal, 1.5 mm plastic",
    fix="thicken the wall",
)
_CORNER_SHARP = Rule(
    "cnc.internal_corner_sharp",
    "internal_corners",
    "radius_mm",
    "min",
    TOOL_FLOOR_MM / 2.0,
    "mm",
    "sharp vertical corner radius (no round tool makes it)",
    OWN,
    severity="error",
    note=_FLOOR_NOTE + "; every CNC tool is round, so an internal vertical edge always has a "
    "radius",
    fix="give it a radius of 1.25 mm or more, a dog-bone relief, or plan EDM",
)
_CORNER_RADIUS = Rule(
    "cnc.internal_corner_radius",
    "internal_corners",
    "radius_mm",
    "min",
    0.5,
    "mm",
    "internal corner radius",
    _HUBS,
    severity="error",
    note="a corner tighter than the smallest end mill's radius is not cut by it; half the "
    "smallest tool given",
    fix="radius the corner to at least half the smallest tool's diameter, or add a smaller tool",
)
_HOLE = Rule(
    "cnc.hole_diameter",
    "holes",
    "diameter_mm",
    "min",
    TOOL_FLOOR_MM,
    "mm",
    "hole diameter",
    _HUBS,
    severity="error",
    note='minimum hole diameter "Feasible: 0.05 mm (0.005 inches)"',
    fix="make the hole at least 0.05 mm; 1 mm or more is no micro drill's",
)
_HOLE_SMALL = Rule(
    "cnc.hole_diameter_small",
    "holes",
    "diameter_mm",
    "min",
    MICRO_TOOL_MM,
    "mm",
    "hole diameter",
    _HUBS,
    severity="warning",
    note='holes, diameter: "Feasible: any diameter larger than 1 mm"',
    fix="make the hole 1 mm or more: a smaller one is micro-drilled",
)
_HOLE_DEPTH = Rule(
    "cnc.hole_depth",
    "holes",
    "depth_to_diameter",
    "max",
    POCKET_REACH,
    "ratio",
    "hole depth to diameter",
    _HUBS,
    severity="warning",
    note="recommended hole depth: 4x the nominal diameter",
    fix="limit the depth to 4 diameters, or widen the hole",
)
_HOLE_DEPTH_LIMIT = Rule(
    "cnc.hole_depth_limit",
    "holes",
    "depth_to_diameter",
    "max",
    HOLE_REACH,
    "ratio",
    "hole depth to diameter",
    _HUBS,
    severity="error",
    note="feasible maximum hole depth: 40x the diameter",
    fix="no drill reaches this: shorten or widen the hole",
)
_KNIFE = Rule(
    "cnc.knife_edge",
    "knife_edges",
    "thickness_mm",
    "min",
    {"metal": 0.5, "plastic": 1.0},
    "mm",
    "material at a knife edge (a convex edge under 45 deg)",
    _HUBS,
    severity="warning",
    by="wall_class",
    note="the material thins to nothing at an acute convex edge: judged against the feasible wall",
    fix="blunt it, or open its angle to 45 deg or more",
)
_PART_SIZE = Rule(
    "cnc.part_size",
    "stock",
    "length_mm",
    "max",
    PART_SIZE_MM,
    "mm",
    "the part's longest side",
    _HUBS_SERVICE,
    severity="warning",
    note='maximum part size, "3-axis CNC milling": "2000 x 1500 x 200 mm"',
    fix="few shops mill a part this long: split it, or name the shop and its machine",
)


def _tools(value: Any) -> tuple[float, ...] | None:
    """``"3,6,10"`` or ``[3, 6, 10]``: end mill diameters in mm, smallest first; None for none given."""
    if value is None:
        return None
    if isinstance(value, str):
        values = tuple(sorted(float(part) for part in value.split(",") if part.strip()))
    else:
        values = tuple(sorted(float(part) for part in value))
    if not values or not all(item > 0 for item in values):
        raise ValueError(f"tools is end mill diameters in millimetres (3,6,10), not {value!r}")
    return values


def check(shape: Any, **options: Any) -> dict[str, Any]:
    """The CNC checks on ``shape`` (see the module)."""
    material = materials.resolve(options.get("material"))
    wall_class = materials.material_class(material) or "metal"
    tools = _tools(options.get("tools"))
    axes = int(options.get("axes", 3))
    turning = bool(options.get("turning", False))
    stock = options.get("stock")
    if isinstance(stock, str):
        stock = tuple(float(part) for part in stock.replace("x", ",").replace("X", ",").split(","))
    normalized = {
        "material": material,
        "tools": list(tools) if tools else None,
        "axes": axes,
        "turning": turning,
        "stock": list(stock) if stock else None,
    }
    context = {
        "wall_class": wall_class,
        "material_class": materials.material_class(material),
        "min_tool_mm": tools[0] if tools else None,
    }

    if not geo.is_measurable(shape):
        return result(
            "cnc",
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
    corners = geo.internal_corners(shape)
    knife = geo.knife_edges(shape)
    measurements: dict[str, Any] = {
        "bbox_mm": list(size),
        "min_wall_mm": wall,
        "hole_count": len(holes),
        "internal_corner_count": len(corners),
        "knife_edge_count": len(knife),
        "material_class": materials.material_class(material),
        "wall_class": wall_class,
    }
    judged: list[str] = []

    if wall is not None:
        for rule in (_WALL, _WALL_RECOMMENDED):
            found = check_rule(rule, wall, context)
            if found:
                findings.append(found)
        judged.append("cnc.wall_thickness")

    sharp = [corner for corner in corners if corner["sharp"]]
    if sharp:
        found = check_rule(_CORNER_SHARP, 0.0, context, refs=[corner["xyz"] for corner in sharp])
        if found:
            findings.append(found)
        judged.append("cnc.internal_corner_sharp")
    if corners:
        if tools:
            limit = 0.5 * tools[0]
            worst = min(corners, key=lambda corner: corner["radius_mm"])
            found = check_rule(
                Rule(
                    _CORNER_RADIUS.id,
                    _CORNER_RADIUS.family,
                    _CORNER_RADIUS.field,
                    _CORNER_RADIUS.op,
                    limit,
                    _CORNER_RADIUS.unit,
                    _CORNER_RADIUS.what,
                    _CORNER_RADIUS.source,
                    severity=_CORNER_RADIUS.severity,
                    note=_CORNER_RADIUS.note,
                    fix=_CORNER_RADIUS.fix,
                ),
                worst["radius_mm"],
                context,
                refs=[worst["xyz"]],
            )
            if found:
                findings.append(found)
        judged.append("cnc.internal_corner_radius")

    if holes:
        smallest = min(holes, key=lambda hole: hole["diameter_mm"])
        refs = [hole["index"] for hole in holes]
        for rule in (_HOLE, _HOLE_SMALL):
            found = check_rule(rule, smallest["diameter_mm"], context, refs=refs)
            if found:
                findings.append(found)
        deepest = max(holes, key=lambda hole: hole["depth_to_diameter"] or 0.0)
        for rule in (_HOLE_DEPTH, _HOLE_DEPTH_LIMIT):
            found = check_rule(rule, deepest["depth_to_diameter"], context, refs=[deepest["index"]])
            if found:
                findings.append(found)
        judged.append("cnc.hole_diameter")
        judged.append("cnc.hole_depth")

    for edge in knife:
        found = check_rule(_KNIFE, 0.0, context, refs=[edge["xyz"]])
        if found:
            findings.append(found)
    if knife:
        judged.append("cnc.knife_edge")

    longest = max(size)
    found = check_rule(_PART_SIZE, longest, context)
    if found:
        findings.append(found)
    judged.append("cnc.part_size")

    if stock:
        measurements["stock_mm"] = list(stock)
        fits = all(
            part <= box
            for part, box in zip(sorted(size, reverse=True), sorted(stock, reverse=True))
        )
        if not fits:
            findings.append(
                {
                    "code": "cnc.stock_too_small",
                    "severity": "error",
                    "message": f"the part ({' x '.join(f'{side:g}' for side in size)} mm) does not fit "
                    f"the stock ({' x '.join(f'{side:g}' for side in stock)} mm)",
                    "refs": None,
                    "value": None,
                    "limit": None,
                    "unit": "mm",
                    "source": "cad",
                }
            )
        judged.append("cnc.stock_too_small")

    if material is None:
        findings.append(
            {
                "code": "cnc.material_assumed",
                "severity": "info",
                "message": "no material given: walls are judged by a metal's limits, the laxer ones",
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
        + ". Not judged: pocket and slot depth-to-width, tool "
        "access and undercuts, setups and approach directions, threads, counterbores, enclosed voids, tall "
        "thin features and turning (these need feature-recognition and tool-access measurements this engine "
        "does not make)"
        + (
            ""
            if tools
            else "; cnc.internal_corner_radius needs tools (give --tools) and was skipped"
        )
    )
    return result("cnc", findings, measurements, normalized, note)
