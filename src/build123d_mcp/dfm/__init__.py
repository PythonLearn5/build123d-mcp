"""A self-contained DFM (design-for-manufacture) rule engine.

Ported from text-to-cad's ``dfm`` rules (MIT, https://github.com/earthtojake/text-to-cad): the rules and their
published limit values, on top of build123d/OCP alone. Four processes:

  ``printing``  3D printing (FDM, SLS, SLA, MJF, PBF)
  ``cnc``       CNC machining (milling)
  ``sheet``     sheet metal (bend, punch, laser)
  ``molding``   injection molding

Each process module provides ``check(shape, **options) -> dict`` and the returned dict is the same contract
(see ``rules.result``). ``check`` here dispatches to one by name::

    from build123d_mcp.dfm import check, PROCESSES
    check(part, "printing", technology="fdm")
"""

from __future__ import annotations

from typing import Any

from . import cnc, molding, printing, sheet

__all__ = ["PROCESSES", "MODULES", "check"]

#: The four processes, by the name ``check`` takes.
PROCESSES = ("printing", "cnc", "sheet", "molding")
MODULES = {"printing": printing, "cnc": cnc, "sheet": sheet, "molding": molding}


def check(shape: Any, process: str, **options: Any) -> dict[str, Any]:
    """Run ``process`` on ``shape`` and return its contract dict (see ``rules.result``).

    ``process`` is one of ``PROCESSES``; ``options`` are that process's own (``technology``, ``material``,
    ``pull``, ``tools``, ...).
    """
    module = MODULES.get(str(process).strip().lower())
    if module is None:
        raise ValueError(f"process is one of {', '.join(PROCESSES)}, not {process!r}")
    return module.check(shape, **options)
