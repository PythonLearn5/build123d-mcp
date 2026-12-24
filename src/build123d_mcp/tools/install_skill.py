"""install_skill — write b123d workflow skills to a project's agent config.

One installer for every harness. Skills are available by name (see ``SKILLS``
below); the default is "modeling":
  feature-spec   → b123d-feature-spec (drawing → numbered feature ledger before building)
  drawing        → b123d-drawing  (multi-view engineering drawings from geometry; deprecated)
  modeling       → b123d-modeling (build 3D parts/assemblies via the MCP session)
  edit           → b123d-edit     (modify existing build123d code and verify deltas)
  repair         → b123d-repair   (repair a solid that fails the validity gate)
  repair-loop    → b123d-repair-loop (closed repair loop with a regression gate)
  positioning    → b123d-positioning (place, align and mate parts; numeric fit checks)
  project-layout → b123d-project-layout (reproducible project structure and execute_file())
  dfm-printing / dfm-cnc / dfm-sheet / dfm-molding
                 → b123d-dfm-<process> (process design rules + dfm_check())

Two ``skill`` values are not single skills:
  all        → the whole tier-gated bundle (see ``TIERS``), plus AGENTS.md
  agents-md  → the always-on <project>/AGENTS.md on its own

Supports three targets:
  claude     → .claude/skills/<skill-dir>/SKILL.md  (Claude Code; default)
  dot-agents → .agents/skills/<skill-dir>/SKILL.md
               (Codex CLI, Antigravity, OpenCode, Cursor, GitHub Copilot, Cline)
  openhands  → .agents/skills/<skill-dir>/SKILL.md, rewritten for OpenHands
               (Agent Canvas), the strictest reader of that layout

Every target copies the skill's ``references/`` and ``assets/``, since a body that names
those paths is useless without them. ``claude`` ships SKILL.md verbatim and
``dot-agents`` ships it with the Claude-only inline markers rewritten, so both stay what
those harnesses already expect.

Only ``openhands`` edits the file, because OpenHands lists a skill only when the
frontmatter says so and auto-loads it only on a trigger hit — a plain copy is invisible
there until the model happens to think of the skill. So ``openhands`` additionally:

  1. injects a one-line ``triggers:`` flow list, so a drawing or repair prompt loads
     the right skill without the model guessing (``b123d-feature-spec`` ships its own
     and is left alone);
  2. appends a pointer list for bundled references the body never mentions, so they are
     not dead weight no agent will ever read;
  3. keeps the tier story straight (see ``TIERS``).

Both edits are guesses about one harness, so they stay off ``dot-agents``: an agent that
does not read triggers should not receive a frontmatter key it has to interpret.

``TIERS`` keeps the installed skill set in step with the server's tool surface: the
``specialist`` skills describe tools that only exist with ``--specialist-tools``, and
``drawing`` is deprecated (#465). Both are opt-in, and only ``always`` installs by default.
"""

from __future__ import annotations

import re
import shutil
from collections.abc import Sequence
from importlib.resources import files
from pathlib import Path
from typing import Literal, TypedDict

TARGETS = ("claude", "dot-agents", "openhands")

_RETIRED_TARGETS = ("agents-md", "cursor", "windsurf")

# ``skill`` values handled before the SKILLS lookup.
BUNDLE = "all"
AGENTS_MD = "agents-md"

_LEGACY_CLEANUP_HINT = (
    "If AGENTS.md or .windsurfrules contains "
    "<!-- b123d-...:start --> ... <!-- b123d-...:end --> "
    "sections from an earlier install, remove them."
)

_FRONTMATTER_RE = re.compile(r"\A---\r?\n.*?\r?\n---(?:\r?\n)+", re.DOTALL)

# Frontmatter block with the inner lines isolated, so a ``triggers:`` line can be
# spliced onto the end of the block without reformatting anything else.
_FM_BLOCK_RE = re.compile(r"\A---\r?\n(?P<inner>.*?)\r?\n---", re.DOTALL)

