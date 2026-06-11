# person8 — End-to-End Architecture

> **Authoritative architecture reference.** The code wins over this doc; flag drift
> when you find it. Generated from the implementation at `src/person8/`
> (17 modules, 48 passing tests). Last reconciled against code: 2026-06-07.
> For the product framing and knowledge lifecycle, see [`docs/person8-design.md`](person8-design.md).

person8 is a **personal developer knowledge system** for the
**Google Cloud Rapid Agent Hackathon** (Elastic track).
It **automates context management**: a developer **models their mental map** of a
project — its entities and the decisions around them — and **captures their reasoning**
so an agent can ground on it later. Its knowledge **compounds across runs** (findings +
profiles are written back into Elastic, so each answer is better-grounded than the last).

The substrate is a search-grounded mission loop — **plan → search → extract → index
back → synthesize a cited answer + an evidence-anchored next action** — and the agent
states honestly how well-grounded it is (a `rich`/`sparse`/`gap` coverage verdict). The
**profiles** and **findings** indices *are* the externalized mental map and captured
reasoning; the loop both reads from and writes to them.

> **Product vs. demo.** The framing is product-first: the dev-knowledge system is the
> thesis. The hackathon **demo** instantiates it as project teammates + their email
> trails (*"get the last email from `<person>`, summarize the trail, what next?"*) —
> a concrete, narratable instance (§9), not the product's limit. The engine below is
> general; the demo evidence is the file-shaped sample project in `demo_workspace/`.

---

## 1. System context

The agent is a single ADK reasoner (Gemini 3) that **reads** through the Elastic Agent
Builder MCP (the partner integration, read-only) and **writes** through a direct
Elasticsearch client (the MCP has no write tool). Everything compounds in Elastic.

```
                            ┌───────────────────────┐
                            │ User / ADK web UI     │
                            └───────────┬───────────┘
                                        │ question
                                        │
                  ┌─────────────────────v────────────────────┐
                  │ ADK root_agent · person8_research_agent  │
                  │ Gemini 3 · before_model_callback         │
                  └───┬───────────────────────────────────┬──┘
                      │ read evidence                     │ plan/extract/gate
                      │                                   │
          ┌───────────v──────────┐    ┌───────────────────v──────────────────┐
          │ Agent Builder MCP    │    │ Custom FunctionTools (11)            │
          │ search / get_doc     │    │ orient · record_finding · enrich ·   │
          │ (READ-ONLY)          │    │ update_person · validate · export ·  │
          │                      │    │ remember_about_user ·                │
          │                      │    │ scan_directories · initialize ·      │
          │                      │    │ commit_schema · ingest_documents     │
          └───────────┬──────────┘    └───────────────────┬──────────────────┘
                      │ query                             │ hybrid_search · index_doc (write)
                      │                                   │
          ┌───────────v───────────────────────────────────v──────────────────┐
          │ Elasticsearch · Elastic 9.3+ / serverless                        │
          │ indices: emails · documents · profiles · synopsis · findings ·   │
          │          schemas                                                 │
          └──────────────────────────────────────────────────────────────────┘
```

**The two data paths into Elastic** — the load-bearing distinction in this design:

| Path | Transport | Direction | Used for | Code |
|---|---|---|---|---|
| **Evidence retrieval** | Elastic Agent Builder **MCP** (`StreamableHTTP`) | read-only | the agent searching/reading emails | `agent.py:50` (`elastic_mcp`) |
| **Engine I/O** | Direct **Elasticsearch** client (`elasticsearch` lib) | read **+ write** | seeding, the preamble's coverage query, writing findings/profiles back | `elastic.py` |

The MCP built-ins are query-only, so the *compounding* (write-back of findings and
profile updates) goes through the direct client. This split is intentional, not a
workaround — it keeps the partner MCP as the agent's evidence surface while the engine
owns durable memory.

---

## 2. Component map

Each module does one job and is understandable/testable in isolation.

