from person8 import consolidate as C
from person8.consolidate import Proposal, merge_candidates


def _hit(hid, content):
    return {"id": hid, "score": 1.0, "source": {"content": content}, "index": "x"}


def test_merge_candidates_dedupes_and_caps():
    hybrid = [_hit("a", "x"), _hit("b", "y")]
    entity = [_hit("b", "y"), _hit("c", "z")]   # 'b' overlaps
    merged = merge_candidates(hybrid, entity, cap=10)
    assert [h["id"] for h in merged] == ["a", "b", "c"]
    assert len(merge_candidates(hybrid, entity, cap=2)) == 2


def test_consolidate_entity_scan_feeds_proposer(monkeypatch):
    # hybrid retrieval finds nothing similar (implicit conflict); entity scan
    # surfaces the same-person earlier finding. The proposer must SEE it.
    monkeypatch.setattr(C, "hybrid_search", lambda *a, **k: [])
    monkeypatch.setattr(C, "entity_scan_hits",
                        lambda *a, **k: [_hit("old", "bikes to work")])
    monkeypatch.setattr(C, "index_doc", lambda *a, **k: None)
    seen = {}

    def fake_propose(candidate, similar):
        seen["similar"] = similar
        return Proposal(op="ADD")

    C.consolidate("t", "broke my leg", "alex", ["src"],
                  propose=fake_propose, entity_scan=True, index="eval-idx")
    assert [h["id"] for h in seen["similar"]] == ["old"]  # entity hit reached proposer


def test_consolidate_entity_scan_off_by_default(monkeypatch):
    monkeypatch.setattr(C, "hybrid_search", lambda *a, **k: [])
    called = {"entity": False}

    def boom(*a, **k):
        called["entity"] = True
        return []

    monkeypatch.setattr(C, "entity_scan_hits", boom)
    monkeypatch.setattr(C, "index_doc", lambda *a, **k: None)
    C.consolidate("t", "c", "alex", ["src"], propose=lambda *a: Proposal(op="ADD"),
                  entity_scan=False, index="eval-idx")
    assert called["entity"] is False  # not scanned when the lever is off
