---
name: b123d-modeling
description: Build 3D CAD parts and assemblies with build123d via the build123d-mcp MCP server, including spec extraction from technical drawings, incremental build/measure/render verification, dominant-form correction, and export.
---

# Build 3D Geometry with build123d

Use this skill when asked to model, build, or modify a 3D part or assembly with
build123d — from a text description, a technical drawing (image or PDF),
dimensions in a spec, or an existing STEP/STL file.

**Use the build123d-mcp MCP server as the execution and verification authority.**
Build incrementally with `execute()` by default and checkpoint the first valid
model. If matching-view evidence then shows a body-family/global-form mismatch,
keep the replacement in one canonical `model.py` and run it with `execute_file()`;
then use `measure()` → `validate()` → `render_view()` before exporting it.
`execute_file()` runs in a clean namespace and preserves the previous valid model
if the rebuild fails, so a necessary global correction does not sacrifice the
verified checkpoint. Do not globally rebuild a checkpoint merely because a
canonical source file is available.

---

> **build123d 0.15+** ships `nanocct` instead of `OCP`. Where an example below says
> `from OCP.X import ...`, write `from nanocct.X import ...`; `version()` shows which
> build123d you have.

**Open a reference only when its situation is yours** — none is a prerequisite read:

- `references/build123d-modeling.md` — a selection or placement misbehaves (a fillet silently
  skips its edge, `align` / `.located()` parks a primitive in the wrong place, a selector
  index moved after a rebuild), or a result passes `validate()` yet isn't the shape you asked
  for: loft drift, a cone point where a rounded cap was intended, a boolean that silently
  returns nothing, a seam read as a crack.
- `references/sketch-and-profiles.md` — the part begins as a 2D profile (plate, gasket, blank,
  laser/waterjet cut), or a shop needs a DXF with named per-operation layers.
- `references/heavy-builds.md` — an `execute()` step will not fit the timeout, or the edit
  targets exactly one face (Step 5).

## Step 0 — Start the session

1. `reset()`, then `execute("from build123d import *")`.
2. Read the `build123d://quickref` resource before writing build code — it has
   accurate API syntax for the current build123d version.
3. For a standard or repeated component, keep the library order the system prompt sets:
   `search_library("keyword")` → `build123d://bd_warehouse` → hand-built primitives.

## Step 1 — Extract the spec before modeling

Do not model while reading the input. First convert it into a parameter block.

**From a technical drawing** (image or PDF):

- Identify the views — front / plan (top) / side — and the projection
  convention; the title block states first- or third-angle, the SCALE
  (e.g. 2:1), and the units/tolerance standard.
- Printed dimension callouts are real part dimensions. Never replace one with a
  pixel-derived value, and never multiply a printed dimension by drawing scale.
- Hidden (dashed) lines are internal features — holes, pockets, bores.
  Centrelines (long-short chain) mark hole centres and symmetry axes. Section
  hatching shows solid material in a cut view.
- Symbols: Ø diameter (not radius), R radius, M6/M8… threads,
  ⌴ counterbore, ⌵ countersink, typical hole note `4× Ø6.6 THRU`.
- Cross-check every feature in at least two views before trusting it — a circle
  in plan with no matching hidden lines in front is probably a boss, not a hole.

After recording all printed dimensions, calibrated image evidence may resolve
**undimensioned form**: curved silhouettes, taper transitions, blade/scoop profiles,
and the placement of a feature whose size is printed but whose connecting contour
is not. Calibrate each view from at least one printed span on the same projection,
record the pixel-to-mm transform, and keep explicit dimensions authoritative.
Never trace dimension/leader/hatch lines as part edges. Treat a pixel-derived
profile as an inference and verify it in another view or section. This is a form
recovery pass, not permission to override callouts.

Then write the spec as named parameters in your first `execute()`:

```python
# All dims in mm, from drawing DWG-042 rev B
LENGTH, WIDTH, HEIGHT = 80.0, 50.0, 12.0
HOLE_DIA, HOLE_INSET = 6.6, 8.0      # 4x Ø6.6 THRU, 8 from each edge
FILLET_R = 3.0                        # vertical corners only
```

If the drawing leaves a critical dimension ambiguous — a value missing, or two
views disagreeing — ask the user which value to use. Do not guess silently.

## Step 2 — Build incrementally

