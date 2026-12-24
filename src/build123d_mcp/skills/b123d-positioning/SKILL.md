---
name: b123d-positioning
description: Assembly positioning, alignment and mating workflow for build123d — coordinate frames, .located() versus .moved(), joint types, and numeric fit checks with align_check() and clearance().
---

# Position, Align and Mate build123d Geometry (b123d-positioning)

Use this skill when placing parts, defining mating datums, or checking that an
assembly is aligned — "put this cover on the base", "centre the boss on the
plate", "make these two faces flush", "the pin should sit in the bore with 0.2 mm
clearance".

Every placement answers two questions: **which frame** the numbers are in, and
**whether the placement replaces or composes** the shape's current location.
Getting those two right is most of the work; joints and numeric checks make the
result durable.

## Step 0 — Know the frame you are in

- build123d is right-handed, +Z up, millimetres.
- A sketched shape lives in its plane's **local** coordinates: `BuildSketch()` uses
  `Plane.XY`, `BuildSketch(Plane.XZ)` uses that plane's own XY. Sorting a sketch's
  edges by the global `Axis.Z` is meaningless on a non-default plane — sort by the
  local-axis equivalent (`Axis.Y` for an XZ sketch).
- A primitive's placement is set by its `align` argument (Step 2). Anything you then
  apply with `Pos` / `Rot` is relative to that datum.
- Selectors (`shape.faces()`, `shape.edges()`) return the shape's **current** (placed)
  geometry in world coordinates — re-select after a move that changes the topology.

## Step 1 — Place with Align, Pos and Rot

- `Align` sets where the primitive's datum sits relative to the origin:
  `Box(10, 5, 3, align=(Align.MIN, Align.MIN, Align.MIN))` puts a corner at the origin;
  `align=(Align.CENTER, Align.CENTER, Align.MIN)` centres XY and sets the base at Z=0.
- `Pos(x, y, z)` is a `Location` (translation). `Rot(X, Y, Z)` is a `Rotation` (Euler
  degrees). Compose them parent-first, left to right: `Pos(0, 0, 20) * Rot(0, 0, 45)`.
- When a local rotation axis matters, prefer explicit direction vectors or an axis-angle
  `Rotation((x, y, z), angle)` over an Euler spelling — the Euler numbers do not reveal the
  axis the part actually turns about.

## Step 2 — Primitive centering surprises

This is the most common placement bug:

- With **no `align=`**, build123d's primitives are **centred** on the origin: `Box(…)` about
  its centre, `Cylinder(r, h)` about its mid-height (it spans −h/2 … +h/2, so its base is at
  Z=−h/2, not 0). `Sphere` is centred.
- `align=None` keeps the primitive's **raw datum**: a cylinder based at Z=0, a box from a corner.
- To put a cylinder's base on Z=0, either
  `Cylinder(r, h, align=(Align.CENTER, Align.CENTER, Align.MIN))` or
  `Pos(0, 0, h / 2) * Cylinder(r, h)`.
- Always confirm the placed extents with `measure()` before building on the shape — the bounding
  box tells you where it actually landed.

## Step 3 — Replace vs compose: .located() vs .moved()

- `shape.located(loc)` **replaces** the shape's location with `loc`.
- `shape.moved(loc)` **composes** `loc` onto the current location; `loc * shape` does the same.
- Consequence: `.located(Pos(...))` after a rotation **discards the orientation**, while
  `.moved(Pos(...))` keeps it. Choose deliberately:

  ```python
  part = Box(10, 10, 4).moved(Rot(0, 0, 90))     # rotated 90° about Z
  a = part.located(Pos(20, 0, 0))                # orientation LOST — translated only
  b = part.moved(Pos(20, 0, 0))                  # rotated AND translated (composed)
  ```

- A placement shares geometry: `Pos(...) * part`, `.moved()` and `.located()` place the same
  geometry again, so a part placed many times is one part. A placement that needs its own B-rep
  copies it first with `BRepBuilderAPI_Copy`.