| Module | Job | LOC | Pure core (unit-tested) | Talks to |
|---|---|--:|---|---|
| `config.py` | Single env read point → frozen `Settings` (incl. `session_service_uri`) | 64 | ✅ `test_config` | — |
| `elastic.py` | **Only** direct ES client: mappings (incl. bi-temporal findings), `hybrid_search` (+`valid_only`/`as_of`/`decay`), `apply_decay`, `index_doc`, `invalidate_finding`, `get_by_id` | 165 | — | Elasticsearch |
| `preamble.py` | `band → coverage verdict → render` orientation spine | 66 | ✅ `test_preamble` | `elastic` |
| `synopsis.py` | Deterministic `{topic, gloss}` project spine from profiles | 30 | ✅ `test_synopsis` | `elastic` |
| `profiles.py` | Per-person evolving profile (merge/upsert) — the compounding unit | 38 | ✅ `test_profiles` | `elastic` |
| `synthesize.py` | Citation format + **action-anchoring** guardrail | 25 | ✅ `test_synthesize` | — |
| `consolidate.py` | **Consolidation core**: importance/dedup gate · 4-op proposer (LLM) · **proposer-critic gate** · recency-wins bi-temporal invalidation; degrades safely | 230 | ✅ `test_consolidate` | `elastic` · genai (lazy) |
| `enrich.py` | **Enrichment loop**: significance gate · plan DAG (`validate_plan`/`topo_sort`/`dag_depth`) · `should_continue`/`stop_reason` pure cores + IO edge (`plan_llm`/`judge_significance_llm`/`grounded_research`) + `run_enrichment` orchestrator; dark by default | 300 | ✅ `test_enrich` | `preamble` · `consolidate` · `synopsis` · genai (lazy) |
| `usermemory.py` | **User-memory tier**: `remember`/`get_user_memory`/`render_user_memory` over ADK `State` `user:` scope | 31 | ✅ `test_usermemory` | — |
| `grounding.py` | Always-on grounding assembly: `render_grounding`/`summarize_grounding` (pure) + `build_grounding_info` (IO, incl. the significance hook → `<enrichment_hint>`; returns injectable text + a client-facing summary) | 100 | ✅ `test_grounding` | `preamble` · `elastic` · `synopsis` · `enrich` |
| `callbacks.py` | ADK `before_model_callback`: `ground_before_model` injects `<user_memory>` + `<preamble>` every turn and publishes `grounding_summary` to session state | 50 | ✅ `test_callbacks` | `grounding` · `usermemory` |
| `tools.py` | **11** ADK FunctionTools wiring the above into the loop | 153 | — | all of the above · `consolidate` · `enrich` · `ingest` |
| `agent.py` | `root_agent`: Gemini 3 + Elastic MCP toolset + 11 tools + `before_model_callback` | 81 | — | ADK · MCP · `callbacks` |

**Dependency direction** (no cycles; `config` + `elastic` are the leaves everything
rests on):

```
agent ──┬─> callbacks ──┬─> grounding ──┬─> preamble ───> elastic ──> config
        │               │               ├─> synopsis ───> elastic
        │               │               ├─> elastic
        │               │               └─> enrich ─────┬─> preamble ──> elastic
        │               │                               ├─> consolidate ─> elastic
        │               │                               └─> synopsis ───> elastic
        │               └─> usermemory
        ├─> tools ──────┬─> preamble ───> elastic ──> config
        │               ├─> consolidate ─> elastic
        │               ├─> enrich ──────> (as above — one-directional; no cycle)
        │               ├─> profiles ───> elastic
        │               ├─> synopsis ───> elastic
        │               ├─> synthesize
        │               ├─> elastic ─────> config
        │               └─> usermemory
        └─> config

```

---

## 3. The mission loop (end-to-end flow)

The agent's `INSTRUCTION` (`agent.py:22`) pins a 4-stage loop. Stages map 1:1 to the
custom tools.

```
User → agent:  "Where does the launch stand? What next?"

┌── 1 · PLAN ────────────────────────────────────────────────────┐
│ [before_model_callback: ground_before_model]                   │
│   → usermemory : render_user_memory(state) → <user_memory>     │
│   → grounding  : build_grounding_info(query)                   │
│      → ES : hybrid_search(emails + findings) [BM25+RRF]        │
│      → <preamble coverage=rich|sparse|gap> + <prior_findings>  │
│   → llm_request.append_instructions([<user_memory>, <preamble>])│
│   → state["grounding_summary"] = {coverage, entities, evidence,│
│      prior_findings, …}  (state delta → visible to clients)    │
│ agent reads injected grounding; states coverage honestly        │
│ (call `orient(query)` only to RE-ground on a new topic)        │
└────────────────────────────────────────────────────────────────┘
┌── 2 · SEARCH  (evidence, READ-ONLY) ───────────────────────────┐
│ agent → Elastic MCP : search / get_document_by_id              │
│ MCP   → ES          : query  →  emails (the trail)             │
│ MCP   → agent       : evidence + ids                           │
└────────────────────────────────────────────────────────────────┘
┌── 3 · EXTRACT  (compound, WRITE) ──────────────────────────────┐
│ agent → record_finding(...) + update_person(...)               │
│ tools → ES : index_doc(findings) · upsert(profiles)            │
└────────────────────────────────────────────────────────────────┘
┌── 4 · SYNTHESIZE  (gated) ─────────────────────────────────────┐
│ agent    → validate_action(action, cited_ids)                  │
│ validate → agent : success | error("anchor to a cited id")     │
│ agent    → User  : cited answer [doc-id] + anchored next action  │
└────────────────────────────────────────────────────────────────┘
```

**Stage → tool mapping**:

| # | Stage | Mechanism / Tool(s) | Elastic op | Output |
|---|---|---|---|---|
| 1 | **Plan** | `ground_before_model` callback (auto); `orient(query)` for explicit re-ground | `hybrid_search` emails + findings (read) | `<user_memory>` + `<preamble>` + coverage + `<prior_findings>` injected into LLM request; a `grounding_summary` (coverage · entities · evidence · prior findings) published to session state for clients |
| 2 | **Search** | Elastic MCP `search`, `get_document_by_id` | query (read) | the email trail + evidence ids |
| 3 | **Extract** | `record_finding`, `update_person` | `index_doc`, upsert (**write**) | `finding_id`; updated profile |
| 4 | **Synthesize** | `validate_action`, `export_pack` | — / read | cited answer + anchored action; optional pack |

