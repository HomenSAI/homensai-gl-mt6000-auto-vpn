#!/bin/sh
# R31 bench: remove every trace of a previous run (inside the container)
for c in network firewall dhcp; do
  for s in $(uci -q show $c | sed -n "s/^$c\.\(hs_[A-Za-z0-9_]*\)=.*/\1/p"); do uci -q delete $c.$s; done
  uci commit $c
done
for s in $(uci -X show dhcp | sed -n 's/^dhcp\.\([A-Za-z0-9_]*\)\.instance=.*/\1/p'); do uci -q delete dhcp.$s.instance; done
uci commit dhcp
rm -rf /etc/homensai/plain
nft delete table inet homensai 2>/dev/null
for p in $(ip rule | sed -n 's/^\(80[0-9][0-9]\|9[01][0-9][0-9]\):.*/\1/p'); do ip rule del priority $p; done
for p in $(ip -6 rule | sed -n 's/^\(80[0-9][0-9]\|9[01][0-9][0-9]\):.*/\1/p'); do ip -6 rule del priority $p; done
for t in $(seq 20101 20132); do ip route flush table $t 2>/dev/null; ip -6 route flush table $t 2>/dev/null; done
/etc/init.d/dnsmasq restart; /etc/init.d/firewall restart 2>/dev/null
echo reset-done