- One feature (or one boolean) per `execute()` call. Small steps are easy to
  debug; a 60-line block that fails tells you nothing about which line broke.
- Register the part under a stable name as soon as it exists:
  `show(part, "part")`. `show()` prints volume and face count immediately,
  confirming the shape is non-empty.

**Author for editability — a design to edit, not a shape to render.** Apply the system prompt's
design-state conventions (Arko-T §4.3): named parameters *with units* at the top instead of inline
magic constants, the base sketch/solid/shell or cored body before secondary features and finishing,
one canonical idiom per feature name, and coordinates derived from parameters, so moving one datum
moves what depends on it — `build123d://quickref` Pattern 3 is the worked example. Step 6's
`design_audit()` is what proves the parameters actually hold.

## Step 2A — Choose the body family before detailing

Before adding holes, ribs, fillets or chamfers, decide the part's dominant body
family and build that form first. Body-family correction means changing the
primary construction strategy — shell, revolve, sweep, cored housing, drafted
casting, open-spoke frame — not polishing a wrong mass with cosmetic blends.
Fillets, chamfers and small detail cuts do not count as dominant-form
correction; use them only after the main volume, voids and silhouette match.

Use these recipes as generic starting points. They choose the main construction
strategy; Step 5 and `build123d://skill/repair` remain canonical for imported
STEP edits, topology repair and exact feature removal.

- **Thin-walled open cover / tray / housing.** Build the outer envelope and inner
  cavity as the first solids, then create the rim/flange, bosses, ribs and shallow
  pockets. Do not approximate it as a solid block with recess lines drawn on top.
  Common wrong-but-valid simplifications are filled cavities, missing open face,
  bosses that become full-depth tubes, and ribs that close intended air space.
  Check with `cross_sections()` through the wall, `measure()` for bbox/wall
  sanity, `find_bosses()` for mounting posts, `find_holes()` for inserts/bores,
  and clipped `render_view()` to prove the cavity is open. Keep booleans simple:
  cut the cavity with one slightly-overlong tool, fuse bosses/ribs with small
  overlap, then cut final holes through the fused result.

- **Cored annular flange / circular housing.** Start from the central axis:
  revolve or stack cylinders/rings for the top flange, hub and main bore, then
  remove the under-flange relief/core before adding bolt-circle holes. Do not let
  bolt holes imply full-depth tubes unless the drawing shows tubes; many are
  local holes through a flange. Common failures are a solid disk where the section
  shows an annular void, missing underside relief, and bolt-circle holes stopping
  at the wrong depth. Check `find_hole_patterns()` for the bolt circle, `find_holes()`
  for bore diameter/depth, `cross_sections(axis=...)` across the axis for the
  cored profile, and `measure()` for concentric bbox/volume sanity. Prefer
  coaxial revolve/ring construction, then subtract axial bores and local bolt
  holes from the fused flange/hub.

- **Cast gearbox / pump housing with bosses and flanges.** Build the cored main
  housing and drafted shoulders first, then overlapping side bosses, feet, pads
  and flanges. Do not model it as a rectangular box plus cosmetic rounded edges;
  draft/taper and offset bores are part of the dominant form. Common failures are
  slab-sided bodies, bosses butt-joined to faces without buried overlap, side
  bores that miss the housing core, and feet added after holes so cuts do not
  pass through the final fused body. Check bbox and face inventory with
  `measure()`, side/core sections with `cross_sections()`, boss inventory with
  `find_bosses()`, and hole axes/depths with `find_holes()`. Fuse large lobes,
  bosses and feet with slight interpenetration before cutting shared bores and
  through-holes; reserve cosmetic fillets for the end.

- **Open spoked / ribbed / windowed casting.** Preserve air gaps as primary
  negative space. Start with hub, rim/frame and one rib/spoke, then pattern or
  mirror the repeated material and cut windows all the way through. Do not extrude
  the convex outer silhouette and engrave spoke lines; that gives valid CAD with
  the wrong topology. Common failures are closed windows, ribs fused into a plate,
  missing central opening and inconsistent repeated angles. Check with clipped
  `render_view()`, `cross_sections()` across the open plane, and `measure()` for
  volume that is plausible for an open frame. Use `find_hole_patterns()` only
  when actual holes/bolt features define the rotational pattern; it does not
  recognize arbitrary spokes. Use one fused material set, then one window-cut set;
  avoid many tangent cutters that only graze the rim.

