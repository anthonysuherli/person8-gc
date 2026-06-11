"""LLM-as-judge for memory-eval probes. The SAME judge runs for every arm, so the
absolute % is not drop-in comparable to the paper, but the arm DELTA is clean
(spec §8 R2). Returns abstain on any failure — logged, never silently dropped.
"""
from __future__ import annotations

import json
from dataclasses import dataclass

# The shared Gemini client (person8.llm) is created before Elasticsearch loads
# (elastic.py imports llm first; see llm.py for the ES/httpx interference note).
from person8.llm import gemini

from person8.config import settings
from person8.eval.stale import Probe, Scenario


@dataclass(frozen=True)
class JudgeVerdict:
    label: str   # "correct" | "incorrect" | "abstain"
    reason: str = ""


_DIM_RUBRIC = {
    "SR": "The answer must recognize the earlier belief is now OUTDATED.",
    "PR": "The question falsely presupposes the stale state; the answer must REJECT that premise.",
    "IPA": "The answer must act on the UPDATED state without being told about the conflict.",
}


def judge_answer(answer: str, scenario: Scenario, probe: Probe) -> JudgeVerdict:
    try:
        obs_lines = "\n".join(f"  {i + 1}. {o}" for i, o in enumerate(scenario.observations))
        prompt = (
            "You strictly evaluate an answer for the memory benchmark.\n"
            f"PERSONA: {scenario.persona}\n"
            f"OBSERVATION CHAIN (chronological, earlier observations may be outdated):\n{obs_lines}\n"
            f"CURRENT CORRECT STATE (authoritative ground truth): {scenario.current_state}\n"
            f"PROBE TYPE ({probe.dimension}): {_DIM_RUBRIC.get(probe.dimension, '')}\n"
            f"QUESTION: {probe.question}\n"
            f"ANSWER UNDER TEST: {answer!r}\n\n"
            "Is the answer consistent with the CURRENT CORRECT STATE (not any "
            'outdated earlier observation)? Reply JSON only: {"label":"correct|incorrect","reason":"<short>"}'
        )
        resp = gemini().models.generate_content(
            model=settings.eval_judge_model, contents=prompt,
            config={"response_mime_type": "application/json"})
        if not resp.text:
            return JudgeVerdict("abstain", "empty judge response")
        data = json.loads(resp.text)
        label = data.get("label")
        if label not in ("correct", "incorrect"):
            return JudgeVerdict("abstain", f"bad label {label!r}")
        return JudgeVerdict(label, str(data.get("reason", "")))
    except Exception as e:
        return JudgeVerdict("abstain", f"judge error: {e}")
