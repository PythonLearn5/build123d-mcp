---
name: b123d-dfm-cnc
description: Design-for-CNC-machining workflow — tooling, reach and geometry design rules, then check a build123d shape with dfm_check(process='cnc').
---

# Design and Check CNC-Machined Parts (b123d-dfm-cnc)

Use this skill when a part will be **CNC milled** and you want it designed to
the process, then checked against the ported text-to-cad DFM limits. It has two
halves: **Design it** — the rules and figures to build to — and **Check it** —
how to run the engine on the finished shape.

The engine is self-contained (`build123d_mcp.dfm`): it measures the build123d
shape alone (no `cad` dependency) and returns a verdict, findings and
measurements.

---

## Design it

Build to these figures up front; the check will re-measure them on the solid.

- **Wall thickness.** Feasible minimum: 0.5 mm in metal, 1.0 mm in plastic.
  Recommended minimum: 0.8 mm metal, 1.5 mm plastic. Say `material` so the
  metal or plastic limits are chosen; with none, the laxer metal limits apply.
- **Internal corners.** Every milling tool is round, so a sharp internal
  vertical corner cannot be cut — it needs a radius or a dog-bone relief. The
  radius must be at least half the smallest end mill's diameter. Give the
  tooling with `tools` (`"3,6,10"`, mm); without it the tool-radius rule is
  skipped and the note says so.
- **Holes.** Minimum diameter 0.05 mm (micro-drilling); under 1 mm a hole warns.
  Depth is limited to 4× the diameter (recommended) and 40× (feasible maximum).
  Deepen by widening, or add a clearance.
- **Knife edges.** A convex edge under 45° has no material at the tip; blunt it.
- **Part size.** The cited network's mills take up to 2000 mm in their longest
  side (`2000 x 1500 x 200 mm`); longer parts need splitting. Pass `stock` to
  check the part fits a blank.

---

## Check it

From the MCP client, on a shape already in the session. The `dfm_check` MCP
tool is a **specialist tool** — off the default surface (#417), registered only
when the server runs with `--specialist-tools` / `BUILD123D_SPECIALIST_TOOLS=1`.
The `execute()` path below needs no flag and is the default way to run the check:

```
dfm_check(object_name="part", process="cnc", material="aluminum", tools="3,6,10")
```

Inside `execute()`, call the injected `dfm_check` engine directly on a shape in
scope — same arguments, `object_name` replaced by the shape. No import is needed
(the server injects `dfm_check`; `import build123d_mcp.dfm` is blocked by the
sandbox):

```python
report = dfm_check(part, "cnc", material="aluminum", tools="3,6,10",
                   stock="210x160x60", axes=3)
print(report["status"])          # "ok" | "failed" | "not_checked"
print(report["findings"])        # each: code, severity, message, value, limit, ...
print(report["measurements"])    # bbox, min_wall_mm, hole_count, internal_corner_count, ...
print(report["note"])            # what was judged, and what was not
```

Options: `material` (any material preset), `tools` (end mill diameters, mm),
`axes`, `turning`, `stock` (`"210x160x60"` or a 3-tuple).

Read the contract: `status` is `failed` if any finding is an `error`,
`not_checked` if the shape could not be measured, `ok` otherwise. The
`internal_corner_radius` rule runs only when `tools` is given; otherwise the
note records it as skipped.

**Not judged** (needs feature-recognition and tool-access measurements the
engine does not make): pocket and slot depth-to-width, tool access and
undercuts, setups and approach directions, threads, counterbores, enclosed
voids, tall thin features and turning.

---

Adapted from text-to-cad (MIT, https://github.com/earthtojake/text-to-cad).
