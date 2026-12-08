"""以毫米而非点数验收两种曲线。由基准子进程对相应样件调用。"""

from math import atan, cos, hypot, pi, radians, sin, sqrt, tan

from build123d_mcp.geometry_helpers import _gear_flank_points


def ideal_flank(intervals):
    pa = radians(20)
    base = 10 * cos(pa)
    tip_t = sqrt((11 / base) ** 2 - 1)
    offset = pi / 40 + tan(pa) - pa
    for i in range(intervals + 1):
        t = tip_t * i / intervals
        radius = base * hypot(1, t)
        angle = t - atan(t) - offset
        yield radius * cos(angle), radius * sin(angle)


def flank_error(samples):
    # 从实际生成器取得一侧齿廓折线，理论参考独立使用基圆展开参数 t。
    line = _gear_flank_points(1, 20, 20, 1, 1.25, samples)[: samples + 1]
    worst = 0.0
    for x, y in ideal_flank(512):
        distances = []
        for a, b in zip(line, line[1:]):
            dx, dy = b.X - a.X, b.Y - a.Y
            u = max(0, min(1, ((x - a.X) * dx + (y - a.Y) * dy) / (dx * dx + dy * dy)))
            distances.append(hypot(x - a.X - u * dx, y - a.Y - u * dy))
        worst = max(worst, min(distances))
    return worst


def accuracy(name, shape):
    if name == "partial_rim":
        coarse, fine = flank_error(3), flank_error(6)
        if not 0 < fine < coarse <= 0.05 or fine > 0.01:
            raise ValueError(f"渐开线齿侧偏差超限：{coarse}, {fine} mm")
        shell = shape.shells()[0]
        actual = max(shell.distance_to((-x, -y, 2)) for x, y in ideal_flank(32))
        if actual > 0.05:
            raise ValueError(f"实体齿侧采样偏差超限：{actual} mm")
        return {"flank_3_mm": coarse, "flank_6_mm": fine, "actual_flank_mm": actual}
    if name == "twin_screw":
        shell = shape.shells()[0]
        worst = max(
            shell.distance_to(
                (sign * 6 * cos(i * pi / 24), sign * 6 * sin(i * pi / 24), 14 * i / 48)
            )
            for sign in (-1, 1)
            for i in range(1, 48)
        )
        if worst > 0.01:
            raise ValueError(f"螺旋棱线采样偏差超限：{worst} mm")
        return {"helical_crest_mm": worst}
    return {}
