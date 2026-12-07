"""Sheet metal, cut and bent: the checks ported from text-to-cad's sheet rules.

Measured on exact geometry (a build123d B-rep). The part's gauge (its thinnest wall) is the sheet's thickness and
the rules that scale with a thickness scale by it, or by the stock's where ``thickness`` gives one. The ported
rules: the thickness range (a recommended minimum and maximum, and cad's own plate floor), one thickness
throughout, the minimum round hole (the thickness), the bend radius (at least the thickness, and no more than a
brake forms in one hit) and the part against a standard sheet and the largest plate there is. Rules that need a
bend's flange, a hole's distance to an edge or a bend, the notches, tabs, hems, reliefs and webs of a formed
part, or an unfolded flat pattern and a cut file, are listed in the note, not run.
"""

from __future__ import annotations

import dataclasses
from typing import Any

from . import geometry as geo
from .rules import OWN, Rule, Source, check_rule, result

__all__ = ["DEFAULT_SHEET", "LARGEST_PLATE", "PLATE_MM", "check"]

#: Past this a part is plate, no sheet shop's work (mm): cad's own floor, an inch. Sheet lasers and press brakes
#: in general service stop near an inch of steel; thicker plate is flame-, plasma- or waterjet-cut and machined.
PLATE_MM = 25.4
#: The largest standard blank a flat pattern is cut from where no ``sheet_size`` names the shop's (long x short,
#: mm): a 5 x 10 ft sheet, the largest of the standard sizes (4 x 8, 4 x 10, 5 x 10 ft).
DEFAULT_SHEET = (3048.0, 1524.0)
#: The largest plate there is where no ``sheet_size`` names the shop's (long x short, mm): cad's own floor, a
#: 10 x 40 ft plate, the largest steel mills and service centres stock. A flat larger is cut from no one plate.
LARGEST_PLATE = (12192.0, 3048.0)
#: An inside radius past this many thicknesses is no one hit of a brake's punch (cad's own line: air bending
#: forms a few thicknesses; a larger one is bump-formed or rolled).
BRAKE_RADIUS_T = 10.0

_HUBS = Source(
    "hubs-sheet",
    "Protolabs Network (Hubs)",
    "Sheet metal fabrication design guide",
    "https://www.hubs.com/guides/sheet-metal-fabrication/",
)
_PROTOLABS = Source(
    "protolabs-sheet",
    "Protolabs",
    "Sheet metal fabrication design guidelines",
    "https://www.protolabs.com/services/sheet-metal-fabrication/design-guidelines/",
)
_XOMETRY = Source(
    "xometry-sheet",
    "Xometry",
    "Sheet metal fabrication design guideline",
    "https://www.xometry.com/capabilities/sheet-metal-fabrication/",
)

#: One thickness throughout: a face whose opposite face is not the gauge across (a boss, a pocket, a second
#: layer). A rule of the project's own framing, judged against a share of the gauge (see ``_SPREAD_SHARE``).
_SPREAD_SHARE = 0.1
_SPREAD_FLOOR_MM = 0.05

