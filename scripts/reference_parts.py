"""阶段一固定尺寸样件。局部 XY 为基准面，底面 z=0；不是生产用生成器。"""

import math

from build123d import (
    Align,
    Box,
    Circle,
    Cylinder,
    Plane,
    Pos,
    Rectangle,
    SlotOverall,
    Solid,
    loft,
)

from build123d_mcp.geometry_helpers import involute_spur_gear

BASE = (Align.CENTER, Align.CENTER, Align.MIN)


def keyed_shaft():
    shaft = Cylinder(10, 40, align=BASE)
    return shaft - Pos(10, 0, 20) * Box(6, 4, 24)


def stepped_plate():
    plate = Box(40, 30, 10, align=BASE)
    return plate - Cylinder(3, 24) - Pos(0, 0, 10) * Cylinder(6, 8)


def ribbed_housing():
    shell = Box(40, 30, 20, align=BASE) - Pos(0, 0, 2) * Box(36, 26, 20, align=BASE)
    return shell + Pos(0, 0, 1) * Box(37, 2, 9, align=BASE)


def twin_screw():
    # 两个相差 180 度的圆头棱；14 mm 一转。此截面不是标准紧固螺纹。
    return Solid.extrude_linear_with_rotation(SlotOverall(12, 8).face(), (0, 0, 0), (0, 0, 14), 360)


def transition():
    top = Plane.XY.offset(24)
    outer = loft([Rectangle(24, 24), top * Circle(9)])
    inner = loft([Rectangle(20, 20), top * Circle(7)])
    return outer - inner


def partial_rim():
    return involute_spur_gear(1, 20, 4, toothless=(330, 30)) - Cylinder(5, 10)


# 从空腔中的点量到最近材料的距离，或从理论边界点量到实体的距离。
# 与构造逻辑分开保存，孔腔被误填时正距离检查会失败。
CASES = {
    "keyed_shaft": (keyed_shaft, 40, {"above_slot_floor": ((8, 0, 20), 1)}),
    "stepped_plate": (
        stepped_plate,
        10,
        {"through_radius": ((0, 0, 1), 3), "upper_clearance": ((0, 0, 10), 5)},
    ),
    "ribbed_housing": (
        ribbed_housing,
        20,
        {"above_rib": ((0, 0, 13), 3), "above_floor": ((0, 7, 5), 3)},
    ),
    "twin_screw": (
        twin_screw,
        14,
        {"crest_quarter_turn": ((0, 6, 3.5), 0), "opposite_crest": ((0, -6, 3.5), 0)},
    ),
    "transition": (transition, 24, {"outlet_radius": ((0, 0, 24), 7)}),
    "partial_rim": (
        partial_rim,
        4,
        {"bore_radius": ((0, 0, 2), 5), "sector_gap": ((11, 0, 2), 2.25)},
    ),
}


def positive_mm(value):
    if (
        isinstance(value, bool)
        or not isinstance(value, (float, int))
        or not math.isfinite(value)
        or value <= 0
    ):
        raise ValueError("尺寸或容差必须是有限正数（mm）")
    return value


def measure_case(name, shape, tol_mm=0.01, frame=Plane.XY):
    positive_mm(tol_mm)
    if len(shape.solids()) != 1 or not shape.is_valid or shape.volume <= 0:
        raise ValueError(f"{name}: 需要一个有效的正体积实体")
    shape = frame.to_local_coords(shape)
    _, height, probes = CASES[name]
    readings = {"height": (shape.bounding_box().size.Z, height)}
    readings.update(
        (label, (shape.distance_to(point), expected)) for label, (point, expected) in probes.items()
    )
    for label, (value, expected) in readings.items():
        if not math.isclose(value, expected, rel_tol=0, abs_tol=tol_mm):
            raise ValueError(f"{name}.{label}: {value} mm, expected {expected} +/- {tol_mm}")
    return {label: round(value, 6) for label, (value, _) in readings.items()}


if __name__ == "__main__":
    for name, (build, _, _) in CASES.items():
        print(name, measure_case(name, build()))
