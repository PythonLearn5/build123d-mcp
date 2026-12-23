# Acceptance export — needs the server started with `--specialist-tools`

Without that flag `export_drawing` and `overlay_section_loops` are not served at all, and
`section_loops` is served only as an `execute()` namespace helper. Say so in the report
rather than falling back silently.

## `export_drawing(filename, object_name, requirements)` — the formal single-part STEP/STL

Freeze independent expectations from the feature tree **before** modelling; reconcile item by
item **before** export. Never reverse-engineer requirements from the finished part. Every
requirement carries a unique `id`, a `source` pointing at the drawing dimension, view and
tolerance basis, and a `kind`. All checks measure in the final part's world coordinate system.

| kind | fields | what it proves, and what it does not |
|---|---|---|
| `hole_count` | `diameter_mm, count` | count only — not an H8 fit |
| `window` | `z, inside, at, metric, target, tol` | one cavity's metric at one height; `source` names the tolerance basis too |
| `sector` | `z, teeth, phase, root, tip, tol_mm, expected_count`; optional `expected_end_centers_deg, tol_deg` | angular span of complete teeth, not the smooth-segment physical boundary |
| `hole_table` | `z, tol_mm, holes:[{target, xy, diameter}]` | **all** complete round holes at that height including the main bore, not one sampled family; proves position and diameter only — not depth, thread or tolerance band |
| `axial_span` | `xy, z_min, z_max, tol_mm` | absolute Z of one material segment's ends measured at an interior point, reporting thickness; avoid edges, tapers and multi-layer zones; one interior point per step |
| `unresolved` | the blocking description | mandatory for unsupported, unevidenced or disputed critical items — never omit them |

Release rules:

- If any item is not `PASS`, or the formal tool is unavailable, or the requirement list is
  incomplete: **do not write the formal file, and do not fall back to plain `export`.**
- Preview outputs need a different filename and prior user consent.
- `preflight:"passed"` covers only the declared requirements.
- Only `released:true` earns a formal link; see `export_report` for paths and write-out notes.
- Archive the raw JSON — the report is still deliverable when release is blocked.
- Cite `entity` and `checks` from the *same* call. Export construction parameters from the
  dictionary the model actually used (`save_json`), never hand-copied.
- Once the acceptance set is frozen, a new dispute keeps the old list version and records the
  added blocker. An old `PASS` that omitted the item cannot release the part.

For `sector`: without angular-phase evidence, do not adjust phase to make the tooth count
land. Where the physical boundary has no independent measurement, report it as unverified
separately.

Timing fields: `elapsed_ms` (whole acceptance export), `entity_and_hole_count_ms` (shared
checks), and per-`id` `row_ms` (the first same-height window row includes section
construction). Do not apportion shared time to rows. Other calls use the worker's
`cad_call elapsed_ms` or client-side timing, listed separately from drawing-reading wall
clock.

## `section_loops` / `overlay_section_loops` as MCP tools

`section_loops(z, object_name, inside, region)` sections at world XY; `region` is an optional
`[xmin, ymin, xmax, ymax]`.

`overlay_section_loops(image_path, features, controls, output_path, polar_origin_xy,
require_reference_px)`: each feature carries `name, segments, reference_px`, where
`reference_px` are boundary pixels picked by hand from the original image. The three shared
controls are `{"xy":[x,y],"pixel":[u,v]}` — the first two register, the third must sit off the
baseline so it verifies independently. Maximum deviation means the worst pixel distance from
those sample points to their own loop, not an error over the whole contour.

`inspect_window(shape, z, inside, checks)` and `section_loops(...)` also exist **inside
`execute()`** without the flag — prefer the namespace helper for in-loop checks, and reserve
`inspect_window` for when a drawing tolerance must be judged against an independent
expectation.

## Ring-arranged irregular windows: build an isolated reference part first

Use `require_reference_px=true`. Where independent boundary points or valid controls do not
exist, mark `unverified, visual only`, switch to other features, and do not refit just to fill
the table. `position_error` is the Cartesian XY distance from a named point to an edge — never
label it an angular-span measurement.

For one solid at one height:
`section_loops(z=..., object_name="body", witnesses={"W1":[x1,y1],"W2":[x2,y2]})` returns
`features[id]`; two interior points accidentally selecting the same loop is not a pass.
`inside` is one interior point; `region` is the optional rectangle. Prefer analytic arcs
where the drawing shows arcs. A polyline's deviation from the model's nominal line is not a
drawing dimension error and cannot substitute for a radius check.

1. **Fix the scale, then measure holes.** On one un-zoomed front view, build the controls from
   a locatable centre, the axis and a known dimension. The third point comes from an
   independent callout that was not used for registration — never from the model under test.
   Record drawing number, view, the three sources, `scale_px_per_mm`,
   `registration_residual_px`. If scale or direction fails, re-check leader ownership and image
   rescaling first; do not tune cavity parameters to compensate.
2. **Keep only the base body and this window group.** Preserve original coordinates, thickness,
   the centre bore and the through direction; omit unrelated features. Take the section at
   mid-web after the boolean and select each window's loop with its own interior point. Mark
   each cavity's two ends, the inner and outer arc extremes and the distinctive end edges on
   the **original image first**, then look at the model — do not sample only where the two
   already agree.
3. **Span before end form.** Call `overlay_section_loops(..., polar_origin_xy=[hub_x, hub_y])`
   with one shared world-XY hub for all instances. Per cavity compare
   `features[id].polar_samples` `drawing` against `section`: `span_deg` for over- or
   under-length, `start_deg` / `end_deg` for a global rotation (do not subtract across 0°),
   `r_min_mm` / `r_max_mm` for narrowing. Both sides are sampled ranges, and the drawing side
   depends heavily on point coverage; mark `null` or partial coverage as unverified. Skip this
   step for non-polar layouts.
4. **Re-check the worst location and keep open items.** Find `worst_reference_px` on the group
   overlay, read the original solid lines there, and independently verify the end straight-edge
   direction, the end radius and the tangency from section edge segments. A similar angular span
   does not prove the end form. Record
   `id | drawing sampling and source | section range | end-form evidence | open items`. Where the
   evidence is pixel-only, export a separately named STEP/STL reference part and the shared
   overlay with approval, and never write estimated readings into whole-part nominal parameters.
