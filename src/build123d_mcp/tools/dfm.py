"""dfm_check — run the ported DFM rule engine on a session shape.

The engine lives in ``build123d_mcp.dfm`` (a self-contained port of
text-to-cad's rules, MIT). This tool resolves the named shape, dispatches to the
requested process, and returns the engine's contract dict as JSON, prefixed by a
one-line digest.
"""

from __future__ import annotations

import json

from build123d_mcp.dfm import PROCESSES
from build123d_mcp.dfm import check as _dfm_check

_PROCESS_OPTION_KEYS = {
    "printing": ("technology", "build_volume", "nozzle", "layer_height"),
    "cnc": ("material", "tools", "axes", "turning", "stock"),
    "sheet": ("thickness", "sheet_size"),
    "molding": ("pull", "material"),
}


def _resolve_shape(session, object_name: str):
    if object_name:
        if object_name not in session.objects:
            raise ValueError(
                f"Unknown object '{object_name}'. Registered: {list(session.objects.keys())}"
            )
        return session.objects[object_name]
    if session.current_shape is None:
        raise ValueError("No shape in session. Execute code to create geometry first.")
    return session.current_shape


def dfm_check(
    session,
    object_name: str = "",
    process: str = "printing",
    technology: str = "fdm",
    material: str = "",
    build_volume: str = "",
    nozzle: float = 0.0,
    layer_height: float = 0.0,
    tools: str = "",
    axes: int = 3,
    turning: bool = False,
    stock: str = "",
    thickness: float = 0.0,
    sheet_size: str = "",
    pull: str = "",
) -> str:
    """Run the DFM engine for *process* on a named session object."""
    process = process.strip().lower()
    if process not in PROCESSES:
        return json.dumps(
            {"error": f"process is one of {', '.join(PROCESSES)}, not {process!r}"}, indent=2
        )
    shape = _resolve_shape(session, object_name)

    supplied = {
        "technology": technology,
        "material": material,
        "build_volume": build_volume,
        "nozzle": nozzle,
        "layer_height": layer_height,
        "tools": tools,
        "axes": axes,
        "turning": turning,
        "stock": stock,
        "thickness": thickness,
        "sheet_size": sheet_size,
        "pull": pull,
    }
    options: dict = {}
    for key in _PROCESS_OPTION_KEYS[process]:
        value = supplied[key]
        # Only pass a truthy / explicitly-set value; the engine's own defaults
        # then apply (e.g. axes=3, turning=False are only sent when non-default).
        if value not in (None, "", 0, 0.0, False):
            options[key] = value
        elif key in ("axes", "turning") and value != (3 if key == "axes" else False):
            options[key] = value

    report = _dfm_check(shape, process, **options)

    findings = report.get("findings", [])
    if report["status"] == "not_checked":
        digest = f"dfm_check [{process}]: not_checked — the shape could not be measured"
    else:
        errors = sum(1 for f in findings if f["severity"] == "error")
        warnings = sum(1 for f in findings if f["severity"] == "warning")
        if report["status"] == "ok" and not findings:
            digest = f"dfm_check [{process}]: ok — no findings"
        else:
            digest = (
                f"dfm_check [{process}]: {report['status']} — {errors} error, {warnings} warning"
            )
    return digest + "\n\n" + json.dumps(report, indent=2)
