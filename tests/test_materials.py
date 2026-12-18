"""Unit tests for the material → PBR look mapping (build123d_mcp.materials).

These are pure-data assertions on the modelagent-derived table: grade/family
keys (English + Chinese + numbered), ``#rrggbb`` hex, surface finishes, the
unknown-name fallback, and the sRGB→linear transfer curve. No geometry, no
worker, no third-party deps — runs anywhere.
"""

import pytest

from build123d_mcp.materials import (
    DEFAULT_LOOK,
    get_look,
    look_from_shape,
    normalize,
    srgb_to_linear,
)


def test_known_families_resolve_distinct_looks():
    steel = get_look("steel")
    aluminium = get_look("aluminum")
    brass = get_look("brass")
    # each carries the full resolved record
    for look in (steel, aluminium, brass):
        assert set(look) == {"name", "rgb", "metallic", "roughness", "color_hex"}
        assert look["color_hex"].startswith("#") and len(look["color_hex"]) == 7
        assert 0.0 <= look["metallic"] <= 1.0
        assert 0.0 <= look["roughness"] <= 1.0
    # metals are metallic; the three read distinctly
    assert steel["metallic"] >= 0.5 and aluminium["metallic"] >= 0.5
    assert brass["rgb"][0] > brass["rgb"][2]  # brass is yellowish: red >> blue


def test_grade_aliases_map_to_their_family():
    # numbered / Chinese grade spellings collapse onto the same family colour
    assert get_look("6061")["rgb"] == get_look("aluminum")["rgb"]
    assert get_look("304")["rgb"] == get_look("stainless")["rgb"]
    assert get_look("45#钢")["rgb"] == get_look("steel")["rgb"]


def test_chinese_family_name_resolves():
    look = get_look("尼龙")  # nylon / plastic family
    assert look["metallic"] < 0.2  # plastic is dielectric
    assert look["name"] == "尼龙"


def test_hex_literal_yields_that_colour():
    look = get_look("#ff0000")
    assert look["rgb"] == (255, 0, 0)
    assert look["color_hex"] == "#ff0000"
    # shorthand hex expands
    assert get_look("#0f0")["rgb"] == (0, 255, 0)


def test_unknown_name_falls_back_to_default():
    assert get_look("unobtainium-9000") == dict(DEFAULT_LOOK)
    assert get_look("") == dict(DEFAULT_LOOK)


def test_finish_overrides_colour_and_sheen():
    base = get_look("steel")
    # 镀铬 (chrome) brightens and pushes toward high metallic / low roughness
    chrome = get_look("steel", finish="镀铬")
    assert chrome["roughness"] <= base["roughness"]
    assert chrome["metallic"] >= base["metallic"]
    # a finish never produces an out-of-range rgb
    for c in chrome["rgb"]:
        assert 0 <= c <= 255


def test_name_preserves_input_spelling():
    # the resolved name echoes the caller's token, not the canonical family key
    assert get_look("6061")["name"] == "6061"
    assert get_look("#123456")["name"] == "#123456"


def test_normalize_recognises_and_rejects():
    assert normalize("Steel") is not None
    assert normalize("不锈钢") is not None
    assert normalize("definitely-not-a-material") is None


def test_srgb_to_linear_endpoints_and_monotonic():
    assert srgb_to_linear(0.0) == 0.0
    assert srgb_to_linear(1.0) == pytest.approx(1.0)
    # the curve darkens mid-tones (linear < display-referred for 0<v<1)
    assert srgb_to_linear(0.5) < 0.5
    # strictly increasing
    samples = [srgb_to_linear(v / 100.0) for v in range(101)]
    assert samples == sorted(samples)
    assert all(b > a for a, b in zip(samples, samples[1:]))


def test_look_from_shape_reads_only_mcp_look():
    class _Dummy:
        pass

    assert look_from_shape(_Dummy()) is None
    obj = _Dummy()
    look = get_look("brass")
    obj._mcp_look = look
    assert look_from_shape(obj) == look


def test_get_look_returns_a_fresh_copy():
    # mutating one resolved look must not corrupt the table for the next caller
    a = get_look("steel")
    a["rgb"] = (0, 0, 0)
    b = get_look("steel")
    assert b["rgb"] != (0, 0, 0)