---

## 4. Knowledge model — "virtual graph, no graph DB"

The load-bearing idea: **there is no edge table and no graph
database.** A person's "neighborhood" — their profile, related emails, related people —
is reconstructed *per query* by Elastic hybrid search. The nodes are durable; the edges
are recovered on demand by what the query embedding pulls into the result bands.

Two distinct memory tiers serve different purposes:

| Tier | Storage | Scope | What it holds | Written by |
|---|---|---|---|---|
| **World-model KB** | Elasticsearch | project | findings, profiles, emails, synopsis — grounded facts about the domain | `record_finding`, `update_person`, seeder |
| **User-memory** | ADK `State` (`user:` scope), persisted by session service | user | prefs, goals, current focus — the assistant's self/relationship model | `remember_about_user` tool → `usermemory.remember` |

User-memory is *not* stored in Elastic; it lives in the ADK session `user:` scope and is
injected as `<user_memory>` by the `before_model_callback` every turn. The two tiers
are complementary: the KB knows the world; user-memory knows the user.

### 4.1 Elasticsearch indices

Six indices, all defined in one place (`elastic.py:23` `INDEX_MAPPINGS`). Text fields
that need semantic recall use `copy_to` a `*_semantic` twin of type `semantic_text`, so
one field serves both BM25 and dense retrieval. Grounding searches **emails + documents
as one multi-index target** (`"emails,documents"`; a not-yet-created index is skipped,
not an error).

| Index (default name) | Role | Key fields | Semantic field | Written by |
|---|---|---|---|---|
| `person8-emails` | email evidence (optional surface; nothing in-repo writes it) | `thread_id`, `from`, `to`, `date`, `subject`, `body` | `body → body_semantic` | — |
| `person8-documents` | ingested user material (onboarding sweep) | `subject` (filename), `body`, `path`, `directory`, `date` (mtime) | `body → body_semantic` | `ingest_documents` |
| `person8-schemas` | user-approved KB schemas (versioned) | `kb`, `kb_type`, `intent`, `competency_questions`, `node_types`, `relation_types` | — | `commit_schema` |
| `person8-profiles` | **evolving per-person unit** (compounds) | `person`, `role`, `summary`, `open_threads`, `updated_at` | `summary → summary_semantic` | seeder + `update_person` |
| `person8-synopsis` | project spine (`{topic, gloss}`) | `project`, `entries` (disabled), `built_at` | — | `store_synopsis` |
| `person8-findings` | grounded facts written back (compounds) | `title`, `content`, `person`, `source_ids`, `valid_at`/`invalid_at` (event), `created_at`/`expired_at` (transactional) | `content → content_semantic` | `record_finding` |

### 4.2 Hybrid retrieval (RRF)

`hybrid_search` (`elastic.py:88`) fuses two retrievers with Reciprocal Rank Fusion —
lexical (BM25 `match` on the text field) and semantic (`match` on the `_semantic` twin).
Because fused RRF scores aren't cosine-comparable, the preamble bands by **rank**, not
score.

```
query ──┬─> standard: match(body)            BM25 lexical ──┐
        │                                                   ├─> RRF ─> ranked hits
        └─> standard: match(body_semantic)   dense semantic ┘        (size = top_k = 12)
```

**Findings searches filter by validity.** `hybrid_search(..., valid_only=True)` (used by
`orient` and the grounding callback) wraps each RRF leg with the bi-temporal validity filter
(`invalid_at` missing or in the future), so invalidated findings drop out before fusion;
emails/profiles searches stay unfiltered. An `as_of` timestamp turns it into a point-in-time
"what did we believe at T?" query.

**Findings ranking decays by recency.** With `decay=True` (findings only), `hybrid_search`
reranks by `R = fused_score × w(Δτ)`, a Weibull weight `w = exp(−(Δτ/τ̂)^k)` in (0,1]
(`PERSON8_DECAY_HALFLIFE` τ̂, **off by default**; `PERSON8_DECAY_SHAPE` k). It *modulates,
never dominates* — a strong semantic match outranks a fresher weak one — and addresses only
**low-relevance** staleness; high-relevance staleness is consolidation's invalidation job (§4.3).

### 4.3 Consolidation — the write lifecycle (replaces append-only)

`record_finding` no longer blind-appends; it routes through `consolidate.py`, the four-lever
pattern the agent-memory field converged on:

```
new finding ─▶ importance/dedup gate ─▶ 4-op proposer ─▶ bi-temporal plan ─▶ execute
              (novelty = 1−max sim;     (LLM: ADD/UPDATE/  (pure)            (ES)
               below τ ⇒ NOOP)           DELETE/NOOP)
```

