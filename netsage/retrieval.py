"""Retrieval over past lab cases (RAG knowledge base).

Design decisions (interview-defensible):
- One case = one chunk. Cases are structured symptom->fault records;
  splitting a case would break the symptom/cause link the embedding
  (or TF-IDF vector) needs to capture.
- Default retriever is a dependency-free TF-IDF cosine implementation so
  the project runs offline, in CI, and in a demo with no API key. It is
  also the honest baseline any embedding retriever must beat in eval.
- Embedding/Chroma retrieval sits behind the same interface
  (`CaseRetriever`) and is enabled only when deps + key are present.
  Chroma was chosen over FAISS in the plan for persistence + metadata
  filters; FAISS wins on raw speed/no-server. The interface keeps that
  swap a one-class change.
"""
from __future__ import annotations

import csv
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

TOKEN_RE = re.compile(r"[a-z0-9]+(?:\.[0-9]+)*")


def tokenize(text: str) -> list[str]:
    return TOKEN_RE.findall(text.lower())


@dataclass
class Case:
    case_id: str
    symptom: str
    topology_notes: str = ""
    show_outputs: str = ""
    expected_fault: str = ""
    osi_layer: str = ""
    concept: str = ""
    severity: str = ""

    @property
    def chunk_text(self) -> str:
        """Text that gets indexed. Metadata (concept/severity) stays out."""
        # expected_fault deliberately excluded: it is the label we retrieve,
        # indexing it would leak answer vocabulary into similarity scores.
        return (
            f"Symptoms: {self.symptom} | Topology: {self.topology_notes} "
            f"| Show outputs: {self.show_outputs}"
        )

    @property
    def query_text(self) -> str:
        """What a new problem looks like: observable fields only."""
        return f"{self.symptom} {self.topology_notes} {self.show_outputs}"


def load_cases(csv_path: str | Path) -> list[Case]:
    with open(csv_path, newline="", encoding="utf-8") as fh:
        rows = csv.DictReader(fh)
        return [
            Case(
                case_id=row.get("case_id", ""),
                symptom=row.get("symptom", ""),
                topology_notes=row.get("topology_notes", ""),
                show_outputs=row.get("show_outputs", ""),
                expected_fault=row.get("expected_fault", ""),
                osi_layer=row.get("osi_layer", ""),
                concept=row.get("concept", ""),
                severity=row.get("severity", ""),
            )
            for row in rows
        ]


class CaseRetriever(Protocol):
    def search(self, query: str, k: int = 3) -> list[dict]:
        ...


class TfidfRetriever:
    """Pure-Python TF-IDF cosine retriever (offline baseline)."""

    def __init__(self, cases: list[Case]):
        self.cases = cases
        docs = [tokenize(c.chunk_text) for c in cases]
        df: Counter[str] = Counter()
        for doc in docs:
            df.update(set(doc))
        n = max(len(docs), 1)
        self.idf = {t: math.log((n + 1) / (c + 1)) + 1.0 for t, c in df.items()}
        self.vectors = [self._vectorize(doc) for doc in docs]

    def _vectorize(self, tokens: list[str]) -> dict[str, float]:
        tf = Counter(tokens)
        vec = {t: (1 + math.log(c)) * self.idf.get(t, 1.0) for t, c in tf.items()}
        norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
        return {t: v / norm for t, v in vec.items()}

    def search(self, query: str, k: int = 3) -> list[dict]:
        qvec = self._vectorize(tokenize(query))
        scored = []
        for case, vec in zip(self.cases, self.vectors):
            score = sum(qvec.get(t, 0.0) * w for t, w in vec.items())
            scored.append((score, case))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [
            {
                "case_id": case.case_id,
                "score": round(score, 4),
                "symptom": case.symptom,
                "expected_fault": case.expected_fault,
                "concept": case.concept,
                "osi_layer": case.osi_layer,
            }
            for score, case in scored[:k]
            if score > 0
        ]
