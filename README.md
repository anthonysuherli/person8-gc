# person8

An entry for the **Google Cloud Rapid Agent Hackathon** — building agents for
real-world challenges on **Google Cloud** with **Elastic** as the partner track.

> Memory products port your facts. **person8 ports your reasoning** — even reasoning
> the agent built on the fly by bridging two graphs it had never seen.

---

## The demo (4 turns)

Persona: an Indonesian national on a US work visa. Intent: build a skyscraper in London.

Two prebuilt reasoning graphs live in the cloud registry before the demo starts:

```
gs://person8-hackathon-graphs/indonesia-outbound.json  (~7 KB)
gs://person8-hackathon-graphs/uk-construction.json     (~7 KB)
```

The agent runs locally on the **Google Antigravity SDK** (`python -m person8`):

```
> Hi person8 — quick intro of what you do?

> I'm an Indonesian national on a US work visa, and I want to build a skyscraper
  in London. Create a mission graph for this intent, import both jurisdiction
  graphs from the cloud — indonesia-outbound and uk-construction — then bridge
  them onto the mission graph.

> Given my visa, my Indonesian citizenship, and the UK rules, what is the FIRST
  concrete blocker I need to clear, and which rules say so?

> Export the skyscraper mission graph — show me the kb name and how many
  findings it now carries.
```

Turn 2 creates a fresh mission graph, pulls both cloud graphs, and has **Gemini**
write the cross-jurisdiction bridges in. Turns 3–4 are grounded on three
`<reasoning_spine>` blocks simultaneously. The exported graph is the portable
artifact: any person8 instance can import and continue it.

---

## What it is

person8 is a **reasoning-state layer** — the layer between an AI agent and its
data that models your reasoning once and makes it **reproducible and portable**
across runs, sessions, and clients.

The core primitive is the **reasoning graph**: a cloud-hosted KB of findings,
profiles, and schema the agent builds by investigation. Graphs are:

- **Cloud-portable** — stored as JSON in **Google Cloud Storage**, loadable by any instance
- **Bridgeable** — **Gemini** writes cross-graph edges so separate graphs merge into
  a unified reasoning surface
- **Compounding** — findings written in turn N ground turn N+1; the sparse → rich
  arc happens automatically

The hosted entry point (**Google ADK** web UI on **Cloud Run**) is still live for the full
onboarding arc; the Antigravity REPL is the demo driver.

---

## Stack

| Requirement | What we use |
|---|---|
| Google Cloud Agent Builder | **Google ADK** `root_agent` on Gemini Enterprise Agent Platform (**Cloud Run**) |
| Antigravity SDK | `LocalAgentConfig` — the local demo REPL (`python -m person8`) |
| Gemini 3 | `gemini-3.1-pro-preview` |
| Partner MCP server | **Elastic Agent Builder MCP** — read-only evidence surface |
| Partner track | **Elastic** |

---

## System architecture

Two entry points, one engine:

```
  ┌───────────────────────────┐   ┌──────────────────────────────────┐
  │  Antigravity REPL         │   │  ADK web UI · Cloud Run          │
  │  python -m person8        │   │  adk web / live URL              │
  │  LocalAgentConfig         │   │  before_model_callback (auto)    │
  └────────────┬──────────────┘   └──────────────┬───────────────────┘
               │ orient() first                  │ preamble injected
               │ each turn (instruction-driven)  │ every turn (callback)
               └──────────────┬──────────────────┘
                              │
          ┌───────────────────▼──────────────────────┐
          │  person8 engine  ·  Gemini 3              │
          │  grounding · consolidate · enrich        │
          └──────┬─────────────────────┬─────────────┘
                 │ read evidence       │ plan/extract/gate
                 │                     │
     ┌───────────▼──────────┐  ┌───────▼─────────────────────────────┐
     │ Agent Builder MCP    │  │ Custom FunctionTools (11)           │
     │ search / get_doc     │  │ orient · record_finding · enrich ·  │
     │ (READ-ONLY)          │  │ update_person · validate · export · │
     └───────────┬──────────┘  │ graph_registry · bridge · study ·  │
                 │             │ initialize · commit_schema · ingest │
                 │             └───────┬─────────────────────────────┘
                 │                     │ hybrid_search · index_doc (write)
                 │                     │
     ┌───────────▼─────────────────────▼──────────────────────────────┐
     │  Elasticsearch  ·  Elastic 9.3+ / serverless                   │
     │  findings · profiles · documents · synopsis · schemas          │
     └─────────────────────────────────────────────────────────────────┘
                          │
     ┌────────────────────▼────────────────────────────────────────────┐
     │  GCS graph registry                                             │
     │  gs://person8-hackathon-graphs/*.json                           │
     │  load_graph · save_graph · list_graphs                         │
     └─────────────────────────────────────────────────────────────────┘
```

