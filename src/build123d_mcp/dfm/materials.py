"""Material presets: a material's name to the classes and limit tables the process rules read.

Ported from text-to-cad's ``dfm/materials.py`` and the per-resin tables of its molding rules. A material's
**class** (``metal``, ``plastic``) selects a CNC wall limit; a resin's own row selects an injection-molding
wall range and clamp factor. Names are lowercase, each with its common spellings as aliases.
"""

from __future__ import annotations

__all__ = ["CLASSES", "MATERIALS", "WALL_RANGES", "CLAMP_FACTORS", "material_class", "resolve"]

#: Each material, its class and the spellings it is also given.
MATERIALS: dict[str, tuple[str, tuple[str, ...]]] = {
    # metals
    "aluminum": (
        "metal",
        ("aluminium", "al", "6061", "6061-t6", "7075", "5052", "al6061", "al5052"),
    ),
    "steel": (
        "metal",
        (
            "mild_steel",
            "mild-steel",
            "carbon_steel",
            "1018",
            "a36",
            "cold_rolled_steel",
            "crs",
            "4130",
            "chromoly",
            "4130_chromoly",
        ),
    ),
    "stainless": (
        "metal",
        ("stainless_steel", "stainless-steel", "ss", "304", "316", "ss304", "ss316", "316l"),
    ),
    "brass": ("metal", ("c360",)),
    "copper": ("metal", ("c110", "c101")),
    "titanium": ("metal", ("ti", "ti6al4v", "ti-6al-4v", "grade5")),
    "galvanized": ("metal", ("galvanized_steel", "galvanised")),
    # plastics
    "abs": ("plastic", ()),
    "pc": ("plastic", ("polycarbonate",)),
    "pc_abs": ("plastic", ("pc-abs", "pcabs")),
    "pp": ("plastic", ("polypropylene",)),
    "pe": ("plastic", ("polyethylene",)),
    "hdpe": ("plastic", ("high_density_polyethylene",)),
    "ldpe": ("plastic", ("low_density_polyethylene",)),
    "pps": ("plastic", ("polyphenylene_sulfide",)),
    "pu": ("plastic", ("polyurethane", "pur")),
    "lft": ("plastic", ("long_fiber_reinforced", "long-fiber", "lfrt")),
    "nylon": ("plastic", ("pa", "pa6", "pa66", "pa12", "polyamide")),
    "nylon_gf": ("plastic", ("pa-gf", "glass_filled_nylon", "pa6-gf30", "nylon-gf")),
    "pom": ("plastic", ("acetal", "delrin")),
    "pmma": ("plastic", ("acrylic",)),
    "ps": ("plastic", ("polystyrene", "hips")),
    "peek": ("plastic", ()),
    "pei": ("plastic", ("ultem",)),
    "pbt": ("plastic", ()),
    "pvc": ("plastic", ()),
    "tpu": ("plastic", ("tpe", "lcp_free_tpe")),
    "pla": ("plastic", ()),
    "petg": ("plastic", ("pet",)),
    "lcp": ("plastic", ()),
    "ptfe": ("plastic", ("teflon",)),
}
CLASSES = ("metal", "plastic")
_ALIASES = {alias: name for name, (_, aliases) in MATERIALS.items() for alias in (name, *aliases)}

_IN = 25.4
#: Protolabs' recommended wall thickness by resin, in millimetres (its table, in inches, "adapted from
#: manufacturingcenter.com"): the (minimum, maximum) an injection-molded wall of the resin takes. A resin it
#: has no row for is not judged by resin and the check says so.
WALL_RANGES: dict[str, tuple[float, float]] = {
    "abs": (0.045 * _IN, 0.140 * _IN),
    "pom": (0.030 * _IN, 0.120 * _IN),
    "pmma": (0.025 * _IN, 0.500 * _IN),
    "lcp": (0.030 * _IN, 0.120 * _IN),
    "nylon": (0.030 * _IN, 0.115 * _IN),
    "pc": (0.040 * _IN, 0.150 * _IN),
    "pbt": (0.025 * _IN, 0.125 * _IN),
    "petg": (0.025 * _IN, 0.125 * _IN),
    "pe": (0.030 * _IN, 0.200 * _IN),
    "pp": (0.035 * _IN, 0.150 * _IN),
    "ps": (0.035 * _IN, 0.150 * _IN),
    "hdpe": (0.030 * _IN, 0.200 * _IN),
    "ldpe": (0.030 * _IN, 0.200 * _IN),
    "pps": (0.020 * _IN, 0.180 * _IN),
    "pu": (0.080 * _IN, 0.750 * _IN),
    "lft": (0.075 * _IN, 1.000 * _IN),
}
#: Moldminds' clamp tonnage factor by resin, US tons per square inch of projected area (its "pe" is HDPE's).
CLAMP_FACTORS: dict[str, float] = {
    "abs": 3.25,
    "pe": 2.0,
    "hdpe": 2.0,
    "ldpe": 1.5,
    "nylon": 4.5,
    "nylon_gf": 5.0,
    "pc": 4.0,
    "pp": 2.0,
    "ps": 1.5,
    "pom": 3.5,
    "tpu": 2.5,
}


def resolve(name: str | None) -> str | None:
    """The table's name for ``name`` (None for None); ``ValueError`` listing the known ones."""
    if name is None:
        return None
    found = _ALIASES.get(str(name).strip().lower().replace(" ", "_"))
    if found is None:
        raise ValueError(f"material is one of {', '.join(MATERIALS)}, not {name!r}")
    return found


def material_class(name: str | None) -> str | None:
    """``metal`` or ``plastic`` for a material the table knows, None for none."""
    resolved = resolve(name)
    return MATERIALS[resolved][0] if resolved else None
