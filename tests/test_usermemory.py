from person8.usermemory import remember, get_user_memory, render_user_memory


def test_remember_prefixes_key():
    state: dict[str, object] = {}
    remember(state, "role", "founder")
    assert state == {"user:role": "founder"}


def test_get_user_memory_strips_prefix_and_ignores_others():
    state = {"user:role": "founder", "user:focus": "launch", "temp:x": 1, "other": 2}
    assert get_user_memory(state) == {"role": "founder", "focus": "launch"}


def test_render_user_memory_empty_is_blank():
    assert render_user_memory({}) == ""


def test_render_user_memory_sorted_block():
    state = {"user:focus": "launch", "user:role": "founder"}
    out = render_user_memory(state)
    assert out == (
        "<user_memory>\n- focus: launch\n- role: founder\n</user_memory>"
    )


def test_get_user_memory_accepts_real_adk_state():
    # Regression: ADK's State is not a Mapping (no .items()) — it broke the
    # grounding callback on the first live Cloud Run turn (2026-06-09).
    from google.adk.sessions.state import State

    state = State({"user:role": "founder", "other": 1}, {})
    assert get_user_memory(state) == {"role": "founder"}
    assert "founder" in render_user_memory(state)
