import json


def _loops_report(shape, z, inside, region, witnesses=None):
    from build123d_mcp.drawing_features import section_loops

    return json.dumps(section_loops(shape, z, inside, region, witnesses=witnesses))


def section_loops(session, z, object_name="", inside=None, region=None, witnesses=None):
    from build123d_mcp.tools._bounded import run_bounded_shape_op
    from build123d_mcp.tools.measure import _resolve_shape

    shape = _resolve_shape(session, object_name)
    return run_bounded_shape_op(
        session, "section_loops", {"": shape}, dict(z=z, inside=inside, region=region, witnesses=witnesses),
        in_process=lambda: _loops_report(shape, z, inside, region, witnesses),
    )


def cross_sections(session, object_name: str = "", axis: str = "Z", num_slices: int = 10) -> str:
    from build123d_mcp.tools._bounded import run_bounded_shape_op
    from build123d_mcp.tools.measure import _resolve_shape

    shape = _resolve_shape(session, object_name)
    return run_bounded_shape_op(
        session,
        "cross_sections",
        {"": shape},
        {"axis": axis, "num_slices": num_slices},
        in_process=lambda: _cross_sections_report(shape, axis, num_slices),
    )


def _cross_sections_report(shape, axis: str = "Z", num_slices: int = 10) -> str:
    from build123d_mcp.tools.measure import _cross_sections

    return json.dumps(_cross_sections(shape, axis, num_slices), indent=2)
