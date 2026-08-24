"""One-time generator for cases.csv — run with: python generate_cases.py"""

import csv
from pathlib import Path

CASES = [
    {
        "case_id": "NS-001",
        "symptom": "PC in VLAN 10 cannot ping default gateway 192.168.10.1",
        "topology_notes": "Single 2960 switch, VLAN 10 for Sales, PC connected Fa0/1",
        "show_outputs": """Switch# show vlan brief
VLAN Name                             Status    Ports
---- -------------------------------- --------- -------------------------------
1    default                          active    Fa0/2, Fa0/3
10   Sales                            active    Fa0/1
Switch# show ip interface brief
Interface              IP-Address      OK? Method Status                Protocol
Vlan10                 unassigned      YES unset  up                    down
Switch# show interfaces status
Port      Name               Status       Vlan       Duplex  Speed Type
Fa0/1                        connected    10         a-full  a-100 10/100BaseTX""",
        "expected_fault": "SVI Vlan10 has no IP address assigned",
        "osi_layer": "Layer 3",
        "concept": "VLAN",
        "severity": "high",
    },
    {
        "case_id": "NS-002",
        "symptom": "Inter-VLAN traffic fails between VLAN 10 and VLAN 20",
        "topology_notes": "Router-on-a-stick: R1 Gi0/0.10 and Gi0/0.20 subinterfaces, 2960 trunk Fa0/24",
        "show_outputs": """Router# show ip interface brief
Interface              IP-Address      OK? Method Status                Protocol
GigabitEthernet0/0     unassigned      YES unset  up                    up
GigabitEthernet0/0.10  192.168.10.1    YES manual up                    up
GigabitEthernet0/0.20  192.168.20.1    YES manual up                    up
Router# show ip route
Codes: C - connected, S - static
Gateway of last resort is not set
     192.168.10.0/24 is directly connected, GigabitEthernet0/0.10
Switch# show interfaces trunk
Port        Mode         Encapsulation  Status        Native vlan
Fa0/24      on           802.1q         trunking      1
Port        Vlans allowed on trunk
Fa0/24      10 only""",
        "expected_fault": "Trunk allows VLAN 10 only; VLAN 20 not permitted on trunk",
        "osi_layer": "Layer 2",
        "concept": "VLAN",
        "severity": "high",
    },
    {
        "case_id": "NS-003",
        "symptom": "New VLAN 30 users get no connectivity; switchport shows wrong VLAN",
        "topology_notes": "Access port Fa0/5 should be VLAN 30 (Guest)",
        "show_outputs": """Switch# show running-config interface FastEthernet0/5
interface FastEthernet0/5
 switchport mode access
 switchport access vlan 1
 spanning-tree portfast
Switch# show vlan brief
VLAN Name                             Status    Ports
---- -------------------------------- --------- -------------------------------
30   Guest                            active
Switch# show mac address-table interface Fa0/5
          Mac Address Table
Vlan    Mac Address       Type        Ports
----    -----------       --------    -----
   1    0001.96A1.2B3C    DYNAMIC     Fa0/5""",
        "expected_fault": "Access port Fa0/5 assigned to VLAN 1 instead of VLAN 30",
        "osi_layer": "Layer 2",
        "concept": "VLAN",
        "severity": "medium",
    },
    {
        "case_id": "NS-004",
        "symptom": "Trunk link between SW1 and SW2 drops VLAN 40 traffic",
        "topology_notes": "Two 2960 switches, Gi0/1 trunk, VLAN 40 for IoT",
        "show_outputs": """SW1# show interfaces trunk
Port        Mode         Encapsulation  Status        Native vlan
Gi0/1       desirable    802.1q         trunking      1
Port        Vlans allowed on trunk
Gi0/1       1-39,41-4094
SW1# show vlan brief
VLAN Name                             Status    Ports
---- -------------------------------- --------- -------------------------------
40   IoT                              active    Gi0/1""",
        "expected_fault": "Trunk allowed VLAN list excludes VLAN 40",
        "osi_layer": "Layer 2",
        "concept": "VLAN",
        "severity": "high",
    },
    {
        "case_id": "NS-005",
        "symptom": "Native VLAN mismatch causes CDP errors and intermittent connectivity",
        "topology_notes": "Trunk between Core-SW and Dist-SW",
        "show_outputs": """Core-SW# show interfaces trunk
Port        Mode         Encapsulation  Status        Native vlan
Gi1/0/1     on           802.1q         trunking      99
Dist-SW# show interfaces trunk
Port        Mode         Encapsulation  Status        Native vlan
Gi0/1       on           802.1q         trunking      1
Core-SW# show cdp neighbors detail
Native VLAN mismatch discovered on GigabitEthernet1/0/1 (99) with Dist-SW Gi0/1 (1)""",
        "expected_fault": "Native VLAN mismatch on trunk (99 vs 1)",
        "osi_layer": "Layer 2",
        "concept": "VLAN",
        "severity": "medium",
    },
    {
        "case_id": "NS-006",
        "symptom": "PC obtains IP via DHCP but cannot reach internet; ping to gateway fails",
        "topology_notes": "PC on 192.168.1.0/24, gateway should be 192.168.1.1",
        "show_outputs": """PC> ipconfig
IP Address: 192.168.1.50
Subnet Mask: 255.255.255.0
Default Gateway: 192.168.2.1
Router# show ip interface brief
Interface              IP-Address      OK? Method Status                Protocol
GigabitEthernet0/0     192.168.1.1     YES manual up                    up
Router# show running-config | section dhcp
ip dhcp pool LAN
 network 192.168.1.0 255.255.255.0
 default-router 192.168.2.1""",
        "expected_fault": "DHCP default-router option points to wrong gateway 192.168.2.1",
        "osi_layer": "Layer 3",
        "concept": "Gateway",
        "severity": "critical",
    },
    {
        "case_id": "NS-007",
        "symptom": "Static IP PC cannot ping router; same subnet configured",
        "topology_notes": "PC 192.168.5.10/24, router Gi0/0 192.168.5.1/24",
        "show_outputs": """PC> ipconfig
IP Address: 192.168.5.10
Subnet Mask: 255.255.255.128
Default Gateway: 192.168.5.1
Router# show ip interface GigabitEthernet0/0
GigabitEthernet0/0 is up, line protocol is up
  Internet address is 192.168.5.1/24""",
        "expected_fault": "PC subnet mask /25 mismatches router interface /24",
        "osi_layer": "Layer 3",
        "concept": "Gateway",
        "severity": "high",
    },
    {
        "case_id": "NS-008",
        "symptom": "Remote branch users cannot reach HQ server; local gateway works",
        "topology_notes": "Branch router R2, HQ network 10.0.0.0/8 via R1",
        "show_outputs": """R2# show ip route
Gateway of last resort is 192.168.100.1 to network 0.0.0.0
     192.168.100.0/24 is directly connected, GigabitEthernet0/0
R2# show running-config | include ip route
ip route 0.0.0.0 0.0.0.0 192.168.100.254
R2# show cdp neighbors
Device-ID        Local Intrfce     Holdtme    Capability  Platform  Port ID
HQ-R1            Gig 0/1           152        R S I       ISR4331   Gig 0/0/0""",
        "expected_fault": "Default route points to wrong next-hop 192.168.100.254 instead of HQ-R1",
        "osi_layer": "Layer 3",
        "concept": "Gateway",
        "severity": "high",
    },
    {
        "case_id": "NS-009",
        "symptom": "Dual-homed server sends replies out wrong interface",
        "topology_notes": "Server with two NICs, asymmetric routing on multihomed router",
        "show_outputs": """Router# show ip route
S    10.10.10.0/24 [1/0] via 192.168.1.2
C    192.168.1.0/24 is directly connected, GigabitEthernet0/0
C    192.168.2.0/24 is directly connected, GigabitEthernet0/1
Router# show ip interface brief
GigabitEthernet0/0     192.168.1.1     YES manual up                    up
GigabitEthernet0/1     192.168.2.1     YES manual up                    up
Server ping from 192.168.2.10 to 10.10.10.5: request timeout""",
        "expected_fault": "Return path uses Gi0/0 but server only listens on 192.168.2.0/24 segment",
        "osi_layer": "Layer 3",
        "concept": "Gateway",
        "severity": "medium",
    },
    {
        "case_id": "NS-010",
        "symptom": "Clients receive 169.254.x.x APIPA addresses",
        "topology_notes": "DHCP server on Router R1, pool CLIENTS",
        "show_outputs": """Switch# show ip helper-address
Interface              Helper-Address
Vlan10                 0.0.0.0
Router# show ip dhcp pool
Pool CLIENTS :
 Utilization mark (high/low)    : 100 / 0
 Addresses configured           : 50
 Router id                        : 192.168.10.1
Router# show running-config | section dhcp
ip dhcp excluded-address 192.168.10.1 192.168.10.254
ip dhcp pool CLIENTS
 network 192.168.10.0 255.255.255.0""",
        "expected_fault": "All DHCP addresses excluded; no IPs available for lease",
        "osi_layer": "Layer 7",
        "concept": "DHCP",
        "severity": "critical",
    },
    {
        "case_id": "NS-011",
        "symptom": "DHCP clients get IP but wrong DNS server",
        "topology_notes": "Corporate DNS should be 8.8.8.8, pool CORP",
        "show_outputs": """Router# show running-config | section dhcp
ip dhcp pool CORP
 network 192.168.20.0 255.255.255.0
 default-router 192.168.20.1
 dns-server 192.168.99.99
Router# show ip dhcp binding
IP address       Client-ID/              Lease expiration        Type
192.168.20.45    0100.1111.2222.33       Mar 02 2026 10:00 PM   Automatic
PC> nslookup www.example.com
Server: 192.168.99.99
** server can't find www.example.com: NXDOMAIN""",
        "expected_fault": "DHCP pool dns-server set to non-existent 192.168.99.99",
        "osi_layer": "Layer 7",
        "concept": "DHCP",
        "severity": "high",
    },
    {
        "case_id": "NS-012",
        "symptom": "Remote DHCP requests never reach server",
        "topology_notes": "DHCP server on 192.168.1.10, clients on VLAN 30 remote subnet",
        "show_outputs": """Switch# show running-config interface Vlan30
interface Vlan30
 ip address 192.168.30.1 255.255.255.0
Switch# show running-config interface GigabitEthernet0/1
interface GigabitEthernet0/1
 switchport mode trunk
Router# show ip dhcp server statistics
Memory usage         12345
Address pools        1
Database agents      0
Automatic bindings   0
Manual bindings      0
Expired bindings     0""",
        "expected_fault": "ip helper-address not configured on VLAN 30 SVI for DHCP relay",
        "osi_layer": "Layer 7",
        "concept": "DHCP",
        "severity": "high",
    },
    {
        "case_id": "NS-013",
        "symptom": "DHCP pool exhausted; new clients cannot connect",
        "topology_notes": "Small pool /28 on busy guest network",
        "show_outputs": """Router# show ip dhcp pool
Pool GUEST :
 Utilization mark (high/low)    : 100 / 0
 Addresses configured           : 14
 Addresses leased                 : 14
 Addresses available              : 0
Router# show ip dhcp binding
(14 bindings listed, all Automatic)
Router# show running-config | section dhcp
ip dhcp pool GUEST
 network 192.168.50.0 255.255.255.240
 lease 0 4""",
        "expected_fault": "DHCP pool too small (/28) for guest network load",
        "osi_layer": "Layer 7",
        "concept": "DHCP",
        "severity": "medium",
    },
    {
        "case_id": "NS-014",
        "symptom": "Browser shows site unreachable but ping to IP works",
        "topology_notes": "Internal DNS server 192.168.1.53, web server web01.corp.local",
        "show_outputs": """PC> ping 192.168.1.100
Reply from 192.168.1.100: bytes=32 time=1ms TTL=128
PC> nslookup web01.corp.local
Server: 192.168.1.53
** server can't find web01.corp.local: NXDOMAIN
DNS-Server# show host web01.corp.local
% Host name web01.corp.local not found
DNS-Server# show running-config | include zone
ip dns server
(no forward lookup zone configured)""",
        "expected_fault": "Missing DNS A record for web01.corp.local",
        "osi_layer": "Layer 7",
        "concept": "DNS",
        "severity": "high",
    },
    {
        "case_id": "NS-015",
        "symptom": "All DNS queries timeout from VLAN 50",
        "topology_notes": "ACL on router may block UDP 53",
        "show_outputs": """PC> nslookup google.com
DNS request timed out.
Router# show access-lists
Extended IP access list DNS_BLOCK
    10 deny udp any any eq 53
    20 permit ip any any (000012 matches)
Router# show ip interface GigabitEthernet0/1.50
  Incoming access list is DNS_BLOCK""",
        "expected_fault": "ACL DNS_BLOCK denies all UDP port 53 traffic",
        "osi_layer": "Layer 7",
        "concept": "DNS",
        "severity": "critical",
    },
    {
        "case_id": "NS-016",
        "symptom": "Users reach wrong website; DNS resolves to unexpected IP",
        "topology_notes": "Split-horizon DNS, internal vs external resolution",
        "show_outputs": """PC> nslookup portal.company.com
Server: 192.168.1.53
Address: 192.168.1.53#53
Name: portal.company.com
Address: 203.0.113.50
Internal server actual IP: 192.168.1.200
DNS-Server# show running-config | include portal
ip host portal.company.com 203.0.113.50""",
        "expected_fault": "Static host entry points portal.company.com to external IP instead of internal",
        "osi_layer": "Layer 7",
        "concept": "DNS",
        "severity": "medium",
    },
    {
        "case_id": "NS-017",
        "symptom": "Branch office cannot reach HQ subnet 172.16.0.0/16",
        "topology_notes": "OSPF area 0, R1 HQ, R2 branch",
        "show_outputs": """R2# show ip route ospf
(no OSPF routes)
R2# show ip ospf neighbor
Neighbor ID     Pri   State           Dead Time   Address         Interface
(none)
R2# show running-config | section router ospf
router ospf 1
 network 10.1.1.0 0.0.0.255 area 0
R2# show ip interface brief
GigabitEthernet0/0     10.1.2.1        YES manual up                    up""",
        "expected_fault": "OSPF network statement covers 10.1.1.0/24 but interface is 10.1.2.0/24",
        "osi_layer": "Layer 3",
        "concept": "Routing",
        "severity": "high",
    },
    {
        "case_id": "NS-018",
        "symptom": "Static route to remote network missing after reboot",
        "topology_notes": "R1 with static route to 192.168.50.0/24",
        "show_outputs": """R1# show ip route
Codes: C - connected, S - static
Gateway of last resort is not set
     192.168.1.0/24 is directly connected, GigabitEthernet0/0
R1# show running-config
(no ip route commands present)
R1# show startup-config | include ip route
ip route 192.168.50.0 255.255.255.0 192.168.1.2""",
        "expected_fault": "Static route in startup-config but not in running-config; write mem not executed",
        "osi_layer": "Layer 3",
        "concept": "Routing",
        "severity": "medium",
    },
    {
        "case_id": "NS-019",
        "symptom": "EIGRP neighbors stuck in Active state",
        "topology_notes": "R1 and R2 connected via serial link",
        "show_outputs": """R1# show ip eigrp neighbors
H   Address                 Interface       Hold Uptime   SRTT   RTO  Q  Seq
                                           (sec)         (ms)       Cnt Num
0   10.0.0.2                Se0/0/0           14  00:00:05  200   5000 0  0
R1# show ip eigrp topology
P 192.168.100.0/24, 1 successors, FD is Inaccessible
        via 10.0.0.2 (4294967295/4294967295), Serial0/0/0
R1# show interfaces Serial0/0/0
Serial0/0/0 is up, line protocol is down""",
        "expected_fault": "Serial interface line protocol down; EIGRP neighbor unreachable",
        "osi_layer": "Layer 3",
        "concept": "Routing",
        "severity": "critical",
    },
    {
        "case_id": "NS-020",
        "symptom": "Asymmetric routing causes TCP sessions to fail",
        "topology_notes": "Dual path: R1 and R2 both advertise default route",
        "show_outputs": """Core# show ip route 0.0.0.0
Routing entry for 0.0.0.0/0, supernet
  Known via "ospf 1", distance 110, metric 20
    via 10.0.0.1, GigabitEthernet0/0
    via 10.0.0.5, GigabitEthernet0/1
Trace: PC -> Core (via 10.0.0.1) -> Server -> Core (via 10.0.0.5) -> PC FAIL""",
        "expected_fault": "ECMP default routes cause asymmetric return path; stateful traffic dropped",
        "osi_layer": "Layer 3",
        "concept": "Routing",
        "severity": "medium",
    },
    {
        "case_id": "NS-021",
        "symptom": "Redistributed routes not visible in OSPF domain",
        "topology_notes": "R1 redistributing connected into OSPF",
        "show_outputs": """R1# show running-config | section router ospf
router ospf 1
 redistribute connected subnets
 network 10.1.1.1 0.0.0.0 area 0
R1# show ip ospf
Routing Process "ospf 1" with ID 1.1.1.1
R1# show ip ospf interface brief
Interface    PID   Area            IP Address/Mask    Cost  State Nbrs F/C
Lo0          1     0               1.1.1.1/32         1     LOOP  0/0
(no physical interfaces in OSPF)""",
        "expected_fault": "OSPF router-id only on loopback; no active OSPF interface on physical links",
        "osi_layer": "Layer 3",
        "concept": "Routing",
        "severity": "high",
    },
    {
        "case_id": "NS-022",
        "symptom": "Telnet to router works but SSH blocked from management VLAN",
        "topology_notes": "ACL applied inbound on Vlan99 SVI",
        "show_outputs": """Router# show access-lists MGMT_IN
Extended IP access list MGMT_IN
    10 permit tcp 192.168.99.0 0.0.0.255 any eq 23
    20 deny   tcp any any eq 22
    30 permit ip any any
Router# show ip interface Vlan99
  Incoming access list is MGMT_IN
Admin-PC IP: 192.168.99.50 — SSH connection refused""",
        "expected_fault": "ACL MGMT_IN explicitly denies TCP port 22 (SSH)",
        "osi_layer": "Layer 4",
        "concept": "ACL",
        "severity": "high",
    },
    {
        "case_id": "NS-023",
        "symptom": "Server in DMZ unreachable from inside; ping works from outside",
        "topology_notes": "Extended ACL on outside interface Gi0/1",
        "show_outputs": """FW# show access-lists OUTSIDE_IN
Extended IP access list OUTSIDE_IN
    10 permit tcp any host 203.0.113.10 eq 80
    20 permit tcp any host 203.0.113.10 eq 443
    30 deny   ip any any log
FW# show ip nat translations
(no translations — inside users use private IP 192.168.100.50)
Inside-PC ping 203.0.113.10: success from outside, fail from inside""",
        "expected_fault": "Missing ACL permit for inside-to-DMZ return traffic; only outside-initiated permitted",
        "osi_layer": "Layer 4",
        "concept": "ACL",
        "severity": "high",
    },
    {
        "case_id": "NS-024",
        "symptom": "ACL applied wrong direction; internal users blocked",
        "topology_notes": "ACL INT_FILTER intended outbound on Gi0/0",
        "show_outputs": """Router# show ip interface GigabitEthernet0/0
  Outgoing access list is not set
  Incoming access list is INT_FILTER
Router# show access-lists INT_FILTER
Extended IP access list INT_FILTER
    10 deny   ip 192.168.10.0 0.0.0.255 any
    20 permit ip any any""",
        "expected_fault": "ACL INT_FILTER applied inbound instead of outbound on Gi0/0",
        "osi_layer": "Layer 4",
        "concept": "ACL",
        "severity": "high",
    },
    {
        "case_id": "NS-025",
        "symptom": "Implicit deny blocks established return traffic",
        "topology_notes": "Standard ACL on R1 Gi0/0",
        "show_outputs": """R1# show access-lists
Standard IP access list 10
    10 permit 192.168.1.0 0.0.0.255
    20 permit 192.168.2.0 0.0.0.255
R1# show ip interface GigabitEthernet0/0
  Outgoing access list is 10
PC 192.168.3.10 cannot reach server 192.168.1.100 despite routing OK""",
        "expected_fault": "Standard ACL outbound filters source only; 192.168.3.0/24 not permitted",
        "osi_layer": "Layer 4",
        "concept": "ACL",
        "severity": "medium",
    },
    {
        "case_id": "NS-026",
        "symptom": "Internal hosts cannot reach internet; NAT not translating",
        "topology_notes": "PAT overload on R1 outside Gi0/1",
        "show_outputs": """R1# show ip nat translations
R1# show running-config | section nat
interface GigabitEthernet0/1
 ip nat outside
interface GigabitEthernet0/0
 ip nat inside
R1# show running-config | include ip nat
(no ip nat inside source rule configured)
Inside-PC ping 8.8.8.8: request timeout""",
        "expected_fault": "NAT inside/outside assigned but no ip nat inside source list/pool rule",
        "osi_layer": "Layer 3",
        "concept": "NAT",
        "severity": "critical",
    },
    {
        "case_id": "NS-027",
        "symptom": "Port forwarding fails; external users cannot reach internal web server",
        "topology_notes": "Static NAT 203.0.113.80 -> 192.168.1.80",
        "show_outputs": """R1# show ip nat translations
Pro Inside global      Inside local       Outside local      Outside global
R1# show running-config | include nat
ip nat inside source static tcp 192.168.1.80 80 203.0.113.80 8080
R1# show ip interface brief
GigabitEthernet0/0     192.168.1.1     YES manual up                    up
GigabitEthernet0/1     203.0.113.1     YES manual administratively down down""",
        "expected_fault": "Outside interface Gi0/1 administratively down; NAT cannot translate",
        "osi_layer": "Layer 3",
        "concept": "NAT",
        "severity": "critical",
    },
    {
        "case_id": "NS-028",
        "symptom": "NAT pool exhausted under heavy load",
        "topology_notes": "Dynamic NAT pool NAT-POOL with 5 addresses",
        "show_outputs": """R1# show ip nat pool NAT-POOL
Pool NAT-POOL netmask 255.255.255.248
  start 203.0.113.16 end 203.0.113.20
  type generic, total addresses 5, used 5, translated entries 5
R1# show ip nat translations | count
5
Inside hosts: 50 active sessions""",
        "expected_fault": "NAT pool has only 5 public IPs for 50+ inside hosts",
        "osi_layer": "Layer 3",
        "concept": "NAT",
        "severity": "medium",
    },
    {
        "case_id": "NS-029",
        "symptom": "Hairpin NAT fails; internal users cannot reach public IP of own server",
        "topology_notes": "Server NAT'd to 203.0.113.50, internal DNS returns public IP",
        "show_outputs": """R1# show running-config | include nat
ip nat inside source static 192.168.1.50 203.0.113.50
R1# show ip nat translations
(no inside-to-inside translations)
Inside-PC ping 203.0.113.50: request timeout
Inside-PC ping 192.168.1.50: success""",
        "expected_fault": "Missing NAT loopback/hairpin configuration for inside-to-public-IP access",
        "osi_layer": "Layer 3",
        "concept": "NAT",
        "severity": "medium",
    },
    {
        "case_id": "NS-030",
        "symptom": "Wireless clients associate but get no IP address",
        "topology_notes": "WLC + LAP, SSID CORP on VLAN 100",
        "show_outputs": """WLC# show wlan summary
WLAN ID  SSID              Status
1        CORP              Enabled
WLC# show wlan 1
Interface/Interface(G)................ VLAN 100
WLC# show interface summary
Interface Name                   Port Vlan Id  IP Address      Type
management                       1    untagged 192.168.254.1   dynamic
corporate                        1    100      unassigned      static
Switch# show vlan brief
VLAN Name                             Status    Ports
---- -------------------------------- --------- -------------------------------
100  CORP_WIFI                        active
Switch# show interfaces Gi1/0/1 switchport
Administrative Mode: trunk
Operational Mode: down""",
        "expected_fault": "Trunk to AP is down; WLC corporate interface has no IP on VLAN 100",
        "osi_layer": "Layer 2",
        "concept": "Wireless",
        "severity": "critical",
    },
    {
        "case_id": "NS-031",
        "symptom": "Guest Wi-Fi clients can reach internal server 192.168.1.50",
        "topology_notes": "Guest SSID on VLAN 200, isolation required",
        "show_outputs": """WLC# show wlan 2
SSID: GUEST
Interface: guest
VLAN: 200
WLC# show acl summary
ACL Name: GUEST_ISOLATION — not applied to WLAN 2
Router# show ip route 192.168.1.0
Routing entry for 192.168.1.0/24, Known via connected
Guest client traceroute 192.168.1.50: 3 hops, success""",
        "expected_fault": "Guest isolation ACL not applied; inter-VLAN routing allows access to internal subnet",
        "osi_layer": "Layer 2",
        "concept": "Wireless",
        "severity": "critical",
    },
    {
        "case_id": "NS-032",
        "symptom": "802.1X authentication fails; clients stuck at 'Connecting'",
        "topology_notes": "RADIUS server 192.168.1.10, WPA2-Enterprise on CORP SSID",
        "show_outputs": """WLC# show radius summary
Auth Server: 192.168.1.10  Status: Dead (timeout)
WLC# show aaa servers
Server Address: 192.168.99.10
Switch# show authentication sessions
Interface  MAC Address     Method   Status
Dot1Radio0 00:1A:2B:3C    dot1x    Unauthorized
WLC# ping 192.168.1.10
Success rate is 100 percent
WLC configured RADIUS: 192.168.99.10 (wrong IP)""",
        "expected_fault": "WLC RADIUS server IP 192.168.99.10 incorrect; should be 192.168.1.10",
        "osi_layer": "Layer 2",
        "concept": "Wireless",
        "severity": "high",
    },
]

def main():
    out = Path(__file__).parent / "cases.csv"
    fieldnames = [
        "case_id", "symptom", "topology_notes", "show_outputs",
        "expected_fault", "osi_layer", "concept", "severity",
    ]
    with out.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames, quoting=csv.QUOTE_MINIMAL)
        writer.writeheader()
        writer.writerows(CASES)
    print(f"Wrote {len(CASES)} cases to {out}")

if __name__ == "__main__":
    main()
