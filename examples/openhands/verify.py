#!/usr/bin/env python3
"""Verify an OpenHands workspace is wired for this fork of build123d-mcp.

Static checks (no OpenHands needed):
  * AGENTS.md exists and stays small enough to be paid on every turn
  * every .agents/skills/<dir>/SKILL.md has frontmatter with name == dirname, a
    description, and triggers — the fork ships none, so this is the regression
    install.py exists to prevent
  * references/ and assets/ that were copied are actually pointed at
  * no two skills share a trigger (that would double-inject on one prompt)
  * skills that name specialist-only tools while the server was not installed with
    --specialist-tools

Dynamic check (only if the openhands SDK is importable):
  * ask the real loader to read the directory, so what OpenHands sees is what is
    verified here.

Usage:
    python verify.py --target D:/work/my-cad-project
    python verify.py --target . --prompt "照这张图纸把左曲柄齿轮建出来"
"""

from __future__ import annotations

import argparse
import importlib
import re
import sys
from pathlib import Path

ALWAYS_ON_TOKEN_LIMIT = 2000  # AGENTS.md is re-read on every turn of every conversation
ON_INVOKE_WARN = 3000         # words; above this the skill body dominates its own trigger

DEFAULT_PROMPT = "照这张图纸把左曲柄齿轮建出来，然后校核特征尺寸"

# Tools that only exist when the server runs with --specialist-tools /
# BUILD123D_SPECIALIST_TOOLS (see src/build123d_mcp/server.py: register_specialist_tools).
SPECIALIST_TOOLS = (
    "check_model",
    "inspect_interference",
    "dfm_check",
    "export_drawing",
    "overlay_section_loops",
)


def parse_frontmatter(text: str) -> tuple[dict[str, object], list[str]]:
    m = re.match(r"\A---\r?\n(.*?)\r?\n---\r?\n", text, re.DOTALL)
    if not m:
        return {}, ["missing YAML frontmatter — OpenHands will not list this skill"]
    data: dict[str, object] = {}
    problems: list[str] = []
    lines = m.group(1).splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip() or ":" not in line or line.startswith(("  ", "\t")):
            i += 1
            continue
        key, _, val = line.partition(":")
        key, val = key.strip(), val.strip()
        if val in (">-", ">", "|", "|-"):  # folded / literal block scalar
            block: list[str] = []
            i += 1
            while i < len(lines) and (lines[i].startswith(("  ", "\t")) or not lines[i].strip()):
                block.append(lines[i].strip())
                i += 1
            data[key] = " ".join(w for w in " ".join(block).split())
            continue
        if key == "triggers":
            items = re.findall(r'"([^"]*)"|\'([^\']*)\'|([^,\[\]\s]+)', val)
            data[key] = [a or b or c for a, b, c in items]
        else:
            data[key] = val.strip("'\"")
        i += 1
    if not data.get("name"):
        problems.append("frontmatter has no name")
    if not data.get("description"):
        problems.append("frontmatter has no description (the agent cannot decide to invoke it)")
    return data, problems


