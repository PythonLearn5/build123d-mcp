"""Tests for the install_skill tool (Agent Skills spec targets & frontmatter)."""

import inspect
import re
from pathlib import Path

import pytest

from build123d_mcp.tools.install_skill import (
    _TARGET_ROOTS,
    BUNDLE,
    SKILLS,
    TARGETS,
    _dest_exists,
    _load_raw,
    _strip_claude_markers,
    _strip_frontmatter,
    install_skill,
)

# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _installed_root(tmp_path: Path, target: str, skill_dir: str) -> Path:
    """Where *target* unpacks a skill directory (openhands and dot-agents share one)."""
    return tmp_path.joinpath(*_TARGET_ROOTS[target], skill_dir)


def _parse_frontmatter(text: str) -> tuple[dict[str, object], str]:
    """Parse leading YAML frontmatter (`---\\n...\\n---\\n`) into key/value pairs and body.

    Handles the two shapes the spec allows for a long description — an inline
    scalar and a folded/literal block scalar (`description: >-`) — and turns the
    one-line `triggers: [...]` flow sequence into a list. Continuation lines of a
    block scalar are prose, not keys, so they must not be split on ":".
    """
    m = re.match(r"\A---\r?\n(.*?)\r?\n---\r?\n?(.*)\Z", text, re.DOTALL)
    assert m is not None, "SKILL.md must start with YAML frontmatter delimited by ---"
    fm: dict[str, object] = {}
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
            fm[key] = " ".join(" ".join(block).split())
            continue
        if key == "triggers":
            items = re.findall(r'"([^"]*)"|\'([^\']*)\'|([^,\[\]\s]+)', val)
            fm[key] = [a or b or c for a, b, c in items]
        else:
            fm[key] = val.strip("'\"")
        i += 1
    return fm, m.group(2)


def _inline_scalar(text: str, key: str) -> str | None:
    """Value of `key:` when written as a one-line scalar; None if block/absent.

    Only a *plain* scalar is broken by an unquoted ": " — a block scalar is not,
    so the YAML-safety check needs to know which form the author used.
    """
    m = re.search(rf"^{key}:[ \t]*(.*?)[ \t]*$", text, re.M)
    if m is None:
        return None
    value = m.group(1)
    if not value or value[0] in ">|":
        return None
    return value.strip("'\"")


# ---------------------------------------------------------------------------
# _load_raw & Agent Skills spec frontmatter
# ---------------------------------------------------------------------------


def test_load_raw_returns_skill_content():
    content = _load_raw("drawing")
    assert "Engineering Drawing" in content
    assert len(content) > 1000


def test_load_raw_modeling_returns_skill_content():
    content = _load_raw("modeling")
    assert "Build 3D Geometry" in content
    assert "base sketch/solid/shell or cored body" in content
    assert "Choose the body family before detailing" in content
    assert "build123d://skill/repair" in content
    assert "Fillets, chamfers and small detail cuts do not count as dominant-form" in content
    assert "correction; use them only after the main volume" in content
    assert "Thin-walled open cover / tray / housing" in content
    assert "Cored annular flange / circular housing" in content
    assert "Cast gearbox / pump housing with bosses and flanges" in content
    assert "Open spoked / ribbed / windowed casting" in content
    assert "it does not\n  recognize arbitrary spokes" in content
    assert "Axisymmetric stepped part" in content
    assert "Use canonical source only for evidenced global revisions" in content
    assert "Do not globally rebuild a checkpoint" in content
    assert 'execute_file(path="model.py"' in content
    assert "calibrated image evidence may resolve" in content
    assert "Never trace dimension/leader/hatch lines" in content
    assert len(content) > 1000


def test_modeling_skill_contains_dominant_form_correction_loop():
    content = _load_raw("modeling")
    start = content.index("### Dominant-form correction")
    end = content.index("## Step 4", start)
    section = content[start:end]

    assert "first valid render" in section
    assert "diagnostic checkpoint" in section
    assert "dominant body family" in section
    assert "body-class level" in section
    for phrase in (
        "Axisymmetric shell",
        "Repeated radial features",
        "Blind pocket vs through void",
        "Sheet metal",
        "Interface preservation",
    ):
        assert phrase in section
    assert "fixture" not in section.lower()
    assert "Structural validity is not drawing-fidelity evidence" in section


