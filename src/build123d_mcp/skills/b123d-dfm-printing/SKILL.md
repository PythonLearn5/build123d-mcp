---
name: b123d-dfm-printing
description: Design-for-3D-printing workflow — per-technology design rules for FDM, SLA and SLS, then check a build123d shape with dfm_check(process='printing').
---

# Design and Check 3D-Printed Parts (b123d-dfm-printing)

Use this skill when a part will be **3D printed** and you want it designed to
the process, then checked against the ported text-to-cad DFM limits. It has two
halves: **Design it** — the rules and figures to build to — and **Check it** —
how to run the engine on the finished shape.

The engine is self-contained (`build123d_mcp.dfm`): it measures the build123d
shape alone (no `cad` dependency) and returns a verdict, findings and
measurements. It is a *screen*, not a substitute for the printer's own
orientation and support study.

---

## Design it

Build to these figures up front; the check will re-measure them on the solid.

- **Minimum wall.** An unsupported wall (joined on one side or none) has a
  per-technology minimum in mm: FDM 0.8, SLA 1.0, SLS 1.0, MJF 1.0, PBF 0.8. A
  wall joined on two or more sides takes a thinner one, but the engine cannot
  tell, so it judges every wall as free — allow margin, or join the wall.
- **Round holes.** Below a per-technology diameter a hole closes off (error):
  SLA 0.5, SLS 1.5, PBF 1.5. Below a looser one it loses its round shape
  (warning): FDM 1.0, SLA 0.8. Open small holes to the next tool size, or drill
  them after printing.
- **Horizontal round holes (FDM).** Up to 10 mm diameter they print without
  support; larger ones need a teardrop or flat top, or reorientation.
- **Minimum pin.** A free pin is not made below FDM 1.0, SLA 0.5, SLS 0.8,
  MJF 0.5, PBF 0.6 mm.
- **Knife edges.** A convex edge whose interior angle is under 45° has no
  material left at the tip; blunt it or open it out.
- **Build volume.** The part must fit a machine in at least one orientation.
  Give the machine's `build_volume` when you know it; otherwise the check uses a
  typical machine (warning) and the largest listed (error).

Build the part standing on the plate (Z up) as it will print; the check
measures it from there.

---

## Check it

From the MCP client, on a shape already in the session. The `dfm_check` MCP
tool is a **specialist tool** — off the default surface (#417), registered only
when the server runs with `--specialist-tools` / `BUILD123D_SPECIALIST_TOOLS=1`.
The `execute()` path below needs no flag and is the default way to run the check:

```
dfm_check(object_name="part", process="printing", technology="fdm")
```

Inside `execute()`, call the injected `dfm_check` engine directly on a shape in
scope — same arguments, `object_name` replaced by the shape. No import is needed
(the server injects `dfm_check`; `import build123d_mcp.dfm` is blocked by the
sandbox):

```python
report = dfm_check(part, "printing", technology="fdm",
                   build_volume="200x200x200", layer_height=0.2)
print(report["status"])          # "ok" | "failed" | "not_checked"
print(report["findings"])        # each: code, severity, message, value, limit, ...
print(report["measurements"])    # bbox, min_wall_mm, hole_count, knife_edge_count, ...
print(report["note"])            # what was judged, and what was not
```

Options: `technology` (fdm|sls|sla|mjf|pbf, default fdm), `build_volume`
(`"200x200x200"` or a 3-tuple), `nozzle`, `layer_height`.

Read the contract: `status` is `failed` if any finding is an `error`,
`not_checked` if the shape could not be measured, `ok` otherwise. Warnings do
not fail the part. A rule a given technology has no figure for is recorded in
`note` as not judged.

**Not judged** (needs measurements the engine does not make): overhangs,
bridges, cantilevers, trapped volumes and escape holes, clearances and gaps
between parts, warping and stair-stepping.

---

Adapted from text-to-cad (MIT, https://github.com/earthtojake/text-to-cad).
