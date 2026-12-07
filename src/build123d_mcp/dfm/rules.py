"""The rule model, shared evaluation helpers and the result contract of the DFM engine.

A **rule** is one limit on one measured figure, with the source the limit comes from (a published design
guide, or ``cad`` for a feasibility floor no guide states). A process module measures a build123d shape,
compares each figure with its rule, and turns the comparisons into **findings**.

Every process returns the same contract (``result``)::

    {"process": "printing"|"cnc"|"sheet"|"molding",
     "status": "ok" | "failed" | "not_checked",
     "findings": [{"code", "severity", "message", "refs", "value", "limit", "unit", "source"}, ...],
     "measurements": {...}, "note": "...", "options": {...}}

``status`` is ``failed`` if any finding is an ``error``, ``not_checked`` if nothing could be measured, and
``ok`` otherwise (findings or every requested check run).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

__all__ = [
    "ANGLE_TOLERANCE_DEG",
    "OWN",
    "Rule",
    "Source",
    "fails",
    "finding",
    "result",
    "check_rule",
]

#: An angle within this of its limit is at it: a figure of degrees carries its normal's rounding, far above a
#: length's float noise.
ANGLE_TOLERANCE_DEG = 1e-6


@dataclass(frozen=True)
class Source:
    """Where a rule's number comes from."""

    id: str
    publisher: str = ""
    title: str = ""
    url: str = ""

    def label(self) -> str:
        if self.publisher and self.publisher != self.id:
            return f"{self.publisher}, {self.title}" if self.title else self.publisher
        return self.id


#: The source of every limit that is the project's own (a feasibility floor or a rule of thumb no published
#: guide states): a rule citing it says so in its note.
OWN = Source(
    "cad",
    "text-to-cad (MIT)",
    "its own figure: no published guide states one",
    "https://github.com/earthtojake/text-to-cad",
)


@dataclass(frozen=True)
class Rule:
    """One limit on one measured figure (``field``): the figure is at least the limit (``op`` ``min``) or at
    most it (``max``). ``limit`` is a number, or one number per value of the ``by`` context key."""

    id: str  # stable, the finding's code: "printing.wall"
    family: str  # what is measured: "wall_thickness"
    field: str  # the measured figure: "thickness_mm"
    op: str  # "min" | "max"
    limit: float | Mapping[str, float]
    unit: str  # "mm" | "deg" | "ratio" | ...
    what: str  # the figure in words, for the message
    source: Source
    severity: str = "error"  # "error" | "warning" | "info"
    by: str | None = None  # the context key choosing the limit of a mapping
    fix: str = ""  # what to change
    note: str = ""  # the source's framing, paraphrased

    def __post_init__(self) -> None:
        if self.op not in ("min", "max"):
            raise ValueError(f"rule {self.id}: op is min or max, not {self.op!r}")
        if self.severity not in ("error", "warning", "info"):
            raise ValueError(
                f"rule {self.id}: severity is error, warning or info, not {self.severity!r}"
            )
        if isinstance(self.limit, Mapping) and self.by is None:
            raise ValueError(
                f"rule {self.id}: a limit per value needs the key it is chosen by (by=)"
            )

    def limit_for(self, context: Mapping[str, Any]) -> float | None:
        """The limit in ``context``, or None where the rule gives none here (a mapping with no row)."""
        limit = self.limit
        if isinstance(limit, Mapping):
            key = context.get(self.by) if self.by else None
            chosen = limit.get(str(key)) if key is not None else None
            return None if chosen is None else float(chosen)
        return float(limit)


def fails(value: float, limit: float, op: str, unit: str) -> bool:
    """Is ``value`` past ``limit``, beyond float noise (a degree's ``ANGLE_TOLERANCE_DEG``)?"""
    slack = ANGLE_TOLERANCE_DEG if unit == "deg" else 1e-9 * max(1.0, abs(limit))
    return value < limit - slack if op == "min" else value > limit + slack


def message(rule: Rule, value: float, limit: float, severity: str | None = None) -> str:
    """The verdict in a line: the figure, its limit and which side of it."""
    relation = "under" if rule.op == "min" else "over"
    bound = "minimum" if rule.op == "min" else "maximum"
    digits = 4
    while digits < 17 and f"{value:.{digits}g}" == f"{limit:.{digits}g}":
        digits += 1
    if (severity or rule.severity) == "warning":
        bound = "recommended " + bound
    return f"{rule.what} {value:.{digits}g} {rule.unit} is {relation} the {limit:.{digits}g} {rule.unit} {bound}"


def finding(
    rule: Rule, value: float, limit: float, refs: Any = None, severity: str | None = None
) -> dict[str, Any]:
    """One finding of ``rule`` at ``value`` against ``limit``."""
    shown = severity or rule.severity
    return {
        "code": rule.id,
        "severity": shown,
        "message": message(rule, value, limit, shown),
        "refs": refs,
        "value": float(value),
        "limit": float(limit),
        "unit": rule.unit,
        "source": rule.source.id,
    }


def check_rule(
    rule: Rule,
    value: float | None,
    context: Mapping[str, Any],
    refs: Any = None,
    severity: str | None = None,
) -> dict[str, Any] | None:
    """The finding of ``rule`` at ``value`` in ``context``, or None where ``value`` is missing, the rule gives
    no limit here, or ``value`` passes."""
    if value is None:
        return None
    limit = rule.limit_for(context)
    if limit is None:
        return None
    if not fails(value, limit, rule.op, rule.unit):
        return None
    return finding(rule, value, limit, refs, severity)


def result(
    process: str,
    findings: list[dict[str, Any]],
    measurements: dict[str, Any],
    options: Mapping[str, Any],
    note: str,
    checked: bool = True,
) -> dict[str, Any]:
    """The contract dict every process returns (see the module)."""
    order = {"error": 0, "warning": 1, "info": 2}
    findings = sorted(findings, key=lambda found: (order.get(found["severity"], 3), found["code"]))
    if not checked:
        status = "not_checked"
    elif any(found["severity"] == "error" for found in findings):
        status = "failed"
    else:
        status = "ok"
    return {
        "process": process,
        "status": status,
        "findings": findings,
        "measurements": measurements,
        "note": note,
        "options": dict(options),
    }