- **Importance/dedup gate** (pure) — near-duplicates (novelty below `consolidation_tau`) are
  NOOP'd, not stored twice.
- **4-op proposer** — an LLM picks ADD / UPDATE (merge) / DELETE (supersede) / NOOP over the
  top-k *valid* similar findings. **Degrades safely**: with no model reachable it falls back to
  a deterministic dedup-gate (ADD/NOOP only — never destructive), so the demo never breaks.
- **Proposer-critic gate** (`PERSON8_CONSOLIDATION_CRITIC`, off by default) — before a
  *destructive* op (UPDATE/DELETE) commits, a second LLM verifies the contradiction is real
  (not a paraphrase) and that no still-valid distinct fact is dropped; on reject **or** critic
  unavailable it downgrades non-lossily to ADD (keep both). Off ⇒ the proposer commits directly.
- **Recency-wins invalidation** (pure, non-lossy) — UPDATE/DELETE set the superseded finding's
  `invalid_at = new.valid_at`, stamp the transactional `expired_at`, and link `invalidated_by`;
  the old doc is retained (the `as_of` audit query still finds it), and the validity filter
  (§4.2) hides it from normal retrieval.

The decision logic (`novelty`, `is_redundant`, `deterministic_op`, `merge_text`,
`plan_mutations`) is pure and unit-tested (`test_consolidate`); the LLM call and ES writes are IO.

### 4.4 Enrichment loop — closing the knowledge loop (`enrich.py`)

Consolidation makes *new* knowledge compound non-destructively; the **enrichment loop**
decides *when to go get* knowledge the KB is missing, and learns it online. It is **dark by
default** (`PERSON8_ENRICH_ENABLED=False`) — inert until the knob is flipped, so demo behavior
is unchanged.

The flow, from grounding's significance hint to a richer next turn:

```
 user: "figure out / develop X"
        │
        ▼ ground_before_model (callbacks.py) → build_grounding(query) (grounding.py)
        │   build_preamble(emails, body) → coverage(EMAILS) = rich|sparse|gap   ← the TRIGGER signal
        │   ┌─ significance hook (enrich.py, pure) ──────────────────────────┐
        │   │ significance_gate(coverage, on_spine=query_on_spine(query,…),  │
        │   │   judge_score, enabled=enrich_significance, threshold=…)        │
        │   │   True → render an <enrichment_hint coverage="…"> breadcrumb    │
        │   └──────────────────────────────────────────────────────────────┘
        ▼ Gemini 3 root_agent reads the hint and MAY call:
        │
        ▼ enrich(goal) tool (tools.py) → run_enrichment(goal)
        │
        ▼ run_enrichment(goal) (enrich.py — IO orchestrator at the edge)
        │   1. plan_llm(goal, synopsis, user_memory) → LearningPlan | None   (Gemini 3 structured)
        │   2. validate_plan(plan) → []   (PURE; non-empty → abandon)
        │   3. topo_sort(nodes, edges)    (PURE; CycleError → abandon)
        │
        ▼ for each node, IN DEPENDENCY ORDER, while should_continue(…) (PURE guard):
        │   ┌──────────────────────────────────────────────────────────────┐
        │   │ grounded_research(node.question) — bare genai.Client() +      │  (IO)
        │   │   google_search grounding → {text, sources:[{uri,title}]}     │
        │   │ source_ids = [grounding_chunks[i].web.uri]                    │
        │   │ consolidate(title, text, person="", source_ids)              │  ← the SINGLE write path
        │   │ re-ground vs FINDINGS index:                                  │  ← FOLD-IN
        │   │   build_preamble(goal, index=findings, semantic_field=content)│
        │   │     → coverage_now  (feeds the NEXT node's should_continue)   │
        │   └──────────────────────────────────────────────────────────────┘
        ▼ stop_reason → completed | max_nodes | max_depth | coverage_rich
        │
        ▼ enrich returns {status, op_summary, stop_reason, learned:[ids]}
        ▼ next turn: ground_before_model now sees the folded-in findings → richer answer
```

**Pure core / IO edge split** (mirrors `consolidate.py`). The top of `enrich.py` is IO-free and
unit-tested (`test_enrich`): plan value objects (`LearnNode`, `LearningPlan`), `validate_plan`
(structural — dup id, unknown edge id, self-loop, dup edge; does **not** detect cycles),
`topo_sort` + `CycleError` (Kahn, deterministic — ties break by original node order),
`dag_depth` (longest prerequisite chain), `query_on_spine` (token-overlap against the synopsis
spine), `significance_gate`, and `should_continue`/`stop_reason`. Below them sits the thin IO
edge — `plan_llm`, `judge_significance_llm`, `grounded_research` (each returns `None` on any
failure, never raising into the loop) — and the `run_enrichment(goal)` orchestrator with all IO
dependency-injected (so it is unit-testable). Every failure **degrades** (abandon / skip a node);
the turn always proceeds, worst case ungrounded-as-usual.

