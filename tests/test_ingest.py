"""Pure-core tests for ingest.py: file selection, extraction, doc building."""
from __future__ import annotations

import os
import tempfile

from person8.ingest import (build_doc, doc_id_for, extract_text, select_files)


def _touch(path: str, mtime: float, content: str = "x") -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(content)
    os.utime(path, (mtime, mtime))


def test_select_files_filters_orders_and_caps():
    with tempfile.TemporaryDirectory() as d:
        _touch(os.path.join(d, "old.md"), 1_000)
        _touch(os.path.join(d, "new.py"), 3_000)
        _touch(os.path.join(d, "mid.txt"), 2_000)
        _touch(os.path.join(d, "skip.bin"), 4_000)  # unsupported ext
        files = select_files([d], max_files=10)
        paths = [os.path.basename(p) for p, _ in files]
        assert paths == ["new.py", "mid.txt", "old.md"]  # newest first, .bin dropped
        capped = select_files([d], max_files=2)
        assert [os.path.basename(p) for p, _ in capped] == ["new.py", "mid.txt"]


def test_select_files_skips_noise_dirs():
    with tempfile.TemporaryDirectory() as d:
        _touch(os.path.join(d, "node_modules", "dep.js"), 5_000)
        _touch(os.path.join(d, ".hidden", "h.md"), 5_000)
        _touch(os.path.join(d, "src", "main.py"), 1_000)
        files = select_files([d], max_files=10)
        assert [os.path.basename(p) for p, _ in files] == ["main.py"]


def test_extract_text_reads_and_caps_text_files():
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "notes.md")
        _touch(p, 1_000, content="hello " * 100)
        assert "hello" in (extract_text(p) or "")
        assert len(extract_text(p, max_bytes=10) or "") == 10


def test_extract_text_unsupported_returns_none():
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "blob.bin")
        _touch(p, 1_000)
        assert extract_text(p) is None


def test_doc_id_stable_per_path():
    assert doc_id_for("/a/b.md") == doc_id_for("/a/b.md")
    assert doc_id_for("/a/b.md") != doc_id_for("/a/c.md")


def test_build_doc_shape():
    doc = build_doc("/base/src/notes.md", "content here", 1_700_000_000, "/base")
    assert doc["subject"] == "notes.md"
    assert doc["body"] == "content here"
    assert doc["path"] == os.path.join("src", "notes.md")
    assert doc["directory"] == "base"
    assert doc["date"].startswith("20")  # ISO timestamp seeded from mtime


def test_ingest_paths_counts(monkeypatch):
    indexed: list[tuple[str, str, dict]] = []
    import person8.ingest as ingest_mod
    monkeypatch.setattr("person8.elastic.ensure_indices", lambda: None)
    monkeypatch.setattr("person8.elastic.index_doc",
                        lambda index, doc_id, doc: indexed.append((index, doc_id, doc)))
    with tempfile.TemporaryDirectory() as d:
        _touch(os.path.join(d, "a.md"), 2_000, content="alpha")
        _touch(os.path.join(d, "b.py"), 1_000, content="beta")
        _touch(os.path.join(d, "empty.txt"), 3_000, content="   ")
        result = ingest_mod.ingest_paths([d])
    assert result["selected"] == 3
    assert result["indexed"] == 2  # blank-only file skipped
    assert result["skipped"] == 1
    assert {doc["subject"] for _, _, doc in indexed} == {"a.md", "b.py"}
    # idempotency: stable ids derived from path
    assert all(doc_id for _, doc_id, _ in indexed)
