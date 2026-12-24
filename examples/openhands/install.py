#!/usr/bin/env python3
"""Install the build123d agent-injection bundle into an OpenHands workspace.

Produces exactly the two things OpenHands (Agent Canvas, local backend) reads
automatically when a conversation starts:

    <target>/AGENTS.md                       -> always-on repository context
    <target>/.agents/skills/<name>/SKILL.md  -> progressive-disclosure skills

Unlike the upstream package, this fork ships its skills as plain Markdown with **no
YAML frontmatter**, which OpenHands will not list at all. So this script does three
jobs the plain copy cannot do:

  1. synthesise `name:` / `description:` / `triggers:` from the tables below
     (explicit, so the prompt prefix stays byte-stable for provider caching);
  2. copy `references/` and `assets/` alongside each SKILL.md, and append a pointer
     list for references the body never mentions — otherwise they are dead weight
     that no agent will ever read;
  3. keep the injected skill set in step with the server's tool surface: the
     `dfm-*`, `repair-loop` and `positioning` skills describe specialist tools that
     only exist when the server runs with `--specialist-tools`.

Usage:
    python install.py --target D:/work/my-cad-project
    python install.py                       # installs into the current directory
    python install.py --with-specialist --force
    python install.py --include-drawing
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG_SKILLS = HERE.parent.parent / "src" / "build123d_mcp" / "skills"

# Tier meanings:
#   always     installed by default
#   specialist needs --with-specialist, mirroring the server's --specialist-tools
#   deprecated needs --include-drawing; the drawing tools move to draftwright (#465)
SKILLS: dict[str, dict[str, object]] = {
    "feature-spec": {
        "dir": "b123d-feature-spec",
        "origin": "local",
        "tier": "always",
        # own frontmatter already; only copied
        "description": "",
        "triggers": [],
    },
    "modeling": {
        "dir": "b123d-modeling",
        "origin": "package",
        "tier": "always",
        "description": (
            "Build or rebuild a 3D part or assembly with build123d-mcp: incremental "
            "execute(), measure-driven verification, named parameters, STEP/STL/3MF export."
        ),
        # Deliberately excludes generic drawing words so a single "model this from the
        # drawing" prompt does not pay for both b123d-modeling and b123d-feature-spec.
        # 轴承 / 标准件 are here because a standard-part prompt is a modelling request, and
        # the skill body is where the search_library -> bd_warehouse routing order lives.
        "triggers": [
            "建模", "三维", "齿轮", "装配体", "CAD", "build123d", "轴承", "标准件",
            "model this", "build this part", "extrude", "revolve", "STEP", "assembly",
        ],
    },
    "edit": {
        "dir": "b123d-edit",
        "origin": "package",
        "tier": "always",
        "description": (
            "Modify an existing model in the live session and prove the delta: resize, "
            "add or remove a feature, re-select faces, compare before and after."
        ),
        "triggers": [
            "改模型", "修改", "调整尺寸", "加特征", "编辑",
            "modify", "change the part", "resize", "add a hole", "edit model",
        ],
    },
    "repair": {
        "dir": "b123d-repair",
        "origin": "package",
        "tier": "always",
        "description": (
            "Diagnose and fix an invalid solid: failed boolean, non-manifold or "
            "self-intersecting geometry, coincident faces, collapsed volume."
        ),
        "triggers": [
            "修复", "无效", "破面", "布尔失败", "自检失败",
            "invalid solid", "repair", "self-intersect", "boolean failed", "non-manifold",
        ],
    },
    "repair-loop": {
        "dir": "b123d-repair-loop",
        "origin": "package",
        "tier": "specialist",
        "description": (
            "Run a bounded diagnose -> repair -> re-verify loop until the validity gate "
            "passes, using check_model and the exact geometry diagnostics."
        ),
        "triggers": ["repair loop", "迭代修复", "反复校验", "check_model"],
    },
    "positioning": {
        "dir": "b123d-positioning",
        "origin": "package",
        "tier": "specialist",
        "description": (
            "Place and mate several named parts: datums, align_check, fit comparison, "
            "interference and clearance measurement."
        ),
        "triggers": ["定位", "配合", "对齐", "positioning", "mate parts", "clearance", "interference"],
    },
    "project-layout": {
        "dir": "b123d-project-layout",
        "origin": "package",
        "tier": "specialist",
        "description": (
            "Lay out a multi-part project: envelope budget, part registry, repeated "
            "families and assembly-level deliverables."
        ),
        "triggers": ["布局", "多台", "项目", "layout", "envelope", "part registry"],
    },
    "dfm-cnc": {
        "dir": "b123d-dfm-cnc",
        "origin": "package",
        "tier": "specialist",
        "description": "Design-for-manufacturing review for CNC milling: walls, tool access, radii, deep pockets.",
        "triggers": ["CNC", "机加工", "可加工性", "dfm milling"],
    },
    "dfm-molding": {
        "dir": "b123d-dfm-molding",
        "origin": "package",
        "tier": "specialist",
        "description": "Design-for-manufacturing review for injection moulding: draft, sinks, uniform wall, parting line.",
        "triggers": ["注塑", "拔模", "molding", "draft angle"],
    },
    "dfm-printing": {
        "dir": "b123d-dfm-printing",
        "origin": "package",
        "tier": "specialist",
        "description": "Design-for-manufacturing review for additive printing: overhangs, orientation, supports, watertightness.",
        "triggers": ["3D打印", "增材", "printing", "overhang", "supports"],
    },
    "dfm-sheet": {
        "dir": "b123d-dfm-sheet",
        "origin": "package",
        "tier": "specialist",
        "description": "Design-for-manufacturing review for sheet metal: bend radius, K-factor, unfold and flanges.",
        "triggers": ["钣金", "折弯", "sheet metal", "bend radius", "unfold"],
    },
    "drawing": {
        "dir": "b123d-drawing",
        "origin": "package",
        "tier": "deprecated",
        "description": "Legacy 2D drawing workflow; the drawing tools move to draftwright (#465).",
        "triggers": ["工程图", "出图", "标注", "三视图", "GD&T", "公差", "drawing", "dimension", "title block"],
    },
}

_ALWAYS, _SPECIALIST, _DEPRECATED = "always", "specialist", "deprecated"

_FRONTMATTER_RE = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n", re.DOTALL)


def source_dir(skill: dict[str, object]) -> Path:
    """Locate the skill directory: authored locally, or from this fork's package."""
    name = str(skill["dir"])
    base = HERE / "skills" if skill["origin"] == "local" else PKG_SKILLS
    cand = base / name
    if (cand / "SKILL.md").exists():
        return cand
    if skill["origin"] == "package":
        try:
            from importlib.resources import files

            packed = Path(str(files("build123d_mcp") / "skills" / name))
            if (packed / "SKILL.md").exists():
                return packed
        except Exception:
            pass
    raise SystemExit(f"cannot find SKILL.md for '{name}' (looked in {cand})")


