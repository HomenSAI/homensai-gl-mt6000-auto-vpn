#!/bin/sh
# R31 bench checks (inside the OpenWrt container), after `bench.py setup`. Prints RESULT lines.
B="python3 /usr/lib/homensai-vpn/bench.py"
r(){ echo "RESULT $1: $2"; }
case "$1" in
fw4)
  uci show firewall.hs_ks; uci show firewall.hs_dom
  fw4 print 2>/dev/null | grep -n 'homensai\|/etc/homensai' | head -5
  /etc/init.d/firewall restart; sleep 1
  nft list chains inet homensai | grep -o 'chain [a-z_]*' | tr '\n' ' '; echo
  r fw4-include-reloads-ks "$($B verify ks)"
  r fw4-restart-keeps-sel "$($B verify full)"
  ;;
netifd)
  /etc/init.d/network restart; sleep 4
  ip rule | grep -E '^80'; ip -6 rule | grep -E '^80'; ip route show table 20101; ip -6 route show table 20101
  r netifd-rules-blackholes "$($B verify full)"
  ;;
nftset)
  uci add_list dhcp.@dnsmasq[0].nftset='/example.org/4#inet#homensai#L3_dst4_dom,6#inet#homensai#L3_dst6_dom'; uci commit dhcp
  /etc/init.d/dnsmasq restart; sleep 2
  nslookup example.org 127.0.0.1 >/dev/null 2>&1
  r dnsmasq-nftset-fills "$(nft list set inet homensai L3_dst4_dom | tr -d '\n' | sed 's/.*elements = //')"
  uci del_list dhcp.@dnsmasq[0].nftset='/example.org/4#inet#homensai#L3_dst4_dom,6#inet#homensai#L3_dst6_dom'; uci commit dhcp
  /etc/init.d/dnsmasq restart
  pgrep -a dnsmasq | sed 's/^/  /'
  r lane-instance-port "$(netstat -lnu 2>/dev/null | grep -c ':5301 ')"
  ;;
client)
  ip netns add cl 2>/dev/null; ip link add cl1 type veth peer name cl0 2>/dev/null
  ip link set cl0 netns cl; ip link set cl1 master br-lan up
  ip netns exec cl ip link set cl0 address "$2"; ip netns exec cl ip addr add "$3/24" dev cl0
  ip netns exec cl ip link set cl0 up; ip netns exec cl ip link set lo up; ip netns exec cl ip route add default via 192.168.1.1
  ;;
redirect)
  conntrack -F >/dev/null 2>&1; r conntrack-flush "rc=$?"
  ip netns exec cl nslookup example.net 8.8.8.8 >/dev/null 2>&1
  conntrack -L -p udp --orig-dst 8.8.8.8 2>/dev/null | head -2
  ;;
leak)
  tcpdump -ni eth0 -c 50 "icmp or (udp port 53 and not host 1.1.1.1)" >/tmp/eth0.cap 2>/dev/null & P=$!
  tcpdump -ni hw1 -c 50 "icmp or udp port 53" >/tmp/hw1.cap 2>/dev/null & Q=$!
  sleep 1
  ip netns exec cl ping -c 2 -W 1 1.1.1.1 >/dev/null 2>&1
  ip netns exec cl ping -c 2 -W 1 203.0.113.9 >/dev/null 2>&1
  sleep 1; kill $P $Q 2>/dev/null; sleep 1
  r eth0-packets "$(grep -c . /tmp/eth0.cap)"; r hw1-packets "$(grep -c . /tmp/hw1.cap)"
  head -3 /tmp/hw1.cap
  ;;