**Dependency-ordered learning.** person8 decomposes the gap into a **DAG with explicit PREREQUISITE
edges**, topo-sorts it, and learns **one node at a time in order**, re-grounding against the
findings index between nodes — so node N is researched only after nodes 1..N-1's findings are in
the KB and visible in the preamble. The prerequisite ordering is *meaningful* precisely because
the loop is sequential and re-grounds between nodes.

**Two distinct coverage measurements** (deliberately different):

| Measurement | Index | `semantic_field` | Question it answers | Used for |
|---|---|---|---|---|
| **Trigger** | emails | `body` | "does the seed evidence cover this?" | the always-on `build_grounding` verdict → significance gate |
| **Early-stop** | findings | `content` | "have we now *learned* it?" | `coverage_now` re-measured after each `consolidate` write → `coverage_rich` |

Enrichment writes **findings, never emails**, so only the findings-index verdict moves as the
loop runs — conflating them would make `coverage_rich` unreachable.

**Grounded research → `source_ids`.** `grounded_research` is a direct `google.genai` call with a
**bare `genai.Client()`** (env-driven Vertex, exactly like `consolidate.py`) — *not* an ADK
sub-agent — because the orchestrator (not the chat LLM) decides to search per DAG node and must
deterministically harvest URLs. It passes `types.Tool(google_search=types.GoogleSearch())` with
`thinking_config(thinking_level="low")`, then reads
`resp.candidates[0].grounding_metadata.grounding_chunks[i].web.uri` (+ `.title`) off the raw
response. The list of `uri`s becomes the finding's `source_ids` — the evidence anchor that flows
into the bi-temporal finding doc via the unchanged `consolidate(title, content, person="", source_ids)`
write path. Enrich adds **no new Elastic write surface** and inherits decay + non-lossy
invalidation + the proposer-critic gate for free.

**Termination** — bounded on every axis, all off-by-default-safe: top-level `enrich_enabled`
dark switch → significance gate → plan validity (`validate_plan` / `CycleError`) → per-node
`should_continue` with precedence `max_depth → coverage_rich → completed → max_nodes`
(defaults `max_nodes=6`, `max_depth=3` keep a demo turn narratable).

---

## 5. Preamble — banding & the coverage verdict

`orient()` calls `build_preamble`, which runs the hybrid query, **bands the hits by
rank**, assesses **coverage**, and renders an XML `<preamble>` the model reads first.
Coverage is the honesty signal: the agent states it up front and refuses to guess past
thin evidence.

### 5.1 Banding (rank-based)

With defaults `band1_size=3`, `band2_size=4`, the top 7 hits land in the preamble body
(bands 1–2); the rest fall to band 3 (retained, not rendered).

| Band | Rank range (defaults) | In preamble body? | Meaning |
|---|---|---|---|
| 1 | hits 0–2 (first `band1_size`) | ✅ | strongest evidence |
| 2 | hits 3–6 (next `band2_size`) | ✅ | supporting evidence |
| 3 | hits 7+ | ❌ (held back) | long tail |

### 5.2 Coverage verdict

```
hits from hybrid_search
        │
        v
   any hits?  ──no──>  coverage = gap     (say what's missing)
        │
       yes
        │
        v
   len(hits) ≥ rich_hit_count (3)?  ──yes──>  coverage = rich   (answer confidently)
        │
        no
        │
        v
   coverage = sparse   (answer, but flag thin evidence)
```

| Verdict | Condition (`band_and_assess`, `preamble.py:19`) | Agent behavior |
|---|---|---|
| `gap` | no hits | state nothing is grounded; don't guess |
| `sparse` | `0 < hits < rich_hit_count` | answer but flag thin evidence |
| `rich` | `hits ≥ rich_hit_count` | answer confidently, cite |

### 5.3 The compounding story (the demo's "wow")

```
Run 1 (fresh KB) ──coverage=sparse──> search · summarize ·
                                       record_finding + update_person
                                                │ writes back to Elastic
                                                v
                                          ┌────────────┐
                                          │  Elastic   │
                                          └─────┬──────┘
                                                v
Run 2 (related question) ──coverage=rich──> faster, better-grounded answer + action
```

Run 1 on a fresh KB → `sparse`; the agent indexes a finding and updates the profile.
Run 2 (related question) → `rich`. Knowledge compounded, *visibly* — and the coverage
badge makes it legible on camera.

---

## 6. Tool inventory

The agent has **12 tool surfaces**: one read-only MCP toolset + **eleven** custom write/gate
tools + a `before_model_callback`. Custom tools return `{"status": "success"|"error", ...}`
per ADK convention.

