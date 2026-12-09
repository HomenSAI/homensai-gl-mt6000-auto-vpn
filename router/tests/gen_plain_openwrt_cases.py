"""Writes router/tests/plain_openwrt_cases.json: the shared cases of lua/plain_openwrt.lua and plain_openwrt.py.

The expected values are written here by hand (not computed by either implementation); both twins must reproduce them
(router/tests/test_plain_openwrt.py runs the Python twin directly and the Lua twin under Lua 5.1).
Fixtures: plain OpenWrt 21.02 (netifd option ifname), 22.03/23.05 (option device), WireGuard peers with secrets that must
never leak, the stock openvpn example instances, an OpenVPN client by config file and by inline options.
"""
import json
from pathlib import Path

N = None
REL21 = "DISTRIB_ID='OpenWrt'\nDISTRIB_RELEASE='21.02.7'\nDISTRIB_REVISION='r16847-f8282da11e'\nDISTRIB_TARGET='mediatek/mt7622'\n"
REL23 = "DISTRIB_ID='OpenWrt'\nDISTRIB_RELEASE='23.05.5'\nDISTRIB_REVISION='r24106-10cc5fcd00'\n"
REL22 = 'DISTRIB_ID="OpenWrt"\nDISTRIB_RELEASE="22.03.7"\n'

PLATFORM = [
    {"name": "gl-firmware", "files": {"/etc/glversion": "4.11.0\n", "/etc/openwrt_release": REL21}, "expect": "gl"},
    {"name": "plain-21.02", "files": {"/etc/openwrt_release": REL21}, "expect": "plain-openwrt"},
    {"name": "plain-22.03-double-quotes", "files": {"/etc/openwrt_release": REL22}, "expect": "plain-openwrt"},
    {"name": "empty-glversion-is-plain", "files": {"/etc/glversion": "  \n", "/etc/openwrt_release": REL23}, "expect": "plain-openwrt"},
    {"name": "other-distribution", "files": {"/etc/openwrt_release": "DISTRIB_ID='LEDE'\nDISTRIB_RELEASE='17.01'\n"}, "expect": "unknown"},
    {"name": "nothing", "files": {}, "expect": "unknown"},
]
RELEASE = [
    {"text": REL21, "expect": "21.02.7"}, {"text": REL22, "expect": "22.03.7"}, {"text": REL23, "expect": "23.05.5"},
    {"text": "DISTRIB_RELEASE='SNAPSHOT'\n", "expect": "SNAPSHOT"}, {"text": "DISTRIB_RELEASE='bad value;rm'\n", "expect": N},
    {"text": "", "expect": N}, {"text": "DISTRIB_RELEASE=24.10.0\n", "expect": "24.10.0"},
]
NET23 = [
    {".name": "loopback", ".type": "interface", "proto": "static", "device": "lo"},
    {".name": "lan", ".type": "interface", "proto": "static", "device": "br-lan"},
    {".name": "wan", ".type": "interface", "proto": "dhcp", "device": "eth1"},
    {".name": "wg0", ".type": "interface", "proto": "wireguard", "private_key": "PRIVATE_KEY_SENTINEL",
     "addresses": ["10.7.0.2/32", "fd00::2/128"]},
    {".name": "cfg0b8f3d", ".type": "wireguard_wg0", "description": "Provider A", "public_key": "PUBLIC_KEY_SENTINEL",
     "preshared_key": "PSK_SENTINEL", "endpoint_host": "ENDPOINT_SENTINEL", "endpoint_port": "51820", "allowed_ips": ["0.0.0.0/0"]},
    {".name": "wg1", ".type": "interface", "proto": "wireguard", "disabled": "1", "private_key": "PRIVATE_KEY_SENTINEL"},
    {".name": "cfg1c", ".type": "wireguard_wg1", "public_key": "PUBLIC_KEY_SENTINEL", "disabled": "1"},
    {".name": "cfg1d", ".type": "wireguard_wg1", "description": "Provider B", "public_key": "PUBLIC_KEY_SENTINEL"},
    {".name": "wg2", ".type": "interface", "proto": "wireguard"},
    {".name": "vpn_ovpn", ".type": "interface", "proto": "none", "device": "tun0"},
    {".name": "a_very_long_interface_name", ".type": "interface", "proto": "wireguard"},
]
OVPN = [
    {".name": "custom_config", ".type": "openvpn", "enabled": "0", "config": "/etc/openvpn/my-vpn.conf"},
    {".name": "sample_server", ".type": "openvpn", "enabled": "0", "port": "1194", "mode": "server"},
    {".name": "sample_client", ".type": "openvpn", "enabled": "0", "client": "1", "dev": "tun"},
    {".name": "office", ".type": "openvpn", "enabled": "1", "config": "/etc/openvpn/office.ovpn"},
    {".name": "backup", ".type": "openvpn", "enabled": "0", "client": "1", "dev": "tun1", "remote": "REMOTE_SENTINEL"},
    {".name": "homesrv", ".type": "openvpn", "enabled": "1", "config": "/etc/openvpn/homesrv.conf"},
]
FACTS = {"office": {"dev": "tun0"}, "homesrv": {"dev": "tun5", "server": True}}


