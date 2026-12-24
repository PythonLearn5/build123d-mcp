---
name: b123d-dfm-sheet
description: Design-for-sheet-metal workflow — bend allowance, k-factor and thickness design rules, then check a build123d shape with dfm_check(process='sheet').
---

# Design and Check Sheet-Metal Parts (b123d-dfm-sheet)

Use this skill when a part is **cut and bent from sheet** and you want it
designed to the process, then checked against the ported text-to-cad DFM
limits. It has two halves: **Design it** — the rules and figures to build to —
and **Check it** — how to run the engine on the finished shape.

The engine is self-contained (`build123d_mcp.dfm`): it measures the build123d
shape alone (no `cad` dependency) and returns a verdict, findings and
measurements. The part's **gauge** (its thinnest wall) is the sheet thickness,
and every rule that scales with a thickness scales by it.

---

## Design it

Build to these figures up front; the check will re-measure them on the solid.

- **One thickness throughout.** A boss, a pocket or a doubled layer is not one
  sheet; keep the part a single gauge so it cuts and bends cleanly.
- **Thickness range.** Recommended 0.5 mm minimum; 0.5–6 mm for bending, 0.5–10
  mm for laser cutting. Over 25.4 mm (an inch) it is plate — cut and machined,
  not a sheet shop's work, and the check errors on it.
- **Round holes.** At least the thickness (t), or they are drilled after
  cutting.
- **Bend radius.** Open the inside radius to at least the thickness (t). A
  radius over 10 t is bump-formed or rolled, not bent in one hit of a press
  brake — confirm it with the shop.
- **Flat size.** The flat pattern is cut from a standard blank (5 × 10 ft,
  1524 × 3048 mm) unless the shop's sheet is given; a flat larger than a 10 ×
  40 ft plate (3048 × 12192 mm) is cut from no stock plate at all.

The rules below are good practice the engine does **not** measure (it does not
unfold a flat pattern): hole-to-edge and hole-to-hole distances, notch width
and length, tab width and length, hem diameter and return, flange height, bend
relief, hole-to-bend distance, and webs between cuts. Keep them at the usual
sheet-shop figures (a hole at least t from an edge and a bend, two holes at
least 2 t apart) and check the flat pattern in the shop's DXF.

---

## Check it

From the MCP client, on a shape already in the session. The `dfm_check` MCP
tool is a **specialist tool** — off the default surface (#417), registered only
when the server runs with `--specialist-tools` / `BUILD123D_SPECIALIST_TOOLS=1`.
The `execute()` path below needs no flag and is the default way to run the check:

```
dfm_check(object_name="part", process="sheet", thickness=2.0, sheet_size="1219x2438")
```

Inside `execute()`, call the injected `dfm_check` engine directly on a shape in
scope — same arguments, `object_name` replaced by the shape. No import is needed
(the server injects `dfm_check`; `import build123d_mcp.dfm` is blocked by the
sandbox):

```python
report = dfm_check(part, "sheet", thickness=2.0, sheet_size="1219x2438")
print(report["status"])          # "ok" | "failed" | "not_checked"
print(report["findings"])        # each: code, severity, message, value, limit, ...
print(report["measurements"])    # bbox, gauge_mm, thickness_spread_mm, hole_count, bend_count, ...
print(report["note"])            # what was judged, and what was not
```

Options: `thickness` (mm — forces the gauge instead of the measured one),
`sheet_size` (`"1219x2438"` or a 2-tuple, long × short, mm).

Read the contract: `status` is `failed` if any finding is an `error`,
`not_checked` if the shape could not be measured, `ok` otherwise. With a
`sheet_size`, the flat-size rules are errors against it; without one they warn
against the assumed standard blank. The flat rules read the part's bounding box
as a flat-pattern proxy; the bend rules read a bend's own radii.

---

Adapted from text-to-cad (MIT, https://github.com/earthtojake/text-to-cad).