| Tool | Source | Stage | Read/Write | Returns |
|---|---|---|---|---|
| Elastic Agent Builder MCP (`search`, `get_document_by_id`, …) | partner MCP | Search | **read-only** | evidence docs |
| `orient(query)` | `tools.py` | Plan (re-ground) | read | `preamble`, `coverage`, `hit_ids`, `prior_findings` |
| `record_finding(title, content, person, source_ids)` | `tools.py` → `consolidate.py` | Extract | **write** (consolidated) | `op`, `finding_id`, `invalidated` |
| `enrich(goal)` | `tools.py` → `enrich.py` | Plan (on `<enrichment_hint>`) | **write** (learns online, consolidated) | `enriched`, `stop_reason`, `learned` ids |
| `update_person(person, new_summary, new_threads)` | `tools.py` | Extract | **write** | merged `summary` |
| `validate_action(action, cited_ids)` | `tools.py` | Synthesize | pure check | `success` / `error` |
| `export_pack(person)` | `tools.py` | Synthesize | read | markdown context pack |
| `remember_about_user(key, value)` | `tools.py` | Any turn | **write** (user-memory) | `{key: value}` stored in `user:` scope |
| `scan_directories(directories)` | `tools.py` → `wizard.scan_dirs` | Onboarding (interview grounding) | read (FS) | `file_summary`, `git_repos`, `repo_activity`, `recent_files`, `activity`, `readme_excerpts` |
| `initialize(kb, kb_type, directories)` | `tools.py` → `wizard.py` | Onboarding (schema proposal) | read (FS + LLM) | proposed `schema`, Toulmin `confidence`, `weak_grounds` |
| `commit_schema(kb, intent, …)` | `tools.py` → `schema.py` | Onboarding (HITL approval) | **write** (schema index) | stored `schema` |
| `ingest_documents(directories)` | `tools.py` → `ingest.py` | Onboarding (sweep) | **write** (documents index) | `selected`, `indexed`, `skipped` counts |

Additionally, the agent registers a `before_model_callback=ground_before_model`
(`callbacks.py`) that runs automatically before every model call — no tool invocation
needed. It injects `<user_memory>` + the query grounding (`<preamble>` + `<prior_findings>`)
directly into the LLM request, and publishes a compact `grounding_summary`
(coverage · synopsis entities · evidence ids/titles · prior finding ids/titles ·
schema node types · enrichment-hint flag) to session state — the state delta rides
the next event, so any client can show the user exactly what context the agent was
grounded with. If Elastic is unreachable the callback degrades gracefully (the turn
proceeds ungrounded; the model can still call `orient` to re-ground).

**Client rendering** (`scripts/live_turn.py`): the demo terminal client renders the
event stream card-style — an explicit **skill banner card** for every tool
execution, a **context card** listing the `grounding_summary` entities/evidence, a
per-tool one-line result summary, and an end-of-run **knowledge-graph-changes card**
accumulated from `record_finding`/`enrich`/`update_person`/`ingest_documents`/
`commit_schema` results (added · merged · invalidated · learned · ingested · schema).
The render core is pure and stdlib-only (`tests/test_live_turn.py`); a braille
spinner animates between SSE events.

---

## 7. Synthesis discipline & safety guardrails

The agent answers **only** from retrieved evidence and **never** takes irreversible
action. Two mechanical gates enforce the spec's rules in code (not just the prompt):

```
proposed next action (model-written)
        │
        v
  contains a cited id?      ──no──>  error: "needs a cited [id]"  ──┐
        │                                                          │
       yes                                                         │  model
        │                                                          │  fixes &
        v                                                          │  retries
  all cited ids known?      ──no──>  error: "cites unknown [id]"  ──┤
        │                                                          │
       yes                                                         │
        │                                                          │
        v                                                          │
  OK → present action     <────────────────────────────────────────┘
```

| Guardrail | Where | Enforcement |
|---|---|---|
| Answer only from evidence; never invent ids | `INSTRUCTION` (`agent.py:45`) | prompt |
| Every suggested action anchored to a citation | `check_action_anchored` (`synthesize.py:18`) | **code** — regex `[em-…]`/`[fnd-…]`, must be in `cited_ids` |
| State coverage honestly | coverage verdict (`preamble.py`) | code |
| Read-only: draft/recommend, never send mail | `INSTRUCTION` + no send tool exists | architectural |

---

## 8. Configuration & quantitative knobs

`config.py` is the single read point — secrets from the environment, tunable knobs with
defaults. Nothing is hardcoded elsewhere.