def test_load_raw_edit_returns_skill_content():
    content = _load_raw("edit")
    assert "Edit Existing build123d Geometry" in content
    assert len(content) > 1000


def test_load_raw_repair_returns_skill_content():
    content = _load_raw("repair")
    assert "Repair Invalid Geometry" in content
    assert len(content) > 1000


@pytest.mark.parametrize("skill", tuple(SKILLS))
def test_shipped_skills_have_valid_agent_skills_frontmatter(skill):
    """Every SKILL.md must conform to https://agentskills.io/specification."""
    raw = _load_raw(skill)
    fm, body = _parse_frontmatter(raw)

    expected_dir = SKILLS[skill]["dir"]
    name = fm.get("name", "")
    description = fm.get("description", "")

    assert name == expected_dir, f"name {name!r} must match parent dir {expected_dir!r}"
    assert 1 <= len(name) <= 64
    assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name), f"invalid skill name: {name!r}"

    assert 1 <= len(description) <= 1024
    # Avoid unquoted YAML mapping syntax inside a *plain* scalar description; a
    # folded block scalar (`description: >-`) may contain colons freely.
    inline = _inline_scalar(raw, "description")
    if inline is not None:
        assert ": " not in inline, f"unquoted ': ' in description breaks YAML: {inline!r}"
    assert body.lstrip().startswith("# ")


# ---------------------------------------------------------------------------
# _strip_frontmatter
# ---------------------------------------------------------------------------


def test_strip_frontmatter_removes_leading_yaml_only():
    doc = "---\nname: demo\ndescription: test\n---\n\n# Heading\n\n---\n\nBody\n"
    out = _strip_frontmatter(doc)
    assert out == "# Heading\n\n---\n\nBody\n"


def test_strip_frontmatter_handles_crlf():
    doc = "---\r\nname: demo\r\n---\r\n\r\n# Heading\r\n"
    assert _strip_frontmatter(doc) == "# Heading\r\n"


def test_strip_frontmatter_noop_without_frontmatter():
    doc = "# Heading\n\n---\n\nBody\n"
    assert _strip_frontmatter(doc) == doc


# ---------------------------------------------------------------------------
# _strip_claude_markers
# ---------------------------------------------------------------------------


def test_strip_send_marker():
    out = _strip_claude_markers("See [SEND: /tmp/foo.png] for the result.")
    assert "[SEND:" not in out
    assert "/tmp/foo.png" in out


def test_strip_ask_marker_with_options():
    out = _strip_claude_markers("[ASK: Which size? | A4 | A3]")
    assert "[ASK:" not in out
    assert "Which size?" in out
    assert "A4" in out


def test_strip_ask_marker_no_options():
    out = _strip_claude_markers("[ASK: Ready to proceed?]")
    assert "[ASK:" not in out
    assert "Ready to proceed?" in out


def test_shipped_skills_have_no_personal_markers():
    """[SEND:]/[ASK:] are conventions of the maintainer's own client setup —
    the claude install target ships SKILL.md verbatim, so the source files
    must spell the instructions out in plain English instead."""
    for skill in SKILLS:
        raw = _load_raw(skill)
        assert "[SEND:" not in raw, f"{skill} skill contains a [SEND:] marker"
        assert "[ASK:" not in raw, f"{skill} skill contains an [ASK:] marker"


# ---------------------------------------------------------------------------
# target: claude (default)
# ---------------------------------------------------------------------------


def test_install_defaults_to_claude_modeling(tmp_path):
    result = install_skill(cwd=tmp_path)
    dest = tmp_path / ".claude" / "skills" / "b123d-modeling" / "SKILL.md"
    assert dest.exists()
    content = _read(dest)
    fm, _ = _parse_frontmatter(content)
    assert fm["name"] == "b123d-modeling"
    assert "Build 3D Geometry" in content
    assert "Installed" in result


@pytest.mark.parametrize(
    ("skill", "skill_dir", "heading"),
    [
        ("rules", "b123d-rules", "Hard rules for a build123d-mcp session"),
        ("modeling", "b123d-modeling", "Build 3D Geometry"),
        ("edit", "b123d-edit", "Edit Existing build123d Geometry"),
        ("repair", "b123d-repair", "Repair Invalid Geometry"),
        ("drawing", "b123d-drawing", "Engineering Drawing"),
    ],
)
def test_install_claude_all_skills(tmp_path, skill, skill_dir, heading):
    result = install_skill(target="claude", cwd=tmp_path, skill=skill)
    dest = tmp_path / ".claude" / "skills" / skill_dir / "SKILL.md"
    assert dest.exists()
    content = _read(dest)
    fm, _ = _parse_frontmatter(content)
    assert fm["name"] == skill_dir
    assert heading in content
    assert "Installed" in result