def wg(name, label, state, peers, notice=None, sections=None):
    row = {"id": "wireguard:" + name, "section": name, "protocol": "wireguard", "name": label, "group_id": "",
           "profile_id": name, "vendor_profile_group_id": N, "vendor_tunnel_id": "wireguard:" + name, "interface": name,
           "administrative_state": state, "platform": "plain-openwrt", "source": "netifd", "peers": peers,
           "imported": sections is not None}
    if sections is not None:  # item 159 F-15: created by "Add a VPN channel"
        row["peer_sections"] = sections
    if notice:
        row["notice"] = notice
    return row


def ovpn(name, iface, state, imported=False, own=False):
    row = {"id": "openvpn:" + name, "section": name, "protocol": "openvpn", "name": name, "group_id": "", "profile_id": name,
           "vendor_profile_group_id": N, "vendor_tunnel_id": "openvpn:" + iface if iface else N, "interface": iface,
           "administrative_state": state, "platform": "plain-openwrt", "source": "openvpn", "imported": imported}
    if not iface:
        row["notice"] = "PLAIN-OVPN-NO-INTERFACE"
    if own:  # a12-5: the netifd section is exactly the one "Add a VPN channel" wrote (Remove may delete it)
        row["own_interface"] = True
    return row


WG0 = wg("wg0", "Provider A", "enabled", 1)
WG1 = wg("wg1", "Provider B", "disabled", 1)
WG2 = wg("wg2", "wg2", "enabled", 0, "PLAIN-WG-NO-PEER")
OFFICE = ovpn("office", "vpn_ovpn", "enabled")
BACKUP = ovpn("backup", None, "disabled")
NET21 = [
    {".name": "lan", ".type": "interface", "proto": "static", "ifname": "eth0.1"},
    {".name": "wg_home", ".type": "interface", "proto": "wireguard"},
    {".name": "cfg01", ".type": "wireguard_wg_home", "description": "Home", "public_key": "PUBLIC_KEY_SENTINEL"},
    {".name": "ovpn_if", ".type": "interface", "proto": "none", "ifname": "tun0"},
]
IMPORTED_NET = [
    {".name": "wgA", ".type": "interface", "proto": "wireguard"},
    {".name": "wgA_peer1", ".type": "wireguard_wgA", "description": "wgA", "route_allowed_ips": "0"},
    {".name": "wgB", ".type": "interface", "proto": "wireguard"},
    {".name": "cfg9", ".type": "wireguard_wgB", "description": "wgB", "route_allowed_ips": "0"},
    {".name": "ovA", ".type": "interface", "proto": "none", "device": "tun_ovA"},
]
IMPORTED_OVPN = [{".name": "ovA", ".type": "openvpn", "enabled": "1", "config": "/etc/openvpn/homensai_ovA.ovpn"},
                 {".name": "ovB", ".type": "openvpn", "enabled": "1", "config": "/etc/openvpn/ovB.ovpn", "dev": "tun9"}]
