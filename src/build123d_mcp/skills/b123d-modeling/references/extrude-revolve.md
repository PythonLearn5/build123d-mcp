# Extrude, revolve and other sketch-to-solid operations

Read this file when turning a 2D profile into a solid: extrude, revolve, sweep, loft or thicken.
The profile must be closed; an open wire raises.

## Two ways to build

**Builder mode** — inside `BuildPart`, a `BuildSketch` becomes the profile and the operation
consumes it:

```python
from build123d import *
with BuildPart() as p:
    with BuildSketch() as sk:            # default plane: XY
        Circle(10)
        Rectangle(6, 6, mode=Mode.SUBTRACT)
    extrude(amount=15)
result = p.part
```

**Algebra mode** — build the profile as a face, then call the operation on it:

```python
profile = Circle(10) - Rectangle(6, 6)
result = extrude(profile, amount=15)
```

## extrude

```python
extrude(to_extrude, amount, dir=None, both=False, taper=0.0, clean=True, mode=Mode.ADD)
```

- The extrusion runs along the profile face's **normal** unless `dir` is given. A clockwise profile
  faces −Z and extrudes down; pass `dir=(0, 0, 1)` or list the points anticlockwise.
- `amount` is the distance. `both=True` extrudes half the amount each way; `taper` is a draft angle
  in degrees.
- `mode` picks the boolean: `Mode.ADD` (default, union), `Mode.SUBTRACT` (cut), `Mode.INTERSECT`
  (keep the overlap), `Mode.PRIVATE` (a reference shape that does not join the part).
- `thicken(face, amount)` gives a 2D face a thickness; `offset(sketch, amount=...)` resizes it.
- In builder mode, `until=` extrudes up to the next face instead of a fixed `amount`.

## revolve

```python
revolve(profiles, axis=Axis.Z, revolution_arc=360.0, clean=True, mode=Mode.ADD)
```

- The profile is a face (or sketches) offset from the revolution axis. A profile that touches the
  axis produces a solid; a profile that crosses the axis fails.
- Put the profile in the plane that contains the axis — `Plane.XZ` for `Axis.Z` — and offset it:

  ```python
  with BuildPart() as p:
      with BuildSketch(Plane.XZ):
          with Locations((12, 0)):
              Rectangle(4, 8)
      revolve(axis=Axis.Z)            # full 360°
  result = p.part
  ```

- `revolution_arc` below 360° makes a partial revolve (e.g. 180° for a half).
- A polyline profile gives one conical face per segment; use arcs or a spline where the surface will
  be seen. `EllipticalCenterArc` and `CenterArc` take `start_angle` and `arc_size`, not a start and
  an end angle.

## sweep, loft, thicken, mirror

- `sweep(profile, path=...)` drags a profile along a path — tubing, mouldings, anything with a
  constant cross-section along a curve.
- `loft()` bridges two or more sections in order; the profiles may differ in shape (a rectangle to a
  circle is a transition piece). Sections need consistent feature order, edge correspondence and
  orientation — equal sample counts alone do not guarantee the loft is right, and a smooth loft is
  one spline through all its sections. Use `ruled=True` when it must go only where the sections say.
- `thicken(face, amount=...)` turns a surface into a solid by adding wall thickness.
- `mirror(shape, about=Plane.YZ)` reflects across a plane; it does **not** union, so combine it
  (`half + mirror(half, about=Plane.YZ)`) or build it inside `BuildPart`.

## After building

- `measure()` after every boolean and check that `topology.faces` changed — an unchanged face/edge
  count means the boolean silently failed.
- `validate()` before exporting; the written STEP is re-checked by `export()`.
- Prefer `safe_fuse()` / `safe_cut()` over `+` / `-` when the operands may share a face (a
  coincident face can silently drop a body).

Adapted from text-to-cad (MIT, https://github.com/earthtojake/text-to-cad).
