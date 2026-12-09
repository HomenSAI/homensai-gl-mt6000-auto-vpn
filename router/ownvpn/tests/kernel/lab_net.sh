#!/bin/sh
# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
# Own VPN module, stage 1 real-kernel lab: builds the network INSIDE one Docker container (its own network namespace,
# --cap-add NET_ADMIN, --network none). Nothing here touches Windows networking or any router.
#
#   lan (192.168.8.100) --br-lan-- r (the router: our module runs here) --wan0-- net (WAN/«internet»: 198.51.100.1)
#                                                                                 |-- sa1 10.1.0.2:51820 WG server (identity i1)
#                                                                                 |-- sa3 10.3.0.2:51820 WG server (identity i1)
#                                                                                 |-- sb1 10.2.0.2:51820 WG server (identity i1)
#                                                                                 |-- sd1 10.4.0.2:51820 WG server (identity i2)
#                                                                                 `-- se1 10.5.0.2:51820 WG server (identity i1,
#                                                                                     Ф2: known to GL only by a POOL address)
# Ф2: guest (192.168.9.100) --br-guest-- r (a second LAN-side subnet: must never go into a tunnel, wish N4);
#     net also has 198.51.100.2 (the router's own WAN probe target, never counted as a leak), 198.51.100.53 (the DNS
#     upstream of the lab) and a fake NordVPN API on 198.51.100.1:8088 (fakeapi.py). leak_dns = DNS on the WAN outside
#     WireGuard (a DNS leak), counted by the ISP like leak_udp.
# Ф3 (lanes): snl1 10.11.0.2 / snl2 10.12.0.2 (country nl) and sfr1 10.13.0.2 (fr) - the lane's servers (identity i1,
#     the same tunnel address as the pair: one provider account); lane targets 203.0.113.10 (list network),
#     203.0.113.20/.21 (lane.test / lane2.test via the lab DNS). net counts where lane traffic arrives (lane_via_*,
#     lane_via_pair) and lane traffic outside WireGuard (leak_lane); set wan_noicmp drops the router's own ICMP WAN probe
#     (a provider that filters ICMP - the module must fall back to TCP).
# Every WG server decapsulates, masquerades and reaches 198.51.100.1 in `net`. A LAN packet that reaches `net` over
# `rwan` NOT inside WireGuard is a leak: `net` counts it independently of the module (table inet lab_isp, counters
# leak_udp / leak_icmp). The router has GL-like firewall rules of its own (table inet lab_gl: forward accept +
# masquerade on wan0), so a missing kill switch WOULD leak.
# usage: lab_net.sh up <keys dir> | down
set -eu
cmd=${1:-up}
keys=${2:-/lab/keys}
NS="r net lan guest sa1 sa3 sb1 sd1 se1 snl1 snl2 sfr1 sw1 sw2 sw3 sw4 sw5 sw6 sw7"

if [ "$cmd" = down ]; then
  for n in $NS; do ip netns del "$n" 2>/dev/null || true; done
  exit 0
fi

mkdir -p "$keys"; chmod 700 "$keys"
for k in i1 i2 sa1 sa3 sb1 sd1 se1 sx1 snl1 snl2 sfr1 sw1 sw2 sw3 sw4 sw5 sw6 sw7; do  # sx1: a key whose server does not exist (Ф2 proof revert)
  [ -s "$keys/$k.key" ] || { umask 077; wg genkey >"$keys/$k.key"; }
  wg pubkey <"$keys/$k.key" >"$keys/$k.pub"
done

for n in $NS; do ip netns add "$n"; ip -n "$n" link set lo up; done
X() { ip netns exec "$@"; }

# router <-> net (WAN)
ip link add wan0 netns r type veth peer name rwan netns net
ip -n r addr add 10.0.0.2/24 dev wan0; ip -n r link set wan0 up
ip -n net addr add 10.0.0.1/24 dev rwan; ip -n net link set rwan up
ip -n r route add default via 10.0.0.1
# router <-> LAN client (the LAN side is named br-lan like the router's bridge)
ip link add br-lan netns r type veth peer name eth0 netns lan
ip -n r addr add 192.168.8.1/24 dev br-lan; ip -n r link set br-lan up
ip -n lan addr add 192.168.8.100/24 dev eth0; ip -n lan link set eth0 up
ip -n lan route add default via 192.168.8.1
# Ф2: a second LAN-side subnet (guest network) on the router
ip link add br-guest netns r type veth peer name eth0 netns guest
ip -n r addr add 192.168.9.1/24 dev br-guest; ip -n r link set br-guest up
ip -n guest addr add 192.168.9.100/24 dev eth0; ip -n guest link set eth0 up
ip -n guest route add default via 192.168.9.1
X r sysctl -qw net.ipv4.ip_forward=1
# Ф2: strict reverse-path filtering like OpenWrt (/etc/sysctl.d/10-default.conf) on BOTH test machines (WSL2 had 0,
# omarchy 1: the module must set loose mode on its own tunnel devices - ov_exec.loose_rp)
X r sysctl -qw net.ipv4.conf.all.rp_filter=1
X r sysctl -qw net.ipv4.conf.default.rp_filter=1
X net sysctl -qw net.ipv4.ip_forward=1
# IPv6 (owner decision 21.11 ~17:20: blocked LAN -> internet in our mode): LAN fd08::/64, WAN fd00::/64, target fd51::1
for n in r net lan; do X "$n" sysctl -qw net.ipv6.conf.all.disable_ipv6=0; X "$n" sysctl -qw net.ipv6.conf.default.disable_ipv6=0; done
X r sysctl -qw net.ipv6.conf.all.forwarding=1
X net sysctl -qw net.ipv6.conf.all.forwarding=1
ip -n r addr add fd08::1/64 dev br-lan nodad; ip -n lan addr add fd08::100/64 dev eth0 nodad
ip -n lan -6 route add default via fd08::1
ip -n r addr add fd00::2/64 dev wan0 nodad; ip -n net addr add fd00::1/64 dev rwan nodad
ip -n r -6 route add default via fd00::1
# the «internet» target
ip -n net link add tgt type dummy; ip -n net addr add 198.51.100.1/32 dev tgt; ip -n net link set tgt up
ip -n net addr add 198.51.100.2/32 dev tgt; ip -n net addr add 198.51.100.53/32 dev tgt
ip -n net addr add fd51::1/128 dev tgt nodad
for a in 203.0.113.10 203.0.113.20 203.0.113.21; do ip -n net addr add "$a/32" dev tgt; done  # Ф3 lane targets

