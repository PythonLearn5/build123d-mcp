---
name: b123d-repair-loop
description: Closed-loop CAD repair workflow that iterates execute, validate and verify_spec against a saved valid baseline with a regression gate, so a repair that fixes one defect cannot silently break an already-correct feature.
---

# Closed-Loop Repair with a Regression Gate (b123d-repair-loop)

Use this skill when you are **iterating** on a model — fixing a gate failure, a
wrong dimension, or a missing feature — and the risk is that the fix for one
problem silently breaks another. It is the operating discipline around
[b123d-repair](../b123d-repair/SKILL.md): that skill says *which* repair to
apply; this one says *how to iterate safely* and how to know when you are done.

The rule this skill exists to enforce:

> **"The code ran without error" is not "the part is fixed."**
> A repair is complete only when the written shape passes the export gate **and**
> every requirement that already passed before the repair still passes.

Skipping the second half is how a fix for hole A quietly deletes fillet B — the
gate still PASSes, the volume barely moved, and the regression ships.

---

## The loop

Run these eight steps in order; each earlier step is cheap and each later step
is authoritative. Do not skip a verification step because the previous repair
"obviously worked".

1. **Build / load.** `execute()` for interactive construction, or
   `execute_file()` to run a source-backed `model.py` (records a revision in the
   design ledger — see `session_state()`). Register parts with
   `show(part, "name")` so later steps can address them by name.
2. **Validity check.** `validate()` (and, on any FAIL, `locate_gate_defects()`)
   — or the authoritative `export()` gate on the written STEP. This is the
   *structural* question: is it a well-formed, watertight, manifold solid?
3. **Expected-dimension check.** `measure()` for the numbers, and
   `verify_spec(spec=...)` / `check_model(expect=...)` to assert them against a
   declared intent (envelope, volume, hole pattern, wall thickness). This is the
   *design* question: is it the part that was asked for? A valid solid can still
   be the wrong solid.
4. **Localise the failing feature.** `locate_gate_defects()` for gate failures;
   `find_holes()` / `find_hole_patterns()` / `find_bosses()` / `find_countersinks()`
   to inventory recognised features; `diff_step(old, new)` to see exactly which
   faces/features moved between the last good revision and this one (it also
   reports which design-ledger revisions match each side).
5. **Classify the cause.** `last_error()` for the exact exception text, then
   `repair_advice(error_text, goal, context)` for the field-proven recipe that
   matches the defect class. Distinguish "self-introduced" (restore and rebuild
   that step) from "inherited" (an imported defect — surgery is justified).
6. **Write the repair explicitly.** Edit the build123d/OCP code in `execute()`
   with named variables and printed measurements — follow the repair ladder in
   [b123d-repair](../b123d-repair/SKILL.md). Never delegate the geometry change
   to an opaque heuristic; you must be able to reason about design intent.
7. **Roll back failed attempts before the next.** `restore_snapshot(name)` back
   to the pre-attempt state after a rung that fails — stacked failed repairs
   compound and obscure the real defect.
8. **Re-verify — gate AND regression.** Run `validate()`/`export()` again **and**
   re-run the `verify_spec` / `check_model` requirements from step 3 that passed
   before. The repair is done only when both are clean.

---

## Establish the regression baseline first

Before touching anything, capture the requirements that are *already*
satisfied. That snapshot is what the regression gate compares against.

- `bank_candidate(filename, object_name, snapshot_name="valid_baseline")` —
  promotes a shape to a durable STEP floor **and** saves the snapshot, but only
  when the written-and-reimported gate passes. From that moment a valid artifact
  exists on disk no matter what a later experiment does.
- `save_snapshot("valid_baseline")` — the in-memory equivalent when you are not
  yet ready to write a STEP.
- Freeze the *requirements* too: run `suggest_spec(object_name)` (or hand-write a
  spec) and `verify_spec` it against the baseline. The list of currently-PASSing
  requirements — not just "the gate passes" — is the contract a repair must not
  break.

A regression gate needs a baseline. If you never recorded which requirements
passed, you cannot tell a repair from a regression — so record them **before**
the first edit, not after the first surprise.

---

## The regression gate

After every candidate repair, compare the new evidence against the baseline
contract and require **each** of:

1. **Gate still passes** — `validate()` / `export()` on the new shape.
2. **No previously-passing requirement regressed** — re-run the same
   `verify_spec` spec / `check_model(expect=...)` call. Every requirement that
   was PASS must still be PASS; a new FAIL is a regression even if the original
   defect is gone.
3. **No collateral geometry change** — `diff_step(old, new)` should show changes
   confined to the feature you meant to touch (plus the defect's own faces). A
   large unclaimed planar offset or a dropped feature elsewhere is the
   silent-break signature.

If any of the three fails, treat it exactly like a failed repair: restore the
baseline and try the next rung or a different approach. A fix that trades one
defect for another is not a fix.

---

## Cautions

- **Verify on the written artifact, not the in-memory one.** An in-memory heal
  can be fake: `validate()` on the live shape passes, then the written-and-
  reimported STEP fails. Export to a throwaway path and read *its* gate verdict.
- **Volume/bbox are the cheap regression tripwire.** Compare before/after every
  boolean and every rung; a change on the scale of a *feature* (not of the
  defect) means the repair replaced your part with a different part.
- **A rewrap is not a repair.** If `show()` warns the shape was rebound but
  volume/topology/bbox are unchanged, nothing changed — the original defect is
  still there even though no error was raised. Move to the next rung.
- **One change at a time.** Apply and verify a single repair before the next, so
  a regression can be attributed to the change that caused it.
- **The gate is a screen, not a certificate.** Passing the export gate proves the
  solid is well-formed; it does not prove it is the *requested* part. Only the
  step-3 requirements do that — which is why the regression gate re-runs them.