def claude_markers_to_plain(text: str) -> str:
    """Rewrite Claude-Code-only markers so OpenHands reads them as prose."""
    text = re.sub(r"\[SEND:\s*([^\]]+)\]", r"(show the rendered image at \1 to the user)", text)

    def _ask(match: re.Match) -> str:
        parts = [p.strip() for p in match.group(1).split("|")]
        extra = f" — options: {', '.join(parts[1:])}" if len(parts) > 1 else ""
        return f"(ask the user: {parts[0]}{extra})"

    return re.sub(r"\[ASK:\s*([^\]]+)\]", _ask, text)


def add_frontmatter(raw: str, dir_name: str, description: str, triggers: list[str]) -> str:
    """Set name == dirname and write description + a one-line triggers list.

    Tolerates the fork's frontmatter-less skills: if there is no leading `---`
    block, one is created rather than aborting the install.
    """
    match = _FRONTMATTER_RE.match(raw)
    body = raw[match.end():] if match else raw
    kept = [
        ln
        for ln in (match.group(1).splitlines() if match else [])
        if not re.match(r"\s*(name|description|triggers):", ln)
    ]
    quoted = ", ".join(f'"{t}"' for t in triggers)
    fm = [*kept, f"name: {dir_name}"]
    if description:
        fm.append("description: >-")
        fm.extend(f"  {line}" for line in textwrap_wrap(description, 76))
    if triggers:
        fm.append(f"triggers: [{quoted}]")
    return "---\n" + "\n".join(fm) + "\n---\n\n" + body.lstrip("\r\n")


