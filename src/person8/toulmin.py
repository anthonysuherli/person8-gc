"""Toulmin-method argument evaluation for schema proposals.

Pure cores (ToulminArg, GroundScore, EvaluatorVerdict, make_verdict) are
IO-free and unit-tested. LLM IO functions (toulmin_argue_llm,
evaluate_argument_llm) live below and degrade to None on any failure.

  propose_schema -> toulmin_argue -> evaluate_argument -> make_verdict
                                ^-- revise_schema if not passes --^
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass

from person8.config import settings
from person8.llm import gemini

_log = logging.getLogger(__name__)

GROUND_NAMES = ("claim", "ground", "warrant", "backing", "qualifier", "rebuttal")


# ── pure cores ───────────────────────────────────────────────────────────────


@dataclass
class ToulminArg:
    claim: str
    ground: str
    warrant: str
    backing: str
    qualifier: str
    rebuttal: str


@dataclass
class GroundScore:
    name: str
    score: float
    critique: str
    is_weak: bool


@dataclass
class EvaluatorVerdict:
    overall_confidence: float
    ground_scores: list[GroundScore]
    weak_grounds: list[GroundScore]
    passes: bool


def make_verdict(ground_scores: list[GroundScore], *, threshold: float) -> EvaluatorVerdict:
    """Pure: aggregate per-ground scores into an EvaluatorVerdict."""
    overall = sum(gs.score for gs in ground_scores) / len(ground_scores) if ground_scores else 0.0
    weak = [gs for gs in ground_scores if gs.is_weak]
    return EvaluatorVerdict(
        overall_confidence=overall,
        ground_scores=ground_scores,
        weak_grounds=weak,
        passes=overall >= threshold,
    )


# ── LLM IO (degrade to None on any failure) ──────────────────────────────────


def toulmin_argue_llm(schema_doc: dict, scan_summary: str,
                      *, model: str | None = None) -> ToulminArg | None:
    """Ask the model to justify the proposed schema in 6 Toulmin grounds.
    Returns None on any failure; caller skips the Toulmin loop."""
    try:

        prompt = (
            "You are justifying a proposed knowledge-base schema using Toulmin's method. "
            "Produce a single cohesive argument for why this schema correctly models "
            "the user's work context.\n\n"
            f"SCHEMA: {json.dumps(schema_doc)}\n"
            f"SCAN CONTEXT: {scan_summary[:1000]}\n\n"
            "Reply with JSON only (no markdown):\n"
            '{"claim":"...","ground":"...","warrant":"...","backing":"...","qualifier":"...","rebuttal":"..."}'
        )
        resp = gemini().models.generate_content(
            model=model or settings.model,
            contents=prompt,
            config={"response_mime_type": "application/json"},
        )
        if not resp.text:
            return None
        data = json.loads(resp.text)
        return ToulminArg(**{k: str(data.get(k, "")) for k in GROUND_NAMES})
    except Exception:
        _log.exception("LLM call failed")
        return None


def evaluate_argument_llm(schema_doc: dict, arg: ToulminArg, scan_summary: str,
                           *, threshold: float, model: str | None = None) -> EvaluatorVerdict | None:
    """Independent evaluator: score each of the 6 Toulmin grounds.
    Separate genai.Client() call — no shared context with the proposer.
    Returns None on any failure; caller treats as all-weak verdict."""
    try:

        arg_dict = {k: getattr(arg, k) for k in GROUND_NAMES}
        prompt = (
            "You are an independent evaluator of a Toulmin argument for a knowledge-base schema. "
            "Score each of the 6 grounds 0.0–1.0 and explain what is weak (if anything).\n\n"
            f"SCHEMA: {json.dumps(schema_doc)}\n"
            f"ARGUMENT: {json.dumps(arg_dict)}\n"
            f"SCAN CONTEXT: {scan_summary[:1000]}\n\n"
            "Reply with JSON only:\n"
            '{"scores": [{"name": "claim", "score": 0.0, "critique": "..."}, '
            '{"name": "ground", "score": 0.0, "critique": "..."}, '
            '{"name": "warrant", "score": 0.0, "critique": "..."}, '
            '{"name": "backing", "score": 0.0, "critique": "..."}, '
            '{"name": "qualifier", "score": 0.0, "critique": "..."}, '
            '{"name": "rebuttal", "score": 0.0, "critique": "..."}]}'
        )
        resp = gemini().models.generate_content(
            model=model or settings.model,
            contents=prompt,
            config={"response_mime_type": "application/json"},
        )
        if not resp.text:
            return None
        data = json.loads(resp.text)
        ground_scores = [
            GroundScore(
                name=str(item["name"]),
                score=float(item.get("score", 0.0)),
                critique=str(item.get("critique", "")),
                is_weak=float(item.get("score", 0.0)) < threshold,
            )
            for item in data.get("scores", [])
            if item.get("name") in GROUND_NAMES
        ]
        if not ground_scores:
            return None
        return make_verdict(ground_scores, threshold=threshold)
    except Exception:
        _log.exception("LLM call failed")
        return None