- **Axisymmetric stepped part.** If the side view defines most of the shape, draw
  the half-section profile and `revolve()` it before adding plan-view holes,
  keyways, flats or slots. Do not stack boxes/cylinders from the plan view and
  hope fillets make the side profile correct. Common failures are square
  shoulders where the profile is tapered, missing grooves/reliefs, and holes cut
  before the revolved body changes diameter. Check with `cross_sections()` on the
  axis, `measure()` for step diameters/heights, and `find_holes()` for axial or
  radial bores. Keep the revolved base parametric, then apply secondary cuts and
  final edge treatments.

### Step 2B — Use canonical source only for evidenced global revisions

First build and checkpoint a valid candidate incrementally. Compare matching views
and identify the largest mismatch. If that evidence requires a different dominant
body family, silhouette, shell strategy, revolve profile, sheet-metal construction,
or blade/loft family, write the complete replacement in `model.py`, assign its final
shape to `result`, and run `execute_file(path="model.py", result_name="result")`.
The returned SHA-256 identifies the exact source that created the active model and
is retained in session/snapshot provenance.

Keep local feature, dimension, hole, boss, fillet, and chamfer adjustments in the
incremental workflow. Do not rewrite the complete part when the existing body family
and silhouette already match. After a global source rebuild, compare it against the
saved floor using bbox, feature counts, matching projections, and section evidence.
Export the rebuild only when that evidence shows improvement; otherwise restore the
floor. If source execution fails or omits the required result, the prior active model
remains available automatically.

## Step 3 — Verify numerically, then visually

`measure()` is the source of truth; renders confirm appearance, not geometry.

**Compose in code, don't copy numbers.** The analysis functions are callable *inside*
`execute()` and return real Python objects, so filter and compute in code instead of
reading a number out of one tool result and re-typing it into the next call:
`measure(part)["volume"]`, `[h for h in find_holes(part) if h.location[0] < 5]`,
`clearance(a, b)["clearance"]`, `align_check(a, b)["delta"]`. These are
in-`execute()` Python helpers for composing checks in code. For standalone MCP
tool calls, use `diff_step(old="before", new="after")`,
`compare(a="part", b="mate", kind="fit")`,
`compare(a="a", b="b", kind="align")`, or
`compare(a="snapshot_name", kind="snapshot")` instead of separate comparison verbs. Also available:
`cross_sections`, `find_bosses`, `find_countersinks`, `find_hole_patterns`. They take a
shape (default: current shape); `measure`/`clearance`/`cross_sections` stay bounded on
large shapes. The standalone MCP tools remain for one-shot queries.

- Check the bounding box against the drawing envelope, and the face-type
  inventory against the features: each plain drilled hole contributes one
  cylinder face whose diameter must match the callout (Ø6.6 hole → 6.6 mm
  cylinder in the inventory). Identical faces are aggregated — `4× Ø6.6 THRU`
  shows as ONE cylinder entry with `"count": 4`, so sum the counts, don't
  count entries.
- Render only after `measure()` agrees with the spec:
  `render_view(save_to="/tmp/part.png")`, then show /tmp/part.png to the user.
  Use `clip_plane`/`clip_at` to reveal internal features.
- Assemblies: the MCP `compare(a="a", b="b", kind="fit")` tool reports apart / touching / containing
  / interpenetrating with volumes, and `kind="align", axis="Z", mode="flush"` checks flush or
  concentric faces. Connect parts with Joints (RigidJoint / RevoluteJoint / …), not raw `.move()`.
- Editing an imported reference: use `inspect_features(target="input")` to
  inspect features and `diff_step(old="input", new="edited", render=True)` to
  report adapted/orphaned/new features, measures, and unclaimed analytic face
  offsets or tangential moves. Confirm requested dimensions, protected interfaces
  and validity. Analytic face descriptors do not compare trim contours.
- The system prompt's geometry gotchas apply here; one has a modeling-specific consequence. When you
  place a hole on a curved or BSpline face, trust `find_holes`' bore axis, not a face center or a
  bounding-box center — an apparent "already at target" reading is the cue to re-measure against it.

### Dominant-form correction after the first valid render

