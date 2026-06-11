"""Reset the person8 KB to a true cold start (the demo's pre-roll).

Deletes the six engine indices (emails, documents, profiles, synopsis,
findings, schemas) and recreates them empty. Eval indices are untouched.

Usage:  python scripts/reset_kb.py --yes
"""
from __future__ import annotations

import sys

from person8.config import settings
from person8.elastic import client, ensure_indices


def main() -> None:
    if "--yes" not in sys.argv:
        print("This wipes ALL person8 engine indices. Re-run with --yes to confirm.")
        sys.exit(1)
    es = client()
    indices = [settings.emails_index, settings.documents_index,
               settings.profiles_index, settings.synopsis_index,
               settings.findings_index, settings.schema_index]
    for idx in indices:
        es.indices.delete(index=idx, ignore_unavailable=True)
        print(f"deleted {idx}")
    ensure_indices()
    for idx in indices:
        print(f"recreated {idx} -> {es.count(index=idx)['count']} docs")


if __name__ == "__main__":
    main()