_UNIFORM = Rule(
    "sheet.uniform_thickness",
    "thickness",
    "spread_mm",
    "max",
    0.0,
    "mm",
    "departure from one thickness (the thickest sheet face over the gauge)",
    _PROTOLABS,
    severity="warning",
    fix="make the part one thickness throughout: a boss, a pocket or a doubled "
    "layer is not one sheet",
)
_THICKNESS_MIN = Rule(
    "sheet.thickness_min",
    "parts",
    "thickness_mm",
    "min",
    0.5,
    "mm",
    "sheet thickness",
    _HUBS,
    severity="warning",
    note="recommended: at least 0.5 mm",
    fix="use sheet at least 0.5 mm thick",
)
_THICKNESS_MAX_BENT = Rule(
    "sheet.thickness_max",
    "parts",
    "thickness_mm",
    "max",
    6.0,
    "mm",
    "sheet thickness",
    _HUBS,
    severity="warning",
    note="recommended for bending: 0.5 to 6 mm",
    fix="bend sheet no thicker than 6 mm",
)
_THICKNESS_MAX_CUT = Rule(
    "sheet.thickness_max",
    "parts",
    "thickness_mm",
    "max",
    10.0,
    "mm",
    "sheet thickness",
    _HUBS,
    severity="warning",
    note="recommended for laser cutting: 0.5 to 10 mm",
    fix="laser cut sheet no thicker than 10 mm",
)
_THICKNESS_LIMIT = Rule(
    "sheet.thickness_limit",
    "parts",
    "thickness_mm",
    "max",
    PLATE_MM,
    "mm",
    "sheet thickness",
    OWN,
    severity="error",
    note="cad's own floor: sheet lasers and press brakes in general service stop near an inch "
    "(25.4 mm) of steel; thicker plate is cut and machined",
    fix="plate over 25.4 mm is not cut on a sheet laser or bent on a press brake: check it as a "
    "machined part (--process cnc)",
)
_BEND_RADIUS = Rule(
    "sheet.bend_radius",
    "bends",
    "inside_radius_mm",
    "min",
    1.0,
    "mm",
    "inside bend radius",
    _PROTOLABS,
    severity="warning",
    fix="open the inside radius to at least the thickness",
)
_BEND_RADIUS_MAX = Rule(
    "sheet.bend_radius_max",
    "bends",
    "radius_to_thickness",
    "max",
    BRAKE_RADIUS_T,
    "ratio",
    "inside bend radius over the thickness",
    OWN,
    severity="warning",
    note="cad's own line: air bending forms a radius of a few thicknesses in one hit; a "
    "larger one is bump-formed or rolled, at more cost",
    fix="a radius this large is bump-formed or rolled, not bent in one hit: confirm it with the "
    "shop, or bend it at a few thicknesses",
)
_FLAT_LENGTH = Rule(
    "sheet.flat_length",
    "parts",
    "flat_length_mm",
    "max",
    DEFAULT_SHEET[0],
    "mm",
    "the part's long side over the standard sheet assumed",
    _XOMETRY,
    severity="warning",
    note="standard blanks run to 5 x 10 ft (1524 x 3048 mm) unless sheet_size names the shop's",
    fix="split the part or nest it on a larger sheet: give sheet_size",
)
_FLAT_WIDTH = Rule(
    "sheet.flat_width",
    "parts",
    "flat_width_mm",
    "max",
    DEFAULT_SHEET[1],
    "mm",
    "the part's short side over the standard sheet assumed",
    _XOMETRY,
    severity="warning",
    note="standard blanks run to 5 x 10 ft (1524 x 3048 mm) unless sheet_size names the shop's",
    fix="split the part: give sheet_size",
)
_FLAT_LENGTH_LIMIT = Rule(
    "sheet.flat_length_limit",
    "parts",
    "flat_length_mm",
    "max",
    LARGEST_PLATE[0],
    "mm",
    "the part's long side over the largest plate",
    OWN,
    severity="error",
    note="cad's own floor: a 10 x 40 ft plate (3048 x 12192 mm) is the largest plate stocked",
    fix="no stock plate is longer than 12192 mm: split the part, or check the model's units",
)
_FLAT_WIDTH_LIMIT = Rule(
    "sheet.flat_width_limit",
    "parts",
    "flat_width_mm",
    "max",
    LARGEST_PLATE[1],
    "mm",
    "the part's short side over the largest plate",
    OWN,
    severity="error",
    note="cad's own floor: a 10 x 40 ft plate (3048 x 12192 mm) is the largest plate stocked",
    fix="no stock plate is wider than 3048 mm: split the part, or check the model's units",
)


def _limited(rule: Rule, limit: float, severity: str | None = None) -> Rule:
    """``rule`` with its limit (and severity) the figure measured here."""
    return dataclasses.replace(rule, limit=limit, severity=severity or rule.severity)


def _sheet_size(value: Any) -> tuple[float, float] | None:
    if value is None:
        return None
    if isinstance(value, str):
        parts = [
            part for part in value.replace("x", ",").replace("X", ",").split(",") if part.strip()
        ]
        values = tuple(float(part) for part in parts)
    else:
        values = tuple(float(part) for part in value)
    if len(values) != 2 or not all(part > 0 for part in values):
        raise ValueError(
            f"sheet_size is two lengths in millimetres, X x Y (1219x2438), not {value!r}"
        )
    return (max(values), min(values))