esac
case "$1" in
pin)
  M=$(uci -X show dhcp | sed -n 's/^dhcp\.\(cfg[0-9a-f]*\)=dnsmasq$/\1/p' | head -1); echo "main=$M"
  for s in $(uci -X show dhcp | sed -n 's/^dhcp\.\([A-Za-z0-9_]*\)=dhcp$/\1/p'); do uci set dhcp.$s.instance=$M; done
  uci commit dhcp; /etc/init.d/dnsmasq restart; sleep 3
  pgrep -a dnsmasq | sed 's/^/  /'
  r lane-instance-port "$(netstat -lnu 2>/dev/null | grep -c ':5301 ')"
  ;;
nftset2)
  # the lane's own ipset sections are on file (hs_L3_4/6); a test section of the same form for a domain resolved via WAN
  uci show dhcp.hs_L3_4
  uci set dhcp.hs_test=ipset; uci add_list dhcp.hs_test.name=L3_dst4_dom; uci add_list dhcp.hs_test.domain=example.org
  uci set dhcp.hs_test.table=homensai; uci set dhcp.hs_test.table_family=inet; uci set dhcp.hs_test.family=4; uci commit dhcp
  /etc/init.d/dnsmasq restart; sleep 3
  M=$(uci -X show dhcp | sed -n 's/^dhcp\.\(cfg[0-9a-f]*\)=dnsmasq$//p' | head -1)
  grep nftset /var/etc/dnsmasq.conf.$M /var/etc/dnsmasq.conf.hs_L1
  nslookup example.org 127.0.0.1 >/dev/null 2>&1; sleep 1
  r dnsmasq-nftset-fills "$(nft list set inet homensai L3_dst4_dom | tr -d '
	' | sed 's/.*elements = //')"
  uci delete dhcp.hs_test; uci commit dhcp; /etc/init.d/dnsmasq restart
  ;;
esac
case "$1" in
client2)
  ip netns add c2 2>/dev/null; ip link add c2b type veth peer name c2a 2>/dev/null
  ip link set c2a netns c2; ip link set c2b master br-lan up
  ip netns exec c2 ip link set c2a address aa:bb:cc:dd:ee:09; ip netns exec c2 ip addr add 192.168.1.60/24 dev c2a
  ip netns exec c2 ip link set c2a up; ip netns exec c2 ip route add default via 192.168.1.1
  tcpdump -ni eth0 -c 50 icmp >/tmp/e.cap 2>/dev/null & P=$!; tcpdump -ni hw1 -c 50 icmp >/tmp/h.cap 2>/dev/null & Q=$!; sleep 1
  ip netns exec c2 ping -c 1 -W 1 203.0.113.9 >/dev/null 2>&1; ip netns exec c2 ping -c 1 -W 2 1.1.1.1 >/dev/null 2>&1
  sleep 1; kill $P $Q; sleep 1
  r nonlane-client-dest-lane-on-hw1 "$(grep -c 203.0.113.9 /tmp/h.cap)"; r nonlane-client-dest-lane-on-eth0 "$(grep -c 203.0.113.9 /tmp/e.cap)"
  r nonlane-client-other-on-eth0 "$(grep -c 1.1.1.1 /tmp/e.cap)"
  conntrack -F >/dev/null 2>&1; ip netns exec c2 nslookup example.net 8.8.8.8 >/dev/null 2>&1
  r nonlane-dns-redirect-main "$(conntrack -L -p udp --orig-dst 8.8.8.8 2>/dev/null | grep -o 'src=192.168.1.1 dst=192.168.1.60 sport=[0-9]*' | head -1)"
  ;;
dot)
  ip netns exec c2 sh -c 'echo | nc -w 2 9.9.9.9 853' >/dev/null 2>&1
  r dot-drop-counter "$(nft list chain inet homensai ks_fwd | grep 'dport 853' | grep -o 'packets [0-9]*')"
  ip netns exec c2 sh -c 'echo | nc -w 2 1.1.1.1 443' >/dev/null 2>&1
  r doh-drop-counter "$(nft list chain inet homensai ks_fwd | grep '@doh4' | grep -o 'packets [0-9]*')"
  ;;
esac
