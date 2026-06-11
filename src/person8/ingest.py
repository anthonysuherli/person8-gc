"""Document ingestion: recency-bounded sweep -> extract text -> index.

Closes the onboarding loop: after the schema is committed, the agent sweeps the
approved directories and indexes their content into the documents index, where
grounding (emails,documents multi-index search) picks it up.

Pure cores (select_files, extract_text, build_doc) are IO-free beyond plain FS
reads and unit-tested. `ingest_paths` is the IO orchestrator (Elasticsearch).
Office/PDF extraction degrades gracefully: if python-docx / openpyxl / pypdf
are not installed, those files are skipped and counted, never fatal.
"""
from __future__ import annotations

import hashlib
import os
from datetime import datetime, timezone

from person8.config import settings

# read directly as text (code + prose); size-capped at ingest_max_bytes
TEXT_EXTS = {
    ".md", ".txt", ".rst", ".csv", ".json", ".yaml", ".yml", ".toml", ".ini",
    ".py", ".js", ".ts", ".tsx", ".jsx", ".java", ".go", ".rs", ".rb",
    ".c", ".cc", ".cpp", ".h", ".hpp", ".sh", ".sql", ".html", ".css",
}
OFFICE_EXTS = {".docx", ".xlsx", ".pdf"}
SUPPORTED_EXTS = TEXT_EXTS | OFFICE_EXTS

_SKIP_DIRS = {"node_modules", "__pycache__", "venv", "dist", "build", "target"}


def select_files(directories: list[str], *, max_files: int | None = None,
                 max_depth: int = 5) -> list[tuple[str, float]]:
    """Recency-bounded sweep (spec D4): walk the directories, keep supported
    files, return (absolute path, mtime) newest first, capped at max_files.
    The cap is the importance prior — most recently touched work wins."""
    cap = max_files if max_files is not None else settings.ingest_max_files
    found: list[tuple[str, float]] = []
    for base in directories:
        if not os.path.isdir(base):
            continue
        for root, dirs, files in os.walk(base):
            depth = root.replace(base, "").count(os.sep)
            if depth >= max_depth:
                dirs.clear()
                continue
            dirs[:] = [d for d in dirs if not d.startswith(".") and d not in _SKIP_DIRS]
            for fname in files:
                _, ext = os.path.splitext(fname)
                if ext.lower() not in SUPPORTED_EXTS:
                    continue
                full = os.path.join(root, fname)
                try:
                    found.append((full, os.path.getmtime(full)))
                except OSError:
                    continue
    found.sort(key=lambda t: t[1], reverse=True)
    return found[:cap]


def _extract_docx(path: str) -> str | None:
    try:
        import docx  # type: ignore[import-not-found]
    except ImportError:
        return None
    doc = docx.Document(path)
    return "\n".join(p.text for p in doc.paragraphs if p.text.strip())


def _extract_xlsx(path: str) -> str | None:
    try:
        import openpyxl  # type: ignore[import-not-found]
    except ImportError:
        return None
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    lines: list[str] = []
    for ws in wb.worksheets:
        lines.append(f"# sheet: {ws.title}")
        for row in ws.iter_rows(values_only=True):
            cells = [str(c) for c in row if c is not None]
            if cells:
                lines.append(", ".join(cells))
            if len(lines) > 500:  # spreadsheet rows explode fast; cap early
                break
    wb.close()
    return "\n".join(lines)


def _extract_pdf(path: str) -> str | None:
    try:
        import pypdf  # type: ignore[import-not-found]
    except ImportError:
        return None
    reader = pypdf.PdfReader(path)
    return "\n".join((page.extract_text() or "") for page in reader.pages[:30])


def extract_text(path: str, *, max_bytes: int | None = None) -> str | None:
    """Extract plain text from a file by extension. None = unsupported here
    (missing optional lib) or unreadable — callers count it as skipped."""
    cap = max_bytes if max_bytes is not None else settings.ingest_max_bytes
    _, ext = os.path.splitext(path)
    ext = ext.lower()
    try:
        if ext in TEXT_EXTS:
            with open(path, encoding="utf-8", errors="ignore") as f:
                return f.read(cap)
        if ext == ".docx":
            text = _extract_docx(path)
        elif ext == ".xlsx":
            text = _extract_xlsx(path)
        elif ext == ".pdf":
            text = _extract_pdf(path)
        else:
            return None
        return text[:cap] if text else None
    except Exception:
        return None


def doc_id_for(path: str) -> str:
    """Stable id from the absolute path: re-ingest updates, never duplicates."""
    return hashlib.sha1(os.path.abspath(path).encode("utf-8")).hexdigest()[:16]


def build_doc(path: str, text: str, mtime: float, base_dir: str) -> dict:
    """Documents-index doc, searchable with the same retriever as emails
    (subject/body). `date` seeds from mtime — recency is the validity prior."""
    rel = os.path.relpath(path, base_dir) if base_dir else path
    return {
        "subject": os.path.basename(path),
        "body": text,
        "path": rel,
        "directory": os.path.basename(base_dir.rstrip(os.sep)) or base_dir,
        "date": datetime.fromtimestamp(mtime, tz=timezone.utc).isoformat(),
    }


def ingest_paths(directories: list[str]) -> dict:
    """IO: sweep -> extract -> index into the documents index. Idempotent
    (stable ids). Returns counts the agent reports back to the user."""
    from person8.elastic import ensure_indices, index_doc

    ensure_indices()
    selected = select_files(directories)
    indexed = 0
    skipped = 0
    for path, mtime in selected:
        text = extract_text(path)
        if not text or not text.strip():
            skipped += 1
            continue
        apath = os.path.abspath(path)
        base = next((d for d in directories
                     if apath.startswith(os.path.abspath(d).rstrip(os.sep) + os.sep)), "")
        index_doc(settings.documents_index, doc_id_for(path), build_doc(path, text, mtime, base))
        indexed += 1
    return {"selected": len(selected), "indexed": indexed, "skipped": skipped,
            "index": settings.documents_index}
