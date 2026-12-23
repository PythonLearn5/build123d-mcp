---
name: b123d-feature-spec
description: >-
  Convert a technical drawing into a numbered feature ledger before any modelling:
  what each feature is, what it depends on, its controlling dimensions and
  locations, and per-feature acceptance evidence. Use for drawing-driven parts,
  similar-but-not-identical hole / slot / window families, and disputed geometry.
triggers: ["特征清单", "逐特征", "校核", "台账", "图纸描述", "feature list", "feature ledger", "spec sheet", "verify against drawing"]
---

# Drawing → feature specification

Produce a written specification first, then model from it. The specification is a
deliverable, not a scratchpad: it records what the drawing actually shows, what was
derived, and what is still unresolved.

**Output file:** `specs/<drawing-number>.md`, written from `assets/template.md`.

**Gate:** before the first modelling `execute()`, `Read specs/<drawing-number>.md` and
build only from the parameter names it declares. An unresolved item freezes its own
feature and that feature's dependents — it never freezes unrelated features.

## Order

1. **Whole-part baseline, then the feature tree.** Outer form, axial section and primary
   functional features first; located hole families, irregular windows and dress-ups
   after. Construction order follows dependency, not drawing layout. Isolating a group is
   a *verification* technique; it never lowers whole-part priority.
2. **Discriminate same-family features before picking a generator.** Read, then choose.
3. **Fill one block per feature id**: locate → parameters and provenance → profile →
   construct → accept.
4. **Freeze the acceptance set**, then build, then measure against it. Never derive
   requirements from the finished solid.

Read `references/ledger.md` for the ledger tables, provenance classes and timing rules.
Read `references/specialist.md` before using `export_drawing` or `overlay_section_loops`.

## Non-negotiables

- **Same family ≠ same shape.** Reuse geometry only when the drawing states symmetry or
  a pattern, or when a dimension chain proves identical profiles under identical
  transforms. Sharing a "build a Wire from ordered line / arc segments" routine is fine;
  sharing the parent profile because the instances carry one name is not. Never invent a
  dimension to make instances look different.
- **Centerlines, dimension lines, extension lines and hidden lines are not boundaries.**
  Trace each instance along visible solid edges only. Keep leader arrows, witness lines and
  the reference axis inside any crop; if an arrow crosses regions, cite the full view as
  well. Confirm depth and which face is front from a section or a second view.
- **Indentation in the feature tree means spatial containment. `depends` means build
  order.** Do not conflate the two.
- **Equal diameter, or lying on a common circle, is not an equal angular pattern.**
- **Stop rule for a disputed edge segment.** Zoom once to read the arrow, the controlled
  edge and the datum; verify once against a different view or an independent dimension
  chain. Still ambiguous, or no independent evidence exists → record
  `feature/segment | conflicting or missing drawing evidence | smallest question needed`,
  freeze that segment plus its dependents, and move on. Re-cropping the same image,
  changing a threshold, changing the fitting algorithm or re-measuring are **new attempts,
  not new evidence**, and they do not reset the stop rule.
- **Stopping evidence-gathering is not acceptance.** An unconfirmed approximation never
  counts toward the drawing-complete tally.
- `design_audit()` proves parameters are editable, not that the part matches the drawing.

## Profile convention

Express profiles as ordered segments, not a bare point list, so each edge keeps its own
provenance. A revolved section may use `(r_mm, z_mm)`.

```python
# local XY plane, points are (x_mm, y_mm, 0), in walk order, closed back to the start
profile = [("line", p0, p1), ("arc", p1, pm, p2), ("line", p2, p0)]
edges = [Edge.make_line(*s[1:]) if s[0] == "line"
         else Edge.make_three_point_arc(*s[1:]) for s in profile]
wire = Wire(edges)
```

For an arc give both ends, the centre and the sweep direction — or a mid-arc point derived
from dimensions. That point must lie on the arc itself, not at the chord midpoint. For a
fillet state **between which two segments**, the radius, and how the tangent points are
found. Do not default every end edge to radial, or every fillet to one radius.

## Construct and accept

Check endpoint continuity, closure, absence of self-intersection, and the declared tangency
and its direction **before** making the face, extruding or revolving. One feature per
`execute()` call. If the kernel refuses, change construction order, the tangent-solving
method or the tool overhang — **never silently shrink a radius, shift an end edge, or loosen
an acceptance tolerance**. Report the conflicting segment ids and constraints instead.

Measure on `result` **after** the boolean. Never read back input variables and never measure
only the cutter. For an irregular through-cavity, take a section inside the web parallel to
the front view, select that cavity's inner loop by datum position, and separately verify the
opening face and the through extent. Against the drawing, confirm at least one shape
difference (a specified end radius, a straight-edge direction) and one location difference
(a signed distance of an end edge from the axis). Relations to neighbours that were not built
stay listed as pending.

`find_holes`, total section area, volume and correct quadrant counts **cannot** prove the end
form is right.

## Helper signatures

Call `list_helpers()` once at the start of a session — it returns every injected helper
signature (`safe_cut`, `safe_fuse`, `clean_shape`, `wire_from_segments`, `section_loops`,
`inspect_window`, `spur_gear`, …) without needing the `build123d://quickref` MCP resource.
Never import `build123d_mcp` inside `execute()`.
