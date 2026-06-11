from person8.synopsis import build_synopsis


def test_build_synopsis_one_entry_per_person_plus_project():
    profiles = [
        {"person": "Mara Lindqvist", "role": "Product Lead", "summary": "Owns scope."},
        {"person": "Devin Osei", "role": "Engineering Lead", "summary": "Owns backend."},
    ]
    entries = build_synopsis(profiles, project="Project Atlas")
    topics = [e["topic"] for e in entries]
    assert "Project Atlas" in topics
    assert "Mara Lindqvist" in topics and "Devin Osei" in topics
    mara = next(e for e in entries if e["topic"] == "Mara Lindqvist")
    assert "Product Lead" in mara["gloss"]
