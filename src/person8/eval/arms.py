"""The three ablation arms as declarative consolidation policies. Pure.

Only the consolidation policy varies across arms; extraction, ingest order, the
grounded answer, and the judge are identical (spec §3).
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ArmConfig:
    key: str
    name: str
    consolidate_enabled: bool   # arm 1 (append-only) = False
    entity_scan: bool           # arm 3 (entity-aware) = True


ARMS: dict[str, ArmConfig] = {
    "1": ArmConfig("1", "append-only", consolidate_enabled=False, entity_scan=False),
    "2": ArmConfig("2", "as-coded", consolidate_enabled=True, entity_scan=False),
    "3": ArmConfig("3", "entity-aware", consolidate_enabled=True, entity_scan=True),
}


def parse_arms(spec: str) -> list[ArmConfig]:
    """Parse "1,2,3" → ordered, de-duplicated ArmConfigs. Raises on unknown key."""
    out: list[ArmConfig] = []
    seen: set[str] = set()
    for raw in spec.split(","):
        key = raw.strip()
        if not key or key in seen:
            continue
        if key not in ARMS:
            raise ValueError(f"unknown arm {key!r}; known: {sorted(ARMS)}")
        seen.add(key)
        out.append(ARMS[key])
    return out
