# {{part name}} ({{drawing number}}) — stepwise modelling specification v2

Fill this from the drawing first, then model, measure, verify and export with the connected
build123d-mcp server. Keep the original drawing as the independent acceptance basis: a
previously generated model, its parameters, or a previous prompt are **not** drawing evidence.
Skip the irregular-profile blocks for simple features.

## 1. Whole-part baseline and feature tree

Look at the overall form, the axial section and the primary functional features before the
located hole families, irregular windows and dress-ups. Construction order follows dependency.

| id | controlling dimensions, drawing evidence, dependencies | first pass: buildable / blocked | final: built / approximated / not built | measured verdict or smallest blocking question |
|---|---|---|---|---|
| F01 |  |  |  |  |

- Units: mm, deg.
- Origin: {{locatable point on the drawing}}
- Primary axis and positive direction: {{definition}}
- Front-view look direction; drawing right maps to model axis {{ }}; drawing up maps to model axis {{ }}
- Angular zero and positive sense: {{definition}}; view flip when changing view: {{yes/no}}
- Target solid count: {{n}}
- Protected: {{regions, minimum wall, faces that must not be pierced}}

Indentation = spatial containment. `depends` = build order. Enumerate per id and keep the named
datums (faces, axes, endpoints) that later features require.

```text
F01 {{base body}}
  F02 {{sub-feature}} (depends F01; start face, direction, termination)
```

## 2. Same-family shape discrimination

One row per instance. Trace along visible solid edges; centerlines, dimension lines, extension
lines and hidden lines are not boundaries.

| id and view / region | edge or end form distinguishing it from neighbours | position evidence (axis, two lines, endpoint) | evidence id and open questions |
|---|---|---|---|
|  |  |  |  |

Reuse geometry only when the drawing states symmetry or a pattern, or a dimension chain proves
identical profiles under identical transforms.

**Disputed segments**

| segment | zoom evidence | independent evidence | verdict / frozen dependents | new evidence required to reopen |
|---|---|---|---|---|
|  |  |  |  |  |

## 3. Per-feature blocks — duplicate for each id

### {{F id}} · {{name}} · {{base / additive / subtractive / dress-up}}

1. **Locate** — parent datum {{face / axis}}; local frame {{definition}}; position and direction
   from {{dimension chain}}; along {{direction}} to {{termination face / depth}}. For an angle
   state the vertex, start line, end line and sense. A two-line included angle is not a polar
   angle about the whole-part origin.
2. **Parameters and provenance** — prefix variables with the feature id. Each value is `drawn`
   (view, callout, controlled edge) / `derived` (inputs and formula) / `agreed` (user-confirmed
   convention) / `open`.

   | parameter | value | class | evidence / formula |
   |---|---|---|---|
   |  |  |  |  |

   Pixel estimates: cross-check only. If a decisive callout owner, dimension or datum is
   ambiguous, list the minimum information needed and pause this feature plus its dependents.
3. **Profile** — executable, with units and the local plane declared. Revolved sections may use
   `(r_mm, z_mm)`. For an irregular boundary list every segment from a locatable endpoint and
   close back to the start. Lines: both ends plus direction constraint. Arcs: both ends, centre
   and sweep, or a mid-arc point derived from dimensions. Fillets: **between which two
   segments**, radius, tangent-point method. Do not default end edges to radial or fillets to
   one radius.

   ```python
   # local XY plane, points are (x_mm, y_mm, 0), in walk order
   profile = [
       ("line", p0, p1),
       ("arc", p1, pm, p2),   # pm must lie on the arc, not at the chord midpoint
       ("line", p2, p0),
   ]
   constraints = []           # e.g. [{"kind": "tangent", "after": 0}]
   ```
4. **Construct** — verify endpoint continuity, closure, no self-intersection, declared tangency
   and its direction, then make the face, extrude or revolve. One feature per `execute()`. If
   the kernel fails, change construction order, tangent solving, or tool overhang — never
   shrink a radius, shift an end edge, or loosen a tolerance. Report conflicting segment ids.
5. **Accept** — measure on `result` after the boolean. Confirm at least one shape difference and
   one location difference against the drawing.

   | feature / segment | drawing evidence and expectation | measured on the solid (section, datum, unit) | allowed deviation and source | pass / mismatch / unverified |
   |---|---|---|---|---|
   |  |  |  |  |  |

## 4. Execution and delivery log

| phase | tool | call elapsed | retry reason |
|---|---|---|---|
|  |  |  |  |

- Formal export: `export_drawing` requirement list frozen before modelling — attach it here.
- Blocked items carried into the report: {{list}}
