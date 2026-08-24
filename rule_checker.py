"""
NetSage AI - Deterministic rule-based network configuration validator.

Inspects Cisco show-command output for baseline configuration errors using regex.
Pure Python standard library with optional pandas for batch CSV processing.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Iterable


@dataclass
class RuleFinding:
    rule_id: str
    severity: str
    message: str
    evidence: str


@dataclass
class CheckResult:
    case_id: str = ""
    findings: list[RuleFinding] = field(default_factory=list)
    passed: bool = True

    def add(self, rule_id: str, severity: str, message: str, evidence: str) -> None:
        self.findings.append(RuleFinding(rule_id, severity, message, evidence))
        self.passed = False


# ---------------------------------------------------------------------------
# Regex patterns for Cisco CLI parsing
# ---------------------------------------------------------------------------

IP_BRIEF_LINE = re.compile(
    r"^(?P<iface>\S+)\s+(?P<ip>\d+\.\d+\.\d+\.\d+|unassigned)\s+"
    r"(?P<method>\S+)\s+(?P<status>\S+\s+\S+)\s+(?P<proto>\S+)",
    re.MULTILINE,
)

ROUTE_LINE = re.compile(
    r"^(?P<prefix>\d+\.\d+\.\d+\.\d+)/(?P<mask>\d+)\s+"
    r"(?P<via>\S+)\s+(?P<iface>\S+)",
    re.MULTILINE,
)

DEFAULT_ROUTE = re.compile(
    r"^S\*?\s+(?:0\.0\.0\.0/0|0\.0\.0\.0)\s+\[\d+/\d+\]\s+via\s+(?P<gw>\S+)",
    re.MULTILINE,
)

VLAN_LINE = re.compile(r"^vlan\s+(?P<id>\d+)\s*$", re.MULTILINE | re.IGNORECASE)
VLAN_ACTIVE = re.compile(
    r"^VLAN\s+Name\s+Status\s+Ports\s*$|^----",
    re.MULTILINE | re.IGNORECASE,
)
VLAN_ENTRY = re.compile(
    r"^(?P<id>\d+)\s+(?P<name>\S+)\s+(?P<status>\w+)",
    re.MULTILINE,
)

IP_ADDR_LINE = re.compile(
    r"ip address (?P<ip>\d+\.\d+\.\d+\.\d+) (?P<mask>\d+\.\d+\.\d+\.\d+)",
    re.IGNORECASE,
)

GATEWAY_LINE = re.compile(
    r"(?:ip default-gateway|default-router)\s+(?P<gw>\d+\.\d+\.\d+\.\d+)",
    re.IGNORECASE,
)

DHCP_POOL = re.compile(
    r"network (?P<net>\d+\.\d+\.\d+\.\d+) (?P<mask>\d+\.\d+\.\d+\.\d+)",
    re.IGNORECASE,
)

TRUNK_ALLOWED = re.compile(
    r"switchport trunk allowed vlan (?P<vlans>.+)$",
    re.MULTILINE | re.IGNORECASE,
)

ACCESS_VLAN = re.compile(
    r"switchport access vlan (?P<vlan>\d+)",
    re.IGNORECASE,
)

SHUTDOWN_LINE = re.compile(r"^\s*shutdown\s*$", re.MULTILINE | re.IGNORECASE)
INTERFACE_BLOCK = re.compile(
    r"interface (?P<name>\S+)(?P<body>.*?)(?=^interface |\Z)",
    re.MULTILINE | re.DOTALL | re.IGNORECASE,
)


def mask_to_prefix(mask: str) -> int | None:
    """Convert dotted-decimal mask to prefix length."""
    try:
        parts = [int(o) for o in mask.split(".")]
        if len(parts) != 4:
            return None
        binary = "".join(f"{p:08b}" for p in parts)
        if "01" in binary:
            return None
        return binary.count("1")
    except ValueError:
        return None


def network_address(ip: str, prefix: int) -> str:
    """Return network address for ip/prefix."""
    octets = [int(o) for o in ip.split(".")]
    addr = int.from_bytes(bytes(octets), "big")
    mask = (0xFFFFFFFF << (32 - prefix)) & 0xFFFFFFFF
    net = addr & mask
    return ".".join(str((net >> (8 * i)) & 0xFF) for i in reversed(range(4)))


def check_duplicate_ips(text: str, result: CheckResult) -> None:
    """Detect duplicate IP assignments across interfaces."""
    seen: dict[str, str] = {}
    for match in IP_BRIEF_LINE.finditer(text):
        iface, ip = match.group("iface"), match.group("ip")
        if ip == "unassigned":
            continue
        if ip in seen:
            result.add(
                "DUPLICATE_IP",
                "critical",
                f"IP {ip} assigned to both {seen[ip]} and {iface}",
                match.group(0).strip(),
            )
        else:
            seen[ip] = iface

    for match in IP_ADDR_LINE.finditer(text):
        ip = match.group("ip")
        if ip in seen:
            result.add(
                "DUPLICATE_IP",
                "critical",
                f"Duplicate IP {ip} in running-config",
                match.group(0).strip(),
            )
        seen.setdefault(ip, "running-config")


def check_down_interfaces(text: str, result: CheckResult) -> None:
    """Flag administratively down or protocol-down interfaces."""
    for match in IP_BRIEF_LINE.finditer(text):
        iface = match.group("iface")
        status = match.group("status").lower()
        proto = match.group("proto").lower()
        if "administratively down" in status or status.strip() == "down":
            result.add(
                "INTERFACE_DOWN",
                "high",
                f"Interface {iface} is administratively down",
                match.group(0).strip(),
            )
        elif proto == "down" and "up" not in status:
            result.add(
                "INTERFACE_DOWN",
                "high",
                f"Interface {iface} line protocol is down",
                match.group(0).strip(),
            )

    for block in INTERFACE_BLOCK.finditer(text):
        name = block.group("name")
        body = block.group("body")
        if SHUTDOWN_LINE.search(body):
            if not re.search(r"!\s*$", body[:20]):
                result.add(
                    "INTERFACE_SHUTDOWN",
                    "high",
                    f"Interface {name} has shutdown in running-config",
                    f"interface {name}\n shutdown",
                )


def check_subnet_mismatch(text: str, result: CheckResult) -> None:
    """Detect inconsistent subnet masks on same network segment."""
    networks: dict[str, list[tuple[str, str]]] = {}
    for match in IP_ADDR_LINE.finditer(text):
        ip, mask = match.group("ip"), match.group("mask")
        prefix = mask_to_prefix(mask)
        if prefix is None:
            continue
        net = network_address(ip, prefix)
        networks.setdefault(net, []).append((ip, mask))

    for net, entries in networks.items():
        masks = {m for _, m in entries}
        if len(masks) > 1:
            result.add(
                "SUBNET_MISMATCH",
                "high",
                f"Inconsistent masks on network {net}: {masks}",
                "; ".join(f"{ip}/{mask}" for ip, mask in entries),
            )


def check_gateway_mismatch(text: str, result: CheckResult) -> None:
    """Compare default gateway against interface subnets."""
    interface_nets: list[tuple[str, str, int]] = []
    for match in IP_ADDR_LINE.finditer(text):
        ip, mask = match.group("ip"), match.group("mask")
        prefix = mask_to_prefix(mask)
        if prefix:
            interface_nets.append((ip, network_address(ip, prefix), prefix))

    gateways = [m.group("gw") for m in GATEWAY_LINE.finditer(text)]
    for gw in gateways:
        on_segment = False
        for ip, net, prefix in interface_nets:
            if network_address(gw, prefix) == net:
                on_segment = True
                break
        if interface_nets and not on_segment:
            result.add(
                "GATEWAY_MISMATCH",
                "high",
                f"Default gateway {gw} is not on any configured interface subnet",
                f"default-gateway {gw}",
            )


def check_missing_routes(text: str, result: CheckResult) -> None:
    """Flag absence of default route when multiple VLANs exist."""
    vlans = set(int(m.group("id")) for m in VLAN_LINE.finditer(text))
    vlans.update(int(m.group("id")) for m in VLAN_ENTRY.finditer(text) if m.group("id").isdigit())

    has_default = bool(DEFAULT_ROUTE.search(text))
    route_count = len(list(ROUTE_LINE.finditer(text)))

    if len(vlans) > 1 and route_count == 0 and "show ip route" in text.lower():
        result.add(
            "MISSING_ROUTE",
            "high",
            "Multiple VLANs configured but no routes in routing table",
            "show ip route returned no entries",
        )

    if len(vlans) > 1 and not has_default and "0.0.0.0" not in text:
        if re.search(r"ip route|router (?:ospf|eigrp|rip)", text, re.IGNORECASE):
            pass  # static or dynamic routing configured
        elif "show ip route" in text.lower() and route_count < len(vlans):
            result.add(
                "MISSING_ROUTE",
                "medium",
                "Inter-VLAN routing may be incomplete; no default or inter-VLAN routes found",
                f"VLANs: {sorted(vlans)}, routes: {route_count}",
            )


def check_missing_vlans(text: str, result: CheckResult) -> None:
    """Detect access VLANs or trunk allowed VLANs not defined in VLAN database."""
    defined = set(int(m.group("id")) for m in VLAN_LINE.finditer(text))
    for m in VLAN_ENTRY.finditer(text):
        if m.group("id").isdigit():
            defined.add(int(m.group("id")))

    referenced: set[int] = set()
    for m in ACCESS_VLAN.finditer(text):
        referenced.add(int(m.group("vlan")))
    for m in TRUNK_ALLOWED.finditer(text):
        vlan_str = m.group("vlans").strip()
        if vlan_str.lower() == "all":
            continue
        for part in vlan_str.replace(" ", "").split(","):
            if "-" in part:
                start, end = part.split("-", 1)
                referenced.update(range(int(start), int(end) + 1))
            elif part.isdigit():
                referenced.add(int(part))

    missing = referenced - defined
    if missing and defined:
        for vid in sorted(missing):
            result.add(
                "MISSING_VLAN",
                "high",
                f"VLAN {vid} referenced on switchport but not defined in VLAN database",
                f"Referenced VLANs: {sorted(referenced)}, defined: {sorted(defined)}",
            )


def check_dhcp_pool_mismatch(text: str, result: CheckResult) -> None:
    """Verify DHCP pool network matches interface IP subnet."""
    pools = [(m.group("net"), m.group("mask")) for m in DHCP_POOL.finditer(text)]
    ifaces = [(m.group("ip"), m.group("mask")) for m in IP_ADDR_LINE.finditer(text)]

    for pool_net, pool_mask in pools:
        prefix = mask_to_prefix(pool_mask)
        if prefix is None:
            continue
        pool_network = network_address(pool_net, prefix)
        match_found = False
        for if_ip, if_mask in ifaces:
            if_prefix = mask_to_prefix(if_mask)
            if if_prefix and network_address(if_ip, if_prefix) == pool_network:
                match_found = True
                break
        if ifaces and not match_found:
            result.add(
                "DHCP_POOL_MISMATCH",
                "high",
                f"DHCP pool network {pool_net} {pool_mask} does not match any interface subnet",
                f"network {pool_net} {pool_mask}",
            )


def run_all_checks(text: str, case_id: str = "") -> CheckResult:
    """Execute all deterministic rules against show-command text."""
    result = CheckResult(case_id=case_id)
    check_duplicate_ips(text, result)
    check_down_interfaces(text, result)
    check_subnet_mismatch(text, result)
    check_gateway_mismatch(text, result)
    check_missing_routes(text, result)
    check_missing_vlans(text, result)
    check_dhcp_pool_mismatch(text, result)
    return result


def format_report(result: CheckResult) -> str:
    """Human-readable report string."""
    lines = [f"Rule Check Report — case: {result.case_id or 'manual input'}"]
    lines.append(f"Status: {'PASS' if result.passed else 'FAIL'}")
    lines.append(f"Findings: {len(result.findings)}")
    for f in result.findings:
        lines.append(f"  [{f.severity.upper()}] {f.rule_id}: {f.message}")
        lines.append(f"    Evidence: {f.evidence}")
    return "\n".join(lines)


def check_from_file(path: Path) -> CheckResult:
    text = path.read_text(encoding="utf-8")
    return run_all_checks(text, case_id=path.stem)


def batch_check_cases(cases_csv: Path) -> list[CheckResult]:
    results = []
    with cases_csv.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            text = row.get("show_outputs", "")
            results.append(run_all_checks(text, case_id=row.get("case_id", "")))
    return results


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="NetSage AI deterministic rule checker")
    parser.add_argument("input", nargs="?", help="Show-command text file or cases.csv")
    parser.add_argument("--batch", action="store_true", help="Process cases.csv batch mode")
    parser.add_argument("--json", action="store_true", help="Output JSON instead of text")
    args = parser.parse_args(list(argv) if argv is not None else None)

    if not args.input:
        sample = """
Router# show ip interface brief
Interface              IP-Address      OK? Method Status                Protocol
GigabitEthernet0/0     192.168.10.1    YES manual up                    up
GigabitEthernet0/1     192.168.10.1    YES manual up                    up
Vlan10                 192.168.20.1    YES manual administratively down down
"""
        result = run_all_checks(sample, case_id="demo")
        print(format_report(result))
        return 0 if result.passed else 1

    path = Path(args.input)
    if args.batch or path.suffix.lower() == ".csv":
        results = batch_check_cases(path)
        if args.json:
            print(json.dumps([asdict(r) for r in results], indent=2))
        else:
            for r in results:
                print(format_report(r))
                print("-" * 60)
        failed = sum(1 for r in results if not r.passed)
        print(f"\nBatch summary: {len(results)} cases, {failed} with findings")
        return 0
    else:
        result = check_from_file(path)
        if args.json:
            print(json.dumps(asdict(result), indent=2))
        else:
            print(format_report(result))
        return 0 if result.passed else 1


if __name__ == "__main__":
    sys.exit(main())