srv() {  # name idx tunnel-net identity
  name=$1; idx=$2; tnet=$3; ident=$4
  ip link add "n$name" netns net type veth peer name eth0 netns "$name"
  ip -n net addr add "10.$idx.0.1/24" dev "n$name"; ip -n net link set "n$name" up
  ip -n "$name" addr add "10.$idx.0.2/24" dev eth0; ip -n "$name" link set eth0 up
  ip -n "$name" route add default via "10.$idx.0.1"
  X "$name" sysctl -qw net.ipv4.ip_forward=1
  ip -n "$name" link add wg0 type wireguard
  X "$name" wg set wg0 private-key "$keys/$name.key" listen-port 51820 \
    peer "$(cat "$keys/$ident.pub")" allowed-ips "$tnet.2/32"
  ip -n "$name" addr add "$tnet.1/24" dev wg0; ip -n "$name" link set wg0 up
  X "$name" nft -f - <<EOF
table ip lab_srv {
  chain postrouting { type nat hook postrouting priority 100; policy accept; oifname "eth0" masquerade; }
}
EOF
}
srv sa1 1 10.66.0 i1
srv sa3 3 10.66.0 i1
srv sb1 2 10.66.0 i1
srv sd1 4 10.67.0 i2
srv se1 5 10.66.0 i1
srv snl1 11 10.66.0 i1
srv snl2 12 10.66.0 i1
srv sfr1 13 10.66.0 i1
# a12-72e FIX (stage V 24.11, the walk stopped after 5 servers): 7 more WG servers of identity i1 (10.21-27.0.2) - the scenario
# walk-ten-servers puts them into t1's list (10 servers) for a walk with the servers blocked one after another
for i in 1 2 3 4 5 6 7; do srv sw$i 2$i 10.66.0 i1; done

# GL-like firewall of the router (accept everything forward, masquerade WAN): the module's table must win. gl_ks = GL's
# own kill switch while GL's VPN client runs (glstub.py flushes it on `vpn-client stop`, puts it back on `start`), so
# with GL off ONLY the module protects the LAN.
X r nft -f - <<'EOF'
table inet lab_gl {
  chain forward { type filter hook forward priority 0; policy accept; }
  chain postrouting { type nat hook postrouting priority 100; policy accept; oifname "wan0" masquerade; }
  chain gl_ks { type filter hook forward priority 1; policy accept; iifname "br-lan" oifname "wan0" drop; }
  chain lab_meter { type filter hook forward priority 10; policy accept;
    oifname "ovw*" ip daddr 192.168.9.0/24 counter comment "guest_in_tunnel"
    oifname "br-guest" ip daddr 192.168.9.0/24 counter comment "guest_direct"
  }
}
EOF
# the ISP's independent leak meter + fault switches (sets of server addresses that are «dead» right now)
X net nft -f - <<'EOF'
table inet lab_isp {
  set dead { type ipv4_addr; }
  set wan_noicmp { type ipv4_addr; }
  chain forward {
    type filter hook forward priority 0; policy accept;
    ip daddr @dead udp dport 51820 counter drop comment "fault_dead"
  }
  chain input {
    type filter hook input priority 0; policy accept;
    iifname "rwan" ip saddr @wan_noicmp meta l4proto icmp counter drop comment "fault_noicmp"
    iifname "nsnl1" ip daddr 203.0.113.0/24 counter comment "lane_via_snl1"
    iifname "nsnl2" ip daddr 203.0.113.0/24 counter comment "lane_via_snl2"
    iifname "nsfr1" ip daddr 203.0.113.0/24 counter comment "lane_via_sfr1"
    iifname { "nsa1", "nsa3", "nsb1", "nsd1", "nse1" } ip daddr 203.0.113.0/24 counter comment "lane_via_pair"
    iifname "rwan" ip daddr 203.0.113.0/24 counter comment "leak_lane"
    iifname "rwan" udp dport 7007 counter comment "leak_udp"
    iifname "rwan" ip daddr 198.51.100.1 icmp type echo-request counter comment "leak_icmp"
    iifname "rwan" udp dport 53 counter comment "leak_dns"
    iifname "rwan" tcp dport 53 counter comment "leak_dns_tcp"
    iifname "rwan" meta nfproto ipv6 udp dport 7007 counter comment "leak6_udp"
  }
}
EOF
echo LAB-UP