def check(target: Path, prompt: str) -> int:
    failures = 0
    warnings = 0
    agents = target / "AGENTS.md"
    if not agents.exists():
        print(f"FAIL  {agents} missing — OpenHands loads it as always-on repo context")
        return failures + 1
    text = agents.read_text(encoding="utf-8")
    tokens = len(text) // 4
    ok = "OK   " if tokens <= ALWAYS_ON_TOKEN_LIMIT else "OVER "
    print(f"{ok}  AGENTS.md ~{tokens} tokens, paid every turn"
          f"{'' if tokens <= ALWAYS_ON_TOKEN_LIMIT else f' (> {ALWAYS_ON_TOKEN_LIMIT})'}")
    failures += tokens > ALWAYS_ON_TOKEN_LIMIT
    if "specs/" not in text:
        warnings += 1
        print("warn   AGENTS.md has no spec gate rule (specs/<drawing-number>.md) — the "
              "feature ledger is then optional, and an untriggered turn pays nothing for it")

    skills_root = target / ".agents" / "skills"
    if not skills_root.is_dir():
        print(f"FAIL  {skills_root} missing — run install.py first")
        return failures + 1

    prompt_lower = prompt.lower()
    seen_triggers: dict[str, str] = {}
    installed: dict[str, str] = {}

    for skill_md in sorted(skills_root.glob("*/SKILL.md")):
        dir_name = skill_md.parent.name
        body = skill_md.read_text(encoding="utf-8")
        meta, problems = parse_frontmatter(body)
        if meta.get("name") != dir_name:
            problems.append(f"name '{meta.get('name')}' must match directory '{dir_name}'")
        triggers = [str(t) for t in (meta.get("triggers") or [])]
        if not triggers:
            problems.append("no triggers: the skill loads only if the model picks it")

        words = len(re.findall(r"\S+", body))
        hit = [t for t in triggers if t.lower() in prompt_lower]
        status = "FAIL" if problems else "OK   "
        print(f"{status}  {dir_name}: {words} words, ~{len(body) // 4} tokens on invoke, "
              f"{len(triggers)} triggers")
        for t in triggers:
            low = t.lower()
            if low in seen_triggers and seen_triggers[low] != dir_name:
                problems.append(f"trigger \"{t}\" collides with {seen_triggers[low]} "
                                "— one prompt would inject both skills")
            seen_triggers.setdefault(low, dir_name)
        if hit:
            print(f"       auto-injects for the sample prompt via {hit}")
        if words > ON_INVOKE_WARN:
            warnings += 1
            print(f"       warn: >{ON_INVOKE_WARN} words; move detail into references/")

        # bundled sub-files must be discoverable from the body
        for sub in sorted(p for p in skill_md.parent.rglob("*.md") if p != skill_md):
            rel = sub.relative_to(skill_md.parent).as_posix()
            pointed = rel in body or sub.stem in body or sub.name in body
            print(f"       {'ok  ' if pointed else 'warn'} {rel}"
                  f"{'' if pointed else ' — copied but never referenced, no agent will read it'}")
            if not pointed:
                warnings += 1

        named = [t for t in SPECIALIST_TOOLS if t in body]
        if named:
            installed[dir_name] = ", ".join(named)

        for p in problems:
            print(f"       - {p}")
        failures += len(problems)

    if installed:
        print("\n--- specialist tool surface ---")
        for dir_name, named in installed.items():
            print(f"note   {dir_name} names {named}; those tools require the server to run "
                  "with --specialist-tools")

    print("\n--- dynamic check (openhands SDK) ---")
    loaded = None
    for module in ("openhands.sdk.skills", "openhands.sdk.context", "openhands.sdk"):
        try:
            mod = importlib.import_module(module)
        except Exception:
            continue
        fn = getattr(mod, "load_skills_from_dir", None)
        if fn:
            loaded = (module, fn)
            break
    if loaded is None:
        print("skip: openhands SDK not importable here. In Agent Canvas confirm the skills "
              "appear under Customize > Skills, and read the first SystemPromptEvent of a new "
              "conversation to see them listed in the skills block.")
    else:
        module, fn = loaded
        try:
            print(f"{module}.load_skills_from_dir -> {fn(skills_root)}")
        except Exception as exc:  # version drift in the SDK surface
            print(f"warn: loader call failed ({exc}); static checks above still stand")

    return failures, warnings


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--target", default=".", help="workspace checked by install.py")
    ap.add_argument("--prompt", default=DEFAULT_PROMPT, help="sample user message for trigger matching")
    args = ap.parse_args()
    failures, warnings = check(Path(args.target).resolve(), args.prompt)
    tail = f", {warnings} warning(s)" if warnings else ""
    print(f"\n{'PASS' if not failures else f'{failures} issue(s)'}{tail}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
