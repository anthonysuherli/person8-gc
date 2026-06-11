"""Smoke: ES connect + semantic_text index + RRF hybrid search.

Run: python scripts/smoke_elastic.py   (creates + deletes a throwaway index)
"""
from __future__ import annotations

import time

from elasticsearch import Elasticsearch

from person8.config import settings

IDX = "person8-smoke"


def main() -> None:
    es = Elasticsearch(settings.elasticsearch_url, api_key=settings.elasticsearch_api_key)
    print("ping:", es.info()["version"]["number"])

    if es.indices.exists(index=IDX):
        es.indices.delete(index=IDX)
    es.indices.create(
        index=IDX,
        mappings={
            "properties": {
                "body_semantic": {"type": "semantic_text"},
                "body": {"type": "text", "copy_to": "body_semantic"},
                "title": {"type": "text"},
            }
        },
    )
    es.index(index=IDX, id="1",
             document={"title": "Budget thread", "body": "We need to cut the Q3 cloud spend."})
    es.index(index=IDX, id="2",
             document={"title": "Launch thread", "body": "Ship date slipped to next sprint."})
    es.indices.refresh(index=IDX)
    time.sleep(2)  # ELSER default endpoint can cold-start

    resp = es.search(
        index=IDX,
        retriever={
            "rrf": {
                "retrievers": [
                    {"standard": {"query": {"match": {"body": "reduce spending"}}}},
                    {"standard": {"query": {"match": {"body_semantic": "reduce spending"}}}},
                ]
            }
        },
    )
    for h in resp["hits"]["hits"]:
        print(h["_id"], round(h["_score"], 4), h["_source"]["title"])
    es.indices.delete(index=IDX)
    print("OK")


if __name__ == "__main__":
    main()
