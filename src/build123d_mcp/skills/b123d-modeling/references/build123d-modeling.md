# build123d modeling patterns

Read this file when constructing or repairing native CAD geometry inside the
build123d-mcp session. Shapes are built in `execute()` and registered with
`show(shape, "name")`; verify them with `measure()`, `validate()` and
`render_view()`. The build123d-mcp server is the execution and verification
authority.

## Contents

- [Selecting edges and faces](#selecting-edges-and-faces)
- [Placement and frame pitfalls](#placement-and-frame-pitfalls)
- [Kernel pitfalls](#kernel-pitfalls)

## Selecting edges and faces

Select by the feature's geometry or datum (normal, axis, plane, position, curve
type), and re-select after an operation that changes the topology. An operation
returns new native topology wherever it changed the solid, so an edge held from
before may not be the solid's own. Select a fillet's or chamfer's edges from the
solid it rounds, after that solid's last operation:

- `solid.fillet(radius, edges)` silently skips an edge that is not the solid's own (and fails when
  none is left); `solid.chamfer` fails on one;
- `bd.fillet(edges, radius)` rounds the solid the edges came from: given edges held from before a
  cut, it returns the solid without the cut.

Shape equality compares native handles, so `edge in solid.edges()` is true only for the
solid's own edge.

Inside `execute()`, prefer the injected selectors over hand-rolled filtering:

- `select_faces(shape, faces=<descriptor>)` or
  `select_faces(shape, kind="plane", direction=(0, 0, 1))` returns live faces by analytic
  geometry — no STEP indices. A descriptor list must uniquely match distinct faces.
- `find_edges(shape, geom="circle", radius=4.25, at_z=10.2)` and `find_faces(...)` filter for
  fillet/chamfer selection and print the match count, radii and Z levels so a wrong selection is
  visible before the fillet runs.
- `named_face(shape, "top")` returns the highest-Z face (also bottom/front/back/left/right).
- `shape.faces().filter_by(...)` / `.sort_by(...)` / `.group_by(...)`, `geotype` and `Select.LAST`
  inside a builder are build123d's own; the operator shortcuts (`|`, `>`, `<`) are summarised in the
  `build123d://selectors` resource.

Selector indices are not stable across rebuilds, so never index an unsorted `ShapeList`. Sort
first, then slice.

## Placement and frame pitfalls

- **Rotation frame:** Euler-angle spelling does not reveal a local rotation axis;
  explicit direction vectors or an axis-angle construction make the frame clear.
- **Primitive alignment:** with no `align=`, build123d's primitives are centred on the origin —
  `Box` about its centre, `Cylinder` about its mid-height (spanning −h/2 … +h/2). `align=None`
  keeps the primitive's raw datum instead (a cylinder based at Z=0, a box from a corner). Pass an
  explicit `align=(Align.MIN, Align.CENTER, Align.MIN)` when a corner or base should sit on the
  origin.
- **Absolute versus relative placement:** `.located(loc)` replaces the location; `.moved(loc)` and
  `Location * shape` compose it, so `.located()` after a rotation discards the orientation. See the
  b123d-positioning skill for the full treatment.
- **A face's winding sets its extrusion:** `bd.extrude(face, amount)` runs along the face's normal,
  so a `Polygon` whose points run clockwise (seen from +Z) faces −Z and extrudes down, and mirroring
  sampled points flips them. Give the direction (`dir=(0, 0, 1)`) or list the points anticlockwise.
- **A moved assembly's `intersect()` can miss:** on a moved `Compound` of nested assemblies,
  `intersect()` and `&` can walk the unmoved children. Intersect its placed `.solids()`, or use the
  injected `clearance(a, b)` helper / `compare(a="a", b="b", kind="fit")`.

## Kernel pitfalls

- **Build with build123d's constructions** (`bd.Cylinder`, not OCCT's
  `BRepPrimAPI_MakeCylinder`): the session keeps and can replay your `execute()` history, but a
  shape made by calling `OCP` directly in that history cannot be reproduced the same way. Where
  build123d has no construction for it (a hand-built B-spline surface), make that shape in its own
  `execute()` call and `show()` it, so the session can preserve the registered object.
- **Lofts:** sampled sections need consistent feature order, edge correspondence
  and orientation; equal sample counts alone do not guarantee it. A disconnected
  or self-crossing section produces misleading downstream loft failures, so check
  section wires as well as face validity. A ruled loft can localize a smooth-loft
  failure.
- **A smooth loft is one spline through all its sections,** so it goes where no section
  says: two sections added near the top of a 400 mm form moved its surface 77 mm near the
  bottom, and the result was still valid. Space sections evenly and carry a change in their
  values, not in more of them, or use `ruled=True`, which goes only where the sections say.
  A clearance is measured from the solid, never worked out from the sections.
- **A loft that ends in a `Vertex` ends in a cone point,** not a rounded cap, and on a blunt
  end it can stand millimetres past the point; rows added near the point to round it move
  the rest of the form. A shaded snapshot hides it; a render shows it.
- **A revolved polyline is one conical face a segment,** and a shaded picture draws a band
  for each. A profile that will be seen is arcs or a spline: one face. `EllipticalCenterArc`
  and `CenterArc` take `start_angle` and `arc_size`, not a start and an end angle.
- **Many tools:** cutting independent tools in one batch (`body - [a, b, c]`) avoids rebuilding
  the same intersection network; overlapping tools may need staged cuts, and oversized
  tool extents create needless intersections.
- **Near tangency or coincident boundaries:** a Boolean can return successfully
  with the wrong region or solid count; a direct profile construction of the same
  shape can avoid the intersection. `is_valid` does not catch it, and `&`, `-` and `+`
  make no promise of their own: where a result on a lofted or spline solid matters, hold it
  to what it must be (its `bounding_box()` inside both operands', its volume near the one
  expected) before building on it.
- **A Boolean that removes everything does not raise.** A cut returns an empty `Compound`,
  which places, labels and joins an assembly as a part with nothing in it. An intersection of
  parts that share nothing returns one too (`None` for two `Solid`s), and placing that fails
  with `Cannot move an empty shape`. Test `result.solids()` before labelling or placing a
  Boolean's result; the injected `safe_cut()` / `safe_fuse()` warn or raise when a body is
  silently dropped or the result is non-manifold.
- **Tangent chains and complex outlines:** OCCT's 3D fillets can fail or crash
  there; a profile bevel or a separately constructed transition is a workaround.
- **2D algebra:** a `ShapeList` takes part in Python list operations, which
  concatenate instead of fusing, and an empty intersection used as a cut removes nothing.
- **Periodic spline profiles:** a tapered extrude can fail on one (`Standard_TypeMismatch`), and
  inward offset and coincident-face fusion have failed on densely sampled ones; a simpler
  representation or an explicitly constructed offset works around it.
- **Validity is not correctness:** `is_valid` does not prove positive orientation, the requested
  shape, or suitability for a later Boolean. Run `validate()` for the structural gate and
  `measure()` for the numbers; a render only confirms appearance.
- **A seam is not a crack:** a cylinder or a revolved face has a seam edge that shows in CAD
  linework.

Adapted from text-to-cad (MIT, https://github.com/earthtojake/text-to-cad).
