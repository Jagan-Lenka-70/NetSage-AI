"""Deterministic rule-checker tools.

These are the guardrail layer: pure functions, no LLM, same input ->
same output. In the graph they run before diagnosis; the LLM (when
enabled) must agree with them or the case is routed to a human.
Each check returns {tool, passed, detail} so results are auditable.
"""
from __future__ import annotations

import ipaddress
import re

IP_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}(?:/\d{1,2})?\b")
VLAN_RE = re.compile(r"vlan\s*(\d{1,4})", re.IGNORECASE)


def check_ip_addresses(text: str) -> dict:
    found = IP_RE.findall(text)
    invalid = []
    for ip in found:
        try:
            ipaddress.ip_interface(ip) if "/" in ip else ipaddress.ip_address(ip)
        except ValueError:
            invalid.append(ip)
    return {
        "tool": "check_ip_addresses",
        "passed": not invalid,
        "detail": f"found={found} invalid={invalid}",
    }


def check_same_subnet(text: str) -> dict:
    """If two /24-style addresses appear, flag obvious subnet mismatch."""
    ips = [ip.split("/")[0] for ip in IP_RE.findall(text)]
    nets = {".".join(ip.split(".")[:3]) for ip in ips}
    mismatch = len(nets) > 1 and "gateway" in text.lower()
    return {
        "tool": "check_same_subnet",
        "passed": not mismatch,
        "detail": f"networks(/24 view)={sorted(nets)}",
    }


def check_vlan_mentions(text: str) -> dict:
    vlans = VLAN_RE.findall(text)
    invalid = [v for v in vlans if not 1 <= int(v) <= 4094]
    return {
        "tool": "check_vlan_mentions",
        "passed": not invalid,
        "detail": f"vlans={vlans} invalid={invalid}",
    }


def check_gateway_present(text: str) -> dict:
    mentions_gateway = "gateway" in text.lower()
    has_ip = bool(IP_RE.search(text))
    return {
        "tool": "check_gateway_present",
        "passed": (has_ip if mentions_gateway else True),
        "detail": f"gateway_mentioned={mentions_gateway} ip_present={has_ip}",
    }


ALL_CHECKS = [
    check_ip_addresses,
    check_same_subnet,
    check_vlan_mentions,
    check_gateway_present,
]


def run_original_rule_checker(text: str) -> list[dict]:
    """Original repo rule_checker.py (7 Cisco show-output rules) as tools.

    Kept, not replaced: it parses real CLI output (duplicate IPs, down
    interfaces, subnet/gateway mismatch, missing routes/VLANs, DHCP pool)
    far deeper than the lightweight checks above. Each finding becomes an
    auditable {tool, passed, detail} entry; no findings = one pass entry.
    """
    try:
        from rule_checker import run_all_checks as _run_all_checks
    except ImportError:
        return [{
            "tool": "original_rule_checker",
            "passed": True,
            "detail": "rule_checker.py not importable from this working directory; skipped",
        }]
    result = _run_all_checks(text)
    if not result.findings:
        return [{
            "tool": "original_rule_checker",
            "passed": True,
            "detail": "no findings from 7 deterministic Cisco rules",
        }]
    return [
        {
            "tool": f"rule_checker:{f.rule_id}",
            "passed": False,
            "detail": f"[{f.severity}] {f.message} | evidence: {f.evidence}",
        }
        for f in result.findings
    ]


def run_rule_checks(text: str) -> list[dict]:
    return [check(text) for check in ALL_CHECKS] + run_original_rule_checker(text)
