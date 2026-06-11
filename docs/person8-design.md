# person8 — Assistant Design Brief

> **What it is:** under the hood, a personal assistant. **The pitch:** an agent that
> *builds and manages an ever-evolving knowledge base the user can model and grow,
> with knowledge injectable/retrievable through an API.* Built on **Elastic + Google ADK
> 2.2.0 + Gemini 3**.

> **⚠️ Superseded framing (2026-06-08):** the *communicated* pitch is now the **context
> reasoning layer for AI** — person8 = a **clean-room POC reasoning engine**, personal-KB
> scale, controlled through the **hosted Google ADK web UI**, with **cloud-side reasoning**
> and cloud-resident artifacts (accessible anywhere).
> The assistant/lifecycle design below remains the engine substrate, unchanged.

| | |
|---|---|
| Track | **Elastic** |
| Model | **Gemini 3** |
| Runtime | **google-adk 2.2.0** |
| Deadline | **2026-06-11** |
| Status | P0–P2 built & merged (2026-06-07) · 48 tests green |

---

## 01 · The reframe

The product is genuinely a personal assistant — but "assistant" is not the sell.
The sell is the **knowledge base the user owns, shapes, and taps**.

```
            the pitch                              the substrate
   ┌─────────────────────────┐          ┌──────────────────────────────┐
   │  "model your mental map, │   uses   │  assistant loop + memory +    │
   │   grow it, tap it via    │ ───────▶ │  Elastic KB engine            │
   │   an API"                │          │  (preamble · findings · etc.) │
   └─────────────────────────┘          └──────────────────────────────┘
        KB = product surface                 assistant = how you grow/use it
```

- **The KB is the product surface** — findings + profiles are the externalized
  mental map; the assistant is the way you grow and use it.
- **Knowledge is portable** — it goes in and comes out over an API, so the KB
  outlives any single chat.

---

## 02 · The knowledge lifecycle (closed loop)

The "ever-evolving KB" thesis *is* a closed loop. Knowledge enters, gets
structured and consolidated, is used, and **what happens during use feeds back** —
that feedback edge is what makes it *evolve* instead of merely *accumulate*.

```
                         ┌──────────────────────────────────────────────┐
                         │                                              │
                         ▼                                              │
   ┌───────────┐   ┌───────────┐   ┌──────────────┐   ┌───────────┐    │
   │ 1 CAPTURE │──▶│ 2 EXTRACT │──▶│ 3 CONSOLIDATE│──▶│ 4 INDEX   │    │
   │ ingest /  │   │ structure │   │ merge·dedup· │   │ Elastic   │    │
   │ API·conv· │   │ importance│   │ invalidate·  │   │ hybrid    │    │
   │ tools·docs│   │ gate      │   │ decay        │   │           │    │
   └───────────┘   └───────────┘   └──────────────┘   └─────┬─────┘    │
        ▲                                                    │          │
        │                                                    ▼          │
   ┌────┴──────┐                                      ┌───────────┐    │
   │ 7 FEEDBACK│◀─────────────────────────────────────│ 5 RETRIEVE│    │
   │ reinforce │   cited→strengthen,                   │ preamble +│    │
   │ used·flag │   contradicted→invalidate,            │ coverage  │    │
   │ stale·gap │   gap verdict→trigger capture         │ verdict   │    │
   └─────┬─────┘                                      └─────┬─────┘    │
         │ gap → new acquisition                            ▼          │
         └──────────────────────────────────────────▶┌───────────┐    │
                                                       │ 6 USE     │────┘
                                                       │ answer·   │
                                                       │ act·draft │
                                                       └───────────┘
```

**Where person8's loop is open today** (the work to close it):

```
   ✗ BREAK 1 — stage 3 missing:  record_finding() only APPENDS.
                No merge/dedup/invalidation/decay → drifts & contradicts.
   ✗ BREAK 2 — stage 7 no usage edge:  nothing records which findings were
                cited/useful; no reinforcement, no contradicted→invalidate.
   ✗ BREAK 3 — gap→capture not wired:  the `gap` verdict is reported but
                doesn't TRIGGER acquisition; loop dead-ends at "thin".
```

Closing these is the **consolidation layer + feedback** the field flags as its
open problem and person8's differentiator (see §08).

> **Status (P2 merged, 2026-06-07):** Break 1 is **closed** — `consolidate.py` adds the
> consolidation layer (importance/dedup gate · 4-op proposer · recency-wins bi-temporal
> invalidation · decay · proposer-critic gate). Breaks 2 (usage→reinforce) and 3
> (gap→capture) remain open (P4). The memory-eval ablation of the layer is deferred.

