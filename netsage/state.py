"""Typed state + diagnosis schema for NetSage.

State is the single dict that flows through every node. Keeping it typed
(TypedDict) gives editor/CI checking without runtime cost, and the trace
list uses an append reducer so parallel/branching nodes never overwrite
each other's audit entries.
"""
from __future__ import annotations

import operator
from dataclasses import asdict, dataclass, field
from typing import Annotated, Any, TypedDict


@dataclass
class Diagnosis:
    """Structured diagnosis contract. LLM output must validate against this."""

    root_cause: str
    evidence: list[str] = field(default_factory=list)
    suggested_fix: str = ""
    confidence: float = 0.0  # 0..1
    source: str = "template"  # template | llm | rules-only

    def validate(self) -> "Diagnosis":
        if not self.root_cause.strip():
            raise ValueError("root_cause must be non-empty")
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError("confidence must be in [0, 1]")
        return self

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Diagnosis":
        return cls(
            root_cause=str(data.get("root_cause", "")),
            evidence=[str(e) for e in data.get("evidence", [])],
            suggested_fix=str(data.get("suggested_fix", "")),
            confidence=float(data.get("confidence", 0.0)),
            source=str(data.get("source", "llm")),
        ).validate()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class NetSageState(TypedDict, total=False):
    raw_input: str
    parsed: dict[str, Any]
    retrieved_cases: list[dict[str, Any]]
    rule_results: list[dict[str, Any]]
    diagnosis: dict[str, Any]
    confidence: float
    needs_human_review: bool
    human_decision: str  # approve | edit | reject
    human_root_cause: str
    log_entry: dict[str, Any]
    trace: Annotated[list[str], operator.add]
