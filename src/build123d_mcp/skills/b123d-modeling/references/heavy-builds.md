# Heavy builds and raw-OCCT recipes

Open this file when an `execute()` step will not fit the timeout, or when the edit you need is
exactly one face — extending a boss along its own normal, deleting one fillet — where adding or
cutting a whole primitive leaves the old face stuck inside the result.

Builder/algebra syntax is in `build123d://quickref` and is not repeated here.

> **build123d 0.15+** ships `nanocct` instead of `OCP`. Where an example below says
> `from OCP.X import ...`, write `from nanocct.X import ...`; `version()` shows which
> build123d you have.

## Why a coincident fuse fails

For additive edits, avoid exactly coincident faces: they often do not fuse into a clean solid.
Interpenetrate slightly, bury the added feature into the base, or extend-and-trim with one planar
cut. An occasional `validate()` PASS that `export()` still rejects is expected on exactly these
joins, and also on near-tangent faces or a huge imported B-rep, because the export gate re-checks
the written STEP. For imported solids, prefer targeted solid repair over broad shape healing; global
healing can reorient faces or collapse volume. When a validity or export failure has a recognizable
topology pattern, call
`repair_advice(error_text=..., goal=..., context=...)` before writing the repair code — it returns
generic recipes and stop conditions for the agent to implement explicitly in `execute()`, rather
than silently mutating the B-rep. For an edit to a boss with a central bore, call
`find_bored_bosses()` first to enumerate plausible bore/cap candidates and detect split cap faces
before choosing a construction method.

## Extending a boss, or relocating any planar/annular face along its own normal

Raising a bore's counterbore opening or moving a shoulder is a common instance of the
coincident-face trap, and has a better fix than interpenetrating. These features have a constant
cross-section at the join, so unioning a new cylinder, tube or ring on top — butt-joined or buried
with overlap — often leaves the old face stuck as a duplicate internal face the fuse will not
dissolve (`validate()` FAILs with "N mesh non-manifold edge(s) — faces meet >2-ways", the two
pieces stay separate solids, or a `validate()` PASS is followed by an `export()` failure after the
STEP round-trip re-checks orientation on the old face's remnants).

If `find_bored_bosses()` reports a single complete cap face, extrude the feature's *own* face
instead of adding a separately-built primitive — a face extruded from the part's own boundary
shares the exact underlying geometry, so a follow-up fuse dissolves it cleanly where a
coincidentally-matching new primitive would not, even when it is positioned to match exactly.

If the cap is split across multiple faces, do **not** extrude one face and then try to sew the
damaged result. Build an explicit full-profile extension/sleeve from the measured bore axis and
opening plane, fuse with small overlap, and re-cut the central bore continuously through old plus
new material. This is the same generic pattern returned by `repair_advice()` as
`split_bored_boss_extension`.

If the boss/annular edit still fails, pass the gate text and edit goal to `repair_advice()`. The
`split_bored_boss_extension` and `export_roundtrip_sliver_cleanup` recipes capture the safer
fallback: measure the true feature axis, build an explicit full-profile extension, recut the bore
continuously, then remove only near-zero old-plane slivers if the written STEP roundtrip exposes
them.

### One-sided (extend or relocate toward a target on one end only — the more common case)

`BRepFeat_MakePrism` turns the face into a prism *feature* that extends the existing topology in
place, so there is no second solid to fuse at all. Take the direction from the seat's own normal —
never hardcode an axis, since a boss off the part's dominant axis (tilted, horizontal, on a cast
body) needs its own direction, and a wrong one silently collapses the result to zero volume with
`IsDone()` still True:

```python
from OCP.BRepFeat import BRepFeat_MakePrism
from OCP.gp import gp_Dir
# seat = the planar face to move (an annulus if it rims a bore or coaxial hole)
n = seat.normal_at(seat.center())
mk = BRepFeat_MakePrism(part.wrapped, seat.wrapped, seat.wrapped, gp_Dir(n.X, n.Y, n.Z), 1, True)
mk.Perform(delta)  # delta = distance to move along the axis
if not mk.IsDone():
    raise RuntimeError("BRepFeat_MakePrism failed — seat face may not belong to part's topology")
extended = Solid(mk.Shape())
```

### Symmetric (both ends of a boss grow by the same total amount)

No raw OCCT needed — `extrude()` each end-cap face along its own normal by half the total growth,
then fuse both onto the same running result (fusing the second extension onto the original `part`
instead of the already-extended result would silently discard the first end's growth):

```python
half = delta / 2   # delta = TOTAL growth; each end grows by half
top_ext = extrude(top_seat, amount=half)       # top_seat, bottom_seat = the boss's two end-cap faces
bottom_ext = extrude(bottom_seat, amount=half)
extended = part.fuse(top_ext).fuse(bottom_ext)
```

Either way, extruding the actual face preserves the exact cross-section — a coaxial bore or hole
extends along with the OD — so verify by re-measuring the moved face's new position, not just that
`validate()` passed; a `validate()` PASS on this construction can still fail the stricter
`export()` round-trip check, which is the signal to switch from add-and-fuse to this technique if
you have not already.

## Removing one small feature (a fillet, chamfer, or sliver)

This is the subtractive mirror of the same trap. A boolean cut broad enough to reach the feature
almost always removes more than the feature itself — the cutter's own profile rarely matches the
feature's exact geometry, so it shaves material off adjacent faces too and can trigger unrelated
topology merges elsewhere in the part. Defeature the exact face(s) instead:
`BRepAlgoAPI_Defeaturing` removes only the named face and extends its neighbours to close the gap,
changing nothing beyond the feature's own volume.

The code, the strict single-solid unwrap, and the mandatory volume check are Rung 3 of
`build123d://skill/repair` — read that before running a defeature, because defeaturing can silently
fill an internal bore whose wall included the removed face.

Verified on a boss with a root fillet: a broad annular cut removed **13×** the fillet's own volume
(it also shaved the adjacent straight boss wall) and grew the face count; defeaturing the exact
torus face removed only the fillet's volume and *reduced* the face count, since the neighbouring
faces extend and merge instead of adding new ones. If the volume delta from a cut is much larger
than the feature you meant to remove, that mismatch is the signal to switch to this technique, not
to trim the cutter's dimensions further.
