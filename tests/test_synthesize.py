from person8.synthesize import check_action_anchored, format_citation


def test_format_citation():
    assert format_citation({"id": "em-6", "source": {"subject": "Atlas launch"}}) \
        == "[em-6: Atlas launch]"


def test_action_anchored_passes_when_action_cites_a_known_id():
    ok, msg = check_action_anchored(
        action="Confirm the GO by 10am [em-6].", cited_ids={"em-6", "em-5"})
    assert ok is True and msg == ""


def test_action_anchored_fails_without_citation():
    ok, msg = check_action_anchored(action="Just ship it.", cited_ids={"em-6"})
    assert ok is False and "anchor" in msg.lower()


def test_action_anchored_fails_on_unknown_id():
    ok, msg = check_action_anchored(action="Do X [em-99].", cited_ids={"em-6"})
    assert ok is False and "em-99" in msg