---

## 03 · Cold start — Genesis → sweep → bootstrap

How a brand-new project goes from empty to a turning loop. Three stages run once,
in order, the first time a project is created (trigger gate: empty KB / no
synopsis).

```
  ┌─ GENESIS (HITL, runs once) ─────────────────────────────────────────────┐
  │  Q1 "What will you do with the agent?"  → intent                         │
  │       └─▶ seeds: synopsis (project spine) + user-memory: goals           │
  │          (intent + synopsis ONLY — structure is NOT drawn up front)      │
  │  Q2 "Where do you / will you do most of your work?"  → work surfaces     │
  │       └─▶ which MCP servers to wire + capture sources for the sweep      │
  └──────────────────────────────────────────────────────────────────────────┘
        │
        ▼
  ┌─ INITIAL SWEEP (recency-first) ─────────────────────────────────────────┐
  │  walk all specified folders/files → rank by RECENCY (mtime·git·opened)   │
  │  recent ████████░░░░ older    ← recency = the stage-2 importance prior   │
  │  extract "what the user cares about / is working on", writing BOTH tiers:│
  │       ├─▶ KB (world):   findings + emergent entities                     │
  │       └─▶ user-memory:  active focus, current threads, prefs             │
  └──────────────────────────────────────────────────────────────────────────┘
        │
        ▼  [enough content?]  ← trigger: coverage crosses `sparse`
        ▼
  ┌─ BOOTSTRAP (clean reimplementation) ────────────────────────────────────┐
  │  ground   → on the SWEPT CONTENT (real evidence), not a free-text blurb  │
  │  interrogate → 1 MC question at a time:                                  │
  │       • options UNBOUNDED (not capped at 4)                              │
  │       • ordered top→bottom = best recommendation first                   │
  │       • each option carries pros / cons                                  │
  │  score    → candidate KB(s) on  impact = L × U × R × Re                  │
  │  VERIFY   → ranked blueprint, HARD STOP, user confirms/edits            │
  │  execute  → create + seed the confirmed KB(s) + commit the SCHEMA        │
  └──────────────────────────────────────────────────────────────────────────┘
        │
        ▼
  schema built  →  §04 steady state kicks in  →  closed loop (§02) turning
```

**Decisions baked in here:**

- **Genesis Q1 = intent + synopsis only** (the light option). No ontology drawn up
  front; structure **emerges** and is confirmed later by Bootstrap, grounded in
  real swept evidence. The two are consistent: emergence made explicit.
- **Genesis Q2 resolves real-tool reach by consent** — the user *declares* their
  work surfaces, and that declaration is what authorizes/wires the matching MCP
  servers. Reach is consent-scoped, per project (not a global hardcoded policy).
- **Recency is the importance prior** — hot items processed first and weighted
  higher; also seeds the bi-temporal `valid_at` correctly for §08's consolidation.
- **Bootstrap follows a ground→interrogate→score→verify→seed loop** (`L×U×R×Re`)
  as a clean reimplementation in this repo.
- **Custom question renderer required.** Unbounded options + best-first ranking +
  per-option pros/cons **break the standard `AskUserQuestion` tool** (4-option
  cap). person8 needs its own MC renderer (text or a custom HITL panel).

---

## 04 · Steady state — the always-on preamble

Once Bootstrap commits the schema, grounding **flips**: the preamble stops being a
tool the agent *chooses* to call and becomes an **always-on injection at the head
of every response**.

```
   COLD START (once)                          STEADY STATE (every turn)
   ─────────────────                          ─────────────────────────
   genesis → sweep → bootstrap                user message
        → schema built + KB seeded                 │
                                                    ▼
                                       ┌──────────────────────────────┐
                                       │ before_model_callback:        │
                                       │   build <preamble> for query  │
                                       │   • synopsis spine            │
                                       │   • schema-aware kg_context   │ ◀ uses the
                                       │   • banded hits (hybrid RRF)  │   built schema
                                       │   • coverage: rich/sparse/gap │
                                       └───────────────┬──────────────┘
                                                       ▼  prepended to LLM input
                                              agent generates response
                                                       │
                                          coverage = gap ─▶ trigger capture (§02 Break 3)
```

- **`orient` flips from tool → ADK `before_model_callback`** (the Runner
  `plugins`/callback seam, §06). Grounding becomes **guaranteed every turn**, not
  best-effort on the model remembering. The preamble engine ([preamble.py](../src/person8/preamble.py))
  is unchanged — only the wiring moves.
