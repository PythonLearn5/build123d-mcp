"""Visual material presets: a material name -> display colour + PBR look for 3D export/viewer.

Two distinct "material" concerns live in this repo and must stay separate:

- ``dfm.materials`` and ``tools.measure._DENSITIES`` — manufacturing + mass
  (material class, wall limits, density).
- THIS module — how a part *looks*: an sRGB display colour plus metallic/roughness,
  consumed by the glb/obj encoders and the live viewer so a rendered part reads as the
  engineering material it is (carbon steel is grey-metal, aluminium brighter, plastic
  matte). These are display conventions, not measured optics; the goal is "the same part
  is the same colour/sheen everywhere" — viewer == export == ModelAgent report.

The family/PBR/finish tables are adapted from modelagent's ``material_look.py``
(``_FAMILY_PBR`` + ``_FINISH``) so an assembly exported from MCP matches the colour the
downstream report shows.

A resolved "look" is a plain dict::

    {"name": "45#steel", "rgb": (180, 180, 180),
     "metallic": 0.85, "roughness": 0.38, "color_hex": "#b4b4b4"}

where ``rgb`` is 0-255 sRGB. ``encode_glb`` converts it to glTF's linear
``baseColorFactor``. ``tools.export`` reads the look stashed on a shape by
``set_material`` (``shape._mcp_look``) so per-part colours survive into the file.
"""

from __future__ import annotations

__all__ = ["DEFAULT_LOOK", "get_look", "normalize", "look_from_shape", "srgb_to_linear"]

# Material family -> (display sRGB 0-255, metallic, roughness). Values are engineering
# display conventions (albedo of the raw machined surface), not optical measurements.
# The steel grey is deliberately neutral (R == G == B): a viewer's cool key light already
# pushes a part blue-grey, so the old 10/255 blue bias in its albedo read as lavender.
_FAMILY: dict[str, tuple[tuple[int, int, int], float, float]] = {
    "steel": ((180, 180, 180), 0.85, 0.38),  # 碳钢 / 合金钢 / 铸铁
    "stainless": ((200, 200, 205), 0.90, 0.25),  # 不锈钢
    "aluminum": ((210, 212, 215), 0.85, 0.32),  # 铝合金
    "copper": ((184, 115, 51), 0.95, 0.28),  # 铜 / 青铜
    "brass": ((201, 162, 75), 0.95, 0.26),  # 黄铜
    "titanium": ((178, 174, 168), 0.80, 0.30),  # 钛合金
    "plastic": ((230, 230, 225), 0.00, 0.50),  # 通用塑料
}

# Canonical name -> family. Names are the lookup keys (matched case-insensitively);
# aliases give the common spellings, including Chinese grade codes so modelagent-style
# prompts resolve without a separate table.
_FAMILY_OF: dict[str, str] = {
    "steel": "steel",
    "carbon_steel": "steel",
    "mild_steel": "steel",
    "45": "steel",
    "45steel": "steel",
    "q235": "steel",
    "40cr": "steel",
    "42crmo": "steel",
    "gcr15": "steel",
    "cast_iron": "steel",
    "stainless": "stainless",
    "stainless_steel": "stainless",
    "304": "stainless",
    "316": "stainless",
    "316l": "stainless",
    "sus304": "stainless",
    "aluminum": "aluminum",
    "aluminium": "aluminum",
    "al": "aluminum",
    "6061": "aluminum",
    "6063": "aluminum",
    "7075": "aluminum",
    "copper": "copper",
    "bronze": "copper",
    "brass": "brass",
    "h62": "brass",
    "titanium": "titanium",
    "ti": "titanium",
    "tc4": "titanium",
    "abs": "plastic",
    "nylon": "plastic",
    "pa": "plastic",
    "pa6": "plastic",
    "pa66": "plastic",
    "pom": "plastic",
    "delrin": "plastic",
    "pc": "plastic",
    "peek": "plastic",
    "ptfe": "plastic",
    "pmma": "plastic",
    "acrylic": "plastic",
    "pla": "plastic",
    "petg": "plastic",
    "plastic": "plastic",
}

# Chinese / numeric grade spellings -> canonical English key. Matched first on the raw
# (stripped) input so "45#钢" reaches "45". Longer keys are checked before substrings.
_GRADE_ALIAS: tuple[tuple[str, str], ...] = (
    ("不锈钢", "stainless"),
    ("铝合金", "aluminum"),
    ("钛合金", "titanium"),
    ("黄铜", "brass"),
    ("青铜", "copper"),
    ("铸铁", "cast_iron"),
    ("碳钢", "carbon_steel"),
    ("尼龙", "nylon"),
    ("塑料", "plastic"),
    ("45#", "45"),
    ("45钢", "45"),
    ("304", "304"),
    ("316", "316"),
    ("6061", "6061"),
    ("7075", "7075"),
    ("tc4", "tc4"),
)

