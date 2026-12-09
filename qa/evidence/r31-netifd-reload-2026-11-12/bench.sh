#!/bin/sh
show() { echo "== $1"; echo "rules:"; grep -c . /dev/null >/dev/null; ip -4 rule | grep 20109; ip -6 rule | grep 20109; echo "routes4:"; ip -4 route show table 20109; echo "routes6:"; ip -6 route show table 20109; }
flap() { ubus call network.interface.$1 down; sleep 2; ubus call network.interface.$1 up; sleep 4; }
route() {
  uci -q delete network.hs_L9_bh4 2>/dev/null
  uci set network.hs_L9_bh4=route 2>/dev/null
  uci set network.hs_L9_bh4.interface=loopback 2>/dev/null
  uci set network.hs_L9_bh4.type=blackhole 2>/dev/null
  uci set network.hs_L9_bh4.target=0.0.0.0/0 2>/dev/null
  uci set network.hs_L9_bh4.table=20109 2>/dev/null
  uci set network.hs_L9_bh4.metric=65000 2>/dev/null
  uci -q delete network.hs_L9_bh6 2>/dev/null
  uci set network.hs_L9_bh6=route6 2>/dev/null
  uci set network.hs_L9_bh6.interface=loopback 2>/dev/null
  uci set network.hs_L9_bh6.type=blackhole 2>/dev/null
  uci set network.hs_L9_bh6.target=::/0 2>/dev/null
  uci set network.hs_L9_bh6.table=20109 2>/dev/null
  uci set network.hs_L9_bh6.metric=65000 2>/dev/null
  uci -q delete network.hs_L9_r4 2>/dev/null
  uci set network.hs_L9_r4=rule 2>/dev/null
  uci set network.hs_L9_r4.mark=0x00090000/0x00ff0000 2>/dev/null
  uci set network.hs_L9_r4.lookup=20109 2>/dev/null
  uci set network.hs_L9_r4.priority=8008 2>/dev/null
  uci -q delete network.hs_L9_r6 2>/dev/null
  uci set network.hs_L9_r6=rule6 2>/dev/null
  uci set network.hs_L9_r6.mark=0x00090000/0x00ff0000 2>/dev/null
  uci set network.hs_L9_r6.lookup=20109 2>/dev/null
  uci set network.hs_L9_r6.priority=8008 2>/dev/null
  uci commit network 2>/dev/null
}
runtime() {
  ip -4 route replace blackhole default table 20109 metric 65000 2>/dev/null
  ip -4 rule del priority 8008 fwmark 0x00090000/0x00ff0000 lookup 20109 2>/dev/null
  ip -4 rule add priority 8008 fwmark 0x00090000/0x00ff0000 lookup 20109 2>/dev/null
  ip -6 route replace blackhole default table 20109 metric 65000 2>/dev/null
  ip -6 rule del priority 8008 fwmark 0x00090000/0x00ff0000 lookup 20109 2>/dev/null
  ip -6 rule add priority 8008 fwmark 0x00090000/0x00ff0000 lookup 20109 2>/dev/null
}
move1() {
  ip -4 route replace default dev hw1 table 20109 metric 10 2>/dev/null
  ip -6 route del default table 20109 metric 10 2>/dev/null
  uci -q delete network.hs_L9_default 2>/dev/null
  uci set network.hs_L9_default=route 2>/dev/null
  uci set network.hs_L9_default.interface=hw1 2>/dev/null
  uci set network.hs_L9_default.target=0.0.0.0/0 2>/dev/null
  uci set network.hs_L9_default.table=20109 2>/dev/null
  uci set network.hs_L9_default.metric=10 2>/dev/null
  uci -q delete network.hs_L9_default6 2>/dev/null
  uci commit network 2>/dev/null
}
move2() {
  ip -4 route replace default dev hw2 table 20109 metric 10 2>/dev/null
  ip -6 route del default table 20109 metric 10 2>/dev/null
  uci -q delete network.hs_L9_default 2>/dev/null
  uci set network.hs_L9_default=route 2>/dev/null
  uci set network.hs_L9_default.interface=hw2 2>/dev/null
  uci set network.hs_L9_default.target=0.0.0.0/0 2>/dev/null
  uci set network.hs_L9_default.table=20109 2>/dev/null
  uci set network.hs_L9_default.metric=10 2>/dev/null
  uci -q delete network.hs_L9_default6 2>/dev/null
  uci commit network 2>/dev/null
}
rtoff() {
  ip -4 rule del priority 8008 fwmark 0x00090000/0x00ff0000 lookup 20109 2>/dev/null
  ip -4 route flush table 20109 2>/dev/null
  ip -6 rule del priority 8008 fwmark 0x00090000/0x00ff0000 lookup 20109 2>/dev/null
  ip -6 route flush table 20109 2>/dev/null
  uci -q delete network.hs_L9_bh4 2>/dev/null
  uci -q delete network.hs_L9_bh6 2>/dev/null
  uci -q delete network.hs_L9_r4 2>/dev/null
  uci -q delete network.hs_L9_r6 2>/dev/null
  uci -q delete network.hs_L9_default 2>/dev/null
  uci -q delete network.hs_L9_default6 2>/dev/null
  uci commit network 2>/dev/null
  uci -q delete firewall.hs_L9_dns 2>/dev/null
  uci commit firewall 2>/dev/null
}

reload() { ubus call network reload; sleep 4; }
# a second tunnel stand-in hw2 (dummy, static, like hw1 of the bench)
ip link add hw2 type dummy 2>/dev/null; ip link set hw2 up
uci set network.hw2=interface; uci set network.hw2.proto=static; uci set network.hw2.device=hw2; uci commit network; reload
echo "#### A: the executor WITHOUT the reload (baseline)"
route; runtime; move1; show "A1 lane on hw1, uci committed, no reload"
flap hw1; show "A2 after ifdown/ifup hw1 (no reload): is the default route back?"
rtoff; show "A3 removed (no reload)"
flap hw1; show "A4 flap after removal (no reload): does netifd re-add a removed route?"
reload; show "A5 after a later reload"
echo "#### B: the executor WITH the reload (fix)"
route; reload; show "B1 route_steps + reload (before runtime_cmds)"
runtime; show "B2 runtime_cmds after the reload (duplicate rules?)"
move1; reload; show "B3 move to hw1 + reload"
flap hw1; show "B4 flap hw1 with reload: default route back?"
move2; reload; show "B5 move to hw2 + reload (old hw1 route deleted by netifd - ours on hw2 kept?)"
flap hw2; show "B6 flap hw2"
rtoff; reload; show "B7 removed + reload"
flap hw2; show "B8 flap after removal + reload: nothing must come back"
echo "#### cleanup"
uci -q delete network.hw2; uci commit network; reload; ip link del hw2
show "C end"