---

## Knowledge lifecycle

```
                    ┌──────────────────────────────────────────────┐
                    │   USER · Antigravity REPL or ADK web UI      │
                    │   issues goals · collects portable graphs     │
                    └───────────────┬──────────────────────────────┘
                                    │
░░░░░░░░░░░░░░░░░░░░ 1 · COLD START (once, on first run) ░░░░░░░░░░░░░░░░░░░░░░
                                    │
   greeting ─► ask for paths ─► scan_directories ─► MCQ interview (1 q/turn)
                                (recency + activity   after 3-4 qs: "create now?")
                                 signals)
                                                            │
                              schema wizard (scan ─► propose ─► Toulmin loop
                                             ─► HITL)       │
                                                            ▼
                                    initialize / commit_schema ════════════► [schemas]
                                                            │
                                    ingest_documents ═══════════════════════► [documents]

░░░░░░░░░░░░░░░░░ 2 · EVERY TURN — always-on grounding (read) ░░░░░░░░░░░░░░░░░

   user msg ─► orient() (Antigravity: instruction-driven)
             OR before_model_callback (ADK: automatic)
                  │
                  ▼          hybrid RRF (BM25 + semantic)  ◄═══ [emails]+[documents]
              grounding.py ─  prior findings (valid_only             ◄═══ [findings]
                  │           + Weibull decay)
                  │           synopsis spine                         ◄═══ [synopsis]
                  ▼           reasoning_spine blocks                 ◄═══ active graphs
              <preamble> = synopsis + banded hits + coverage verdict
                         + <prior_findings> + <user_memory>
                         + <reasoning_spine> per active graph

░░░░░░░░░░░░░░░░░░ 3 · AGENTIC LOOP — grow the KB (write) ░░░░░░░░░░░░░░░░░░░░░

       ┌─► plan ─► search (Elastic Agent Builder MCP)       ◄═══ [emails]+[documents]
       │              │
       │              ▼
       │        read / extract
       │              │
       │              ▼
       └───────  record_finding ──► consolidate.py
                                      ├─ dedup gate (novelty < τ → NOOP)
                                      ├─ 4-op proposer (ADD/UPDATE/DELETE/NOOP)
                                      ├─ bi-temporal invalidation (non-lossy)
                                      └─ index_doc ════════════════════════► [findings]

░░░░░░░░░░░░░ 4 · GRAPH OPS — portability layer ░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░

   load_graph(name)   ─► pull JSON from GCS ─► register in session ─► <reasoning_spine>
   bridge_graphs(...) ─► Gemini writes cross-graph edges into mission graph
   save_graph(name)   ─► push current mission graph to GCS ─► portable artifact

░░░░░░░░░░░░░░░░░░░░░░░░░░ 5 · USE — the payoff ░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░

   synthesize cited answer  (synthesize.py + validate_action guardrail)
   export graph             — portable JSON, loadable by any person8 instance
   update_profile ══════════════════════════════════════════════════► [profiles]

═══ SUBSTRATE: Elasticsearch (9.3+/serverless) — 6 indices + GCS graph registry ══
   [emails]     optional evidence surface     [documents]  onboarded files
   [findings]   bi-temporal captured reasoning [profiles]  per-person evolving
   [synopsis]   topic/gloss spine             [schemas]    KG schema (HITL-approved)
   GCS          cloud reasoning graph store   (load · save · list · bridge)
```

