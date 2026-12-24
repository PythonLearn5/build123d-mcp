# Repository Instructions — CAD modelling via build123d-mcp

This workspace drives the **build123d-mcp** MCP server. It is a stateful modelling
session, not a code generator. Millimetres and degrees unless stated otherwise.

## Hard rules

0. **Spec gate.** For any drawing-driven part, `specs/<drawing-number>.md` must exist and be
   read before the first modelling `execute()`, and the build may use only the parameter
   names it declares. If it is missing, load the `b123d-feature-spec` skill and write it
   first. Unresolved items freeze their own dependents, not the whole part.
1. **Geometry only through MCP tools.** Never model by writing a standalone Python script
   and running it in the shell; never re-implement build123d with trimesh / numpy /
   cadquery. Use `execute` / `execute_file`. This forbids the *shell run*, not the file:
   when the user asks for a standalone script or a STEP deliverable, write the plain
   build123d `.py` as the deliverable and still prove the geometry through `execute`.
2. **Start a model with `reset()`**, then every `execute` payload begins with
   `from build123d import *`, and the final shape is bound to `result`. Never import
   `build123d_mcp` inside `execute()`.
3. **Call `list_helpers()` once before writing build code.** It returns the real signatures
   of the injected helpers (`safe_cut`, `safe_fuse`, `clean_shape`, `wire_from_segments`,
   `section_loops`, `inspect_window`, `spur_gear`, …). Prefer `safe_cut` / `safe_fuse` over
   raw booleans — they warn on a no-op cut and on coincident-face traps the kernel hides.
4. **Author for editability.** Declare named parameters with units in a block at the top and
   build from them. No inline magic constants; derive positions from parameters, selectors
   and datums, never hand-computed coordinates.
5. **Verify numerically before visually.** After every boolean call `measure()` and confirm
   face count and volume moved as expected. After positioning assembly parts call
   `compare(a=..., b=..., kind="fit")` — status must be `touching` or `apart`, never
   `interpenetrating`. Only then `render_view()`.
6. **Checkpoint before risk.** `save_snapshot(name)` before any fillet chain, shell, loft,
   boolean on an import, or repair. On failure recover with `restore_snapshot` or `reset` —
   do not layer fixes onto a broken state. A snapshot restores geometry only; re-sync
   `result` and any variables created after it.
7. **Never edit an exported artifact.** STEP / STL / 3MF are derived outputs. Change the
   source and re-run `execute()`.
8. **Before final export:** `validate()`, then `design_audit()` for parameter robustness,
   then `export()`. `validate()` is a fast in-loop screen; `export()` runs the authoritative
   gate and can still reject. For a drawing-conformant single part use `export_drawing(...)`
   against a requirement list frozen before modelling — never reverse-engineer requirements
   from the finished solid.
9. **Write inside the allowed roots.** The server restricts output to
   `BUILD123D_ALLOWED_ROOTS`; an export path outside it fails. Put artefacts under the
   workspace, and name preview files distinctly from formal ones.

## Standard and repeated parts — check the library first

For a bearing, fastener, shaft, seal, bracket or anything this project already models, call
`search_library("keyword")` **before** reaching for `bd_warehouse` or hand-building, then
`load_part("name", '{"param": value}')` on a hit — no second lookup. A hit carries the
project's own conventions and wins over an equivalent catalogue class. Keywords match
case-insensitive substrings over name + description + category + tags, so Chinese terms such
as 轴承 / 深沟球轴承 work when the library tags them. Both tools exist only when the server
runs with `--library`; if they are missing from `tools/list`, skip straight to `bd_warehouse`,
and hand-build from primitives if that misses too.

## MCP resources are not reachable from here

OpenHands consumes MCP **tools only** — `resources/list` and `prompts/list` are never
called, so `build123d://quickref`, `://selectors`, `://bd_warehouse` and `://drafting`
will not arrive. Get the equivalent from `workflow_hints()` and `list_helpers()` — both are
tools, so they do arrive — from the loaded skill bodies, or by asking. Do not spend turns
trying to fetch a resource URI.

## Load a skill for any long procedure

The rules above are the only always-on geometry guidance. For a full procedure, invoke the
matching skill instead of improvising:

| Situation | Skill |
|---|---|
| Turn a drawing into a feature ledger before building | `b123d-feature-spec` |
| Build or rebuild a part / assembly | `b123d-modeling` |
| Change an existing model and prove the delta | `b123d-edit` |
| A solid fails the validity gate | `b123d-repair` |
| Iterate until the gate passes | `b123d-repair-loop` |
| Position or mate several parts | `b123d-positioning` |
| Multi-part layout, envelope, assembly drawing set | `b123d-project-layout` |
| Design-for-manufacturing review (`--specialist-tools`) | `b123d-dfm-cnc` / `-molding` / `-printing` / `-sheet` |

## Reporting

Report measured numbers from `measure`, never estimates. State exported file paths exactly
as the tool returned them. When `execute` errors, show the error and explain the cause before
retrying. Describe what a render actually shows, so a mismatch is caught rather than assumed.
Say plainly which acceptance items are `unverified` — that is not a pass.
