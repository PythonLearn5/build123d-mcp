---
name: b123d-rules
description: >-
  The always-on hard rules for a build123d-mcp session: the spec gate (feature-prompt template
  plus 参数.json ledger before the first modelling execute), the default working loop, geometry
  only through MCP tools, helper discovery, editable authoring, numeric-before-visual verification,
  snapshot-before-risk, library-first standard parts, export ordering, and allowed-root writes.
  Load for any task that builds, modifies, measures, exports or reviews 3D geometry here, before
  any longer procedure skill. Not for CAD questions outside this server.
triggers: ["build123d-mcp", "MCP", "规则", "会话", "零件", "模型", "几何", "实体", "3D", "导出", "execute", "measure", "validate", "snapshot", "geometry", "hard rules", "提示词", "模板", "参数.json", "feature prompt"]
---

# Hard rules for a build123d-mcp session

This workspace drives the **build123d-mcp** MCP server: a stateful modelling session, not a code
generator. Millimetres and degrees unless stated otherwise. `default_prompt.md` at the repo root is
this material in system-prompt form; inside a session this skill is authoritative, and any
`AGENTS.md` block from an earlier install should be cleared. Tools-only harnesses never receive the
`build123d://…` resources — use `workflow_hints()` and `list_helpers()`, both tools, or the
references below.

## Hard rules

0. **Spec gate — two artefacts before geometry.** For any drawing-driven part,
   `specs/<drawing-number>.md` (the step-by-step modelling prompt) and
   `specs/<drawing-number>_参数.json` (the parameter ledger) must exist and be read before the first
   modelling `execute()`, and the build may use only the parameter names they declare. Fill the
   prompt from `assets/feature_prompt_template_v1.md` — one numbered feature per row: what it is,
   what it depends on, its controlling dimensions, its acceptance evidence — and give the ledger one
   node per feature in the same parent/child tree. Freeze both first; an unresolved item freezes its
   own dependents, not the whole part. See `references/prompt-template.md`, `references/params-json.md`.
1. **Geometry only through MCP tools.** Never model by writing a Python script and running it in the
   shell; never re-implement build123d with trimesh / numpy / cadquery. Use `execute` /
   `execute_file`. This forbids the *shell run*, not the file: a requested standalone script or STEP
   deliverable is written as plain build123d code and still proved through `execute`.
2. **Session model.** `reset()` before a new part. Every payload begins with
   `from build123d import *`, the final shape binds to `result`, and `build123d_mcp` is never
   imported inside `execute()`. The namespace persists, so one feature is one more `execute()`.
   `show(shape, "name")` registers a part for `render_view(objects=)`, `measure(object_name=)`,
   `compare(a=,b=)` and `export(object_name=)`.
3. **Call `list_helpers()` once before writing build code** — real signatures of the injected
   helpers (`safe_cut`, `safe_fuse`, `clean_shape`, `wire_from_segments`, `inspect_window`,
   `save_json`, …). They need no import and are *not* build123d, so `from build123d import safe_cut`
   fails. Prefer `safe_cut` / `safe_fuse` over raw booleans: they warn on a no-op cut and on
   coincident-face traps the kernel hides.
4. **Author for editability — a design to edit, not a shape to render.** Named parameters *with
   units* in a block at the top; build from them, never from inline magic constants or
   hand-computed coordinates. Derive positions from parameters, selectors and datums; order the
   build base → secondary features → finishing; one feature per `execute()`.
5. **Verify numerically before visually.** After every boolean, `measure()` and confirm face count
   and volume moved as expected. After positioning parts, `compare(a=…, b=…, kind="fit")` must be
   `touching` or `apart`, never `interpenetrating`. Only then `render_view()`. Do not render what
   `measure` already confirmed — see `references/session-loop.md` for when to render and how.
6. **Checkpoint before risk.** `save_snapshot(name)` before any fillet chain, shell, loft, boolean
   on an import, or repair. On failure `restore_snapshot` or `reset` — never layer fixes on a broken
   state. A snapshot restores geometry only, not the namespace: re-sync `result` and later variables.
7. **Standard and repeated parts — library first.** For a bearing, fastener, shaft, seal or bracket,
   `search_library("keyword")` **before** `bd_warehouse`, then `load_part()` on a hit; a hit wins
   over an equivalent catalogue class. Both tools exist only with `--library`. Hand-build from
   primitives only when both miss.
8. **Derived outputs are never edited; writes stay in the allowed roots.** Change the source and
   re-run `execute()` instead of touching STEP / STL / 3MF. Output must be under
   `BUILD123D_ALLOWED_ROOTS` or the export fails; name preview files distinctly from formal ones.
9. **Before final export:** `design_audit()` → `validate()` → `export(filename=…, format="step,stl")`.
   `design_audit` flags parameters that break under a ±10% nudge; `validate()` is a fast in-loop
   screen, `export()` the authoritative gate that can still reject. For a drawing-conformant part use
   `export_drawing(…)` against a requirement list frozen *before* modelling — never reverse-engineered
   from the finished solid.
10. **2D drawings use the built-in drafting stack only** — `build123d.drafting` plus the
    `build123d_drafting` helpers; a drawing is done only when `lint_drawing()` reports zero
    violations. Never reportlab / matplotlib / cairosvg / svgwrite; install the missing package and
    retry instead. Loop and conventions: `references/session-loop.md`.

## 参数.json — three parameter states

Each feature node holds its own build parameters, bucketed by evidence and keyed with the name that
feature uses in `execute()` (F03 → `f03_depth`):

| Bucket | Means | Required fields | Consequence |
|---|---|---|---|
| `确认值` | printed on the drawing, proven by a frozen dimension chain, or user-approved | `value`, `unit`, `source` | may drive released geometry |
| `待确认值` | provisional — pixel read, convention, assumption | those + `needs` | build it, report it as 待确认, never a formal pass |
| `缺失值` | no defensible value yet | `question`, `blocks` | feature and dependents frozen; inventing a value is forbidden |

Formulas go under `派生` as expressions over confirmed keys, never retyped coordinates. The exec
namespace has no `open()`: read and write the ledger with file tools, re-declare that feature's own
keys at the top of its `execute()`, and let `save_json(stem, data)` capture measured results for
merging back. One number, one key name, shared by prompt, ledger and code.

## Load a reference or a skill on demand

| Need | Read |
|---|---|
| fill the per-feature prompt sections | `references/prompt-template.md` + `assets/feature_prompt_template_v1.md` |
| write or reconcile the parameter ledger | `references/params-json.md` |
| the working loop, render tips, geometry gotchas, drafting | `references/session-loop.md` |
| build / rebuild a part or assembly | skill `b123d-modeling` |
| change an existing model and prove the delta | skill `b123d-edit` |
| a solid fails the validity gate | skill `b123d-repair`, `b123d-repair-loop` |
| position or mate several parts | skill `b123d-positioning` |
| multi-part layout, envelope, project structure | skill `b123d-project-layout` |
| DFM review (`--specialist-tools`) | skills `b123d-dfm-cnc`, `-molding`, `-printing`, `-sheet` |

## Reporting

Report measured numbers from `measure`, never estimates, and exported paths exactly as returned. When
`execute` errors, show the error and explain the cause before retrying. Describe what a render actually
shows, so a mismatch is caught rather than assumed. Name which acceptance items stay `unverified` — an
open `待确认值` or `缺失值` is not a pass.
