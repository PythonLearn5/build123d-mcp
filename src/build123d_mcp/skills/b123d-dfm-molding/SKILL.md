---
name: b123d-dfm-molding
description: Design-for-injection-molding workflow — draft angle, wall thickness and undercuts design rules, then check a build123d shape with dfm_check(process='molding').
---

# Design and Check Injection-Molded Parts (b123d-dfm-molding)

Use this skill when a part will be **injection molded** and you want it designed
to the process, then checked against the ported text-to-cad DFM limits. It has
two halves: **Design it** — the rules and figures to build to — and **Check it**
— how to run the engine on the finished shape.

The engine is self-contained (`build123d_mcp.dfm`): it measures the build123d
shape alone (no `cad` dependency) and returns a verdict, findings and
measurements. Molding is measured **along one pull** (the mold-open direction),
so a `pull` is required.

---

## Design it

Build to these figures up front; the check will re-measure them on the solid.

- **Draft.** Every wall the mold opens on carries draft, so it ejects without
  dragging: 0.5° is the least, 2° the recommended. A wall with no draft to
  speak of, running deep in one mold half, drags on the steel its whole way out
  and the part sticks.
- **Wall thickness.** Keep the wall uniform and inside the resin's recommended
  range (Protolabs' table, mm — e.g. ABS 1.14–3.56, PC 1.02–3.81, PP
  0.89–3.81, nylon 0.76–2.92, POM 0.76–3.05). A wall well under the minimum
  does not fill; a section well over the maximum sinks, voids and cools slowly.
- **Internal corners.** Radius them to at least half the wall: a sharp one
  concentrates stress and stalls the flow.
- **Clamp force.** The projected area along the pull times the resin's tonnage
  factor sets the press. Give `material` so the resin's own factor is used (a
  large-tonnage press past 1000 US tons warns; no press built clamps 10000
  tons).

Other good practice the engine does **not** measure (it needs feature
recognition, ray-casting and tool access): undercuts and what releases them
(slides, lifters), ribs and bosses, snap arms, wall transitions, the parting
line, and a full silhouette/projected-area analysis. Keep rib and boss walls at
about 0.6 of the nominal wall.

---

## Check it

From the MCP client, on a shape already in the session. The `dfm_check` MCP
tool is a **specialist tool** — off the default surface (#417), registered only
when the server runs with `--specialist-tools` / `BUILD123D_SPECIALIST_TOOLS=1`.
The `execute()` path below needs no flag and is the default way to run the check:

```
dfm_check(object_name="part", process="molding", pull="z", material="abs")
```

Inside `execute()`, call the injected `dfm_check` engine directly on a shape in
scope — same arguments, `object_name` replaced by the shape. No import is needed
(the server injects `dfm_check`; `import build123d_mcp.dfm` is blocked by the
sandbox):

```python
report = dfm_check(part, "molding", pull="z", material="abs")
print(report["status"])          # "ok" | "failed" | "not_checked"
print(report["findings"])        # each: code, severity, message, value, limit, ...
print(report["measurements"])    # pull, nominal_wall_mm, projected_area_mm2, clamp_tons, ...
print(report["note"])            # what was judged, and what was not
```

Options: `pull` (`"z"`, `"-y"`, `"+x"` or `"1,0,0"` — **required**), `material`
(a resin preset; a metal is rejected).

Read the contract: `status` is `failed` if any finding is an `error`,
`not_checked` if no pull was given or the shape could not be measured, `ok`
otherwise. With no `material` (or one not in the resin wall table) the
resin-specific wall range is not judged and a `molding.resin_unknown` note is
recorded. The projected area is the part's volume over its extent along the
pull — an estimate.

---

Adapted from text-to-cad (MIT, https://github.com/earthtojake/text-to-cad).