def test_install_claude_no_overwrite(tmp_path):
    install_skill(target="claude", cwd=tmp_path, skill="drawing")
    result = install_skill(target="claude", cwd=tmp_path, skill="drawing")
    assert "already" in result.lower()


def test_install_claude_force(tmp_path):
    install_skill(target="claude", cwd=tmp_path, skill="drawing")
    result = install_skill(target="claude", force=True, cwd=tmp_path, skill="drawing")
    assert "Installed" in result


def test_install_claude_preserves_raw_content(tmp_path):
    install_skill(target="claude", cwd=tmp_path, skill="drawing")
    dest = tmp_path / ".claude" / "skills" / "b123d-drawing" / "SKILL.md"
    raw = _load_raw("drawing")
    assert _read(dest) == raw


# ---------------------------------------------------------------------------
# target: dot-agents
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("skill", "skill_dir", "heading"),
    [
        ("modeling", "b123d-modeling", "Build 3D Geometry"),
        ("edit", "b123d-edit", "Edit Existing build123d Geometry"),
        ("repair", "b123d-repair", "Repair Invalid Geometry"),
        ("drawing", "b123d-drawing", "Engineering Drawing"),
    ],
)
def test_install_dot_agents_all_skills(tmp_path, skill, skill_dir, heading):
    result = install_skill(target="dot-agents", cwd=tmp_path, skill=skill)
    dest = tmp_path / ".agents" / "skills" / skill_dir / "SKILL.md"
    assert dest.exists()
    content = _read(dest)
    fm, _ = _parse_frontmatter(content)
    assert fm["name"] == skill_dir
    assert heading in content
    assert "[SEND:" not in content
    assert "Installed" in result
    assert "AGENTS.md" in result
    assert ".windsurfrules" in result


def test_install_dot_agents_no_overwrite(tmp_path):
    install_skill(target="dot-agents", cwd=tmp_path, skill="modeling")
    result = install_skill(target="dot-agents", cwd=tmp_path, skill="modeling")
    assert "already" in result.lower()


def test_install_dot_agents_force(tmp_path):
    install_skill(target="dot-agents", cwd=tmp_path, skill="modeling")
    result = install_skill(target="dot-agents", force=True, cwd=tmp_path, skill="modeling")
    assert "Installed" in result


# ---------------------------------------------------------------------------
# target: openhands — what the strictest .agents/skills reader needs
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("skill", tuple(SKILLS))
def test_openhands_installs_are_listable_and_triggered(skill, tmp_path):
    """OpenHands lists a skill only if its frontmatter says so, and auto-loads it
    only when a trigger hits. A SKILL.md without triggers is invisible until the
    model happens to think of it."""
    install_skill(target="openhands", cwd=tmp_path, skill=skill)
    dest = tmp_path / ".agents" / "skills" / SKILLS[skill]["dir"] / "SKILL.md"
    fm, body = _parse_frontmatter(_read(dest))
    assert fm.get("triggers"), f"{skill} installed without triggers"
    assert "triggers:" not in body, "triggers: must land inside the frontmatter, not the body"


def test_openhands_triggers_match_the_table(tmp_path):
    install_skill(target="openhands", cwd=tmp_path, skill="modeling")
    dest = tmp_path / ".agents" / "skills" / "b123d-modeling" / "SKILL.md"
    fm, _ = _parse_frontmatter(_read(dest))
    assert fm["triggers"] == list(SKILLS["modeling"]["triggers"])


def test_openhands_keeps_authored_triggers(tmp_path):
    """b123d-rules ships its own triggers; the installer must not rewrite them."""
    authored = _parse_frontmatter(_load_raw("rules"))[0]["triggers"]
    install_skill(target="openhands", cwd=tmp_path, skill="rules")
    dest = tmp_path / ".agents" / "skills" / "b123d-rules" / "SKILL.md"
    fm, _ = _parse_frontmatter(_read(dest))
    assert fm["triggers"] == authored


