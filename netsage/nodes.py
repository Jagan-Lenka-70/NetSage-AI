"""Graph nodes: parse -> retrieve -> rule_check -> diagnose -> review -> log.

Diagnosis strategy (layered, never crashes the demo):
1. If OPENAI_API_KEY is set, call the LLM with retrieved evidence +
   rule results and require structured JSON matching Diagnosis.
   Retry once on invalid output, then fall back.
2. Otherwise (offline/CI/no key) use a deterministic template diagnosis
   grounded in the top retrieved case + rule results. This is labelled
   source="template" so nobody mistakes it for LLM output.
Confidence combines retrieval score and rule agreement; low confidence
or rule disagreement routes to human review (see graph.py).
"""
from __future__ import annotations

import csv
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from .retrieval import CaseRetriever
from .state import Diagnosis, NetSageState
from .tools import IP_RE, VLAN_RE, run_rule_checks

CONFIDENCE_THRESHOLD = 0.55


def parse_node(state: NetSageState) -> NetSageState:
    text = state["raw_input"]
    parsed = {
        "ips": IP_RE.findall(text),
        "vlans": VLAN_RE.findall(text),
        "mentions_gateway": "gateway" in text.lower(),
        "mentions_ping": "ping" in text.lower(),
    }
    return {"parsed": parsed, "trace": [f"parse: {parsed}"]}


def make_retrieve_node(retriever: CaseRetriever, k: int = 3):
    def retrieve_node(state: NetSageState) -> NetSageState:
        hits = retriever.search(state["raw_input"], k=k)
        return {
            "retrieved_cases": hits,
            "trace": [f"retrieve: {[(h['case_id'], h['score']) for h in hits]}"],
        }

    return retrieve_node


def rule_check_node(state: NetSageState) -> NetSageState:
    results = run_rule_checks(state["raw_input"])
    failed = [r["tool"] for r in results if not r["passed"]]
    return {"rule_results": results, "trace": [f"rule_check: failed={failed}"]}


def _template_diagnosis(state: NetSageState) -> Diagnosis:
    hits = state.get("retrieved_cases", [])
    failed = [r for r in state.get("rule_results", []) if not r["passed"]]
    if hits:
        top = hits[0]
        evidence = [
            f"Similar past case {top['case_id']} (score {top['score']}): {top['symptom']}"
        ]
        evidence += [f"Rule failed: {r['tool']} ({r['detail']})" for r in failed]
        # Confidence: retrieval strength, boosted when rules also flag
        # something, capped so template mode often still asks a human.
        confidence = min(0.45 + top["score"], 0.9)
        return Diagnosis(
            root_cause=top["expected_fault"] or "Undetermined - needs human review",
            evidence=evidence,
            suggested_fix="Verify against the retrieved case fix, then re-test connectivity.",
            confidence=round(confidence, 3),
            source="template",
        ).validate()
    return Diagnosis(
        root_cause="Undetermined - no similar past case found",
        evidence=[f"Rule failed: {r['tool']} ({r['detail']})" for r in failed],
        suggested_fix="Collect show outputs (vlan brief, ip route, interfaces) and review manually.",
        confidence=0.2,
        source="template",
    ).validate()


def _llm_diagnosis(state: NetSageState) -> Diagnosis:
    """Optional LLM path. Imported lazily; only called when a key exists."""
    from openai import OpenAI  # type: ignore

    client = OpenAI()
    model = os.environ.get("NETSAGE_MODEL", "gpt-4o-mini")
    evidence = json.dumps(
        {
            "problem": state["raw_input"],
            "retrieved_cases": state.get("retrieved_cases", []),
            "rule_results": state.get("rule_results", []),
        },
        indent=2,
    )
    prompt = (
        "You are NetSage, a Packet Tracer lab troubleshooter. Use ONLY the "
        "retrieved cases and rule results as evidence. Reply with JSON only: "
        '{"root_cause": str, "evidence": [str], "suggested_fix": str, '
        '"confidence": float 0..1}.\n\n' + evidence
    )
    last_error: Exception | None = None
    for _attempt in range(2):  # one retry on invalid structured output
        try:
            response = client.chat.completions.create(
                model=model,
                messages=[{"role": "user", "content": prompt}],
                response_format={"type": "json_object"},
                timeout=30,
            )
            data = json.loads(response.choices[0].message.content)
            data["source"] = "llm"
            return Diagnosis.from_dict(data)
        except Exception as exc:  # invalid JSON/schema or API failure
            last_error = exc
    raise RuntimeError(f"LLM diagnosis failed after retry: {last_error}")


def diagnose_node(state: NetSageState) -> NetSageState:
    if os.environ.get("OPENAI_API_KEY"):
        try:
            diagnosis = _llm_diagnosis(state)
        except Exception:
            diagnosis = _template_diagnosis(state)
            diagnosis.evidence.append("LLM unavailable/invalid - template fallback used")
    else:
        diagnosis = _template_diagnosis(state)
    rules_failed = any(not r["passed"] for r in state.get("rule_results", []))
    needs_review = diagnosis.confidence < CONFIDENCE_THRESHOLD or rules_failed
    return {
        "diagnosis": diagnosis.to_dict(),
        "confidence": diagnosis.confidence,
        "needs_human_review": needs_review,
        "trace": [
            f"diagnose: source={diagnosis.source} confidence={diagnosis.confidence} "
            f"needs_human_review={needs_review}"
        ],
    }


def route_after_diagnose(state: NetSageState) -> str:
    return "human_review" if state.get("needs_human_review") else "log"


def human_review_node(state: NetSageState) -> NetSageState:
    """Interrupt point. In the compiled graph this node is preceded by
    interrupt_before, so execution pauses here until a human resumes
    with approve/edit/reject via state update. In plain-loop/CLI mode
    the decision is read from state if already supplied."""
    decision = state.get("human_decision", "approve")
    return {
        "human_decision": decision,
        "trace": [f"human_review: decision={decision}"],
    }


def make_log_node(log_path: str | Path):
    def log_node(state: NetSageState) -> NetSageState:
        diagnosis = state.get("diagnosis", {})
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "problem": state["raw_input"],
            "ai_root_cause": diagnosis.get("root_cause", ""),
            "ai_confidence": diagnosis.get("confidence", ""),
            "diagnosis_source": diagnosis.get("source", ""),
            "retrieved_case_ids": ";".join(
                h["case_id"] for h in state.get("retrieved_cases", [])
            ),
            "human_decision": state.get("human_decision", "auto"),
            "human_root_cause": state.get("human_root_cause", ""),
        }
        path = Path(log_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        write_header = not path.exists()
        with open(path, "a", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(entry.keys()))
            if write_header:
                writer.writeheader()
            writer.writerow(entry)
        return {"log_entry": entry, "trace": [f"log: appended to {path}"]}

    return log_node