---

## Mission loop (per turn)

```
User → "What is the first concrete blocker?"

┌── 1 · PLAN ────────────────────────────────────────────────────────────────┐
│ orient() pulls <preamble>:                                                 │
│   → <user_memory>                                                          │
│   → banded hits from Elastic (emails + documents + findings)              │
│   → coverage verdict (rich | sparse | gap)                                │
│   → <reasoning_spine> for each active graph                               │
└────────────────────────────────────────────────────────────────────────────┘
┌── 2 · SEARCH  (evidence, READ-ONLY) ───────────────────────────────────────┐
│ agent → Elastic MCP : search / get_document_by_id                         │
└────────────────────────────────────────────────────────────────────────────┘
┌── 3 · EXTRACT  (compound, WRITE) ──────────────────────────────────────────┐
│ agent → record_finding(title, content, person, source_ids)                │
│       → update_person(person, summary, threads)                            │
└────────────────────────────────────────────────────────────────────────────┘
┌── 4 · SYNTHESIZE  (gated) ─────────────────────────────────────────────────┐
│ agent → validate_action(action, cited_ids)                                 │
│ → cited answer [doc-id] + evidence-anchored next action                   │
└────────────────────────────────────────────────────────────────────────────┘
```

---

## Memory model

| Tier | Storage | Scope | Holds |
|---|---|---|---|
| **World-model KB** | Elasticsearch | project | findings, profiles, documents, synopsis |
| **Reasoning graphs** | GCS | portable | exported KB snapshots; any instance can import |
| **User-memory** | ADK/AG State (`user:` scope) | user | prefs, goals, current focus |

### Elasticsearch indices

| Index | Role |
|---|---|
| `person8-emails` | email evidence (optional surface) |
| `person8-documents` | ingested user material |
| `person8-profiles` | evolving per-person unit (compounds) |
| `person8-synopsis` | project spine (`{topic, gloss}`) |
| `person8-findings` | bi-temporal grounded facts |
| `person8-schemas` | HITL-approved KB schemas |

---

## Tool inventory

| Tool | Stage | R/W |
|---|---|---|
| Elastic MCP (`search`, `get_document_by_id`) | Search | read-only |
| `orient(query)` | Plan | read |
| `record_finding(title, content, person, source_ids)` | Extract | write |
| `enrich(goal)` | Plan (on gap) | write |
| `update_person(person, summary, threads)` | Extract | write |
| `validate_action(action, cited_ids)` | Synthesize | pure |
| `export_pack(person)` | Synthesize | read |
| `graph_registry(action, name, ...)` | Graph ops | read/write (GCS) |
| `bridge_graphs(source_kbs, mission_kb)` | Graph ops | write |
| `remember_about_user(key, value)` | Any turn | write (user-memory) |
| `scan_directories(directories)` | Onboarding | read (FS) |
| `initialize(kb, kb_type, directories)` | Onboarding | read (FS + LLM) |
| `commit_schema(...)` | Onboarding (HITL) | write (schemas) |
| `ingest_documents(directories)` | Onboarding | write (documents) |

---

## Module map

| Module | Job |
|---|---|
| `__main__.py` | Antigravity REPL entry point (`python -m person8`) |
| `antigravity_agent.py` | `LocalAgentConfig`: Gemini 3 + Elastic MCP + tools; `_AGState` adapter |
| `agent.py` | `root_agent`: ADK entrypoint for Cloud Run / `adk web` |
| `callbacks.py` | `before_model_callback`: injects `<preamble>` every turn (ADK path) |
| `grounding.py` | assembles the per-turn preamble + reasoning_spine blocks |
| `preamble.py` | rank banding + coverage verdict + `<preamble>` render |
| `tools.py` | 14 ADK FunctionTools wiring the engine into the loop |
| `wizard.py` | onboarding: recency/activity scan + Toulmin-gated schema proposal |
| `schema.py` / `toulmin.py` | KGSchema persistence · 6-ground argument + evaluator |
| `ingest.py` | onboarding sweep: select → extract (text/docx/xlsx/pdf) → index |
| `consolidate.py` | dedup gate · 4-op proposer · bi-temporal invalidation · critic |
| `enrich.py` | enrichment loop: gap → dependency DAG → learn online → consolidate |
| `elastic.py` | direct ES client: mappings, hybrid_search, index_doc, invalidate |
| `usermemory.py` | user-memory tier over ADK/AG State `user:` scope |
| `profiles.py` | per-person evolving profile (merge/upsert) |
| `synopsis.py` | deterministic `{topic, gloss}` project spine |
| `synthesize.py` | citation format + action-anchoring guardrail |
| `config.py` | env → frozen `Settings` |