- **The preamble becomes schema-aware** — post-bootstrap it carries `kg_context`
  (entities/relations from the built schema relevant to the query), on top of
  synopsis + banded hits + coverage verdict.
- **This is loop stage 5 made automatic**; the per-turn `gap` verdict *is* the
  feedback→capture trigger (Break 3).
- **Keep a thin `orient` tool** for explicit mid-mission re-grounding when the focus
  shifts; the callback handles the default.

---

## 05 · Memory — two tiers

A **world model** and a **self/relationship model** — distinct stores, distinct
lifetimes, composed at retrieval (user-memory ranked above session).

```
                          retrieval (ranked: user ▸ KB ▸ session)
                                        ▲
            ┌───────────────────────────┴───────────────────────────┐
   ┌────────┴─────────┐                              ┌───────────────┴────────────┐
   │  USER-MEMORY      │   sits on top of            │  KB  (world model)          │
   │  (self model)     │ ──────────────────────────▶ │  findings · profiles ·      │
   │  who you are,     │                              │  synopsis                   │
   │  prefs, tasks,    │                              │  ever-evolving, dedup'd,    │
   │  continuity       │                              │  hybrid-searchable,         │
   │  ── NET-NEW ──    │                              │  injectable                 │
   └──────────────────┘                              └────────────────────────────┘
   ADK State (user:) +                                Elastic (hybrid RRF:
   MemoryService                                      BM25 + semantic_text)
```

---

## 06 · API + Runner — the install seam

**Both** API surfaces share a single domain-agnostic `kb` core (thin adapters, no
drift). The ADK `Runner` is where the scaffold plugs in: one `run_async(...)` is
one *invocation* that streams `Event`s and persists them.

```
   humans/scripts ─▶ REST /v1/inject /v1/query ┐
   agents (CC,ADK)─▶ MCP inject()·query() tools ┴─▶ kb core ─▶ Elastic

  Runner.run_async(user_id, session_id, new_message)
        │ wires ↓
  ┌─────┴───────────────────────────────────────────────────────────────────┐
  │ agent       session_service  memory_service  artifact  credential  plugins
  │ (root_agent)(history+state)  (KB/semantic)   (files)   (work-surf) (gates +
  │                                                          OAuth)     preamble cb)
  └───────────────────────────────────────────────────────────────────────────┘
```

**Built-in (2.2.0), not custom:** event compaction (`App` config) + resumability
(`resumability_config`, `rewind_async`) — the latter also backs Bootstrap's VERIFY
hard-stop. The `plugins`/callback seam hosts both the always-on preamble (§04) and
tool-gating.

---

## 07 · Matching a full agentic harness — the honest gap

Target = a full agentic harness's **primitives**, *not* a coder toolset (filesystem / Bash /
git are coder-specific and out of scope).

| Harness primitive | person8 today | ADK 2.2.0 seam |
|---|---|---|
| Agentic loop | ✅ have | `Runner` |
| Grounded context each turn | ◐ tool, → always-on (§04) | `before_model_callback` |
| MCP client | ◐ Elastic only | `McpToolset` ×N |
| Streaming UI | ✅ `adk web` | `adk web` |
| Context compaction | ◐ via config | `App` compaction |
| Session resume / undo | ◐ via config | `resumability_config`, `rewind_async` |
| Persistent memory | ✗ no user tier | `MemoryService` + `State` |
| Durable sessions | ✗ in-memory | DB `SessionService` |
| Task tracking | ✗ | tool + state |
| Tool-gating / permissions | ◐ `validate_action` | `plugins` / callbacks |
| Real-world tools | ✗ | `McpToolset` + `credential_service` |
| Subagents · hooks · web | ✗ | `sub_agents` · callbacks · `google_search` |
| Filesystem · Bash · git | — skip | coder-specific |

Legend: ✅ have · ◐ partial · ✗ missing · — out of scope

---

## 08 · Field findings (2026) — person8 is on-trend

A survey of the agent-memory field places person8 **on-trend, not behind**:

```
  on-trend already ✓                         the field's OPEN problem ✗
  ──────────────────                         ─────────────────────────
  • two-tier scopes (user/world)             • staleness in HIGH-relevance
  • hybrid RRF (BM25 + semantic)               memories (decay only handles
  • NO graph DB — virtual graph via search       low-relevance → "works at X"
    (entity linking at query time)               stays confidently wrong)
  • self-editing memory tools                • cross-session identity res.
    (record_finding/update_person)           • most libs SKIP decay +
                                               never structurally evolve KB
```