def test_openhands_installs_have_no_trigger_collisions(tmp_path):
    """One prompt answering two triggers injects both skills at once.

    ``b123d-rules`` is the always-on gate and deliberately claims the generic modelling words
    (模型 / 图纸 / 图片 / execute …) that the procedure skills leave free, so its list is meant to
    overlap theirs — a modelling prompt must load the rules even when it also loads a procedure
    skill. Only the procedure skills must stay mutually exclusive.
    """
    install_skill(
        target="openhands",
        cwd=tmp_path,
        skill=BUNDLE,
        with_specialist=True,
        include_deprecated=True,
    )
    rules_dir = SKILLS["rules"]["dir"]
    seen: dict[str, str] = {}
    for skill_md in sorted((tmp_path / ".agents" / "skills").glob("*/SKILL.md")):
        if skill_md.parent.name == rules_dir:
            continue
        fm, _ = _parse_frontmatter(_read(skill_md))
        for trigger in fm["triggers"]:
            low = str(trigger).lower()
            assert low not in seen, (
                f"{skill_md.parent.name} collides with {seen[low]} on {trigger!r}"
            )
            seen[low] = skill_md.parent.name


def test_openhands_adds_pointers_for_unnamed_references(tmp_path):
    install_skill(target="openhands", cwd=tmp_path, skill="modeling")
    root = tmp_path / ".agents" / "skills" / "b123d-modeling"
    content = _read(root / "SKILL.md")
    names = sorted(p.name for p in (root / "references").glob("*.md"))
    assert len(names) == 3
    for name in names:
        assert f"references/{name}" in content


@pytest.mark.parametrize("skill", tuple(SKILLS))
def test_dot_agents_copy_is_left_alone(skill, tmp_path):
    """dot-agents serves harnesses that never asked for a trigger list, so it must keep
    producing exactly the pre-OpenHands file. Otherwise every Codex / Cursor install
    silently picks up keys their loader has to interpret."""
    install_skill(target="dot-agents", cwd=tmp_path, skill=skill)
    dest = tmp_path / ".agents" / "skills" / SKILLS[skill]["dir"] / "SKILL.md"
    assert _read(dest) == _strip_claude_markers(_load_raw(skill))
    assert "Further detail" not in _read(dest)


def test_openhands_and_dot_agents_share_one_directory(tmp_path):
    """Same path, different file: the second install has to say why it did nothing."""
    install_skill(target="dot-agents", cwd=tmp_path, skill="modeling")
    result = install_skill(target="openhands", cwd=tmp_path, skill="modeling")
    assert "already" in result.lower()
    assert "triggers" in result and "force" in result
    assert (
        _read(tmp_path / ".agents" / "skills" / "b123d-modeling" / "SKILL.md").count("triggers:")
        == 0
    )
    install_skill(target="openhands", force=True, cwd=tmp_path, skill="modeling")
    assert "triggers:" in _read(tmp_path / ".agents" / "skills" / "b123d-modeling" / "SKILL.md")


# ---------------------------------------------------------------------------
# bundled files — every target
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("target", TARGETS)
def test_bundled_files_travel_with_every_target(target, tmp_path):
    """The claude and dot-agents bodies name references/ paths too; a copied
    file no body names is dead weight, a named file that was not copied is a dead link."""
    install_skill(target=target, cwd=tmp_path, skill="modeling")
    root = _installed_root(tmp_path, target, "b123d-modeling")
    assert (root / "references" / "extrude-revolve.md").exists()
    assert (root / "references" / "sketch-and-profiles.md").exists()


def test_claude_install_is_verbatim(tmp_path):
    install_skill(target="claude", cwd=tmp_path, skill="modeling")
    root = tmp_path / ".claude" / "skills" / "b123d-modeling"
    assert _read(root / "SKILL.md") == _load_raw("modeling")


@pytest.mark.parametrize("target", TARGETS)
def test_force_replaces_stale_bundled_files(target, tmp_path):
    root = _installed_root(tmp_path, target, "b123d-modeling")
    install_skill(target=target, cwd=tmp_path, skill="modeling")
    (root / "references" / "obsolete.md").write_text("# gone\n", encoding="utf-8")
    install_skill(target=target, force=True, cwd=tmp_path, skill="modeling")
    assert not (root / "references" / "obsolete.md").exists()
    assert (root / "references" / "extrude-revolve.md").exists()