| Setting | Env var | Default | Purpose |
|---|---|---|---|
| Model | `PERSON8_MODEL` | `gemini-3.1-pro-preview` | Gemini 3 slug (hackathon requirement) |
| Elastic MCP URL | `ELASTIC_MCP_URL` | — | Agent Builder MCP endpoint (read) |
| Elastic API key | `ELASTIC_API_KEY` | — | needs `feature_agentBuilder.read` |
| ES URL / key | `ELASTICSEARCH_URL` / `_API_KEY` | — | direct client (write-back) |
| Emails index | `PERSON8_EMAILS_INDEX` | `person8-emails` | email evidence (optional surface) |
| Profiles index | `PERSON8_PROFILES_INDEX` | `person8-profiles` | per-person unit |
| Synopsis index | `PERSON8_SYNOPSIS_INDEX` | `person8-synopsis` | project spine |
| Findings index | `PERSON8_FINDINGS_INDEX` | `person8-findings` | written-back facts |
| Documents index | `PERSON8_DOCUMENTS_INDEX` | `person8-documents` | ingested user material (onboarding sweep) |
| Ingest file cap | `PERSON8_INGEST_MAX_FILES` | `200` | recency-bounded sweep budget (newest first) |
| Ingest byte cap | `PERSON8_INGEST_MAX_BYTES` | `50000` | per-file extraction cap |
| Band 1 size | `PERSON8_BAND1_SIZE` | `3` | top band (strongest) |
| Band 2 size | `PERSON8_BAND2_SIZE` | `4` | second band |
| Top-K | `PERSON8_TOP_K` | `12` | hybrid search size |
| Rich threshold | `PERSON8_RICH_HIT_COUNT` | `3` | `rich` ≥ this many hits |
| Consolidation τ | `PERSON8_CONSOLIDATION_TAU` | `0.15` | dedup write-gate: NOOP when novelty < τ |
| Decay halflife | `PERSON8_DECAY_HALFLIFE` | `0` (off) | Weibull τ̂ (days) for findings recency decay |
| Decay shape | `PERSON8_DECAY_SHAPE` | `0.5` | Weibull k (0<k<1) |
| Critic gate | `PERSON8_CONSOLIDATION_CRITIC` | off | proposer-critic on destructive ops; off ⇒ proposer commits directly |
| Enrich enabled | `PERSON8_ENRICH_ENABLED` | `False` (off) | top-level dark switch; loop never entered at default ⇒ zero behavior change |
| Enrich significance | `PERSON8_ENRICH_SIGNIFICANCE` | `False` | when off, `significance_gate` uses the deterministic floor only (no LLM judge) |
| Enrich sig. threshold | `PERSON8_ENRICH_SIGNIFICANCE_THRESHOLD` | `0.5` | min LLM judge score to enter the loop (only consulted when significance on) |
| Enrich max nodes | `PERSON8_ENRICH_MAX_NODES` | `6` | hard budget cap on nodes learned per loop |
| Enrich max depth | `PERSON8_ENRICH_MAX_DEPTH` | `3` | plans whose longest prerequisite chain exceeds this are not attempted |
| Enrich research model | `PERSON8_ENRICH_RESEARCH_MODEL` | `gemini-3-flash-preview` | model for the per-node grounded `google.genai` call (cheaper flash) |
| Session service URI | `PERSON8_SESSION_SERVICE_URI` | — (blank = in-memory) | durable session + user-memory persistence (e.g. database URI); Dockerfile passes this as `--session_service_uri` to `adk web` |

Precedence: dataclass defaults < `.env`.

---

## 9. Demo workspace (the demo instance, not the product)