WGA = wg("wgA", "wgA", "enabled", 1, sections=["wgA_peer1"])
WGB = wg("wgB", "wgB", "enabled", 1)
OVA = ovpn("ovA", "ovA", "enabled", imported=True, own=True)
OVB = ovpn("ovB", None, "enabled")
CHANNELS = [
    {"name": "23.05-wireguard-and-openvpn", "network": NET23, "openvpn": OVPN, "facts": FACTS,
     "expect": [WG0, WG1, WG2, OFFICE, BACKUP]},
    {"name": "21.02-ifname", "network": NET21,
     "openvpn": [{".name": "client", ".type": "openvpn", "enabled": "1", "client": "1", "dev": "tun0"}], "facts": {},
     "expect": [wg("wg_home", "Home", "enabled", 1), ovpn("client", "ovpn_if", "enabled")]},
    {"name": "ambiguous-device-and-bare-tun",
     "network": [{".name": "a", ".type": "interface", "proto": "none", "device": "tun0"},
                 {".name": "b", ".type": "interface", "proto": "none", "device": "tun0"},
                 {".name": "c", ".type": "interface", "proto": "none", "device": "tun"}],
     "openvpn": [{".name": "x", ".type": "openvpn", "enabled": "1", "dev": "tun0"},
                 {".name": "y", ".type": "openvpn", "enabled": "1", "dev": "tun"}], "facts": {},
     "expect": [ovpn("x", None, "enabled"), ovpn("y", None, "enabled")]},
    {"name": "gl-shaped-sections-are-not-plain-channels",
     "network": [{".name": "wgclient1", ".type": "interface", "proto": "wgclient", "config": "peer_1"},
                 {".name": "ovpnclient1", ".type": "interface", "proto": "ovpnclient", "config": "1_2"}],
     "openvpn": [], "facts": {}, "expect": []},
    {"name": "unsafe-names-skipped", "network": [{".name": "wg;rm", ".type": "interface", "proto": "wireguard"}],
     "openvpn": [{".name": "o p", ".type": "openvpn", "enabled": "1"}], "facts": {}, "expect": []},
    {"name": "empty", "network": [], "openvpn": [], "facts": {}, "expect": []},
    # item 159 F-15: what "Add a VPN channel" writes is recognised (imported), a hand-made look-alike is not
    {"name": "imported-by-add-a-vpn-channel", "network": IMPORTED_NET, "openvpn": IMPORTED_OVPN,
     "facts": {"ovA": {"dev": "tun_ovA"}}, "expect": [WGA, WGB, OVA, OVB]},
    # a12-5: a same-named netifd section that is not exactly what the import wrote is the owner's (never removed)
    {"name": "imported-name-collision-is-not-own",
     "network": [{".name": "ovC", ".type": "interface", "proto": "none", "device": "tun_ovC", "ipaddr": "10.9.0.1"},
                 {".name": "ovD", ".type": "interface", "proto": "static", "device": "tun_ovD"},
                 {".name": "ovE", ".type": "interface", "proto": "none", "device": "tun_ovE", ".anonymous": False, ".index": 7}],
     "openvpn": [{".name": "ovC", ".type": "openvpn", "enabled": "1", "config": "/etc/openvpn/homensai_ovC.ovpn"},
                 {".name": "ovD", ".type": "openvpn", "enabled": "1", "config": "/etc/openvpn/homensai_ovD.ovpn"},
                 {".name": "ovE", ".type": "openvpn", "enabled": "1", "config": "/etc/openvpn/homensai_ovE.ovpn"}],
     "facts": {"ovC": {"dev": "tun_ovC"}, "ovD": {"dev": "tun_ovD"}, "ovE": {"dev": "tun_ovE"}},
     "expect": [ovpn("ovC", "ovC", "enabled", imported=True), ovpn("ovD", "ovD", "enabled", imported=True),
                ovpn("ovE", "ovE", "enabled", imported=True, own=True)]},
    {"name": "imported-instance-on-a-foreign-device-is-not-own",
     "network": [{".name": "ovF", ".type": "interface", "proto": "none", "device": "tun0"}],
     "openvpn": [{".name": "ovF", ".type": "openvpn", "enabled": "1", "config": "/etc/openvpn/homensai_ovF.ovpn", "dev": "tun0"}],
     "facts": {}, "expect": [ovpn("ovF", "ovF", "enabled", imported=True)]},
]
UP0 = ["ubus", "call", "network.interface.wg0", "up"]
DOWN0 = ["ubus", "call", "network.interface.wg0", "down"]
PLAN = [
    {"row": WG0, "action": "up", "steps": [UP0]},
    {"row": WG0, "action": "down", "steps": [DOWN0]},
    {"row": WG0, "action": "bring-up", "steps": [DOWN0, UP0]},
    {"row": WG1, "action": "up", "code": "PLAIN-CHANNEL-DISABLED"},
    {"row": WG1, "action": "down", "steps": [["ubus", "call", "network.interface.wg1", "down"]]},
    {"row": OFFICE, "action": "up", "steps": [["/etc/init.d/openvpn", "start", "office"]]},
    {"row": OFFICE, "action": "down", "steps": [["/etc/init.d/openvpn", "stop", "office"]]},
    {"row": OFFICE, "action": "bring-up", "steps": [["/etc/init.d/openvpn", "restart", "office"]]},
    {"row": BACKUP, "action": "bring-up", "code": "PLAIN-CHANNEL-DISABLED"},
    {"row": OFFICE, "action": "restart", "code": "PLAIN-CHANNEL-ACTION"},
    {"row": dict(WG0, interface=N), "action": "up", "code": "PLAIN-CHANNEL-NO-INTERFACE"},
    {"row": dict(WG0, protocol="gre"), "action": "up", "code": "PLAIN-CHANNEL-UNKNOWN-PROFILE"},
    # item 159 F-15: Remove only what "Add a VPN channel" created
    {"row": WGA, "action": "remove", "steps": [["ubus", "call", "network.interface.wgA", "down"], ["uci", "delete", "network.wgA_peer1"],
                                               ["uci", "delete", "network.wgA"], ["uci", "commit", "network"],
                                               ["ubus", "call", "network", "reload"]]},
    {"row": dict(OVA, administrative_state="disabled"), "action": "remove",
     "steps": [["/etc/init.d/openvpn", "stop", "ovA"], ["uci", "delete", "openvpn.ovA"], ["uci", "commit", "openvpn"],
               ["uci", "delete", "network.ovA"], ["uci", "commit", "network"],
               ["rm", "-f", "/etc/openvpn/homensai_ovA.ovpn", "/etc/openvpn/homensai_ovA.auth"], ["ubus", "call", "network", "reload"]]},
    # a12-5: without own_interface (a name collision) the same-named netifd section stays
    {"row": ovpn("ovC", "ovC", "enabled", imported=True), "action": "remove",
     "steps": [["/etc/init.d/openvpn", "stop", "ovC"], ["uci", "delete", "openvpn.ovC"], ["uci", "commit", "openvpn"],
               ["rm", "-f", "/etc/openvpn/homensai_ovC.ovpn", "/etc/openvpn/homensai_ovC.auth"], ["ubus", "call", "network", "reload"]]},
    {"row": dict(OVA, interface="lan"), "action": "remove",
     "steps": [["/etc/init.d/openvpn", "stop", "ovA"], ["uci", "delete", "openvpn.ovA"], ["uci", "commit", "openvpn"],
               ["rm", "-f", "/etc/openvpn/homensai_ovA.ovpn", "/etc/openvpn/homensai_ovA.auth"], ["ubus", "call", "network", "reload"]]},
    {"row": WG0, "action": "remove", "code": "PLAIN-CHANNEL-ACTION"},
    {"row": OFFICE, "action": "remove", "code": "PLAIN-CHANNEL-ACTION"},
    {"row": dict(WGA, peer_sections=["x;y"]), "action": "remove", "code": "PLAIN-CHANNEL-NO-INTERFACE"},
]
REQUEST = [
    {"platform": "gl", "body": {"profile": "wireguard:wg0", "action": "up"}, "code": "PLAIN-CHANNEL-GL-FIRMWARE"},
    {"platform": "unknown", "body": {"profile": "wireguard:wg0", "action": "up"}, "code": "PLAIN-CHANNEL-PLATFORM-UNKNOWN"},
    {"platform": "plain-openwrt", "body": {"profile": "wireguard:wg0", "action": "up"}, "steps": [UP0], "id": "wireguard:wg0"},
    {"platform": "plain-openwrt", "body": {"profile": "openvpn:office", "action": "bring-up"},
     "steps": [["/etc/init.d/openvpn", "restart", "office"]], "id": "openvpn:office"},
    {"platform": "plain-openwrt", "body": {"profile": "wireguard:wg9", "action": "up"}, "code": "PLAIN-CHANNEL-UNKNOWN-PROFILE"},
    {"platform": "plain-openwrt", "body": {"profile": "wireguard:wg0", "action": "reboot"}, "code": "PLAIN-CHANNEL-ACTION"},
    {"platform": "plain-openwrt", "body": {"profile": "wireguard:wg0;reboot", "action": "up"}, "code": "PLAIN-CHANNEL-REQUEST"},
    {"platform": "plain-openwrt", "body": {"profile": 5, "action": "up"}, "code": "PLAIN-CHANNEL-REQUEST"},
    {"platform": "plain-openwrt", "body": {"action": "up"}, "code": "PLAIN-CHANNEL-REQUEST"},
    {"platform": "plain-openwrt", "body": {"profile": "wireguard:wg1", "action": "up"}, "code": "PLAIN-CHANNEL-DISABLED"},
]
FACTS_CASES = [
    {"sections": [{".name": "office", ".type": "openvpn", "config": "/etc/openvpn/office.ovpn"},
                  {".name": "srv", ".type": "openvpn", "config": "/etc/openvpn/srv.conf"},
                  {".name": "evil", ".type": "openvpn", "config": "/etc/shadow"},
                  {".name": "missing", ".type": "openvpn", "config": "/etc/openvpn/none.conf"},
                  {".name": "inline", ".type": "openvpn", "dev": "tun3"}],
     "files": {"/etc/openvpn/office.ovpn": "client\nremote REMOTE_SENTINEL 1194\n  dev tun0\ndev tun9\n<key>\nKEY_SENTINEL\n</key>\n",
               "/etc/openvpn/srv.conf": "port 1194\nserver 10.8.0.0 255.255.255.0\ndev tun7\n",
               "/etc/shadow": "root:SECRET_SENTINEL"},
     "expect": {"office": {"dev": "tun0"}, "srv": {"dev": "tun7", "server": True}}},
]

