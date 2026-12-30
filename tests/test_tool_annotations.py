"""Every MCP tool declares annotations (readOnlyHint/destructiveHint/idempotentHint)
so clients can auto-approve read-only queries and not gate the verify loop (#368)."""

from build123d_mcp import server


def _annotations():
    # The default (non-experimental) tool set; register_experimental_tools() is not
    # called, so this doesn't mutate the shared singleton for other tests.
    return {t.name: t.annotations for t in server.mcp._tool_manager.list_tools()}


def test_every_tool_declares_annotations():
    missing = [n for n, a in _annotations().items() if a is None]
    assert missing == [], f"tools missing annotations: {missing}"


def test_read_only_query_tools_are_marked_read_only():
    a = _annotations()
    for n in (
        "measure",
        "validate",
        "locate_gate_defects",
        "compare",
        "cross_sections",
        "inspect_part",
        "find_holes",
        "find_hole_patterns",
        "find_bosses",
        "find_bored_bosses",
        "find_countersinks",
        "find_teeth",
        "inspect_features",
        "diff_step",
        "session_state",
        "design_audit",
        "analyze_printability",
        "render_view",
        "render_drawing",
        "script",
        "inspect_drawing",
        "lint_drawing",
        "view_axes",
        "suggest_view_layout",
        "search_library",
        "last_error",
        "repair_hints",
        "repair_advice",
        "version",
        "workflow_hints",
        "list_helpers",
        "health_check",
        # Drawing preprocessing: quality assessment only reads metrics; OCR
        # returns strings + boxes and writes nothing unless output_dir is given.
        "check_drawing_quality",
        "recognize_drawing_text",
    ):
        assert a[n].read_only_hint is True, n


def test_mutating_tools_are_not_read_only():
    a = _annotations()
    for n in (
        "execute",
        "execute_file",
        "load_part",
        "import_cad_file",
        "edit_feature",
        "install_skill",
        "save_drawing_annotations",
    ):
        assert a[n].read_only_hint is False, n


def test_idempotent_mutations_are_flagged():
    a = _annotations()
    # resolve(label=) writes session.geometry_refs — mutating, but idempotent (overwrite).
    for n in ("export", "bank_candidate", "save_snapshot", "restore_snapshot", "resolve",
              # Drawing preprocessing writes derived files, never session state,
              # and re-running overwrites the same outputs.
              "render_pdf", "enhance_drawing", "preprocess_drawing",
              "compress_drawing"):
        assert a[n].read_only_hint is False and a[n].idempotent_hint is True, n


def test_reset_is_destructive():
    a = _annotations()["reset"]
    assert a.read_only_hint is False and a.destructive_hint is True and a.idempotent_hint is True


def test_no_tool_is_both_read_only_and_destructive():
    # A read-only tool that also claims to be destructive is a classification bug.
    bad = [n for n, a in _annotations().items() if a.read_only_hint and a.destructive_hint]
    assert bad == [], bad


def test_experimental_tools_are_read_only_when_enabled():
    before = set(_annotations())
    server.register_experimental_tools()
    try:
        a = _annotations()
        assert a["verify_spec"].read_only_hint is True
        assert a["suggest_spec"].read_only_hint is True
    finally:
        for name in ("verify_spec", "suggest_spec"):
            try:
                server.mcp.remove_tool(name)
            except Exception:  # noqa: BLE001 - tolerate a not-registered tool
                pass
    assert set(_annotations()) == before  # singleton restored for other tests


def test_specialist_tools_are_read_only_when_enabled():
    # The specialist diagnostics are off the default surface (#417) and read-only
    # when wired in by --specialist-tools.
    before = set(_annotations())
    specialist = ("check_model", "inspect_interference", "dfm_check", "section_loops")
    outputs = ("overlay_section_loops", "export_drawing")
    assert (set(specialist) | set(outputs)) & before == set()
    server.register_specialist_tools()
    try:
        a = _annotations()
        for n in specialist:
            assert a[n].read_only_hint is True, n
        for name in outputs:
            assert a[name].read_only_hint is False
    finally:
        for name in (*specialist, *outputs):
            try:
                server.mcp.remove_tool(name)
            except Exception:  # noqa: BLE001 - tolerate a not-registered tool
                pass
    assert set(_annotations()) == before  # singleton restored for other tests