# ---------------------------------------------------------------------------
# skill="all" and the always tier — the bundle path
# ---------------------------------------------------------------------------


def test_bundle_installs_only_the_always_tier_by_default(tmp_path):
    result = install_skill(target="dot-agents", cwd=tmp_path, skill=BUNDLE)
    root = tmp_path / ".agents" / "skills"
    assert (root / "b123d-repair" / "SKILL.md").exists()
    assert (root / "b123d-rules" / "SKILL.md").exists()
    assert not (root / "b123d-dfm-cnc").exists()
    assert not (root / "b123d-drawing").exists()
    assert "--with-specialist" in result
    assert "--include-deprecated" in result


def test_bundle_can_be_told_to_take_everything(tmp_path):
    install_skill(
        target="dot-agents",
        cwd=tmp_path,
        skill=BUNDLE,
        with_specialist=True,
        include_deprecated=True,
    )
    installed = list((tmp_path / ".agents" / "skills").glob("*/SKILL.md"))
    assert len(installed) == len(SKILLS)


def test_bundle_writes_no_agents_md(tmp_path):
    """AGENTS.md was retired in favour of the b123d-rules skill, so the bundle must not
    resurrect a workspace-root file nothing writes any more."""
    install_skill(target="dot-agents", cwd=tmp_path, skill=BUNDLE)
    assert not (tmp_path / "AGENTS.md").exists()
    assert (tmp_path / ".agents" / "skills" / "b123d-rules" / "SKILL.md").is_file()


def test_agents_md_skill_is_gone():
    result = install_skill(skill="agents-md")
    assert "Unknown skill" in result
    assert "agents-md" not in result.split("Supported skills:")[1]


def test_rules_skill_fits_the_always_on_budget():
    """b123d-rules took over the per-turn AGENTS.md, so it fires on nearly every modelling
    turn and must keep the gate that made the old file worth its cost."""
    text = _load_raw("rules")
    assert len(text) // 4 <= 2000
    assert "specs/" in text, "the spec gate is the whole point of the rule set"
    assert "b123d-feature-spec" not in text, (
        "Rule 0 must be self-contained now that the spec skill is gone"
    )


def test_dest_exists_follows_the_bundle(tmp_path):
    assert not _dest_exists("dot-agents", cwd=tmp_path, skill=BUNDLE)
    install_skill(target="dot-agents", cwd=tmp_path, skill="edit")
    assert _dest_exists("dot-agents", cwd=tmp_path, skill=BUNDLE)


# ---------------------------------------------------------------------------
# retired & unknown targets / skills
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("retired", ("agents-md", "cursor", "windsurf"))
def test_retired_targets_point_to_dot_agents_and_cleanup(tmp_path, retired):
    result = install_skill(target=retired, cwd=tmp_path, skill="modeling")
    assert "retired" in result.lower()
    assert "dot-agents" in result
    assert "AGENTS.md" in result
    assert ".windsurfrules" in result
    assert "<!-- b123d-" in result
    assert list(tmp_path.iterdir()) == []


def test_unknown_target_returns_error():
    result = install_skill(target="unknown-agent", skill="drawing")
    assert "Unknown target" in result
    assert "unknown-agent" in result


def test_unknown_skill_returns_error():
    result = install_skill(skill="welding")
    assert "Unknown skill" in result
    assert "welding" in result


# ---------------------------------------------------------------------------
# _dest_exists
# ---------------------------------------------------------------------------


def test_dest_exists_false_before_install(tmp_path):
    for target in TARGETS:
        assert not _dest_exists(target, cwd=tmp_path)


def test_dest_exists_true_after_install(tmp_path):
    for target in TARGETS:
        install_skill(target=target, cwd=tmp_path, skill="modeling")
        assert _dest_exists(target, cwd=tmp_path, skill="modeling")


def test_dest_exists_unknown_target():
    assert not _dest_exists("unknown")


def test_dest_exists_tracks_skills_independently(tmp_path):
    install_skill(target="dot-agents", cwd=tmp_path, skill="drawing")
    assert _dest_exists("dot-agents", cwd=tmp_path, skill="drawing")
    assert not _dest_exists("dot-agents", cwd=tmp_path, skill="modeling")
    assert not _dest_exists("dot-agents", cwd=tmp_path, skill="edit")
    assert not _dest_exists("dot-agents", cwd=tmp_path, skill="repair")


