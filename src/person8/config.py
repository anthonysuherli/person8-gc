"""Environment-driven settings.

Secrets and infra come from the environment (.env in dev). Keep this the single
read point for config — don't scatter os.getenv across the codebase.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    model: str
    elastic_mcp_url: str
    elastic_api_key: str
    elasticsearch_url: str
    elasticsearch_api_key: str
    emails_index: str
    profiles_index: str
    synopsis_index: str
    findings_index: str
    # preamble banding knobs (rank-based; see preamble.py)
    band1_size: int
    band2_size: int
    top_k: int
    rich_hit_count: int
    # consolidation: novelty threshold for the importance/dedup write-gate
    consolidation_tau: float
    # ranking-time recency decay (Weibull): halflife in days (0 = off), shape k
    decay_halflife: float
    decay_shape: float
    # consolidation proposer-critic gate (off => single-LLM proposer commits directly)
    consolidation_critic: bool
    session_service_uri: str
    # enrichment loop (dark by default): gap -> dependency DAG -> learn online
    enrich_enabled: bool
    enrich_significance: bool
    enrich_significance_threshold: float
    enrich_max_nodes: int
    enrich_max_depth: int
    enrich_research_model: str
    # eval harness knobs (memory-eval pipeline)
    eval_n: int
    eval_seed: int
    eval_arms: str
    eval_judge_model: str
    eval_dataset_path: str
    # consolidation entity-aware candidate scan (arm-3 lever; dark by default)
    consolidation_entity_scan: bool
    # KG schema: Toulmin-gated wizard
    schema_index: str
    schema_toulmin_threshold: float
    schema_max_iterations: int
    # document ingestion (onboarding sweep): recency-bounded caps
    documents_index: str
    ingest_max_files: int
    ingest_max_bytes: int
    # cloud graph registry + bridge
    graph_registry: str
    bridge_max_findings: int
    # study loop (dark by default)
    study_enabled: bool
    study_max_phases: int
    study_max_nodes: int

    @classmethod
    def from_env(cls) -> "Settings":
        g = os.environ.get
        return cls(
            model=g("PERSON8_MODEL", "gemini-3.1-pro-preview"),
            elastic_mcp_url=g("ELASTIC_MCP_URL", ""),
            elastic_api_key=g("ELASTIC_API_KEY", ""),
            elasticsearch_url=g("ELASTICSEARCH_URL", ""),
            elasticsearch_api_key=g("ELASTICSEARCH_API_KEY", ""),
            emails_index=g("PERSON8_EMAILS_INDEX", "person8-emails"),
            profiles_index=g("PERSON8_PROFILES_INDEX", "person8-profiles"),
            synopsis_index=g("PERSON8_SYNOPSIS_INDEX", "person8-synopsis"),
            findings_index=g("PERSON8_FINDINGS_INDEX", "person8-findings"),
            band1_size=int(g("PERSON8_BAND1_SIZE", "3")),
            band2_size=int(g("PERSON8_BAND2_SIZE", "4")),
            top_k=int(g("PERSON8_TOP_K", "12")),
            rich_hit_count=int(g("PERSON8_RICH_HIT_COUNT", "3")),
            consolidation_tau=float(g("PERSON8_CONSOLIDATION_TAU", "0.15")),
            decay_halflife=float(g("PERSON8_DECAY_HALFLIFE", "0")),
            decay_shape=float(g("PERSON8_DECAY_SHAPE", "0.5")),
            consolidation_critic=g("PERSON8_CONSOLIDATION_CRITIC", "").lower() in ("1", "true", "yes"),
            session_service_uri=g("PERSON8_SESSION_SERVICE_URI", ""),
            enrich_enabled=g("PERSON8_ENRICH_ENABLED", "").lower() in ("1", "true", "yes"),
            enrich_significance=g("PERSON8_ENRICH_SIGNIFICANCE", "").lower() in ("1", "true", "yes"),
            enrich_significance_threshold=float(g("PERSON8_ENRICH_SIGNIFICANCE_THRESHOLD", "0.5")),
            enrich_max_nodes=int(g("PERSON8_ENRICH_MAX_NODES", "6")),
            enrich_max_depth=int(g("PERSON8_ENRICH_MAX_DEPTH", "3")),
            enrich_research_model=g("PERSON8_ENRICH_RESEARCH_MODEL", "gemini-3-flash-preview"),
            eval_n=int(g("PERSON8_EVAL_N", "80")),
            eval_seed=int(g("PERSON8_EVAL_SEED", "7")),
            eval_arms=g("PERSON8_EVAL_ARMS", "1,2,3"),
            eval_judge_model=g("PERSON8_EVAL_JUDGE_MODEL", "") or g("PERSON8_MODEL", "gemini-3.1-pro-preview"),
            eval_dataset_path=g("PERSON8_EVAL_DATASET_PATH", ""),
            consolidation_entity_scan=g("PERSON8_CONSOLIDATION_ENTITY_SCAN", "").lower() in ("1", "true", "yes"),
            schema_index=g("PERSON8_SCHEMA_INDEX", "person8-schemas"),
            schema_toulmin_threshold=float(g("PERSON8_SCHEMA_TOULMIN_THRESHOLD", "0.7")),
            schema_max_iterations=int(g("PERSON8_SCHEMA_MAX_ITERATIONS", "3")),
            documents_index=g("PERSON8_DOCUMENTS_INDEX", "person8-documents"),
            ingest_max_files=int(g("PERSON8_INGEST_MAX_FILES", "200")),
            ingest_max_bytes=int(g("PERSON8_INGEST_MAX_BYTES", "50000")),
            graph_registry=g("PERSON8_GRAPH_REGISTRY",
                             "https://storage.googleapis.com/person8-graphs"),
            bridge_max_findings=int(g("PERSON8_BRIDGE_MAX_FINDINGS", "10")),
            study_enabled=g("PERSON8_STUDY_ENABLED", "").lower() in ("1", "true", "yes"),
            study_max_phases=int(g("PERSON8_STUDY_MAX_PHASES", "4")),
            study_max_nodes=int(g("PERSON8_STUDY_MAX_NODES", "12")),
        )


settings = Settings.from_env()