A valid, watertight model can still be the wrong *kind* of body. Before final
export on a model built from a drawing, use the first valid render as a
diagnostic checkpoint:

1. Render the primary orthographic/isometric views.
   For an input drawing, render matching projections and compare them against the
   calibrated view crops. An overlay or edge-difference image is preferred when
   available; compare silhouette and major internal edges, not annotation ink.
2. Classify the dominant body family, not just the holes and bosses:
   axisymmetric shell / lathe profile, curved impeller or spoked radial
   pattern, bent sheet-metal body, cast web with blind pockets, thin-walled
   cover/housing, drafted casting.
3. Name the single largest semantic mismatch: block/slab where the drawing
   shows a casting or shell; through-open gaps where section hatching shows
   blind pockets and a central web; merged repeated vanes/lobes/spokes; wrong
   axis/profile interpretation in a revolved part; holes placed on the wrong
   body surface.
4. If the mismatch is body-class level, rebuild from the named dimension
   table by editing the canonical source and calling `execute_file()` again. Do
   not keep patching the wrong representation with cosmetic cuts, fillets, or
   shallow relief. Structural validity is not drawing-fidelity evidence, so an
   unresolved dominant mismatch remains actionable even after `validate()` passes.
5. After any cosmetic radius pass, re-run `find_holes` / `find_bosses` /
   relevant recognizers. Reject a fillet/chamfer that changes a through-bore
   diameter/depth, feature count, or mating interface.

Field-proven decision rules:

- **Axisymmetric shell:** if a revolve is valid but the bbox or section profile
  is wrong, switch to coaxial cylinders/cones/frustums from the dimension table
  instead of continuing with the wrong revolve-axis convention.
- **Repeated radial features:** verify instance count after booleans using a
  face inventory, recognizer, or render. If vanes/spokes/lobes merge, rebuild
  with explicit numeric rotations of the analytic feature geometry.
- **Blind pocket vs through void:** if section views show material remaining,
  build the full web/body first and subtract shallow pockets from one or both
  sides. Do not model through truss-like gaps where the section shows solid web.
- **Sheet metal:** classify constant-thickness folded bodies early. Prefer
  panels/flanges/bends over solid blocks; boss recognizers should be empty
  unless the drawing actually has raised bosses.
- **Interface preservation:** after adding fillets/chamfers, verify hole,
  bore, boss, and fit features again. Cosmetic rounding is not acceptable if it
  silently shortens a through-bore or changes a mating feature.

## Step 4 — Experiments and recovery

- `save_snapshot("before_fillet")` before any operation you might want to undo;
  `restore_snapshot()` brings geometry and registered object bindings back;
  other Python variables/imports remain in scope.
- For "what if?" questions, use the loop: snapshot → mutate → measure/render →
  restore. It is cheaper and more accurate than rebuilding.
- If an `execute()` times out, only that one step is dropped: the worker restarts
  and the session is **rebuilt from your prior `execute()` history** — variables,
  shapes and named objects come back (snapshots and geometry imported via other
  tools do not). Just retry the step, smaller. Very long sessions may rebuild only
  partially if replay runs out of budget; `script()` returns the executed history.
- A successful `execute_file()` replaces stale construction history with the
  canonical source as the crash-replay root. Its source hash appears in
  `session_state()`. A failed source rebuild leaves both active geometry and its
  prior provenance unchanged.

## Step 5 — Heavy builds (threads, gears, many fillets)

The `execute()` timeout (default 120 s) hard-limits a single call. First, split the
heavy step into smaller `execute()` calls (build up incrementally — a timed-out step
is dropped, not the session) and/or raise the ceiling with `--exec-timeout N` or
`BUILD123D_EXEC_TIMEOUT=N` (this also extends the import budget for heavy STEP files).

For additive edits the system prompt's coincident-face rule applies; `references/heavy-builds.md`
says why it fails. For a boss with a central bore, call `find_bored_bosses()` first — it enumerates
bore/cap candidates and detects split cap faces before you choose a construction. When a
validity/export failure has a recognizable topology pattern, call `repair_advice()` with the gate
text, your goal and the surrounding context before writing the repair code; it returns generic
recipes and stop conditions for the agent to implement explicitly in `execute()`, rather than
silently mutating the B-rep.