- `mirror(shape, about=Plane.YZ)` makes **new geometry**, not a placement — it is a part of its
  own.

## Step 4 — Mate parts with joints

Joints express a relationship between datums without hand-solving the placement, and they
survive a later move of the parent. Prefer them over raw `.moved()` for assemblies.

```python
from build123d import *

plate = Box(20, 20, 5)
RigidJoint("mount", to_part=plate, joint_location=Location((0, 0, 2.5)))

pin = Box(2, 2, 10)
RigidJoint("base", to_part=pin, joint_location=Location((0, 0, -5)))

plate.joints["mount"].connect_to(pin.joints["base"])   # pin snaps onto plate
show(plate, "plate")
show(pin, "pin")
```

- `RigidJoint(label, to_part, joint_location)` — fixed, no degrees of freedom. Two parts whose
  rigid joints are connected move as one.
- `RevoluteJoint(label, to_part, axis, angular_range)` — a hinge (one rotation).
- `LinearJoint(label, to_part, axis, linear_range)` — a slider (one translation).
- `CylindricalJoint(label, to_part, axis, …)` — rotate and translate on one axis;
  `BallJoint(label, to_part, joint_location, angular_range)` — three rotations, no translation.
- `parent.joints[a].connect_to(child.joints[b])` places the child so the two joints coincide —
  call it on the joint that stays put. For a movable joint, pass the pose:
  `connect_to(child.joints["slide"], position=10)` or `angle=45`.
- Connect the joints **before** you build the enclosing `Compound`, so the placed children go in.

## Step 5 — Assert the mate numerically

A render shows arrangement; a number comes from the geometry. State the mating features and
the relationship in Python, then assert it with a tolerance.

Inside `execute()`, compute the gap from the actual faces:

```python
import build123d as bd

base = get_object("base")
lid  = get_object("lid")

fixed  = base.faces().sort_by(bd.Axis.Z)[-1]   # base's world-Z top
moving = lid.faces().sort_by(bd.Axis.Z)[0]     # lid's world-Z underside
n = fixed.normal_at(fixed.center()).normalized()
m = moving.normal_at(moving.center()).normalized()
signed_gap = (moving.center() - fixed.center()).dot(n)
parallel_err_deg = min(n.get_angle(m), n.get_angle(-m))
print(f"gap={signed_gap:.3f} mm, parallel error={parallel_err_deg:.3f}°")
assert abs(signed_gap - 0.5) < 0.01, "lid seat gap is wrong"
assert parallel_err_deg < 0.1, "lid is not parallel to the base"
```

Or use the built-in checks:

- Inside `execute()`: `align_check(a, b, axis="Z", mode="flush")["delta"]` (also
  `mode="center"` and `mode="clearance"`), and `clearance(a, b)["clearance"]` for the nearest-face
  gap. Both return Python floats you can branch on.
- As MCP tools on named objects: `compare(a="base", b="lid", kind="align", axis="Z", mode="flush")`
  and `compare(a="pin", b="bore_part", kind="fit")`.
- `measure("part")` for bbox/volume sanity of each placed part.

A plane-gap and parallelism test does **not** establish lateral alignment or that the face
footprints overlap, and accepting either parallel direction misses a flipped part. Add a lateral
check when the design needs it:

```python
lateral = (moving.center() - fixed.center()) - signed_gap * n
print("lateral offset:", lateral.length)
```

## Pitfalls

- `.located()` replaces, `.moved()` composes — the single most common silent placement error.
- `Cylinder` is Z-centred and `Box` is centred by default; set `align=` or offset with `Pos`.
- Order of composition matters: `Pos(...) * Rot(...)` ≠ `Rot(...) * Pos(...)`.
- Labels name occurrences; register each placed part with its own `show(shape, "name")`.
- Confirm a selector's guess with `resolve("part", ".faces().sort_by(Axis.Z)[-1]", label="top")`
  before trusting `[-1]` / `[0]` on a placed part.
- A joint moves the child; connect on the joint that should stay put.

Adapted from text-to-cad (MIT, https://github.com/earthtojake/text-to-cad).