**The real gap = the consolidation layer** (Break 1). Append-only memory rots.
person8's converged four-lever pattern, gated by a proposer-critic:

```
  new observation
        │
        ▼
  ┌───────────┐   keep?    ┌───────────┐  same entity?  ┌──────────┐  age   ┌──────────┐
  │ IMPORTANCE│ ─────────▶ │   MERGE   │ ─────────────▶ │  DECAY   │ ─────▶ │ EVICTION │
  │ write-gate│            │ entity res│                │confidence│        │ compliance│
  │ (recency!)│            │ + dedup + │                │  ↓ over  │        │ only (GDPR│
  └───────────┘            │ conflict  │                │  time    │        │  /PII)   │
                           └─────┬─────┘                └──────────┘        └──────────┘
                                 │ conflict = "recency-wins + explicit invalidation"
                                 │ committed only past a PROPOSER-CRITIC gate
                                 ▼ (critic validates merge/schema vs constraints)
```

**Conflict resolution = recency-wins with explicit invalidation** (bi-temporal):

```
  fact: person uses database A              fact: person uses database B
  valid_at ────────────────── expired_at ──▶ valid_at ──────────────▶ (now)
  [2025-01]                    [2026-03]      [2026-03]
            └── still queryable for "what did we believe in Feb?" ──┘
  ranker sees only the current (valid) fact → no conflicting tie
```

Cheap on **Elasticsearch** (`valid_at`/`expired_at` fields + the existing hybrid ranker), and
lands squarely in the **Elastic track**.

---

## 09 · Prior art & positioning

**No single system does the full chain**; each piece has prior art — novelty is the
combination + the personal-assistant framing.

| person8 dimension | Verdict |
|---|---|
| Assistant that indexes your work/files | well-trodden — *not novel alone* |
| Onboarding interview to initialize the KB | uncommon as a ritual |
| Recency-first sweep as importance prior | rare in products |
| Schema/ontology bootstrap from your content via proposer-critic loop | strong prior art, but enterprise/batch, not personal |
| Always-on, coverage-graded preamble | distinctive |
| Closed loop w/ bi-temporal consolidation on **Elasticsearch** | none wrap the full personal loop end-to-end |

**Read:** most retrieve-and-act layers don't bootstrap a schema from your content,
interview at onboarding, grade coverage, or consolidate with invalidation/decay.
person8's bootstrap+consolidation loop — including the **proposer-critic gate** —
targets personal-KB scale on **Google Cloud** + **Elastic**.

---

## 10 · What to actually build

```
  LOAD-BEARING (the scaffold)                ADDITIVE (per mission)    SKIP
  ───────────────────────────                ──────────────────────   ────────────────
  ▸ Cold-start chain                         ∘ subagents              ✗ filesystem
    genesis → sweep → bootstrap              ∘ hooks (callbacks)      ✗ Bash / git
    (custom MC renderer)                     ∘ skills                 ✗ slash commands
  ▸ Always-on preamble                       ∘ web search               (→ replaced by API)
    orient → before_model_callback
  ▸ Two-tier memory
    MemoryService + State(user:)
  ▸ Durable sessions
    DB SessionService
  ▸ Real tool suite (consent-scoped)
    work-surface MCP servers + creds
  ▸ Tool-gating
    plugins gate ⊃ validate_action
  ▸ CONSOLIDATION LAYER  ◀── the differentiator (BUILT · P2)
    merge + bi-temporal invalidation + decay,
    behind a proposer-critic gate
  ▸ Feedback edge
    usage→reinforce, gap→capture (closes the loop)
```

---

## 11 · Open forks & knobs

```
  RESOLVED
  ────────
  ✓ Fork A · real-tool reach  → consent-scoped via Genesis Q2 (work surfaces)
  ✓ Fork B · "model and grow" → emergent; confirmed by evidence-grounded Bootstrap
  ✓ Grounding wiring          → always-on before_model_callback (orient tool kept thin)
  ✓ Sweep boundedness         → RECENCY-BOUNDED budget; tail fills lazily
  ✓ "Enough content" trigger  → coverage crosses `sparse`
  ✓ Bootstrap scope           → SINGLE KB structure/ontology
  ✓ First loop-closing edge   → CONSOLIDATION (usage-feedback second)

  DEFERRED TO SPEC TIME
  ─────────────────────
  · Fork C — verify concrete 2.2.0 SessionService/MemoryService class names vs installed pkg
```

---

*§08–09 synthesizes published agent-memory research and product patterns; no external
product names are cited here.*