_TARGET_ROOTS: dict[str, tuple[str, ...]] = {
    "claude": (".claude", "skills"),
    "dot-agents": (".agents", "skills"),
    # Same directory: OpenHands reads .agents/skills, it just needs a different file.
    "openhands": (".agents", "skills"),
}

_TARGET_LABELS: dict[str, str] = {
    "claude": "Claude Code",
    "dot-agents": ".agents/skills",
    "openhands": "OpenHands (.agents/skills)",
}

# Skill files that ship beside SKILL.md and must travel with it.
_BUNDLED_SUBDIRS = ("references", "assets")

# always      installed by default, and useful with the default tool surface
# specialist  describes --specialist-tools only (check_model, dfm_check, …)
# deprecated  the drawing suite, moving to draftwright (#465)
Tier = Literal["always", "specialist", "deprecated"]

TIERS: tuple[Tier, ...] = ("always", "specialist", "deprecated")


class SkillMeta(TypedDict):
    dir: str
    tier: Tier
    triggers: Sequence[str]


SKILLS: dict[str, SkillMeta] = {
    "feature-spec": {
        "dir": "b123d-feature-spec",
        "tier": "always",
        # Empty on purpose: this skill ships its own triggers, and rewriting them
        # here would put the trigger list in two places that can drift.
        "triggers": (),
    },
    "modeling": {
        "dir": "b123d-modeling",
        "tier": "always",
        # Deliberately excludes generic drawing words so a single "model this from the
        # drawing" prompt does not pay for both b123d-modeling and b123d-feature-spec.
        # 轴承 / 标准件 are here because a standard-part prompt is a modelling request, and
        # the skill body is where the search_library -> bd_warehouse routing order lives.
        "triggers": (
            "建模",
            "三维",
            "齿轮",
            "装配体",
            "CAD",
            "build123d",
            "轴承",
            "标准件",
            "model this",
            "build this part",
            "extrude",
            "revolve",
            "STEP",
            "assembly",
        ),
    },
    "edit": {
        "dir": "b123d-edit",
        "tier": "always",
        "triggers": (
            "改模型",
            "修改",
            "调整尺寸",
            "加特征",
            "编辑",
            "modify",
            "change the part",
            "resize",
            "add a hole",
            "edit model",
        ),
    },
    "repair": {
        "dir": "b123d-repair",
        "tier": "always",
        "triggers": (
            "修复",
            "无效",
            "破面",
            "布尔失败",
            "自检失败",
            "invalid solid",
            "repair",
            "self-intersect",
            "boolean failed",
            "non-manifold",
        ),
    },
    "repair-loop": {
        "dir": "b123d-repair-loop",
        "tier": "specialist",
        "triggers": ["repair loop", "迭代修复", "反复校验", "check_model"],
    },
    "positioning": {
        "dir": "b123d-positioning",
        "tier": "specialist",
        "triggers": [
            "定位",
            "配合",
            "对齐",
            "positioning",
            "mate parts",
            "clearance",
            "interference",
        ],
    },
    "project-layout": {
        "dir": "b123d-project-layout",
        "tier": "specialist",
        "triggers": ["布局", "多台", "项目", "layout", "envelope", "part registry"],
    },
    "dfm-printing": {
        "dir": "b123d-dfm-printing",
        "tier": "specialist",
        "triggers": ["3D打印", "增材", "printing", "overhang", "supports"],
    },
    "dfm-cnc": {
        "dir": "b123d-dfm-cnc",
        "tier": "specialist",
        "triggers": ["CNC", "机加工", "可加工性", "dfm milling"],
    },
    "dfm-sheet": {
        "dir": "b123d-dfm-sheet",
        "tier": "specialist",
        "triggers": ["钣金", "折弯", "sheet metal", "bend radius", "unfold"],
    },
    "dfm-molding": {
        "dir": "b123d-dfm-molding",
        "tier": "specialist",
        "triggers": ["注塑", "拔模", "molding", "draft angle"],
    },
    "drawing": {
        "dir": "b123d-drawing",
        "tier": "deprecated",
        "triggers": (
            "工程图",
            "出图",
            "标注",
            "三视图",
            "GD&T",
            "公差",
            "drawing",
            "dimension",
            "title block",
        ),
    },
}