def check(shape: Any, **options: Any) -> dict[str, Any]:
    """The sheet metal checks on ``shape`` (see the module)."""
    given = options.get("thickness")
    sheet_size = _sheet_size(options.get("sheet_size"))
    normalized = {
        "thickness": float(given) if given is not None else None,
        "sheet_size": list(sheet_size) if sheet_size else None,
    }
    if not geo.is_measurable(shape):
        return result(
            "sheet",
            [],
            {},
            normalized,
            "the shape could not be measured (no faces or no volume)",
            checked=False,
        )

    findings: list[dict[str, Any]] = []
    size = geo.bbox_size(shape)
    measure = geo.sheet_thickness(shape)
    gauge = float(given) if given is not None else measure["gauge_mm"]
    holes = geo.holes(shape)
    bends = geo.bends(shape, gauge)
    long_side, short_side = max(size[0], size[1]), min(size[0], size[1])
    measurements: dict[str, Any] = {
        "bbox_mm": list(size),
        "gauge_mm": measure["gauge_mm"],
        "thickness_mm": gauge,
        "thickness_spread_mm": measure["spread_mm"],
        "hole_count": len(holes),
        "bend_count": len(bends),
        "flat_length_mm": long_side,
        "flat_width_mm": short_side,
    }
    judged: list[str] = []

    if measure["spread_mm"] is not None and measure["gauge_mm"]:
        sides = sorted(size)
        if (
            sides[0] * 2.0 < sides[1]
        ):  # a flat part: a bent or boxy one has no sheet face to read its gauge across
            tolerance = max(_SPREAD_FLOOR_MM, _SPREAD_SHARE * measure["gauge_mm"])
            found = check_rule(
                _limited(_UNIFORM, tolerance),
                measure["spread_mm"],
                {},
                refs=[sample["xyz"] for sample in measure["samples"]],
            )
            if found:
                findings.append(found)
        judged.append("sheet.uniform_thickness")

    if gauge is not None:
        for rule in (
            _THICKNESS_MIN,
            _THICKNESS_MAX_BENT if bends else _THICKNESS_MAX_CUT,
            _THICKNESS_LIMIT,
        ):
            found = check_rule(rule, gauge, {})
            if found:
                findings.append(found)
        judged.append("sheet.thickness_min")
        judged.append("sheet.thickness_max")
        judged.append("sheet.thickness_limit")

        if holes:
            smallest = min(hole["diameter_mm"] for hole in holes)
            rule = _limited(
                Rule(
                    "sheet.hole_diameter",
                    "holes",
                    "diameter_mm",
                    "min",
                    gauge,
                    "mm",
                    "hole diameter",
                    _HUBS,
                    severity="warning",
                    fix="open it to at least the thickness, or drill it after cutting",
                ),
                gauge,
            )
            found = check_rule(rule, smallest, {}, refs=[hole["index"] for hole in holes])
            if found:
                findings.append(found)
            judged.append("sheet.hole_diameter")

        if bends:
            rule = _limited(_BEND_RADIUS, gauge)
            worst = min(bends, key=lambda bend: bend["inside_radius_mm"])
            found = check_rule(rule, worst["inside_radius_mm"], {}, refs=[worst["center"]])
            if found:
                findings.append(found)
            ratios = [
                (bend, bend["inside_radius_mm"] / bend["thickness_mm"])
                for bend in bends
                if bend["thickness_mm"] > 0
            ]
            if ratios:
                worst_bend, ratio = max(ratios, key=lambda pair: pair[1])
                found = check_rule(_BEND_RADIUS_MAX, ratio, {}, refs=[worst_bend["center"]])
                if found:
                    findings.append(found)
            judged.append("sheet.bend_radius")
            judged.append("sheet.bend_radius_max")

    limit_long, limit_short = sheet_size or DEFAULT_SHEET
    for rule, value in ((_FLAT_LENGTH, long_side), (_FLAT_WIDTH, short_side)):
        found = check_rule(
            _limited(rule, limit_long if rule is _FLAT_LENGTH else limit_short),
            value,
            {},
            severity="error" if sheet_size else rule.severity,
        )
        if found:
            findings.append(found)
    for rule, value in ((_FLAT_LENGTH_LIMIT, long_side), (_FLAT_WIDTH_LIMIT, short_side)):
        found = check_rule(rule, value, {})
        if found:
            findings.append(found)
    judged.append("sheet.flat_length")
    judged.append("sheet.flat_width")

    note = (
        "judged: "
        + ", ".join(dict.fromkeys(judged))
        + ". The flat pattern is not unfolded: the flat rules "
        "read the part's bounding box as a proxy and the bend rules read a bend's own radii. Not judged: "
        "hole-to-edge and hole-to-hole distances, notches and tabs, hems and curls, flange height, bend "
        "reliefs, hole-to-bend distances, webs between cuts and a cut file's contours (these need an unfolded "
        "flat pattern, bend and edge distances, and a DXF this engine does not read)"
    )
    return result("sheet", findings, measurements, normalized, note)
