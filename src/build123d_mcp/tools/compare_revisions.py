"""compare_revisions — one call for a before/after revision comparison.

It wraps diff_step() (specify-core feature/face diff) and folds in the session's
design ledger: for each side, if ``old``/``new`` matches a recorded
execute_file() revision (by source path or result name) the row's SHA, timestamp
and key measures are attached, so a diff is read next to *which* source revision
produced it. With render=True the specify-core overlay image is returned too, in
the same shape the worker's render tooling already marshals.
"""

from __future__ import annotations

import json
from typing import Any

from build123d_mcp.tools.diff_step import diff_step


def _match_history(session: Any, old: str, new: str) -> list[dict[str, Any]]:
    """Design-ledger rows matching either side (by source path or result name)."""
    history = getattr(session, "design_history", None) or []
    wanted = {old, new}
    rows: list[dict[str, Any]] = []
    for index, row in enumerate(history):
        if row.get("path") in wanted or row.get("result_name") in wanted:
            rows.append({"revision": index, **row})
    return rows


def compare_revisions(session, old: str, new: str, render: bool = False) -> str | dict:
    """Diff two revisions and attach any matching design-ledger context.

    ``old``/``new`` are STEP paths or registered object names, exactly as
    diff_step accepts. Returns the diff_step report as JSON text (or, with
    render=True, ``{"report": <text>, "png": <bytes>}`` for the server to marshal).
    """
    result = diff_step(session, old, new, render)
    if isinstance(result, dict):
        report_text = result["report"]
        png = result.get("png")
    else:
        report_text = result
        png = None

    try:
        report = json.loads(report_text)
    except ValueError:
        report = {"raw": report_text}

    if isinstance(report, dict):
        report["revisions"] = _match_history(session, old, new)
        text = json.dumps(report, indent=2)
    else:
        text = report_text

    return {"report": text, "png": png} if render and png is not None else text
