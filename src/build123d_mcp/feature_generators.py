"""局部 XY 定位的阶段二生成器。仅返回实体，不修改会话或输入形状。"""

import math

from build123d import Axis, Edge, Face, Plane, Pos, Solid, Wire


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _sizes(**values):
    for name, value in values.items():
        if not _number(value) or value <= 1e-5:
            raise ValueError(f"{name} must be finite and > 0.00001 mm")


def _placed(shape, frame):
    if not isinstance(frame, Plane):
        raise ValueError("frame must be a Plane")
    solids = shape.solids()
    if len(solids) != 1 or not solids[0].is_valid or solids[0].volume <= 0:
        raise ValueError("parameters did not produce one valid solid")
    return frame * solids[0]


def keyway_tool(radius, width, depth, length, *, frame=Plane.XY):
    """平底直键槽刀体：沿 +Z，在轴的 +X 一侧切入。"""
    _sizes(radius=radius, width=width, depth=depth, length=length)
    if depth >= radius or width >= 2 * math.sqrt(depth * (2 * radius - depth)):
        raise ValueError("keyway requires depth < radius and width narrower than the floor chord")
    cutter = Pos(radius - depth, -width / 2, 0) * Solid.make_box(depth * 2, width, length)
    return _placed(cutter, frame)


def ring_groove_tool(radius, depth, width, *, frame=Plane.XY):
    """矩形环槽刀体：width 是轴向宽度，depth 是径向深度。"""
    _sizes(radius=radius, depth=depth, width=width)
    if depth >= radius:
        raise ValueError("depth must be smaller than radius")
    annulus = Face(Wire.make_circle(radius + depth), [Wire.make_circle(radius - depth)])
    return _placed(Solid.extrude(annulus, (0, 0, width)), frame)


def stepped_hole_tool(diameter, counter_diameter, depth, counter_depth, *, frame=Plane.XY):
    """从孔底 z=0 至孔口 z=depth，靠孔口一段为大径。"""
    _sizes(
        diameter=diameter,
        counter_diameter=counter_diameter,
        depth=depth,
        counter_depth=counter_depth,
    )
    if counter_diameter <= diameter or counter_depth >= depth:
        raise ValueError("require counter_diameter > diameter and counter_depth < depth")
    small = Solid.make_cylinder(diameter / 2, depth)
    large = Pos(0, 0, depth - counter_depth) * Solid.make_cylinder(
        counter_diameter / 2, counter_depth
    )
    return _placed(small.fuse(large), frame)


def pocket_tool(points, depth, *, frame=Plane.XY):
    """简单闭合 XY 多边形腔刀体。输入顶点不重复首点，可为凹多边形。"""
    _sizes(depth=depth)
    if not isinstance(points, (list, tuple)) or not 3 <= len(points) <= 128:
        raise ValueError("points must contain 3..128 XY vertices")
    if any(
        not isinstance(p, (list, tuple)) or len(p) != 2 or not all(map(_number, p)) for p in points
    ):
        raise ValueError("each pocket vertex must be a finite XY pair")
    if len({tuple(p) for p in points}) != len(points):
        raise ValueError("pocket vertices must be distinct")
    try:
        face = Face(Wire.make_polygon([(x, y, 0) for x, y in points]))
        if not face.is_valid or face.area <= 1e-10:
            raise ValueError
    except (RuntimeError, ValueError) as exc:
        raise ValueError("pocket needs a simple, nondegenerate polygon") from exc
    return _placed(Solid.extrude(face, (0, 0, depth)), frame)


def gusset_rib(length, height, thickness, *, frame=Plane.XY):
    """直角三角筋，直角位于原点，分别沿 +X、+Z 延伸，厚度关于 Y=0 对称。"""
    _sizes(length=length, height=height, thickness=thickness)
    y = -thickness / 2
    profile = Face(Wire.make_polygon([(0, y, 0), (length, y, 0), (0, y, height)]))
    return _placed(Solid.extrude(profile, (0, thickness, 0)), frame)


def helical_shaft(
    radius,
    depth,
    length,
    pitch,
    starts=1,
    *,
    kind="ridge",
    fraction=0.4,
    hand="right",
    phase=0,
    frame=Plane.XY,
):
    """矩形截面恒导程凸棱轴或凹槽轴；radius 为外半径，fraction 是每个节距的特征占比。"""
    _sizes(radius=radius, depth=depth, length=length, pitch=pitch)
    if type(starts) is not int or not 1 <= starts <= 12:
        raise ValueError("starts must be an integer in 1..12")
    if kind not in ("ridge", "groove") or hand not in ("left", "right"):
        raise ValueError("kind must be ridge/groove; hand must be left/right")
    if not _number(phase) or not _number(fraction) or not 0 < fraction < 1 or depth >= radius:
        raise ValueError("require finite phase, 0 < fraction < 1 and depth < radius")
    turns = length / pitch / starts
    if not 0.01 <= turns <= 12:
        raise ValueError("supported length / lead is 0.01..12 turns")
    # 先在 XY 画出完整横截面，再整体扭转，避免多次扫掠融合时棱根出现共面缝。
    step = 360 / starts
    active, rest = (radius, radius - depth) if kind == "ridge" else (radius - depth, radius)
    edges = []
    for i in range(starts):
        a = (i - fraction / 2) * step
        b = a + fraction * step
        arc = Edge.make_circle(active, start_angle=a, end_angle=b)
        gap = Edge.make_circle(rest, start_angle=b, end_angle=a + step)
        edges.extend((arc, Edge.make_line(arc @ 1, gap @ 0), gap))
        t = math.radians(a + step)
        edges.append(Edge.make_line(gap @ 1, (active * math.cos(t), active * math.sin(t), 0)))
    shaft = Solid.extrude_linear_with_rotation(
        Face(Wire(edges)), (0, 0, 0), (0, 0, length), 360 * turns
    )
    if hand == "left":
        shaft = shaft.mirror(Plane.XZ)
    return _placed(shaft.rotate(Axis.Z, phase % 360), frame)


def transition_tube(square, diameter, length, wall, *, frame=Plane.XY):
    """同轴直线方圆过渡管；wall 为端面壁厚，不保证中部等壁厚。"""
    _sizes(square=square, diameter=diameter, length=length, wall=wall)
    if 2 * wall >= min(square, diameter):
        raise ValueError("wall must leave both openings positive")
    top = Plane.XY.offset(length)

    def loft_skin(inset):
        return Solid.make_loft(
            [
                Wire.make_rect(square - 2 * inset, square - 2 * inset),
                Wire.make_circle(diameter / 2 - inset, top),
            ]
        )

    return _placed(loft_skin(0).cut(loft_skin(wall)), frame)