def _load_raw(skill: str = "modeling") -> str:
    return (files("build123d_mcp") / "skills" / SKILLS[skill]["dir"] / "SKILL.md").read_text(
        encoding="utf-8"
    )


def _load_agents_md() -> str:
    return (files("build123d_mcp") / "skills" / "AGENTS.md").read_text(encoding="utf-8")


def _strip_frontmatter(text: str) -> str:
    """Remove leading YAML frontmatter (`--- ... ---`) if present."""
    return _FRONTMATTER_RE.sub("", text, count=1)


def _strip_claude_markers(text: str) -> str:
    """Remove Claude Code-specific inline markers that other agents don't understand."""
    # [SEND: /tmp/foo.png]  →  show the rendered image at /tmp/foo.png to the user
    text = re.sub(
        r"\[SEND:\s*([^\]]+)\]",
        r"(show the rendered image at \1 to the user)",
        text,
    )

    # [ASK: question | opt1 | opt2]  →  ask the user: question (opt1 / opt2)
    def _ask_replace(m: re.Match) -> str:
        parts = [p.strip() for p in m.group(1).split("|")]
        return (
            f"(ask the user: {parts[0]}"
            + (f" — options: {', '.join(parts[1:])}" if len(parts) > 1 else "")
            + ")"
        )

    text = re.sub(r"\[ASK:\s*([^\]]+)\]", _ask_replace, text)
    return text


def _format_triggers(triggers: Sequence[str]) -> str:
    return "triggers: [" + ", ".join(f'"{t}"' for t in triggers) + "]"


def _add_triggers(text: str, dir_name: str, triggers: Sequence[str]) -> str:
    """Splice a ``triggers:`` line into the frontmatter, leaving an existing one alone.

    A skill that ships its own triggers (``b123d-feature-spec``) declares an empty
    list here, so the authored line stays authoritative.
    """
    if not triggers:
        return text
    line = _format_triggers(triggers)
    m = _FM_BLOCK_RE.match(text)
    if not m:
        body = text.lstrip("\r\n")
        return f"---\nname: {dir_name}\n{line}\n---\n\n{body}"
    if re.search(r"^[ \t]*triggers:", m.group("inner"), re.M):
        return text
    # Splice at the end of the inner block, i.e. before the closing `---`, so the
    # line stays inside the frontmatter instead of becoming body text.
    at = m.end("inner")
    return text[:at] + "\n" + line + text[at:]


def _copy_traversable(node, rel: str, dest_dir: Path) -> list[str]:
    """Recursively mirror an importlib Traversable under *dest_dir*; returns rel paths."""
    if node.is_dir():
        copied: list[str] = []
        for child in sorted(node.iterdir(), key=lambda t: t.name):
            copied += _copy_traversable(child, f"{rel}/{child.name}", dest_dir)
        return copied
    out = dest_dir / rel
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(node.read_bytes())
    return [rel]


def _copy_bundled_files(skill: str, dest_dir: Path) -> list[str]:
    """Ship references/ and assets/ so the paths named inside SKILL.md resolve."""
    root = files("build123d_mcp") / "skills" / SKILLS[skill]["dir"]
    copied: list[str] = []
    for sub in _BUNDLED_SUBDIRS:
        node = root / sub
        if node.is_dir():
            copied += _copy_traversable(node, sub, dest_dir)
    return copied


