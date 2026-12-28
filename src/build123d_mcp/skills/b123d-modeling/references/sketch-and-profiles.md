# Sketches, profiles and DXF

Read this file when building a 2D profile, outline, panel, gasket or flat pattern, or when
exporting a `.dxf`. A 2D profile is build123d sketch geometry that becomes a face, which you then
extrude, revolve, offset or export.

## A sketch is a face on a plane

Build a profile in a `BuildSketch` context (or as algebra), on a `Plane`; the result is a `Face`,
`Sketch` or `ShapeList`:

```python
from build123d import *

HOLE_D = 4.5

with BuildSketch() as cut:            # default plane: Plane.XY
    Rectangle(60, 40)
    Circle(HOLE_D / 2, mode=Mode.SUBTRACT)
result = cut.sketch                   # a single face
show(result, "gasket_profile")
```

- **Local axes, not global ones.** `BuildSketch(Plane.XZ)` builds in that plane's own XY. Sorting
  its edges by the global `Axis.Z` gives arbitrary results (every point has Z≈0 in plane
  coordinates); sort by the local-axis equivalent (`Axis.Y` for an XZ sketch) instead.
- **Winding sets the extrude direction.** A closed profile's face normal points out by its point
  order: `Polygon` points listed anticlockwise (seen from +Z) face +Z and extrude up; clockwise
  points face −Z and extrude down. `extrude(face, amount, dir=(0, 0, 1))` overrides it, and
  mirroring sampled points flips them.
- **Closing a profile.** `Rectangle`, `Circle`, `Ellipse`, `Polygon` and `Text` build closed
  geometry; inside `BuildLine`, `Line`, `CenterArc`, `RadiusArc`, `JernArc` and `Spline` build
  edges, and a closed `BuildLine` plus `make_face()` gives a face. Chain curves without repeating
  coordinates with `edge @ t` (position) and `edge % t` (tangent).
- **Offset, not hand-offset coordinates.** `offset(amount=...)` grows a profile (positive) or
  shrinks it (negative) and rounds outer corners unless `kind=Kind.INTERSECTION`. A negative amount
  at or beyond half the narrowest feature consumes the profile and raises.
- **Text** is `Text("REV B", font_size=6)`, written as glyph outlines — cut and marking toolchains
  consume geometry, not a text entity.

## Lay a profile on Z=0 for a clean flat export

A flat pattern derived from a 3D part is one of its faces, selected by what it is and laid on z=0:
`Pos(0, 0, -z) * face` for a face parallel to XY (where `z` is that face's height). Derive contours
from the part's real topology rather than redrawing them by hand; draw an outline by hand only when
there is no reliable 3D topology to derive it from.

## Export a DXF

The MCP exit is `export("gasket.dxf", "dxf", object_name="gasket_profile")` — it writes a
registered 2D sketch and echoes the exported bbox and edge count as the sanity check. A 3D
solid is rejected by this format; project it or take its face first.

When a shop needs named per-operation layers instead, build the file with `ExportDXF` (from
build123d) inside `execute()`. Pass an absolute path — a relative one resolves against the MCP
server's working directory, not the project's:

```python
from build123d import ExportDXF

exp = ExportDXF()
exp.add_layer("CUT", line_weight=0.5)
exp.add_layer("ENGRAVE", line_weight=0.25)
exp.add_shape(profile, layer="CUT")
exp.add_shape(mark, layer="ENGRAVE")
exp.write("/absolute/path/out/gasket.dxf")  # never a bare relative name
```

- Keep every drawn shape on z=0, at 1:1, in millimetres. A face taken from a solid sits at that
  solid's height, so move it down first.
- Give each CAM operation its own layer; a layer name says what it is for (a cut layer's profiles
  must close).
- **Curves stay curves:** each edge is written as one entity, so a filleted corner exports as an
  arc and a hole as a circle.

## Check a profile

- `measure()` confirms area, bbox and topology; every cut profile must close.
- `render_view(direction="top", projection="orthographic", save_to="tmp/gasket.png")` draws it the
  way a shop reads it — flat, from above.
- There is no DXF reader here: `export()` reports the written shape's bbox and edge count, so
  compare those against the profile, and review layers and layout in the CAM tool. Curves that
  overlap or leave a gap between endpoints are a drawing error, not a shop decision.

Adapted from text-to-cad (MIT, https://github.com/earthtojake/text-to-cad).