There is **no pre-seeded corpus**: the KB starts empty and everything in it is put
there by the agent — onboarding ingestion plus findings write-back. The demo evidence
is `demo_workspace/immigration/` (baked into the container image): an anonymized
personal immigration case — resume, professional profile export, an I-797 approval notice, a PERM
draft, and a visa timeline — that the agent scans, interviews the user about, schemas,
and ingests **on camera**. Identifiers are fictional, so it is safe for a public
video/repo and reproducible; authored so the demo mission ("what is my immigration
status, what deadlines matter?") has a clear, citable answer anchored in the ingested
documents.

---

## 10. Deployment topology (planned)

Per the design spec: ADK's built-in web UI on **public, unauthenticated Cloud Run**,
capped by max-instances + Gemini quota; Elastic 9.3+/serverless supplies the MCP +
indices.

Sessions and user-memory are durable when `PERSON8_SESSION_SERVICE_URI` is set (e.g.
a database URI). The Dockerfile wires this as `--session_service_uri` to `adk web`;
when unset, ADK falls back to its in-memory session service (local / dev only — memory
is lost on restart).

```
Public browser
     │ HTTPS
     v
┌────────────────────────────────────────────────┐
│ Cloud Run                                      │── Gemini 3 (Vertex) ──> Vertex AI / Model Garden
│ adk web · root_agent                           │── MCP read ──────────> Elastic Agent Builder MCP ─┐
│ (max-instances capped)                         │── ES write-back ─────> Elastic serverless <───────┘
│ PERSON8_SESSION_SERVICE_URI → durable sessions │
└────────────────────────────────────────────────┘
```

> **Status:** Cloud Run deployment is **live** at
> <https://person8-831301563577.us-central1.run.app>. The code also runs locally via
> `adk run src/person8` / `adk web` against an Elastic instance.

---

## 11. Hackathon compliance

| Requirement | How person8 meets it | Evidence |
|---|---|---|
| Google Cloud Agent Builder | ADK `root_agent` on the Gemini Enterprise Agent Platform | `agent.py` |
| Gemini 3 | `gemini-3.1-pro-preview` default | `config.py:45` |
| ≥1 partner MCP server | **Elastic Agent Builder MCP** as the evidence surface | `agent.py:50` |
| Partner track selected | **Elastic** | `README.md` (locked 2026-06-06) |
| Moves beyond chatbot | multi-step mission, tool-using, compounding, evidence-anchored action | this doc §3, §5.3 |
| Public repo + visible LICENSE | MIT | `LICENSE` |

**Still open for submission:** 3-min demo video + hackathon submission form.

---

## 12. Evaluation (memory ablation)

**Benchmark:** synthetic memory-eval dataset — 400 scenarios × 3 probes (SR/PR/IPA) measuring
whether a memory system detects implicit knowledge invalidation. Key finding from published
work: many memory systems score *worse* than a raw **Gemini** model because they
confidently retrieve stale facts.

**3-arm ablation** (`src/person8/eval/`):

| Arm | Policy | What it tests |
|---|---|---|
| 1 (append-only) | no consolidation — all findings stay valid | append-only baseline |
| 2 (as-coded) | `consolidate()` with hybrid-similar candidates | person8 today |
| 3 (entity-aware) | arm 2 + same-entity candidate scan | the lever under test |

**Data flow:** ingest scenario observations in temporal order → consolidate per arm policy
→ `hybrid_search(valid_only=True)` to answer each probe → Gemini LLM-judge (constant
across arms) → `score.py` computes accuracy excluding abstains + Wilson 95% CI.

**The mechanism:** a correctly-consolidated KB has stale findings `invalid_at`-stamped,
so `valid_only=True` filters them out → the answer reflects current state. Arm 1 keeps
all findings valid → grounding surfaces the stale one → confidently wrong.

**Caveats:** our judge may differ from published benchmarks → claim the arm *delta*, not the absolute %.
The entity scan is a knob-gated additive change (`PERSON8_CONSOLIDATION_ENTITY_SCAN`,
dark by default). In the eval dataset entity = persona, so the scan surfaces all scenario findings;
a real multi-entity KB would need an explicit entity field.

**Runner:** `python -m person8.eval.run --dataset <stale.jsonl>` — a self-contained
local runner (stratified sample → per-arm ingest+answer → judge → `score.py` anchored
table), cached and resumable via `.eval_cache.json`. No external eval/observability service.

---

## 13. Test coverage

178 tests, all passing (`python -m pytest`). Coverage concentrates on the pure cores —
the IO-free logic that's cheap to test and easy to get wrong.

| Suite | Tests | Covers |
|---|--:|---|
| `test_config` | 6 | env parsing, defaults, `session_service_uri`, `PERSON8_ENRICH_*`, `PERSON8_EVAL_*` knobs |
| `test_grounding` | 5 | `render_grounding` with/without prior findings, content snippet, `<enrichment_hint>` |
| `test_preamble` | 4 | banding, coverage verdict, XML render |
| `test_profiles` | 2 | merge (summary append, thread dedupe), slug |
| `test_synopsis` | 1 | spine build from profiles |
| `test_synthesize` | 4 | citation format, action anchoring (missing/unknown/ok) |
| `test_usermemory` | 4 | `remember` prefix, `get_user_memory` strip, `render_user_memory` |
| `test_elastic` | 9 | bitemporal mapping; `validity_filter`; `build_rrf_retriever`; recency `decay_weight`/`apply_decay` (modulate-not-dominate) |
| `test_consolidate` | 14 | similarity/novelty; importance gate; fallback op; merge; bi-temporal invalidation planner; **proposer-critic gate** (off/approve/reject/unavailable) |
| `test_enrich` | 64 | `validate_plan`/`topo_sort`+`CycleError`/`dag_depth`/`query_on_spine`/`significance_gate`/`should_continue`/`stop_reason` pure cores; `grounded_research`/`plan_llm`/`judge_significance_llm` degradation (monkeypatched genai); `run_enrichment` dependency-ordered loop; the `enrich` tool wrapper |
| **Total** | **116** | IO boundaries (`elastic` client/search, LLM proposer+critic+research, MCP, ADK, session service) left to integration |

---

## Appendix — glossary

| Term | Meaning |
|---|---|
| **Preamble** | XML orientation block (`<preamble coverage=…>`) the model reads first: synopsis spine + banded hits + coverage verdict |
| **Coverage verdict** | `rich`/`sparse`/`gap` — how well-grounded the answer is; the honesty signal |
| **Banding** | rank-based grouping of hits (1/2/3); bands 1–2 render in the preamble |
| **Synopsis** | deterministic `{topic, gloss}` spine summarizing the project's people |
| **Profile** | the evolving, portable per-person unit that compounds across runs |
| **Finding** | a grounded fact written back to Elastic, anchored to `source_ids` |
| **Anchoring** | the rule that every suggested action must cite a retrieved evidence id |
| **Virtual graph** | relationships reconstructed per query by hybrid search — no graph DB |
| **User-memory** | the assistant's self/relationship model — prefs, goals, focus — stored in ADK `State` `user:` scope and injected as `<user_memory>` each turn; distinct from the world-model KB |
| **`before_model_callback`** | ADK hook (`ground_before_model`) that runs before every model call; injects grounding without requiring an explicit tool call |
| **Durable sessions** | session + user-memory persistence enabled by `PERSON8_SESSION_SERVICE_URI`; without it, ADK uses in-memory sessions that reset on restart |
