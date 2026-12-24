# Ledger tables, provenance and timing

Load this when filling `specs/<drawing-number>.md`. Keep the column order; downstream
checks and the acceptance export assume it.

## Whole-part baseline

Record before any feature:

- Units: mm and degrees.
- Origin — a point locatable on the drawing, not "the model origin".
- Primary axis and its positive direction.
- Front-view look direction, and which model axis maps to drawing right / drawing up.
- Angular zero and positive sense. State explicitly whether a view flip applies when you
  change view.
- Target solid count.
- Protected regions: minimum wall, faces that must not be pierced.
- Named datums (faces, axes, endpoints) that later features will need — keep them, they are
  the reason the tree is ordered the way it is.

## Feature tree ledger

The first draft of this table lands on disk before any geometry is built.

| id | controlling dimensions, drawing evidence, dependencies | first-pass disposition: buildable / blocked | final: built / approximated / not built | measured verdict, or the smallest blocking question |
|---|---|---|---|---|

Before any second-round verification, re-count the whole table and do every other buildable
item first. Per id record `action | attempts made | new independent evidence count | measured
elapsed, or not collected`. An unconfirmed item freezes only the dependencies listed against
it, never the whole part.

## Same-family discrimination table

One row per instance, not one row per feature name.

| id and the view / region it sits in | edge or end form that distinguishes it from its neighbours | position evidence: which axis, which two lines, which endpoint | evidence id and open questions |
|---|---|---|---|

Position evidence must be signed offsets or directed angles. "Roughly centred" is not
evidence. When you crop to see a detail, the crop must retain the leader arrow, the witness
lines and the reference axis; where an arrow crosses regions, cite the full view alongside
the crop.

## Parameter provenance

Every value gets exactly one class:

| class | meaning |
|---|---|
| `drawn` | read directly off a view, with the callout and the controlled edge named |
| `derived` | computed — record the inputs and the formula |
| `agreed` | a convention the user confirmed — record who and when |
| `open` | unresolved — record the smallest question that would close it |

Pixel estimates are a cross-check only. They never act as a nominal value or as a tolerance.

If the callout's owner, the dimension itself, or the datum is ambiguous **and** it decides
geometry: list the minimum information needed, pause that feature and its dependents, and
continue with unrelated steps.

## Disputed-segment ledger

One row per segment.

| segment | zoom evidence | independent evidence | verdict / frozen dependents | new evidence required to reopen |
|---|---|---|---|---|

Do not refit repeatedly without new evidence. While independent control points are
unapproved, freeze every dimension derived from pixels. Re-cropping the same image, editing
the construction, or measuring again are new attempts, not new evidence.

## Acceptance table

| feature / segment | drawing evidence and expectation | measured on the solid (section, datum, unit) | allowed deviation and its source | pass / mismatch / unverified |
|---|---|---|---|---|

The deviation source is a drawing value, a tolerance table, or a user-confirmed convention.
`unverified` is not a pass. Use distinct states — `FAIL` for a measured mismatch,
`not_built` when confirmed absent, `unresolved` for missing evidence or an unsupported check.
Do not collapse them all into one "to confirm".

## Timing

Record `phase | tool | call elapsed | retry reason`. Keep drawing-reading, construction
retries and acceptance calls as separate buckets. Do not count overnight idle gaps as tool
time. Do not double-charge shared work: never add per-row times back onto a total that
already includes them.