---

## Demo workspace

`demo_workspace/immigration/` ships a small set of **fictional-persona**
immigration documents (professional profile export, resume, I-797 approval notice, visa
timeline, PERM/ETA-9089 draft) the agent scans and ingests during onboarding.
The persona and all identifiers are invented. The KB starts empty.

---

## Status

| Area | Status |
|---|---|
| Engine (mission loop, preamble, coverage) | ✅ built and green |
| Antigravity SDK REPL (`python -m person8`) | ✅ demo driver |
| Cloud graph registry (load · save · bridge) | ✅ merged |
| Consolidation (4-op proposer, bi-temporal, critic gate) | ✅ merged |
| Enrichment loop (gap → DAG → learn online, dark by default) | ✅ merged |
| Onboarding (interview → Toulmin schema wizard → document ingest) | ✅ merged |
| Tests | ✅ passing (`python -m pytest`) |
| Cloud Run deploy + live URL | ✅ live — https://person8-831301563577.us-central1.run.app |
| Live Elastic wiring (serverless + MCP endpoint) | 🚧 in progress |
| Demo video + hackathon submission | 🚧 in progress |

Full architecture: [`docs/architecture.md`](docs/architecture.md).
Full design spec: [`docs/person8-design.md`](docs/person8-design.md).

---

## Develop

```bash
python3.11 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env        # GCP project + Gemini 3 slug + Elastic endpoints
python -m pytest            # no live services needed

python -m person8           # Antigravity REPL — interactive demo driver
adk web                     # ADK web UI (Cloud Run path)
```

Deploy to Cloud Run: `scripts/deploy.sh` (`.env`-driven, builds via Cloud Build).

### Key configuration knobs

| Env var | Default | Purpose |
|---|---|---|
| `PERSON8_MODEL` | `gemini-3.1-pro-preview` | Gemini 3 slug |
| `ELASTIC_MCP_URL` | — | Agent Builder MCP endpoint (read) |
| `ELASTIC_API_KEY` | — | needs `feature_agentBuilder.read` |
| `ELASTICSEARCH_URL` / `_API_KEY` | — | direct client (write-back) |
| `PERSON8_GRAPH_BUCKET` | — | GCS bucket for cloud reasoning graphs |
| `PERSON8_SESSION_SERVICE_URI` | — (in-memory) | database URI for durable sessions |
| `PERSON8_CONSOLIDATION_TAU` | `0.15` | dedup gate: NOOP when novelty < τ |
| `PERSON8_CONSOLIDATION_CRITIC` | off | proposer-critic on destructive ops |
| `PERSON8_DECAY_HALFLIFE` | `0` (off) | Weibull τ̂ (days) for findings recency decay |
| `PERSON8_ENRICH_ENABLED` | `False` | dark switch for the enrichment loop |

---

## Where this goes

person8's loop — gap verdict → enrichment DAG → grounded research →
bi-temporal consolidation → re-ground — is structurally a **closed discovery
loop** run over knowledge. The coverage verdict is the acquisition function
(which experiment next); consolidation is auditable belief revision; the
portable reasoning graph is the reproducible methods section.

The post-hackathon arc: make the enrichment executor pluggable (domain tools
instead of web search) and close one vertical loop end-to-end — positioning
person8 as **the reasoning-state layer under AI-native discovery engines**,
not a discovery engine itself.

---

## License

[MIT](LICENSE).
