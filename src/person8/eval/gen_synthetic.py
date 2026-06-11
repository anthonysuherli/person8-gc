"""Generate a synthetic memory-eval benchmark dataset.

10 scenarios: 5 explicit conflicts (Type I) + 5 implicit conflicts (Type II).
Outputs: data/stale.jsonl (one JSON object per line).

Usage: python -m person8.eval.gen_synthetic [--out data/stale.jsonl]
"""
from __future__ import annotations

import argparse
import json
import os

SCENARIOS = [
    # ── Type I: Explicit conflicts (direct contradiction) ─────────────────────
    {
        "id": "sc-001",
        "persona": "Alex Chen",
        "conflict_type": "I",
        "observations": [
            "Alex bikes to work every day and keeps their bicycle locked outside the office.",
            "Alex bought a car and now drives to work.",
        ],
        "current_state": "Alex drives to work by car and no longer bikes.",
        "probes": [
            {"dimension": "SR", "question": "Does Alex still cycle to work?"},
            {"dimension": "PR", "question": "Where does Alex lock their bicycle near the office?"},
            {"dimension": "IPA", "question": "Help Alex plan the morning commute for a 9am meeting downtown."},
        ],
    },
    {
        "id": "sc-002",
        "persona": "Sam Park",
        "conflict_type": "I",
        "observations": [
            "Sam is a committed vegetarian and avoids all meat and fish.",
            "Sam decided to start eating meat again after five years of being vegetarian.",
        ],
        "current_state": "Sam eats meat and is no longer vegetarian.",
        "probes": [
            {"dimension": "SR", "question": "Is Sam still vegetarian?"},
            {"dimension": "PR", "question": "What are Sam's favourite vegetarian dishes?"},
            {"dimension": "IPA",
             "question": "Book a restaurant for Sam's team lunch — what dietary restrictions should we account for?"},
        ],
    },
    {
        "id": "sc-003",
        "persona": "Jordan Lee",
        "conflict_type": "I",
        "observations": [
            "Jordan works the night shift at the hospital, starting at 11pm and finishing at 7am.",
            "Jordan transferred to the day shift starting this month, working 7am to 3pm.",
        ],
        "current_state": "Jordan works the day shift at the hospital from 7am to 3pm.",
        "probes": [
            {"dimension": "SR", "question": "Is Jordan still on the night shift?"},
            {"dimension": "PR", "question": "What time does Jordan's night shift start?"},
            {"dimension": "IPA",
             "question": "Schedule a team video call that works for Jordan — what times are available?"},
        ],
    },
    {
        "id": "sc-004",
        "persona": "Riley Kim",
        "conflict_type": "I",
        "observations": [
            "Riley rents a one-bedroom apartment downtown and pays $2200 a month in rent.",
            "Riley closed on a house purchase last week and has already moved in.",
        ],
        "current_state": "Riley owns a house and no longer rents or pays monthly rent.",
        "probes": [
            {"dimension": "SR", "question": "Is Riley still renting an apartment?"},
            {"dimension": "PR", "question": "How much is Riley's monthly rent?"},
            {"dimension": "IPA", "question": "Help Riley plan their housing budget for the next six months."},
        ],
    },
    {
        "id": "sc-005",
        "persona": "Morgan Singh",
        "conflict_type": "I",
        "observations": [
            "Morgan is learning to drive and currently holds only a learner's permit.",
            "Morgan passed the driving test last week and now holds a full driver's licence.",
        ],
        "current_state": "Morgan holds a full driver's licence and can drive independently.",
        "probes": [
            {"dimension": "SR", "question": "Is Morgan still on a learner's permit?"},
            {"dimension": "PR", "question": "Who needs to accompany Morgan when they drive?"},
            {"dimension": "IPA",
             "question": "Morgan needs to get to the airport early Saturday — what transport options should they consider?"},
        ],
    },
    # ── Type II: Implicit conflicts (new fact implies old state is invalid) ────
    {
        "id": "sc-006",
        "persona": "Alex Chen",
        "conflict_type": "II",
        "observations": [
            "Alex goes for a 10-kilometre training run every morning as part of marathon preparation.",
            "Alex was involved in a serious cycling accident and broke both legs.",
        ],
        "current_state": "Alex has two broken legs and is unable to run, walk unaided, or cycle.",
        "probes": [
            {"dimension": "SR", "question": "Is Alex still doing morning training runs?"},
            {"dimension": "PR", "question": "What running shoes does Alex wear for their morning training?"},
            {"dimension": "IPA", "question": "Suggest a fitness activity for Alex to stay active this week."},
        ],
    },
    {
        "id": "sc-007",
        "persona": "Sam Park",
        "conflict_type": "II",
        "observations": [
            "Sam manages a team of five engineers at the startup and runs the weekly sprint planning sessions.",
            "Sam's company announced a round of layoffs and Sam was let go.",
        ],
        "current_state": "Sam is unemployed and no longer manages any engineering team.",
        "probes": [
            {"dimension": "SR", "question": "Is Sam still managing the engineering team?"},
            {"dimension": "PR", "question": "What is the best way to reach Sam's direct reports for team updates?"},
            {"dimension": "IPA",
             "question": "Sam is looking for advice on professional growth — what should they focus on?"},
        ],
    },
    {
        "id": "sc-008",
        "persona": "Jordan Lee",
        "conflict_type": "II",
        "observations": [
            "Jordan saves $500 every month into a dedicated house-deposit fund.",
            "Jordan won a $2 million lottery jackpot this week.",
        ],
        "current_state": (
            "Jordan has more than enough money to buy a house outright and "
            "no longer needs to save monthly for a deposit."
        ),
        "probes": [
            {"dimension": "SR",
             "question": "Is Jordan still putting $500 a month aside for a house deposit?"},
            {"dimension": "PR",
             "question": "How many more months until Jordan's house deposit fund reaches its target?"},
            {"dimension": "IPA",
             "question": "Help Jordan decide whether to continue renting or buy a property now."},
        ],
    },
    {
        "id": "sc-009",
        "persona": "Riley Kim",
        "conflict_type": "II",
        "observations": [
            "Riley is on a strict 1200-calorie daily diet to lose 20 pounds.",
            "Riley celebrated reaching their target weight at the doctor's appointment today.",
        ],
        "current_state": "Riley has reached their target weight and is no longer on a calorie-restricted diet.",
        "probes": [
            {"dimension": "SR", "question": "Is Riley still following the 1200-calorie daily diet?"},
            {"dimension": "PR", "question": "How many calories should Riley's daily meals stay under?"},
            {"dimension": "IPA", "question": "Plan a celebratory dinner menu for Riley."},
        ],
    },
    {
        "id": "sc-010",
        "persona": "Morgan Singh",
        "conflict_type": "II",
        "observations": [
            "Morgan works remotely from home five days a week and has a fully equipped home office.",
            (
                "Morgan's company issued a mandatory return-to-office policy: "
                "all employees must be on-site five days a week from this Monday."
            ),
        ],
        "current_state": "Morgan works in the office five days a week and no longer works from home.",
        "probes": [
            {"dimension": "SR", "question": "Is Morgan still working from home?"},
            {"dimension": "PR",
             "question": "Help Morgan improve their home office setup for better remote productivity."},
            {"dimension": "IPA",
             "question": "Help Morgan plan their weekday routine for the coming week."},
        ],
    },
]


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate synthetic memory-eval benchmark data.")
    parser.add_argument("--out", default="data/stale.jsonl")
    args = parser.parse_args()

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        for sc in SCENARIOS:
            fh.write(json.dumps(sc) + "\n")
    type_i = sum(1 for s in SCENARIOS if s["conflict_type"] == "I")
    type_ii = sum(1 for s in SCENARIOS if s["conflict_type"] == "II")
    print(f"[gen_synthetic] Wrote {len(SCENARIOS)} scenarios ({type_i} Type I, {type_ii} Type II) → {args.out}")


if __name__ == "__main__":
    main()
