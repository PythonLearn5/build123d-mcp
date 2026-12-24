"""有界的高难度实体配方，长度为 mm，角度为度。只在几何作业子进程中使用。"""

import math

from build123d import Axis, Edge, Face, Plane, Pos, Solid, Wire
from build123d_mcp.occt.BRepOffsetAPI import BRepOffsetAPI_ThruSections

from build123d_mcp.geometry_helpers import _gear_flank_points


def bounded(value, low, high, label, *, integer=False):
    types = (int,) if integer else (int, float)
    if type(value) not in types or not low <= value <= high:
        raise ValueError(f"{label} must be {'an integer ' if integer else ''}in [{low}, {high}]")


def _sections(wires):
    # 已有对应关系的截面不能由内核重新选接缝，否则大扭角会回绕。
    op = BRepOffsetAPI_ThruSections(True, False, 1e-6)
    op.CheckCompatibility(False)
    op.SetMaxDegree(3)
    for wire in wires:
        op.AddWire(wire.wrapped)
    op.Build()
    if not op.IsDone():
        raise ValueError("section loft failed")
    return Solid(op.Shape())


def _oval(chord, thickness, angle, x, z):
    wire = Wire(
        [
            Edge.make_ellipse(chord / 2, thickness / 2, start_angle=a, end_angle=a + 90)
            for a in (0, 90, 180, 270)
        ]
    )
    return Pos(x, 0, z) * wire.rotate(Axis.Z, angle)


def variable_screw(radius=6, core=4, length=18, lead_start=16, lead_end=24):
    """双棱椭圆轴，轴向导程 L(z) 线性变化，相位是 360/L(z) 的积分。"""
    for name, val in locals().copy().items():
        bounded(val, 0.5, 200, name)
    if not radius * 0.25 <= core < radius * 0.98:
        raise ValueError("require 0.25*radius <= core < 0.98*radius")
    n = math.ceil(24 * length / min(lead_start, lead_end))
    if n > 96:
        raise ValueError("station budget exceeded (maximum four turns at the shortest lead)")
    n = max(4, n)
    delta = lead_end - lead_start
    wires = []
    for i in range(n + 1):
        u = i / n
        turns = (
            length * u / lead_start
            if delta == 0
            else length * math.log1p(delta * u / lead_start) / delta
        )
        wires.append(_oval(2 * radius, 2 * core, 360 * turns, 0, length * u))
    return _sections(wires)


def twisted_blade(chord=20, thickness=4, span=30, taper=0.65, twist=35, sweep=5, wall=0):
    """实心叶片或双开口曲面壳；厚度由截面定义，不暗示恒法向厚度。"""
    bounded(chord, 2, 120, "chord")
    bounded(thickness, 0.05 * chord, 0.6 * chord, "thickness")
    bounded(span, 2, 200, "span")
    bounded(taper, 0.4, 1, "taper")
    bounded(twist, -75, 75, "twist")
    bounded(sweep, -span / 2, span / 2, "sweep")
    bounded(wall, 0, thickness * taper * 0.4, "wall")
    if 0 < wall < 0.05:
        raise ValueError("wall below 0.05 mm")

    def skin(inset):
        wires = []
        for i in range(9):
            u = i / 8
            scale = 1 + (taper - 1) * u
            wires.append(
                _oval(
                    chord * scale - 2 * inset,
                    thickness * scale - 2 * inset,
                    twist * u,
                    sweep * u * u,
                    span * u,
                )
            )
        return _sections(wires)

    outer = skin(0)
    return outer.cut(skin(wall)) if wall else outer


def helical_gear(module=1, teeth=20, thickness=4, beta=20):
    from bd_warehouse.gear import SpurGearPlan

    bounded(module, 0.5, 5, "transverse module")
    bounded(teeth, 18, 32, "teeth", integer=True)
    bounded(thickness, 0.5, 20, "thickness")
    bounded(beta, -35, 35, "beta")
    face = SpurGearPlan(module, teeth, 20).face()
    twist = math.degrees(thickness * math.tan(math.radians(abs(beta))) / (module * teeth / 2))
    if twist < 1e-6:
        return Solid.extrude(face, (0, 0, thickness))
    gear = Solid.extrude_linear_with_rotation(face, (0, 0, 0), (0, 0, thickness), twist)
    return gear.mirror(Plane.XZ) if beta < 0 else gear


def internal_gear(module=1, teeth=40, thickness=4, rim=2):
    bounded(module, 0.5, 5, "module")
    bounded(teeth, 36, 64, "teeth", integer=True)
    bounded(thickness, 0.5, 20, "thickness")
    bounded(rim, 0.5, 20, "rim")
    # 负空间代表齿槽；内齿齿顶在 r-m，齿槽底在 r+1.25m。
    points = _gear_flank_points(module, teeth, 20, 1.25 * module, module, 6)
    profile = Face(Wire.make_circle(module * (teeth / 2 + 1.25) + rim), [Wire.make_polygon(points)])
    return Solid.extrude(profile, (0, 0, thickness))


def gear_rack(module=1, teeth=10, thickness=4, base=3):
    bounded(module, 0.5, 5, "module")
    bounded(teeth, 2, 64, "teeth", integer=True)
    bounded(thickness, 0.5, 20, "thickness")
    bounded(base, 0.5, 20, "base")
    pitch = math.pi * module
    slope = math.tan(math.radians(20))
    root = pitch / 4 + 1.25 * module * slope
    tip = pitch / 4 - module * slope
    points = [(0, -base, 0), (0, 0, 0)]
    for i in range(teeth):
        c = (i + 0.5) * pitch
        points.extend(
            [
                (c - root, 0, 0),
                (c - tip, 2.25 * module, 0),
                (c + tip, 2.25 * module, 0),
                (c + root, 0, 0),
            ]
        )
    points.extend([(teeth * pitch, 0, 0), (teeth * pitch, -base, 0)])
    return Solid.extrude(Face(Wire.make_polygon(points)), (0, 0, thickness))


SOLIDS = {
    f.__name__: f for f in (variable_screw, helical_gear, internal_gear, gear_rack, twisted_blade)
}