def _append_reference_pointers(text: str, skill: str) -> str:
    """Bundled references the body never mentions need an explicit pointer."""
    root = files("build123d_mcp") / "skills" / SKILLS[skill]["dir"]
    refs = root / "references"
    if not refs.is_dir():
        return text
    names = sorted(t.name for t in refs.iterdir() if t.name.endswith(".md"))
    missing = [n for n in names if n not in text and n[:-3] not in text]
    if not missing:
        return text
    block = "\n\n## Further detail (read on demand)\n\n"
    block += "".join(f"- `references/{n}` — {n[:-3].replace('-', ' ')}\n" for n in missing)
    block += (
        "\nThese files are part of this skill; read only the one the current step needs, "
        "so the rest stays out of context.\n"
    )
    return text + block


def _dest_file(target: str, base: Path, skill: str) -> Path:
    root = _TARGET_ROOTS[target]
    return base.joinpath(*root, SKILLS[skill]["dir"], "SKILL.md")


def _read_dest(path: Path) -> str:
    """Read an already-installed SKILL.md, tolerating one we did not write."""
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _agents_md_file(base: Path) -> Path:
    return base / "AGENTS.md"


def _dest_exists(target: str, cwd: Path | None = None, skill: str = "modeling") -> bool:
    """Return True if *skill* is already installed for *target*."""
    if target not in _TARGET_ROOTS:
        return False
    base = cwd or Path.cwd()
    if skill == AGENTS_MD:
        return _agents_md_file(base).exists()
    if skill == BUNDLE:
        if _agents_md_file(base).exists():
            return True
        return any(_dest_exists(target, base, name) for name in SKILLS)
    if skill not in SKILLS:
        return False
    return _dest_file(target, base, skill).exists()


# Prepended to the drawing skill's status line. Phase 1 of #465 announces the
# move without withdrawing anything — a workflow that works today keeps working,
# and Phase 2 (when the tools leave the default surface) is where installing it
# stops making sense.
DRAWING_DEPRECATED = (
    "NOTE — the drawing skill and the tools it drives are DEPRECATED (#465). "
    "Engineering-drawing generation has moved to draftwright "
    "(https://github.com/pzfreo/draftwright), which owns it and publishes its own skill; "
    "it is importable inside execute(), so a drawing is built from live session geometry "
    "without exporting first. These tools are off by default from 0.4.0 and removed in "
    "0.5.0.\n"
)


def install_skill(
    target: str = "claude",
    force: bool = False,
    cwd: Path | None = None,
    skill: str = "modeling",
    with_specialist: bool = False,
    include_deprecated: bool = False,
    with_agents_md: bool = True,
) -> str:
    """Install a b123d skill into the current project for *target*.

    Returns a human-readable status string. The default is target="claude"
    and skill="modeling"; "drawing" still installs but its status line carries
    the deprecation notice (#465).

    skill="all" installs the tier-gated bundle in one call (``always`` plus
    ``specialist`` when with_specialist, ``deprecated`` when include_deprecated);
    skill="agents-md" writes only <cwd>/AGENTS.md. The last three arguments apply
    to the bundle path. Every install copies the skill's bundled references/assets;
    only target="openhands" rewrites SKILL.md, adding the triggers and reference
    pointers OpenHands needs to list and auto-load the skill at all.
    """
    if target in _RETIRED_TARGETS:
        return (
            f"Target '{target}' has been retired in favor of 'dot-agents' (.agents/skills/). "
            f"Supported targets: {', '.join(TARGETS)}. {_LEGACY_CLEANUP_HINT}"
        )
    if target not in TARGETS:
        return f"Unknown target '{target}'. Supported targets: {', '.join(TARGETS)}"
    if skill not in SKILLS and skill not in (BUNDLE, AGENTS_MD):
        return (
            f"Unknown skill '{skill}'. Supported skills: {', '.join(SKILLS)}, {BUNDLE}, {AGENTS_MD}"
        )
    if skill == AGENTS_MD:
        return install_agents_md(force=force, cwd=cwd)
    if skill == BUNDLE:
        return install_bundle(
            target=target,
            cwd=cwd,
            force=force,
            with_specialist=with_specialist,
            include_deprecated=include_deprecated,
            with_agents_md=with_agents_md,
        )
    if skill == "drawing":
        return DRAWING_DEPRECATED + _install_skill(target, force, cwd, skill)
    return _install_skill(target, force, cwd, skill)