def textwrap_wrap(text: str, width: int) -> list[str]:
    """Greedy wrap so the folded scalar stays readable and deterministic."""
    words, lines, cur = text.split(), [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > width:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        lines.append(cur)
    return lines


def append_reference_pointers(text: str, src: Path, dir_name: str) -> str:
    """Fork skills ship references/ but never mention it — point at it explicitly."""
    refs = src / "references"
    if not refs.is_dir():
        return text
    missing = [p for p in sorted(refs.glob("*.md")) if p.name not in text and p.stem not in text]
    if not missing:
        return text
    block = "\n\n## Further detail (read on demand)\n\n"
    block += "".join(f"- `references/{p.name}` — {p.stem.replace('-', ' ')}\n" for p in missing)
    block += (
        "\nThese files are part of this skill; read only the one the current step needs, "
        "so the rest stays out of context.\n"
    )
    return text + block


def chosen_tiers(args: argparse.Namespace) -> set[str]:
    tiers = {_ALWAYS}
    if args.with_specialist:
        tiers.add(_SPECIALIST)
    if args.include_drawing:
        tiers.add(_DEPRECATED)
    return tiers


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--target", default=".", help="workspace OpenHands will open (default: cwd)")
    ap.add_argument("--with-specialist", action="store_true",
                    help="also install the dfm / repair-loop / positioning / layout skills "
                         "(start the server with --specialist-tools as well)")
    ap.add_argument("--include-drawing", action="store_true", help="also install the deprecated drawing skill")
    ap.add_argument("--force", action="store_true", help="overwrite existing files")
    args = ap.parse_args()

    target = Path(args.target).resolve()
    skills_root = target / ".agents" / "skills"
    agents_md = target / "AGENTS.md"
    skills_root.mkdir(parents=True, exist_ok=True)

    if agents_md.exists() and not args.force:
        print(f"skip  {agents_md} (exists; use --force to overwrite)")
    else:
        shutil.copyfile(HERE / "AGENTS.md", agents_md)
        print(f"wrote {agents_md}")

    tiers = chosen_tiers(args)
    total = 0
    for skill in SKILLS.values():
        if skill["tier"] not in tiers:
            print(f"off   {skill['dir']} ({skill['tier']} tier; add the matching flag)")
            continue
        src = source_dir(skill)
        dest = skills_root / str(skill["dir"]) / "SKILL.md"
        if dest.exists() and not args.force:
            print(f"skip  {dest.parent} (exists; use --force to overwrite)")
            continue

        if dest.parent.exists():
            shutil.rmtree(dest.parent)
        shutil.copytree(src, dest.parent)

        raw = (src / "SKILL.md").read_text(encoding="utf-8")
        if skill["origin"] == "local":
            text = raw  # already carries its own frontmatter
        else:
            text = add_frontmatter(
                claude_markers_to_plain(raw),
                str(skill["dir"]),
                str(skill["description"]),
                list(skill["triggers"]),  # type: ignore[arg-type]
            )
            text = append_reference_pointers(text, src, str(skill["dir"]))
        dest.write_text(text, encoding="utf-8")

        words = len(re.findall(r"\S+", text))
        total += len(text)
        extra = [p.relative_to(dest.parent).as_posix() for p in dest.parent.rglob("*.md") if p != dest]
        flag = "  >3000 words: on-invoke cost is high" if words > 3000 else ""
        print(f"wrote {dest}  ({words} words, ~{len(text) // 4} tokens on invoke){flag}")
        if extra:
            print(f"      bundled: {', '.join(extra)}")
        if skill["tier"] == _DEPRECATED:
            print("      note: deprecated upstream (#465) — drawings moved to draftwright")

    agents_tokens = len(agents_md.read_text(encoding="utf-8")) // 4
    print(f"\nalways-on cost: AGENTS.md ~{agents_tokens} tokens (every turn)")
    print(f"on-trigger cost: skills ~{total // 4} tokens in total, paid only when a skill loads")
    print(
        "\nNext, in Agent Canvas open Customize > MCP Servers > Add custom server:\n"
        "  STDIO   Name=build123d-mcp\n"
        "          Command=<fork>/.venv/Scripts/build123d-mcp.exe\n"
        "          Command Arguments (one per line): --specialist-tools --library D:/parts\n"
        "          (`--library` and its path each take their own line; drop both if there\n"
        "          is no part library)\n"
        "          Environment: BUILD123D_ALLOWED_ROOTS=<a root that contains your workspace>\n"
        "  SHTTP   URL=http://127.0.0.1:8797/mcp  Authentication=None  Timeout>=120\n"
        "          (keeps one CAD session across restarts; start it first)\n"
        "\nKeep the server flags and the installed skill set in step: a skill that names\n"
        "check_model / dfm_check / export_drawing is only useful with --specialist-tools.\n"
        "--library PATH is what registers search_library / load_part; without it the\n"
        "part-library routing in AGENTS.md and b123d-modeling has nothing to call, and\n"
        "standard parts fall straight through to bd_warehouse or hand-built primitives.\n"
        "\nThen create a NEW conversation: MCP servers and the skill catalog are read at\n"
        "start, not applied to a running one."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
