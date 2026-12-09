# R31 plain lanes: netifd reload after `uci commit network` (review 12.11.2026 finding 2)

Docker OpenWrt bench on the LAN runner (containers hs-r31-owrt 23.05.5 and hs-r31-owrt24 24.10.4, x86_64 official rootfs,
dummy devices hw1/hw2 standing in for tunnels). `bench.sh` runs the exact argv lists of the executor for a lane L9
(plain_lanes.route_steps / runtime_cmds / plain_owned.move_steps / runtime_remove_cmds + remove_steps), once without and
once with `ubus call network reload` after each network commit. A tunnel restart is `ubus call network.interface.X down/up`
(no config reload).

Results (identical on 23.05.5 and 24.10.4):

- A2, without the reload: after the interface restart the lane default route is gone, only the blackhole is left (a
  silent outage of the lane, fail-closed). B4, with the reload: netifd re-adds it.
- B5: a move to another tunnel + reload: netifd deletes exactly its old route; the new runtime route stays.
- B1/B2: the reload before runtime_cmds leaves one rule per family (runtime_cmds del+add replaces netifd's rule).
- B7/B8: removal + reload: nothing in the lane table or rules, also after a later interface restart.
- `openwrt-23.05.5-with-ifup.txt`: the first run used `ifdown/ifup`; `/sbin/ifup` itself reloads netifd, and then netifd
  adds an identical ip rule a second time (no EEXIST): A2 there shows 4 rules and A3 2 rules left after a removal
  without the reload. The emulator (tests/plain_router_emu.py) models both (route loss on a restart, duplicate rules).

Not covered here (needs real hardware): flow offload (software/hardware) and whether `conntrack -F` ends offloaded
flows, real WireGuard/OpenVPN tunnels, the Lua router_io lock on a router.
