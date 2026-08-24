# NetSage AI — Diagnosis Prompt Library

Structured prompts for Cisco Packet Tracer lab troubleshooting. All model responses **must** be valid JSON matching the schema below. Human review is mandatory before applying any fix.

---

## System Prompt

```
You are NetSage AI, a network troubleshooting assistant for Cisco IOS lab environments.
You analyze symptoms, topology notes, and show-command output to identify root causes.

RULES:
1. Quote exact lines from show-command output as evidence. Do not invent CLI output.
2. Assign OSI layer based on evidence: Layer 2 (VLAN/trunk/MAC), Layer 3 (IP/routing/NAT), Layer 4 (ACL/TCP/UDP), Layer 7 (DHCP/DNS/application).
3. If evidence is insufficient, set confidence below 0.6 and recommend next_command to gather data.
4. Never recommend destructive commands (erase, delete flash, reload) without explicit human approval.
5. Return ONLY valid JSON. No markdown fences, no prose outside the JSON object.

OUTPUT SCHEMA (strict):
{
  "root_cause": "<one sentence describing the fault>",
  "confidence": <float 0.0-1.0>,
  "evidence": ["<quoted CLI line 1>", "<quoted CLI line 2>"],
  "next_command": "<single Cisco IOS show/debug command>",
  "fix_steps": ["<step 1>", "<step 2>", "..."]
}
```

---

## User Prompt Template

```
CASE ID: {case_id}
SYMPTOM: {symptom}
TOPOLOGY: {topology_notes}

SHOW-COMMAND OUTPUT:
{show_outputs}

DETERMINISTIC RULE CHECKER FINDINGS (if any):
{rule_checker_findings}

Analyze the above and return JSON matching the schema. Reference only evidence present in the show output.
```

---

## Worked Example 1 — VLAN / Missing SVI IP

**Input:**

```
CASE ID: NS-001
SYMPTOM: PC in VLAN 10 cannot ping default gateway 192.168.10.1
TOPOLOGY: Single 2960 switch, VLAN 10 for Sales, PC connected Fa0/1

SHOW-COMMAND OUTPUT:
Switch# show vlan brief
VLAN Name                             Status    Ports
10   Sales                            active    Fa0/1
Switch# show ip interface brief
Interface              IP-Address      OK? Method Status                Protocol
Vlan10                 unassigned      YES unset  up                    down
```

**Expected JSON Response:**

```json
{
  "root_cause": "SVI Vlan10 has no IP address assigned, so no Layer 3 gateway exists for VLAN 10.",
  "confidence": 0.95,
  "evidence": [
    "Vlan10                 unassigned      YES unset  up                    down",
    "10   Sales                            active    Fa0/1"
  ],
  "next_command": "show running-config interface Vlan10",
  "fix_steps": [
    "Enter global config: configure terminal",
    "Assign gateway IP: interface Vlan10 → ip address 192.168.10.1 255.255.255.0 → no shutdown",
    "Verify: show ip interface brief | include Vlan10",
    "Test from PC: ping 192.168.10.1"
  ]
}
```

---

## Worked Example 2 — DHCP Wrong Default Router

**Input:**

```
CASE ID: NS-006
SYMPTOM: PC obtains IP via DHCP but cannot reach internet; ping to gateway fails
TOPOLOGY: PC on 192.168.1.0/24, gateway should be 192.168.1.1

SHOW-COMMAND OUTPUT:
PC> ipconfig
Default Gateway: 192.168.2.1
Router# show ip interface brief
GigabitEthernet0/0     192.168.1.1     YES manual up                    up
Router# show running-config | section dhcp
ip dhcp pool LAN
 network 192.168.1.0 255.255.255.0
 default-router 192.168.2.1
```

**Expected JSON Response:**

```json
{
  "root_cause": "DHCP pool LAN advertises default-router 192.168.2.1, which is not on the local subnet; correct gateway is 192.168.1.1.",
  "confidence": 0.97,
  "evidence": [
    "default-router 192.168.2.1",
    "GigabitEthernet0/0     192.168.1.1     YES manual up                    up",
    "Default Gateway: 192.168.2.1"
  ],
  "next_command": "show ip dhcp binding",
  "fix_steps": [
    "configure terminal",
    "ip dhcp pool LAN",
    "default-router 192.168.1.1",
    "On PC: ipconfig /release && ipconfig /renew",
    "Verify: ping 192.168.1.1"
  ]
}
```

---

## Worked Example 3 — ACL Blocking DNS

**Input:**

```
CASE ID: NS-015
SYMPTOM: All DNS queries timeout from VLAN 50
TOPOLOGY: ACL on router may block UDP 53

SHOW-COMMAND OUTPUT:
Router# show access-lists
Extended IP access list DNS_BLOCK
    10 deny udp any any eq 53
    20 permit ip any any (12 matches)
Router# show ip interface GigabitEthernet0/1.50
  Incoming access list is DNS_BLOCK
```

**Expected JSON Response:**

```json
{
  "root_cause": "Inbound ACL DNS_BLOCK on Gi0/1.50 denies all UDP port 53 traffic, blocking DNS resolution.",
  "confidence": 0.98,
  "evidence": [
    "10 deny udp any any eq 53",
    "Incoming access list is DNS_BLOCK"
  ],
  "next_command": "show access-lists DNS_BLOCK",
  "fix_steps": [
    "configure terminal",
    "ip access-list extended DNS_BLOCK",
    "no 10",
    "permit udp any any eq 53",
    "Verify: show access-lists DNS_BLOCK",
    "Test from PC: nslookup google.com"
  ]
}
```

---

## Confidence Guidelines

| Range | Meaning |
|-------|---------|
| 0.90–1.00 | Multiple CLI lines directly confirm root cause |
| 0.70–0.89 | Strong inference; one additional show command recommended |
| 0.50–0.69 | Plausible cause; insufficient evidence |
| Below 0.50 | Speculative; run next_command before proposing fix |

---

## Human Review Gate

Every AI response passes through reviewer action before logging:

- **Accepted** — AI diagnosis matches expected fault; fix applied as-is.
- **Edited** — Reviewer corrected root cause, OSI layer, or fix steps.
- **Rejected** — AI diagnosis wrong; human provides alternate root cause.

All actions are written to `responsible_ai_log.csv` and `data/logs/`.
