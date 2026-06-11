"""Tests for scripts/live_turn.py — the pure classify/render core (no network)."""
import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "live_turn", Path(__file__).resolve().parent.parent / "scripts" / "live_turn.py")
live_turn = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(live_turn)


def _event(*parts, partial=False, **extra):
    e = {"content": {"parts": list(parts)}}
    if partial:
        e["partial"] = True
    e.update(extra)
    return e


# ── SSE parsing ──────────────────────────────────────────────────────────────

def test_iter_sse_events_parses_data_lines_skips_noise():
    lines = [b'data: {"a": 1}', b"", b": keep-alive", b"data: not-json", 'data: {"b": 2}']
    assert list(live_turn.iter_sse_events(lines)) == [{"a": 1}, {"b": 2}]


# ── streaming text extraction ────────────────────────────────────────────────

def test_stream_text_chunk_concatenates_plain_text_parts():
    assert live_turn.stream_text_chunk(_event({"text": "hel"}, {"text": "lo"})) == "hello"


def test_stream_text_chunk_none_on_tool_events():
    e = _event({"functionCall": {"name": "orient", "args": {}}})
    assert live_turn.stream_text_chunk(e) is None


def test_stream_text_chunk_skips_thought_parts():
    assert live_turn.stream_text_chunk(_event({"text": "x", "thought": True})) is None


# ── event classification ─────────────────────────────────────────────────────

def test_classify_function_call_becomes_skill_call():
    [item] = live_turn.classify_event(
        _event({"functionCall": {"name": "orient", "args": {"query": "q"}}}))
    assert item == {"kind": "skill_call", "name": "orient", "args": {"query": "q"}}


def test_classify_function_response_becomes_skill_result():
    [item] = live_turn.classify_event(
        _event({"functionResponse": {"name": "search", "response": {"hits": []}}}))
    assert item == {"kind": "skill_result", "name": "search", "response": {"hits": []}}


def test_classify_final_text_kept_partial_text_omitted():
    assert live_turn.classify_event(_event({"text": "answer"})) == [
        {"kind": "text", "text": "answer"}]
    assert live_turn.classify_event(_event({"text": "ans"}, partial=True)) == []


def test_classify_grounding_summary_from_state_delta():
    e = _event(actions={"stateDelta": {"grounding_summary": {"coverage": "rich"}}})
    [item] = live_turn.classify_event(e)
    assert item["kind"] == "grounding"
    assert item["summary"] == {"coverage": "rich"}


def test_classify_error_message():
    [item] = live_turn.classify_event({"content": {}, "errorMessage": "boom"})
    assert item == {"kind": "error", "text": "boom"}


# ── result summaries ─────────────────────────────────────────────────────────

def test_summarize_record_finding_add():
    s = live_turn.summarize_result(
        "record_finding", {"status": "success", "op": "ADD", "finding_id": "f-1"})
    assert s == "op=ADD · finding f-1"


def test_summarize_error_result():
    s = live_turn.summarize_result("orient", {"status": "error", "error_message": "down"})
    assert s == "error: down"


# ── knowledge-graph change accumulation ──────────────────────────────────────

def test_apply_change_folds_tool_results_into_graph_diff():
    ch = live_turn.empty_changes()
    live_turn.apply_change(
        ch, "record_finding", {"status": "success", "op": "ADD", "finding_id": "f-1"})
    live_turn.apply_change(
        ch, "record_finding",
        {"status": "success", "op": "UPDATE", "finding_id": "f-2", "invalidated": ["f-0"]})
    live_turn.apply_change(ch, "ingest_documents", {"status": "success", "indexed": 5})
    live_turn.apply_change(ch, "update_person", {"status": "success"}, {"person": "Ana"})
    assert ch["added"] == ["f-1"]
    assert ch["updated"] == ["f-2"]
    assert ch["invalidated"] == ["f-0"]
    assert ch["ingested"] == 5
    assert ch["profiles"] == ["Ana"]


def test_apply_change_ignores_failed_results():
    ch = live_turn.empty_changes()
    live_turn.apply_change(ch, "record_finding", {"status": "error", "finding_id": "f-9"})
    assert ch == live_turn.empty_changes()


def test_changes_rows_empty_means_graph_unchanged():
    assert live_turn.changes_rows(live_turn.empty_changes()) == []


# ── card rendering ───────────────────────────────────────────────────────────

def test_card_borders_at_requested_width_no_ansi_by_default():
    lines = live_turn.card("TITLE", [("k", "v")], width=40)
    assert lines[0].startswith("╭─ TITLE ") and lines[0].endswith("╮")
    assert len(lines[0]) == 40
    assert lines[-1] == "╰" + "─" * 38 + "╯"
    assert all("\033[" not in line for line in lines)


def test_card_color_wraps_border_in_ansi():
    lines = live_turn.card("T", [("k", "v")], width=40, color=True)
    assert lines[0].startswith("\033[") and lines[0].endswith("\033[0m")


def test_grounding_card_shows_coverage_and_cold_start():
    lines = live_turn.render_grounding_card({"coverage": "gap"})
    assert "coverage: gap" in lines[0]
    assert any("cold start" in line for line in lines)


def test_result_line_marks_success_and_error():
    ok = live_turn.render_result_line("update_person", {"status": "success"})
    bad = live_turn.render_result_line("orient", {"status": "error", "error_message": "x"})
    assert "✓" in ok and "✗" in bad


def test_render_text_block_bullets_first_line_and_wraps_to_width():
    lines = live_turn.render_text_block("word " * 30, width=40)
    assert lines[0] == ""
    assert lines[1].startswith("⏺ ")
    assert all(len(line) <= 40 for line in lines)


def test_changes_card_dim_one_liner_when_unchanged():
    [line] = live_turn.render_changes_card(live_turn.empty_changes())
    assert "unchanged" in line