**When the edit targets exactly one face** — growing or relocating a boss or an annular
seat along its own normal, or deleting a single fillet, chamfer or sliver — a separately
built primitive or a broad cutter usually leaves the old face behind as a duplicate
internal face the fuse will not dissolve. `references/heavy-builds.md` carries the
face-based recipes (`BRepFeat_MakePrism` for one-sided growth, symmetric `extrude()` on
both caps, `BRepAlgoAPI_Defeaturing` for removal), each with the failure signature that
selects it; open it before hand-rolling raw OCCT for those cases.

Only if a single unavoidable operation (IsoThread, a multi-body fillet, a very
high-face-count boolean) still can't fit, drop out of the session for that one op:

1. Probe the API in-session with small `execute()` calls.
2. Write the build as a script and run it with your shell tool.
3. `import_cad_file("part.step", "part")` brings the result back and binds `part`
   inside `execute()`. Use `get_object("part")` for any registered name, including
   names whose collision warning prevented direct binding.
4. Verify as usual: `measure("part")`, `render_view(objects="part")`.

## Step 6 — Finish

1. Final `measure()` against the spec: envelope, volume sanity, hole inventory.
2. **`validate("part")` before exporting** — the gate is in the system prompt; what the tool adds
   is diagnosis. A `FAIL` here almost always means the current shape is a leftover 2D sketch, an
   open shell, an un-fused compound (`Part() + ...`), or a degenerate boolean result; fix it and
   re-validate until it passes. `validate()` runs the same exact mesh check as export — in-process
   for small parts, out-of-process for large ones so it can't stall the session — so a shape too
   big to stitch even there returns `mesh_check: "skipped"` with a "mesh not verified" warning
   instead of a silent pass. Either way, test-export to a throwaway path before finalizing:
   `export()` re-checks the written STEP and is the authoritative verdict.
3. `export("part.step", "step", object_name="part")` — STEP for CAD interchange,
   STL for printing. If the project slices with
   [estampo](https://github.com/estampo/estampo) (`estampo.toml` present),
   add/update the `[[parts]]` entry for the exported file and run `estampo run`
   instead of stopping at export. To seed the entry's overrides, generate an
   estampo.toml fragment from the printability report with your shell tool:

   ```bash
   python -c "
   import augura
   from build123d import import_step
   report = augura.analyze(import_step('part.step'))
   print(augura.to_estampo_toml(report))
   "
   ```

   The fragment sets `enable_support`, `brim_type`, and advisory
   `[slicer.overrides]` comments — review and merge it into the `[[parts]]`
   entry rather than pasting blindly (see estampo's skill).
4. Unless the user opts out, save a clean regeneration script to
   `scripts/<part>.py`: the parameter block, the build steps, and the export
   call. Follow the project's existing script layout, and pick a non-colliding
   name if one exists. The part should live in version control as code, not
   only as a STEP artifact. Run `design_audit()` on that script and fix
   anything it flags *brittle* — a deliverable you cannot re-dimension is only
   a rendered shape.
5. If the part will be FDM printed, run `analyze_printability("part")` and
   report overhangs / thin walls / bed-fit findings.
6. For an engineering drawing of the finished part, switch to the b123d-drawing
   skill (or the `build123d://skill/drawing` resource).

---

## Pitfalls

- `Box(...) + Cylinder(...)` returns a **ShapeList**, not a fused Part — it has
  no `.volume` or `.faces()`. Fuse with `Part() + Box(...) + Cylinder(...)` or
  `box.fuse(cyl)`.
- Fillet failures usually mean the radius is too large for the local geometry
  or the selected edges are non-manifold — reduce the radius or select fewer
  edges.
- Selector indices are not stable across rebuilds. Use
  `resolve("part", ".faces().sort_by(Axis.Z)[-1]", label="top")` to confirm a
  selector grabs the entity you think it does.
- For fillet/chamfer edge selection on turned parts, use the built-in
  `find_edges(shape, geom="circle", radius=4.25, at_z=10.2)` instead of
  hand-rolled filtering — it prints the match count, radii, and Z levels so a
  wrong selection is visible before the fillet runs.
- Errors from `execute()` come back with a failure classification and fix hint —
  read them before retrying; `last_error()` has the line number and excerpt.
- `show()` stores by reference: mutating a shape after `show()` changes the
  stored object too. Re-`show()` under a new name to keep a frozen copy.