def install_agents_md(force: bool = False, cwd: Path | None = None) -> str:
    """Write the always-on AGENTS.md (repo context OpenHands reads at start)."""
    base = cwd or Path.cwd()
    dest = _agents_md_file(base)
    if dest.exists() and not force:
        return f"Already installed at {dest} — use force=True to overwrite."
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(_load_agents_md(), encoding="utf-8")
    return (
        f"Installed AGENTS.md → {dest}\n"
        "It is re-read on every turn, so keep it to the always-on rules and let the "
        "skills carry the long procedures."
    )


def install_bundle(
    target: str = "dot-agents",
    cwd: Path | None = None,
    force: bool = False,
    with_specialist: bool = False,
    include_deprecated: bool = False,
    with_agents_md: bool = True,
) -> str:
    """Install the whole skill set for *target*, gated by tier.

    ``with_specialist`` / ``include_deprecated`` mirror the server flags: start it with
    ``--specialist-tools`` before installing the specialist tier, and there is no reason
    to install the deprecated drawing skill at all. ``force=True`` replaces each skill
    directory wholesale, including files a previous install bundled there.
    """
    tiers: set[Tier] = {"always"}
    if with_specialist:
        tiers.add("specialist")
    if include_deprecated:
        tiers.add("deprecated")

    lines: list[str] = []
    if with_agents_md:
        lines.append(install_agents_md(force=force, cwd=cwd))
    for name, meta in SKILLS.items():
        if meta["tier"] not in tiers:
            flag = "--with-specialist" if meta["tier"] == "specialist" else "--include-deprecated"
            lines.append(f"off   {meta['dir']} ({meta['tier']} tier; add {flag})")
            continue
        lines.append(_install_skill(target, force, cwd, name))
    return "\n".join(lines)


def _install_skill(target: str, force: bool, cwd: Path | None, skill: str) -> str:
    base = cwd or Path.cwd()
    meta = SKILLS[skill]
    dir_name = meta["dir"]
    raw = _load_raw(skill)

    if target == "claude":
        content = raw
    elif target == "openhands":
        content = _add_triggers(
            _append_reference_pointers(_strip_claude_markers(raw), skill),
            dir_name,
            meta["triggers"],
        )
    else:
        content = _strip_claude_markers(raw)

    dest_file = _dest_file(target, base, skill)
    if dest_file.exists() and not force:
        msg = f"Already installed at {dest_file} — use force=True to overwrite."
        if target == "openhands" and "triggers:" not in _read_dest(dest_file):
            # A dot-agents copy occupies the same path but is invisible to OpenHands.
            msg += (
                "\n        that copy carries no triggers:, so OpenHands will not list it;"
                "\n        re-run with force=True to replace it with the triggered one."
            )
        return msg
    if force and dest_file.parent.exists():
        shutil.rmtree(dest_file.parent)
    dest_file.parent.mkdir(parents=True, exist_ok=True)
    dest_file.write_text(content, encoding="utf-8")
    bundled = _copy_bundled_files(skill, dest_file.parent)

    msg = f"Installed {dir_name} skill for {_TARGET_LABELS[target]} → {dest_file}"
    if bundled:
        msg += "\n        bundled: " + ", ".join(bundled)
    if target == "claude":
        return msg

    if meta["tier"] == "specialist":
        msg += (
            "\n        note: names specialist-only tools; run the server with --specialist-tools."
        )
    msg += f"\n{_LEGACY_CLEANUP_HINT}"
    return msg
