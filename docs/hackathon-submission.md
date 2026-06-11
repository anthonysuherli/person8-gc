# Hackathon submission draft — person8

Fill-in for the submission form. Track: **Elastic**.

## Elevator (one-liner)

person8 is a context reasoning layer between an AI and your data: it interviews
you once, models how you think about your work as a knowledge schema, and then
runs grounded, citable, compounding investigations over your own material.

## Inspiration

Every chat session starts from zero. The context you painstakingly gave an AI —
what you're working on, who's who, what was decided — evaporates between runs.
We wanted the opposite: an agent whose substrate is an **evolving knowledge
base it builds, grows, and reasons from**, where every investigation leaves the
next one better-grounded.

## What it does

A multi-step mission, not a chat reply:

1. **Onboards cold** — interviews you with evidence-derived multiple-choice
   questions (one per turn), scans your directories weighted by recency and
   activity, proposes a knowledge schema (Toulmin-argument-gated, you approve),
   then ingests your documents.
2. **Investigates** — plan → search Elastic (emails + your ingested docs as one
   hybrid-search surface) → extract findings → write them back through a
   consolidation layer (dedup gate, ADD/UPDATE/DELETE/NOOP proposer,
   bi-temporal invalidation — no blind appends).
3. **Synthesizes with receipts** — a cited answer plus a next action that is
   *refused* unless it cites real evidence (`validate_action`).
4. **Compounds** — findings ground the next turn automatically via an
   always-on `before_model_callback` preamble with an honest coverage verdict
   (rich / sparse / gap).

## How we built it

- **Google Cloud Agent Builder + ADK** — `root_agent` served by `adk web` on
  **Cloud Run** (the hosted URL is the product surface).
- **Gemini 3** (`gemini-3.1-pro-preview`) — the reasoning engine for the agent
  loop, the schema wizard's proposer + independent Toulmin evaluator, and the
  consolidation proposer/critic.
- **Elastic Agent Builder MCP** — the read-only evidence surface; a direct
  Elasticsearch client handles writes (6 indices, hybrid RRF: BM25 +
  `semantic_text`).
- 178 unit tests over the pure cores; every layer degrades gracefully (no
  model → deterministic dedup; no Elastic → the turn proceeds ungrounded).

## Challenges

- **Write discipline**: a KB that only appends rots. The consolidation layer
  (importance gate → 4-op LLM proposer → proposer-critic on destructive ops →
  bi-temporal invalidation) keeps the KB consistent without losing history.
- **Honesty**: the coverage verdict + action-anchoring guardrail force the
  agent to say "I don't have enough evidence" instead of hallucinating.
- **Cold start**: modeling a user's mental map from nothing — solved with the
  recency-weighted scan + multiple-choice interview + Toulmin-gated schema.

## Accomplishments

- The first **live turn** against the deployed service surfaced a real ADK
  State API bug — caught, fixed, regression-tested same day.
- Knowledge demonstrably compounds on camera: the same question goes
  sparse → rich across two turns.

## What's next

- REST/MCP API so any client (not just the web UI) consumes the modeled
  context as a portable `<preamble>`.
- The consolidation eval (3-arm ablation on the memory benchmark).

## Form checklist

- [ ] Hosted URL: https://person8-831301563577.us-central1.run.app
- [ ] Public repo with MIT LICENSE visible
- [ ] ~3-min video: per docs/demo-script.md
- [ ] Track: Elastic
