"""通过 execute_file 运行。修改参数后重跑；孔到槽壁的净距随槽宽联动。"""

from build123d import Align, Box, Cylinder, Pos

design_parameters = {"width_mm": 8.0, "depth_mm": 3.0, "plate_height": 10.0, "land": 4.0}
w = design_parameters["width_mm"]
d = design_parameters["depth_mm"]
h = design_parameters["plate_height"]
land = design_parameters["land"]
radius = 2.0
hole_x = w / 2 + land + radius
if not (0 < d < h and w > 0 and land > 0 and hole_x + radius < 20):
    raise ValueError("尺寸必须保留槽底、孔边和外侧材料")
base = (Align.CENTER, Align.CENTER, Align.MIN)
stock = Box(40, 30, h, align=base)
channel = Pos(0, 0, h - d) * Box(w, 32, d + 1, align=base)
hole = Pos(hole_x, 0, -1) * Cylinder(radius, h + 2, align=base)
result = safe_cut(stock, channel, hole)  # noqa: F821
evidence = measure_feature(  # noqa: F821
    result, "pocket", point=(0, 0, h - d / 2), declared={"width_mm": w, "depth_mm": d}
)
if not all(v == "pass" for v in evidence["checks"].values()):
    raise ValueError("重建结果未通过槽宽、槽深实测")
