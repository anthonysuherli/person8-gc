"""Local memory-eval runner: load → stratified sample → run arms (cached,
resumable) → score → print the anchored table. Self-contained — no external
eval/observability service. IO: Elastic + Gemini.

Usage: python -m person8.eval.run [--n 80] [--seed 7] [--arms 1,2,3]
                                   [--dataset path/to/stale.jsonl]
"""
from __future__ import annotations

import argparse
import json
import os

from person8.config import settings
from person8.eval.arms import parse_arms
from person8.eval.judge import judge_answer
from person8.eval.score import anchor_table
from person8.eval.stale import load_stale, stratified_sample
from person8.eval.task import answer_probe, ingest_scenario

_CACHE_PATH = ".eval_cache.json"


def cache_key(scenario_id: str, arm: str, dimension: str) -> str:
    return f"{scenario_id}|{arm}|{dimension}"


def _load_cache() -> dict:
    if os.path.exists(_CACHE_PATH):
        with open(_CACHE_PATH, encoding="utf-8") as fh:
            return json.load(fh)
    return {}


def _save_cache(cache: dict) -> None:
    with open(_CACHE_PATH, "w", encoding="utf-8") as fh:
        json.dump(cache, fh)


def run(dataset_path: str, *, n: int, seed: int, arms_spec: str) -> list[dict]:
    scenarios = stratified_sample(load_stale(dataset_path), n=n, seed=seed)
    arms = parse_arms(arms_spec)
    cache = _load_cache()
    records: list[dict] = []
    for arm in arms:
        index = f"person8-eval-{arm.key}"
        for sc in scenarios:
            keys = {p.dimension: cache_key(sc.scenario_id, arm.key, p.dimension)
                    for p in sc.probes}
            if not all(k in cache for k in keys.values()):  # ingest only if needed
                ingest_scenario(sc, arm, index=index)
            for probe in sc.probes:
                key = keys[probe.dimension]
                if key not in cache:
                    ans = answer_probe(sc, probe, index=index)
                    verdict = judge_answer(ans, sc, probe)
                    cache[key] = {"scenario_id": sc.scenario_id, "arm": arm.key,
                                  "dimension": probe.dimension, "label": verdict.label}
                    _save_cache(cache)
                records.append(cache[key])
    return records


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=settings.eval_n)
    ap.add_argument("--seed", type=int, default=settings.eval_seed)
    ap.add_argument("--arms", default=settings.eval_arms)
    ap.add_argument("--dataset", default=settings.eval_dataset_path)
    args = ap.parse_args()
    if not args.dataset:
        raise SystemExit("set --dataset or PERSON8_EVAL_DATASET_PATH (spec §8 R1)")
    records = run(args.dataset, n=args.n, seed=args.seed, arms_spec=args.arms)
    arm_names = {a.key: a.name for a in parse_arms(args.arms)}
    print(anchor_table(records, [a.key for a in parse_arms(args.arms)], arm_names))


if __name__ == "__main__":
    main()