OK = [{"dst": "1.1.1.1", "dev": "wg0", "prefsrc": "10.7.0.2", "flags": [], "uid": 0, "cache": []}]
BINDING = [
    {"name": "every-target-through-the-device", "device": "wg0", "answers": [OK, OK, OK], "ifindex": 12,
     "expect": {"code": N, "device": "wg0", "mark": 0, "table": "254", "ifindex": 12}},
    {"name": "one-target-elsewhere", "device": "wg0", "answers": [OK, [{"dst": "8.8.8.8", "dev": "eth1"}], OK], "ifindex": 12,
     "expect": {"code": "ROUTE-001", "device": "wg0"}},
    {"name": "two-answers", "device": "wg0", "answers": [OK + OK], "ifindex": 12, "expect": {"code": "ROUTE-001", "device": "wg0"}},
    {"name": "no-answers", "device": "wg0", "answers": [], "ifindex": 12, "expect": {"code": "ROUTE-001", "device": "wg0"}},
    {"name": "bad-ifindex", "device": "wg0", "answers": [OK], "ifindex": 0, "expect": {"code": "CHECK-001", "device": "wg0"}},
    {"name": "unsafe-device", "device": "wg0;x", "answers": [OK], "ifindex": 3, "expect": {"code": "ROUTE-001"}},
]

DATA = {"about": "Shared cases of lua/plain_openwrt.lua and plain_openwrt.py (plain OpenWrt 21.02+ without GL.iNet firmware; "
                 "ROADMAP 'Still separate' item 7). Written by gen_plain_openwrt_cases.py. JSON null = a missing value in Lua "
                 "(cjson.null). Sentinel strings (..._SENTINEL) must never appear in any output.",
        "platform": PLATFORM, "release": RELEASE, "channels": CHANNELS, "plan": PLAN,
        "request": {"rows": [WG0, WG1, OFFICE], "cases": REQUEST}, "openvpn_facts": FACTS_CASES,
        "binding": BINDING}

if __name__ == '__main__':
    out = Path(__file__).resolve().parent / 'plain_openwrt_cases.json'
    out.write_text(json.dumps(DATA, indent=1, ensure_ascii=True) + '\n', encoding='utf-8', newline='\n')
    print(out)
