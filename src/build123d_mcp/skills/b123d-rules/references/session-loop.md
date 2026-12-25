# The session loop (detail behind the hard rules)

`default_prompt.md` in the repo root is the same material in system-prompt form; this is the working
version for a session that cannot load it.

## Loop

```
reset (new part only)
  └─ per feature in the prompt:
       list_helpers() once, first time only
       save_snapshot(name)                       # before anything risky
       execute(from build123d import *; …; result = …)
       measure()                                 # faces + volume moved as expected?
       compare(a=…, b=…, kind="fit")             # after positioning parts
       render_view()                             # only when the numbers already agree
  └─ design_audit() → validate() → export(format="step,stl")
```

Something looks wrong: `restore_snapshot(name)`, or `reset()`. Do not layer a fix on a broken state.

## Namespace and objects

- One persistent namespace across `execute()` calls; variables survive. Every payload starts
  `from build123d import *`; the finished solid binds to `result` (or use `with BuildPart() as bp:`
  then `result = bp.part`). Never import `build123d_mcp` inside `execute()`.
- `show(shape, "name")` registers a part: `render_view(objects="frame")`,
  `render_view(objects="frame:blue,axle:red")`, `measure(object_name="frame")`,
  `compare(a="axle", b="frame", kind="fit")`, `export(filename="frame", format="step",
  object_name="frame")`. A bare `render_view()` shows every registered object in distinct colours.
- Injected helpers (`safe_cut`, `safe_fuse`, `clean_shape`, `wire_from_segments`, `inspect_window`,
  `annotate`, `save_json`, …) are not build123d — importing them from `build123d` fails. They need no
  import; confirm signatures with `list_helpers()`.
- Snapshots capture geometry (current shape + all `show()` objects), **not** the namespace. After
  `restore_snapshot`, re-run the `execute()` calls that define later variables. `reset` clears
  snapshots too.

## Authoring

Rules 4 and 9 apply; what they do not say: a `design_audit()` report of "no named parameters" means the
top-of-program block is missing, not that the part is fine — hoist the key dimensions and re-run. The
block is also what makes a later `b123d-edit` pass cheap, since a parameter edit propagates while an
inline constant has to be found first. Finishing steps go last because they consume the faces that
neighbouring features still need to select.

## Rendering

- `quality="high"` for cylindrical surfaces and small features — it reduces tessellation artefacts.
- `clip_plane="x"|"y"|"z"` to inspect bores and wall thickness without exporting.
- Large imports: high-quality or clipped renders can hit the worker timeout. `measure()` /
  `cross_sections()` first, then the smallest targeted view.
- Render when assembling for the first time, after fillet/shell/loft, or when the user asked. Not
  after a boolean `measure()` already confirmed.

## Geometry gotchas

- No large point grids with `is_inside()`; use `cross_sections()` or a clipped render.
- Holes on curved or BSpline faces: take the bore axis from `find_holes`. Face centres and
  bounding-box centres can be off-axis.
- Exactly coincident additive faces do not reliably fuse. Interpenetrate slightly, bury the feature
  into the base, or extend-and-trim with one planar cut.
- For imports prefer targeted solid repair; broad healing can reorient faces or collapse volume. If a
  repair or boolean times out, run it as its own `execute()`, re-import, verify.

## Standard parts

`search_library("keyword")` → `load_part(name, '{"bore": 8.0}')` → `bd_warehouse` → primitives. Both
library tools require the server to run with `--library PATH` (or `BUILD123D_PART_LIBRARY`); search is
a case-insensitive substring over name / description / category / tags, so Chinese tags (轴承) work.
A library hit beats the equivalent `bd_warehouse` class because it carries the project's conventions.
For `bd_warehouse`, import inside `execute()`, e.g.
`from bd_warehouse.bearing import SingleRowDeepGrooveBallBearing`.

## 2D drawings

`build123d.drafting` plus `build123d_drafting` helpers only. Never reportlab / matplotlib / cairosvg /
svgwrite — if `build123d_drafting` is missing, have the user `pip install build123d-drafting-helpers`
and retry instead of switching libraries.

1. Read `build123d://drafting` before writing drawing code; a tools-only harness cannot fetch it, so
    rely on this section plus `workflow_hints()`.
2. Build the 3D part; `view_axes(camera, up, look_at)` per view and confirm the axis mapping **before**
   placing a dimension — a flipped axis mirrors everything you compose by hand.
3. `project_to_viewport(...)` per view; `set_page(w, h, margin)` so bounds are checkable.
4. Dimension with the helper classes — `Dimension(p1, p2, "above", offset, draft, label=…, basic=…)`,
   `Leader(callout=HoleCallout(...))`, `Centerline`, `DatumFeature`, `FeatureControlFrame`,
   `TitleBlock` — and `place_dims` / `place_labels` for parallel stacks. Each helper **is** a `Sketch`;
   compose with `Compound(children=[...])` on one ink layer. No hand-rolled signed offsets, no raw
   `ExtensionLine` assemblies.
5. `annotate(obj, name)` every annotation, then `lint_drawing()` to zero violations: axis swap,
   annotation overlap, label-vs-measured mismatch, leader-through-text, out-of-bounds.
6. `render_drawing()` to eyeball; `export(name, "dxf")` for fabrication or `"svg"` / `"pdf"` for
   documentation.

Convention: locate every feature exactly once; dimension to functional / datum faces, not hidden lines;
keep dimensions between views; smallest nearest the part; one scheme per direction (baseline or chain,
not both); a `position` tolerance needs `basic=True` dimensions; state first- vs third-angle and place
views to match.

## Resources

`build123d://drafting`, `build123d://quickref`, `build123d://selectors`, `build123d://session`,
`build123d://bd_warehouse`. Tools-only harnesses cannot fetch them — use `workflow_hints()` and
`list_helpers()` instead, and do not spend turns on a URI that will not resolve.
