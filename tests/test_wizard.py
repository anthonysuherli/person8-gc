"""Pure-core tests for wizard.py: scan_dirs output shape and revision targeting."""
from __future__ import annotations

import os
import tempfile

from person8.wizard import ScanContext, scan_dirs, revision_prompt_targets


def test_scan_dirs_empty_returns_empty_context():
    with tempfile.TemporaryDirectory() as d:
        ctx = scan_dirs([d])
    assert isinstance(ctx, ScanContext)
    assert d in ctx.directories
    assert isinstance(ctx.file_summary, str)
    assert isinstance(ctx.git_repos, list)
    assert isinstance(ctx.readme_excerpts, list)


def test_scan_dirs_detects_readme():
    with tempfile.TemporaryDirectory() as d:
        readme = os.path.join(d, "README.md")
        with open(readme, "w") as f:
            f.write("# My Project\nThis is a test project.")
        ctx = scan_dirs([d])
    assert any("My Project" in r for r in ctx.readme_excerpts)


def test_scan_dirs_counts_files_by_extension():
    with tempfile.TemporaryDirectory() as d:
        for name in ["a.py", "b.py", "c.ts"]:
            open(os.path.join(d, name), "w").close()
        ctx = scan_dirs([d])
    assert ".py" in ctx.file_summary
    assert "2" in ctx.file_summary or "3" in ctx.file_summary  # at least the py count


def test_revision_prompt_targets_only_weak_grounds():
    from person8.toulmin import GroundScore
    weak = [
        GroundScore(name="ground", score=0.4, critique="evidence is thin", is_weak=True),
        GroundScore(name="warrant", score=0.5, critique="link is unclear", is_weak=True),
    ]
    prompt = revision_prompt_targets(weak)
    assert "ground" in prompt
    assert "evidence is thin" in prompt
    assert "warrant" in prompt
    assert "link is unclear" in prompt
    # stable ground names must not appear in the revision instruction
    assert "claim" not in prompt
    assert "backing" not in prompt


def test_scan_dirs_recency_signals():
    from datetime import datetime, timedelta, timezone

    now = datetime(2026, 6, 9, tzinfo=timezone.utc)
    with tempfile.TemporaryDirectory() as d:
        fresh = os.path.join(d, "fresh.py")
        stale = os.path.join(d, "stale.md")
        for path, age_days in ((fresh, 1), (stale, 60)):
            with open(path, "w") as f:
                f.write("x")
            ts = (now - timedelta(days=age_days)).timestamp()
            os.utime(path, (ts, ts))
        ctx = scan_dirs([d], now=now)
    # newest first
    assert [p for p, _ in ctx.recent_files] == ["fresh.py", "stale.md"]
    # activity windows: fresh within 7d; both within 90d
    assert ctx.activity["7d"] == 1
    assert ctx.activity["90d"] == 2
    # rendered for the LLM prompt
    assert "Recently modified" in ctx.as_text()
    assert "Activity:" in ctx.as_text()


def test_scan_dirs_repo_activity():
    from datetime import datetime, timezone

    now = datetime(2026, 6, 9, tzinfo=timezone.utc)
    with tempfile.TemporaryDirectory() as d:
        gitdir = os.path.join(d, ".git")
        os.makedirs(gitdir)
        index = os.path.join(gitdir, "index")
        with open(index, "w") as f:
            f.write("x")
        ts = datetime(2026, 6, 1, tzinfo=timezone.utc).timestamp()
        os.utime(index, (ts, ts))
        ctx = scan_dirs([d], now=now)
    assert ctx.git_repos == [d]
    assert ctx.repo_activity[d] == "2026-06-01"
