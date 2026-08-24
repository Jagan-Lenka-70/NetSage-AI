"""
NetSage AI — Diagnosis engine.

Rule checking, AI API calls, and human review pipeline backed by database.py.
"""

from __future__ import annotations

import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

from database import get_db
from rule_checker import CheckResult, format_report, run_all_checks

load_dotenv()

ROOT = Path(__file__).parent
PROMPT_FILE = ROOT / "diagnose_prompt.md"


def build_user_prompt(
    case_id: str,
    symptom: str,
    topology: str,
    show_outputs: str,
    rule_findings: CheckResult | None = None,
) -> str:
    findings_text = "None"
    if rule_findings and rule_findings.findings:
        lines = [f"- [{f.rule_id}] {f.message}" for f in rule_findings.findings]
        findings_text = "\n".join(lines)

    return (
        f"CASE ID: {case_id}\n"
        f"SYMPTOM: {symptom}\n"
        f"TOPOLOGY: {topology}\n\n"
        f"SHOW-COMMAND OUTPUT:\n{show_outputs}\n\n"
        f"DETERMINISTIC RULE CHECKER FINDINGS (if any):\n{findings_text}\n\n"
        "Analyze the above and return JSON matching the schema. "
        "Reference only evidence present in the show output."
    )


def load_system_prompt() -> str:
    if not PROMPT_FILE.exists():
        return (
            "You are NetSage AI. Return JSON with root_cause, confidence, "
            "evidence, next_command, fix_steps."
        )
    text = PROMPT_FILE.read_text(encoding="utf-8")
    match = re.search(r"## System Prompt\s+```\s*(.*?)```", text, re.DOTALL)
    return match.group(1).strip() if match else text[:2000]


def parse_ai_response(raw: str) -> dict:
    raw = raw.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", raw, re.DOTALL)
    if fence:
        raw = fence.group(1).strip()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        start = raw.find("{")
        end = raw.rfind("}") + 1
        if start >= 0 and end > start:
            return json.loads(raw[start:end])
        raise ValueError(f"Could not parse AI response as JSON: {raw[:200]}")


def call_ai_diagnosis(
    case_id: str,
    symptom: str,
    topology: str,
    show_outputs: str,
    rule_result: CheckResult | None = None,
) -> dict:
    api_key = os.getenv("OPENAI_API_KEY", "")
    model = os.getenv("NETSAGE_MODEL", "gpt-4o-mini")
    user_prompt = build_user_prompt(case_id, symptom, topology, show_outputs, rule_result)
    system_prompt = load_system_prompt()

    if not api_key:
        return _heuristic_diagnosis(show_outputs, rule_result)

    try:
        from openai import OpenAI

        client = OpenAI(api_key=api_key)
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.2,
            response_format={"type": "json_object"},
        )
        content = response.choices[0].message.content or "{}"
        return parse_ai_response(content)
    except Exception as exc:
        return {
            "root_cause": f"AI API call failed: {exc}. Using rule-checker hints only.",
            "confidence": 0.3,
            "evidence": [f.message for f in (rule_result.findings if rule_result else [])][:3],
            "next_command": "show running-config",
            "fix_steps": ["Review rule checker findings manually", "Re-run with valid API key"],
            "_api_error": str(exc),
        }


def _heuristic_diagnosis(show_outputs: str, rule_result: CheckResult | None) -> dict:
    evidence: list[str] = []
    root = "Insufficient data for automated diagnosis."
    confidence = 0.4
    next_cmd = "show running-config"
    fixes = ["Configure OPENAI_API_KEY in .env for full AI diagnosis"]

    if rule_result and rule_result.findings:
        top = rule_result.findings[0]
        root = top.message
        evidence = [top.evidence]
        confidence = 0.75
        next_cmd = "show ip interface brief"
        rule_fixes = {
            "DUPLICATE_IP": ["Identify conflicting interfaces", "Assign unique IPs", "no shutdown if needed"],
            "INTERFACE_DOWN": ["configure terminal", "interface <name>", "no shutdown"],
            "MISSING_VLAN": ["configure terminal", "vlan <id>", "name <description>"],
            "GATEWAY_MISMATCH": ["Correct default-router or ip default-gateway to match SVI IP"],
            "MISSING_ROUTE": ["Add static route or enable routing protocol for inter-VLAN"],
            "SUBNET_MISMATCH": ["Align subnet masks on all devices in segment"],
            "DHCP_POOL_MISMATCH": ["Adjust DHCP pool network to match interface subnet"],
        }
        fixes = rule_fixes.get(top.rule_id, fixes)

    return {
        "root_cause": root,
        "confidence": confidence,
        "evidence": evidence,
        "next_command": next_cmd,
        "fix_steps": fixes,
        "_mode": "heuristic_fallback",
    }


def load_cases(concept: str | None = None) -> list[dict]:
    return get_db().list_cases(concept=concept)


def get_case(case_id: str) -> dict | None:
    return get_db().get_case(case_id)


def run_diagnosis_pipeline(
    case_id: str,
    symptom: str,
    topology: str,
    show_outputs: str,
    concept: str = "",
    severity: str = "medium",
    expected_fault: str = "",
) -> dict:
    rule_result = run_all_checks(show_outputs, case_id=case_id)
    ai_result = call_ai_diagnosis(case_id, symptom, topology, show_outputs, rule_result)

    session = {
        "session_id": str(uuid.uuid4())[:12],
        "case_id": case_id,
        "symptom": symptom,
        "topology_notes": topology,
        "concept": concept,
        "severity": severity,
        "expected_fault": expected_fault,
        "show_outputs": show_outputs,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "rule_check": {
            "passed": rule_result.passed,
            "report": format_report(rule_result),
            "findings": [
                {
                    "rule_id": f.rule_id,
                    "severity": f.severity,
                    "message": f.message,
                    "evidence": f.evidence,
                }
                for f in rule_result.findings
            ],
        },
        "ai_diagnosis": ai_result,
        "review_action": None,
        "human_root_cause": None,
        "reviewer_notes": None,
    }
    return session


def submit_review(
    session: dict,
    action: str,
    human_root_cause: str = "",
    reviewer_notes: str = "",
    correction_reason: str = "",
) -> dict:
    db = get_db()
    action = action.lower()
    session["review_action"] = action
    session["human_root_cause"] = human_root_cause or session["ai_diagnosis"].get("root_cause", "")
    session["reviewer_notes"] = reviewer_notes
    session["correction_reason"] = correction_reason
    session["reviewed_at"] = datetime.now(timezone.utc).isoformat()

    session_id = db.save_session(session)

    review_record = {
        "session_id": session_id,
        "case_id": session.get("case_id", ""),
        "symptom": session.get("symptom", ""),
        "ai_root_cause": session["ai_diagnosis"].get("root_cause", ""),
        "ai_osi_layer": session["ai_diagnosis"].get("osi_layer", ""),
        "ai_confidence": session["ai_diagnosis"].get("confidence", 0),
        "review_action": action,
        "human_root_cause": human_root_cause,
        "correction_reason": correction_reason or ("human override" if action == "rejected" else ""),
        "concept": session.get("concept", ""),
        "severity": session.get("severity", ""),
        "reviewer_notes": reviewer_notes,
    }
    db.save_review(review_record)
    return session
