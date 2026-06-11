# person8 demo run — "my immigration copilot" (~3:00)

What you type and say, beat by beat. Recorded against the hosted ADK web UI:
<https://person8-831301563577.us-central1.run.app>

> **Every beat below was verified live on 2026-06-10** (driver:
> `scripts/live_turn.py`): onboarding → 5/5 docs ingested → cited status answer
> → enrichment researched the modernization rule online (3 findings learned,
> confirmed in Cloud Run logs) → compounding recap fused docs + learned rules.

**The story:** I hand the agent my resume, my H-1B documents, and my professional
profile. It interviews me, builds my immigration profile as a knowledge base,
then answers status questions **from my own documents** — and researches
**recent H-1B regulation online** when my documents aren't enough, writing what
it learns back so the KB compounds.

> **Privacy note:** the hosted container carries *sanitized sample* documents at
> `/app/demo_workspace/immigration` (fictional case numbers, real-shaped data).
> Never bake real immigration documents into a public image — for real use, run
> `adk web` locally against your actual folders.

---

## Pre-roll (off camera, ~2 min)

```bash
# 1. KB to true cold start (wipes + recreates the six engine indices)
set -a; source .env; set +a
.venv/bin/python scripts/reset_kb.py --yes

# 2. Enrichment must be ON for the regulation beat (set in .env, then deploy):
#    PERSON8_ENRICH_ENABLED=true
bash scripts/deploy.sh          # only needed if the flag changed

# 3. Fresh browser session on the hosted URL, screen-recorder ready.
```

Sanity check (optional): `python scripts/live_turn.py --session preflight "hi"`
should greet and ask for paths — that proves cold start.

---

## Beat 1 — Onboard: build my immigration profile (0:00 – 1:10)

**Say:** "This is person8 — a reasoning layer between an AI and my data. The
knowledge base is completely empty. I'm going to make it model *my immigration
situation*."

| # | You type | What happens on screen |
|---|---|---|
| 1 | `hi` | Greets you, asks for absolute paths to model |
| 2 | `/app/demo_workspace/immigration` | `scan_directories` runs; it sees resume, professional profile export, I-797, PERM draft, visa timeline — then asks a **multiple-choice question** about your focus, options derived from *your* files |
| 3 | Pick the option about **visa status / deadlines / staying compliant** (usually 1–2 turns of questions) | Saves answers with `remember_about_user` |
| 4 | When offered, pick **"go ahead and create the schema now"** (or just say `create the schema`) | Toulmin-gated wizard proposes a schema: Person · Employer · Petition · Deadline · Document, competency questions like "when does my status expire?" |
| 5 | `looks good, go ahead` | `commit_schema` then `ingest_documents` → **5 documents indexed** |

**Say:** "One minute in: it interviewed me, I approved a schema, and my
documents are indexed. That's my reasoning about my own case — modeled once."

## Beat 2 — Ask my own documents (1:10 – 1:55)

**Type:**

```
What's my current immigration status, and what deadlines should I be watching?
```

It answers **with citations to your ingested documents**: H-1B at Meridian valid
to **2027-10-27** (six-year max-out), PERM filing deadline **~2026-10** (365 days
before max-out for AC21), visa stamp — verify before travel, the open PERM
question for HR. The proposed next action is gated by `validate_action` — it
must cite real evidence or the agent refuses it.

**Say:** "Every claim cites a document I gave it two minutes ago — receipt
numbers, dates, the works. And the 'what should I do' at the end is *refused*
unless it can cite evidence."

## Beat 3 — Research what my documents can't answer (1:55 – 2:40)

**Type:**

```
My documents say to track the H-1B modernization rule. Research what changed
recently and how it affects my extension and max-out plan.
```

The agent sees the gap (your docs *mention* the rule but don't contain it),
calls **`enrich`** — decomposes the question into a dependency plan, learns
each piece online via **Gemini's Google-Search grounding**, and **writes the
findings back into the KB** through the consolidation gate.

**Say:** "It knew my documents weren't enough, went out, researched the current
rules in dependency order, and — this is the key part — *indexed what it
learned*. The KB just grew."

## Beat 4 — Compounding (2:40 – 3:00)

**Type:**

```
Quick recap — my situation plus anything new I should worry about?
```

Instant, rich-coverage answer fusing **your documents + the freshly learned
regulation findings**, all cited.

**Close:** "Documents in, reasoning out, and every answer makes the next one
better. Today I ask it questions; the same KB behind an API becomes a standing
H-1B news alert — that's the roadmap. Built on Google Cloud Agent Builder,
Gemini 3, and Elastic."

---

## Fallbacks

- **Beat 3 timing: the enrichment turn takes 3–5 minutes wall-clock** — each
  DAG node is a search-grounded research call. Record it with a jump cut
  ("a few minutes later"), or tighten it first with `PERSON8_ENRICH_MAX_NODES=2`
  in `.env` + redeploy. The answer it returns is worth the wait (deference
  policy, specialty-occupation, site visits, AC21 365-day PERM math against
  the user's own dates — all cited to learned findings).
- **Beat 3 declines or errors:** ask instead
  `Search online: what changed in the H-1B modernization final rule, and what does it mean for my extension?`
  — or cut to a pre-enriched take. Keep Beat 2; it never depends on the web.
- **Interview meanders:** after two answers, type `create the schema now`.
- **Between takes:** rerun the pre-roll reset; sessions are cheap — change the
  session/browser tab if state looks dirty.
- Demo anchor facts (from the sample docs): H-1B + I-94 valid to **2027-10-27**
  (also the six-year max-out date), PERM filing deadline **~2026-10** (365 days
  before max-out to qualify for AC21 one-year extensions), visa stamp validity —
  verify before international travel (consular stamping required if expired).