# Surface finish -> (rgb multiplier, metallic override or None, roughness override or None).
# The first matching keyword wins, mirroring modelagent's precedence.
_FINISH: tuple[tuple[tuple[str, ...], tuple[float, float | None, float | None]], ...] = (
    (("镀铬", "镜面", "抛光", "chrome", "polished", "mirror"), (1.05, 0.95, 0.12)),
    (("发黑", "发蓝", "氧化", "black_oxide", "blackening"), (0.35, None, 0.46)),
    (("喷塑", "喷漆", "涂装", "powder", "painted", "paint"), (1.0, 0.0, 0.62)),
    (("阳极氧化", "anodized", "anodise"), (1.0, 0.30, 0.45)),
    (("拉丝", "brushed", "hairline"), (1.0, None, 0.30)),
    (("镀镍", "镀锡", "nickel", "tin"), (1.02, 0.90, 0.26)),
    (("镀锌", "galvan"), (1.0, 0.80, 0.40)),
    (("磷化", "钝化", "passivat", "phosphat"), (0.85, None, 0.48)),
    (("调质", "淬火", "回火", "渗碳", "氮化", "quenched", "tempered"), (0.94, None, 0.35)),
)


def _hex(rgb: tuple[int, int, int]) -> str:
    """``(180, 180, 180)`` -> ``"#b4b4b4"``, the spelling every consumer below stores."""
    r, g, b = rgb
    return f"#{r:02x}{g:02x}{b:02x}"


DEFAULT_LOOK: dict = {
    "name": "steel",
    "rgb": _FAMILY["steel"][0],
    "metallic": _FAMILY["steel"][1],
    "roughness": _FAMILY["steel"][2],
    # Derived, not a literal: the hex must track the table above.
    "color_hex": _hex(_FAMILY["steel"][0]),
}


def normalize(name: str) -> str | None:
    """Resolve a free-form material string to a canonical key in ``_FAMILY_OF``.

    Handles English keys/aliases (case-insensitive, spaces/underscores normalised) and
    Chinese / numeric grade spellings via ``_GRADE_ALIAS``. Returns None when unknown.
    """
    if not name:
        return None
    raw = name.strip()
    for token, key in _GRADE_ALIAS:
        if token in raw:
            return key
    slug = raw.lower().replace(" ", "_").replace("-", "_")
    if slug in _FAMILY_OF:
        return slug
    # tolerate a trailing "#" (e.g. "45#") and bare grade like "45#"
    if slug.endswith("#") and slug[:-1] in _FAMILY_OF:
        return slug[:-1]
    return None


def _hex_to_rgb(text: str) -> tuple[int, int, int] | None:
    # A colour literal is unambiguously "#"-prefixed; a bare "304"/"6061" is a grade
    # number, not a hex colour, so requiring the sigil keeps them out of this branch.
    t = text.strip()
    if not t.startswith("#"):
        return None
    t = t.lstrip("#")
    if len(t) == 3:
        t = "".join(ch * 2 for ch in t)
    if len(t) != 6:
        return None
    try:
        return (int(t[0:2], 16), int(t[2:4], 16), int(t[4:6], 16))
    except ValueError:
        return None


def get_look(material: str, finish: str = "") -> dict:
    """Material name (牌号 / English key / ``#rrggbb`` hex) -> resolved look dict.

    Unknown names fall back to ``DEFAULT_LOOK`` (steel) rather than erroring, so an
    export never silently loses colour. A hex literal yields a neutral-sheen look.
    ``finish`` (e.g. "镀铬"/"阳极氧化") applies the surface-treatment overrides from
    modelagent — colour multiplier + optional metallic/roughness.
    """
    text = (material or "").strip()

    hex_rgb = _hex_to_rgb(text)
    if hex_rgb is not None:
        rgb, metallic, roughness = hex_rgb, 0.20, 0.50
        name = text
    else:
        key = normalize(text)
        if key is None:
            return dict(DEFAULT_LOOK)
        rgb, metallic, roughness = _FAMILY[_FAMILY_OF[key]]
        name = text

    if finish:
        ftext = finish.strip()
        for keys, (mul, metal0, rough0) in _FINISH:
            if any(k in ftext for k in keys):
                rgb = tuple(max(0, min(255, int(round(c * mul)))) for c in rgb)  # type: ignore[assignment]
                if metal0 is not None:
                    metallic = metal0
                if rough0 is not None:
                    roughness = rough0
                break

    return {
        "name": name,
        "rgb": (int(rgb[0]), int(rgb[1]), int(rgb[2])),
        "metallic": round(float(metallic), 3),
        "roughness": round(float(roughness), 3),
        "color_hex": _hex((int(rgb[0]), int(rgb[1]), int(rgb[2]))),
    }


def srgb_to_linear(channel: float) -> float:
    """Convert one sRGB component (0-1) to linear space per the sRGB transfer curve.

    glTF ``baseColorFactor`` is linear; feeding it the raw sRGB value makes parts render
    too bright/desaturated in every spec-conformant viewer (three.js, Blender).
    """
    if channel <= 0.04045:
        return channel / 12.92
    return ((channel + 0.055) / 1.055) ** 2.4


def look_from_shape(shape) -> dict | None:
    """Return the look stashed on ``shape`` by ``set_material``, else None.

    Only the ``_mcp_look`` attribute (a plain dict) is read — a native ``shape.color``
    set without ``set_material`` carries no metallic/roughness, so it is left to the
    STEP CAF path and not re-encoded here.
    """
    look = getattr(shape, "_mcp_look", None)
    return look if isinstance(look, dict) else None
