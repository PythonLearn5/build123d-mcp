---
name: b123d-project-layout
description: Project layout conventions for build123d-mcp — canonical model.py, a named parameter block, parts modules and execute_file() provenance, so a CAD project stays reproducible from code.
---

# Lay Out a build123d-mcp Project (b123d-project-layout)

Use this skill when starting a CAD project, adding parts to one, or deciding where the canonical
source, helpers and deliverables go. The goal is a project that is reproducible from code: anyone
can rerun it and get the same geometry.

## Step 0 — A layout that works

```
<project>/
  model.py              # the canonical model; run with execute_file("model.py")
  parts/                # optional: one module per part as the project grows
    __init__.py
    plate.py
    chassis.py
  lib/                  # shared helpers and constants: plain modules
    __init__.py
    holes.py
  scripts/              # reproducible scripts dumped from a session
    plate.py
  STEP/  STL/           # written on request by export() / bank_candidate()
  tmp/                  # scratch: snapshots, renders
```

- The canonical **`model.py`** is the source of truth. Build it in a session if you like, then write
  it out and run it with `execute_file()`.
- Keep parts and helpers as **importable modules** as the project grows; the canonical file imports
  them rather than duplicating constants.
- Output folders exist only once someone asks for files. A one-off part can be a single `model.py`
  in a flat folder.

## Step 1 — Write model.py with a named PARAMETERS block

Author for editability: the numbers a person will tune live in one block with units, and the
geometry is derived from them.

```python
from build123d import *

# --- parameters (mm) ---
LENGTH = 80.0
WIDTH = 50.0
THICKNESS = 6.0
BORE_D = 8.0
FILLET_R = 3.0

with BuildPart() as p:
    Box(LENGTH, WIDTH, THICKNESS)                        # base
    Cylinder(BORE_D / 2, THICKNESS, mode=Mode.SUBTRACT)  # secondary feature
    fillet(p.part.edges().filter_by(Axis.Z), radius=FILLET_R)

result = p.part            # execute_file() promotes `result`
# show(result, "bracket")  # or register a named object instead
```

- Assign the final shape to **`result`** (or call `show(shape, "name")`).
- Run it:

  ```python
  execute_file(path="model.py", result_name="result")
  ```

  `execute_file()` runs the file in a **clean namespace**, so the file must import build123d itself
  and be self-contained. It promotes the named result and returns the source's **SHA-256** for
  provenance.
- After a rebuild, verify through the MCP tools as usual:
  `measure("result")` → `validate("result")` → `design_audit()` → `render_view()` → `export()`.

## Step 2 — Keep helpers in modules

- Put shared constants (`lib/holes.py`) and reusable builders (a boss, a selector, a filter) in plain
  modules and import them from `model.py`.
- Keep module-level code to numbers, tuples and imports; do the kernel work inside functions.
- Confirm an import works in a fresh `execute()` before relying on it in `model.py` — a missing
  module makes the whole rebuild fail.

## Step 3 — Know how a rebuild behaves

`execute_file()` is atomic and provenance-aware:

- On success, the parsed model is promoted and its source hash appears in `session_state()`. Pass
  `snapshot="before_v2"` to checkpoint the promoted geometry.
- On failure — a syntax or runtime error, a timeout, no shape, or a missing `result_name` — **the
  previous valid model is preserved**, so a bad edit does not sacrifice the last good checkpoint.
  Fix the file and run it again.
- Because of this, a global rebuild is safe: change the canonical source, rerun, and compare the new
  result against the saved floor (`diff_step`, bbox, feature counts) before exporting.

## Step 4 — Dump a reproducible session script

`script(save_to="scripts/plate.py")` joins every successfully executed block in the session into one
script (prepending `from build123d import *` when it is missing) and writes it to the path. Use it to
capture work done interactively so it can be committed and rerun. Prefer the canonical `model.py` as
the long-term source of truth; use a dumped script for quick capture or to hand off a one-off build.

## Step 5 — Deliverables and version control

- Write files only on request: `export("bracket.step", "step", object_name="result")`, and
  `bank_candidate("bracket.step", object_name="result", snapshot_name="final")` to promote through
  the written-and-reimported gate.
- Every exported file is reproducible from the code, so ignore the output folders unless the person
  wants them committed:

  ```gitignore
  /STEP/
  /STL/
  /tmp/
  __pycache__/
  ```

- Commit vendor inputs (STEP files you were given): they are irreplaceable.
- Keep `model.py` and `lib/` under version control — the design lives as code, not as the exported
  artifact.

Adapted from text-to-cad (MIT, https://github.com/earthtojake/text-to-cad).
