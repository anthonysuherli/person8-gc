from person8.profiles import merge_profile


def test_merge_appends_open_thread_and_updates_summary():
    existing = {"person": "Mara Lindqvist", "role": "Product Lead",
                "summary": "Owns scope.", "open_threads": "Launch go/no-go"}
    merged = merge_profile(existing, new_summary="Provisional GO for Monday pending soak test.",
                           new_threads=["Press brief hold until 10am"])
    assert "Provisional GO" in merged["summary"]
    assert "Owns scope." in merged["summary"]            # history preserved
    assert "Press brief hold until 10am" in merged["open_threads"]
    assert "Launch go/no-go" in merged["open_threads"]   # prior thread preserved


def test_merge_creates_when_no_existing():
    merged = merge_profile(None, person="New Person", new_summary="First note.")
    assert merged["person"] == "New Person" and merged["summary"] == "First note."