# ---------------------------------------------------------------------------
# server instructions, tool signature, + skill resources
# ---------------------------------------------------------------------------


def test_server_install_skill_defaults_match_tool():
    from build123d_mcp import server

    server_sig = inspect.signature(server.install_skill)
    tool_sig = inspect.signature(install_skill)
    assert server_sig.parameters["target"].default == "claude"
    assert server_sig.parameters["target"].default == tool_sig.parameters["target"].default
    assert server_sig.parameters["skill"].default == tool_sig.parameters["skill"].default
    # Everything the MCP tool advertises must actually reach install_skill().
    assert set(server_sig.parameters) <= set(tool_sig.parameters)
    for name, param in server_sig.parameters.items():
        assert param.default == tool_sig.parameters[name].default, name


def test_server_instructions_registered():
    # The instructions field is what stays visible when MCP clients defer tool
    # schemas behind tool search — it must exist and fit the 2KB client cap.
    from build123d_mcp.server import _INSTRUCTIONS, mcp

    assert mcp.instructions == _INSTRUCTIONS
    assert 0 < len(_INSTRUCTIONS.encode("utf-8")) <= 2048
    for needle in (
        "execute()",
        "measure()",
        "skill/modeling",
        "skill/edit",
        "skill/repair",
        # Drawings moved out to draftwright (#465); the instructions must say
        # where they went rather than silently dropping the capability.
        "draftwright",
    ):
        assert needle in _INSTRUCTIONS
    assert "skill/drawing" not in _INSTRUCTIONS


def test_modeling_skill_resource_registered():
    import asyncio

    from build123d_mcp.server import mcp

    uris = {str(r.uri) for r in asyncio.run(mcp.list_resources())}
    assert "build123d://skill/modeling" in uris
    assert "build123d://skill/edit" in uris
    assert "build123d://skill/drawing" in uris
    assert "build123d://skill/repair" in uris


def test_every_shipped_skill_has_a_resource():
    # install_skill()'s table is the list of things a client can put on disk; the
    # resource list is the same knowledge for clients that only read. Both grew
    # independently at first, so a skill could end up in one and not the other.
    import asyncio

    from build123d_mcp.server import mcp

    uris = {str(r.uri) for r in asyncio.run(mcp.list_resources())}
    missing = [s for s in SKILLS if f"build123d://skill/{s}" not in uris]
    assert not missing, f"skills without a build123d://skill resource: {missing}"


@pytest.mark.parametrize(
    "fn_name",
    (
        "build123d_drawing_skill",
        "build123d_modeling_skill",
        "build123d_rules_skill",
        "build123d_edit_skill",
        "build123d_repair_skill",
    ),
)
def test_skill_resources_strip_frontmatter(fn_name):
    from build123d_mcp import server

    text = getattr(server, fn_name)()
    assert not text.startswith("---")
    assert text.startswith("# ")


# ---------------------------------------------------------------------------
# CLI surface
# ---------------------------------------------------------------------------


def test_cli_forwards_the_bundle_flags(monkeypatch, tmp_path):
    from build123d_mcp.cli import _cmd_install_skill

    plain = tmp_path / "plain"
    plain.mkdir()
    monkeypatch.chdir(plain)
    _cmd_install_skill(["--target", "dot-agents", "--skill", BUNDLE])
    skills = plain / ".agents" / "skills"
    assert (skills / "b123d-modeling" / "SKILL.md").is_file()
    assert (skills / "b123d-rules" / "SKILL.md").is_file()
    assert not (skills / "b123d-repair-loop").exists()
    assert not (plain / "AGENTS.md").exists()

    everything = tmp_path / "everything"
    everything.mkdir()
    monkeypatch.chdir(everything)
    _cmd_install_skill(
        [
            "--target",
            "openhands",
            "--skill",
            BUNDLE,
            "--with-specialist",
            "--include-deprecated",
        ]
    )
    installed = [p for p in (everything / ".agents" / "skills").iterdir() if p.is_dir()]
    assert len(installed) == len(SKILLS)
    assert not (everything / "AGENTS.md").exists()
    # The openhands target is what makes the bundle usable there: every skill triggered.
    for skill_md in (everything / ".agents" / "skills").glob("*/SKILL.md"):
        fm, _ = _parse_frontmatter(_read(skill_md))
        assert fm.get("triggers"), skill_md
