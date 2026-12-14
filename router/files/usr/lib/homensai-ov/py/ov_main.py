# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
"""Own VPN module, stage Ф1: the command line of the module (boot service, daemon, watchdog, owner actions, lab tests).
Lua twin: lua/ov_main.lua (the router runs the Lua twin; both take the same arguments and write the same files).

usage: ov_main.py --conf DIR --ram DIR <command> [args]
  import            read GL settings (`uci -q show network|wireguard|ovpnclient|route_policy`) -> model.json, secrets.json
  enable            gate -> GL copy (flash, fsync) -> our pair first, then all -> GL client off (its own settings) -> on
  early             (init script, synchronous, START=19 before netifd) routing kill switch + nft kill switch, no waits
  boot              (service start, mode on) boot gate -> kill switch before the WAN -> bounded WAN wait -> pair -> all
  daemon            boot, then a controller tick every second + heartbeat (procd keeps it running)
  tick              one controller tick (probes through every pair tunnel -> decision -> plan -> executor)
  server T [S]      server change of tunnel T (next allowed server, or S)
  switch C T        channel C moves to member T (one route replace)
  resume            the process died mid-plan in this boot: finish from the live kernel (VPN-OWN-037)
  restore [reason]  hand control back to GL: GL first, then our objects go
  hold-release      (14) remove the held block of a return to GL (the page's «Снять блокировку»; the package removal - E82-04)
  gl-settle ID      a12-100: the second look at the kernel items of the check «GL before = after» (spawned by a finished return)
  status            JSON: mode, every channel's carrier tunnel + server address (C-4), journal, leak counter, Ф2 probe
                    statistics per tunnel (loss %, RTT, failures), WAN state, server strikes/blocks, DNS instance
  restart T         Ф2: restart tunnel T (peer set again on the same interface, no ifdown; N8)
  prove             Ф2: NordVPN address proof of the pool-refused servers through the carrier tunnel (K13); a12-111: + the keyless servers
  prove-bg          a12-111 mt6000fit: the same, started by the daemon (the module lock only for the write of the copy)
  autopool          a12-111 nordpool: the provider auto-pool refresh now (the NordVPN servers of the cities / protocols in use, through a tunnel)
  autopool-bg       a12-111 nordpool: the same, started by the daemon (the module lock only for the write of the copy)
  mode confirm V|off  stage Б: the owner's setting (confirm installs service + watchdog cron + NTP hotplug, never enables)
  start             stage Б part 5: the «enable» button in the background: import (no model yet) + enable -> enable.json
  rpc M             rpcd methods ownvpn / ownvpn_status (request JSON on stdin, one JSON answer)
Ф3 (lanes): every lane channel has its own tunnel, servers, probes and budget (ov_ctl.decide_lanes, asynchronous
repairs); its list networks fill the set lane_<set>_n (one atomic nft transaction), its domains are answered by the
lane resolver (ov_lanedns, started/stopped here) into lane_<set> with a TTL; the WAN check falls back to TCP.
conf (flash, default /etc/homensai-ov): model.json secrets.json(0600) mode.json gl-backup.json gl-journal.json
     settings.json gate-allow.json [lab-hooks-allowed]
ram  (tmpfs, default /var/run/homensai-ov): journal.json state.json ctl.json heartbeat.json events.log
     dnsmasq.conf dnsmasq.pid (Ф2 module DNS instance) proof.json notices.json (Telegram ring) enable.json (button result)
     lanedns.json lanedns.pid lanedns.stat (Ф3 lane resolver) lanefill.json (Ф3 list fill memory) probe/ (Ф3 probes)
<ram>-dns (0755): servers (the module DNS server list, readable by the unprivileged dnsmasq - see dns_ensure)
Every line printed / logged starts with a code of the module table (lesson D-7)."""
import hashlib
import json
import math
import os
import re
import errno
import shutil
import stat
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ov_boottl  # noqa: E402
import ov_codes  # noqa: E402
import ov_ctl  # noqa: E402
import ov_jview  # noqa: E402  (a13-119: the journal by time; ov_journal = the transaction journal)
import ov_state  # noqa: E402  (a13-137 «единое ядро данных»: the ONE state snapshot of the page)
import ov_dns  # noqa: E402
import ov_estim  # noqa: E402  (a12-111: the estimate of the time without internet per bridge position)
import ov_exec  # noqa: E402
import ov_gate  # noqa: E402
import ov_glog  # noqa: E402
import ov_wear  # noqa: E402
import ov_shadowd  # noqa: E402  a12-111 shadow: the detector science shadow (read only)
import ov_ovprobed  # noqa: E402  a12-111 ovprobe: the OpenVPN liveness probe without a login (the daemon side)
import ov_loss  # noqa: E402  a12-112 loss: the background WAN loss probe of the servers (the rules)
import ov_lossd  # noqa: E402  a12-112 loss: its daemon side
import ov_autopool  # noqa: E402  a12-111 nordpool: «Автопул провайдера» (the NordVPN servers of the cities / protocols in use)
import ov_dnswd  # noqa: E402  a12-111 rc4: «DNS-сторож» (the router's resolvers answer the LAN; one restart when dead)
import ov_health  # noqa: E402
import ov_import  # noqa: E402
import ov_journal  # noqa: E402
import ov_judge  # noqa: E402  (a13-130 judge)
import ov_online  # noqa: E402  (a13-137 stage 5: the readiness map «интернет всегда»)
import ov_kernel  # noqa: E402
import ov_lanes  # noqa: E402
import ov_mode  # noqa: E402
import ov_netwd  # noqa: E402
import ov_netlog  # noqa: E402  (a12-111 stick week: the internet-loss recorder)
import ov_model  # noqa: E402
import ov_ovpn  # noqa: E402
import ov_ovprof  # noqa: E402
import ov_plan  # noqa: E402
import ov_stops as S  # noqa: E402
import ov_persist  # noqa: E402
import ov_prov  # noqa: E402  (a12-111 item 31: the providers, the reserve's settings)
import ov_provctl  # noqa: E402  (a12-111 item 31 stage D: the decision of the provider level)
import ov_proof  # noqa: E402
import ov_servers  # noqa: E402
import ov_tlog  # noqa: E402
import ov_trans  # noqa: E402
import ov_tline  # noqa: E402  (a12-112 stats: the 24-hour timeline)
import ov_traffic  # noqa: E402  (a12-117 stats: the 24-hour traffic / speed)
import ov_upload  # noqa: E402
import ov_usb  # noqa: E402
import ov_stick  # noqa: E402  # a12-111: the stick trust, the PIN, the Telegram answers
import ov_news  # noqa: E402  (a12-110: the news line and the update check)
import ov_nordkeys  # noqa: E402  (a12-111 nordkeys F3: the NordVPN servers GL keeps without a key)
import ov_uci  # noqa: E402

SETTINGS = {'probe_targets': ['1.1.1.1', '9.9.9.9'], 'fails_needed': S.val('fails_needed'), 'all_dead': 'killswitch',
            'all_dead_gl_after': S.val('all_dead_gl_after'), 'wan_wait': S.val('wan_wait'), 'handshake_wait': S.val('handshake_wait'), 'tick': 1.0,
            # Ф2 (user settings; owner decisions 21.11 #10/#11 and wishes W3/W4/W13/N2/N4/N8)
            # owner 23.11 (the stage-V test behaves LIKE THE PRODUCT): a failed server is excluded 30 min; the return after an
            # emergency switch = the product policy (default «Держать рабочий канал» = never; product_apply reads the product's
            # own recovery settings), the walk order = the product setting server_order
            'block_steps': S.val('block_steps'), 'strike_forget': S.val('strike_forget'), 'window': 20, 'wan_targets': None,
            'return_primary': 'never', 'return_after': S.val('return_after'), 'return_max': S.val('return_max'), 'return_flap': S.val('return_flap'), 'return_reset': S.val('return_reset'),
            'hold': S.val('switch_hold'), 'budget_window': S.val('budget_window'), 'budget_optional': S.val('budget_optional'), 'budget_return': S.val('budget_return'), 'restart': 'on', 'restart_every': S.val('restart_every'),
            'restart_wait': S.val('restart_wait'), 'conntrack_old': True, 'dns': 'tunnel', 'dns_servers': ['1.1.1.1', '9.9.9.9'],
            'dns_port': 5358, 'local_ifaces': [], 'direct_ifaces': [], 'net_mode': {}, 'proof_url': 'https://api.nordvpn.com/v1/servers', 'proof_every': 21600,
            # Ф3 (lanes): per-lane settings {set: {character, other_country, probe_targets, dns_servers, return_after}},
            # the lane budget, the lane resolver, the list refill period; the WAN check's TCP fallback (ip:port)
            # lane_return_after 0 = per character like the product (stable 15 / normal 5 / fast 2 min, ov_lanes.CHAR_RETURN)
            'lanes': {}, 'budget_lane': S.val('budget_lane'), 'lane_return_after': 0, 'lane_ttl_min': 300, 'lane_ttl_grace': 300,
            'lane_dns_port': 5357, 'lane_refill': 60, 'wan_tcp': ['1.1.1.1:443', '9.9.9.9:443'],
            # stage A (22.11 research): T2 dead threshold (handshake_wait stays the 6 s fast window); T4 clock source
            # ('ntp' = the flag file <ram>/clock-synced written by the NTP hotplug, 'trusted' = lab); №7 account
            # sessions (provider limit, sessions «used by others» - the owner's MT6000 and phone), attempts per
            # minute; №19 jitter %; №5 silent servers before the key/account check
            'dead_wait': S.val('dead_wait'), 'clock': 'ntp', 'account_sessions': S.val('session_budget'), 'sessions_others': S.knob('sessions_others'), 'attempts_per_min': S.val('storm'),
            'jitter': 10, 'check_after': S.val('account_check'),
            # the owner's golden rule (23.11): servers of the failed channel first, the other member after
            # ('server_first' on|off); 'first_total' s = a protective cap on that whole search (0 = none, the default)
            'server_first': 'on', 'first_total': S.val('first_total'),
            # owner 25.11: the bridge through the live member of the other protocol while a failed channel is walked (default on)
            'bridge': 'on',
            # owner 26.11 (14): the return to GL keeps the module's block until GL's VPN is confirmed (False = the return as before)
            'hold_gl': True,
            # a12-107 usb (owner 29.11 11:45 / 13:58): the logs on a USB stick - 0 off (default), 1 auto, 2 stick only (ov_usb)
            'usb_logs': ov_usb.DEFAULT,
            # a12-108 (e): the 1-second state recording on the stick (1 on - the default while the stick is chosen, 0 off; never internal)
            'usb_state': ov_usb.REC_DEFAULT,
            # 30.11 (a12-110, owner 30.11 ~13:00): warn about a new USB stick (1, the default) - 0 = any stick is taken as before
            'usb_warn_new': ov_usb.WARN_DEFAULT,
            # a12-110 news (owner decisions 30.11): the news line + the update check (1 on - the default, 0 off) and the channels offered
            # as an update (0 stable only - the default, 1 stable and alpha)
            'news': 1, 'news_channel': 0,
            # a12-111 glui (owner rule «every behaviour follows the settings»): the note on GL's admin pages + GL's VPN buttons caught
            # (1 on - the default, 0 off: homensai-ov-glui.sh removes every trace, GL's pages as without the module)
            'gl_ui': 1,
            # a12-111 nordkeys (F3): the NordVPN WireGuard servers GL keeps without a key get their key and station from the NordVPN list
            # through a tunnel (1 on - the default, 0 off: they stay skipped, VPN-OWN-682)
            'nord_keys': ov_nordkeys.DEFAULT,
            # a12-111 glog: the state journal (1 on, the default; 0 off), its internal flash copy (0 off, 1 each record at once within the wear
            # budget - the default, 2 one commit per second), the size caps of the flash copy (MB, 1..64) and of the stick copy (MB, 16..8192)
            'glog': 1, 'glog_flash': 1, 'glog_flash_mb': ov_glog.FLASH_MB[2], 'glog_usb_mb': ov_glog.USB_MB[2],
            # owner 30.11 ~18:00: the retention by age - the flash copy hours (with a stick copy active / without one), the stick copy days
            'glog_flash_hours': ov_glog.FLASH_HOURS[2], 'glog_flash_hours_nostick': ov_glog.NOSTICK_HOURS[2], 'glog_usb_days': ov_glog.USB_DAYS[2],
            # a12-111 wear: the erase cycles a flash block is rated for (an estimate; 30 000 = conservative for SLC SPI-NAND)
            'flash_rated_cycles': ov_wear.RATED[2],
            # a12-111 stick week (owner 01.12): an internet loss shorter than this (s) is a short drop (VPN-OWN-676), never its own message
            'net_min_s': ov_netlog.MIN_S[2],
            # a12-102 (owner 28.11 ~21:20): every WireGuard member of the pair silent at the enable -> the OpenVPN member is tried after
            # the hand-off for at most enable_ovpn_wait s / enable_ovpn_hosts logins (0 = not tried / no login limit; ov_stops rules)
            'enable_ovpn_wait': S.val('enable_ovpn_wait'), 'enable_ovpn_hosts': S.val('enable_ovpn_hosts'),
            # a12-102 (stand -101 c3): the cold WAN window - s after the WAN came up (or the boot pair failed) in which every WireGuard
            # server step runs asynchronously and a silence is no verdict (ov_ctl.cold; 0 = off; ov_stops rules wan_cold / wan_cold_wait)
            'wan_cold': S.val('wan_cold'),
            # a12-103 (stand -101 hold cut): s the GL clients of the LAN rules are watched (and gently raised) after the return (0 = off)
            'gl_lan_watch': S.val('gl_lan_watch'),
            # a12-82 (Fable -81 R6; owner 26.11 «спокойный набор»): the bridge's own values, named rules of ov_stops (BRIDGE_KEYS)
            'bridge_confirm': S.val('bridge_confirm'), 'bridge_flap': S.val('bridge_flap'), 'bridge_flap_window': S.val('bridge_flap_window'),
            'bridge_budget': S.val('bridge_budget'), 'bridge_window': S.val('bridge_window'), 'bridge_stable': S.val('bridge_stable'),
            'walk_fresh': S.val('walk_fresh'),  # a12-82 W1: one walk = one failure (see ov_stops)
            # a12-112 outage (owner 30.11 ~18:55): the outage guard - bridge on, the LAN dark >= outage_max s while a server of the pair
            # answered recently -> the LAN goes there at once (ov_ctl.decide; ov_stops rule outage_max; 60..1800 s)
            'outage_max': S.val('outage_max'),
            # a12-107 (stand -106 again82): isolated lost probes keep a tunnel's answer window (ov_ctl.steady_keeps; 0 = any miss restarts it)
            'steady_miss': S.val('steady_miss'),
            # a12-111 walkfix R2 (review A): the passive liveness keeps a tunnel alive at most passive_max s of continuous failed active
            # probes (ov_ctl.decide; 0 = off; 0..600 s)
            'passive_max': 20,
            # a12-110 (analogs research 107, owner 29.11 / 30.11: ideas 1, 2, 7): probe_need = k of the probe targets that must answer (1 = as
            # before); the quality thresholds (ov_health.quality: fail 40 % / 1000 ms, recover 10 % / 500 ms over the probe window, q_min probes;
            # q_switch 0 = observe only, the default; 1 = a carrier bad for q_hold s is one failure signal); the throughput probe (ov_health.tput_*;
            # tput_rate KB/s, 0 = off; tput_every s; tput_bytes = the size cap; tput_timeout s; tput_url = HTTPS only); signal_max = the quality /
            # throughput signals per hour; tg_max_hour = the Telegram notices per hour (the safety ones never held: ALERT_NEVER_HELD)
            'probe_need': 1, 'q_fail_loss': 40, 'q_fail_rtt': 1000, 'q_rec_loss': 10, 'q_rec_rtt': 500, 'q_min': 10, 'q_switch': 0, 'q_hold': 60,
            'tput_rate': 0, 'tput_every': 900,  # a12-110 golden3 (coordinator, critic H-2): the throughput probe OFF by default (64 after a check)
            'tput_bytes': 262144, 'tput_timeout': 15,
            'tput_url': 'https://speed.cloudflare.com/__down?bytes=262144', 'signal_max': 2, 'tg_max_hour': 6,
            # a12-110 golden3 (decision 8, owner: a time / attempt cap only as an OPTIONAL safety setting): ovpn_walk_cap 1 = an OpenVPN walk
            # ends after 2 x a full walk of its IPs even while a host is left (ov_ctl ovpn_capped, VPN-OWN-159 why=cap); 0 (the default) = never
            'ovpn_walk_cap': 0,
            # owner 23.11: the order of the walk, the product setting server_order: 'fastest' (default) | 'list'
            'server_order': 'fastest',
            # owner 23.11 (one source of truth): the module follows the product Settings (product_apply). false = the lab / stand switch
            # (the real-kernel suite and tests that need exact values): the module's own settings.json values then stay in force
            'follow_product': True,
            # the background check of the spare WireGuard servers (23.11): on|off, the period s (~240), the freshness window
            # s (~300), the spare servers per carrying channel (1-2); OpenVPN is never probed in the background
            'warm': 'on', 'warm_every': S.val('warm_every'), 'warm_fresh': S.val('warm_fresh'), 'warm_best': 2,
            # a12-110 (owner 30.11 ~16:30): the continuous test of every WireGuard server while every member of the pair is dead
            # (on|off; test_batch servers at once for test_window s - with 9 servers every one is tested within ~18 s)
            'test': 'on', 'test_window': 6, 'test_batch': 4,
            # stage Б (Ф4, owner decisions §12 №8): the product setting «Full VPN control» - OFF by default, enabled only
            # by the owner with the confirmed warning version (ov_mode); the OpenVPN executor settings (ov_ovpn.CFG keys:
            # soft_backoff, soft_window, auth_backoff (lesson 11: 300-600-1200-1800 s), ... - checked by ov_ovpn._cfg)
            'full_control': False, 'full_control_consent': 0, 'ovpn': {},
            # lesson 12: the network watchdog (ov_netwd.CFG keys; 'enabled' = reboot on a hang, default OFF; the WAN
            # eth device of the MT7981 is eth0 here, the setting 'netwd_dev' names another one)
            'netwd': {}, 'netwd_dev': 'eth0',
            # a12-72e (owner 24.11 08:20, «что в GL мешает - забирай себе, в GL отключай»): 'on' = the hand-off also takes GL's route
            # policy runtime (route_policy.global.enabled + rtp2.sh, the marker vpn-client-booted); 'off' = the -72d hand-off only (the
            # stand switch); gl_watch = s between the checks of the healer (GL brought a taken item back -> taken again, VPN-OWN-157)
            'gl_takeover': 'on', 'gl_watch': S.val('gl_watch'), 'round_pause': S.val('round_pause'),
            # a12-73: the stop module (ov_stops): the master switch and the per-rule flags (see ov_stops.conf)
            'stops': {'master': 'on', 'rules': {}},
            # -73 indep: the daemon compares GL with the module's own copy every gl_sync_every s; 'add' = new servers of the same
            # account (and changed lane lists) go into the copy by themselves, 'off' = only reported (VPN-OWN-169)
            # coordinator 24.11 19:20: the periodic comparison is deferred - 'off' (the default) = never a read of GL while the mode
            # runs; 'report' = VPN-OWN-169 only; 'add' = the additions go into the copy. gl_lists: 'follow' (default) = a lane follows
            # GL's site list while GL has one (else the copy), 'copy' = only the module's copy
            'gl_sync': 'off', 'gl_sync_every': S.val('gl_sync_every'), 'gl_lists': 'follow'}
GL_INIT = '/etc/init.d/vpn-client'  # -73 indep: GL's VPN service script (absent = GL's VPN removed: nothing to stop / start)
LANE_LIST_MAX = 1048576  # a12-72e Ф6: a lane target list read by the import (its content decides one lane, two protocols)
CTL_KEYS = ('fails_needed', 'all_dead', 'all_dead_gl_after', 'block_steps', 'strike_forget', 'window', 'return_primary',
            'return_after', 'return_max', 'return_flap', 'return_reset', 'hold', 'budget_window', 'budget_optional', 'budget_return',
            'restart', 'restart_every', 'budget_lane', 'dead_wait', 'account_sessions', 'sessions_others',
            'attempts_per_min', 'jitter', 'check_after', 'server_first', 'first_total', 'warm', 'warm_every',
            'warm_fresh', 'warm_best', 'server_order', 'stops', 'round_pause', 'bridge', 'wan_cold',  # a12-102: + wan_cold
            'steady_miss',  # a12-107
            'passive_max',  # a12-111 walkfix R2
            'test', 'test_window', 'test_batch')  # a12-110
# a12-82: the bridge's values the owner sets on the page «Full VPN control» (module settings, saved by `set:<key>`; ov_stops rules)
BRIDGE_KEYS = ('bridge_confirm', 'bridge_flap', 'bridge_flap_window', 'bridge_budget', 'bridge_window', 'bridge_stable',
               'walk_fresh',  # + a12-82 W1: the end of a failure episode (the walk, not only the bridge)
               'outage_max')  # + a12-112 outage (owner 30.11 ~18:55): the outage guard (bridge on)
CTL_KEYS = CTL_KEYS + BRIDGE_KEYS
# a12-110: the analogs settings the page «Настройки» saves (set:<key>, whole numbers) and the running daemon takes over (RELOAD_KEYS)
ANALOG_KEYS = ('probe_need', 'q_fail_loss', 'q_fail_rtt', 'q_rec_loss', 'q_rec_rtt', 'q_min', 'q_switch', 'q_hold', 'tput_rate',
               'tput_every', 'tput_bytes', 'tput_timeout', 'signal_max', 'tg_max_hour', 'ovpn_walk_cap',  # a12-110 golden3: + ovpn_walk_cap
               'net_min_s')  # a12-111 stick week
TEST_KEYS = ('test_window', 'test_batch')  # a12-110 integ: the numbers of the continuous test (page rows; 'test' on/off: set:test 1 / 0)
# a12-111 item 31 (owner 30.11 ~20:45 / ~22:05): the reserve provider's settings (whole numbers, set:<key>; defaults and bounds: ov_prov)
PROV_KEYS = ov_prov.KEYS
SETTINGS.update(ov_prov.SETTINGS)
# a12-112 loss (owner 02.12 15:10): the background WAN loss probe - loss_every s between rounds (0 = off), loss_bad % = «loses» for the walk
LOSS_KEYS = ov_loss.KEYS
SETTINGS.update(ov_loss.SETTINGS)
# a13-137 stage 5 «интернет всегда» (owner 13.12): the readiness map's cadence - the carrier 5 s, the hot reserve 15 s, the circle of the
# other servers 30 s, a «yes» fresh for a move 120 s (whole seconds, set:<key> and the product UCI; defaults and bounds: ov_online)
ONLINE_KEYS = ov_online.KEYS
SETTINGS.update(ov_online.SETTINGS)
# owner 13.12: online_strict goes to the controller (ov_ctl.online_now: 0 = the LAN moves at once onto a fresh «yes», 1 = the strict wait)
CTL_KEYS = CTL_KEYS + ('online_strict',)
# stage A (lesson №22, Mullvad early_boot_firewall): a settings file that cannot be read = the strictest variant
STRICT = {'local_ifaces': [], 'direct_ifaces': [], 'all_dead': 'killswitch', 'dns': 'tunnel', 'lanes': {}}
EVENTS_MAX = 64 * 1024
GATE_CONFIRM = S.val('gate_confirm')  # Fable F-M3: consecutive confirmed gate refusals before the return to GL (tick-gate)
GATE_CONFIRM_GAP = 1  # s between those readings (inside one gate check: the daemon and a one-shot tick alike)


def C(key):
    return ov_codes.code(key)


def ptrace_loop(t0, marks, end):
    """a12-107 probe: the loop line of the trace - the ms of each part from the marks {part: clock at its end} (set = settings +
    product, glw = gl_watch, sync = gl_sync, tick = cmd_tick; a part not run this loop = -), rest = netwd + heartbeat, all = the loop."""
    out, prev = ['loop'], t0
    for k in ('set', 'glw', 'sync', 'tick'):
        v = marks.get(k)
        out.append('%s=%s' % (k, '-' if v is None else '%d' % math.floor((v - prev) * 1000 + 0.5)))
        prev = v if v is not None else prev
    out += ['rest=%d' % math.floor((end - prev) * 1000 + 0.5), 'all=%d' % math.floor((end - t0) * 1000 + 0.5)]  # rounded like the Lua twin
    return ' '.join(out)


def _ms(x):
    """A time rounded to milliseconds like the Lua twin (math.floor(x*1000+0.5)/1000)."""
    return math.floor(x * 1000 + 0.5) / 1000


INT_SETTING = ('dns_port', 'lane_dns_port')
MIN_SETTING = {'test_window': 4, 'test_batch': 1, 'warm_every': 60, 'warm_fresh': 120, 'warm_best': 1, 'handshake_wait': 1, 'restart_wait': 1, 'wan_wait': 1, 'tick': 0.2, 'dns_port': 1024, 'lane_dns_port': 1024,
               'lane_refill': 5, 'gl_sync_every': 300, 'dead_wait': S.val('dead_wait'), 'account_sessions': 1, 'attempts_per_min': 1, 'check_after': 1, 'gl_watch': 5,
               'bridge_confirm': 1, 'bridge_flap': 1, 'bridge_flap_window': 60, 'bridge_budget': 1, 'bridge_window': 60,
               'bridge_stable': 1, 'walk_fresh': 1, 'fails_needed': 2,  # a12-84: fails_needed 2..10 like the page (default 2, owner 02.12)
               'outage_max': 60,  # a12-112 outage: 60..1800 s
               'probe_need': 1, 'q_fail_loss': 1, 'q_fail_rtt': 50, 'q_min': 3, 'tput_every': 300, 'tput_bytes': 16384, 'tput_timeout': 5,
               'tg_max_hour': 1,  # a12-110
               'glog_flash_mb': ov_glog.FLASH_MB[0], 'glog_usb_mb': ov_glog.USB_MB[0],  # a12-111 glog
               'glog_flash_hours': ov_glog.FLASH_HOURS[0], 'glog_flash_hours_nostick': ov_glog.NOSTICK_HOURS[0], 'glog_usb_days': ov_glog.USB_DAYS[0],
               'flash_rated_cycles': ov_wear.RATED[0], 'net_min_s': ov_netlog.MIN_S[0]}  # a12-84: fails_needed 2..10 like the page (default 2, owner 02.12)
MAX_SETTING = {'dns_port': 65535, 'lane_dns_port': 65535, 'warm_fresh': 900, 'warm_best': 2, 'fails_needed': 10,
               # E82-11: the bridge's values and walk_fresh have an upper bound too (a day; 100 bridges) - never a bridge kept for ever
               'bridge_confirm': 3600, 'bridge_flap': 100, 'bridge_flap_window': 86400, 'bridge_budget': 100, 'bridge_window': 86400,
               'bridge_stable': 86400, 'walk_fresh': 86400, 'enable_ovpn_wait': 1800, 'enable_ovpn_hosts': 20,  # a12-102
               'wan_cold': 900,  # a12-102: the cold WAN window at most 15 min
               'gl_lan_watch': 1800,  # a12-103: the watch after the return at most 30 min
               'steady_miss': 10,  # a12-107: at most half of the probe window (20)
               'passive_max': 600,  # a12-111 walkfix R2: at most 10 min
               'outage_max': 1800,  # a12-112 outage: 60..1800 s
               'usb_logs': 2,  # a12-107 usb: 0 off, 1 auto, 2 stick only
               'usb_state': 1,  # a12-108 (e): 0 off, 1 on
               'usb_warn_new': 1,  # 30.11 (a12-110): 0 off, 1 on
               'news': 1, 'news_channel': 1,  # a12-110 news: 0 off / 1 on; 0 stable / 1 stable + alpha
               'gl_ui': 1,  # a12-111 glui: 0 off / 1 on
               'nord_keys': 1,  # a12-111 nordkeys: 0 off / 1 on
               # a12-110: k of at most 4 probe targets; the quality thresholds; the probe window holds 20 probes (q_min <= 20)
               'probe_need': 4, 'q_fail_loss': 100, 'q_fail_rtt': 10000, 'q_rec_loss': 99, 'q_rec_rtt': 10000, 'q_min': 20, 'q_switch': 1,
               'q_hold': 3600, 'tput_rate': 100000, 'tput_every': 86400, 'tput_bytes': 4194304, 'tput_timeout': 60, 'signal_max': 20,
               'tg_max_hour': 60, 'ovpn_walk_cap': 1,  # a12-110 golden3: 0 off / 1 on
               'test_window': 60, 'test_batch': 16,  # a12-110: a window of at most a minute, at most 16 peers at once
               'glog': 1, 'glog_flash': 2, 'glog_flash_mb': ov_glog.FLASH_MB[1], 'glog_usb_mb': ov_glog.USB_MB[1],  # a12-111 glog
               'glog_flash_hours': ov_glog.FLASH_HOURS[1], 'glog_flash_hours_nostick': ov_glog.NOSTICK_HOURS[1],
               'glog_usb_days': ov_glog.USB_DAYS[1], 'flash_rated_cycles': ov_wear.RATED[1],  # a12-111 wear
               'net_min_s': ov_netlog.MIN_S[1]}  # a12-111 stick week
MIN_SETTING.update({k: v[0] for k, v in ov_prov.BOUNDS.items()})  # a12-111 item 31: the reserve provider's settings (ov_prov.BOUNDS)
MAX_SETTING.update({k: v[1] for k, v in ov_prov.BOUNDS.items()})
MIN_SETTING.update({k: v[0] for k, v in ov_loss.BOUNDS.items()})  # a12-112 loss (ov_loss.BOUNDS)
MAX_SETTING.update({k: v[1] for k, v in ov_loss.BOUNDS.items()})
MIN_SETTING.update({k: v[0] for k, v in ov_online.BOUNDS.items()})  # a13-137 stage 5 (ov_online.BOUNDS)
MAX_SETTING.update({k: v[1] for k, v in ov_online.BOUNDS.items()})
TPUT_URL = re.compile(r'https://[A-Za-z0-9.-]{1,100}(?::[0-9]{1,5})?(?:/[A-Za-z0-9._~/?=&%-]{0,150})?\Z')  # a12-110: tput_url (HTTPS, no quote)
NONEMPTY = ('probe_targets', 'dns_servers')
HOSTPORT = re.compile(r'([0-9]{1,3}(?:\.[0-9]{1,3}){3}):([0-9]{1,5})\Z')
TOKEN = re.compile(r'[A-Za-z0-9_.-]{1,31}\Z')


# a94 B5: the page «Остановки» shows what a rule ACTS with now: (rule id, the settings key that holds the value); the OpenVPN keys are the
# members of ov_ovpn's config (settings.ovpn over the defaults). A rule that only has its fixed default is not listed. Lua twin: STOPS_NOW.
STOPS_NOW = (('handshake_wait', 'handshake_wait'), ('dead_wait', 'dead_wait'), ('restart_wait', 'restart_wait'), ('wan_wait', 'wan_wait'),
             ('gl_sync_every', 'gl_sync_every'), ('gl_watch', 'gl_watch'), ('walk_fresh', 'walk_fresh'), ('fails_needed', 'fails_needed'),
             ('block_steps', 'block_steps'), ('strike_forget', 'strike_forget'), ('return_after', 'return_after'),
             ('return_max', 'return_max'), ('return_flap', 'return_flap'), ('return_reset', 'return_reset'), ('switch_hold', 'hold'),
             ('budget_window', 'budget_window'), ('budget_optional', 'budget_optional'), ('budget_return', 'budget_return'),
             ('budget_lane', 'budget_lane'), ('restart_every', 'restart_every'), ('storm', 'attempts_per_min'),
             ('account_check', 'check_after'), ('account_pause', 'account_backoff'), ('first_total', 'first_total'),
             ('warm_every', 'warm_every'), ('warm_fresh', 'warm_fresh'), ('all_dead_gl_after', 'all_dead_gl_after'),
             ('round_pause', 'round_pause'), ('bridge_confirm', 'bridge_confirm'), ('bridge_flap', 'bridge_flap'),
             ('bridge_flap_window', 'bridge_flap_window'), ('bridge_budget', 'bridge_budget'), ('bridge_window', 'bridge_window'),
             ('bridge_stable', 'bridge_stable'), ('enable_ovpn_wait', 'enable_ovpn_wait'), ('enable_ovpn_hosts', 'enable_ovpn_hosts'),
             ('wan_cold', 'wan_cold'), ('gl_lan_watch', 'gl_lan_watch'), ('steady_miss', 'steady_miss'),  # a12-107
             ('outage_max', 'outage_max'))  # a12-112 outage
STOPS_NOW_OVPN = (('ovpn_auth_pause', 'auth_backoff'), ('ovpn_login_pace', 'login_pace'), ('ovpn_login_gap', 'login_gap'),
                  ('ovpn_unclean_pause', 'unclean_pause'), ('ovpn_soft_backoff', 'soft_backoff'), ('ovpn_soft_window', 'soft_window'),
                  ('ovpn_self_retry', 'self_retry'), ('ovpn_later_round', 'later_gap'), ('ovpn_kill_pause', 'kill_pause'), ('ovpn_stop_wait', 'stop_wait'),
                  ('ovpn_session_gap', 'session_gap'))  # a12-111 sessgap


def stops_now(settings):
    """a94 B5 (A-13): status.settings.stops_now = {rule id: the value the rule acts with now} (settings of the module over the product's
    values; session_budget = account_sessions - sessions_others; the return rule = the product's return time)."""
    out = {}
    for rid, key in STOPS_NOW:
        if key in settings and settings[key] is not None:
            out[rid] = list(settings[key]) if isinstance(settings[key], (list, tuple)) else settings[key]
    oc = ov_ovpn.cfg_now(settings.get('ovpn'))
    for rid, key in STOPS_NOW_OVPN:
        if key in oc:
            out[rid] = list(oc[key]) if isinstance(oc[key], (list, tuple)) else oc[key]
    if isinstance(settings.get('account_sessions'), int) and isinstance(settings.get('sessions_others'), int):
        out['session_budget'] = settings['account_sessions'] - settings['sessions_others']
    return out


def _dict_or_none(v):
    """a12-111 rc2 indicators: a RAM JSON map for the status or None (missing / damaged / not a map) - the Lua twin: type(x)=='table'."""
    return v if isinstance(v, dict) else None


def status_holds(model):
    """a12-82 (read only, the page): [{channel, role, on, country, leave, after}] of every channel - the hold of ov_model.hold_of (on=False
    when off or invalid). Lua twin: ov_main.status_holds."""
    out = []
    for c in model.get('channels', []):
        if not isinstance(c, dict) or not isinstance(c.get('id'), str):
            continue
        h = ov_model.hold_of(c)
        out.append({'channel': c['id'], 'role': c.get('role'), 'on': h is not None, 'country': h['country'] if h else None,
                    'leave': bool(h and h['leave']), 'after': h['after'] if h else None})
    return out


def status_hosts(model):
    """a12-82 (read only, the page): [{id, entry, name, host, country, enabled}] of every OpenVPN host of the copy (ov_import.ov_hosts of
    every entry, each id once). Lua twin: ov_main.status_hosts."""
    out, seen = [], set()
    for e in ov_import.ov_entries(model):
        for s in ov_import.ov_hosts(e):
            if not isinstance(s.get('id'), str) or s['id'] in seen:
                continue
            seen.add(s['id'])
            out.append({'id': s['id'], 'entry': e.get('id'), 'name': s.get('label') or s.get('name'), 'host': s.get('host'),
                        'country': s.get('country'), 'enabled': ov_ovprof.on(s)})
    return out


def status_guard(k, fw=None):
    """a12-94 B-06: what the kernel read says of our firewall guard -> None (not read: no tunnel in the model / unreadable) or
    {nft: our nft table (the LAN kill switch and the IPv6 drop hv_ov_leak6 live in it) is present, ipt: the iptables part is hooked (the
    iptables backend only, else None), ok: a95 F94-05 - the guard is whole by the SAME rule tick_guard repairs by (the nft table AND,
    under the iptables backend `fw`='ipt', our hooked iptables part)}. The page claims «confirmed» only on ok. Lua twin: ov_main.status_guard."""
    obs = k.get('observed') if isinstance(k, dict) else None
    if not isinstance(obs, dict):
        return None
    nft = obs.get('nft_present') is True and obs.get('nft_broken') is not True  # a13-137 C2: an empty / broken table is no guard
    return {'nft': nft, 'ipt': (obs.get('ipt_hooked') is True) if 'ipt_hooked' in obs else None,
            'ok': nft and not (fw == 'ipt' and obs.get('ipt_hooked') is not True)}


def product_map(v):
    """Owner 23.11 (one source of truth): the product's own settings (UCI homensai_vpn.main.*, strings; None = read, not set) -> the
    module's controller settings. A key missing from `v` (unread) is not mentioned in the answer.
    return policy (recovery_return_policy): 'hold_reserve' (the product DEFAULT, «Держать рабочий канал») = never return on its own;
    'healthy_primary' = return after the primary was stably healthy `recovery_primary_stable` s (30..600, default 120);
    'priority_channel' with the priority member 'primary' = return after `recovery_rescue_stable` s (0..60, default 10, the module's
    minimum 10); with the member 'reserve' the module has no equivalent (its first member is always the primary) = never.
    server_order: 'list' | anything else 'fastest'.
    golden rule: server_first ('0' = off, default on) -> server_first; server_first_total (10..600, else 0 = none) -> first_total;
    server_warm ('0' = off, default on) -> warm; server_warm_every (60..1800, default 240) -> warm_every; server_first_fresh_s
    (120..900, default 300) -> warm_fresh.
    lanes: lanes_character 'ID:stable ID:fast' (ID = the lane id, the module's lane set is dst_net<ID>) -> lane_chars {set: character}
    (a lane of the form dst_net<ID> that is not listed is 'normal'); other country and the return home 15/5/2 min follow the character.
    account_sessions_limit (1..50, default 10) -> account_sessions; account_sessions_other (0..50, default ov_stops.knob('sessions_others') = 2,
    owner 28.11 - a12-98 AR-07: was 0 here while every controller said 2) -> sessions_others.
    net_freeze_reboot ('1') -> netwd_enabled (the module's network watchdog follows the product option, default off).
    a13-137 stage 5: online_carrier_s / online_reserve_s / online_sweep_s / online_fresh_s -> online_carrier / ... (ov_online.BOUNDS,
    a bad value = the default 5 / 15 / 30 / 120); online_strict ('0' / '1', owner 13.12) -> online_strict (a bad value = 0).
    a12-98 AR-06: the bridge is a MODULE-ONLY key (settings.json 'bridge', saved by the page «Свой VPN» through cmd_setting set:bridge) -
    the product has no such setting; the UCI server_bridge is no longer read (an old or hand-made value made the owner's switch bounce).
    Lua twin: ov_main.product_map; shared cases test_ov_p.MAPS."""
    out = {}

    def num(key, default, lo, hi):
        x = v.get(key)
        n = int(x.strip()) if isinstance(x, str) and x.strip().isdigit() else default
        return n if lo <= n <= hi else default

    def off(key):
        return isinstance(v.get(key), str) and v[key].strip() in ('0', 'false', 'off')
    if 'recovery_return_policy' in v:
        pol = v.get('recovery_return_policy')
        if pol == 'healthy_primary':
            out.update({'return_primary': 'always', 'return_after': num('recovery_primary_stable', 120, 30, 600)})
        elif pol == 'priority_channel' and v.get('recovery_priority_member') in (None, 'primary'):
            out.update({'return_primary': 'always', 'return_after': max(10, num('recovery_rescue_stable', 10, 0, 60))})
        else:
            out['return_primary'] = 'never'
    if 'server_order' in v:
        out['server_order'] = 'list' if v.get('server_order') == 'list' else 'fastest'
    if 'server_first' in v:
        out['server_first'] = 'off' if off('server_first') else 'on'
    if 'server_first_total' in v:
        out['first_total'] = num('server_first_total', 0, 10, 600)
    if 'server_warm' in v:
        out['warm'] = 'off' if off('server_warm') else 'on'
    if 'server_warm_every' in v:
        out['warm_every'] = num('server_warm_every', 240, 60, 1800)
    if 'server_first_fresh_s' in v:
        out['warm_fresh'] = num('server_first_fresh_s', 300, 120, 900)
    if 'lanes_character' in v:
        chars = {}
        x = v.get('lanes_character')
        for part in (x.replace(',', ' ').split() if isinstance(x, str) else []):
            lid, _, name = part.partition(':')
            if lid.isdigit() and name in ('stable', 'normal', 'fast'):
                chars['dst_net' + lid] = name
        out['lane_chars'] = chars
    if 'account_sessions_limit' in v:
        out['account_sessions'] = num('account_sessions_limit', 10, 1, 50)
    if 'account_sessions_other' in v:
        out['sessions_others'] = num('account_sessions_other', S.knob('sessions_others'), 0, 50)  # a12-98 AR-07
    if 'net_freeze_reboot' in v:
        out['netwd_enabled'] = isinstance(v.get('net_freeze_reboot'), str) and v['net_freeze_reboot'].strip() == '1'
    for k in ov_online.KEYS:  # a13-137 stage 5: the readiness map - UCI ov_online.UCI[k] (<key>_s whole seconds; online_strict 0 / 1)
        if isinstance(v.get(ov_online.UCI[k]), str):  # only a value the product's UCI really holds wins over the page's saved one
            out[k] = num(ov_online.UCI[k], ov_online.SETTINGS[k], ov_online.BOUNDS[k][0], ov_online.BOUNDS[k][1])
    return out


def _numv(v):
    """a12-107 usb: a number (never a bool)."""
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _same_type(key, default, v):
    """Nano F2 p3-D5 / r2-D1,D2,D5: a settings.json value of the wrong type or range is ignored (the default stays) -
    both twins alike: lists must be lists of strings (block_steps: numbers, checked again by ov_ctl), numbers keep a
    minimum (no zero waits, a real port)."""
    if isinstance(default, dict):  # Ф3 lanes: an object (each lane's values are checked by ov_lanes.lane_cfg)
        return isinstance(v, dict)
    if default is None or isinstance(default, list):  # wan_targets / probe_targets / dns_servers / local_ifaces
        if not isinstance(v, list):
            return False
        if not v and key in NONEMPTY:  # Nano F2 r3-X3: an empty probe/DNS list would blind the controller / the DNS
            return False
        if key == 'block_steps':
            return all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v)
        return all(isinstance(x, str) for x in v)
    if isinstance(default, bool):
        return isinstance(v, bool)
    if key == 'tput_url':  # a12-110: an HTTPS address of safe characters (it goes into a shell line, single-quoted)
        return isinstance(v, str) and TPUT_URL.match(v) is not None
    if isinstance(default, (int, float)):
        if key in INT_SETTING and isinstance(v, float) and v != int(v):  # a72d: a port is a whole number (the Lua `%d` raises on a fraction)
            return False
        return isinstance(v, (int, float)) and not isinstance(v, bool) and v >= MIN_SETTING.get(key, 0) \
            and v <= MAX_SETTING.get(key, v)
    return isinstance(v, type(default))


def boot_id():
    """The kernel's id of this boot ('' when unreadable): a pid named by a file on flash means something only in the same boot."""
    try:
        with open('/proc/sys/kernel/random/boot_id') as f:
            return f.read().strip()
    except OSError:
        return ''


FORGET_FILE = 'secrets.forget.json'  # <conf> {v, keys}: the secret keys an account removal takes out of secrets.prev.json (L-6)


def forget_strip(conf, keys):
    """Security review 111 L-6: the keys leave <conf>/secrets.prev.json (an atomic 0600 write; nothing else of it changes) ->
    'clean' | 'none' (it had none of them) | 'failed'."""
    path = os.path.join(conf, 'secrets.prev.json')
    old = ov_exec.read_json(path)
    if not isinstance(old, dict) or not any(k in old for k in keys):
        return 'none'
    try:
        ov_exec.write_bytes(path, json.dumps({k: v for k, v in old.items() if k not in keys}).encode(), True, 0o600)
        return 'clean'
    except OSError:
        return 'failed'


def forget_finish(conf, m=None, mp=None):
    """Security review 111 L-6: a removal journal left by a cut store_write (secrets.forget.json). The model of that write saved
    (model.json != model.prev.json) = the removal is done: its keys leave secrets.prev.json now; else the write never completed (the
    torn-copy recovery keeps the whole previous pair) and the journal is dropped. Never raises."""
    path = os.path.join(conf, FORGET_FILE)
    j = ov_exec.read_json(path)
    if j is None:
        return None
    keys = [k for k in j.get('keys') or [] if isinstance(k, str)] if isinstance(j, dict) else []
    state = 'none'
    if keys and m is not None and mp is not None and m != mp:
        state = forget_strip(conf, keys)
    if state != 'failed':
        try:
            ov_exec.remove_durable(path)
        except OSError:
            pass
    return state


def model_ok(m):
    """A whole copy of the server list: a JSON object with its lists (Nano a72-1 X1)."""
    return isinstance(m, dict) and all(isinstance(m.get(k), list) for k in ('tunnels', 'servers', 'channels'))


def store_recover(conf):
    """Nano indep p2 X2: model.json is still the previous one (== model.prev.json) but secrets.json is not secrets.prev.json = a power cut
    tore the copy between its two writes: the previous secrets go back (the previous pair is whole). Best effort, never raises."""
    p = lambda n: os.path.join(conf, n)  # noqa: E731
    try:  # Fable FR73 #3: a writer of the copy is alive (store.writing = '<pid> <boot id>') - the pair is being written, not torn
        with open(p('store.writing')) as f:
            w = f.read().split()
        # Nano a73-fable X1: a mark of another boot (a power cut mid-write) or of a dead pid is stale: removed, the recovery goes on
        if len(w) == 2 and w[0].isdigit() and int(w[0]) > 0 and w[1] == boot_id() and os.path.exists('/proc/%d' % int(w[0])):
            return False
        os.remove(p('store.writing'))
    except (OSError, ValueError):
        pass
    try:
        with open(p('model.prev.json'), 'rb') as f:
            mp = f.read()
        try:
            with open(p('model.json'), 'rb') as f:
                m = f.read()
        except FileNotFoundError:
            m = mp  # owner 01.12 dup: the cut between the rename to model.prev.json and the new model.json = the model never written
        with open(p('secrets.json'), 'rb') as f:
            s = f.read()
        with open(p('secrets.prev.json'), 'rb') as f:
            sp = f.read()
    except OSError:
        return False
    forget_finish(conf, m, mp)  # security review 111 L-6: an account removal cut after its model was saved is finished now
    if m != mp or s == sp:
        return False
    try:
        os.replace(p('secrets.prev.json'), p('secrets.json'))
        return True
    except OSError:
        return False


LANEDNS_START_WAIT = 5  # s: the lane resolver writes its pid file (slow interpreter start on a loaded box)


OVPN_PACE_SAFE = 6  # owner 25.11: at most 6 OpenVPN logins in 10 minutes


def ovpn_risky(action, version):
    """a12-108 (owner 29.11 ~19:54; UI audit -107: only the page held it): the OpenVPN login values that take the account protection off
    need the page's risk confirmation (ack=risk) in the request - more than OVPN_PACE_SAFE logins in 10 minutes (ovpn_login_pace), no gap
    between logins (ovpn_login_gap = 0) or after an unclean end (ovpn_unclean_pause = 0). Like the stops (Nano n95uiM X1) only a safe
    value passes without it: a missing or non-number value needs the ack first (cmd_setting refuses it anyway)."""
    name = action[4:] if isinstance(action, str) and action.startswith('set:') else None
    v = int(version) if isinstance(version, str) and version.isdigit() else None
    if name == 'ovpn_login_pace':
        return v is None or v > OVPN_PACE_SAFE
    if name in ('ovpn_login_gap', 'ovpn_unclean_pause'):
        return v is None or v == 0
    return False


def test_beside(model, act, wg_real, cfg):
    """a12-112 outage (owner 30.11 ~18:55: «не должно быть ситуации, когда больше 3 минут нет интернета при том, что реально серверы живые»;
    the bridge on): the continuous test goes on BESIDE a real WireGuard walk step - before, every blocking step of a long walk (~11 s per
    server) abandoned the batch and started none, so the test found nothing until the walk was over (a live server at the end of a list of
    20 = about 4 minutes in the dark). Only the server of the action itself (and its host: one key on two endpoints of one server breaks
    both) is kept out: a batch holding it is abandoned without a verdict, a new batch never takes it. An action whose server cannot be named
    (or the bridge off) = the -110 rule: the batch goes. -> (beside, clash(sid) -> bool). Lua twin: ov_main.test_beside."""
    if not wg_real or cfg.get('bridge') != 'on':
        return False, None
    sid = act.get('server')
    if act.get('do') == 'restart':
        tt = next((x for x in model.get('tunnels', []) if x.get('id') == act.get('tunnel')), None)
        sid = tt.get('active') if tt is not None else None
    hosts = {x.get('id'): x.get('host') for x in model.get('servers', []) if isinstance(x, dict)}
    host = hosts.get(sid) if isinstance(sid, str) else None
    if not host:
        return False, None
    return True, lambda x: x == sid or hosts.get(x) == host


def _ovpn_epf(t):
    """a12-83 R82-06: the facts of ov_ovprof.pick for an executor - its member's failure episode, when there is one; a12-110: testing =
    the continuous test while every member of its pair is dead (App.test_step: no soft hold, the account's pace only)."""
    f = {'ep': t.ep} if getattr(t, 'ep', None) is not None else {}
    if getattr(t, 'testing', False) is True:
        f['testing'] = True
    if getattr(t, 'probe', None) is not None:  # a12-111 probewalk: the probe's view (ov_ovprof.probe_view, App.ovpn_probe_in)
        f['probe'] = t.probe
    return f or None


RESERVE_HS_WAIT = 25  # a13-119: the handshake wait of the move to the reserve PROVIDER (see prov_move)


class App:
    def __init__(self, conf, ram, out=print):
        self.conf, self.ram, self.out = conf, ram, out
        os.makedirs(ram, mode=0o700, exist_ok=True)
        self._ro_busy, self._ro_refused, self._ro_rel_t = False, set(), None  # a12-107: see flash_ro_init
        self._ro_new = self.flash_ro_init()  # a12-107 (critic M-3): FIRST - the settings and the secrets below come from the RAM shadow
        store_recover(conf)  # Nano indep p2 X2: a copy torn by a power cut between secrets.json and model.json goes back whole
        secrets = ov_exec.read_json(self.p('secrets.json'))
        self.ctx = ov_exec.Ctx(conf, ram, secrets if isinstance(secrets, dict) else {}, self._event)
        s = ov_exec.read_json(self.p('settings.json'))
        self.settings = dict(SETTINGS)
        if isinstance(s, dict):
            self.settings.update({k: v for k, v in s.items() if k in SETTINGS and _same_type(k, SETTINGS[k], v)})
        self.settings_bad = s is False or (s is not None and not isinstance(s, dict))
        self._lane_chars = {}  # product lane characters {dst_net<id>: character} (product_apply)
        self._glw_t, self._glw0, self._glw_key = None, None, None  # the GL failover watch (gl_watch)
        self._ptrace, self._ptp, self._ptms = False, {}, 0  # a12-107 probe: the router-side probe trace (ptrace)
        self._gls_t = None  # -73 indep: the last comparison of GL with the module's copy (gl_sync)
        self._prod, self._prod_t = {}, None  # the product settings the daemon follows (status 'product') and when they were read
        if self.settings_bad:  # stage A (№22): unreadable settings = the strictest variant (VPN-OWN-103)
            self.settings.update(STRICT)
        self._wan_mtu = None
        self._wan_devs, self._wan_read = [], False  # a12-97 S-01: the WAN devices of this process (wan_devs_read)
        self._ready = None  # stage A: set by every tick; None = an owner command computes it (ready_devs)
        self._idpub = None
        self._fw, self._fw_fail, self._status_only = None, None, False  # a72c B7: the firewall backend of this process (fw_backend)
        self._ct = None  # a12-86: does this nft take the original-port DNS deny (ov_exec.detect_ct; None = not known yet)
        self._ct_fail = None  # a12-86 Nano n86dnsct X1: the clock of the last probe that could not tell (retried after 30 s)
        self._daemon = False
        self._locked = False
        self._gate_t = None
        self._frozen = False
        self._frozen_code = None  # Opus 22.11 OP-M4: the code of the return that left the kernel frozen
        self._hold_t = None  # (14): the uptime of the last confirmation check of this process
        self._settle = None  # a12-100: the kernel items of the last check «GL before = after» still to compare after GL settled (gl_check)
        self._needs_owner = set()  # A81-08: the reasons VPN-OWN-226 was said for in this process (once each)
        self._wan_tcp = False
        self._ov = {}  # stage Б: {OpenVPN member id: ov_ovrun.Tunnel} (the processes are children of this daemon)
        self._ovcheck = {}  # {tid: {'dev', 'verdict', 'code'}} the last check of every OpenVPN member
        # stage B part 2 (asynchronous start/repair, lesson A-5): {tid: generation of the executor job that ov_ctl waits
        # for (start_pending)} and {tid: final result of a job finished in this tick} - settled by ovpn_settle
        self._ovjob, self._ovfin, self._ovref = {}, {}, {}  # a12-98: + the refresh jobs
        self._ovmarks, self._ovadopt = {}, {}  # a12-82: the account's gap / unclean anchors; the processes kept for adoption
        self._ovnull = {}  # Fable stage 6 B-1: {spare without a session: since when it has no probe verdict}
        self._ovslot, self._ovclaim, self._ovprobe_seen, self._ovrank = {}, {}, None, {}  # a12-111 onesession: the session plan, the carry claims, ovprobe facts
        self._ovwait = {}  # a12-96: {tid: (action code, wait code, retry_at)} the login wait last said by ovpn_action (said once, not every tick)
        self._ovcaps = None  # a12-73: the launch of the openvpn binary (ovpn_caps)
        self._warm = None  # the background check in flight: {'dev', 'tunnel', 'server', 'pub', 't0'} (one at a time)
        self._test = None  # a12-110: the continuous test {'since', 'cursor', 'batch': [{'tunnel', 'server', 'pub'}] | None, 't0'}
        self.root = ''  # stage Б part 4: prefix of the service files (tests); '' on the router
        self._nw, self._kmsg = {}, None  # lesson 12: the watchdog RAM state and the /dev/kmsg reader of this daemon
        # a12-82 (owner 26.11: statistics of every transition): the stopwatch of the daemon (ov_trans; None = not the daemon: an owner
        # command or the status never times anything), its summary, the last flash write and whether RAM holds newer records
        self._trans, self._trans_now, self._trans_sm, self._trans_flash, self._trans_dirty = None, None, None, None, False
        # a12-103 flash: the times of this process's flash writes of channel transitions (the journal ov_tlog and the summary: the wear
        # caps ov_tlog.HOUR_CAP) and whether the stale channel records of a predecessor daemon of this boot were looked at
        self._tlog_w, self._trans_fw, self._tlog_fresh = [], [], False
        # a12-108 tg: the boot timeline of this daemon (ov_boottl; None = not the daemon) and its last alive stamp on flash (clock, net)
        self._bt, self._alive_t, self._alive_net, self._alive_ok = None, None, None, False
        # a12-107 usb: the stick state of this daemon (None = not looked yet / not the daemon), the buffered event lines and history
        # records, the last flush, the next look, the last read of /proc/mounts and its stick set, the copies' last content, the setting
        self._usb, self._usb_buf, self._usb_hist, self._usb_last, self._usb_next = None, ov_usb.new_buf(), ov_usb.new_buf(), None, None
        self._usb_mt, self._usb_sig, self._usb_copied, self._usb_pend, self._usb_copy_t, self._usb_diag_t, self._usb_sett = \
            None, None, {}, {}, None, None, None
        self._usb_rec_take, self._usb_rec_since = None, None  # a12-108 (e): the take the recording's «since» belongs to, its wall time
        self._usb_mblock = {}  # a12-108 (d): {settings file: the blocked content's signature} - VPN-OWN-429 once per file and content
        # a12-107 failure modes: {stick key: held until} (I/O errors, USB resets, slowness), the kernel kinds waiting for usb_tick, when each
        # kind was said, the identity of the last stick used (another stick = VPN-OWN-406)
        self._usb_bad, self._usb_kinds, self._usb_ksaid, self._usb_ident = {}, [], {}, None
        # critic H-1: the writer role (its own process), the note / batch counters, the batches dropped, the hung writer said, the last spawn
        self._usb_writer, self._usb_nseq, self._usb_bseq, self._usb_lostn, self._usb_hung, self._usb_spawn_t = False, 0, 0, 0, False, None
        # the failure matrix: holds in a row (M-011), the sticks seen at the last read (M-033), the takes (M-014), the batch slowness (M-060),
        # the internal errors and when one was said (M-032), the daemon's own counters and the stick-absent reminder (M-029 / M-001)
        self._usb_badn, self._usb_keys, self._usb_take, self._usb_slows, self._usb_errs, self._usb_errt = {}, [], 0, [], 0, None
        self._usb_dtake, self._usb_dfile, self._usb_absent, self._usb_remind, self._usb_tt = None, None, None, None, None
        # a12-109 the writer: the looks in a row without a usable stick (the re-check 15 -> 60 -> 300 s), the last verified write to the
        # stick in use (a batch or the watchdog's test), the last cheap check, since when no stick works after a loss / a failed test (and
        # whether the disk was in sysfs at the take), the USB power control of the stick in use {path, prev, state}, when VPN-OWN-493 was
        # said and when the watchdog last switched the autosuspend off
        self._usb_retry, self._usb_ok_t, self._usb_wchk, self._usb_lost_t, self._usb_sysblk = 0, None, None, None, False
        self._usb_pwr, self._usb_pwr_t, self._usb_fix_t = None, None, None
        # 30.11 (a12-110): the USB partition each kernel kind named (the daemon hands it to the writer), the writer's own check process
        # 30.11 (a12-110): the stick identity - the key of the unknown stick said, the serial of a stick this writer prepared, the labels text
        self._usb_unk, self._usb_prepared, self._usb_btext, self._usb_warn = None, None, '', None
        self._usb_kdev, self._usb_fsck_proc, self._usb_kdirty = {}, None, set()  # + the writer: partitions a dirty kernel line named
        # a12-108 «одно ядро данных»: the sequence of the published snapshot, the last code said, the snapshot lines for the stick
        self._core_seq, self._last_code, self._usb_stl = 0, None, []
        # a12-111 stick week: the internet-loss recorder (ov_netlog) - its state, the flash history, this loop's observation, a syslog
        # excerpt to take at the end of the loop, the last netwd sample (route / WAN link / conntrack), the last RAM write
        self._nl, self._nl_hist, self._nl_obs, self._nl_seen, self._nl_sys, self._nl_smp = None, None, None, False, None, None
        self._dw = None  # a12-111 rc4: the DNS watchdog state (ov_dnswd; <ram>/dnswd.json)
        self._dw_busy = 0  # rc4b: rounds in a row the previous probe round's .tmp stood (ov_dnswd.ORPHAN)
        self._nl_dirty, self._nl_w, self._nl_hpend = False, None, False
        # a12-108 the recovery kit: the last kit look, when the first copy of the newest generation was written, the generation and the
        # take whose «kit incomplete» was said, the damaged copies said
        self._kit_t, self._kit_t1, self._kit_gen, self._kit_said, self._kit_bad = None, None, None, None, set()
        self.flash_ro_arm()  # a12-107: the hook says VPN-OWN-388 (now that say() works); a state found above by the mount table is said here

    # a12-107 (stand -105 E4, 29.11: the UBIFS overlay turned read-only after a power cut; every flash write of the module failed, the daemon
    # crash-looped, the watchdog's returns to GL failed): THE READ-ONLY FLASH. Every process of the module sets ov_exec's RAM shadow to its
    # RAM dir; the state is on when another process of this boot found it (<ram>/flash-ro.json, silently), when the mount table shows
    # /overlay read-only, or when a flash write meets EROFS (ov_exec). The first finder says VPN-OWN-388 (journal, Telegram notice, the
    # page's status `flash_ro`). Then the module runs from RAM: the kill switch and the current carriers stay, the walk goes on, every
    # flash write goes to the RAM shadow; a return to GL or an enable (they must write GL's settings - a write failing halfway would leave
    # GL half off) is refused with VPN-OWN-389; a daemon whose mode is a transition it cannot finish stays alive and idle (flash_ro_idle:
    # no exit = no procd crash loop); the watchdog never starts a return while /overlay is read-only.
    FLASH_RO_FILE = 'flash-ro.json'

    def flash_ro_init(self):
        """The first step of every process: the state (no hook yet) -> 'mount' when the mount table found it now (said by flash_ro_arm),
        else None (writable, or found by another process of this boot: the RAM mark, said there)."""
        ov_exec.FLASH_RO.update(on=False, why=None, ram=self.ram, hook=None)
        if os.path.exists(self.r(self.FLASH_RO_FILE)):
            ov_exec.ro_enter('marker')
            return None
        try:
            with open(ov_exec.MOUNTS) as f:
                text = f.read()
        except OSError:
            text = ''
        if ov_exec.mounts_ro(text) is True:
            ov_exec.ro_enter('mount')
            return 'mount'
        return None

    def flash_ro_arm(self):
        ov_exec.FLASH_RO['hook'] = self._flash_ro_hook
        if self._ro_new:
            self._flash_ro_hook(self._ro_new)
        return ov_exec.FLASH_RO['on']

    def flash_ro(self):
        return ov_exec.FLASH_RO['on'] is True

    def flash_ro_enter(self, why):
        """An EROFS error raised past ov_exec (a tick, the boot): the state on, said once."""
        return ov_exec.ro_enter(why)

    def _flash_ro_hook(self, why):
        if self._ro_busy:
            return
        self._ro_busy = True
        try:
            try:
                ov_exec.write_json(self.r(self.FLASH_RO_FILE), {'t': round(self.ctx.clock(), 3), 'why': why, 'pid': os.getpid()}, sync=False)
            except OSError:
                pass
            if ov_exec.ro_said(self.ram):  # critic L-8: one process of the boot says it
                self.say(C('OWN-FLASH-RO'), [['why', why], ['mode', self.mode()]])
        finally:
            self._ro_busy = False

    def flash_ro_view(self):
        """The page's status: None (the flash is writable) or {'why', 't'} (t = the uptime it was found, None = unknown)."""
        if not self.flash_ro():
            return None
        mk = ov_exec.read_json(self.r(self.FLASH_RO_FILE))
        mk = mk if isinstance(mk, dict) else {}
        t = mk.get('t') if isinstance(mk.get('t'), (int, float)) and not isinstance(mk.get('t'), bool) else None
        why = mk.get('why') if isinstance(mk.get('why'), str) else ov_exec.FLASH_RO['why']
        return {'why': why, 't': t}

    def flash_ro_refused(self, action, reason, more=()):
        """VPN-OWN-389 for an action that must write the flash, or None when the flash is writable. Said once per action and reason in a
        process (critic M-2: the daemon's automatic returns - setting off, the gate, all dead - never repeat it every tick; the callers treat
        it like VPN-OWN-144: the walk goes on)."""
        if not self.flash_ro():
            return None
        code = C('OWN-FLASH-RO-REFUSED')
        if (action, reason) in self._ro_refused:
            return code
        self._ro_refused.add((action, reason))
        return self.say(code, [['action', action], ['reason', reason], ['mode', self.mode()]] + list(more))

    def owner_write_refused(self, what):
        """a12-107 (Nano integ107 X1): an owner's save that must persist (a setting, an edit of the copy, a lane list, «Обновить из GL» /
        «Заменить копию из GL», the confirmation) would land only in the RAM shadow on a read-only flash and vanish at the next reboot while
        the page said «saved» -> VPN-OWN-389 (action=<what>, reason=owner-write), nothing changed; None = the flash is writable. The
        module's own runtime state keeps using the shadow."""
        return self.flash_ro_refused(what, 'owner-write')

    RO_RELEASE_EVERY = 10  # s between two checks of GL's VPN while the flash is read-only (= HOLD_EVERY)

    def flash_ro_release(self, by):
        """Critic 107 M-1: with the read-only flash a return to GL cannot write GL's settings - but when GL's own VPN answers already (an
        interrupted return whose GL settings were back on flash, an interrupted enable that took nothing of GL) the rest of the return is
        RAM-only: our kernel objects and the kill switch go, the init's boot block is lifted, the mode reads off (in the RAM shadow - the flash
        keeps its mode: after a reboot the boot block and this check run again). The check = the hold's confirmation of GL's clients
        (ov_plan.gl_hold_cmd: the copy's LAN carriers, else the clients it saw up, else GL's clients with autostart). -> VPN-OWN-230 or None.
        Critic 107 HIGH-1: only when nothing of GL is left taken (gl_ro_taken: no family record, no neutral mark, every item of the copy
        back) - else VPN-OWN-389 gl=<items> once and the block stays (on this flash nobody could give GL its kill switch back)."""
        if not self.flash_ro():
            return None
        self._ro_rel_t = self.ctx.clock()
        b = self.gl_backup_read()
        taken = self.gl_ro_taken(b)
        if taken:
            self.flash_ro_refused('return-gl', by, [['gl', ','.join(taken)]])
            return None
        devs = []
        if isinstance(b, dict):
            devs = list(ov_plan.gl_carriers(b)) or [c for c in (b.get('up') or []) if isinstance(c, str)]
        if not devs:
            f = self.gl_facts(auto=True)
            auto = f.get('auto') if isinstance(f.get('auto'), dict) else {}
            devs = sorted(n for n in (f.get('names') or []) if auto.get(n) != '0')
        argv = ov_plan.gl_hold_cmd(devs, self.settings['probe_targets'])
        if argv is None:
            return None
        rc, out, _ = self.ctx.run(argv, timeout=ov_plan.gl_hold_budget(devs, self.settings['probe_targets']))
        a = ov_plan.gl_hold_read(out if rc == 0 else '')
        if a is None or not a['ready']:
            return None
        self._remove_ours(self.model() or {'channels': [], 'tunnels': []})
        self.dns_stop()
        self.set_mode('off')  # the RAM shadow (the flash is read-only)
        self.guard_lift('flash-ro')
        self.walk_clear()
        return self.say(C('OWN-GL-HOLD-CONFIRMED'), [['by', by], ['dev', a['ready']], ['flash', 'ro']])

    def flash_ro_idle(self):
        """The daemon with the read-only flash and a mode it cannot finish (enabling / restoring without a hold / unknown): alive - the kill
        switch or the boot block as they are, the heartbeat for the watchdog, no exit (procd would count a crash loop) - and every
        RO_RELEASE_EVERY s the RAM-only end of the return when GL's own VPN answers (flash_ro_release, critic M-1). Ends when the mode reads
        on or off."""
        while True:
            m = self.mode()
            if m in ('on', 'off'):
                return C('OWN-FLASH-RO')
            self.heartbeat(True)
            if self._ro_rel_t is None or self.ctx.clock() - self._ro_rel_t >= self.RO_RELEASE_EVERY:
                self._ro_rel_t = self.ctx.clock()
                if self.lock(wait=5):
                    try:
                        if self.mode() not in ('on', 'off'):
                            self.flash_ro_release('flash-ro-' + m)
                        if self.mode() not in ('on', 'off'):
                            self.flash_ro_guard()  # nanohigh (Nano A-hunt H07): the kill switch is checked while idle too
                    finally:
                        self.unlock()
                continue
            self.ctx.sleep(max(min(self.settings['tick'], self.RO_RELEASE_EVERY), 1))

    def flash_ro_guard(self):
        """nanohigh (Nano A-hunt H07/H08): the RO-idle daemon runs no tick, so no tick_guard - a firewall reload of GL meanwhile (fw3
        flushes our iptables part; our nft table deleted) stayed unrepaired until the next boot. Every RO_RELEASE_EVERY s one kernel read:
        our nft table missing (or, under the iptables backend, our hooks) -> the kill switch of the applied state again (killswitch_rearm:
        no flash write, VPN-OWN-363 when its result changes). -> None (no model / an unread kernel / nothing missing) or the rearm's result."""
        model = self.model()
        if model is None:
            return None
        o = self.kernel(model).get('observed')
        if o is None or (o.get('nft_present') and o.get('nft_broken') is not True  # a13-137 C2: a broken table is rearmed too
                         and (self.fw_backend() != 'ipt' or o.get('ipt_hooked'))):
            return None
        return self.killswitch_rearm(o.get('nft_broken') is True)  # a13-137 R11: a broken one rebuilt

    # files ----------------------------------------------------------------------------------------------------------
    def p(self, name):
        return os.path.join(self.conf, name)

    def r(self, name):
        return os.path.join(self.ram, name)

    def _event(self, line):
        path = self.r('events.log')
        try:
            if os.path.exists(path) and os.path.getsize(path) > EVENTS_MAX:
                os.replace(path, path + '.1')
            with open(path, 'a') as f:
                f.write('%.3f %s\n' % (self.ctx.clock(), line))
        except OSError:
            pass
        if self._usb is not None and self._usb.get('target') == 'usb':  # a12-107 usb: the mirror (wall + uptime: it spans boots)
            try:
                w = self.ctx.wall()
                ov_usb.buf_add(self._usb_buf, '%d %.3f %s\n' % (int(w) if isinstance(w, (int, float)) and w > 0 else 0, self.ctx.clock(), line))
            except (OSError, ValueError, TypeError):
                pass

    def say(self, code, fields=()):
        self._last_code = code  # a12-108: the core snapshot names the last code
        line = ov_journal.line(code, list(fields))
        self._event(line)
        self.glog_put('E', line)  # a12-111 glog: every line of every process into the state journal (RAM; the copiers take it)
        if self._nl is not None and self._nl['open']:  # a12-111 stick week: a step of the open internet-loss episodes
            try:
                ov_netlog.feed(self._nl, self.ctx.clock(), code, fields)
                self._nl_dirty = True
            except (ValueError, TypeError, KeyError, AttributeError):
                pass
        if self._trans is not None:
            self.trans_feed(code, fields)
        self.out(line)
        self._last_told = self.notice(code, fields)  # critic -110 M-5: the kind told (queued for Telegram) or None (held / not a notice)
        self._stop_note(code, fields)
        return code

    def probe_note(self, code, fields):
        """Report a probe or owner-walk event without interrupting its decision."""
        try:
            self.say(code, fields)
        except Exception as e:
            try:
                self._event('probe-note %s %s' % (code, type(e).__name__))
            except Exception:
                pass
            return False
        return True

    # a12-82: the transition statistics (ov_trans) - the module only OBSERVES its own journal lines and the tick's probes ------------
    TRANS_FILE = 'transitions.json'  # <conf>/ (flash, at most every ov_trans.FLASH_EVERY s) and <ram>/ (every finished transition)

    def trans_read(self):
        """The summary: the RAM copy (newer, survives a daemon restart) or the flash copy (survives a reboot); damaged = empty."""
        x = ov_exec.read_json(self.r(self.TRANS_FILE))
        if not isinstance(x, dict):
            x = ov_exec.read_json(self.p(self.TRANS_FILE))
        return ov_trans.summary_clean(x)

    def trans_feed(self, code, fields):
        try:
            now = self._trans_now if self._trans_now is not None else self.ctx.clock()
            before = self._trans_opens()
            recs = ov_trans.feed(self._trans, now, self.ctx.clock(), code, fields)
            self.trans_done(recs)
            self.tlog_switch(before, recs)
        except (OSError, ValueError, KeyError, TypeError):
            pass  # the statistics never break the module

    def _trans_opens(self):
        """a12-103 flash: {channel: {'t0', 'from', 'fs', 'fp'}} of the stopwatch's open transitions (a copy)."""
        op = (self._trans or {}).get('open') or {}
        return {ch: {'t0': o.get('t0'), 'from': o.get('from'), 'fs': o.get('fs'), 'fp': o.get('fp')} for ch, o in op.items()}

    def tlog_switch(self, before, recs):
        """a12-103 flash: the channel transitions of the stopwatch into the flash journal (ov_tlog.switch): at most ONE synced write when a
        transition began, ended or was dropped (a begin over the wear cap is skipped; an end of a written begin is always written)."""
        after = self._trans_opens()
        if before == after and not recs and self._tlog_fresh:
            return False
        now = self.ctx.clock()
        lg = self.tlog_read()
        changed = False
        if not self._tlog_fresh:  # a new daemon: the open channel records of a predecessor of this boot died with its stopwatch
            self._tlog_fresh = True
            changed = bool(ov_tlog.stale(lg, self.ctx.boot_id()))
        may = not ov_tlog.capped(self._tlog_w, now, 'switch')
        changed = ov_tlog.switch(lg, before, after, recs, self.ctx.boot_id(), now, self.tlog_wall(), C('OWN-TRANSITION'), may) or changed
        if not changed:
            return False
        self._tlog_w = [t for t in self._tlog_w if 0 <= now - t < 3600] + [now]
        return self._tlog_write(lg, 'switch', 'switch')

    def trans_view(self, model, probes, st):
        """-> the view of ov_trans.observe: every channel's carrier and whether the probe through it answered in this tick, the
        server and the protocol of every tunnel (an OpenVPN member: the executor's current host id), the WAN and the bridge."""
        tun = {}
        for t in model.get('tunnels', []):
            tun[t['id']] = {'server': t.get('active'), 'proto': 'wg'}
        for e in ov_mode.ovpn_members(model):
            x, sid = self._ov.get(e['id']), None
            if x is not None and x.idx is not None:
                srv = x.entry.get('servers') or []
                if 0 <= x.idx < len(srv) and isinstance(srv[x.idx].get('id'), str):
                    sid = srv[x.idx]['id']
            tun[e['id']] = {'server': sid, 'proto': 'ovpn'}
        chans = {}
        fl = getattr(self, '_follow', None) or {}
        for c in model.get('channels', []):
            if c.get('active'):
                # a13-128 (MT6000 06.12: lane c4 «lost» 600-731 s while it rode the pair): a lane that rides the pair's carrier is measured
                # through THAT carrier - its own OpenVPN is down by design (VPN-OWN-705), the traffic goes with the pair
                car = (fl.get(c['id']) or {}).get('via') or c['active']
                chans[c['id']] = {'carrier': car, 'members': list(c.get('members') or []),
                                  'ok': (probes.get(car) or {}).get('ok') is True,
                                  'skip': car not in probes}  # a12-113: left out of this tick (its executor job decides)
        br = st.get('bridge') if isinstance(st.get('bridge'), dict) else {}
        return {'wan': st.get('wan'), 'bridge': br.get('from'), 'channels': chans, 'tunnels': tun}

    TRANS_RESET = 'trans-reset.json'  # <ram>: the owner's request (RPC trans_reset) for the daemon, which owns the summary

    def trans_reset_request(self):
        """a12-119 (owner 03.12 «Сбросить» in the transitions section): a request file for the daemon (VPN-OWN-703 phase=REQUESTED)."""
        ov_exec.write_json(self.r(self.TRANS_RESET), {'t': self.ctx.clock()}, sync=False)
        code = self.say(C('OWN-TRANS-RESET'), [['phase', 'REQUESTED']])
        return {'done': True, 'code': code, 'phase': 'REQUESTED'}

    def trans_reset_take(self):
        """The daemon, once per tick: a fresh request -> the old summary goes to <conf>/archive/transitions-<time>.json (flash, once), the summary starts
        anew (RAM + flash), VPN-OWN-703 phase=DONE. A stale request (older than 300 s) is dropped. The event journal / the stick are not touched."""
        path = self.r(self.TRANS_RESET)
        raw = ov_exec.read_json(path)
        if raw is None:
            return
        try:
            os.unlink(path)
        except OSError:
            pass
        t0, now = (raw.get('t') if isinstance(raw, dict) else None), self.ctx.clock()
        if not isinstance(t0, (int, float)) or isinstance(t0, bool) or not 0 <= now - t0 <= 300:
            return
        old = self._trans_sm if self._trans_sm is not None else self.trans_read()
        arch = 'none'
        try:
            d = self.p('archive')
            os.makedirs(d, exist_ok=True)
            w = self.ctx.wall()
            stamp = time.strftime('%Y%m%d-%H%M%S', time.gmtime(w)) if self.clock_synced() and isinstance(w, (int, float)) else 'b%d' % int(now)
            ov_exec.write_json(d + '/transitions-' + stamp + '.json', old, sync=True)
            arch = 'flash'
        except (OSError, ValueError, TypeError):
            arch = 'none'
        self._trans_sm = ov_trans.summary_new()
        # a13-125 (owner 05.12 «за 24 часа не должно сбрасываться, информация за 24 часа обобщённая»): the reset clears the table of kinds; the list of
        # the recent transitions stays, so the tiles «За 24 часа» keep counting the last day
        self._trans_sm['recent'] = list(old.get('recent') or []) if isinstance(old, dict) else []
        w = self.ctx.wall()
        if self.clock_synced() and isinstance(w, (int, float)) and not isinstance(w, bool):
            self._trans_sm['since'] = int(w)  # a13-125: the flash journal's older power-cut lines are not shown after the reset
        self._trans_dirty = True
        ov_exec.write_json(self.r(self.TRANS_FILE), self._trans_sm, sync=False)
        self.trans_flush(now, True)
        self.say(C('OWN-TRANS-RESET'), [['phase', 'DONE'], ['archive', arch]])

    def trans_observe(self, model, probes, st, now):
        if self._trans is None:
            return
        try:
            self.trans_reset_take()  # a12-119: the owner's «Сбросить»; Nano a119 X1: a failing write (a read-only flash) never takes the tick down (the Lua twin: pcall)
        except (OSError, ValueError, TypeError):
            pass
        try:
            self._trans_now = now
            if self._trans_sm is None:  # a new daemon: a RAM copy newer than the flash copy (a daemon restart) is written once
                self._trans_sm = self.trans_read()
                fl = ov_exec.read_json(self.p(self.TRANS_FILE))
                self._trans_dirty = self._trans_sm != ov_trans.summary_clean(fl)
            before = self._trans_opens()
            view = self.trans_view(model, probes, st)
            recs = ov_trans.observe(self._trans, now, view)
            self.trans_done(recs)
            self.tlog_switch(before, recs)
            self.trans_flush(now)
            self.bt_observe(model, view, now)  # a12-108 tg: the first answers of this boot
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass
        try:  # a12-112 stats (owner 02.12): the 24-hour timeline of the LAN carrier (ov_tline; never breaks the tick)
            ov_tline.observe(self, model, self.trans_view(model, probes, st), st, now)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass
        try:  # a12-117 stats (owner 03.12): the 24-hour traffic and the speed per minute (ov_traffic; never breaks the tick)
            ov_traffic.observe(self, now)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass

    def trans_done(self, recs):
        """Finished transitions -> one journal line each (VPN-OWN-203), the summary (RAM at once, flash by trans_flush)."""
        if not recs:
            return
        if self._trans_sm is None:
            self._trans_sm = self.trans_read()
        w = self.ctx.wall()
        w = int(w) if isinstance(w, (int, float)) and not isinstance(w, bool) and w > 0 else None
        for rec in recs:
            self.say(C('OWN-TRANSITION'), ov_trans.fields(rec))
            ov_trans.add(self._trans_sm, rec, w)
            self.usb_hist(rec, w)  # a12-107 usb: the long history on the stick
        self._trans_dirty = True
        ov_exec.write_json(self.r(self.TRANS_FILE), self._trans_sm, sync=False)
        self.trans_flush(self.ctx.clock(), True)
        self.usb_flush(self.ctx.clock(), True)

    def trans_flush(self, now, done=False):
        """The flash copy: only when RAM holds a newer record and the last flash write is >= FLASH_EVERY s ago (failures are rare:
        at most one write per finished transition and at most one per 10 minutes). a12-103 flash (owner 29.11: «гарантия после обрыва»):
        a finished transition (done) is written AT ONCE - a power cut minutes later never loses it - while this process wrote fewer than
        ov_tlog.HOUR_CAP such copies in the last hour (a stand storm falls back to the 10-minute cadence)."""
        if self._trans_sm is None or not self._trans_dirty:
            return
        # a12-107 usb: with the stick (or «stick only» without one) the flash copy keeps the 10-minute cadence (the stick has every record)
        if not (done and self.usb_flash_now() and not ov_tlog.capped(self._trans_fw, now, 'switch')) \
                and not ov_trans.flash_due(self._trans_flash, now, True):
            return
        self._trans_flash = now
        self._trans_fw = [t for t in self._trans_fw if 0 <= now - t < 3600] + [now]
        ov_exec.write_json(self.p(self.TRANS_FILE), self._trans_sm, sync=True)
        self._trans_dirty = False

    # a12-103 flash: the transition journal on flash (ov_tlog, <conf>/trans-log.json): two synced writes per transition ---------------
    def tlog_read(self):
        return ov_tlog.clean(ov_exec.read_json(self.p(ov_tlog.FILE)))

    def tlog_wall(self):
        """The wall clock for the journal only when it is synchronised (else None: the uptime and the boot id still order the records)."""
        try:
            w = self.ctx.wall()
            return int(w) if self.clock_synced() and isinstance(w, (int, float)) and w > 0 else None
        except (OSError, ValueError, TypeError, KeyError):
            return None

    def _tlog_write(self, lg, what, kind):
        try:
            ov_exec.write_json(self.p(ov_tlog.FILE), lg, sync=True)
            return True
        except (OSError, ValueError, TypeError) as e:
            self.say(C('OWN-TLOG-FAILED'), [['what', what], ['kind', kind], ['error', type(e).__name__]])
            return False

    def _tlog_said(self, moved):
        for r in moved:
            self.say(C('OWN-TRANS-POWERCUT'), [['kind', r['k']], ['key', r['key']], ['since', r.get('w')], ['up', r['u']],
                                               ['action', r.get('a')]])

    def tlog_begin(self, key, kind, ids=None):
        """A transition starts (before its first destructive step): open record on flash (an open record of another boot found here = a
        cut the boot did not see: VPN-OWN-380 action=later). -> True when written. Never raises: the journal never stops a transition."""
        try:
            now = self.ctx.clock()
            if ov_tlog.capped(self._tlog_w, now, kind):
                return False
            lg = self.tlog_read()
            moved = ov_tlog.interrupted(lg, self.ctx.boot_id(), 'later', C('OWN-TRANS-POWERCUT'))
            if not ov_tlog.begin(lg, key, kind, self.ctx.boot_id(), now, self.tlog_wall(), ids) and not moved:
                return False
            if kind not in ov_tlog.MODE_KINDS:
                self._tlog_w = [t for t in self._tlog_w if 0 <= now - t < 3600] + [now]
            ok = self._tlog_write(lg, 'begin', kind)
            self._tlog_said(moved)
            return ok
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            return False

    def tlog_end(self, key, code, ids=None):
        """The transition ended with `code` (any code: the result as the caller returns it). Nothing open under key = nothing written."""
        try:
            lg = self.tlog_read()
            r = ov_tlog.finish(lg, key, code, self.ctx.clock(), self.tlog_wall(), ids, self.ctx.boot_id())
            if r is None:
                return None
            self._tlog_write(lg, 'end', r['k'])
            return r
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            return None

    def tlog_boot(self, action):
        """The boot (cmd_boot, before anything else): every open record of an earlier boot = a transition cut by the power -> done with
        i=1 and what this boot does with it (ov_tlog.ACTIONS), one write, VPN-OWN-380 per record (the journal, the page and Telegram)."""
        try:
            lg = self.tlog_read()
            moved = ov_tlog.interrupted(lg, self.ctx.boot_id(), action, C('OWN-TRANS-POWERCUT'))
            if moved:
                self._tlog_write(lg, 'boot', moved[0]['k'])
                self._tlog_said(moved)
            return moved
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            return []

    def flash_sweep(self):
        """a12-103 flash: the boot removes the temporary files of a write the power cut (older than ov_exec.PENDING_AGE s) - VPN-OWN-381."""
        try:
            names = ov_exec.pending_sweep(self.conf)
        except OSError:
            names = []
        if names:
            self.say(C('OWN-FLASH-LEFTOVER'), [['names', ','.join(names[:8])], ['n', len(names)]])
        return names

    # a12-107 usb (owner 29.11 11:45 «писать на флешку - хорошая идея»): the logs on a USB stick (ov_usb: the rules, the layout, the
    # codes). Critic CRITIC-107-OPUS H-1: the daemon NEVER touches the stick - it only keeps the lines in RAM and drops batches into the RAM
    # spool <ram>/usb-spool/; a separate writer process (`usb-writer <daemon pid>`, started and watched by the daemon) looks for the stick,
    # writes the batches and reports its state (<ram>/usb.json with a heartbeat) and its codes (<ram>/usb-notes/, said by the daemon). A
    # stick hung in the kernel stalls only the writer: the daemon sees the stale heartbeat and falls back (VPN-OWN-405 where=hung).
    # C-1: the writer never follows a link on the stick: every directory / file is checked with lstat (a real directory / regular file
    # with one link on the stick's own device), Python opens with O_NOFOLLOW; the mount path itself must be plain (ov_usb.path_ok).
    # Nothing the boot needs is ever written there (ov_usb.allowed). Lua twin: the App:usb_* functions of ov_main.lua.
    USB_MOUNTS = '/proc/mounts'
    USB_PARTS = '/proc/partitions'  # a USB disk the router did not mount (VPN-OWN-400)
    USB_HOST = '/proc/sys/kernel/hostname'
    USB_ROOTS = ov_usb.ROOTS
    USB_FILE = 'usb.json'  # <ram>: the writer's state (+ heartbeat) the daemon and the status read
    USB_CMD = 'usb-cmd.json'  # <ram>: the daemon's setting for the writer
    USB_WPID = 'usb-writer.pid'  # <ram>: the writer's pid
    USB_SPOOL = 'usb-spool'  # <ram>/: the batches the daemon hands to the writer
    USB_NOTES = 'usb-notes'  # <ram>/: the codes the writer hands to the daemon
    USB_DFILE = 'usb-d.json'  # <ram>: the daemon's own counters (lines lost when the RAM spool failed, internal errors) for the status
    USB_PREP = 'usb-prepare.json'  # <ram>: the owner's «Подготовить флешку» request for the writer {name, word, t}
    USB_DEVDIR = '/dev'  # the block devices (tests: a folder of plain files)
    USB_SYSDIR = '/sys'  # sysfs: the device delete + SCSI host rescan that makes the kernel read the new table
    REREAD_WAIT = 20  # s for /dev/<disk>1 and 2 to appear after the rescan
    USB_SWAPS = '/proc/swaps'  # critic 108 M-4: never a disk with an active swap partition
    KIT_SRC = '/usr/lib/homensai-ov/recovery'  # a12-108: the kit sources installed with the package (hs-recover.sh, README, KIT.json)
    OPKG_CONTROL = '/usr/lib/opkg/info/homensai-auto-vpn.control'  # the installed package version
    IPK_DIR = '/tmp'  # the installer uploads the package here
    USB_BOARD = '/tmp/sysinfo/board_name'
    USB_GLVER = '/etc/glversion'

    def usb_flash_now(self):
        """A finished transition goes to the internal flash at once (-103) only when the logs are not on a stick (and not «stick only»)."""
        return self._usb is None or self._usb.get('target') == 'internal'

    # ---- the writer side (its own process; never called by the daemon) ----
    def usb_say(self, code, fields):
        """The writer's code: a note file for the daemon (the daemon says it: journal, page, Telegram); inline (tests) = said at once."""
        if not self._usb_writer:
            return self.say(code, fields)
        self._usb_nseq += 1
        try:
            os.makedirs(self.r(self.USB_NOTES), exist_ok=True)
            ov_exec.write_json(os.path.join(self.r(self.USB_NOTES), ov_usb.batch_name(self.ctx.clock(), self._usb_nseq)),
                               [code, [list(f) for f in fields]], sync=False)
        except (OSError, ValueError, TypeError):
            pass
        return code

    def usb_free(self, d):
        """The free MB of the file system at d (None = unknown)."""
        try:
            s = os.statvfs(d)
            return int(s.f_bavail * s.f_frsize // 1048576)
        except (OSError, AttributeError):
            return None

    def usb_total(self, d):
        """The size MB of the file system at d (None = unknown)."""
        try:
            s = os.statvfs(d)
            return int(s.f_blocks * s.f_frsize // 1048576)
        except (OSError, AttributeError):
            return None

    def usb_labels(self):
        """`block info` (fstools: the partition labels; matrix M-012) -> its text ('' when it cannot run)."""
        rc, out, _ = self.ctx.run(['block', 'info'])
        return out if rc == 0 and isinstance(out, str) else ''

    def usb_timer(self):
        """The clock of the write-test and flush budgets (tests replace it)."""
        return self.ctx.clock()

    def _usb_err(self, e):
        if isinstance(e, ov_usb.Unsafe):
            return 'UNSAFE'
        if isinstance(e, OSError) and e.errno in (errno.ELOOP, errno.ENOTDIR):
            return 'UNSAFE'  # O_NOFOLLOW / O_DIRECTORY met a link: a node on the stick that is not ours (C-1, matrix M-126)
        return ov_usb.err_name(getattr(e, 'errno', None), str(e))

    def usb_lstat(self, p, dfd=None):
        """-> {'type': dir|reg|lnk|other, 'dev', 'nlink', 'size'} of p itself (never followed; relative to the folder fd dfd) or None."""
        try:
            s = os.stat(p, dir_fd=dfd, follow_symlinks=False) if dfd is not None else os.lstat(p)
        except FileNotFoundError:
            return None
        t = 'dir' if stat.S_ISDIR(s.st_mode) else 'reg' if stat.S_ISREG(s.st_mode) else 'lnk' if stat.S_ISLNK(s.st_mode) else 'other'
        return {'type': t, 'dev': s.st_dev, 'nlink': s.st_nlink, 'size': s.st_size}

    def _usb_node(self, dfd, name, want, dev, absent_ok=True):
        st = self.usb_lstat(name, dfd)
        why = ov_usb.check_node(st, dev, want)
        if why == 'absent' and absent_ok:
            return None
        if why != 'ok':
            raise ov_usb.Unsafe(why + ':' + name)
        return st

    def usb_base(self, mount, sub):
        """Matrix M-126: the folder <mount>/<sub> as ONE open directory fd, walked level by level from the mount with O_DIRECTORY |
        O_NOFOLLOW (a level swapped for a link meanwhile = ELOOP / ENOTDIR = unsafe), each level on the stick's own device, created when
        missing. Every later name is opened relative to it (no path is resolved again). -> (fd, dev); the caller closes fd."""
        if not ov_usb.path_ok(mount) or not ov_usb.path_ok('/' + sub):
            raise ov_usb.Unsafe('path')
        flags = os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0)
        fd = os.open(mount, flags)
        try:
            dev = os.fstat(fd).st_dev
            parts = sub.split('/')
            # owner 29.11 14:05: «HomenSAI»; an old lower-case «homensai» is renamed once (case-sensitive file systems)
            if parts[0] == ov_usb.TOP and self._usb_node(fd, ov_usb.TOP, 'dir', dev) is None \
                    and self._usb_node(fd, ov_usb.LEGACY_TOP, 'dir', dev) is not None:
                os.rename(ov_usb.LEGACY_TOP, ov_usb.TOP, src_dir_fd=fd, dst_dir_fd=fd)
            for part in parts:
                try:
                    nfd = os.open(part, flags | getattr(os, 'O_NOFOLLOW', 0), dir_fd=fd)
                except FileNotFoundError:
                    os.mkdir(part, 0o755, dir_fd=fd)
                    nfd = os.open(part, flags | getattr(os, 'O_NOFOLLOW', 0), dir_fd=fd)
                os.close(fd)
                fd = nfd
                if os.fstat(fd).st_dev != dev:
                    raise ov_usb.Unsafe('dev:' + part)
            return fd, dev
        except BaseException:
            os.close(fd)
            raise

    def _usb_ls(self, dfd):
        """The names of the folder fd from a FRESH open of '.' relative to it (no path resolved again, M-126), like the Lua twin's
        nixio.fs.dir of the path. 01.12.2026 (a12-110 usbmirror): on an overlayfs of kernel 7.2 the first listing through a folder fd
        opened before a name was created there misses that name (os.listdir(fd) = dup + fdopendir of the same open file), so the history
        trim never saw the version it had just written and kept MIRROR_KEEP + 1."""
        fd = os.open('.', os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0) | getattr(os, 'O_NOFOLLOW', 0), dir_fd=dfd)
        try:
            return os.listdir(fd)
        finally:
            os.close(fd)

    def _usb_open(self, dfd, name, dev, flags):
        """A regular file of the folder fd, never through a link: lstat before, O_NOFOLLOW, fstat after - and never O_TRUNC (M-126)."""
        self._usb_node(dfd, name, 'reg', dev)
        fd = os.open(name, flags | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0), 0o644, dir_fd=dfd)
        try:
            s = os.fstat(fd)
            if not stat.S_ISREG(s.st_mode) or s.st_nlink != 1 or s.st_dev != dev:
                raise ov_usb.Unsafe('fstat:' + name)
        except BaseException:
            os.close(fd)
            raise
        return fd

    def usb_probe(self, dfd, dev):
        """The write test in the folder fd: probe.tmp written, synced, read back, removed. -> None | the errno name | 'UNSAFE'."""
        name = ov_usb.PROBE
        try:
            if self._usb_node(dfd, name, 'reg', dev) is not None:
                os.remove(name, dir_fd=dfd)
            fd = self._usb_open(dfd, name, dev, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
            try:
                os.write(fd, b'homensai\n')
                os.fsync(fd)
            finally:
                os.close(fd)
            fd = self._usb_open(dfd, name, dev, os.O_RDONLY)
            try:
                ok = os.read(fd, 64) == b'homensai\n'
            finally:
                os.close(fd)
            os.remove(name, dir_fd=dfd)
            return None if ok else 'EIO'
        except (OSError, ov_usb.Unsafe) as e:
            return self._usb_err(e)

    def _usb_state(self, st, code=None):
        st = dict(st, lost=self._usb_lostn, take=self._usb_take, errs=self._usb_errs)
        if code is not None:
            st['code'] = code
        elif isinstance(self._usb, dict) and self._usb.get('code'):
            st['code'] = self._usb['code']
        self._usb = st
        self.usb_beat()
        return st

    def usb_beat(self):
        """The writer's state with its heartbeat (<ram>/usb.json, RAM): the daemon and the status read it."""
        st = self._usb if isinstance(self._usb, dict) else {'target': 'internal', 'why': 'starting'}
        try:
            out = {k: st[k] for k in ov_usb.KEPT if st.get(k) is not None}
            out['errs'] = self._usb_errs
            out['hb'] = self.ctx.clock()
            if st.get('target') == 'usb':  # a12-109 the watchdog: the last verified write, the USB power control, the last fix
                for k, v in (('ok', self._usb_ok_t), ('pwr', (self._usb_pwr or {}).get('state')), ('fix', self._usb_fix_t)):
                    if v is not None:
                        out[k] = v
            ov_exec.write_json(self.r(self.USB_FILE), out, sync=False)
            base = st.get('base') if st.get('target') == 'usb' and isinstance(st.get('base'), str) else None
            if base != getattr(self, '_usb_mbase', None):  # the stick in use for the server-list restore (RAM only, on change)
                if base is None:
                    try:
                        os.remove(self.r(ov_usb.USB_MIRROR))
                    except FileNotFoundError:
                        pass
                else:
                    ov_exec.write_json(self.r(ov_usb.USB_MIRROR), {'base': base}, sync=False)
                self._usb_mbase = base
        except (OSError, ValueError, TypeError):
            pass

    def _usb_hold(self, key, now):
        """A stick held after write / I/O errors, slowness or an unsafe node: 5 -> 20 min in a row, never longer (M-011, owner 01.12). -> the n-th hold."""
        n = self._usb_badn.get(key, 0) + 1
        self._usb_badn[key] = n
        self._usb_bad[key] = now + ov_usb.hold_for(n)
        return n

    def _usb_marked(self, cands):
        """M-012: the candidates that already hold our folder (HomenSAI, or the old lower-case one)."""
        out = []
        for c in cands:
            for top in (ov_usb.TOP, ov_usb.LEGACY_TOP):
                try:
                    st = self.usb_lstat(c['dir'] + '/' + top)
                except OSError:
                    st = None
                if st is not None and st['type'] == 'dir':
                    out.append(c['dir'])
                    break
        return out

    def _usb_try(self, picked, sub):
        """Matrix M-059: the write test; a slow first test is repeated once. -> (err, dt)."""
        err, dt = None, None
        for _ in range(2):
            t0 = self.usb_timer()
            try:
                fd, dev = self.usb_base(picked['dir'], sub)
                try:
                    err = self.usb_probe(fd, dev)
                finally:
                    os.close(fd)
            except (OSError, ov_usb.Unsafe) as e:
                err = self._usb_err(e)
            dt = self.usb_timer() - t0
            if err is not None or dt <= ov_usb.PROBE_SLOW:
                break
        return err, dt

    def usb_detect(self, now):
        """A look for the stick (the setting, /proc/mounts, /proc/partitions, the labels, the free space, the timed write test) -> the
        new state; a change is said once (ov_usb.decide / WHY_CODE) and a stick held again is never said again (M-011). Failure modes:
        not mounted / another file system / several sticks none ours / unsafe (VPN-OWN-400), read-only (401), held after errors or
        slowness, a slow write test twice (405), another stick (406), NTFS through FUSE (407)."""
        sett = ov_usb.setting(self.settings.get('usb_logs'))
        self._usb_sett = sett
        prev = self._usb
        picked, why, sub, odd, dt, lerr = None, 'off', None, None, None, None
        if sett != 0:
            try:
                with open(self.USB_MOUNTS, 'r') as f:
                    text = f.read()
            except (OSError, UnicodeDecodeError):
                text = ''
            allc = ov_usb.mounts(text, self.USB_ROOTS)
            self._usb_sig = ov_usb.signature(allc)
            self._usb_keys = [c['dev'] + ' ' + c['dir'] for c in allc]
            unsafe = [c for c in allc if not ov_usb.path_ok(c['dir'])]
            cands = [c for c in allc if ov_usb.path_ok(c['dir'])]
            cur = prev.get('dir') if isinstance(prev, dict) and prev.get('target') == 'usb' else None
            ok_c = [c for c in cands if self._usb_bad.get(c['dev'] + ' ' + c['dir'], 0) <= now and not self.usb_dead(c['dev'])]
            try:
                with open(self.USB_PARTS, 'r') as f:
                    ptext = f.read()
            except (OSError, UnicodeDecodeError):
                ptext = ''
            self._usb_btext = self.usb_labels() if (ok_c or ov_usb.parts(ptext)) else ''  # a12-110: + the UUIDs of the identity
            labs = ov_usb.labels(self._usb_btext)
            self.usb_stick_gone([c['dev'] for c in allc])  # a12-110: a refused / unknown stick that was removed is forgotten
            disks = ov_usb.disks(ptext, labs)  # a12-108: the USB disks for «Подготовить флешку»
            for dk in disks:  # critic 108 H-2: + the identity the page passes back (the writer checks it before the MBR)
                dk['id'] = self.usb_disk_id(dk['name'])
            kitc = ov_usb.roles([c for c in cands if not c['ro']], labs)['kit']  # a12-108: the HSKIT partition (the kit, -108 c)
            # a12-108: the HSKIT partition never takes the logs while another partition fits (HSDATA is preferred by pick)
            data_c = [c for c in ok_c if labs.get(c['dev']) != ov_usb.KIT_LABEL] if len(ok_c) > 1 else ok_c
            picked, why = ov_usb.pick(data_c, {c['dir']: self.usb_free(c['dir']) for c in data_c if not c['ro']}, None, cur,
                                      self._usb_marked([c for c in data_c if not c['ro']]), labs)
            if why == 'none' and len(ok_c) < len(cands):
                why = 'held'  # every stick is held (errors / slowness): already said
            if why == 'ro':
                odd = next((c for c in cands if c['ro']), None)
            if why == 'none' and unsafe:
                why, odd = 'unsafe', unsafe[0]
            elif why == 'none':
                fr, un = ov_usb.foreign(text), ov_usb.unmounted(ov_usb.parts(ptext), text)
                if fr:
                    why, odd = 'fs', fr[0]
                elif un:
                    why, odd = 'unmounted', {'dev': '/dev/' + un[0], 'fs': None}
            if picked is not None and picked['dir'] != cur:  # 30.11 (a12-110): an unknown stick is not used (never written, never checked)
                blocked = self.usb_stick_check(picked, now)
                if blocked is not None:
                    return blocked
            if picked is not None and picked['dir'] != cur:  # 30.11 (a12-110): a dirty stick of ours is checked before it is taken
                checking = self.usb_fsck_start(picked, labs, now)
                if checking is not None:
                    return checking
            if picked is not None:
                try:
                    with open(self.USB_HOST, 'r') as f:
                        host = f.read()
                except (OSError, UnicodeDecodeError):
                    host = ''
                sub = ov_usb.TOP + '/' + ov_usb.host_dir(host)
                err, dt = self._usb_try(picked, sub)
                lerr = err
                key = picked['dev'] + ' ' + picked['dir']
                if err == 'UNSAFE':
                    self._usb_hold(key, now)
                    odd, picked, why = picked, None, 'unsafe'
                elif err is not None:
                    picked, why = None, 'small' if ov_usb.fail_kind(err) == 'full' else 'write'
                elif dt > ov_usb.PROBE_SLOW:
                    self._usb_hold(key, now)
                    odd, picked, why = picked, None, 'slow'
        if picked is None and sett != 0 and isinstance(prev, dict) and prev.get('target') == 'usb' and self.usb_dead(prev.get('dev')):
            return self.usb_watch_lost('gone', None, now)  # a12-109: the disk in use left sysfs (the mount not yet gone) - never silent
        dec = ov_usb.decide(sett, picked, why, prev)
        st = {'target': dec['target'], 'why': dec.get('why')}
        if sett != 0:
            st.update(disks=disks, kit=kitc['dir'] if kitc else None)
        if picked is not None:
            st.update(dir=picked['dir'], base=picked['dir'] + '/' + sub, sub=sub, dev=picked['dev'], fs=picked['fs'], free_mb=picked['free'])
        code, say = None, dec.get('say')
        odd = odd or {}
        if picked is not None and (say == 'OWN-USB-USED' or not (isinstance(prev, dict) and prev.get('target') == 'usb')):
            key = picked['dev'] + ' ' + picked['dir']
            self._usb_take += 1  # matrix M-014: the daemon sends every copy again to a stick taken (again)
            self._usb_tt = now
            self._usb_slows = []
            if self._usb_badn.get(key, 0) == 0:  # M-011: a stick taken again after a hold is not said again
                code = self.usb_say(C('OWN-USB-USED'), [['dir', sub], ['dev', picked['dev']], ['fs', picked['fs']], ['free', picked['free']]])
                idn = ov_usb.ident(picked, self.usb_total(picked['dir']))
                if self._usb_ident is not None and idn != self._usb_ident:
                    self.usb_say(C('OWN-USB-CHANGED'), [['dev', picked['dev']], ['fs', picked['fs']], ['dir', sub]])
                self._usb_ident = idn
                if picked['fs'] == 'fuseblk':
                    self.usb_say(C('OWN-USB-NTFS-FUSE'), [['dev', picked['dev']], ['dir', sub]])
                if self._usb_lost_t is not None:  # a12-109: back after a loss / a failed test - once per return (M-011: not after a hold)
                    self.usb_say(C('OWN-USB-BACK'), [['after', int((now - self._usb_lost_t) // 1) if now >= self._usb_lost_t else None],
                                                     ['was', prev.get('code') if isinstance(prev, dict) else None], ['dev', picked['dev']]])
            self._usb_ok_t, self._usb_wchk, self._usb_lost_t = now, now, None  # a12-109: the take is a verified write; the watchdog counts from here
            self.usb_pwr_take(picked, now)
        elif say == 'OWN-USB-LOST':
            code = self.usb_say(C('OWN-USB-LOST'), [['error', why], ['errno', lerr], ['where', 'look']])
        elif say == 'OWN-USB-FULL':
            code = self.usb_say(C('OWN-USB-FULL'), [['free', None], ['need', ov_usb.MIN_TAKE]])
        elif say == 'OWN-USB-MISSING':
            code = self.usb_say(C('OWN-USB-MISSING'), [['why', why]])
        elif say == 'OWN-USB-UNSUPPORTED':
            code = self.usb_say(C('OWN-USB-UNSUPPORTED'), [['why', why], ['dev', odd.get('dev')], ['fs', odd.get('fs')]])
        elif say == 'OWN-USB-READONLY':
            code = self.usb_say(C('OWN-USB-READONLY'), [['dev', odd.get('dev')], ['fs', odd.get('fs')]])
        elif say == 'OWN-USB-SLOW':
            code = self.usb_say(C('OWN-USB-SLOW'), [['seconds', round(dt, 1) if dt is not None else None], ['where', 'test'],
                                                    ['fs', odd.get('fs')]])
        if picked is None:
            if isinstance(prev, dict) and prev.get('target') == 'usb':  # a12-109: the stick in use is left - its power control given back
                self.usb_pwr_release()
                self._usb_lost_t = now if self._usb_lost_t is None else self._usb_lost_t
            elif why == 'write' and self._usb_lost_t is None:  # a mounted stick refused the write test (the stand -108 boot)
                self._usb_lost_t = now
            if sett != 0 and why in ov_usb.RETRY_WHY:  # a12-109: no usable stick - looked at again after 15, 60, then every 300 s
                self._usb_retry += 1
                self._usb_next = now + ov_usb.retry_after(self._usb_retry)
            else:
                self._usb_retry = 0
        else:
            self._usb_retry = 0
        return self._usb_state(st, code)

    def usb_kernel(self, now):
        """The kernel findings handed over by the daemon: said at most once per KMSG_GAP per kind; I/O errors leave the stick in use at
        once (held, M-011 steps); file-system errors and USB resets make the next look check the stick (critic L-3: a reset of another
        USB device, a modem, never leaves a working stick). -> True when a look is due."""
        kinds, self._usb_kinds = self._usb_kinds, []
        due = False
        cur = self._usb if isinstance(self._usb, dict) else {}
        for k in kinds:
            if k in ov_usb.KINDS_EXTRA:  # a12-109: a USB device left - the watchdog's cheap check at once (no code of its own)
                self._usb_wchk = None
                continue
            if k not in ov_usb.KMSG_CODE:
                continue
            last = self._usb_ksaid.get(k)
            code = None
            if last is None or now - last >= ov_usb.KMSG_GAP or now < last:
                self._usb_ksaid[k] = now
                # 30.11 (a12-110): the partition the kernel line named (else the stick in use)
                code = self.usb_say(C(ov_usb.KMSG_CODE[k]), [['kind', k], ['dev', self._usb_kdev.get(k) or cur.get('dev')]])
            if k in ov_usb.LEAVE and cur.get('target') == 'usb':
                self._usb_hold(cur['dev'] + ' ' + cur['dir'], now)
                self.usb_pwr_release()  # a12-109
                self._usb_lost_t = now if self._usb_lost_t is None else self._usb_lost_t
                sett = ov_usb.setting(self.settings.get('usb_logs'))
                self._usb_state({'target': 'ram' if sett == 2 else 'internal', 'why': 'held'}, code)
                cur = self._usb
            if k in ('fserr', 'power', 'dirty'):  # 30.11 (a12-110): a dirty stick plugged in is looked at (and checked) at once
                due = True
        self._usb_kdev = {}
        return due

    def usb_fail(self, e, where):
        """A write to the stick failed: the stick is left at once and held (5 -> 20 min in a row, never longer, M-011); the code is said only
        for the first hold in a row (no 396 / 397 every 5 minutes)."""
        name = e if isinstance(e, str) else self._usb_err(e)
        full = ov_usb.fail_kind(name) == 'full'
        sett = ov_usb.setting(self.settings.get('usb_logs'))
        cur = self._usb if isinstance(self._usb, dict) else {}
        now = self.ctx.clock()
        n = self._usb_hold(cur['dev'] + ' ' + str(cur.get('dir')), now) if cur.get('dev') else 1
        self.usb_pwr_release()  # a12-109: the stick is left - its USB power control given back
        self._usb_lost_t = now if self._usb_lost_t is None else self._usb_lost_t
        code = None
        if name == 'UNSAFE':  # C-1: a link / a foreign node appeared on the stick
            st = {'target': 'ram' if sett == 2 else 'internal', 'why': 'unsafe'}
            if n == 1:
                code = self.usb_say(C('OWN-USB-UNSUPPORTED'), [['why', 'unsafe'], ['dev', cur.get('dev')], ['fs', cur.get('fs')], ['where', where]])
        elif full:
            st = {'target': 'ram' if sett == 2 else 'internal', 'why': 'small'}
            if n == 1:
                code = self.usb_say(C('OWN-USB-FULL'), [['free', 0], ['need', ov_usb.MIN_TAKE], ['error', name], ['where', where]])
        else:
            st = {'target': 'ram' if sett == 2 else 'internal', 'why': 'write'}
            if n == 1:
                code = self.usb_say(C('OWN-USB-LOST'), [['error', name], ['where', where]])
        self._usb_next = now + ov_usb.DETECT_EVERY
        return self._usb_state(st, code)

    # ---- a12-109 the stick WATCHDOG (owner 29.11 21:40 «флешка не должна пропадать молча»; USB-SCOPE-AND-TRUST §4): in the writer only,
    # never in the daemon. The stick in use is checked every WATCH_CHECK s without touching it (the disk still in sysfs and not offline,
    # its USB autosuspend off) and, when nothing was written to it for WATCH_EVERY s, by a write test (write + fsync + read back +
    # remove; a batch written counts as the test). A test that hangs in the kernel stalls only this process: the daemon sees the stale
    # heartbeat (WRITER_STALE) and falls back (VPN-OWN-405 where=hung, unchanged) - a loss is seen within WATCH_EVERY + WRITER_STALE = 90 s.
    def usb_dead(self, dev):
        """The disk of a mounted stick is no longer in sysfs (pulled out, the mount not yet gone): never tested (a test of a dead mount
        may hang). Only where sysfs lists block devices at all."""
        disk = ov_usb.disk_of(dev)
        return disk is not None and os.path.isdir(self.USB_SYSDIR + '/block') and not os.path.isdir('%s/block/%s' % (self.USB_SYSDIR, disk))

    def _usb_sys_write(self, path, value):
        """One value into the USB power control of the stick in use (sysfs, RAM: never the flash). -> True when written."""
        try:
            with open(path, 'w') as f:
                f.write(value + '\n')
            return True
        except OSError:
            return False

    def usb_pwr_take(self, picked, now):
        """The stick taken: its USB device (the sysfs ancestor of /sys/block/<disk> with idVendor, never a hub or another port) and its
        power control; autosuspend ('auto') switched off ('on') at once, the previous value kept in <ram>/usb-pwr.json for the release."""
        self._usb_pwr = None
        disk = ov_usb.disk_of(picked.get('dev'))
        base = '%s/block/%s' % (self.USB_SYSDIR, disk)
        self._usb_sysblk = disk is not None and os.path.isdir(base)
        if not self._usb_sysblk:
            return
        top = os.path.realpath(self.USB_SYSDIR)
        p = os.path.realpath(base + '/device')
        for _ in range(8):  # the USB device is a few levels above the SCSI device (as usb_disk_id)
            p = os.path.dirname(p)
            if not p.startswith(top + '/') or '/usb' not in p:
                return
            if os.path.exists(p + '/idVendor') and os.path.exists(p + '/power/control'):
                break
        else:
            return
        saved = ov_exec.read_json(self.r(ov_usb.PWR_FILE))
        prev = saved.get('prev') if isinstance(saved, dict) and saved.get('path') == p + '/power/control' else None
        self._usb_pwr = {'path': p + '/power/control', 'dir': p, 'prev': prev if prev in ('auto', 'on') else None, 'state': 'on'}
        self.usb_pwr_check(now)

    def usb_pwr_check(self, now):
        """The USB power control of the stick in use: 'auto' (the kernel may suspend it) -> 'on' again, VPN-OWN-493 at most once per
        SLEEP_GAP s; the page shows the stick yellow FIX_SHOW s after."""
        pw = self._usb_pwr
        if not pw:
            return
        ctl = self._read_text(pw['path'])
        if not ov_usb.pwr_fix(ctl):
            return
        if pw['prev'] is None:
            pw['prev'] = 'auto'
            try:
                ov_exec.write_json(self.r(ov_usb.PWR_FILE), {'path': pw['path'], 'prev': 'auto'}, sync=False)
            except (OSError, ValueError, TypeError):
                pass
        ok = self._usb_sys_write(pw['path'], 'on')
        pw['state'] = 'set' if ok else 'fail'
        self._usb_fix_t = now
        if self._usb_pwr_t is None or now - self._usb_pwr_t >= ov_usb.SLEEP_GAP or now < self._usb_pwr_t:
            self._usb_pwr_t = now
            delay = self._read_text(pw['dir'] + '/power/autosuspend_delay_ms').strip()
            self.usb_say(C('OWN-USB-AUTOSUSPEND'), [['dev', os.path.basename(pw['dir'])], ['delay', int(delay) if re.match(r'-?[0-9]{1,9}\Z', delay) else None],
                                                    ['status', self._read_text(pw['dir'] + '/power/runtime_status').strip()[:16] or None],
                                                    ['set', 'on' if ok else 'failed']])

    def usb_pwr_release(self):
        """The stick left / the setting off / the writer ends: the USB power control value the watchdog changed is given back (only
        when the device is still there)."""
        pw, self._usb_pwr = self._usb_pwr, None
        saved = ov_exec.read_json(self.r(ov_usb.PWR_FILE))
        path = (pw or {}).get('path') or (saved.get('path') if isinstance(saved, dict) else None)
        prev = (pw or {}).get('prev') or (saved.get('prev') if isinstance(saved, dict) else None)
        if isinstance(path, str) and prev in ('auto', 'on') and path.endswith('/power/control') \
                and path.startswith(os.path.realpath(self.USB_SYSDIR) + '/') and os.path.exists(path):
            self._usb_sys_write(path, prev)
        if saved is not None:
            try:
                os.remove(self.r(ov_usb.PWR_FILE))
            except OSError:
                pass

    def usb_watch(self, now):
        """One watchdog step of the writer (after the batches of this step): the cheap checks every WATCH_CHECK s, the write test when
        nothing was written for WATCH_EVERY s. A loss = VPN-OWN-494 (the stick left at once, looked at again after 15 s)."""
        cur = self._usb if isinstance(self._usb, dict) else {}
        if cur.get('target') != 'usb' or not cur.get('dev') or not cur.get('sub'):
            return
        if self._usb_wchk is None or now - self._usb_wchk >= ov_usb.WATCH_CHECK or now < self._usb_wchk:
            self._usb_wchk = now
            disk = ov_usb.disk_of(cur['dev'])
            if self._usb_sysblk and disk:
                base = '%s/block/%s' % (self.USB_SYSDIR, disk)
                gone = ov_usb.dev_gone(os.path.isdir(base), self._read_text(base + '/device/state'))
                if gone is not None:
                    return self.usb_watch_lost(gone, None, now)
            self.usb_pwr_check(now)
        if self._usb_ok_t is not None and 0 <= now - self._usb_ok_t < ov_usb.WATCH_EVERY:
            return
        t0 = self.usb_timer()
        try:
            fd, dev = self.usb_base(cur['dir'], cur['sub'])
            try:
                err = self.usb_probe(fd, dev)
            finally:
                os.close(fd)
        except (OSError, ov_usb.Unsafe) as e:
            err = self._usb_err(e)
        dt = self.usb_timer() - t0
        if err == 'UNSAFE' or (err is not None and ov_usb.fail_kind(err) == 'full'):
            return self.usb_fail(err, 'watch')  # a foreign node (400) / a full stick (398): the usual codes
        if err is not None:
            return self.usb_watch_lost('io', err, now)
        self._usb_ok_t = now
        self._usb_slows = (self._usb_slows + [dt > ov_usb.FLUSH_SLOW])[-3:]
        if ov_usb.slow_rule(self._usb_slows):  # M-060 as a batch: a slow stick is left, held, VPN-OWN-405 where=watch
            n = self._usb_hold(cur['dev'] + ' ' + cur['dir'], now)
            code = self.usb_say(C('OWN-USB-SLOW'), [['seconds', round(dt, 1)], ['where', 'watch'], ['fs', cur.get('fs')]]) if n == 1 else None
            self.usb_pwr_release()
            self._usb_lost_t = now if self._usb_lost_t is None else self._usb_lost_t
            sett = ov_usb.setting(self.settings.get('usb_logs'))
            self._usb_state({'target': 'ram' if sett == 2 else 'internal', 'why': 'slow'}, code)

    def usb_watch_lost(self, why, err, now):
        """The watchdog found the stick in use lost (why gone / offline / io): left at once (the logs to the router), VPN-OWN-494 once
        per loss (an I/O error holds the stick 5 -> 20 min like a failed write; a removed disk is not held - plugged in again it
        is taken again), the next look after RETRY_STEPS[0] s."""
        cur = self._usb if isinstance(self._usb, dict) else {}
        n = 1
        if why == 'io' and cur.get('dev'):
            n = self._usb_hold(cur['dev'] + ' ' + str(cur.get('dir')), now)
        self.usb_pwr_release()
        code = None
        if n == 1:
            idle = int((now - self._usb_ok_t) // 1) if self._usb_ok_t is not None and now >= self._usb_ok_t else None
            code = self.usb_say(C('OWN-USB-WATCH-LOST'), [['why', why], ['error', err], ['idle', idle], ['dev', cur.get('dev')]])
        self._usb_lost_t = now if self._usb_lost_t is None else self._usb_lost_t
        self._usb_retry = 0
        self._usb_next = now + ov_usb.RETRY_STEPS[0]
        sett = ov_usb.setting(self.settings.get('usb_logs'))
        return self._usb_state({'target': 'ram' if sett == 2 else 'internal', 'why': 'write'}, code)

    def _usb_append(self, dfd, dev, name, text, size, keep):
        if not ov_usb.allowed(name):
            raise ov_usb.Unsafe('name:' + name)
        data = text.encode('utf-8')
        st = self._usb_node(dfd, name, 'reg', dev)
        cur = st['size'] if st else 0
        if cur > 0 and cur + len(data) > size:
            plan = ov_usb.rotation(name, keep)
            if self._usb_node(dfd, plan['remove'], 'reg', dev) is not None:
                os.remove(plan['remove'], dir_fd=dfd)
            for a, b in plan['renames']:
                if self._usb_node(dfd, a, 'reg', dev) is not None:
                    self._usb_node(dfd, b, 'reg', dev)
                    os.replace(a, b, src_dir_fd=dfd, dst_dir_fd=dfd)
        fd = self._usb_open(dfd, name, dev, os.O_WRONLY | os.O_CREAT | os.O_APPEND)
        try:
            os.write(fd, data)
            os.fsync(fd)
        finally:
            os.close(fd)

    def _usb_states(self, cur, dev, text):
        """a12-108 (e): the 1-second core snapshots into <host>/days/<YYYY-MM-DD>/state-1s/<HH>.jsonl (UTC of each line's wall clock), one
        append + fsync per touched hour file per batch (the daemon hands a batch about every FLUSH_GAP s: a power cut loses at most that
        much); then the oldest hours go while all of them hold more than STATE_MAX; the writer's 'rec' {mb, since} for the page."""
        groups = {}
        first = None
        for line in text.splitlines(True):
            try:
                t = json.loads(line).get('t')
            except (ValueError, AttributeError):
                continue
            first = t if first is None and isinstance(t, int) and not isinstance(t, bool) else first
            groups.setdefault(ov_usb.rec_where(t), []).append(line)
        for day, name in sorted(groups):
            if not ov_usb.day_ok(day) or not ov_usb.rec_ok(name):
                raise ov_usb.Unsafe('name:' + name)
            sfd, sdev = self.usb_base(cur['dir'], '/'.join((cur['sub'], ov_usb.STATE_DAYS, day, ov_usb.STATE_SUB)))
            try:
                if sdev != dev:
                    raise ov_usb.Unsafe('dev:' + day)
                fd = self._usb_open(sfd, name, dev, os.O_WRONLY | os.O_CREAT | os.O_APPEND)
                try:
                    os.write(fd, ''.join(groups[(day, name)]).encode('utf-8'))
                    os.fsync(fd)
                finally:
                    os.close(fd)
            finally:
                os.close(sfd)
        total = self._usb_rec_trim(cur, dev)
        if self._usb_rec_take != self._usb_take or self._usb_rec_since is None:
            self._usb_rec_take, self._usb_rec_since = self._usb_take, first
        if isinstance(self._usb, dict) and self._usb.get('target') == 'usb':
            self._usb['rec'] = {'mb': int(total // (1024 * 1024)), 'since': int(self._usb_rec_since or 0)}

    def _usb_rec_trim(self, cur, dev):
        """All hour files of the recorder -> the oldest removed beyond STATE_MAX (an emptied hour folder / day folder too). -> the bytes kept."""
        flags = os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0) | getattr(os, 'O_NOFOLLOW', 0)
        dfd, ddev = self.usb_base(cur['dir'], cur['sub'] + '/' + ov_usb.STATE_DAYS)
        files, fds = [], {}
        try:
            if ddev != dev:
                raise ov_usb.Unsafe('dev:days')
            for day in sorted(n for n in os.listdir(dfd) if ov_usb.day_ok(n)):
                if self._usb_node(dfd, day, 'dir', dev) is None:
                    continue
                yfd = os.open(day, flags, dir_fd=dfd)
                try:
                    if self._usb_node(yfd, ov_usb.STATE_SUB, 'dir', dev) is None:
                        continue
                    sfd = os.open(ov_usb.STATE_SUB, flags, dir_fd=yfd)
                finally:
                    os.close(yfd)
                if os.fstat(sfd).st_dev != dev:
                    os.close(sfd)
                    raise ov_usb.Unsafe('dev:' + day)
                fds[day] = sfd
                for n in os.listdir(sfd):
                    if ov_usb.rec_ok(n):
                        st = self.usb_lstat(n, sfd)
                        if st is not None and st['type'] == 'reg':
                            files.append([day + '/' + n, st['size']])
            gone = ov_usb.rec_trim(files, ov_usb.rec_cap(sum(int(f[1]) for f in files), self.usb_free(cur['dir'])))  # a12-111
            for f in gone:
                day, n = f.split('/')
                self._usb_node(fds[day], n, 'reg', dev)
                os.remove(n, dir_fd=fds[day])
            for day, sfd in list(fds.items()):
                if not os.listdir(sfd):  # an emptied day: its folders go too
                    os.close(fds.pop(day))
                    yfd = os.open(day, flags, dir_fd=dfd)
                    try:
                        os.rmdir(ov_usb.STATE_SUB, dir_fd=yfd)
                    finally:
                        os.close(yfd)
                    os.rmdir(day, dir_fd=dfd)
            return sum(int(s) for f, s in files if f not in set(gone))
        finally:
            for sfd in fds.values():
                os.close(sfd)
            os.close(dfd)

    def _usb_copy(self, dfd, dev, name, text, ok=None):
        """Matrix M-022: a copy is written to <name>.tmp, synced, then renamed over the copy (a cut leaves the old or the new copy,
        never an empty one); never O_TRUNC on the copy itself (M-126). ok = the name rule (default ov_usb.allowed; the mirror:
        ov_usb.mirror_ok)."""
        if not (ok or ov_usb.allowed)(name):
            raise ov_usb.Unsafe('name:' + name)
        tmp = ov_usb.tmp_name(name)
        if self._usb_node(dfd, tmp, 'reg', dev) is not None:
            os.remove(tmp, dir_fd=dfd)
        fd = self._usb_open(dfd, tmp, dev, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
        try:
            data = memoryview(text.encode('utf-8') if isinstance(text, str) else bytes(text))
            while data:  # a large copy (the package, the firmware) in as many writes as it takes
                data = data[os.write(fd, data):]
            os.fsync(fd)
        finally:
            os.close(fd)
        self._usb_node(dfd, name, 'reg', dev)
        os.replace(tmp, name, src_dir_fd=dfd, dst_dir_fd=dfd)
        os.fsync(dfd)

    _usb_ver_take = None

    def _usb_version(self, dfd, dev):
        """a13-137 (owner 14.12: «когда роутер ведет запись на флешку статистики, он должен прописывать туда, какая у него версия стоит
        текущая. Если версия меняется, она прописывается как измененная»): <stick>/version.json names the installed package version,
        versions.jsonl gets one record per change (the first one on a stick: prev null) and VPN-OWN-714 says it. -> the step or None."""
        step = ov_usb.version_step(self._usb_read_small(dfd, dev, ov_usb.VERSION, 4096), self._glog_pkg(), self.ctx.wall())
        if step is None:
            return None
        self._usb_append(dfd, dev, ov_usb.VERSIONS, step['line'], ov_usb.VERSIONS_SIZE, 2)
        self._usb_copy(dfd, dev, ov_usb.VERSION, step['json'])
        self.usb_say(C('OWN-VERSION-CHANGED'), [['from', step['prev']], ['to', self._glog_pkg()]])
        return step

    def _usb_read_small(self, dfd, dev, name, cap=8 * 1024 * 1024):
        """A small file of the folder fd as text (None = none), never through a link."""
        if self._usb_node(dfd, name, 'reg', dev) is None:
            return None
        fd = self._usb_open(dfd, name, dev, os.O_RDONLY)
        try:
            parts, n = [], 0
            while n < cap:
                x = os.read(fd, 65536)
                if not x:
                    break
                parts.append(x)
                n += len(x)
        finally:
            os.close(fd)
        return b''.join(parts).decode('utf-8', 'replace')

    def _usb_mirror_write(self, cur, dev, mir):
        """a12-108 (d): the cleaned settings copies into <host>/mirror/ and, when a copy changed, a version into mirror/history/ (the
        last MIRROR_KEEP of each file). The last guard: a copy that looks secret is never written (VPN-OWN-429 where=writer)."""
        mfd, mdev = self.usb_base(cur['dir'], cur['sub'] + '/' + ov_usb.MIRROR_DIR)
        hfd = None
        try:
            if mdev != dev:
                raise ov_usb.Unsafe('dev:mirror')
            for name in sorted(mir):
                text = mir[name]
                hits = ov_usb.secret_hits(text)
                if hits:
                    self.usb_say(C('OWN-USB-SECRET-BLOCK'), [['name', name], ['kinds', ','.join(hits)], ['where', 'writer']])
                    continue
                prev = self._usb_read_small(mfd, dev, name)
                if prev == text:
                    continue  # the same version (a stick taken again gets every copy again): no new history entry
                dup = ov_usb.MIRROR_DUP.get(name)
                if dup is not None and prev is not None:  # the server list: the current is RENAMED to the duplicate (no second write)
                    self._usb_node(mfd, dup, 'reg', dev)
                    os.replace(name, dup, src_dir_fd=mfd, dst_dir_fd=mfd)
                self._usb_copy(mfd, dev, name, text, ov_usb.mirror_ok)
                if hfd is None:
                    hfd, _hd = self.usb_base(cur['dir'], cur['sub'] + '/' + ov_usb.MIRROR_DIR + '/' + ov_usb.MIRROR_HIST)
                if dup is None:
                    self._usb_copy(hfd, dev, ov_usb.mirror_hist_name(name, self.ctx.wall()), text, ov_usb.mirror_ok)
            if hfd is not None:
                for n in ov_usb.mirror_hist_trim([n for n in self._usb_ls(hfd) if ov_usb.mirror_hist_stem(n)]):
                    self._usb_node(hfd, n, 'reg', dev)
                    os.remove(n, dir_fd=hfd)
        finally:
            os.close(mfd)
            if hfd is not None:
                os.close(hfd)

    def usb_conf_mirror(self):
        """a12-108 (d), the daemon (RAM only): the module's settings files of the allow list cleaned of secrets (ov_usb.mirror_text) as
        the copies 'mirror/<name>' for the writer; a file that still looks secret after the cleaning is not handed over (VPN-OWN-429,
        once per file and content)."""
        for name in ov_usb.MIRROR_FILES:
            data = self._read_flash(self.p(name))  # critic 108 M-1: the RAM shadow first (the read-only flash)
            if data is None:
                continue
            raw = data[:4 * 1024 * 1024].decode('utf-8', 'replace')
            text, hits = ov_usb.mirror_text(raw)
            if text is None:
                sig = ','.join(hits) + ' ' + self.usb_sha(raw)[:16]
                if self._usb_mblock.get(name) != sig:
                    self._usb_mblock[name] = sig
                    self.say(C('OWN-USB-SECRET-BLOCK'), [['name', name], ['kinds', ','.join(hits)], ['where', 'daemon']])
                continue
            self._usb_mblock.pop(name, None)
            key = ov_usb.MIRROR_DIR + '/' + name
            if self._usb_copied.get(key) != text:
                self._usb_pend[key] = text

    def usb_write_batch(self, b, now):
        """One spooled batch to the stick (events, history, the allowed copies; one fsync per touched file) through ONE folder fd, timed.
        -> True when written; any error = usb_fail (the stick is left, nothing raised). Matrix M-060: a slow batch leaves the stick only
        when 2 of the last 3 were slow."""
        cur = self._usb if isinstance(self._usb, dict) else {}
        if cur.get('target') != 'usb' or not isinstance(b, dict):
            self._usb_lostn += 1 if isinstance(b, dict) and (b.get('ev') or b.get('hist')) else 0
            return False
        t0 = self.usb_timer()
        try:
            dfd, dev = self.usb_base(cur['dir'], cur['sub'])
            try:
                if self._usb_ver_take != self._usb_take:  # a13-137 (owner 14.12): once per take of a stick (a restart / an upgrade = a take)
                    self._usb_version(dfd, dev)
                    self._usb_ver_take = self._usb_take
                if isinstance(b.get('ev'), str) and b['ev']:
                    self._usb_append(dfd, dev, ov_usb.EVENTS, b['ev'], ov_usb.EVENTS_SIZE, ov_usb.EVENTS_KEEP)
                if isinstance(b.get('hist'), str) and b['hist']:
                    self._usb_append(dfd, dev, ov_usb.HIST, b['hist'], ov_usb.HIST_SIZE, 2)
                cp = b.get('copies') if isinstance(b.get('copies'), dict) else {}
                for name in sorted(n for n in cp if ov_usb.allowed(n) and isinstance(cp[n], str)):  # never a name outside ov_usb.ALLOW
                    self._usb_copy(dfd, dev, name, cp[name])
                pre = ov_usb.MIRROR_DIR + '/'
                mir = {n[len(pre):]: v for n, v in cp.items() if isinstance(n, str) and n.startswith(pre) and isinstance(v, str)
                       and n[len(pre):] in ov_usb.MIRROR_FILES}
                if mir:
                    self._usb_mirror_write(cur, dev, mir)
                if isinstance(b.get('state'), str) and b['state']:
                    self._usb_states(cur, dev, b['state'])
            finally:
                os.close(dfd)
        except (OSError, ov_usb.Unsafe, ValueError, TypeError) as e:
            self.usb_fail(e, 'write')
            return False
        dt = self.usb_timer() - t0
        key = cur['dev'] + ' ' + cur['dir']
        self._usb_ok_t = now  # a12-109: a written batch is the watchdog's test too
        self._usb_slows = (self._usb_slows + [dt > ov_usb.FLUSH_SLOW])[-3:]
        if ov_usb.slow_rule(self._usb_slows):  # a slow stick: left, held (M-011 steps), VPN-OWN-405
            n = self._usb_hold(key, now)
            self.usb_pwr_release()  # a12-109
            self._usb_lost_t = now if self._usb_lost_t is None else self._usb_lost_t
            code = self.usb_say(C('OWN-USB-SLOW'), [['seconds', round(dt, 1)], ['where', 'write'], ['fs', cur.get('fs')]]) if n == 1 else None
            sett = ov_usb.setting(self.settings.get('usb_logs'))
            self._usb_state({'target': 'ram' if sett == 2 else 'internal', 'why': 'slow'}, code)
        elif dt <= ov_usb.FLUSH_SLOW and self._usb_tt is not None and now - self._usb_tt >= ov_usb.GOOD_AFTER:
            self._usb_badn.pop(key, None)  # good for GOOD_AFTER s since the take: the next hold starts from 5 minutes again
        return True

    def usb_tools(self):
        """a12-108: the tools of «Подготовить флешку» present on the router."""
        return [x for x in ('mkfs.exfat', 'mkfs.ext4') if any(os.path.exists(d + '/' + x) for d in ov_usb.TOOLS_DIRS)]

    def usb_write_mbr(self, name, kit_mb, size_mb):
        """The writer writes the table itself (GL 4.x has no sfdisk / fdisk / parted): the first MiB of /dev/<name> zeroed, the 512-byte
        MBR of ov_usb.mbr written, synced. -> None | the error."""
        data = ov_usb.mbr(size_mb * 2048, kit_mb)
        if data is None:
            return 'size'
        try:
            fd = os.open(self.USB_DEVDIR + '/' + name, os.O_RDWR)
            try:
                os.write(fd, bytes(1024 * 1024))
                os.lseek(fd, 0, os.SEEK_SET)
                os.write(fd, data)
                os.fsync(fd)
            finally:
                os.close(fd)
            return None
        except OSError as e:
            return ov_usb.err_name(e.errno, str(e))

    def usb_reread(self, name):
        """The kernel reads the new table WITHOUT blockdev (stand 29.11: `rereadpt` did not; this did): echo 1 > /sys/block/<name>/device/
        delete, echo '- - -' > every /sys/class/scsi_host/host*/scan, then /dev/<name>1 and /dev/<name>2 within REREAD_WAIT s. -> ok."""
        try:
            with open('%s/block/%s/device/delete' % (self.USB_SYSDIR, name), 'w') as f:
                f.write('1\n')
        except OSError:
            pass
        hosts = self.USB_SYSDIR + '/class/scsi_host'
        for h in sorted(os.listdir(hosts) if os.path.isdir(hosts) else []):
            try:
                with open(hosts + '/' + h + '/scan', 'w') as f:
                    f.write('- - -\n')
            except OSError:
                pass
        for _ in range(self.REREAD_WAIT * 2):
            if all(os.path.exists('%s/%s%d' % (self.USB_DEVDIR, name, i)) for i in (1, 2)):
                return True
            self.ctx.sleep(0.5)
        return False

    def _read_text(self, path):
        try:
            with open(path, 'r') as f:
                return f.read()
        except (OSError, UnicodeDecodeError):
            return ''

    def usb_disk_id(self, name):
        """Critic 108 H-2: the identity of a USB disk from sysfs (device/vendor, device/model, the serial of its USB device) -> text."""
        base = '%s/block/%s' % (self.USB_SYSDIR, name)
        first = lambda path: self._read_text(path).split('\n')[0]  # noqa: E731
        serial, p = '', os.path.realpath(base + '/device')
        for _ in range(8):  # the USB device (idVendor + serial) is a few levels above the SCSI device
            p = os.path.dirname(p)
            if os.path.exists(p + '/idVendor') and os.path.exists(p + '/serial'):
                serial = first(p + '/serial')
                break
        return ov_usb.disk_id(first(base + '/device/vendor'), first(base + '/device/model'), serial)

    def usb_disk_now(self, name):
        """Critic 108 H-2 / M-4: what the writer sees of /dev/<name> now -> (size_mb or None, the identity, why: None | 'bus' | 'swap')."""
        size = next((d['size_mb'] for d in ov_usb.disks(self._read_text(self.USB_PARTS)) if d['name'] == name), None)
        real = os.path.realpath('%s/block/%s' % (self.USB_SYSDIR, name))
        return size, self.usb_disk_id(name), ov_usb.prepare_guard(name, real, self._read_text(self.USB_SWAPS))

    def usb_prepare_bound(self, req, name):
        """Critic 108 H-2 / M-4: the disk is still the one the owner chose on the page (size + identity) and safe to write (on the USB
        bus, no active swap, nothing of it mounted) -> None or the refusal why."""
        size, ident, why = self.usb_disk_now(name)
        if why is not None:
            return why
        if size is None or req.get('size') != size or (req.get('disk') or '') != ident:
            return 'disk'
        if ov_usb.still_mounted(name, self._read_text(self.USB_MOUNTS)):
            return 'busy'
        return None

    def usb_prepare(self, req, now):
        """a12-108 (owner 29.11 14:24): «Подготовить флешку» in the writer: checked again (the typed word, a USB disk, never a system
        partition, >= 3 GB), then: unmount its partitions, an MBR table with HSKIT (exFAT, 2-4 GB) + HSDATA (ext4, the rest), the two file
        systems, `block mount`. While it runs the state says why=preparing (the daemon waits up to PREP_STALE s). -> True when done.
        Critic 108 H-2: only a fresh request (|now - t| <= PREP_FRESH s) for the disk the owner saw (its size and identity, checked
        again right before the MBR); M-4: only a disk on the USB bus without an active swap partition, and every unmount must succeed
        (a disk still mounted is never written: 461 why=busy, nothing changed)."""
        name, word = req.get('name'), req.get('word')
        ptext, mtext = self._read_text(self.USB_PARTS), self._read_text(self.USB_MOUNTS)
        why = 'stale' if not ov_usb.prepare_fresh(req.get('t'), now) else ov_usb.prepare_check(name, word, ptext, mtext)
        size = 0
        if why is None:
            size = next(d['size_mb'] for d in ov_usb.disks(ptext) if d['name'] == name)
            plan, why = ov_usb.prepare_plan(name, size, self.usb_tools(), mtext)
            if why is None and size * 2048 > ov_usb.MBR_MAX:
                why = 'big'
            if why is None:
                b = self.usb_prepare_bound(req, name)
                why = b if b != 'busy' else None  # mounted partitions are unmounted by the plan first
        if why is not None:
            self.usb_say(C('OWN-USB-PREPARE-REFUSED'), [['why', why], ['dev', name if isinstance(name, str) else None]])
            return False
        sett = ov_usb.setting(self.settings.get('usb_logs'))
        self._usb_state({'target': 'ram' if sett == 2 else 'internal', 'why': 'preparing'})
        for step in plan:
            argv, stdin = step[0], step[1] if len(step) > 1 else None
            if argv[0] == '@mbr':
                why = self.usb_prepare_bound(req, name)  # right before the first byte is written: the same disk, nothing mounted
                if why is not None:
                    self.usb_say(C('OWN-USB-PREPARE-REFUSED'), [['why', why], ['dev', name]])
                    self._usb_state({'target': 'ram' if sett == 2 else 'internal', 'why': 'prepare-failed'})
                    return False
                e = self.usb_write_mbr(name, int(argv[2]), size)
                rc, err = (0, '') if e is None else (1, e)
            elif argv[0] == '@reread':
                rc, err = (0, '') if self.usb_reread(name) else (1, 'no /dev/%s1 /dev/%s2' % (name, name))
            elif argv[0] == '@mountd':  # fix usbfsck: verified in /proc/mounts
                bad = self.usb_mountd(argv[1], argv[2], argv[3])
                rc, err = (0, '') if not bad else (1, 'not mounted ' + ' '.join(bad))
            else:
                rc, _out, err = self.ctx.run(argv, stdin, timeout=600)
            if rc != 0 and argv[0] == 'umount':  # critic 108 M-4: never the MBR / mkfs on a disk that is still mounted
                self.usb_say(C('OWN-USB-PREPARE-REFUSED'), [['why', 'busy'], ['dev', name], ['error', (err or '').strip()[:80] or None]])
                self._usb_state({'target': 'ram' if sett == 2 else 'internal', 'why': 'prepare-failed'})
                return False
            if rc != 0 and argv[0] != 'block':
                argv = [argv[0].lstrip('@')] + argv[1:]
                self.usb_say(C('OWN-USB-FORMAT-FAIL'), [['dev', name], ['step', argv[0]], ['rc', rc], ['error', (err or '').strip()[:80] or None]])
                self._usb_state({'target': 'ram' if sett == 2 else 'internal', 'why': 'prepare-failed'})
                return False  # the next regular look sees what is left on the stick
        self.usb_say(C('OWN-USB-FORMAT'), [['dev', name], ['kit', ov_usb.KIT_LABEL], ['data', ov_usb.DATA_LABEL]])
        self._usb_bad, self._usb_badn, self._usb_mt = {}, {}, None
        vendor, model, serial = self.usb_sys_ident(name)  # 30.11 (a12-110): our own new file systems are no «unknown stick»
        self._usb_prepared = dict(ov_usb.ident_make(serial, vendor, model, size, '', ''), disk=name)  # critic -110 M-1 (a): a weak stick too
        return True

    # ---- 30.11 (a12-110; owner 30.11 ~13:00) the IDENTITY of the stick the module uses (ov_usb STICK_*): the writer decides, the page chooses ----
    def usb_sys_ident(self, name):
        """sysfs of the USB disk -> (vendor, model, serial) ('' each when unknown)."""
        base = '%s/block/%s' % (self.USB_SYSDIR, name)
        first = lambda path: self._read_text(path).split('\n')[0].strip()  # noqa: E731
        serial, p = '', os.path.realpath(base + '/device')
        for _ in range(8):  # the USB device (idVendor + serial) is a few levels above the SCSI device
            p = os.path.dirname(p)
            if os.path.exists(p + '/idVendor') and os.path.exists(p + '/serial'):
                serial = first(p + '/serial')
                break
        return first(base + '/device/vendor'), first(base + '/device/model'), serial

    def usb_stick_ident(self, picked):
        """The identity of the picked stick: sysfs (vendor, model, the USB serial), the disk size (/proc/partitions), UUID + label (`block info`)."""
        disk = ov_usb.disk_of(picked['dev']) or ''
        vendor, model, serial = self.usb_sys_ident(disk)
        size = next((d['size_mb'] for d in ov_usb.disks(self._read_text(self.USB_PARTS)) if d['name'] == disk), 0)
        um = ov_usb.uuids(self._usb_btext)
        return ov_usb.ident_make(serial, vendor, model, size, um.get(picked['dev']), ov_usb.labels(self._usb_btext).get(picked['dev']),
                                 ov_usb.disk_parts(um, disk))  # critic -110 M-1: the UUIDs of all the disk's partitions

    def usb_day(self):
        """The wall-clock day (UTC) when the clock is synchronised, else None."""
        w = self.ctx.wall()
        return time.strftime('%Y-%m-%d', time.gmtime(int(w))) if isinstance(w, (int, float)) and not isinstance(w, bool) and w > 1.6e9 else None

    def usb_stick_save(self, x):
        """<conf>/usb-stick.json (flash, synced; written only when it changes) -> True when written."""
        if ov_exec.read_json(self.p(ov_usb.STICK_FILE)) == x:
            return False
        ov_exec.write_json(self.p(ov_usb.STICK_FILE), x, sync=True)
        return True

    def usb_stick_gone(self, devs):
        """The sticks seen now (/proc/mounts): a refused or unknown stick that is no longer there is forgotten (refused until removed)."""
        ref = ov_exec.read_json(self.r(ov_usb.REFUSED_FILE))
        ref = ref if isinstance(ref, dict) else {}
        keep = {k: v for k, v in ref.items() if k in devs and isinstance(v, str)}
        if keep != ref:
            ov_exec.write_json(self.r(ov_usb.REFUSED_FILE), keep, sync=False)
        pend = ov_exec.read_json(self.r(ov_usb.UNKNOWN_FILE))
        if isinstance(pend, dict) and pend.get('dev') not in devs:
            try:
                os.remove(self.r(ov_usb.UNKNOWN_FILE))
            except OSError:
                pass
        if self._usb_unk is not None and self._usb_unk[0] not in devs:
            self._usb_unk = None  # the unknown stick was removed: plugged in again = said again

    def usb_stick_check(self, picked, now):
        """A picked stick the module does not use yet -> None (known, adopted or trusted: taken as usual) or the state of a stick NOT used:
        why=unknown (VPN-OWN-413 once per inserted stick; the page and, with a PIN, Telegram ask) or why=refused. a12-111: ov_stick.check
        (the trust modes A / C, the history, the Telegram question)."""
        return ov_stick.check(self, picked, now)

    def usb_stick_ask(self, do, token, pin=None, via='page'):
        """The page / Telegram: «Использовать эту флешку» (accept) / «Не использовать» (refuse) / «Забыть флешку» (forget). a12-111:
        ov_stick.ask (accept and forget need the PIN when one is set)."""
        return ov_stick.ask(self, do, token, pin, via)

    # ---- 30.11 (a12-110; owner 30.11 ~12:30) the check of a dirty exFAT stick of ours BEFORE it is taken (ov_usb FSCK_*; the writer only) ----
    def usb_bootsec(self, dev):
        """Critic -110 B(1): the first 512 bytes of the partition (a read-only read of the block device; never written) or None."""
        try:
            with open(self.USB_DEVDIR + '/' + dev[5:], 'rb') as f:
                return f.read(512)
        except OSError:
            return None

    USB_KMSG = '/dev/kmsg'  # critic -110 M-2: read once from its start (tests: a plain file)

    def usb_kring(self):
        """Critic -110 M-2: this boot's kernel log from its start - one non-blocking read of /dev/kmsg (never a `dmesg` process; reading
        never writes to the log) -> its records, one per line ('' when it cannot be read)."""
        try:
            fd = os.open(self.USB_KMSG, os.O_RDONLY | getattr(os, 'O_NONBLOCK', 0))
        except OSError:
            return ''
        out = []
        try:
            for _ in range(8192):
                try:
                    rec = os.read(fd, 8192)
                except BlockingIOError:
                    break
                except OSError as e:
                    if e.errno == errno.EPIPE:
                        continue  # records overwritten meanwhile: the next one
                    break
                if not rec:
                    break
                out.append(rec.decode('utf-8', 'replace').rstrip('\n'))
        finally:
            os.close(fd)
        return '\n'.join(out)

    def usb_boot_dirty(self, name):
        """Critic -110 M-2: did this boot's kernel log say «not properly unmounted» for the partition (each partition once per boot)?"""
        f = self.r(ov_usb.KSCAN_FILE)
        x = ov_exec.read_json(f)
        fresh = not (isinstance(x, dict) and isinstance(x.get('devs'), (list, dict)))  # the Lua twin writes an empty list as {}
        devs = ov_usb.kring_dirty(self.usb_kring()) if fresh else [d for d in x['devs'] if isinstance(x['devs'], list) and isinstance(d, str)
                                                                  and re.match(r'sd[a-z]+[0-9]*\Z', d)]
        hit = name in devs
        if fresh or hit:
            try:
                ov_exec.write_json(f, {'v': 1, 'devs': [d for d in devs if d != name]}, sync=False)
            except (OSError, ValueError, TypeError):
                pass
        return hit

    def usb_fsck_tool(self):
        """The path of an EXECUTABLE fsck.exfat on the router or None (a file that cannot run = no tool: why=tool)."""
        return next((d + '/' + ov_usb.FSCK_TOOL for d in ov_usb.TOOLS_DIRS
                     if os.path.isfile(d + '/' + ov_usb.FSCK_TOOL) and os.access(d + '/' + ov_usb.FSCK_TOOL, os.X_OK)), None)

    def usb_fsck_kind(self, tool):
        """01.12: the flavour of the fsck program, read once per writer (`<tool> -V`): ov_usb.FSCK_REPAIR (exfatprogs) or FSCK_NOREPAIR."""
        kinds = self.__dict__.setdefault('_usb_fkind', {})
        if tool not in kinds:
            _rc, out, err = self.ctx.run([tool, '-V'], timeout=10)
            kinds[tool] = ov_usb.fsck_kind((out or '') + '\n' + (err or ''))
        return kinds[tool]

    def usb_mountd(self, name, root, disk):
        """«Подготовить флешку» (fix usbfsck): each new partition not mounted yet (after `block mount`; GL's mountd may have mounted it
        itself) is mounted like GL's mountd (mkdir -p root/diskN_partM; mount -t fs dev dir) -> the partitions still not mounted ([] = ok)."""
        bad = []
        for dev, fs, d in ov_usb.mountd_parts(name, root, disk):
            if not ov_usb.mounted_at(self._read_text(self.USB_MOUNTS), dev):
                self.ctx.run(['mkdir', '-p', d], timeout=30)
                self.ctx.run(['mount', '-t', fs, dev, d], timeout=60)
            if not ov_usb.mounted_at(self._read_text(self.USB_MOUNTS), dev):
                bad.append(dev)
        return bad

    def usb_fsck_spawn(self, tool, dev):
        """The check in its own process (sh -c FSCK_SH: a new session, never waited for, never killed) -> True when started."""
        argv = ['sh', '-c', ov_usb.FSCK_SH, 'fsck', dev, self.r(ov_usb.FSCK_RC), self.r(ov_usb.FSCK_PID), tool]
        try:
            self._usb_fsck_proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                                   close_fds=True, start_new_session=True)
            return True
        except OSError:
            return False

    def usb_fsck_alive(self, pid):
        """The check's shell still runs (a zombie is no longer running; our own child is reaped here)."""
        if self._usb_fsck_proc is not None:
            try:
                self._usb_fsck_proc.poll()
            except OSError:
                pass
        st = self._read_text('/proc/%d/stat' % pid)
        part = st.rsplit(')', 1)[-1].split() if ')' in st else []
        return bool(part) and part[0] != 'Z'

    def _usb_fsck_files(self):
        for n in (ov_usb.FSCK_RC, ov_usb.FSCK_PID, ov_usb.FSCK_RC + '.tmp'):
            try:
                os.remove(self.r(n))
            except OSError:
                pass

    def _usb_on_dev(self, dev):
        """The partition is still in /proc/mounts."""
        return any(line.split()[:1] == [dev] for line in self._read_text(self.USB_MOUNTS).split('\n'))

    def usb_fsck_start(self, picked, labs, now):
        """A picked stick the module does not use: our label (HSLOGS / HSDATA / HSKIT), exFAT, and its boot sector has the exFAT
        VolumeDirty flag together with this boot's kernel line (critic -110 M-2: never the bit alone, see ov_usb.KSCAN_FILE) or the daemon's
        kernel reader saw a «not properly unmounted» line of its partition -> counted (RAM,
        before anything is done; at most FSCK_MAX checks of a partition per boot), then: no runnable fsck.exfat =
        431 why=tool (taken as before); the unmount fails or leaves it mounted = 431 why=busy (taken as before); else the check starts in
        its own process and the state says why=checking (the logs stay on the router). -> that state, or None (go on as before)."""
        dev = picked.get('dev') if isinstance(picked, dict) else None
        if not isinstance(dev, str) or not ov_usb.DEV.match(dev) or picked.get('fs') != 'exfat' or labs.get(dev) not in ov_usb.LABELS:
            return None  # the owner's other sticks are never unmounted
        name = dev[5:]
        fd = ov_usb.fsck_clean(ov_exec.read_json(self.r(ov_usb.FSCK_FILE)))
        if fd['run'] is not None:
            return None
        kline = name in self._usb_kdirty
        self._usb_kdirty.discard(name)
        boot = self.usb_boot_dirty(name)  # critic -110 M-2: the boot line of this partition is used at its first look (whatever follows)
        if not kline and not (boot and ov_usb.exfat_dirty(self.usb_bootsec(dev)) is not False):
            return None  # the bit alone is no proof (a driver may set it while mounted); with the boot line a clean bit vetoes
        if (fd['devs'].get(name) or {}).get('left') == 1:
            return None  # fix usbfsck: the check of this boot left the VolumeDirty bit: never again (our own mount's line = no loop)
        n = (fd['devs'].get(name) or {}).get('n', 0)
        if n >= ov_usb.FSCK_MAX:
            return None  # checked FSCK_MAX times in this boot already: taken as before (the kernel finding VPN-OWN-402 stays)
        fd['devs'][name] = {'n': n + 1}
        ov_exec.write_json(self.r(ov_usb.FSCK_FILE), fd, sync=False)
        tool = self.usb_fsck_tool()
        kind = self.usb_fsck_kind(tool) if tool is not None else None
        if kind != ov_usb.FSCK_REPAIR:  # no tool / a tool that cannot repair (GL: relan 1.2.x): never unmounted, taken as it is, said once
            fd['devs'][name]['left'] = 1
            ov_exec.write_json(self.r(ov_usb.FSCK_FILE), fd, sync=False)
            bit = ov_usb.exfat_dirty(self.usb_bootsec(dev))
            self.usb_say(C('OWN-USB-FSCK'), [['why', 'tool' if tool is None else 'norepair'], ['dev', dev], ['rc', None], ['seconds', None],
                                             ['dirty', None if bit is None else (1 if bit else 0)]])
            return None
        mnt = ov_usb.mnt_rec(self._read_text(self.USB_MOUNTS), dev, picked['dir'])  # fix usbfsck: how it is mounted (to mount it back so)
        rc, _out, _err = self.ctx.run(['umount', picked['dir']], timeout=30)  # critic -110 B(4): never a lazy unmount (-l)
        if rc != 0 or self._usb_on_dev(dev):
            back, mrc = True, None
            if rc == 0:  # another mount point of it was kept: the one taken away comes back (fix usbfsck: the way it was)
                back, mrc = self.usb_remount(dev, mnt, False)
            self.usb_say(C('OWN-USB-FSCK'), [['why', 'busy'], ['dev', dev], ['rc', rc], ['seconds', None], ['dirty', None]])
            if not back:
                self.usb_say(C('OWN-USB-FSCK'), [['why', 'nomount'], ['dev', dev], ['rc', mrc], ['seconds', None], ['dirty', None]])
            return None
        self._usb_fsck_files()
        fd['run'] = {'dev': dev, 't0': now, 'long': 0}
        if mnt is not None:
            fd['run']['mnt'] = mnt
        ov_exec.write_json(self.r(ov_usb.FSCK_FILE), fd, sync=False)
        if not self.usb_fsck_spawn(tool, dev):
            with open(self.r(ov_usb.FSCK_RC), 'w') as f:
                f.write('-1\n')  # never started: the next poll mounts it again and says rc=-1
        sett = ov_usb.setting(self.settings.get('usb_logs'))
        return self._usb_state({'target': 'ram' if sett == 2 else 'internal', 'why': 'checking'})

    def usb_fsck_poll(self, now):
        """Every writer step: a running check -> True (the state says why=checking; after FSCK_LONG s 431 why=long once; the check is never
        killed). Its end (the rc file; or its shell gone without one; or no pid file FSCK_LOST s after the start: rc=-1) -> mounted back the way it was (usb_remount)
        (the path may change), 431 why=done rc seconds (why=tool for rc 126 / 127: the program could not run), a look at once -> False."""
        fd = ov_usb.fsck_clean(ov_exec.read_json(self.r(ov_usb.FSCK_FILE)))
        run = fd['run']
        if run is None:
            return False
        rc = ov_usb.fsck_rc(self._read_text(self.r(ov_usb.FSCK_RC)))
        if rc is None:
            ptxt = self._read_text(self.r(ov_usb.FSCK_PID)).strip()
            pid = int(ptxt) if ptxt.isdigit() else None
            if pid is not None and not self.usb_fsck_alive(pid):
                rc = ov_usb.fsck_rc(self._read_text(self.r(ov_usb.FSCK_RC)))
                rc = -1 if rc is None else rc
            elif pid is None and now - run['t0'] >= ov_usb.FSCK_LOST:
                rc = -1
        if rc is None:
            if not run['long'] and now - run['t0'] >= ov_usb.FSCK_LONG:
                run['long'] = 1
                ov_exec.write_json(self.r(ov_usb.FSCK_FILE), fd, sync=False)
                self.usb_say(C('OWN-USB-FSCK'), [['why', 'long'], ['dev', run['dev']], ['rc', None], ['seconds', int((now - run['t0']) // 1)], ['dirty', None]])
            if not isinstance(self._usb, dict) or self._usb.get('why') != 'checking':
                sett = ov_usb.setting(self.settings.get('usb_logs'))
                self._usb_state({'target': 'ram' if sett == 2 else 'internal', 'why': 'checking'})
            return True
        fd['run'] = None
        name = run['dev'][5:]
        # fix usbfsck: the VolumeDirty bit after the check, read while the stick is still unmounted; set or unknown = left (see ov_usb)
        dirty = ov_usb.exfat_dirty(self.usb_bootsec(run['dev']))
        if dirty is not False:
            fd['devs'][name] = dict(fd['devs'].get(name) or {'n': 1}, left=1)
        ov_exec.write_json(self.r(ov_usb.FSCK_FILE), fd, sync=False)
        self._usb_fsck_files()
        back, mrc = self.usb_remount(run['dev'], run.get('mnt'), True)  # fix usbfsck: the way it was (GL: never `block mount`)
        why = 'tool' if rc in ov_usb.FSCK_NORUN else 'done'  # the program could not run (126 / 127): no check was made
        self.usb_say(C('OWN-USB-FSCK'), [['why', why], ['dev', run['dev']], ['rc', rc], ['seconds', max(0, int((now - run['t0']) // 1))],
                                         ['dirty', None if dirty is None else (1 if dirty else 0)]])
        if not back:
            self.usb_say(C('OWN-USB-FSCK'), [['why', 'nomount'], ['dev', run['dev']], ['rc', mrc], ['seconds', None], ['dirty', None]])
        self._usb_next, self._usb_mt, self._usb_retry = now, None, 0  # a look at once (the mount path may be another one now)
        return False

    def _usb_back(self, dev, mnt, anywhere):
        """fix usbfsck: the partition is mounted again (anywhere, or at its own kept mount point)."""
        return ov_usb.mounted_at(self._read_text(self.USB_MOUNTS), dev, None if anywhere or mnt is None else mnt['dir'])

    def usb_remount(self, dev, mnt, anywhere):
        """fix usbfsck (stand -110: `block mount` mounts nothing on GL): the partition mounted back the way it was (ov_usb.remount_plan;
        each try only while it is not mounted again) -> (True, None) | (False, the rc of the last mount try)."""
        last = None
        for argv in ov_usb.remount_plan(dev, mnt):
            if self._usb_back(dev, mnt, anywhere):
                return True, None
            rc, _out, _err = self.ctx.run(argv, timeout=60)
            if argv[0] != 'mkdir':
                last = rc
        return (True, None) if self._usb_back(dev, mnt, anywhere) else (False, last)

    # ---- a12-108 the recovery kit on HSKIT (design §11, §12a.1): recovery/A and recovery/B, written at different times ----
    def usb_sha(self, data):
        return hashlib.sha256(data.encode('utf-8') if isinstance(data, str) else data).hexdigest()

    def usb_kit_sources(self):
        """The kit programs from the installed package: ({name: text}, version) - KIT.json lists them; + the list and its release signature."""
        out = {}
        try:
            with open(self.KIT_SRC + '/KIT.json', 'r', encoding='utf-8') as f:
                kit = json.loads(f.read())
        except (OSError, ValueError):
            return {}, None
        names = sorted(n for n in (kit.get('files') or {}) if n in ov_usb.KIT_ALLOW) + ['KIT.json', 'hs-recover.sha256', 'hs-recover.sha256.sig']
        for n in names:
            try:
                with open(self.KIT_SRC + '/' + n, 'r', encoding='utf-8') as f:
                    out[n] = f.read().replace('\r\n', '\n')
            except OSError:
                continue
        return out, kit.get('version')

    def _read_bytes(self, path):
        try:
            with open(path, 'rb') as f:
                return f.read()
        except OSError:
            return None

    def _read_flash(self, path):
        """Critic 108 M-1: a module file on flash as this process sees it (the RAM shadow first while the flash is read-only, like the
        Lua twin's E.read_file)."""
        return self._read_bytes(ov_exec.ro_read_path(path))

    def usb_encrypt(self, plain, pub):
        """The kit copy of plain bytes encrypted to the recipient public key (hs-crypt.sh: X25519 + AES-256-CBC + HMAC-SHA256, the router's
        OpenSSL) -> the HSENC1 text bytes or None (no openssl / an error: the copy is left out, VPN-OWN-426 names it)."""
        d = self.r('kit-tmp')
        try:
            os.makedirs(d, mode=0o700, exist_ok=True)
            with open(d + '/plain', 'wb') as f:
                f.write(plain)
            rc, _o, _e = self.ctx.run(['sh', self.KIT_SRC + '/hs-crypt.sh', 'enc', ov_exec.ro_read_path(pub), d + '/plain', d + '/out'],
                                      timeout=120)
            return self._read_bytes(d + '/out') if rc == 0 else None
        finally:
            for n in ('plain', 'out'):
                try:
                    os.remove(d + '/' + n)
                except OSError:
                    pass

    def usb_kit_dynamic(self, prev, prevget):
        """The parts of the kit made on the router (coordinator 29.11): the owner's key (key.pem, the private key under the phrase; pub.pem),
        the package (the installer's /tmp/<pkg>_<installed version>_all.ipk), never the firmware (critic 108 C-1, owner 29.11 21:37: a
        firmware is never taken into the kit from the stick), the encrypted settings (`sysupgrade -b`) and module state (tar of the module
        folder) - made only in a steady state of the core snapshot (M-008), a changed one keeps the previous copy as cfg-prev (last known
        good); unchanged = the copy on the stick is kept. prev = the manifest of the newest copy MACed with the owner's k_auth (critic 108
        C-1: never a copy that is only whole), or None; prevget(name) -> its bytes. Critic 108 H-1: the encrypted
        parts are kept only when the copy says they were made for the current public key (pubh); after a new key every part is encrypted
        again (cfg-prev, which cannot be, is left out) - never a part of an old key MACed again. -> ({name: bytes}, {meta})."""
        out, meta = {}, {}
        pm = prev or {'files': {}}
        pub = self.p('kit-pub.pem')
        pubtext = self._read_flash(pub)
        pubh = self.usb_sha(pubtext)[:16] if pubtext else None
        if pubtext:
            out['pub.pem'], meta['pubh'] = pubtext, pubh
        same = pubh is not None and pm.get('pubh') == pubh  # the encrypted parts of prev were made for this key
        key = self._read_bytes(self.r('usb-key.pem'))
        if key is None and 'key.pem' in pm['files'] and pm['files'].get('pub.pem', [None])[0] == self.usb_sha(pubtext or b''):
            key = prevget('key.pem')  # the private key of the same public key
        if key:
            out['key.pem'] = key
        ctl = self._read_bytes(self.OPKG_CONTROL)
        ver = ov_usb.control_version(ctl.decode('utf-8', 'replace') if ctl else '')
        name = ov_usb.ipk_name(ver)
        ipk = self._read_bytes(self.IPK_DIR + '/' + name) if name else None
        if ipk is None and ver and pm.get('pkgv') == ver and 'package.ipk' in pm['files']:
            ipk = prevget('package.ipk')
        if ipk:
            out['package.ipk'], meta['pkgv'] = ipk, ver
        # critic 108 C-1 (owner 29.11 21:37): firmware.tar is never taken into the kit from the stick (no copy of it is carried)
        if pubtext:
            core = ov_exec.read_json(self.r(ov_usb.CORE))
            for part, digest_key, make in (('cfg.tgz.hse', 'cfg', self._kit_cfg), ('module.tgz.hse', 'mod', self._kit_mod)):
                plain = make() if ov_usb.steady(core) else None
                self.usb_beat()  # critic 108 M-3: between the kit steps
                digest = self.usb_sha(ov_usb.tgz_digest_input(plain)) if plain else None
                if same and digest is not None and digest == pm.get(digest_key) and part in pm['files']:
                    plain = None  # unchanged: the copy on the stick stays (a new encryption would differ every time)
                if plain is not None:
                    enc = self.usb_encrypt(plain, pub)
                    self.usb_beat()
                    if enc:
                        if part == 'cfg.tgz.hse' and 'cfg.tgz.hse' in pm['files'] and same:
                            old = prevget('cfg.tgz.hse')
                            if old:
                                out['cfg-prev.tgz.hse'] = old  # M-008: the last known good settings copy
                        out[part], meta[digest_key] = enc, digest
                        continue
                for n in ((part, 'cfg-prev.tgz.hse') if part == 'cfg.tgz.hse' else (part,)):
                    if n in pm['files'] and same:  # critic 108 H-1: never a part encrypted to another key
                        old = prevget(n)
                        if old:
                            out[n] = old
                if pm.get(digest_key) and part in out:
                    meta[digest_key] = pm[digest_key]
        return out, meta

    def _kit_cfg(self):
        d = self.r('kit-tmp')
        os.makedirs(d, mode=0o700, exist_ok=True)
        try:
            rc, _o, _e = self.ctx.run(['sysupgrade', '-b', d + '/cfg.tgz'], timeout=120)
            return self._read_bytes(d + '/cfg.tgz') if rc == 0 else None
        finally:
            try:
                os.remove(d + '/cfg.tgz')
            except OSError:
                pass

    def _kit_mod(self):
        d = self.r('kit-tmp')
        os.makedirs(d, mode=0o700, exist_ok=True)
        try:
            # Nano integ108 X2: k_auth (and the RAM key, should it be there) never goes into the kit, not even encrypted
            rc, _o, _e = self.ctx.run(['tar', 'czf', d + '/mod.tgz', '-C', self.conf, '--exclude=./kit-auth.key', '--exclude=kit-auth.key', '--exclude=./usb-key.pem', '--exclude=usb-key.pem', '.'], timeout=120)
            return self._read_bytes(d + '/mod.tgz') if rc == 0 else None
        finally:
            try:
                os.remove(d + '/mod.tgz')
            except OSError:
                pass

    KIT_FILE_MAX = 64 * 1024 * 1024  # Nano integ108 X3: a kit file read into memory is at most this (a larger one = missing)

    def _kit_file(self, dfd, dev, name, cap=1024 * 1024):
        """A small kit file (a manifest, a MAC, a key) as bytes; None = missing; over cap bytes = b'' (never a whole large file in memory)."""
        try:
            fd = self._usb_open(dfd, name, dev, os.O_RDONLY)
        except FileNotFoundError:
            return None
        try:
            chunks, n = [], 0
            while True:
                b = os.read(fd, 65536)
                if not b:
                    break
                chunks.append(b)
                n += len(b)
                if n > cap:
                    return b''
            return b''.join(chunks)
        finally:
            os.close(fd)

    def _kit_sha(self, dfd, dev, name):
        """Critic 108 M-3: (sha256, size) of a kit file read in chunks (the writer beats every MiB), None = missing."""
        try:
            fd = self._usb_open(dfd, name, dev, os.O_RDONLY)
        except FileNotFoundError:
            return None
        try:
            h, n = hashlib.sha256(), 0
            while True:
                b = os.read(fd, 1024 * 1024)
                if not b:
                    break
                h.update(b)
                n += len(b)
                self.usb_beat()
            return h.hexdigest(), n
        finally:
            os.close(fd)

    def usb_kit_auth(self):
        """a12-108 X4: k_auth of the owner's phrase (<conf>/kit-auth.key, made at the keygen) -> {'salt', 'key'} or None (no key yet)."""
        raw = self._read_flash(self.p(ov_usb.AUTH_FILE))
        return ov_usb.auth_parse(raw.decode('ascii', 'replace')) if raw else None

    def usb_mac(self, text):
        """HMAC-SHA256(k_auth, text) by hs-crypt.sh mac (the router's OpenSSL; the key file stays on flash) -> hex or None."""
        d = self.r('kit-tmp')
        try:
            os.makedirs(d, mode=0o700, exist_ok=True)
            with open(d + '/mt', 'wb') as f:
                f.write(text.encode('utf-8') if isinstance(text, str) else text)
            rc, out, _e = self.ctx.run(['sh', self.KIT_SRC + '/hs-crypt.sh', 'mac', ov_exec.ro_read_path(self.p(ov_usb.AUTH_FILE)), d + '/mt'],
                                       timeout=60)
        finally:
            try:
                os.remove(d + '/mt')
            except OSError:
                pass
        mac = (out or '').strip() if rc == 0 else ''
        return mac if re.match(r'[0-9a-f]{64}\Z', mac) else None

    def _kit_read(self, dfd, dev, auth=None):
        """One kit copy -> None (no manifest) | {'ok': bool, 'm': manifest, 'file': the first bad file, 'src': bool}. a12-108 X4: a copy
        MACed with the current salt must carry the right MANIFEST.mac (else bad -> written again); a copy of another salt is whole but
        not current. Critic 108 C-1: 'src' = the copy may serve as a SOURCE of the next generation - only with k_auth, the current salt
        and a VERIFIED MAC (fail closed: no openssl / an error = no source; a whole copy without the MAC never lends a file)."""
        mt, ms = self._kit_file(dfd, dev, 'MANIFEST.txt'), self._kit_file(dfd, dev, 'MANIFEST.sha256')
        if mt is None and ms is None:
            return None
        m = ov_usb.manifest_parse(mt.decode('utf-8', 'replace')) if mt else None
        if m is None or not ms or ms.decode('ascii', 'replace').split(' ')[0].strip() != self.usb_sha(mt):
            return {'ok': False, 'm': m or {'gen': 0, 'files': {}}, 'file': 'MANIFEST.txt', 'src': False}
        for n in sorted(m['files']):
            hs = self._kit_sha(dfd, dev, n)  # critic 108 M-3: in chunks, never a whole firmware in memory
            if hs is None or list(hs) != m['files'][n]:
                return {'ok': False, 'm': m, 'file': n, 'src': False}
        src = False
        if auth and m.get('auth') == auth['salt']:
            want = self.usb_mac(mt)
            have = self._kit_file(dfd, dev, ov_usb.MAC_FILE, 4096)
            have = have.decode('ascii', 'replace').split(' ')[0].strip() if have else None
            if want is not None and have != want:
                return {'ok': False, 'm': m, 'file': ov_usb.MAC_FILE, 'src': False}
            src = want is not None and have == want
        return {'ok': True, 'm': m, 'file': None, 'src': src}

    def _kit_write(self, dfd, dev, gen, src, meta):
        files = {}
        for n in sorted(src):
            self._usb_copy(dfd, dev, n, src[n])
            files[n] = [self.usb_sha(src[n]), len(src[n].encode('utf-8') if isinstance(src[n], str) else src[n])]
            self.usb_beat()  # critic 108 M-3: the writer beats between the kit steps
        mt = ov_usb.manifest_text(gen, meta, files)
        self._usb_copy(dfd, dev, 'MANIFEST.json', json.dumps(dict(meta, gen=gen, files=files, missing=ov_usb.kit_missing(src)),
                                                               sort_keys=True, indent=1) + '\n')
        self._usb_copy(dfd, dev, 'MANIFEST.txt', mt)
        if meta.get('auth'):  # a12-108 X4: the MAC of the owner's phrase key, before the commit point
            mac = self.usb_mac(mt)
            if mac:
                self._usb_copy(dfd, dev, ov_usb.MAC_FILE, mac + '  MANIFEST.txt\n')
        self._usb_copy(dfd, dev, 'MANIFEST.sha256', self.usb_sha(mt) + '  MANIFEST.txt\n')  # the commit point of the copy

    def usb_kit(self, now):
        """The kit on the HSKIT partition (only with the stick chosen and HSKIT mounted): both copies read and verified; a new generation is
        written to one copy first (even gen - A, odd - B), the other copy not earlier than KIT_SECOND s later and only after the first read
        back whole; a damaged copy is said (VPN-OWN-442) and written again; both damaged = VPN-OWN-427; what the kit lacks yet =
        VPN-OWN-426 once per take. Never raises (counted, M-032)."""
        st = self._usb if isinstance(self._usb, dict) else {}
        if ov_usb.setting(self.settings.get('usb_logs')) == 0 or not isinstance(st.get('kit'), str):
            return
        due = self._kit_t is None or now - self._kit_t >= ov_usb.KIT_EVERY or now < self._kit_t \
            or (self._kit_t1 is not None and now - self._kit_t1 >= ov_usb.KIT_SECOND)
        if not due:
            return
        self._kit_t = now
        try:
            src, ver = self.usb_kit_sources()
            if not src:
                return
            try:
                with open(self.USB_HOST, 'r') as f:
                    host = f.read()
            except (OSError, UnicodeDecodeError):
                host = ''
            meta = {'model': self._proc_first(self.USB_BOARD), 'gl': self._proc_first(self.USB_GLVER), 'pkg': ver}
            auth = self.usb_kit_auth()  # a12-108 X4: None = no recovery key yet -> no MAC (hs-recover.sh change modes refused: unsigned)
            if auth:
                meta['auth'] = auth['salt']
            sub = ov_usb.TOP + '/' + ov_usb.host_dir(host) + '/recovery'
            fds, states = {}, {}
            try:
                for x in ('A', 'B'):
                    fds[x] = self.usb_base(st['kit'], sub + '/' + x)
                    states[x] = self._kit_read(fds[x][0], fds[x][1], auth)
                    self.usb_beat()
                # critic 108 C-1: only a copy MACed with the owner's k_auth lends files to the next generation
                okc = sorted([x for x in ('A', 'B') if states[x] and states[x].get('ok') and states[x].get('src')],
                             key=lambda x: -states[x]['m']['gen'])
                best = okc[0] if okc else None
                pm = states[best]['m'] if best else None

                def prevget(n):
                    return self._kit_file(fds[best][0], fds[best][1], n, self.KIT_FILE_MAX) if best and n in pm['files'] else None
                dyn, extra = self.usb_kit_dynamic(pm, prevget)
                self.usb_beat()
                src = dict(src, **dyn)
                meta.update(extra)
                want = {n: self.usb_sha(src[n]) for n in src}
                plan = ov_usb.kit_plan(states['A'], states['B'], want, meta, now, self._kit_t1)
                for x in plan['bad']:
                    key = (x, plan['gen'], states[x].get('file'))
                    if key not in self._kit_bad:
                        self._kit_bad.add(key)
                        if len(plan['bad']) == 2:
                            self.usb_say(C('OWN-USB-KIT-BAD'), [['file', states[x].get('file')]])
                        else:
                            self.usb_say(C('OWN-USB-COPY-BAD'), [['copy', x], ['file', states[x].get('file')]])
                if plan['write']:
                    first = not any(s and s.get('ok') and s['m']['gen'] == plan['gen'] for s in states.values())
                    self._kit_write(fds[plan['write']][0], fds[plan['write']][1], plan['gen'], src, dict(meta, t=int(self.ctx.wall() or 0)))
                    self._kit_t1 = now if first else None
                    self._kit_bad = {k for k in self._kit_bad if k[0] != plan['write']}
            finally:
                for fd, _dev in fds.values():
                    os.close(fd)
            self._kit_gen = plan['gen']
            if isinstance(self._usb, dict):
                self._usb['kitgen'] = plan['gen']
            if self._kit_said != self._usb_take:
                self._kit_said = self._usb_take
                miss = ov_usb.kit_missing(src)
                if miss:
                    self.usb_say(C('OWN-USB-KIT-OLD'), [['missing', ','.join(miss)], ['gen', plan['gen']]])
        except (OSError, ov_usb.Unsafe, ValueError, TypeError) as e:
            self.usb_internal('kit', e)

    def _keygen_undo(self, path, old, mode):
        """Critic 108 M-2: a key file back to what it was before the keygen (None = it did not exist)."""
        try:
            if old is None:
                ov_exec.remove_durable(path)
            else:
                ov_exec.write_bytes(path, old, True, mode)
        except OSError:
            pass

    def usb_keygen(self, phrase):
        """a12-108 (design §10, coordinator 29.11: the router's OpenSSL): a new X25519 key pair; the PUBLIC key -> <conf>/kit-pub.pem (the
        writer encrypts the kit copies with it, no phrase needed); the PRIVATE key only under the owner's phrase (PKCS#8, AES-256-CBC,
        PBKDF2 200000) -> <ram>/usb-key.pem for the writer (key.pem in the kit A/B) and returned to the page for the owner's PC copy. The
        phrase is never written to flash: a 0600 RAM file for the openssl calls, removed at once. -> (code, the protected key text).
        a12-108 X4 (owner 29.11 «фраза владельца»): the same phrase gives k_auth = PBKDF2-HMAC-SHA256(phrase, a new salt, 200000) ->
        <conf>/kit-auth.key (0600, flash only, never on the stick): the writer MACs the kit manifest with it, hs-recover.sh derives it
        again from the phrase before any change. A new keygen = a new salt: the kit copies are MACed again at the next kit look."""
        if not isinstance(phrase, str) or len(phrase) < ov_usb.PASS_MIN or '\n' in phrase or '\r' in phrase:
            return self.say(C('OWN-USB-RECOVER-REFUSED'), [['mode', 'keygen'], ['why', 'phrase']]), None  # one line: openssl reads line 1
        if ov_usb.setting(self.settings.get('usb_logs')) == 0:
            return self.say(C('OWN-USB-RECOVER-REFUSED'), [['mode', 'keygen'], ['why', 'off']]), None
        ro = self.owner_write_refused('usb-keygen')  # the keys must persist: never only in the RAM shadow of a read-only flash
        if ro:
            return ro, None
        d = self.r('kit-key')
        os.makedirs(d, mode=0o700, exist_ok=True)
        pf = d + '/pass'
        ka = None
        try:
            fd = os.open(pf, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            try:
                os.write(fd, phrase.encode('utf-8'))
            finally:
                os.close(fd)
            rc, _o, _e = self.ctx.run(['sh', self.KIT_SRC + '/hs-crypt.sh', 'keygen', d + '/priv.pem', d + '/pub.pem', pf], timeout=120)
            if rc == 0:
                rk, ko, _e = self.ctx.run(['sh', self.KIT_SRC + '/hs-crypt.sh', 'kauth', pf, 'new'], timeout=120)
                ka = ov_usb.kauth_out(ko) if rk == 0 else None
                if ka is None:
                    rc = rk if rk else 5
        finally:
            try:
                os.remove(pf)
            except OSError:
                pass
        priv, pub = self._read_bytes(d + '/priv.pem'), self._read_bytes(d + '/pub.pem')
        for n in ('priv.pem', 'pub.pem'):
            try:
                os.remove(d + '/' + n)
            except OSError:
                pass
        if rc != 0 or not priv or not pub or ka is None:
            return self.say(C('OWN-USB-RECOVER-REFUSED'), [['mode', 'keygen'], ['why', 'crypto' if rc == 3 else 'keygen'], ['rc', rc]]), None
        # critic 108 M-2: k_auth first, the public key LAST; a failed write or a flash that turned read-only meanwhile (the writes went
        # only to the RAM shadow) puts both back - never a new public key without its k_auth (or the other way round), never «saved»
        pa, pp = self.p(ov_usb.AUTH_FILE), self.p('kit-pub.pem')
        olda, oldp = self._read_flash(pa), self._read_flash(pp)
        try:
            ov_exec.write_bytes(pa, ov_usb.auth_text(ka[0], ka[1]).encode('ascii'), True, 0o600)
            ov_exec.write_bytes(pp, pub, True, 0o644)
            wrote = True
        except OSError:
            wrote = False
        if not wrote or self.flash_ro():
            self._keygen_undo(pp, oldp, 0o644)
            self._keygen_undo(pa, olda, 0o600)
            if self.flash_ro():
                return self.owner_write_refused('usb-keygen'), None
            return self.say(C('OWN-USB-RECOVER-REFUSED'), [['mode', 'keygen'], ['why', 'keygen'], ['rc', 5]]), None
        ov_exec.write_bytes(self.r('usb-key.pem'), priv, False, 0o600)
        return self.say(C('OWN-USB-KEY'), [['pub', self.usb_sha(pub)[:12]]]), priv.decode('ascii', 'replace')

    def usb_recover_check(self):
        """a12-108: the page's «Проверить аварийный комплект» - ONLY the program installed with the package runs (never a script from the
        stick, M-123 / M-124), in --check (it changes nothing). -> (code, lines)."""
        ws = ov_exec.read_json(self.r(self.USB_FILE))
        kit = ws.get('kit') if isinstance(ws, dict) else None
        if not isinstance(kit, str) or not ov_usb.path_ok(kit):
            return self.say(C('OWN-USB-RECOVER-REFUSED'), [['mode', 'check'], ['why', 'kit-missing']]), []
        try:
            with open(self.USB_HOST, 'r') as f:
                host = f.read()
        except (OSError, UnicodeDecodeError):
            host = ''
        rc, out, _err = self.ctx.run(['sh', self.KIT_SRC + '/hs-recover.sh', '--check', '--kit',
                                      kit + '/' + ov_usb.TOP + '/' + ov_usb.host_dir(host) + '/recovery'], timeout=120)
        lines = [x for x in (out or '').split('\n') if x.startswith('HSREC ')][-60:]
        last = lines[-1] if lines else ''
        f = dict(p.split('=', 1) for p in last[6:].split(' ') if '=' in p)
        if f.get('result') == 'ok':
            return self.say(C('OWN-USB-RECOVER'), [['mode', 'check'], ['why', f.get('why')]]), lines
        return self.say(C('OWN-USB-RECOVER-REFUSED'), [['mode', 'check'], ['why', f.get('why') or 'run'], ['rc', rc]]), lines

    def usb_internal(self, where, e):
        """Matrix M-032: an unexpected error of the stick part is counted (status 'errs') and said at most once per hour, never silent."""
        self._usb_errs += 1
        now = self.ctx.clock()
        if self._usb_errt is None or now - self._usb_errt >= ov_usb.INTERNAL_GAP or now < self._usb_errt:
            self._usb_errt = now
            try:
                self.usb_say(C('OWN-USB-INTERNAL'), [['where', where], ['error', type(e).__name__], ['n', self._usb_errs]])
            except Exception:  # noqa: BLE001 - the counter is kept even when the code cannot be said
                pass

    def usb_writer_step(self, now):
        """One step of the writer: the daemon's setting, the spooled batches (their kernel findings first), a look when due (a changed
        stick set in /proc/mounts read every MOUNTS_EVERY s - only a stick plugged in again loses its hold, M-033 -, every DETECT_EVERY
        s, a changed setting, a kernel finding), the batches written (or dropped without a stick), the heartbeat. Never raises."""
        written = None
        try:
            cmd = ov_exec.read_json(self.r(self.USB_CMD))
            if isinstance(cmd, dict) and 'setting' in cmd:
                self.settings['usb_logs'] = ov_usb.setting(cmd.get('setting'))
            if isinstance(cmd, dict) and 'warn' in cmd:  # 30.11 (a12-110)
                self.settings['usb_warn_new'] = ov_usb.warn_setting(cmd.get('warn'))
            poke = os.path.exists(self.r(ov_usb.STICK_POKE))  # 30.11 (a12-110): the owner's choice about the stick: a look at once
            if poke:
                try:
                    os.remove(self.r(ov_usb.STICK_POKE))
                except OSError:
                    pass
            sp = self.r(self.USB_SPOOL)
            names = sorted(n for n in (os.listdir(sp) if os.path.isdir(sp) else []) if ov_usb.batch_ok(n))
            batches = []
            for n in names:
                b = ov_exec.read_json(os.path.join(sp, n))
                batches.append((n, b))
                for k in (b.get('kinds') or []) if isinstance(b, dict) else []:
                    if (k in ov_usb.KMSG_CODE or k in ov_usb.KINDS_EXTRA) and k not in self._usb_kinds:
                        self._usb_kinds.append(k)
                kd = b.get('kdev') if isinstance(b, dict) and isinstance(b.get('kdev'), dict) else {}
                for k, v in kd.items():  # 30.11 (a12-110): the partition each kernel kind named
                    if k in ov_usb.KMSG_CODE and isinstance(v, str) and ov_usb.DEV.match(v):
                        self._usb_kdev[k] = v
                        if k == 'dirty':
                            self._usb_kdirty.add(v[5:])  # checked at the next look that would take that partition
            checking = self.usb_fsck_poll(now)  # 30.11 (a12-110): while a check runs: no look, no kit, no watchdog (the stick is unmounted)
            due = self._usb is None or self._usb_next is None or now >= self._usb_next or now < self._usb_next - ov_usb.DETECT_EVERY
            # a12-109: the mounts are read for a look due by time too - a stick plugged in again loses its hold before that look (M-033)
            if due or self._usb_mt is None or now - self._usb_mt >= ov_usb.MOUNTS_EVERY or now < self._usb_mt:
                if not due:
                    self._usb_mt = now  # the cadence of the reads between the looks (as before)
                try:
                    with open(self.USB_MOUNTS, 'r') as f:
                        text = f.read()
                except (OSError, UnicodeDecodeError):
                    text = ''
                allc = ov_usb.mounts(text, self.USB_ROOTS)
                if ov_usb.signature(allc) != self._usb_sig:
                    due = True
                    self._usb_retry = 0  # a12-109: a changed mount starts the re-check from 15 s again
                    for k in ov_usb.replugged(self._usb_keys, [c['dev'] + ' ' + c['dir'] for c in allc]):
                        self._usb_bad.pop(k, None)  # M-033: only a stick plugged in again gets a new chance
                        self._usb_badn.pop(k, None)
            if self._usb_kinds and self.usb_kernel(now):
                due = True
            if self._usb_sett != ov_usb.setting(self.settings.get('usb_logs')) or poke:
                due = True
            req = ov_exec.read_json(self.r(self.USB_PREP)) if not checking else None
            if isinstance(req, dict):  # a12-108: «Подготовить флешку» (the owner typed the word)
                try:
                    os.remove(self.r(self.USB_PREP))
                except OSError:
                    pass
                if self.usb_prepare(req, now):
                    due = True
            if due and not checking:
                self._usb_next = now + ov_usb.DETECT_EVERY
                self.usb_detect(now)
            if not checking:
                ov_stick.swap(self, now)  # a12-111: another stick in the same place = nothing more is written to it (before the batches)
            for n, b in batches:
                ok = self.usb_write_batch(b, now)
                written = ok if written is None else (written and ok)
                try:
                    os.remove(os.path.join(sp, n))
                except OSError:
                    pass
            if not checking:
                ov_stick.eject(self, now)  # a12-111: «Безопасно извлечь» (after this step's batches)
                self.usb_watch(now)  # a12-109: the stick watchdog (after the batches: a written batch is its test)
                self.usb_kit(now)  # a12-108: the recovery kit on HSKIT (A/B)
                ov_stick.files(self, now)  # a12-111: the trust mark and INDEX.html
            self.usb_beat()
        except Exception as e:  # noqa: BLE001 - the writer never dies of one bad step, but never silently (M-032)
            self.usb_internal('writer', e)
        return written

    def cmd_usb_writer(self, dpid=None):
        """`usb-writer <daemon pid>`: the writer process. Steps every second while the daemon lives (a last step drains the spool),
        ends when the setting is off. Its own pid in <ram>/usb-writer.pid."""
        self._usb_writer = True
        dpid = int(dpid) if isinstance(dpid, str) and dpid.isdigit() else dpid if isinstance(dpid, int) else None
        try:
            with open(self.r(self.USB_WPID), 'w') as f:
                f.write('%d\n' % os.getpid())
        except OSError:
            pass
        while True:
            alive = dpid is not None and os.path.exists('/proc/%d' % dpid)
            self.usb_writer_step(self.ctx.clock())
            if not alive or ov_usb.setting(self.settings.get('usb_logs')) == 0:
                self.glog_usb_step(self.ctx.clock())  # a12-111 glog: the last records of the journal
                self.usb_pwr_release()  # a12-109: the writer ends - the USB power control given back
                break
            self.glog_usb_slices(1.0)  # a12-111 glog: the second between the steps in USB_POLL slices, the journal copied in each
        return C('OWN-PLAN-NOOP')

    # a12-111 glog (owner 30.11 ~16:20 «все состояния всех серверов постоянно ... на флешку и на флеш-память внутреннюю одновременно ... до
    # миллисекунд»): the STATE JOURNAL (ov_glog: the record line, the budget, the reader; design the internal design notes).
    # Every process of the module appends its records to the RAM journal <ram>/gNNNNNNNN.glog only (one write(), never a medium: the tick never waits
    # for a flash or a stick); the flash writer process `glog-writer <daemon pid>` copies the complete lines to <conf>/glog/ (write + fsync
    # at once within the wear budget), the stick writer (usb-writer) copies them to <host>/glog/ on the stick every USB_POLL s. Each copier
    # keeps its offsets in RAM (a restarted copier goes on without repeats). Lua twin: the App:glog_* functions of ov_main.lua.
    GLOG_WPID = 'glog-writer.pid'  # <ram>: the flash writer's pid
    GLOG_WFILE = 'glog-w.json'  # <ram>: the flash writer's state {hb, boot, offs, seg, n, lost, drop, saver, errs, mode}
    GLOG_UFILE = 'glog-u.json'  # <ram>: the stick copier's state {boot, offs, seg, size, take, n, lost}
    GLOG_CMD = 'glog-cmd.json'  # <ram>: the daemon's settings for the flash writer {on, mode, mb}
    GLOG_NOTES = 'glog-notes'  # <ram>/: the codes the flash writer hands to the daemon
    GLOG_READ_MAX = 256 * 1024  # bytes a copier takes from the RAM journal per step
    GLOG_CMD_KEYS = (('on', 'glog'), ('mode', 'glog_flash'), ('mb', 'glog_flash_mb'), ('hours', 'glog_flash_hours'),
                     ('hours_ns', 'glog_flash_hours_nostick'), ('udays', 'glog_usb_days'), ('umb', 'glog_usb_mb'))

    def glog_on(self):
        return ov_glog.on(self.settings.get('glog')) == 1

    def glog_cfg(self):
        return {'on': ov_glog.on(self.settings.get('glog')), 'mode': ov_glog.flash_mode(self.settings.get('glog_flash')),
                'mb': ov_glog.setting(self.settings.get('glog_flash_mb'), ov_glog.FLASH_MB),
                'hours': ov_glog.setting(self.settings.get('glog_flash_hours'), ov_glog.FLASH_HOURS),  # owner 30.11 ~18:00: the retention
                'hours_ns': ov_glog.setting(self.settings.get('glog_flash_hours_nostick'), ov_glog.NOSTICK_HOURS),
                'udays': ov_glog.setting(self.settings.get('glog_usb_days'), ov_glog.USB_DAYS),
                'umb': ov_glog.setting(self.settings.get('glog_usb_mb'), ov_glog.USB_MB)}

    def glog_wall_ms(self):
        f = getattr(self.ctx, 'wall_ms', None)
        if callable(f):
            return f()
        w = self.ctx.wall()
        return int(w * 1000) if _numv(w) and w > 0 else 0

    def glog_put(self, typ, payload):
        """One record into the RAM journal (every process; ONE write() with O_APPEND; never a flash or a stick). Never raises: a failed
        record is counted (the status 'glog' ram_lost)."""
        if not self.glog_on():
            return False
        try:
            self._glog_n = getattr(self, '_glog_n', 0) + 1
            self._glog_boot = getattr(self, '_glog_boot', None) or self.ctx.boot_id()  # one process lives in one boot
            line = ov_glog.record(int(self.ctx.clock() * 1000), self.glog_wall_ms(), self._glog_boot, os.getpid(), self._glog_n, typ,
                                  payload).encode('utf-8')
            path = self._glog_seg(len(line))
            fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            try:
                os.write(fd, line)
            finally:
                os.close(fd)
            return True
        except (OSError, ValueError, TypeError):
            self._glog_lost = getattr(self, '_glog_lost', 0) + 1
            return False

    def _glog_ram_segs(self, d):
        segs = []
        for x in sorted(n for n in (os.listdir(d) if os.path.isdir(d) else []) if ov_glog.seg_ok(n)):
            try:
                segs.append([x, os.path.getsize(os.path.join(d, x))])
            except OSError:
                pass
        return segs

    def _glog_seg(self, n):
        """The RAM segment for a record of n bytes: the one this process used while it has room (one stat), else the newest one or a new
        one after it; the oldest go beyond RAM_MAX (any process may do it: a removal twice is harmless)."""
        d = self.ram  # the segments gNNNNNNNN.glog lie in <ram> itself (no folder: one fork less per process in the Lua twin)
        cur = getattr(self, '_glog_cur', None)
        if cur is not None:
            try:
                if os.path.getsize(os.path.join(d, cur)) + n <= ov_glog.RAM_SEG:
                    return os.path.join(d, cur)
            except OSError:
                pass
        segs = self._glog_ram_segs(d)
        cur = segs[-1][0] if segs and segs[-1][1] + n <= ov_glog.RAM_SEG else None
        if cur is None:
            cur = ov_glog.next_seg([s[0] for s in segs])
            segs.append([cur, 0])
        for x in ov_glog.trim(segs, ov_glog.RAM_MAX - ov_glog.RAM_SEG):  # room for the new segment to fill: all within RAM_MAX
            try:
                os.remove(os.path.join(d, x))
            except OSError:
                pass
        self._glog_cur = cur
        return os.path.join(d, cur)

    def glog_start(self, role):
        """A process that writes the journal for a while (the daemon, a writer) marks its start (B): role, the package version."""
        return self.glog_put('B', ov_glog.enc({'role': role, 'v': ov_glog.VERSION, 'pkg': self._glog_pkg()}))

    def _glog_pkg(self):
        try:
            with open(self.OPKG_CONTROL, 'r') as f:
                m = re.search(r'^Version:\s*(\S+)', f.read(), re.M)
            return m.group(1)[:40] if m else None
        except OSError:
            return None

    def glog_state(self, core, now):
        """The daemon, every loop (core_publish): the snapshot of every channel, tunnel, server and of the walk memory -> one S record when
        it changed (at once) or when the keyframe is due (with the probe quality, every KEYFRAME s). Never raises."""
        if not self.glog_on() or not isinstance(core, dict):
            return None
        try:
            ctl = ov_exec.read_json(self.r('ctl.json'))
            hosts = self._walk_hosts()
            st = ov_glog.state(core, ctl, hosts, False)
            key = ov_glog.state_key(st)
            due = ov_glog.state_due(getattr(self, '_glog_key', None), getattr(self, '_glog_kt', None), key, now)
            if due is None:
                return None
            if due == 'key' or getattr(self, '_glog_kt', None) is None:
                st = ov_glog.state(core, ctl, hosts, True)
                self._glog_kt = now
                rec = getattr(self, '_wear_rec', None)
                if rec is not None:  # a12-111 wear: the daily flash wear record (once a day, no extra flash file)
                    st['wear'] = rec
                    self._wear_rec = None
            self._glog_key = key
            self.glog_put('S', ov_glog.snap_text(st))  # nanohigh H04: never cut in the middle of its JSON
            return due
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as e:
            self.usb_internal('glog', e)
            return None

    # ---- the copiers (the flash writer process, the stick writer) ----
    def glog_take(self, offs, cap=None):
        """The complete lines of the RAM journal not copied yet. offs = {segment: bytes copied} (a copy is returned, advanced; the caller
        keeps it after a successful write). -> (bytes, new offs, lost) - lost = segments that went (RAM_MAX) before they were read."""
        cap = self.GLOG_READ_MAX if cap is None else cap
        d = self.ram
        try:
            names = sorted(n for n in os.listdir(d) if ov_glog.seg_ok(n))
        except OSError:
            names = []
        offs = dict(offs or {})
        lost = 0
        known = [ov_glog.seg_num(n) for n in offs if ov_glog.seg_ok(n)]
        if known and names:  # whole segments made and gone (RAM_MAX) before this copier read any of them
            lost = max(0, ov_glog.seg_num(names[0]) - max(known) - 1)
        for n in list(offs):
            if n not in names:
                offs.pop(n)
        out = []
        size = 0
        for n in names:
            if size >= cap:
                break
            off = offs.get(n, 0)
            try:
                with open(os.path.join(d, n), 'rb') as f:
                    f.seek(off)
                    data = f.read(cap - size)
            except OSError:
                continue
            k = ov_glog.complete(data)
            if k > 0:
                out.append(data[:k])
                size += k
                offs[n] = off + k
            elif n not in offs:
                offs[n] = off
        return b''.join(out), offs, lost

    def glog_note(self, code, fields):
        """The flash writer's code -> the daemon says it (<ram>/glog-notes/)."""
        try:
            d = self.r(self.GLOG_NOTES)
            os.makedirs(d, 0o700, exist_ok=True)
            self._glog_ns = getattr(self, '_glog_ns', 0) + 1
            ov_exec.write_json(os.path.join(d, ov_usb.batch_name(self.ctx.clock(), self._glog_ns)), [code, fields], sync=False)
        except (OSError, ValueError, TypeError):
            pass

    def glog_notes_take(self):
        d = self.r(self.GLOG_NOTES)
        for n in sorted(os.listdir(d) if os.path.isdir(d) else []):
            if not ov_usb.batch_ok(n):
                continue
            x = ov_exec.read_json(os.path.join(d, n))
            try:
                os.remove(os.path.join(d, n))
            except OSError:
                pass
            if isinstance(x, list) and len(x) == 2 and x[0] in ov_glog.NOTE_CODES and isinstance(x[1], list):
                self.say(x[0], [f for f in x[1] if isinstance(f, list) and len(f) == 2])

    def _glog_flash_segs(self, d):
        segs = []
        for x in sorted(n for n in os.listdir(d) if ov_glog.seg_ok(n)):
            try:
                segs.append([x, os.path.getsize(os.path.join(d, x))])
            except OSError:
                pass
        return segs

    def glog_wstart(self, now):
        """The flash writer starts: its RAM state of this boot (offsets: no repeats after a restart), the last flash segment checked for a
        torn tail (a power cut during a write: VPN-OWN-531), a NEW segment (never an append after a torn tail), VPN-OWN-530."""
        boot = self.ctx.boot_id()
        x = ov_exec.read_json(self.r(self.GLOG_WFILE))
        x = x if isinstance(x, dict) and x.get('boot') == boot else {}
        offs = x.get('offs') if isinstance(x.get('offs'), dict) else {}
        it = x.get('intent')
        if isinstance(it, dict) and ov_glog.seg_ok(it.get('seg')) and isinstance(it.get('offs'), dict) and _numv(it.get('size')) \
                and _numv(it.get('len')):
            try:  # the previous writer died around a commit: it landed whole = its offsets (no repeat), else the batch is copied again
                if os.path.getsize(os.path.join(self.p(ov_glog.DIR), it['seg'])) >= it['size'] + it['len']:
                    offs = it['offs']
            except OSError:
                pass
        self._gw = {'boot': boot, 'offs': offs, 'seg': None, 'size': 0,
                    'n': int(x.get('n') or 0), 'lost': int(x.get('lost') or 0), 'drop': int(x.get('drop') or 0), 'errs': int(x.get('errs') or 0),
                    'saver': None, 'err_t': None, 'hb': None, 'pend': b'', 'poffs': None, 'last': None, 'b': ov_glog.bucket(now),
                    'trim_t': None, 'oldest': None, 'keep_h': None}
        torn, bad, prev = 0, 0, None
        d = self.p(ov_glog.DIR)
        try:
            if not self.flash_ro():
                os.makedirs(d, 0o700, exist_ok=True)
            segs = self._glog_flash_segs(d) if os.path.isdir(d) else []
            if segs:
                prev = segs[-1][0]
                with open(os.path.join(d, prev), 'rb') as f:
                    s = ov_glog.scan(f.read())
                torn, bad = s['torn'], s['bad']
            self._gw['seg'] = ov_glog.next_seg([s[0] for s in segs])
        except OSError as e:
            self._gw['seg'] = ov_glog.seg_name(1)
            self._glog_werr(e, now)
        if torn or bad:
            self.glog_note(C('OWN-GLOG-TORN'), [['where', 'flash'], ['seg', prev], ['torn', torn], ['bad', bad]])
        self.glog_note(C('OWN-GLOG-WRITER'), [['where', 'flash'], ['seg', self._gw['seg']], ['mode', self.glog_cfg()['mode']],
                                               ['mb', self.glog_cfg()['mb']]])
        return self._gw

    def _glog_werr(self, e, now):
        gw = self._gw
        gw['errs'] += 1
        if gw['err_t'] is None or now - gw['err_t'] >= 600 or now < gw['err_t']:  # said at most every 10 minutes
            gw['err_t'] = now
            self.glog_note(C('OWN-GLOG-WRITE-FAILED'), [['where', 'flash'], ['error', ov_usb.err_name(getattr(e, 'errno', None), str(e))]])

    def glog_commit(self, data, cfg):
        """Append the pending records to the current flash segment and fsync them (a new segment: + the folder fsync, then the oldest go
        beyond the size cap)."""
        gw = self._gw
        d = self.p(ov_glog.DIR)
        if gw['size'] > 0 and gw['size'] + len(data) > ov_glog.FLASH_SEG:
            gw['seg'] = ov_glog.next_seg([s[0] for s in self._glog_flash_segs(d)] + [gw['seg']])
            gw['size'] = 0
        path = os.path.join(d, gw['seg'])
        new = not os.path.exists(path)
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        try:
            os.write(fd, data)
            os.fsync(fd)
        finally:
            os.close(fd)
        gw['size'] += len(data)
        if new:
            ov_exec.sync_dir(d)
            gw['trim_t'] = None  # a new segment: the trims at the end of this step

    def glog_stick_active(self):
        """owner 30.11 ~18:00: a stick copy is active = the stick writer's fresh state says the logs go to a stick (then the flash keeps only
        glog_flash_hours; else glog_flash_hours_nostick - the flash is the only persistent copy)."""
        ws = ov_exec.read_json(self.r(self.USB_FILE))
        return isinstance(ws, dict) and ws.get('target') == 'usb' and self.usb_ws_fresh(ws, self.ctx.clock()) and self.glog_on()

    @staticmethod
    def _glog_ends(path, size=None):
        """-> (the wall ms of the first record, of the last record) of a segment file (its first line and its last TAIL bytes)."""
        with open(path, 'rb') as f:
            head = f.readline(ov_glog.MAX_BODY + 32)
            size = os.fstat(f.fileno()).st_size if size is None else size
            f.seek(max(0, size - ov_glog.TAIL))
            tail = f.read(ov_glog.TAIL)
        return ov_glog.first_wall(head), ov_glog.last_wall(tail)

    def glog_flash_trim(self, cfg):
        """owner 30.11 ~18:00: the flash copy keeps hours - whole segments whose LAST record is older than the window go (from the oldest;
        never the active segment; only with a synchronised clock), then the size cap; the oldest record kept is remembered for the status."""
        gw = self._gw
        d = self.p(ov_glog.DIR)
        keep_h = cfg['hours'] if self.glog_stick_active() else cfg['hours_ns']
        gw['keep_h'] = keep_h
        names = [s[0] for s in self._glog_flash_segs(d)]
        if self.clock_synced():
            now_ms = self.glog_wall_ms()
            for n in names[:-1]:
                if n == gw['seg']:
                    break
                try:
                    last = self._glog_ends(os.path.join(d, n))[1]
                except OSError:
                    break
                if not ov_glog.age_old(last, now_ms, keep_h * 3600000):
                    break
                try:
                    os.remove(os.path.join(d, n))
                except OSError:
                    break
        segs = self._glog_flash_segs(d)
        for x in ov_glog.trim(segs, cfg['mb'] * 1024 * 1024):
            try:
                os.remove(os.path.join(d, x))
            except OSError:
                pass
        rest = [s[0] for s in self._glog_flash_segs(d)]
        oldest = None
        for n in rest:
            try:
                oldest = self._glog_ends(os.path.join(d, n))[0]
            except OSError:
                oldest = None
            if oldest is not None:
                break
        gw['oldest'] = oldest

    def _glog_wstate(self, gw, cfg, intent=None):
        ov_exec.write_json(self.r(self.GLOG_WFILE), {'hb': gw['hb'], 'boot': gw['boot'], 'offs': gw['offs'], 'seg': gw['seg'], 'n': gw['n'],
                                                     'lost': gw['lost'], 'drop': gw['drop'], 'saver': gw['saver'], 'errs': gw['errs'],
                                                     'mode': cfg['mode'], 'pid': os.getpid(), 'oldest': gw['oldest'], 'keep_h': gw['keep_h'],
                                                     'intent': intent}, sync=False)

    def _glog_intent(self, gw, cfg):
        """Before a commit: the RAM state says which segment grows from which size by how many bytes and the offsets after it (a writer
        killed between the fsync and its state update is followed by one that knows whether the batch landed - never a repeat)."""
        d = self.p(ov_glog.DIR)
        seg = gw['seg']
        size = gw['size']
        if size > 0 and size + len(gw['pend']) > ov_glog.FLASH_SEG:
            seg, size = None, 0  # a rotation: the new segment is named by the commit (the intent then says nothing)
        if seg is not None:
            try:
                size = os.path.getsize(os.path.join(d, seg))
            except OSError:
                size = 0
        self._glog_wstate(gw, cfg, {'seg': seg, 'size': size, 'len': len(gw['pend']), 'offs': gw['poffs']} if seg is not None else None)

    def glog_wstep(self, now, force=False):
        """One step of the flash writer: the new complete lines of RAM -> pending; the budget (ov_glog.flash_plan) says commit / wait / drop;
        the heartbeat and the state. Never raises."""
        gw = self._gw
        try:
            cmd = ov_exec.read_json(self.r(self.GLOG_CMD))
            if isinstance(cmd, dict):
                for k, name in self.GLOG_CMD_KEYS:
                    if k in cmd:
                        self.settings[name] = cmd[k]
            cfg = self.glog_cfg()
            base = gw['poffs'] if gw['poffs'] is not None else gw['offs']
            data, offs, lost = self.glog_take(base)
            if lost:
                gw['lost'] += lost
                self.glog_note(C('OWN-GLOG-LOST'), [['where', 'flash'], ['segments', lost]])
            if data or gw['poffs'] is None:
                gw['pend'] += data
                gw['poffs'] = offs
            if cfg['on'] != 1 or cfg['mode'] == 0 or self.flash_ro():
                plan = 'drop' if gw['pend'] else None
            else:
                plan = ov_glog.flash_plan(gw['b'], now, len(gw['pend']), cfg['mode'], gw['last'])
                if plan == 'wait' and force:
                    plan = 'commit'
            if plan == 'commit':
                try:
                    self._glog_intent(gw, cfg)
                    self.glog_commit(gw['pend'], cfg)
                    ov_glog.flash_spent(gw['b'], len(gw['pend']))
                    gw['n'] += gw['pend'].count(b'\n')
                    gw['last'] = now
                    gw['offs'], gw['pend'], gw['poffs'] = gw['poffs'], b'', None
                except OSError as e:
                    self._glog_werr(e, now)
                    if len(gw['pend']) > ov_glog.RAM_SEG:  # a flash that keeps failing: RAM keeps the records, the flash copy loses them
                        gw['drop'] += gw['pend'].count(b'\n')
                        gw['offs'], gw['pend'], gw['poffs'] = gw['poffs'], b'', None
            elif plan == 'drop':
                k = gw['pend'].count(b'\n')
                if cfg['on'] == 1 and cfg['mode'] != 0 and not self.flash_ro():
                    gw['drop'] += k
                gw['offs'], gw['pend'], gw['poffs'] = gw['poffs'], b'', None
            sv = ov_glog.saver(gw['b']) if cfg['on'] == 1 and cfg['mode'] != 0 else None
            if sv != gw['saver']:
                if sv is not None:
                    self.glog_note(C('OWN-GLOG-SAVER'), [['why', sv], ['mb_hour', gw['b']['hb'] // (1024 * 1024)], ['dropped', gw['drop']]])
                gw['saver'] = sv
            trim = gw['trim_t'] is None or now - gw['trim_t'] >= ov_glog.TRIM_EVERY or now < gw['trim_t']
            if trim and not self.flash_ro():
                gw['trim_t'] = now
                try:
                    self.glog_flash_trim(cfg)
                except OSError as e:
                    self._glog_werr(e, now)
            if trim or gw['hb'] is None or now - gw['hb'] >= 1 or now < gw['hb'] or plan in ('commit', 'drop'):
                gw['hb'] = now
                self._glog_wstate(gw, cfg)
            return plan
        except Exception as e:  # noqa: BLE001 - the writer never dies of one bad step, but never silently (M-032)
            self.usb_internal('glog-writer', e)
            return None

    def cmd_glog_writer(self, dpid=None):
        """`glog-writer <daemon pid>`: the flash writer process. Steps every POLL s while the daemon lives and this process is the one named
        by <ram>/glog-writer.pid (a newer writer replaces a hung one); the last step commits what is pending."""
        dpid = int(dpid) if isinstance(dpid, str) and dpid.isdigit() else dpid if isinstance(dpid, int) else None
        me = os.getpid()
        try:
            with open(self.r(self.GLOG_WPID), 'w') as f:
                f.write('%d\n' % me)
        except OSError:
            pass
        self.glog_start('glog-writer')
        self.glog_wstart(self.ctx.clock())
        while True:
            alive = dpid is not None and os.path.exists('/proc/%d' % dpid)
            try:
                with open(self.r(self.GLOG_WPID), 'r') as f:
                    mine = f.read().strip() == str(me)
            except OSError:
                mine = False
            cfg = self.glog_cfg()
            end = not alive or not mine or cfg['on'] != 1 or cfg['mode'] == 0
            self.glog_wstep(self.ctx.clock(), force=end)
            if end:
                break
            self.ctx.sleep(ov_glog.POLL)
        return C('OWN-PLAN-NOOP')

    def glog_writer_alive(self):
        try:
            with open(self.r(self.GLOG_WPID), 'r') as f:
                pid = int(f.read().strip() or 0)
        except (OSError, ValueError):
            return False
        return self.worker_alive(pid, b'glog-writer')

    def glog_spawn(self, now):
        """The flash writer process (at most every 30 s). Under --root (tests) the command line goes to <root>/glog-spawned.json."""
        if getattr(self, '_glog_spawn_t', None) is not None and 0 <= now - self._glog_spawn_t < 30:
            return False
        self._glog_spawn_t = now
        argv = [sys.executable or 'python3', os.path.abspath(__file__), '--conf', self.conf, '--ram', self.ram, 'glog-writer', str(os.getpid())]
        try:
            if self.root:
                ov_exec.write_json(os.path.join(self.root, 'glog-spawned.json'), argv, sync=False)
            else:
                subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 close_fds=True, start_new_session=True)
            return True
        except OSError:
            return False

    def glog_tick(self, now=None):
        """The daemon, every loop: the settings handed to the flash writer, its codes said, the writer started / watched (a stale heartbeat
        = hung: VPN-OWN-535, a new writer replaces it). Never raises."""
        try:
            now = self.ctx.clock() if now is None else now
            cfg = self.glog_cfg()
            if cfg != getattr(self, '_glog_cfgw', None):
                ov_exec.write_json(self.r(self.GLOG_CMD), cfg, sync=False)
                self._glog_cfgw = cfg
            self.glog_notes_take()
            if cfg['on'] != 1 or cfg['mode'] == 0:
                return False
            ws = ov_exec.read_json(self.r(self.GLOG_WFILE))
            fresh = isinstance(ws, dict) and _numv(ws.get('hb')) and -5 <= now - ws['hb'] <= ov_glog.WRITER_STALE
            if not self.glog_writer_alive():
                return self.glog_spawn(now)
            if not fresh and isinstance(ws, dict) and ws.get('boot') == self.ctx.boot_id() and not getattr(self, '_glog_hung', False):
                self._glog_hung = True
                self.say(C('OWN-GLOG-WRITER-HUNG'), [['seconds', int(now - ws['hb']) if _numv(ws.get('hb')) else None],
                                                     ['pid', ws.get('pid')]])
                self._glog_spawn_t = None
                return self.glog_spawn(now)
            if fresh:
                self._glog_hung = False
            return True
        except Exception as e:  # noqa: BLE001
            self.usb_internal('glog', e)
            return False

    # ---- the stick copier (inside the usb-writer process: its link checks, holds, watchdog and fallback stay) ----
    def glog_usb_step(self, now):
        """The new complete lines of the RAM journal -> <host>/glog/ on the stick in use (one append + fsync), the offsets kept in RAM; a
        stick taken (again) starts a new segment; a write error = usb_fail (the stick is left as for any other write). Never raises."""
        cur = self._usb if isinstance(self._usb, dict) else {}
        if not self.glog_on() or cur.get('target') != 'usb' or not isinstance(cur.get('dir'), str) or not isinstance(cur.get('sub'), str):
            return False
        gu = getattr(self, '_gu', None)
        if gu is None:
            x = ov_exec.read_json(self.r(self.GLOG_UFILE))
            x = x if isinstance(x, dict) and x.get('boot') == self.ctx.boot_id() else {}
            gu = self._gu = {'boot': self.ctx.boot_id(), 'offs': x.get('offs') if isinstance(x.get('offs'), dict) else {}, 'seg': None,
                             'size': 0, 'take': None, 'n': int(x.get('n') or 0), 'lost': int(x.get('lost') or 0), 'trim_t': None,
                             'oldest': x.get('oldest')}
        try:
            data, offs, lost = self.glog_take(gu['offs'])
            if lost:
                gu['lost'] += lost
            trim = gu['trim_t'] is None or now - gu['trim_t'] >= ov_glog.TRIM_EVERY or now < gu['trim_t']
            if not data and not trim:
                if offs != gu['offs']:
                    gu['offs'] = offs
                return False
            cmd = ov_exec.read_json(self.r(self.GLOG_CMD))  # the daemon's values of the stick copy (the page may have changed them)
            if isinstance(cmd, dict):
                for k, name in self.GLOG_CMD_KEYS:
                    if k in cmd and k in ('udays', 'umb', 'on'):
                        self.settings[name] = cmd[k]
            mb = ov_glog.setting(self.settings.get('glog_usb_mb'), ov_glog.USB_MB)
            dfd, dev = self.usb_base(cur['dir'], cur['sub'] + '/' + ov_glog.DIR)
            try:
                if not data:
                    self._glog_usb_trim(dfd, dev, now, mb, [])
                    gu['trim_t'] = now
                    gu['offs'] = offs
                    ov_exec.write_json(self.r(self.GLOG_UFILE), {k: gu[k] for k in ('boot', 'offs', 'seg', 'size', 'n', 'lost', 'oldest')},
                                       sync=False)
                    return False
                names = [n for n in os.listdir(dfd) if ov_glog.seg_ok(n)] if gu['seg'] is None or gu['take'] != self._usb_take else None
                if names is not None or gu['size'] + len(data) > ov_glog.USB_SEG:
                    if names is None:
                        names = [n for n in os.listdir(dfd) if ov_glog.seg_ok(n)]
                    gu['seg'], gu['size'], gu['take'] = ov_glog.next_seg(names + ([gu['seg']] if gu['seg'] else [])), 0, self._usb_take
                    trim = True
                new = self.usb_lstat(gu['seg'], dfd) is None
                fd = self._usb_open(dfd, gu['seg'], dev, os.O_WRONLY | os.O_CREAT | os.O_APPEND)
                try:
                    os.write(fd, data)
                    os.fsync(fd)
                finally:
                    os.close(fd)
                if new:
                    os.fsync(dfd)
                if trim:
                    self._glog_usb_trim(dfd, dev, now, mb, [gu['seg']])
                    gu['trim_t'] = now
            finally:
                os.close(dfd)
            gu['size'] += len(data)
            gu['n'] += data.count(b'\n')
            gu['offs'] = offs
            ov_exec.write_json(self.r(self.GLOG_UFILE), {k: gu[k] for k in ('boot', 'offs', 'seg', 'size', 'n', 'lost', 'oldest')}, sync=False)
            self._usb_ok_t = now  # a written copy is the watchdog's test too
            return True
        except (OSError, ov_usb.Unsafe, ValueError, TypeError) as e:
            gu['seg'] = None  # the next stick (or this one again) gets a new segment
            self.usb_fail(e, 'write')
            return False

    def _glog_usb_ends(self, dfd, dev, name):
        fd = self._usb_open(dfd, name, dev, os.O_RDONLY)
        try:
            size = os.fstat(fd).st_size
            head = os.read(fd, ov_glog.MAX_BODY + 32)
            os.lseek(fd, max(0, size - ov_glog.TAIL), os.SEEK_SET)
            tail = os.read(fd, ov_glog.TAIL)
        finally:
            os.close(fd)
        return ov_glog.first_wall(head), ov_glog.last_wall(tail)

    def _glog_usb_trim(self, dfd, dev, now, mb, keep):
        """owner 30.11 ~18:00: the stick copy keeps glog_usb_days - whole segments whose last record is older go (from the oldest, never
        the active one, only with a synchronised clock), then the size cap glog_usb_mb; the oldest record kept for the status."""
        gu = self._gu
        days = ov_glog.setting(self.settings.get('glog_usb_days'), ov_glog.USB_DAYS)
        names = sorted(n for n in os.listdir(dfd) if ov_glog.seg_ok(n))
        if self.clock_synced():
            now_ms = self.glog_wall_ms()
            for n in names[:-1]:
                if n in keep:
                    break
                last = self._glog_usb_ends(dfd, dev, n)[1]
                if not ov_glog.age_old(last, now_ms, days * 86400000):
                    break
                self._usb_node(dfd, n, 'reg', dev)
                os.remove(n, dir_fd=dfd)
        names = sorted(n for n in os.listdir(dfd) if ov_glog.seg_ok(n))
        segs = []
        for n in names:
            st = self.usb_lstat(n, dfd)
            if st is not None and st['type'] == 'reg':
                segs.append([n, st['size']])
        for n in ov_glog.trim(segs + [[k, 0] for k in keep if k not in names], mb * 1024 * 1024):
            self._usb_node(dfd, n, 'reg', dev)
            os.remove(n, dir_fd=dfd)
        gu['oldest'] = None
        for n in sorted(n for n in os.listdir(dfd) if ov_glog.seg_ok(n)):
            gu['oldest'] = self._glog_usb_ends(dfd, dev, n)[0]
            if gu['oldest'] is not None:
                break

    def glog_usb_slices(self, total=1.0):
        """The stick writer's wait between its 1-second steps, cut in USB_POLL slices with a copy of the journal each."""
        for _ in range(max(1, int(round(total / ov_glog.USB_POLL)))):
            self.glog_usb_step(self.ctx.clock())
            self.ctx.sleep(ov_glog.USB_POLL)

    # ---- the reader ----
    def glog_dirs(self):
        """The copies of the journal on this router: RAM, the internal flash, every stick's <HomenSAI>/<host>/glog (read only)."""
        out = [self.ram, self.p(ov_glog.DIR)]
        try:
            with open(self.USB_MOUNTS, 'r') as f:
                text = f.read()
        except (OSError, UnicodeDecodeError):
            text = ''
        for c in ov_usb.mounts(text, self.USB_ROOTS):
            base = os.path.join(c['dir'], ov_usb.TOP)
            try:
                hosts = sorted(os.listdir(base))
            except OSError:
                continue
            for h in hosts:
                d = os.path.join(base, h, ov_glog.DIR)
                if os.path.isdir(d) and not os.path.islink(d):
                    out.append(d)
        return out

    def glog_pick(self, names, d, t=None, tail=2):
        """The segments the reader needs (a stick may hold a gigabyte; the router's Lua checks ~3500 records a second): without a time the
        last `tail`; with a time t (ms) the ones from two keyframes before t (the last snapshot before t is in them) up to the last one
        that begins at or before t - by the first record of each segment (the index)."""
        if t is None:
            return names[-tail:]
        firsts = []
        for n in names:
            try:
                with open(os.path.join(d, n), 'rb') as f:
                    r = ov_glog.parse(f.readline(ov_glog.MAX_BODY + 32))
            except OSError:
                r = None
            firsts.append(r['wall'] if r is not None and r['wall'] > 0 else None)
        lo = t - 2 * ov_glog.KEYFRAME * 1000
        end = max([i for i, w in enumerate(firsts) if w is not None and w <= t] or [-1])  # an unknown time (0) decides nothing
        start = max([i for i, w in enumerate(firsts) if w is not None and w <= lo] or [0])
        return names[start:end + 1] if end >= 0 else []

    def glog_read(self, dirs=None, t=None, tail=None):
        """Every copy of the journal (dirs: default glog_dirs) -> (merged records, {bad, torn, segments, dirs}); t / tail = only the segments
        glog_pick names (the router's reader), else all of them."""
        parts = []
        info = {'bad': 0, 'torn': 0, 'segments': 0, 'dirs': 0}
        for d in dirs if dirs is not None else self.glog_dirs():
            try:
                names = sorted(n for n in os.listdir(d) if ov_glog.seg_ok(n))
            except OSError:
                continue
            if t is not None or tail is not None:
                names = self.glog_pick(names, d, t, tail or 2)
            info['dirs'] += 1
            recs = []
            for n in names:
                try:
                    with open(os.path.join(d, n), 'rb') as f:
                        s = ov_glog.scan(f.read())
                except OSError:
                    continue
                recs += s['recs']
                info['bad'] += s['bad']
                info['torn'] += s['torn']
                info['segments'] += 1
            parts.append(recs)
        return ov_glog.merge(parts), info

    def cmd_glog_at(self, t=None, n=None):
        """`glog-at [<wall ms | YYYY-MM-DDTHH:MM:SS.mmmZ>]`: the state of every channel / tunnel / server at that time (the last snapshot
        before it + the events after it), merged from every copy; without a time: the last 20 records. JSON on stdout."""
        tt = None
        if t:
            try:
                tt = ov_glog._parse_t(str(t))
            except ValueError:
                print(json.dumps({'error': 'time'}))
                return C('OWN-PLAN-NOOP')
        recs, info = self.glog_read(None, tt, None if tt is not None else 2)
        out = dict(info, records=len(recs))
        if tt is not None:
            out['at'] = tt
            out.update(ov_glog.at(recs, tt))
        else:
            off = ov_glog.offsets(recs)
            k = int(n) if isinstance(n, str) and n.isdigit() else 20
            out['last'] = [[ov_glog.wall_of(r, off), r['t'], r['p'][:400]] for r in recs[-k:]]
        print(json.dumps(out, sort_keys=True, ensure_ascii=False))
        return C('OWN-PLAN-NOOP')

    def glog_view(self):
        """The status 'glog': on, the flash writer's state (mode, records, lost, dropped, saver, errors, fresh), the stick copier's."""
        cfg = self.glog_cfg()
        v = {'on': cfg['on'], 'flash_mode': cfg['mode'], 'flash_mb': cfg['mb'], 'usb_mb': cfg['umb'], 'flash_hours': cfg['hours'],
             'flash_hours_nostick': cfg['hours_ns'], 'usb_days': cfg['udays']}
        names = sorted(n for n in os.listdir(self.ram) if ov_glog.seg_ok(n)) if os.path.isdir(self.ram) else []
        v['ram'] = {'oldest': None}  # owner 30.11 ~18:00: the oldest record time of every medium (wall ms)
        for n in names:
            try:
                v['ram']['oldest'] = self._glog_ends(os.path.join(self.ram, n))[0]
            except OSError:
                continue
            if v['ram']['oldest'] is not None:
                break
        ws = ov_exec.read_json(self.r(self.GLOG_WFILE))
        if isinstance(ws, dict):
            now = self.ctx.clock()
            v['flash'] = {k: ws.get(k) for k in ('seg', 'n', 'lost', 'drop', 'saver', 'errs', 'oldest', 'keep_h')}
            v['flash']['fresh'] = bool(_numv(ws.get('hb')) and -5 <= now - ws['hb'] <= ov_glog.WRITER_STALE)
        us = ov_exec.read_json(self.r(self.GLOG_UFILE))
        if isinstance(us, dict):
            v['usb'] = {k: us.get(k) for k in ('seg', 'n', 'lost', 'oldest')}
        return v

    # a12-111 wear (owner 30.11 ~18:00): the FLASH WEAR INDICATOR (ov_wear): the UBI erase counters read at most once per hour (read only;
    # debugfs when present for the mean, else the sysfs maximum), the RAM cache <ram>/flash-wear.json (the page's status flash_wear), the
    # thresholds and the bad-PEB growth said once (<conf>/flash-wear-said.json), the daily record into the next keyframe of the state
    # journal. Lua twin: App:wear_*.
    WEAR_DEBUG = ov_wear.DEBUG
    WEAR_SYS = ov_wear.SYS

    def wear_read(self):
        """-> ov_wear.view of the counters now (read only, never raises for a missing file: src None = no UBI, e.g. an eMMC router)."""
        detail = None
        try:
            with open(self.WEAR_DEBUG, 'r') as f:
                detail = ov_wear.parse_detail(f.read(1 << 20))
        except (OSError, UnicodeDecodeError):
            detail = None
        sysv = {}
        for k in ov_wear.SYS_KEYS:
            try:
                with open(os.path.join(self.WEAR_SYS, k), 'r') as f:
                    v = ov_wear.num(f.read(64))
            except (OSError, UnicodeDecodeError):
                v = None
            if v is not None:
                sysv[k] = v
        return ov_wear.view(detail, sysv, self.settings.get('flash_rated_cycles'), int(self.ctx.clock()))

    def wear_date(self):
        """The UTC date of the daily record (only with a synchronised clock)."""
        if not self.clock_synced():
            return None
        w = self.ctx.wall()
        return time.strftime('%Y-%m-%d', time.gmtime(int(w))) if _numv(w) and w > 0 else None

    def wear_tick(self, now=None):
        """The daemon, every loop: at most once per EVERY s the counters -> the RAM cache (+ the daily record for the keyframe), the codes
        536 / 537 (a threshold, once) and 538 (more bad PEBs). Never raises."""
        try:
            now = self.ctx.clock() if now is None else now
            t = getattr(self, '_wear_t', None)
            if t is not None and 0 <= now - t < ov_wear.EVERY:
                return False
            self._wear_t = now
            x = ov_exec.read_json(self.r(ov_wear.FILE))
            days = x.get('days') if isinstance(x, dict) and isinstance(x.get('days'), list) else []
            v = self.wear_read()
            if v.get('src') is not None:
                days, rec = ov_wear.day_add(days, self.wear_date(), v.get('max_ec'), v.get('mean_ec'))
                if rec is not None:
                    self._wear_rec = rec
            v['days'] = days
            ov_exec.write_json(self.r(ov_wear.FILE), v, sync=False)
            raw = ov_exec.read_json(self.p(ov_wear.SAID))
            notes, said = ov_wear.notes(raw, v)
            if v.get('src') is not None and (not isinstance(raw, dict) or said != ov_wear.clean_said(raw)) and not self.flash_ro():
                ov_exec.write_json(self.p(ov_wear.SAID), said, sync=True)  # rare: the first reading, a threshold, a bad-PEB growth
            for key, fields in notes:
                self.say(C(key), fields)
            return True
        except (OSError, ValueError, TypeError) as e:
            self.usb_internal('wear', e)
            return False

    def wear_view(self):
        """The status flash_wear (the RAM cache; older than EVERY s or another rated value = read again, read only, no code said)."""
        try:
            x = ov_exec.read_json(self.r(ov_wear.FILE))
            now = self.ctx.clock()
            r = ov_wear.rated(self.settings.get('flash_rated_cycles'))
            if not isinstance(x, dict) or not _numv(x.get('ts')) or not 0 <= now - x['ts'] < ov_wear.EVERY or x.get('rated') != r:
                days = x.get('days') if isinstance(x, dict) and isinstance(x.get('days'), list) else []
                x = self.wear_read()
                x['days'] = days
                if not getattr(self, '_state_ro', False):  # a13-137: the state built by a read (mode off) writes nothing
                    try:
                        ov_exec.write_json(self.r(ov_wear.FILE), x, sync=False)
                    except OSError:
                        pass
            out = {k: x.get(k) for k in ov_wear.VIEW if x.get(k) is not None}
            out.update(ov_wear.day_delta(x.get('days')))
            return out
        except (OSError, ValueError, TypeError):
            return None

    # a12-111 wear (owner 30.11 ~18:00): the FLASH WEAR INDICATOR (ov_wear): the UBI erase counters read at most once per hour (read only;
    # debugfs when present for the mean, else the sysfs maximum), the RAM cache <ram>/flash-wear.json (the page's status flash_wear), the
    # thresholds and the bad-PEB growth said once (<conf>/flash-wear-said.json), the daily record into the next keyframe of the state
    # journal. Lua twin: App:wear_*.
    WEAR_DEBUG = ov_wear.DEBUG
    WEAR_SYS = ov_wear.SYS

    def wear_read(self):
        """-> ov_wear.view of the counters now (read only, never raises for a missing file: src None = no UBI, e.g. an eMMC router)."""
        detail = None
        try:
            with open(self.WEAR_DEBUG, 'r') as f:
                detail = ov_wear.parse_detail(f.read(1 << 20))
        except (OSError, UnicodeDecodeError):
            detail = None
        sysv = {}
        for k in ov_wear.SYS_KEYS:
            try:
                with open(os.path.join(self.WEAR_SYS, k), 'r') as f:
                    v = ov_wear.num(f.read(64))
            except (OSError, UnicodeDecodeError):
                v = None
            if v is not None:
                sysv[k] = v
        return ov_wear.view(detail, sysv, self.settings.get('flash_rated_cycles'), int(self.ctx.clock()))

    def wear_date(self):
        """The UTC date of the daily record (only with a synchronised clock)."""
        if not self.clock_synced():
            return None
        w = self.ctx.wall()
        return time.strftime('%Y-%m-%d', time.gmtime(int(w))) if _numv(w) and w > 0 else None

    def wear_tick(self, now=None):
        """The daemon, every loop: at most once per EVERY s the counters -> the RAM cache (+ the daily record for the keyframe), the codes
        536 / 537 (a threshold, once) and 538 (more bad PEBs). Never raises."""
        try:
            now = self.ctx.clock() if now is None else now
            t = getattr(self, '_wear_t', None)
            if t is not None and 0 <= now - t < ov_wear.EVERY:
                return False
            self._wear_t = now
            x = ov_exec.read_json(self.r(ov_wear.FILE))
            days = x.get('days') if isinstance(x, dict) and isinstance(x.get('days'), list) else []
            v = self.wear_read()
            if v.get('src') is not None:
                days, rec = ov_wear.day_add(days, self.wear_date(), v.get('max_ec'), v.get('mean_ec'))
                if rec is not None:
                    self._wear_rec = rec
            v['days'] = days
            ov_exec.write_json(self.r(ov_wear.FILE), v, sync=False)
            raw = ov_exec.read_json(self.p(ov_wear.SAID))
            notes, said = ov_wear.notes(raw, v)
            if v.get('src') is not None and (not isinstance(raw, dict) or said != ov_wear.clean_said(raw)) and not self.flash_ro():
                ov_exec.write_json(self.p(ov_wear.SAID), said, sync=True)  # rare: the first reading, a threshold, a bad-PEB growth
            for key, fields in notes:
                self.say(C(key), fields)
            return True
        except (OSError, ValueError, TypeError) as e:
            self.usb_internal('wear', e)
            return False

    def wear_view(self):
        """The status flash_wear (the RAM cache; older than EVERY s or another rated value = read again, read only, no code said)."""
        try:
            x = ov_exec.read_json(self.r(ov_wear.FILE))
            now = self.ctx.clock()
            r = ov_wear.rated(self.settings.get('flash_rated_cycles'))
            if not isinstance(x, dict) or not _numv(x.get('ts')) or not 0 <= now - x['ts'] < ov_wear.EVERY or x.get('rated') != r:
                days = x.get('days') if isinstance(x, dict) and isinstance(x.get('days'), list) else []
                x = self.wear_read()
                x['days'] = days
                if not getattr(self, '_state_ro', False):  # a13-137: the state built by a read (mode off) writes nothing
                    try:
                        ov_exec.write_json(self.r(ov_wear.FILE), x, sync=False)
                    except OSError:
                        pass
            out = {k: x.get(k) for k in ov_wear.VIEW if x.get(k) is not None}
            out.update(ov_wear.day_delta(x.get('days')))
            return out
        except (OSError, ValueError, TypeError):
            return None

    # ---- the daemon side (RAM only) ----
    def usb_writer_alive(self):
        try:
            with open(self.r(self.USB_WPID), 'r') as f:
                pid = int(f.read().strip() or 0)
        except (OSError, ValueError):
            return False
        return self.worker_alive(pid, b'usb-writer')

    def usb_spawn(self, now):
        """The writer process (at most every 30 s). Under --root (tests) the command line goes to <root>/usb-spawned.json."""
        if self._usb_spawn_t is not None and 0 <= now - self._usb_spawn_t < 30:
            return False
        self._usb_spawn_t = now
        argv = [sys.executable or 'python3', os.path.abspath(__file__), '--conf', self.conf, '--ram', self.ram, 'usb-writer', str(os.getpid())]
        try:
            if self.root:
                ov_exec.write_json(os.path.join(self.root, 'usb-spawned.json'), argv, sync=False)
            else:
                subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 close_fds=True, start_new_session=True)
            return True
        except OSError:
            return False

    def usb_notes_take(self):
        """The writer's codes -> said by the daemon (only codes of the USB set)."""
        d = self.r(self.USB_NOTES)
        for n in sorted(os.listdir(d) if os.path.isdir(d) else []):
            if not ov_usb.batch_ok(n):
                continue
            x = ov_exec.read_json(os.path.join(d, n))
            try:
                os.remove(os.path.join(d, n))
            except OSError:
                pass
            if isinstance(x, list) and len(x) == 2 and x[0] in ov_usb.NOTE_CODES and isinstance(x[1], (list, dict)):
                self.say(x[0], [f for f in (x[1] if isinstance(x[1], list) else []) if isinstance(f, list) and len(f) == 2])

    def usb_ws_fresh(self, ws, now):
        """The writer's state has a fresh heartbeat (WRITER_STALE; PREP_STALE while it formats)."""
        if not isinstance(ws, dict) or not _numv(ws.get('hb')):
            return False
        lim = ov_usb.PREP_STALE if ws.get('why') in ('preparing', 'checking') else ov_usb.WRITER_STALE  # 30.11 (a12-110): + the check
        return -5 <= now - ws['hb'] <= lim

    def usb_prepare_ask(self, name, word, size=None, disk=None):
        """a12-108: the page's «Подготовить флешку» -> the request for the writer (RAM); refused at once without the typed word, with the
        stick switched off (the writer runs only then) or a name that is no USB disk. The writer checks everything again. Critic 108 H-2:
        the request binds the disk the owner saw (size MB + identity from the page's list) and is refused at once (why=writer, never
        462) when the writer process does not run with a fresh heartbeat - a request is never left for a writer that starts later."""
        if word not in ov_usb.WORDS:
            return self.say(C('OWN-USB-PREPARE-REFUSED'), [['why', 'word'], ['dev', name if isinstance(name, str) else None]])
        if not isinstance(name, str) or re.match(r'sd[a-z]+\Z', name) is None:
            return self.say(C('OWN-USB-PREPARE-REFUSED'), [['why', 'dev'], ['dev', None]])
        if ov_usb.setting(self.settings.get('usb_logs')) == 0:
            return self.say(C('OWN-USB-PREPARE-REFUSED'), [['why', 'off'], ['dev', name]])
        if not (isinstance(size, int) and not isinstance(size, bool) and size > 0) or not isinstance(disk, str) or len(disk) > 80:
            return self.say(C('OWN-USB-PREPARE-REFUSED'), [['why', 'disk'], ['dev', name]])
        if not self.usb_writer_alive() or not self.usb_ws_fresh(ov_exec.read_json(self.r(self.USB_FILE)), self.ctx.clock()):
            return self.say(C('OWN-USB-PREPARE-REFUSED'), [['why', 'writer'], ['dev', name]])
        ov_exec.write_json(self.r(self.USB_PREP), {'name': name, 'word': word, 't': self.ctx.clock(), 'size': size, 'disk': disk}, sync=False)
        return self.say(C('OWN-USB-PREPARE-STARTED'), [['dev', name]])

    def usb_hist(self, rec, wall):
        if self._usb is not None and self._usb.get('target') == 'usb':
            try:
                ov_usb.buf_add(self._usb_hist, ov_usb.hist_line(rec, wall))
            except (ValueError, TypeError):
                pass

    def usb_klog(self, lines):
        """New kernel lines (the watchdog's /dev/kmsg reader): the USB stick findings (ov_usb.kmsg_kind) go to the writer in a batch."""
        if ov_usb.setting(self.settings.get('usb_logs')) == 0:
            return  # the owner switched the stick off: no stick findings either
        for line in lines or []:
            k = ov_usb.kmsg_kind(line)
            if k is None and ov_usb.kmsg_gone(line):
                k = 'gone'  # a12-109: a USB device left - the writer looks at once
            if k is not None and k not in self._usb_kinds:
                self._usb_kinds.append(k)
            if k in ov_usb.KMSG_CODE and ov_usb.kmsg_dev(line) is not None:  # 30.11 (a12-110): tied to the partition the line names
                self._usb_kdev[k] = '/dev/' + ov_usb.kmsg_dev(line)

    def _usb_spool(self, batch):
        """One batch into the RAM spool (bounded by SPOOL_MAX: over it the batch is dropped and counted). -> True when spooled."""
        sp = self.r(self.USB_SPOOL)
        os.makedirs(sp, exist_ok=True)
        total = 0
        for n in os.listdir(sp):
            try:
                total += os.path.getsize(os.path.join(sp, n))
            except OSError:
                pass
        if total > ov_usb.SPOOL_MAX:
            self._usb_buf['lost'] += max(1, batch.get('ev', '').count('\n') + batch.get('hist', '').count('\n'))  # M-029
            return False
        self._usb_bseq += 1
        ov_exec.write_json(os.path.join(sp, ov_usb.batch_name(self.ctx.clock(), self._usb_bseq)), batch, sync=False)
        return True

    def usb_flush(self, now, force=False):
        """The daemon's batch (the event lines, the history records, the changed copies) into the RAM spool for the writer - never the
        stick itself. -> True when spooled."""
        if self._usb is None or self._usb.get('target') != 'usb':
            return False
        n = self._usb_buf['n'] + self._usb_hist['n'] + sum(len(v) for v in self._usb_pend.values()) + sum(len(x) for x in self._usb_stl)
        if not ov_usb.flush_due(n, self._usb_last, now, force):
            return False
        self._usb_last = now
        batch = {'ev': ''.join(self._usb_buf['lines']), 'hist': ''.join(self._usb_hist['lines']),
                 'copies': {k: v for k, v in self._usb_pend.items()}, 'state': ''.join(self._usb_stl)}
        self._usb_stl = []
        try:
            ok = self._usb_spool(batch)
        except (OSError, ValueError, TypeError):  # matrix M-029: a full tmpfs - the lines are counted as lost, never silently
            ok = False
            self._usb_buf['lost'] += max(1, len(self._usb_buf['lines']) + len(self._usb_hist['lines']))
        if ok:
            self._usb_copied.update(self._usb_pend)
        self._usb_buf['lines'], self._usb_buf['n'] = [], 0
        self._usb_hist['lines'], self._usb_hist['n'] = [], 0
        self._usb_pend = {}
        return ok

    def usb_mirror(self, now):
        """The copies: trans-log.json (flash) and transitions.json (RAM) every COPY_EVERY s when changed, ctl.json hourly (diag-ctl.json)."""
        if self._usb_copy_t is None or now - self._usb_copy_t >= ov_usb.COPY_EVERY or now < self._usb_copy_t:
            self._usb_copy_t = now
            for src, name in ((self.p(ov_tlog.FILE), 'trans-log.json'), (self.r(self.TRANS_FILE), 'transitions.json')):
                raw = self._read_flash(src)  # critic 108 M-1: the RAM shadow first (a RAM path has none)
                if raw is None:
                    continue
                data = raw.decode('utf-8', 'replace')
                if data and self._usb_copied.get(name) != data:
                    self._usb_pend[name] = data
            self.usb_conf_mirror()  # a12-108 (d): the cleaned settings copies, the same cadence
        if self._usb_diag_t is None or now - self._usb_diag_t >= ov_usb.DIAG_EVERY or now < self._usb_diag_t:
            self._usb_diag_t = now
            try:
                with open(self.r('ctl.json'), 'rb') as f:
                    self._usb_pend['diag-ctl.json'] = f.read().decode('utf-8', 'replace')
            except OSError:
                pass

    def usb_tick(self, now=None):
        """The daemon, every loop (RAM only, never the stick): the writer's codes said, the setting handed over, the writer started /
        watched (a stale heartbeat = a hung stick: fall back, VPN-OWN-405 where=hung), the kernel findings and the batches spooled."""
        try:
            now = self.ctx.clock() if now is None else now
            sett = ov_usb.setting(self.settings.get('usb_logs'))
            warn = ov_usb.warn_setting(self.settings.get('usb_warn_new'))
            if self._usb_sett != sett or self._usb_warn != warn:  # 30.11 (a12-110): + the warning about a new stick
                ov_exec.write_json(self.r(self.USB_CMD), {'setting': sett, 'warn': warn}, sync=False)
                self._usb_sett, self._usb_warn = sett, warn
            ws = ov_exec.read_json(self.r(self.USB_FILE))
            fresh = self.usb_ws_fresh(ws, now)  # a12-108: formatting takes minutes
            if sett == 0:
                self._usb = {'target': 'internal', 'why': 'off'}
            else:
                if not self.usb_writer_alive():
                    self.usb_spawn(now)
                if fresh:
                    self._usb, self._usb_hung = ws, False
                    if ws.get('take') != self._usb_dtake:  # matrix M-014: a stick taken (again) gets every copy at once
                        self._usb_dtake = ws.get('take')
                        self._usb_copied, self._usb_copy_t, self._usb_diag_t = {}, None, None
                else:
                    if isinstance(self._usb, dict) and self._usb.get('target') == 'usb' and not self._usb_hung:
                        self._usb_hung = True
                        self.say(C('OWN-USB-SLOW'), [['seconds', None], ['where', 'hung']])
                    self._usb = {'target': 'ram' if sett == 2 else 'internal', 'why': 'hung' if self._usb_hung else 'starting'}
            self.usb_notes_take()  # after the state: a «stick used» line is the first line of its own mirror
            if self._usb_kinds:
                kinds, self._usb_kinds = self._usb_kinds, []
                kdev, self._usb_kdev = self._usb_kdev, {}
                self._usb_spool({'kinds': kinds, 'kdev': kdev} if kdev else {'kinds': kinds})
            if self._usb.get('target') == 'usb':
                self.usb_mirror(now)
                self.usb_flush(now)
            else:
                self._usb_buf['lines'], self._usb_buf['n'] = [], 0
                self._usb_hist['lines'], self._usb_hist['n'] = [], 0
                self._usb_pend, self._usb_stl = {}, []
            self.usb_absent(now, sett)
            ov_stick.answers(self)  # a12-111: the owner's Telegram answers about a waiting stick
            self.usb_dsave()
        except Exception as e:  # noqa: BLE001 - the stick never breaks the daemon (critic L-4), but never silently (M-032)
            self.usb_internal('daemon', e)
            try:
                self.usb_dsave()
            except (OSError, ValueError, TypeError):
                pass

    def usb_absent(self, now, sett):
        """Matrix M-001: the stick is chosen (auto / stick only) but no stick works for ABSENT_REMIND s -> one reminder a day
        (VPN-OWN-409: the journal, the page, Telegram)."""
        if sett == 0 or self._usb.get('target') == 'usb':
            self._usb_absent = None
            return
        if self._usb_absent is None or now < self._usb_absent:
            self._usb_absent = now
        if now - self._usb_absent >= ov_usb.ABSENT_REMIND and (self._usb_remind is None or now - self._usb_remind >= ov_usb.REMIND_GAP
                                                               or now < self._usb_remind):
            self._usb_remind = now
            self.say(C('OWN-USB-ABSENT-LONG'), [['hours', int((now - self._usb_absent) // 3600)], ['why', self._usb.get('why')],
                                               ['code', self._usb.get('code')]])

    def usb_dsave(self):
        """The daemon's counters for the status (<ram>/usb-d.json, written only when they change)."""
        d = {'lost': self._usb_buf['lost'] + self._usb_hist['lost'], 'errs': self._usb_errs}
        if d != self._usb_dfile:
            ov_exec.write_json(self.r(self.USB_DFILE), d, sync=False)
            self._usb_dfile = d

    # a12-108 (owner 29.11 13:48 «все данные должны браться из одного ядра данных, чтобы не было различий»): the daemon publishes ONE
    # versioned snapshot every loop (<ram>/core.json, atomic, seq + time + boot); the status RPC returns it verbatim ('core') and takes
    # its shared values from it; the stick's 1-second state file holds exactly the same lines. (<ram>/state.json is the applied plan
    # state since stage F1 - hence another name.) Lua twin: App:core_*.
    def _proc_first(self, path, key=None):
        try:
            with open(path, 'r') as f:
                text = f.read(4096)
        except OSError:
            return None
        if key is None:
            p = text.split()
            return p[0] if p else None
        m = re.search(r'^' + re.escape(key) + r':\s+([0-9]+)', text, re.M)
        return int(m.group(1)) if m else None

    def core_build(self, now):
        model = self.model() or {}
        ctl = ov_exec.read_json(self.r('ctl.json'))
        ctl = ctl if isinstance(ctl, dict) else {}
        tun = {t['id']: t for t in model.get('tunnels') or [] if isinstance(t, dict) and isinstance(t.get('id'), str)}
        chans = [{'id': c.get('id'), 'role': c.get('role'), 'carrier': c.get('active'), 'server': (tun.get(c.get('active')) or {}).get('active')}
                 for c in model.get('channels') or [] if isinstance(c, dict)]
        tunnels = [{'id': k, 'server': tun[k].get('active'), 'dev': tun[k].get('dev')} for k in sorted(tun)]
        br = ctl.get('bridge')
        g = ov_exec.read_json(self.r('guard.json'))
        w = self.ctx.wall()
        core = {'v': ov_usb.CORE_VERSION, 'seq': self._core_seq, 't': int(w) if _numv(w) and w > 0 else 0,
                'synced': self.clock_synced() is True, 'boot': self.ctx.boot_id(), 'up': math.floor(now * 10 + 0.5) / 10,
                'mode': self.mode(), 'wan': ctl.get('wan'), 'bridge': br.get('from') if isinstance(br, dict) else None,
                'channels': chans, 'tunnels': tunnels, 'guard': g if isinstance(g, dict) else None,
                'trans': sorted(((self._trans or {}).get('open') or {}).keys()), 'last': self._last_code,
                'logs': ov_usb.view(self._usb if isinstance(self._usb, dict) else None, self.settings.get('usb_logs')),
                'load': self._proc_first('/proc/loadavg'), 'mem': self._proc_first('/proc/meminfo', 'MemAvailable')}
        # a12-108 tg (owner 29.11 22:00): the boot timeline of this boot (ov_boottl) and the probe quality of every tunnel (the controller's
        # own probes: the EWMA RTT in whole ms, the share of failed probes in its window in %) - Telegram's report reads them here
        if isinstance(self._bt, dict):
            core['bt'] = self._bt
        q = {}
        stats = ctl.get('stats') if isinstance(ctl.get('stats'), dict) else {}
        for tid in sorted(k for k in stats if isinstance(k, str)):
            x = stats[tid]
            if not isinstance(x, dict):
                continue
            y = {}
            if _numv(x.get('rtt')) and x['rtt'] >= 0:
                y['rtt'] = int(math.floor(x['rtt'] + 0.5))
            ring = x.get('ring')
            if isinstance(ring, str) and ring:
                y['loss'] = ring.count('0') * 100 // len(ring)
            q[tid] = y
        core['q'] = q
        if self._nl is not None:  # a12-111 stick week: this tick's answer of every channel and the open loss episodes
            core['net'] = ov_netlog.view(self._nl, self._nl_obs)
        return core

    def core_publish(self, now=None):
        """Every daemon loop: the snapshot -> <ram>/core.json (atomic); with the stick in use the same line goes to the stick. Never raises."""
        try:
            now = self.ctx.clock() if now is None else now
            self._core_seq += 1
            core = self.core_build(now)
            ov_exec.write_json(self.r(ov_usb.CORE), core, sync=False)
            self.glog_state(core, now)  # a12-111 glog: the snapshot of every server when it changed (never raises)
            self.nl_loop(now)  # a12-111 stick week: the loss recorder's loop part (no observation, Telegram fold, syslog, files)
            if isinstance(self._usb, dict) and self._usb.get('target') == 'usb' and ov_usb.rec_setting(self.settings.get('usb_state')) == 1:
                self._usb_stl = (self._usb_stl + [ov_usb.core_line(core)])[-900:]  # at most 15 min while the writer catches up
            return core
        except Exception as e:  # noqa: BLE001 - the snapshot never breaks the daemon (counted, M-032)
            self.usb_internal('core', e)
            return None

    def core_view(self):
        """The published snapshot as it is (None = none yet)."""
        x = ov_exec.read_json(self.r(ov_usb.CORE))
        return x if isinstance(x, dict) and x.get('v') == ov_usb.CORE_VERSION else None

    # a12-108 tg (owner 29.11 22:00 «Почему тут нет данных по времени включения инета?»): the boot timeline of this boot and the last sign of
    # life on flash (ov_boottl: <ram>/boottl.json published in core.json 'bt', <conf>/alive.json). Lua twin: App:bt_* / App:alive_stamp.
    def bt_start(self):
        """The daemon starts: the timeline of this boot - a daemon restart in the same boot keeps its first daemon's one; a new boot reads
        the last alive stamp of the previous boot from flash. Never raises."""
        try:
            boot = self.ctx.boot_id()
            bt = ov_boottl.clean(ov_exec.read_json(self.r(ov_boottl.FILE)), boot)
            fresh = bt is None
            if bt is None:
                bt = ov_boottl.new(boot, self.ctx.clock(), ov_exec.read_json(self.p(ov_boottl.ALIVE_FILE)))
                ov_exec.write_json(self.r(ov_boottl.FILE), bt, sync=False)
            self._bt = bt
            if getattr(self, '_daemon', False):  # a12-111 stick week: the facts of the previous boot / a syslog excerpt of a restart
                if fresh:
                    self.nl_boot(bt)
                else:
                    self.nl_sys_add('restart', None)
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            self._bt = None
        return self._bt

    # a12-111 stick week (owner 01.12 ~16:05 / ~16:15): the INTERNET-LOSS RECORDER (ov_netlog; it only observes, never decides). Lua twin:
    # App:nl_*. <ram>/netloss.json (the Telegram text of the product reads it), <conf>/netloss-hist.json (flash, <= 12 writes an hour).
    NL_WRITE_EVERY = 10  # s: the RAM state is written at least this often while nothing happened (the trackers move every tick)
    NL_RUN = '/etc/homensai-vpn/service-run.json'  # the product's clean-stop marker (its init script's stop_service writes 'stopped')
    NL_PSTORE = '/sys/fs/pstore'
    NL_WDT = '/sys/class/watchdog/watchdog0/bootstatus'
    NL_PSTORE_LINES = 20
    # lesson 14 (test_ov_l NoDmesgWriters): logread reads logd's RAM ring through ubus and never writes to the kernel log; the ONLY use
    # in the module - at most SYS_HOUR excerpts an hour, at a loss / its end / a restart / a boot (owner 01.12: the stick-week analysis)
    NL_LOGREAD = ('logread', '-l', str(ov_netlog.SYS_READ))

    def nl_load(self):
        """The recorder's state: the RAM copy (a daemon restart goes on with its open episodes) or a new one whose ids go on after the
        flash history (a new boot never tells the episodes of a previous boot again)."""
        if self._nl is not None:
            return self._nl
        try:
            x = ov_exec.read_json(self.r(ov_netlog.FILE))
            self._nl_hist = ov_netlog.hist_clean(ov_exec.read_json(self.p(ov_netlog.HIST_FILE)))
            self._nl = ov_netlog.clean(x)
            # a new daemon (a restart in the same boot): the last answers of its predecessor are no evidence of a loss during the restart
            # (the tunnels kept running) - nothing opens until a channel answered again (like ov_trans' taint); an open episode goes on.
            # rc3: the predecessor's last tick ('t') is kept: the first observation of this daemon ('fresh') counts the pause as not observed
            self._nl['trk'] = {k: {'ok': None, 't': v.get('t')} for k, v in self._nl['trk'].items()}
            self._nl_fresh = True
            if not isinstance(x, dict):
                ids = [r[4] for r in self._nl_hist['e']]
                self._nl['seq'] = max(ids) if ids else 0
                self._nl['told'] = self._nl['seq']
        except (OSError, ValueError, TypeError, KeyError):
            self._nl, self._nl_hist = ov_netlog.new(), ov_netlog.hist_clean(None)
        return self._nl

    NL_SYS_PEND = 3  # syslog excerpts waiting for the end of the loop (each within the hourly budget)

    def nl_sys_add(self, why, eid):
        self._nl_sys = ((self._nl_sys or []) + [[why, eid]])[-self.NL_SYS_PEND:]

    def nl_cfg(self):
        return {'min_s': ov_netlog.min_s(self.settings.get('net_min_s'))}

    def nl_wall(self, synced):
        w = self.ctx.wall()
        return w if synced and isinstance(w, (int, float)) and not isinstance(w, bool) and w > 0 else 0

    def nl_observe(self, model, probes, st, wan, now, synced):
        """The tick (after the probes and the WAN verdict, before decide): every channel's carrier answered or not -> the episodes."""
        try:
            s = self.nl_load()
            view = self.trans_view(model, probes, st)
            roles = {c['id']: c.get('role') for c in model.get('channels', []) if isinstance(c, dict) and isinstance(c.get('id'), str)}
            chans = {}
            for ch, v in (view.get('channels') or {}).items():
                t = (view.get('tunnels') or {}).get(v.get('carrier')) or {}
                chans[ch] = {'role': roles.get(ch), 'carrier': v.get('carrier'), 'server': t.get('server'), 'proto': t.get('proto'),
                             'ok': v.get('ok') is True}
            smp = self._nl_smp if isinstance(self._nl_smp, dict) else {}
            ld = self._proc_first('/proc/loadavg')
            try:
                load = int(math.floor(float(ld) * 100 + 0.5)) if ld is not None else None
            except ValueError:
                load = None
            obs = {'mode': 'on', 'chans': chans, 'wan': wan, 'bridge': view.get('bridge'), 'route': smp.get('route'),
                   'link': smp.get('carrier'), 'ct': smp.get('ct'), 'mem': self._proc_first('/proc/meminfo', 'MemAvailable'),
                   'load': load, 'last': self._last_code, 'boot': self.ctx.boot_id()}
            if getattr(self, '_nl_fresh', False):
                obs['fresh'] = True  # rc3: the first observation of this daemon (ov_netlog.step: the pause since the predecessor)
            self._nl_fresh = False
            self._nl_obs, self._nl_seen = obs, True
            self.nl_events(ov_netlog.step(s, now, self.nl_wall(synced), obs, self.nl_cfg()), obs, now, synced)
        except Exception as e:  # noqa: BLE001 - the recorder never breaks the tick (said in the journal)
            self._event('netlog-observe %s' % type(e).__name__)

    def nl_events(self, ev, obs, now, synced):
        s = self._nl
        for e in ev:
            if e[0] == 'lost':
                self.say(C('OWN-NET-LOST'), ov_netlog.lost_fields(e[1], obs, now))
                self.nl_sys_add('lost', e[1]['id'])
            elif e[0] == 'blip':
                self.say(C('OWN-NET-BLIP'), ov_netlog.blip_fields(e[1]))
                self.nl_hist(e[1], 'blip', synced)
            elif e[0] == 'back':
                ep = e[1]
                r = ov_netlog.tell(s, now, self.alert_limit())
                one = r is not None and r[0] == r[1] == ep['id']
                self.say(C('OWN-NET-BACK'), ov_netlog.back_fields(ep, ep['id'] if one else None))
                if r is not None and not one:
                    self.say(C('OWN-NET-FOLDED'), [['first', r[0]], ['last', r[1]], ['n', r[2]]])
                self.nl_hist(ep, 'loss', synced)
                self.nl_sys_add('back', ep['id'])
            elif e[0] == 'day':
                for ch in sorted(e[2]):
                    self.say(C('OWN-NET-DAY'), ov_netlog.day_fields(e[1], ch, e[2][ch]))
        if ev:
            self._nl_dirty = True

    def nl_hist(self, ep, kind, synced):
        self._nl_hist = ov_netlog.hist_add(self._nl_hist, ep, kind, self.nl_wall(synced))
        self._nl_hpend = True

    def nl_loop(self, now):
        """Every daemon loop (core_publish): a loop without a tick while the mode is not «on» closes the open episodes (the LAN went to
        GL / the mode is off); the episodes the hourly budget held are told as one notice; the pending syslog excerpt; the files."""
        if not getattr(self, '_daemon', False):
            return
        try:
            s = self.nl_load()
            synced = self.clock_synced() is True
            m = self.mode()
            if not self._nl_seen and m != 'on':
                obs = {'mode': m}
                self.nl_events(ov_netlog.step(s, now, self.nl_wall(synced), obs, self.nl_cfg()), obs, now, synced)
                self._nl_obs = None
            fresh = self._nl_seen  # rc4 review MED-3: this loop saw a tick's observation (the DNS watchdog's «healthy» is fresh)
            self._nl_seen = False
            if any(e['id'] > s['told'] and e.get('role') == 'pair' for e in s['items']):
                r = ov_netlog.tell(s, now, self.alert_limit())
                if r is not None:
                    self.say(C('OWN-NET-FOLDED'), [['first', r[0]], ['last', r[1]], ['n', r[2]]])
                    self._nl_dirty = True
            if m == 'on':
                self.nl_dns(s, now)  # a12-111 stick week 2: the DNS probe through the tunnel (its own short process)
                self.dnswd_loop(s, now, fresh)  # a12-111 rc4: the DNS watchdog (its own short process; never raises)
            pend, self._nl_sys = (self._nl_sys or [])[:self.NL_SYS_PEND], None
            for why, eid in pend:  # review: a boot excerpt and the loss across it in one loop - both taken, never one over the other
                if ov_netlog.syslog_take(s, now):
                    self.nl_syslog(why, eid)
                    self._nl_dirty = True
            if self._nl_hpend and ov_netlog.hist_due(s, now):
                self._nl_hpend = False
                s['hw'].append(now)
                ov_exec.write_json(self.p(ov_netlog.HIST_FILE), self._nl_hist)
                self._nl_dirty = True
            if self._nl_dirty or self._nl_w is None or not 0 <= now - self._nl_w < self.NL_WRITE_EVERY:
                ov_exec.write_json(self.r(ov_netlog.FILE), s, sync=False)
                self._nl_dirty, self._nl_w = False, now
        except Exception as e:  # noqa: BLE001 - the recorder never breaks the daemon
            self._event('netlog-loop %s' % type(e).__name__)

    NL_DNS_FILE = 'dnsprobe.out'  # <ram>: the last DNS probe's nslookup output + «rc=N»

    def nl_dns(self, s, now):
        """a12-111 stick week 2: every DNS_EVERY s (DNS_FAST while failing) - the result of the previous probe judged (VPN-OWN-687 after
        DNS_FAILS failures in a row, VPN-OWN-688 at the first answer after), then the next probe started in the background (`timeout`
        + nslookup of a random name at 127.0.0.1, the output in <ram>/dnsprobe.out); the daemon never waits for it."""
        if not ov_netlog.dns_due(s, now):
            return
        path = self.r(self.NL_DNS_FILE)
        try:
            with open(path, 'r', errors='replace') as f:
                text = f.read(4096)
            os.remove(path)
        except OSError:
            text = None
        ok, why = ov_netlog.dns_parse(text)
        ev = ov_netlog.dns_step(s, now, ok, why)
        if ev is not None:
            self.say(C('OWN-NET-DNS') if ev[0] == 'fail' else C('OWN-NET-DNS-BACK'), ev[1])
        name = ov_netlog.dns_name(now, os.getpid())
        cmd = ('(timeout %d nslookup %s 127.0.0.1 >"%s.tmp" 2>&1; echo rc=$? >>"%s.tmp"; mv -f "%s.tmp" "%s") >/dev/null 2>&1 &'
               % (ov_netlog.DNS_WAIT, name, path, path, path, path))
        self.ctx.run(['sh', '-c', cmd], timeout=5)

    def dnswd_healthy(self, s):
        """a12-111 rc4: the module is otherwise healthy (a restart of a resolver may help): the last tick saw the mode on, the WAN not
        down, a channel's carrier answering, and no internet-loss episode is open (never during a walk / an outage)."""
        obs = self._nl_obs
        if not isinstance(obs, dict) or obs.get('mode') != 'on' or obs.get('wan') is False or s.get('open'):
            return False
        return any(isinstance(c, dict) and c.get('ok') is True for c in (obs.get('chans') or {}).values())

    def dnswd_loop(self, s, now, fresh=True):
        """a12-111 rc4 «DNS-сторож» (setting dns_watch, on by default): every ov_dnswd.EVERY s the previous probe round is judged
        (ov_dnswd.step), a dead resolver restarted (VPN-OWN-694: /etc/init.d/dnsmasq restart; the module's own instance: stopped, the
        tick's dns_ensure starts it again), then the next round started in the background. Never raises."""
        try:
            if self.settings.get('dns_watch', ov_dnswd.SETTINGS['dns_watch']) != 1:
                return None
            if self._dw is None:
                self._dw = ov_dnswd.clean(ov_exec.read_json(self.r(ov_dnswd.FILE)))
            dw = self._dw
            if not ov_dnswd.due(dw, now):
                return None
            path = self.r(ov_dnswd.OUT)
            try:
                with open(path, 'r', errors='replace') as f:
                    text = f.read(65536)
                os.remove(path)
            except OSError:
                text = None
            p = ov_dnswd.parse(text)
            if p['done']:
                dw['ports'] = p['ports']
            # rc4b (critic A LOW-4): a return to GL reserved / running or the mode left «on» since the tick = not healthy (no restart
            # racing the hand-over; the counters start again)
            healthy = fresh is True and self.dnswd_healthy(s) and self.mode() == 'on' and self.restore_pending() is None
            r = ov_dnswd.step(dw, now, p['res'] if p['done'] else {}, healthy)
            for key, fields in r['ev']:
                self.say(C(key), fields)
            if r['restart']:
                self.dnswd_restart(r['restart'], len(dw['r']))
            ov_exec.write_json(self.r(ov_dnswd.FILE), dw, sync=False)
            if os.path.exists(path + '.tmp'):
                # the previous round still runs (it ends by its own `timeout` RUN_MAX < EVERY). rc4b (critic B MED-2): a round killed
                # before its `mv` (OOM, killall) leaves the .tmp for ever - after ORPHAN rounds in a row it is removed, a new round starts
                self._dw_busy += 1
                if self._dw_busy < ov_dnswd.ORPHAN:
                    return None
                try:
                    os.remove(path + '.tmp')
                except OSError:
                    pass
            self._dw_busy = 0
            # the module's own ports are never a GL one; the module's own dnsmasq (the resolver the LAN uses in «Own VPN»: HV_OV_DNS ->
            # :dns_port) is asked while it runs AND its conf answers localhost itself (ov_dns.LOCALHOST; never upstream, never an external
            # name); the lane resolver (lane_dns_port) is no dnsmasq (lane domains only) - not asked
            skip = [self.settings.get('dns_port'), self.settings.get('lane_dns_port')]
            own = self.settings.get('dns_port') if self.dnswd_own_ok() else None
            # rc4b (critics A MED-2 / B MED-1): dns = tunnel - the module's HV_OV_DNS redirects the LAN DNS before dns_dispatcher, the GL
            # instances serve nobody (stopped with the GL clients: «connection refused» = a false «dead» -> a needless restart of the
            # system dnsmasq): not asked; main :53 and own are. rc4b (critics A LOW-1 / B LOW-3): no external name - it never changes
            # the verdict (localhost answers while dnsmasq lives) and left the router every 30 s
            ports = [] if self.settings.get('dns') == 'tunnel' else dw['ports']
            # rc4b (critic A HIGH-1): the round's text is its own argument (ov_dnswd.probe_argv) - a quote was refused (VPN-OWN-383)
            self.ctx.run(ov_dnswd.probe_argv(ov_dnswd.targets(ports, own, skip), None, path), timeout=5)
        except Exception as e:  # noqa: BLE001 - the watchdog never breaks the daemon
            self._event('dnswd %s' % type(e).__name__)
        return None

    def dnswd_own_ok(self):
        """the module's own dnsmasq is asked: the setting dns = tunnel, its process runs, its conf answers localhost itself"""
        if self.settings.get('dns') != 'tunnel' or not self._pid_alive():
            return False
        try:
            with open(self.r('dnsmasq.conf'), 'r', errors='replace') as f:
                return ov_dnswd.OWN_MARK in f.read(8192)
        except OSError:
            return False

    def dnswd_restart(self, ids, n):
        """the restart of the dead resolvers -> VPN-OWN-694 (who, rc = bg: the init script started in the background, n = restarts this hour, own = the
        module instance stopped / none)"""
        rc, own = '-', None
        if 'own' in ids:  # ONLY the module's own dnsmasq: killed, dns_ensure starts it again in the next tick (never the init script)
            # rc5 (critics A2 LOW-2 / B2 cross): FIRST, before the system restart below starts new GL dnsmasq processes - its pid is never
            # one of theirs; _pid_alive takes the pid only when its cmdline carries OUR conf (ov_dnswd.own_cmdline)
            pid = self._pid_alive()
            if pid:
                self.ctx.run(['kill', '-9', pid])  # rc4b (critic A MED-1): a hung / stopped dnsmasq never handles SIGTERM
            own = 'stopped' if pid else 'none'
        if any(i != 'own' for i in ids):
            self.ctx.run(['sh', '-c', '/etc/init.d/dnsmasq restart >/dev/null 2>&1 &'], timeout=5)  # review MED-4: never blocks
            rc = 'bg'
        f = [['who', ','.join(ids)], ['rc', rc], ['n', n]]
        if own is not None:
            f.append(['own', own])
        return self.say(C('OWN-DNSWD-RESTART'), f)

    def nl_offload(self):
        """a12-111 stick week 2: the gate's offload facts (its 30-s check) + /proc/modules -> VPN-OWN-689 when the state changed (the first
        reading of this daemon too). Never raises."""
        try:
            off = getattr(self, '_gate_off', None)
            if not isinstance(off, list) or len(off) != 2:
                return None
            mods = self._nl_read('/proc/modules', 256 * 1024)
            f = ov_netlog.offload_change(self.nl_load(), ov_netlog.offload_view(off[0], off[1], mods))
            if f is not None:
                self._nl_dirty = True
                return self.say(C('OWN-OFFLOAD-STATE'), f)
        except Exception as e:  # noqa: BLE001
            self._event('netlog-offload %s' % type(e).__name__)
        return None

    def nl_syslog(self, why, eid):
        """A syslog excerpt (VPN-OWN-674 + `syslog <id> <line>` journal lines; tags filtered, secrets masked, at most 30 lines)."""
        rc, out, _ = self.ctx.run(list(self.NL_LOGREAD), timeout=5, max_out=256 * 1024)
        lines = ov_netlog.syslog_pick(out if rc == 0 and isinstance(out, str) else '')
        tag = '-' if eid is None else str(eid)
        self.say(C('OWN-SYSLOG'), [['why', why], ['id', eid], ['n', len(lines)], ['rc', rc]])
        for line in lines:
            self._event('syslog %s %s' % (tag, line))

    def nl_klog(self, smp):
        """The netwd sample of this loop: kept for the observation (route, WAN link, conntrack); its new kernel lines of the kinds that
        explain an outage -> VPN-OWN-673 (at most 5 of a kind per 10 minutes, the rest counted). Never raises."""
        try:
            if not isinstance(smp, dict):
                return
            self._nl_smp = smp
            s = self.nl_load()
            now = self.ctx.clock()
            for line in smp.get('klog') or []:
                kind = ov_netlog.klog_kind(line)
                if kind is None:
                    continue
                d = ov_netlog.klog_take(s, kind, now)
                if d is not None:
                    self.say(C('OWN-KLOG'), [['kind', kind], ['dropped', d], ['line', ov_netlog.klog_line(line)]])
                self._nl_dirty = True
        except Exception as e:  # noqa: BLE001
            self._event('netlog-klog %s' % type(e).__name__)

    def _nl_read(self, path, n=4096):
        try:
            with open((self.root or '') + path, 'r', errors='replace') as f:
                return f.read(n)
        except OSError:
            return None

    def nl_boot(self, bt):
        """The first daemon of a boot: the facts of the previous boot (VPN-OWN-675): the last sign of life, whether the product saw a
        clean stop after it, the kernel crash records (pstore; their tail as `syslog pstore` lines), the watchdog reset cause."""
        try:
            prev = bt.get('prev') if isinstance(bt.get('prev'), dict) else {}
            w = prev.get('w') if isinstance(prev.get('w'), int) and not isinstance(prev.get('w'), bool) else None
            try:
                run = json.loads(self._nl_read(self.NL_RUN) or 'null')
            except ValueError:
                run = None
            run = run if isinstance(run, dict) else {}
            rt = run.get('time') if isinstance(run.get('time'), (int, float)) and not isinstance(run.get('time'), bool) else None
            stop = 'unknown'
            if w is not None and rt is not None:
                if run.get('state') == 'stopped' and rt >= w - 5:
                    stop = 'clean'
                elif run.get('state') in ('starting', 'running') and rt <= w + 5:
                    stop = 'none'
            reason = run.get('reason') if stop == 'clean' and run.get('reason') in ('reboot', 'planned-reboot') else None
            try:
                names = sorted(n for n in os.listdir((self.root or '') + self.NL_PSTORE) if re.match(r'[A-Za-z0-9._-]{1,64}\Z', n))[:8]
            except OSError:
                names = []
            wd = (self._nl_read(self.NL_WDT, 64) or '').strip()
            wdt = int(wd) if wd.isdigit() else None
            synced = self.clock_synced() is True
            wall = self.nl_wall(synced)
            gap = int(wall - w) if wall and w is not None and wall >= w else None
            if ov_netlog.boot_open(self.nl_load(), prev, stop, self.ctx.boot_id()):  # review B L1: the loss across the reboot
                self._nl_dirty = True
            self.say(C('OWN-BOOT-PREV'), [['prev_boot', (prev.get('b') or '')[:8] or None], ['prev_up', prev.get('u')], ['prev_w', w],
                                         ['prev_net', prev.get('net')], ['stop', stop], ['reason', reason], ['pstore', len(names)],
                                         ['wdt', wdt], ['gap_s', gap]])
            left = self.NL_PSTORE_LINES
            for n in names:
                text = self._nl_read(self.NL_PSTORE + '/' + n, 64 * 1024) or ''
                tail = [x for x in text.split('\n') if x.strip()][-left:] if left > 0 else []
                for line in tail:
                    self._event('syslog pstore %s' % ov_netlog.klog_line(line))
                left -= len(tail)
            self.nl_sys_add('boot', None)
        except Exception as e:  # noqa: BLE001
            self._event('netlog-boot %s' % type(e).__name__)


    def bt_mark(self, key):
        """A milestone of this boot ('tun': the boot's pair plan committed) -> True when set now. Never raises."""
        if self._bt is None:
            return False
        try:
            if ov_boottl.mark(self._bt, key, self.ctx.clock()):
                ov_exec.write_json(self.r(ov_boottl.FILE), self._bt, sync=False)
                return True
        except (OSError, ValueError, TypeError):
            pass
        return False

    def bt_observe(self, model, view, now):
        """The tick's view (trans_view) -> the first answer of every channel and of the pair (net) in this boot; at the pair's first answer
        of a real boot (the daemon started within ov_boottl.WINDOW s of the power-on) VPN-OWN-491 - the Telegram notice with the timeline.
        Remembers whether a pair carrier answered in this tick (the alive stamp's net). Never raises."""
        if self._bt is None:
            return False
        try:
            roles = {c['id']: c.get('role') for c in model.get('channels', []) if isinstance(c, dict) and isinstance(c.get('id'), str)}
            tun = view.get('tunnels') if isinstance(view.get('tunnels'), dict) else {}
            vch = view.get('channels') if isinstance(view.get('channels'), dict) else {}
            chans = []
            for ch in sorted(vch):
                v = vch[ch]
                t = tun.get(v.get('carrier')) if isinstance(tun.get(v.get('carrier')), dict) else {}
                chans.append({'id': ch, 'role': 'pair' if roles.get(ch) == 'pair' else 'lane', 'carrier': v.get('carrier'),
                              'server': t.get('server'), 'proto': t.get('proto'), 'ok': v.get('ok') is True})
            self._alive_ok = any(c['ok'] for c in chans if c['role'] == 'pair')
            had = 'net' in self._bt
            if not ov_boottl.observe(self._bt, chans, now):
                return False
            ov_exec.write_json(self.r(ov_boottl.FILE), self._bt, sync=False)
            if not had and 'net' in self._bt and self._bt['start'] <= ov_boottl.WINDOW:
                self.say(C('OWN-BOOT-ONLINE'), [['after', self._bt['net']], ['tun', self._bt.get('tun')], ['start', self._bt['start']],
                                                 ['prev', 'prev' in self._bt]])
            return True
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            return False

    def alive_stamp(self, now=None):
        """Every daemon loop: the last sign of life on flash (ov_boottl.alive_due: the first synchronised loop, then every ALIVE_EVERY s, and
        a change of the internet state). Only while the mode is on, the clock is synchronised and the flash is writable. Never raises."""
        try:
            if self._bt is None or self.mode() != 'on' or self.flash_ro() or not self.clock_synced():
                return False
            now = self.ctx.clock() if now is None else now
            net = self._alive_ok is True
            if not ov_boottl.alive_due(self._alive_t, self._alive_net, now, net):
                return False
            rec = ov_boottl.alive(self.ctx.boot_id(), now, self.ctx.wall(), net)
            if rec is None:
                return False
            self._alive_t, self._alive_net = now, rec['net']  # a refused write is not retried every second
            ov_exec.write_json(self.p(ov_boottl.ALIVE_FILE), rec, sync=True)
            return True
        except (OSError, ValueError, TypeError, AttributeError):
            return False

    def core_logs(self):
        """The status 'logs' from the core snapshot while it is fresh (one source), else the writer's state (no daemon)."""
        c = self.core_view()
        if c is not None and isinstance(c.get('logs'), dict) and c.get('boot') == self.ctx.boot_id() and _numv(c.get('up')) \
                and -5 <= self.ctx.clock() - c['up'] <= ov_usb.CORE_STALE:
            return c['logs']
        return self.usb_view()

    def usb_view(self):
        """The status 'logs' (the writer's <ram>/usb.json; a stale heartbeat = the internal memory, why=hung)."""
        st = ov_exec.read_json(self.r(self.USB_FILE))
        st = st if isinstance(st, dict) else None
        lim = ov_usb.PREP_STALE if st is not None and st.get('why') in ('preparing', 'checking') else ov_usb.WRITER_STALE  # 30.11 (a12-110)
        if st is not None and not (_numv(st.get('hb')) and -5 <= self.ctx.clock() - st['hb'] <= lim):
            st = {'target': 'internal', 'why': 'hung', 'code': st.get('code'), 'lost': st.get('lost'), 'errs': st.get('errs')}
        dd = ov_exec.read_json(self.r(self.USB_DFILE))
        if isinstance(dd, dict):  # the daemon's own counters (M-029 / M-032) add to the writer's
            st = dict(st or {})
            for k in ('lost', 'errs'):
                if _numv(dd.get(k)):
                    st[k] = int((st.get(k) if _numv(st.get(k)) else 0) + dd[k])
        return ov_usb.view(st, self.settings.get('usb_logs'))

    STOPS_KEEP = 20

    def _stop_note(self, code, fields):
        """a12-73: every stop / refusal / override that names its ov_stops rule goes into the RAM ring <ram>/stops.json (the last
        STOPS_KEEP; the status shows them with the rule, the code and its decoding)."""
        f = dict((k, v) for k, v in fields if isinstance(k, str))
        if not isinstance(f.get('rule'), str):
            return
        try:
            ring = ov_exec.read_json(self.r('stops.json'))
            ring = ring if isinstance(ring, list) else []
            ring.append({'t': round(self.ctx.clock(), 3), 'code': code, 'number': ov_codes.CODES[code]['number'], 'rule': f['rule'],
                         'how': f.get('how') or 'stop', 'text': ov_codes.CODES[code]['ru']})
            ov_exec.write_json(self.r('stops.json'), ring[-self.STOPS_KEEP:], sync=False)
        except (OSError, ValueError, KeyError):
            pass

    # stage Б part 5: the Telegram notices of the key mode events -> the RAM ring <ram>/notices.json. The product's
    # Telegram round (telegram_report.ownvpn_notice / telegram.ownvpn_notice) reads it and sends ONE message per round
    # (code + numeric code + decoding) only when the owner's Telegram settings allow messages at all; the module never
    # talks to Telegram itself. At most one notice per kind per hour (a flapping mode cannot flood the chat).
    NOTICE_EVERY = 3600
    NOTICE_KEEP = 16  # a12-97: more kinds (T2) - the ring holds what a long time without a VPN carrier collects
    OWNER_REASONS = ('owner', 'setting-off')
    # a12-82: «Держать страну» - the line waits for its country / left it after N minutes / is back (reason = '<country>-<channel>')
    HOLD_KINDS = {'OWN-HOLD-WAIT': 'hold-wait', 'OWN-HOLD-LEFT': 'hold-left', 'OWN-HOLD-BACK': 'hold-back'}
    # a12-97 T2 (before «в работу»: the states the owner must learn about reach Telegram too; code + numeric code + decoding, owner 18.11):
    # all servers dead (055) / one channel walked through (159) and the end of «all dead» (059 after a told 055), a failed return to GL
    # (139 rolled back, 144 returns paused; 226 = needs-owner as before), the daemon crash loop (354) and the watchdog's new start (355),
    # the walk memory on flash damaged / not written (335/336), a GL item taken back that could not be taken again (157 ok=false), a stop
    # by a safety rule of ov_stops (not kill_switch = all-dead, not plan_lock = the normal lock) and the end of the hold block (230
    # confirmed / 231 released by the owner)
    NOTICE_KINDS = {'OWN-ALL-DEAD': 'all-dead', 'OWN-WALK-DONE': 'all-dead', 'OWN-RESTORE-ROLLED-BACK': 'return-failed',
                    'OWN-RESTORE-GIVEN-UP': 'return-failed', 'OWN-DAEMON-CRASHLOOP': 'crash-loop', 'OWN-DAEMON-REARM': 'rearm',
                    'OWN-PERSIST-DAMAGED': 'flash', 'OWN-PERSIST-WRITE-FAILED': 'flash', 'OWN-GL-HOLD-CONFIRMED': 'gl-hold-end',
                    'OWN-GL-HOLD-RELEASED': 'gl-hold-end', 'OWN-ENABLE-ABORTED': 'enable-failed',
                    'OWN-GL-HOLD-RAISE': 'gl-hold-raise',
                    'OWN-TRANS-POWERCUT': 'power-cut',
                    'OWN-FLASH-RO': 'flash-ro',  # a12-107: the read-only flash (reason = how it was found)
                    'OWN-USB-ABSENT-LONG': 'usb-absent',
                    'OWN-USB-LOST': 'usb-lost', 'OWN-USB-WATCH-LOST': 'usb-lost', 'OWN-USB-BACK': 'usb-back',  # a12-109: the stick lost / back
                    'OWN-FW-CHANGED-OK': 'fw-changed', 'OWN-FW-INCOMPATIBLE': 'fw-incompatible',  # a12-108 fw
                    'OWN-FW-UPGRADE-PREPARED': 'fw-upgrade', 'OWN-FW-UPGRADE-UNPREPARED': 'fw-upgrade',
                    'OWN-USB-UNKNOWN': 'usb-unknown',  # 30.11 (a12-110): an unknown stick waits for the owner's choice
                    'OWN-DNSWD-RESTART': 'dns-restart', 'OWN-DNSWD-NO-HELP': 'dns-no-help', 'OWN-DNSWD-PAUSED': 'dns-paused',  # a12-111 rc4
                    'OWN-AUTOPOOL-CHANGED': 'autopool',  # a12-111 nordpool: one summary per run (and at most one notice per hour)
                    'OWN-NEWS-UPDATE': 'update',  # a12-110 news: a newer version (once per version; reason = the channel, item 'ver')
                    'OWN-FLASH-WEAR': 'flash-wear', 'OWN-FLASH-WEAR-CRITICAL': 'flash-wear', 'OWN-FLASH-BAD-BLOCKS': 'flash-bad',  # a12-111 wear
                    # a12-111 item 31 (spec 2.13, Nano S9/S17): the provider level (561 goes with 560 in one message: the journal only)
                    'OWN-PROVIDER-FAILOVER': 'provider', 'OWN-PROVIDER-BRIDGE': 'provider-bridge', 'OWN-PROVIDER-RETURN': 'provider-return',
                    'OWN-PROVIDER-RETURN-FLAP': 'provider-flap', 'OWN-PROVIDER-ALL-DEAD': 'provider-dead',
                    'OWN-PROVIDER-SESSION-LIMIT': 'provider-limit', 'OWN-PROVIDER-FAILOVER-OFF': 'provider-off',
                    'OWN-PROVIDER-RESERVE-HOLD': 'provider-hold',
                    'OWN-OVPN-SESSIONS-NEED': 'ovpn-sessions',  # a12-111 onesession: an account needs more OpenVPN sessions than allowed
                    'OWN-BOOT-ONLINE': 'boot'}  # a12-108 tg: the internet is back after a boot (the timeline)  # a12-107 usb (matrix M-001): the chosen stick has not worked for hours  # a12-103 flash: a transition cut by the power (reason = what the boot did)  # a12-98 (G-02: the block waits, GL raised again)
    SAFETY_QUIET = ('kill_switch', 'plan_lock')
    # a12-108 tg (owner 29.11 22:00): the notices whose Telegram text carries the boot timeline - their item holds the boot id (b); the
    # boot notice (VPN-OWN-491) is not kept when a power-cut notice (VPN-OWN-380) of the same boot is (one message per power-cut boot)
    TIMELINE_KINDS = ('power-cut', 'boot', 'gl-hold', 'gl-hold-end', 'auto-return')
    # a12-100 (stand -99: VPN-OWN-095 «account suspect» reached Telegram while a stand test blocked every server on purpose): while this
    # file exists (the stand creates it for its tests) every notice carries test: true and the product's Telegram text gets «[тест]» /
    # «[test]» in front (telegram_report.ownvpn_text). RAM only: a reboot ends the test mode by itself.
    TEST_MARK = '/tmp/homensai-ov-test'

    def test_mode(self):
        return os.path.exists((self.root or '') + self.TEST_MARK)

    # a12-110 (analogs research 107 idea 7, VPNMON-R3 ratelimit / OPNsense ALERT vs MONITOR): the EVENT (the journal, every transition - say())
    # is apart from the ALERT (this ring -> Telegram). Besides the old «one notice per kind per hour», at most tg_max_hour notices per hour
    # (setting, default 6); a held notice and a repeat of a kind within its hour are folded into `held` ({key: [count, kind]}) and told as ONE
    # summary (VPN-OWN-526, the count of each code) once the hour since the first held one is over and the hourly limit has room. The kinds
    # below are never held by the limit (the safety ones: the Kill Switch holds the network / all servers dead, a stop of a safety rule = no
    # leak, the flash read-only or damaged, an incompatible firmware or its upgrade, the daemon crash loop, the returns to GL and their
    # failures) - their repeats within the hour are still folded into the summary, never lost.
    # Critic -110 H-3: + the hold block raised again (gl-hold-raise: the LAN is without internet again) and its end (gl-hold-end) - the
    # owner who saw «LAN held» must see the raise and the end at once; M-5: + update (once per version anyway: news-told.json is written
    # only after this notice was really queued, so a held «update available» was never told at all).
    ALERT_NEVER_HELD = frozenset(('net-loss', 'all-dead', 'all-dead-end', 'safety-stop', 'flash-ro', 'flash', 'fw-incompatible', 'fw-upgrade', 'crash-loop',
                                  'rearm', 'return-failed', 'needs-owner', 'auto-return', 'gl-hold', 'gl-hold-raise', 'gl-hold-end',
                                  'gl-retaken-fail', 'power-cut', 'boot', 'enabled', 'gl-returned', 'enable-failed', 'update', 'alert-sum',
                                  'usb-ask', 'usb-answer', 'pin-reset', 'pin-set', 'pin-locked', 'usb-swapped', 'trust-mode',
                                  'provider-dead'))  # a12-111 item 31: both providers dead - never held  # a12-111 stick
    # a12-111: the kinds told every time (never folded by «one notice of a kind per hour»): an answer to the owner, a reset code
    NOTICE_EACH = ('net-loss', 'update', 'usb-ask', 'usb-answer', 'pin-reset', 'pin-set', 'pin-locked')
    STICK_KINDS = {'OWN-USB-SWAPPED': 'usb-swapped', 'OWN-USB-PIN-RESET-SENT': 'pin-reset', 'OWN-USB-PIN-SET': 'pin-set',
                   'OWN-USB-TRUST-MODE': 'trust-mode', 'OWN-USB-TG-FOREIGN': 'tg-foreign', 'OWN-USB-TRUST-AUTO': 'usb-trust-auto'}
    ALERT_SUM_WAIT = 3600
    ALERT_HELD_MAX = 32  # distinct codes kept in `held` (the oldest go first; the journal keeps every event)

    @staticmethod
    def _held_of(data):
        h = data.get('held') if isinstance(data.get('held'), dict) else {}
        return {k: [int(v[0]), v[1]] for k, v in h.items() if isinstance(k, str) and re.fullmatch(r'OWN-[A-Z0-9-]{1,60}', k)
                and isinstance(v, list) and len(v) == 2 and isinstance(v[0], int) and not isinstance(v[0], bool) and v[0] > 0
                and isinstance(v[1], str)}

    @staticmethod
    def _ah_of(data, now):
        a = data.get('ah') if isinstance(data.get('ah'), list) else []
        # a13-137 R6 (Codex 6.3 r6 №8): an entry a few seconds «in the future» (the wall clock stepped back) still counts for the hour
        return [x for x in a if isinstance(x, int) and not isinstance(x, bool) and -86400 < now - x < 3600]  # R7: any step back up to a day

    def alert_limit(self):
        v = self.settings.get('tg_max_hour')
        return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 1 else SETTINGS['tg_max_hour']

    def notice_release(self, now=None):
        """a12-110: the summary of the held notices (VPN-OWN-526) when the hour since the first held one is over and the limit has room
        (the daemon loop, at most every 30 s). -> the code said | None."""
        now = int(time.time()) if now is None else int(now)
        data = ov_exec.read_json(self.r('notices.json'))
        if not isinstance(data, dict):
            return None
        held = self._held_of(data)
        hs = data.get('hs')
        if not held or not isinstance(hs, int) or isinstance(hs, bool) or not 0 <= now - hs or now - hs < self.ALERT_SUM_WAIT \
                or len(self._ah_of(data, now)) >= self.alert_limit():
            return None
        total = sum(v[0] for v in held.values())
        return self.say(C('OWN-ALERT-SUMMARY'), [['held', total], ['codes', ','.join('%s:%d' % (ov_codes.BY_KEY[k], held[k][0])
                                                                                       for k in sorted(held) if k in ov_codes.BY_KEY)]])

    @classmethod
    def notice_kind(cls, code, fields=()):
        """The kind and the raw reason of a journal line for the Telegram ring, or (None, None). Lua twin: App.notice_kind."""
        row = ov_codes.CODES.get(code)
        if row is None:
            return None, None
        f = {x[0]: x[1] for x in fields if len(x) == 2}
        key, reason = row['key'], f.get('reason')
        if key in cls.HOLD_KINDS:
            cn, ch = f.get('country'), f.get('channel')  # a12-97 E-25: a missing country or line = no reason (never 'None-None')
            if not isinstance(cn, str) or not isinstance(ch, str) or not cn or not ch:
                return cls.HOLD_KINDS[key], ''
            return cls.HOLD_KINDS[key], '%s-%s' % (cn.lower(), ch.lower())
        simple = {'OWN-ENABLED': 'enabled', 'OWN-ACCOUNT-SUSPECT': 'account-suspect', 'OWN-RETURN-NEEDS-OWNER': 'needs-owner',
                  'OWN-GL-HOLD': 'gl-hold'}
        if key in simple:
            return simple[key], reason
        if key in ('OWN-QUALITY-DEGRADED', 'OWN-QUALITY-FAIL', 'OWN-TUNNEL-SLOW'):  # a12-110: reason = the tunnel
            if f.get('carrier') is False:
                return None, None  # critic -110 M-4: a spare (non-carrying) tunnel: the journal only, never Telegram, never the hourly limit
            t = f.get('tunnel')
            if key == 'OWN-TUNNEL-SLOW':  # critic -110 M-3: a signal held by signal_max changed nothing: its own text
                return ('slow-held' if f.get('signal') == 'held' else 'slow'), (t.lower() if isinstance(t, str) else '')
            return 'quality', (t.lower() if isinstance(t, str) else '')
        if key == 'OWN-ALERT-SUMMARY':
            return 'alert-sum', str(f.get('held'))
        if key == 'OWN-NET-BACK':  # a12-111 stick week: told only when the recorder's hourly budget let it (tell = the episode id)
            t = f.get('tell')
            return ('net-loss', '%d' % t) if isinstance(t, int) and not isinstance(t, bool) else (None, None)
        if key == 'OWN-NET-FOLDED':  # the episodes held by that budget, ONE notice for all of them (nothing lost)
            a, b = f.get('first'), f.get('last')
            if not all(isinstance(x, int) and not isinstance(x, bool) for x in (a, b)):
                return None, None
            return 'net-loss', ('%d' % a if a == b else '%d-%d' % (a, b))
        if key == 'OWN-RESTORED':
            return ('gl-returned' if reason in cls.OWNER_REASONS else 'auto-return'), reason
        if key == 'OWN-RECOVERED':
            return 'all-dead-end', f.get('channel')  # only after an all-dead notice (notice)
        if key == 'OWN-GL-RETAKEN':
            return ('gl-retaken-fail', f.get('item')) if f.get('ok') is False else (None, None)
        if key == 'OWN-USB-TRUST-ASK':  # a12-111: the Telegram question about a waiting stick (only with a PIN and Telegram)
            return ('usb-ask', None) if f.get('tg') == 1 else (None, None)
        if key == 'OWN-USB-STICK-SAVED' and f.get('via') == 'telegram':  # a12-111: the answer applied
            return 'usb-answer', f.get('do') if f.get('do') in ('accept', 'refuse') else None
        if key == 'OWN-USB-STICK-REFUSED' and f.get('via') == 'telegram':
            return 'usb-answer', 'stale'
        if key == 'OWN-USB-PIN-WRONG' and f.get('where') == 'telegram':
            return 'usb-answer', 'wrong'
        if key == 'OWN-USB-PIN-BUSY':  # security review 111 M-1: a Telegram answer met another PIN check - it was not counted, answer again
            return ('usb-answer', 'busy') if f.get('where') == 'telegram' else (None, None)
        if key == 'OWN-USB-TG-UNBOUND':  # security review 111 L-1 / L-3: a PIN message that replied to no open question (deleted, unused)
            return 'usb-answer', 'unbound'
        if key == 'OWN-USB-PIN-LOCKED':  # a new pause is told; an attempt during a pause only when it came from Telegram
            return ('pin-locked', f.get('where')) if f.get('new') == 1 else ('usb-answer', 'locked') if f.get('where') == 'telegram' else (None, None)
        if key in cls.STICK_KINDS:
            k = cls.STICK_KINDS[key]
            return k, {'pin-set': f.get('do'), 'trust-mode': f.get('mode').lower() if isinstance(f.get('mode'), str) else None}.get(k)
        kind = cls.NOTICE_KINDS.get(key)
        if kind == 'flash':
            return kind, 'damaged' if key == 'OWN-PERSIST-DAMAGED' else 'write-failed'
        if kind == 'power-cut':
            return kind, f.get('action')
        if kind == 'flash-ro':
            return kind, f.get('why')
        if kind == 'usb-lost':  # a12-109: the watchdog's why (gone / offline / io) or where the stick refused (look / write)
            return kind, f.get('why') if key == 'OWN-USB-WATCH-LOST' else f.get('where')
        if kind in ('usb-back', 'usb-unknown'):  # a12-110: the stick's identity never goes to Telegram beyond the code line
            return kind, None
        if kind == 'update':  # a12-110 news: the channel of the offered version
            return kind, f.get('channel')
        if kind == 'fw-incompatible':  # a12-108 fw: only where the module matters (a module board, or a router it was used on)
            if f.get('relevant') is False:
                return None, None
            w = f.get('why')
            return kind, (w.split(',')[0].replace('_', '-') if isinstance(w, str) else None)
        if kind == 'fw-changed':
            return kind, None
        if kind == 'fw-upgrade':
            return kind, (f.get('how') if key == 'OWN-FW-UPGRADE-PREPARED' else 'failed-' + str(f.get('why') or '-'))
        if kind == 'gl-hold-end':
            return kind, 'confirmed' if key == 'OWN-GL-HOLD-CONFIRMED' else 'released'
        if kind == 'all-dead':
            # a13-119 (MT6000 04.12 00:xx: VPN-OWN-159 tier=reserve every ~15 min = the kept-up RESERVE provider's walk ended, 4 «no server
            # answers» messages an hour while the main channel carried): the end of the walk of the reserve tier is the journal only
            if key == 'OWN-WALK-DONE' and f.get('tier') == 'reserve':
                return None, None
            return kind, f.get('channel') or f.get('tunnel')
        if kind in ('provider', 'provider-bridge', 'provider-return', 'provider-flap', 'provider-off') and \
                f.get('phase') not in (None, 'COMMITTED'):
            return None, None  # Fable P2: a provider move that did not commit is the journal only (it is tried again), never Telegram
        if kind in ('provider', 'provider-return'):  # a12-111: why (walk / test / from-bridge / owner; steady / bridge / reserve_dead ...)
            w = f.get('why')
            return kind, (w.replace('_', '-') if isinstance(w, str) else None)
        if kind == 'provider-hold':
            cc = f.get('country')
            return kind, (cc.lower() if isinstance(cc, str) else None)
        if kind == 'rearm':
            n = f.get('n')
            return kind, (str(n) if n is not None else None)
        if kind is not None:
            return kind, reason
        rule = f.get('rule')
        if isinstance(rule, str) and rule not in cls.SAFETY_QUIET and S.BY_ID.get(rule) and S.BY_ID[rule]['safety'] is True:
            return 'safety-stop', rule.replace('_', '-')
        return None, None

    def notice(self, code, fields=()):
        kind, reason = self.notice_kind(code, fields)
        if kind is None:
            return None
        reason = reason if isinstance(reason, str) and re.fullmatch(r'[a-z0-9-]{1,40}', reason) else ''
        now = int(time.time())
        path = self.r('notices.json')
        data = ov_exec.read_json(path)
        data = data if isinstance(data, dict) else {}
        # a12-97: the end of «all servers dead» is told only after its start was; the start mark stays even when the hour holds the notice
        was = data.get('dead') if isinstance(data.get('dead'), int) and not isinstance(data.get('dead'), bool) else None
        if kind == 'all-dead-end' and was is None:
            return None
        dead = was
        if code == C('OWN-ALL-DEAD'):  # 159 (one channel walked) is told too, but the end follows VPN-OWN-059 of a 055
            dead = was if was is not None else now
        elif kind in ('all-dead-end', 'gl-returned', 'auto-return', 'enabled'):
            dead = None
        last = data.get('last') if isinstance(data.get('last'), dict) else {}
        n = data.get('n') if isinstance(data.get('n'), int) and not isinstance(data.get('n'), bool) else 0
        items = [x for x in data.get('items') or [] if isinstance(x, dict)] if isinstance(data.get('items'), list) else []
        boot = self.ctx.boot_id() if kind in self.TIMELINE_KINDS else None
        if kind == 'boot' and any(x.get('kind') == 'power-cut' and x.get('b') == boot for x in items):
            return None  # a12-108 tg: the power-cut notice of this boot carries the timeline
        prev = last.get(kind)
        told = kind
        # a12-110 news: an update notice is once per VERSION (news-told.json), never held by the hour of the kind
        held = self._held_of(data)  # a12-110: the alert limiter
        ah = self._ah_of(data, now)
        hs = data.get('hs') if isinstance(data.get('hs'), int) and not isinstance(data.get('hs'), bool) else None
        # a13-137 (gate flake 13.12, root cause; Codex r7 №8): the wall clock may step BACK (NTP / VM sync) - the hour holds until the
        # clock passes the last notice + 1 h, for a step back of up to a day (a mark further «in the future» = a broken clock then: ignored)
        if kind != 'alert-sum' and ((kind not in self.NOTICE_EACH and isinstance(prev, int) and not isinstance(prev, bool) and -86400 < now - prev < self.NOTICE_EVERY)
                                    or (kind not in self.ALERT_NEVER_HELD and len(ah) >= self.alert_limit())):
            told = None
            k = ov_codes.CODES[code]['key']
            held[k] = [held.get(k, [0, kind])[0] + 1, kind]  # folded with its count (told in the next summary)
            if len(held) > self.ALERT_HELD_MAX:
                held.pop(sorted(held)[0])
            hs = hs if hs is not None else now
        else:
            item = {'n': n + 1, 't': now, 'kind': kind, 'code': code, 'key': ov_codes.CODES[code]['key'], 'reason': reason}
            if kind == 'alert-sum':  # the summary carries the folded codes and their counts; the folding starts anew
                item['held'] = [[k, held[k][0]] for k in sorted(held)]
                held, hs = {}, None
            if self.test_mode():
                item['test'] = True  # a12-100: told during a stand test
            if isinstance(boot, str) and boot:
                item['b'] = boot[:64]  # a12-108 tg: the boot of the timeline
            ver = dict(x for x in fields if len(x) == 2).get('version') if kind == 'update' else None
            if isinstance(ver, str) and re.fullmatch(r'[0-9A-Za-z.-]{1,40}', ver):
                item['ver'] = ver  # a12-110 news: the version the Telegram text names
            st = dict(x for x in fields if len(x) == 2).get('stick') if kind == 'usb-ask' else None
            if isinstance(st, str) and re.fullmatch(r'[A-Za-z0-9 ._-]{1,60}', st):
                item['stick'] = st  # a12-111: which stick (vendor model size label ..last 4)
            qt = dict(x for x in fields if len(x) == 2).get('q') if kind == 'usb-ask' else None
            if isinstance(qt, str) and re.fullmatch(r'[A-Za-z0-9]{1,24}', qt):
                item['q'] = qt  # security review 111 L-1: the question token; the Telegram round binds the sent message id to it
            if kind == 'pin-reset' and isinstance(getattr(self, '_stick_secret', None), str):
                item['rc'] = self._stick_secret  # a12-111: the one-time reset code - this RAM item only, never a journal field
            items = (items + [item])[-self.NOTICE_KEEP:]
            last[kind] = now
            n += 1
            if kind not in self.ALERT_NEVER_HELD:
                ah.append(now)
        out = {'v': 1, 'n': n, 'last': last, 'items': items}
        if dead is not None:
            out['dead'] = dead
        if held:
            out['held'], out['hs'] = held, hs
        if ah:
            out['ah'] = ah
        if told is None and dead == was and held == self._held_of(data):
            return None  # nothing changed: no write
        try:
            ov_exec.write_json(path, out, sync=False)
        except OSError:
            return None
        return told

    # a12-97 T1 (owner rule 10.11 «Telegram only through the VPN»; in «Свой VPN» GL's interfaces are down and the module's ovwN / ovoN are
    # unknown to netifd, so the product's Telegram had no carrier at all - its messages waited in notices.json until a return to GL): every
    # tick writes <ram>/egress.json {v, up, devs: [{dev, tunnel, role, ok}]} - the module devices that answered their probe this tick (ok =
    # this tick's uptime) or within EGRESS_KEEP s before and are still up (one failed probe does not take the carrier away at once). Order:
    # the pair's carrier, the other pair members, then the lanes. Names only ovwN / ovoN (the product checks them again: whitelist +
    # freshness <= 90 s by /proc/uptime). The file goes with the mode (the return to GL removes it). Lua twin: App.egress_write.
    EGRESS_FILE = 'egress.json'
    EGRESS_KEEP = 90

    @staticmethod
    def egress_dev(d):
        return isinstance(d, str) and re.fullmatch(r'ov[wo][0-9]{1,2}', d) is not None

    def egress_write(self, model, probes, devs, now):
        ovalive = ov_mode.alive_devs(self._ovcheck)
        order, seen = [], set()

        def add(tid, role):
            if isinstance(tid, str) and tid not in seen:
                seen.add(tid)
                order.append((tid, role))
        chans = model.get('channels') or []
        for c in chans:
            if c['role'] == 'pair':
                add(c.get('active'), 'pair')
        for c in chans:
            if c['role'] == 'pair':
                for m in c.get('members') or []:
                    add(m, 'pair')
        for c in chans:
            if c['role'] != 'pair':
                add(c.get('active'), 'lane')
                for m in c.get('members') or []:
                    add(m, 'lane')
        old = ov_exec.read_json(self.r(self.EGRESS_FILE))
        before = {}
        if isinstance(old, dict) and isinstance(old.get('devs'), list):
            for e in old['devs']:
                if isinstance(e, dict) and isinstance(e.get('dev'), str) and isinstance(e.get('ok'), (int, float)) \
                        and not isinstance(e.get('ok'), bool):
                    before[e['dev']] = e['ok']
        out = []
        for tid, role in order:
            if ov_mode.is_ovpn(model, tid):
                x = self._ov.get(tid)
                dev = ovalive.get(tid) or (x.dev if x is not None else None)
            else:
                t = next((x for x in model['tunnels'] if x['id'] == tid), None)
                dev = t['dev'] if t is not None and t['dev'] in devs else None
            if not self.egress_dev(dev):
                continue
            ok = None
            if (probes.get(tid) or {}).get('ok') is True:
                ok = now
            elif dev in before and 0 <= now - before[dev] <= self.EGRESS_KEEP:
                ok = before[dev]
            if ok is not None:
                out.append({'dev': dev, 'tunnel': tid, 'role': role, 'ok': _ms(ok)})
        ov_exec.write_json(self.r(self.EGRESS_FILE), {'v': 1, 'up': _ms(now), 'devs': out}, sync=False)
        return out

    # ---- a12-110 news: the news line and the update check (owner 30.11 «Макет подходит»; the internal design notes) ----------------
    # The fetch is its own short process `news-fetch <tick|page|owner>` (spawned by the daemon at most every ov_news.EVERY s, by the page's
    # open when due, by «Проверить сейчас» at most every CHECK_GAP s): the daemon tick never waits on the network. ONLY through a VPN
    # (news_carrier): with the mode on the live carrier of <ram>/egress.json (a module tunnel ovwN / ovoN, the product Telegram's rule),
    # with the mode off a GL VPN client that is up (its tunnel device), in any other mode (enabling / restoring / unknown) nothing; no
    # carrier = not one command runs (VPN-OWN-496 why=no-vpn). The name by DNS over HTTPS through that device, curl bound to it.
    NEWS_FILE = 'news.json'  # <ram> the current copy, <conf> the flash copy (at most once a day, only a changed content)
    NEWS_STATE_FILE = 'news-state.json'  # <ram> the fetch state
    NEWS_TOLD_FILE = 'news-told.json'  # <conf> the last version told as «update available»
    # Critic -110 M-6: (1) the claim of the ONE fetch is the atomic mkdir of <ram>/news-run (the daemon's tick and the RPC's «Проверить
    # сейчас» may look at the same moment: one wins, the other answers «running»); only the claim's holder writes news-state.json (the
    # fetch process releases it after its last write; a claim older than RUN_STALE s is taken over). (2) the fetch process never writes
    # notices.json: its codes are notes <ram>/news-notes/ the daemon says (one writer of the Telegram ring, as the stick writer's notes).
    NEWS_RUN_DIR = 'news-run'
    NEWS_NOTES = 'news-notes'
    NEWS_NOTE_CODES = ('VPN-OWN-495', 'VPN-OWN-496', 'VPN-OWN-497')

    def news_on(self):
        return self.settings.get('news') != 0

    def news_channel(self):
        return 1 if self.settings.get('news_channel') == 1 else 0

    def news_installed(self):
        """The installed package version (opkg control file), None when unknown."""
        ctl = self._read_bytes((self.root or '') + self.OPKG_CONTROL)
        v = ov_usb.control_version(ctl.decode('utf-8', 'replace') if ctl else '')
        return v if ov_news.version_key(v) is not None else None

    def news_state(self):
        st = ov_exec.read_json(self.r(self.NEWS_STATE_FILE))
        return st if isinstance(st, dict) else {}

    def news_state_put(self, st):
        try:
            ov_exec.write_json(self.r(self.NEWS_STATE_FILE), st, sync=False)
            return True
        except (OSError, ValueError, TypeError):
            return False

    def news_data(self):
        """The RAM copy, else the flash copy (after a reboot), checked again item by item (a hand-edited file never reaches the page)."""
        for path in (self.r(self.NEWS_FILE), self.p(self.NEWS_FILE)):
            d = ov_exec.read_json(path)
            if not isinstance(d, dict) or d.get('v') != 1 or not isinstance(d.get('items'), list):
                continue
            items = [c for c in (ov_news.clean_item(x) for x in d['items'][:ov_news.MAX_ITEMS]) if c is not None]
            lat = d.get('latest') if isinstance(d.get('latest'), dict) else {}
            lat = {k: c for k, c in ((k, ov_news.clean_channel(lat.get(k))) for k in ov_news.CHANNELS) if c is not None}
            et = d.get('etag') if isinstance(d.get('etag'), dict) else {}
            out = {'v': 1, 'items': items, 'updated': d['updated'] if ov_news.date_ok(d.get('updated')) else '', 'latest': lat,
                   'lupd': d['lupd'] if ov_news.date_ok(d.get('lupd')) else '',
                   'etag': {k: et[k] for k in ('news', 'latest') if ov_news.etag_ok(et.get(k))}}
            if _numv(d.get('t')):
                out['t'] = int(d['t'])
            if d.get('via') in ('own', 'gl'):
                out['via'] = d['via']
            return out
        return None

    def news_carrier(self):
        """-> (via, device) | (None, None): own = the live carrier of «Свой VPN», gl = an up GL VPN client (mode off), else nothing."""
        m = self.mode()
        if m == 'on':
            dev = ov_news.egress_pick(ov_exec.read_json(self.r(self.EGRESS_FILE)), self.ctx.clock())
            return ('own', dev) if dev else (None, None)
        if m != 'off':
            return None, None
        rc, out, _ = self.ctx.run(['uci', '-q', 'show', 'network'])
        sections, _bad = ov_uci.parse_show(out if rc == 0 else '')
        for s in sections:
            name = s.get('.name')
            if s.get('proto') in ('wgclient', 'ovpnclient') and isinstance(name, str) and TOKEN.match(name):
                rc2, st, _ = self.ctx.run(['ubus', 'call', 'network.interface.' + name, 'status'])
                dev = ov_news.gl_dev(st) if rc2 == 0 else None
                if dev:
                    return 'gl', dev
        return None, None

    def _news_get(self, dev, ip, url, etag):
        """One GET -> (status, etag, body) | (None, why, None)."""
        cap = ov_news.MAX_BYTES + ov_news.HDR_MAX
        rc, out, _ = self.ctx.run(ov_news.fetch_argv(dev, url, ip, etag), timeout=ov_news.TIMEOUT + 5, max_out=cap)
        if rc == 63 or len((out or '').encode('utf-8', 'replace')) > cap:
            return None, 'size', None
        if rc != 0:
            return None, 'net', None
        status, tag, body = ov_news.http_split(out)
        if status is None:
            return None, 'http', None
        return status, tag, body

    def news_files(self, dev, data, res):
        """DNS through the tunnel, then news.json and latest.json (If-None-Match when a good copy is held) -> the new copy or None."""
        rc, out, _ = self.ctx.run(ov_news.doh_argv(dev), timeout=12, max_out=ov_news.MAX_BYTES)
        ip = ov_news.doh_address(out) if rc == 0 else None
        if ip is None:
            res.update(why='net', where='dns')
            return None
        new = dict(data) if data else {'v': 1, 'items': [], 'updated': '', 'latest': {}, 'lupd': '', 'etag': {}}
        etags = dict(new.get('etag') or {})
        got = False

        def fail(why, where, status=None):
            if res['why'] is None:
                res.update(why=why, where=where, status=status)
        for part, url in (('news', ov_news.NEWS_URL), ('latest', ov_news.LATEST_URL)):
            held = etags.get(part) if data is not None else None
            status, tag, body = self._news_get(dev, ip, url, held)
            if status is None:
                fail(tag, part)
                continue
            if status == 304 and held:
                res[part] = 'same'
                got = True
                continue
            if status != 200:
                fail('http', part, status)
                continue
            if part == 'news':
                x, why, n = ov_news.parse_news(body)
                if x is None:
                    fail(why, part)
                    continue
                res[part] = 'same' if x['items'] == new['items'] and x['updated'] == new['updated'] else 'new'
                new['items'], new['updated'] = x['items'], x['updated']
                res['items'], res['dropped'] = len(x['items']), n - len(x['items'])
            else:
                x, why = ov_news.parse_latest(body)
                if x is None:
                    fail(why, part)
                    continue
                res[part] = 'same' if x['channels'] == new['latest'] and x['updated'] == new['lupd'] else 'new'
                new['latest'], new['lupd'] = x['channels'], x['updated']
            if tag:
                etags[part] = tag
            else:
                etags.pop(part, None)
            got = True
        new['etag'] = etags
        return new if got else None

    def news_flash(self, data, wall):
        """The flash copy: only a changed content, at most once per FLASH_EVERY s (the wall clock of the copy)."""
        old = ov_exec.read_json(self.p(self.NEWS_FILE))
        if isinstance(old, dict) and all(old.get(k) == data.get(k) for k in ('items', 'updated', 'latest', 'lupd', 'etag')):
            return False
        w = old.get('w') if isinstance(old, dict) else None
        if _numv(w) and 0 <= wall - w < ov_news.FLASH_EVERY:
            return False
        try:
            ov_exec.write_json(self.p(self.NEWS_FILE), dict(data, w=int(wall)), sync=True)
        except (OSError, ValueError, TypeError):
            return False
        return True

    def news_update_said(self, data):
        """«Update available» once per version (VPN-OWN-497 -> Telegram once): the version above the installed one in the allowed channels.
        Critic -110 M-5: the mark news-told.json is written by news_said only after the notice was really queued."""
        inst = self.news_installed()
        up = ov_news.update_for({'channels': data.get('latest')} if isinstance(data, dict) else None, inst, self.news_channel())
        if up is None:
            return None
        told = ov_exec.read_json(self.p(self.NEWS_TOLD_FILE))
        if isinstance(told, dict) and told.get('version') == up['version']:
            return None
        return self.news_say(C('OWN-NEWS-UPDATE'), [['version', up['version']], ['channel', up['channel']], ['installed', inst]])

    def news_say(self, code, fields):
        """Critic -110 M-6: in the fetch process a code is a note for the daemon (one writer of notices.json); inline (tests) said at once."""
        if not getattr(self, '_news_proc', False):
            return self.news_said(code, fields)
        self._news_nseq = getattr(self, '_news_nseq', 0) + 1
        try:
            os.makedirs(self.r(self.NEWS_NOTES), exist_ok=True)
            ov_exec.write_json(os.path.join(self.r(self.NEWS_NOTES), ov_usb.batch_name(self.ctx.clock(), self._news_nseq)),
                               [code, [list(f) for f in fields]], sync=False)
        except (OSError, ValueError, TypeError):
            pass
        return code

    def news_said(self, code, fields):
        """The daemon (or inline): say a news code. 497 only for a version not told yet; critic -110 M-5: news-told.json only after the
        notice was really queued (an «update available» is never marked told while it was not)."""
        if code != C('OWN-NEWS-UPDATE'):
            return self.say(code, fields)
        ver = dict(f for f in fields if len(f) == 2).get('version')
        told = ov_exec.read_json(self.p(self.NEWS_TOLD_FILE))
        if not isinstance(ver, str) or (isinstance(told, dict) and told.get('version') == ver) or getattr(self, '_news_told', None) == ver:
            return None
        self._last_told = None
        self.say(code, fields)
        if self._last_told == 'update':
            self._news_told = ver  # this process never tells it twice even when the mark cannot be kept
            try:
                ov_exec.write_json(self.p(self.NEWS_TOLD_FILE), {'v': 1, 'version': ver}, sync=True)
            except (OSError, ValueError, TypeError):
                pass
        return code

    def news_notes_take(self):
        """The daemon: the fetch process's codes (only 495 / 496 / 497) -> said here."""
        d = self.r(self.NEWS_NOTES)
        for n in sorted(os.listdir(d) if os.path.isdir(d) else []):
            if not ov_usb.batch_ok(n):
                continue
            x = ov_exec.read_json(os.path.join(d, n))
            try:
                os.remove(os.path.join(d, n))
            except OSError:
                pass
            if isinstance(x, list) and len(x) == 2 and x[0] in self.NEWS_NOTE_CODES and isinstance(x[1], list):
                self.news_said(x[0], [f for f in x[1] if isinstance(f, list) and len(f) == 2 and isinstance(f[0], str)])

    def news_claim(self, now, by):
        """Critic -110 M-6: the atomic claim of the one fetch -> (True, 0) with the run (and own) marks written, or (False, wait, why):
        not due (why None: the caller's own reason) or another process holds the claim (why 'running')."""
        ok, wait = ov_news.due(self.news_state(), now, by)
        if not ok:
            return False, wait, None
        d = self.r(self.NEWS_RUN_DIR)
        for _ in range(2):
            try:
                os.mkdir(d, 0o700)
                break
            except FileExistsError:
                t = ov_exec.read_json(os.path.join(d, 't.json'))
                t = t.get('t') if isinstance(t, dict) else None
                if not self._news_claim_stale(t, now):
                    return False, ov_news.RUN_STALE, 'running'
                shutil.rmtree(d, ignore_errors=True)
            except OSError:
                return False, 0, 'running'
        else:
            return False, ov_news.RUN_STALE, 'running'
        self._news_orphan = None
        try:
            ov_exec.write_json(os.path.join(d, 't.json'), {'t': now}, sync=False)
        except (OSError, ValueError, TypeError):
            pass
        st = self.news_state()  # read again under the claim
        ok, wait = ov_news.due(st, now, by)
        if not ok:
            self.news_release()
            return False, wait, None
        st['run'] = now
        if by == 'owner':
            st['own'] = now
        self.news_state_put(st)
        return True, 0, None

    def _news_claim_stale(self, t, now):
        """A claim is taken over after RUN_STALE s (its time), or when it has no time for RUN_STALE s of this process's watch."""
        if _numv(t):
            return not -5 <= now - t < ov_news.RUN_STALE
        first = getattr(self, '_news_orphan', None)
        if not _numv(first) or now < first:
            self._news_orphan = now
            return False
        return now - first >= ov_news.RUN_STALE

    def news_release(self):
        shutil.rmtree(self.r(self.NEWS_RUN_DIR), ignore_errors=True)

    def cmd_news_fetch(self, by='tick'):
        """`news-fetch <tick|page|owner>`: one fetch (see above) -> VPN-OWN-495 / 496 (496 only when the reason changed or the owner asked),
        then VPN-OWN-497 once per new version."""
        by = by if by in ov_news.BYS else 'tick'
        now, wall = self.ctx.clock(), int(self.ctx.wall())
        st = self.news_state()
        res = {'why': None, 'where': None, 'status': None}
        via, dev, data, new = None, None, self.news_data(), None
        try:
            if not self.news_on():
                res['why'] = 'off'
            else:
                via, dev = self.news_carrier()
                if dev is None:
                    res['why'] = 'no-vpn'  # nothing was run: never a request past the VPN
                else:
                    new = self.news_files(dev, data, res)
        except (OSError, ValueError, TypeError):
            res.update(why='net', where='internal')  # critic -110 L-2: the same word in both twins
        st = self.news_state()  # critic -110 M-6: read again right before the write (the claim holder is the only writer)
        n = st.get('n') if _numv(st.get('n')) else 0
        prev = (st.get('why') or '', st.get('where') or '')
        st2 = dict(st, v=1, n=int(n) + 1, u=now, by=by, why=res['why'] or '', where=res['where'] or '')
        st2['try'] = wall
        st2.pop('run', None)
        if res['why'] is None:
            st2['ok'] = wall
        self.news_state_put(st2)
        self.news_release()
        if res['why'] == 'off':
            return C('OWN-PLAN-NOOP')
        if new is not None:
            if res['why'] is None:
                new['t'], new['via'] = wall, via
            try:
                ov_exec.write_json(self.r(self.NEWS_FILE), new, sync=False)
            except (OSError, ValueError, TypeError):
                pass
            self.news_flash(new, wall)
            data = new
        if res['why'] is None:
            code = self.news_say(C('OWN-NEWS-FETCHED'), [['via', via], ['dev', dev], ['news', res.get('news')], ['latest', res.get('latest')],
                                                         ['items', res.get('items')], ['dropped', res.get('dropped')], ['by', by]])
        elif (res['why'], res['where'] or '') != prev or by == 'owner':
            code = self.news_say(C('OWN-NEWS-FAILED'), [['why', res['why']], ['where', res['where']], ['status', res['status']], ['via', via],
                                                        ['by', by]])
        else:
            code = C('OWN-NEWS-FAILED')
        if data is not None:
            self.news_update_said(data)
        return code

    def news_spawn(self, by):
        """`news-fetch <by>` in the background. Under --root (tests) the command line goes to <root>/news-spawned.json."""
        argv = [sys.executable or 'python3', os.path.abspath(__file__), '--conf', self.conf, '--ram', self.ram, 'news-fetch', by]
        try:
            if self.root:
                ov_exec.write_json(os.path.join(self.root, 'news-spawned.json'), argv, sync=False)
            else:
                subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 close_fds=True, start_new_session=True)
            return True
        except OSError:
            return False

    def news_tick(self):
        """The daemon: the fetch process's notes said (every loop), a fetch when due (looked at most every 30 s, the state file only then;
        critic -110 M-6: through the atomic claim); never raises."""
        try:
            self.news_notes_take()
        except Exception:  # noqa: BLE001 - the news never break the daemon
            pass
        try:
            now = self.ctx.clock()
            nxt = getattr(self, '_news_next', None)
            if nxt is not None and now < nxt:
                return False
            self._news_next = now + 30
            if not self.news_on():
                return False
            ok, wait, why = self.news_claim(now, 'tick')
            if not ok:
                if why is None:
                    self._news_next = now + min(max(wait, 1), 300)
                return False
            if self.news_spawn('tick'):
                return True
            st = self.news_state()
            st.pop('run', None)
            self.news_state_put(st)
            self.news_release()
            return False
        except Exception:  # noqa: BLE001 - the news never break the daemon
            return False

    def news_running(self, st, now):
        run = st.get('run')
        return _numv(run) and 0 <= now - run < ov_news.RUN_STALE

    def news_brief(self):
        """The status part: {on, n, due}."""
        on = self.news_on()
        st = self.news_state()
        n = st.get('n') if _numv(st.get('n')) else 0
        return {'on': on, 'n': int(n), 'due': on and ov_news.due(st, self.ctx.clock(), 'page')[0]}

    def news_view(self):
        """RPC news_get: the items the page shows, the update offer, when / how it was checked, the last failure, may the page ask."""
        on, ch, now = self.news_on(), self.news_channel(), self.ctx.clock()
        st = self.news_state()
        inst = self.news_installed()
        data = self.news_data() if on else None
        items = ov_news.show_items(data, inst, ch, ov_news.today(self.ctx.wall())) if data else []
        up = ov_news.update_for({'channels': data.get('latest')}, inst, ch) if data else None
        if up is not None:
            same = [x for x in (data.get('items') or []) if x.get('kind') == 'ready' and x.get('version') == up['version']]
            up['text'] = same[0]['text'] if same else {'ru': '', 'en': ''}
        due_ok = ov_news.due(st, now, 'page')[0]
        own_ok, wait = ov_news.due(st, now, 'owner')
        n = st.get('n') if _numv(st.get('n')) else 0
        return {'on': on, 'channel': ch, 'items': items, 'update': up, 'installed': inst,
                't': data.get('t') if data else None, 'via': data.get('via') if data else None,
                'why': st.get('why') or None, 'where': st.get('where') or None,
                'try': int(st['try']) if _numv(st.get('try')) else None, 'due': on and due_ok,
                'running': bool(self.news_running(st, now)), 'wait': 0 if own_ok else wait, 'src': ov_news.SOURCE, 'n': int(n)}

    def news_check(self, by):
        """RPC news_check: by owner («Проверить сейчас», at most every CHECK_GAP s) or page (the open of the page, only when due) ->
        {done, code, why (off | running | rate | fresh | spawn), wait, news}. Nothing but the RAM state is written here."""
        by = 'page' if by == 'page' else 'owner'
        if not self.news_on():
            return {'done': False, 'code': None, 'why': 'off', 'wait': 0, 'news': self.news_view()}
        now = self.ctx.clock()
        ok, wait, held = self.news_claim(now, by)  # critic -110 M-6: the atomic claim (the daemon's tick may look at the same moment)
        if not ok:
            st = self.news_state()
            why = held or ('running' if self.news_running(st, now) else ('rate' if by == 'owner' else 'fresh'))
            return {'done': False, 'code': None, 'why': why, 'wait': wait, 'news': self.news_view()}
        if not self.news_spawn(by):
            st = self.news_state()
            st.pop('run', None)
            self.news_state_put(st)
            self.news_release()
            return {'done': False, 'code': None, 'why': 'spawn', 'wait': 0, 'news': self.news_view()}
        return {'done': True, 'code': None, 'why': None, 'wait': 0, 'news': self.news_view()}

    MODEL_PREV = 'model.prev.json'  # owner 01.12 «только с дублем»: the copy before (the same file store_write keeps)

    def model(self):
        m = ov_exec.read_json(self.p('model.json'))
        # Nano a72-1 X1: a model.json without its lists (damaged by hand) is no model: never a KeyError in the controller
        if model_ok(m):
            return m
        return self.model_restore(m)

    def model_restore(self, cur):
        """Owner 01.12 ~21:20 («никогда не стартовать с пустым списком, если есть целая копия»): model.json missing / empty / damaged ->
        the internal duplicate model.prev.json (read only: the next save_model writes model.json; a cut between the rename and the write
        leaves exactly this), else - only when a damaged file shows a list existed - the stick copy (mirror/model.json, then its duplicate
        model-prev.json; whole, no masked value: the public keys are kept, the private keys / logins stay in secrets.json as after any
        import), written back to model.json. VPN-OWN-693 once per source and revision. Nothing at all (a fresh module) = None (the GL
        import as before). Lua twin: App:model_restore."""
        try:
            prev = ov_exec.read_json(self.p(self.MODEL_PREV))
            if model_ok(prev):
                prev = ov_exec.twin_norm('model.json', prev)
                self.model_told('prev', prev, cur)
                return prev
            if cur is None and prev is None:
                return None
            for src, x in self.model_stick():
                ov_exec.write_json(self.p('model.json'), x, sync=True)  # no rotation: the damaged file is not kept as the duplicate
                self.model_told(src, x, cur)
                return x
        except Exception:  # noqa: BLE001 - the restore never breaks a reader (= the Lua twin's pcall)
            pass
        return None

    def model_stick(self):
        """The stick copies of the server list (the writer's <ram>/usb-mirror.json names the stick in use) -> [(src, model)] whole ones."""
        x = ov_exec.read_json(self.r(ov_usb.USB_MIRROR))
        base = x.get('base') if isinstance(x, dict) else None
        out = []
        if not isinstance(base, str) or not base.startswith('/'):
            return out
        for src, name in (('stick', 'model.json'), ('stick-prev', ov_usb.MIRROR_DUP['model.json'])):
            m = ov_exec.read_json(base + '/' + ov_usb.MIRROR_DIR + '/' + name)
            if model_ok(m) and '"%s"' % ov_usb.MASK not in json.dumps(m):
                out.append((src, ov_exec.twin_norm('model.json', m)))
        return out

    def model_told(self, src, m, cur):
        """VPN-OWN-693 once per source and revision (a RAM mark: every process reads the copy)."""
        sig = {'from': src, 'rev': ov_import.own_rev(m)}
        if ov_exec.read_json(self.r('model-restored.json')) == sig:
            return
        ov_exec.write_json(self.r('model-restored.json'), sig, sync=False)
        self.say(C('OWN-MODEL-RESTORED'), [['from', src], ['rev', sig['rev']], ['servers', len(m['servers'])],
                                           ['was', 'missing' if cur is None else 'damaged']])

    def save_model(self, m, rotate=True):
        """The durable write of the copy. Owner 01.12 «только с дублем»: the whole current model.json is first RENAMED to model.prev.json
        (metadata only, no second write of the content), then the new one is written (temporary file -> fsync -> rename -> fsync of the
        directory): exactly two files, both overwritten. Not on the read-only flash (the RAM shadow) and never a damaged current."""
        path = self.p('model.json')
        if rotate and ov_exec.ro_path(path) is None and model_ok(ov_exec.read_json(path)):
            try:
                os.replace(path, self.p(self.MODEL_PREV))
            except OSError:
                pass
        ov_exec.write_json(path, m, sync=True)

    def manual_holds(self, model, walked=None):
        """{channel id: member} - the owner's choice of a pair member (cmd_switch) holds the CHANNEL: ov_ctl does not return the
        pair to the primary on its own (the product's manual hold, HELDRES-71, for the own VPN). The record lives in the
        persistent manual.json and lapses as soon as the member is no longer the carrier (an emergency move, a return by
        the owner): only a current carrier that is not the primary is a hold. Never a server hold: a failure inside the held
        channel is searched through its servers like in any channel.
        Fable a1279 M7: walked = the member a bridge walks now (ctl.json bridge.from): the owner's choice of it is KEPT while the bridge
        carries the traffic (no hold meanwhile: it is not the carrier); after the way back it holds again, when the bridge ends without
        it the record lapses like after any emergency move."""
        raw = ov_exec.read_json(self.p('manual.json'))
        raw = raw if isinstance(raw, dict) else {}
        pairs = [c for c in (model or {}).get('channels', []) if c.get('role') == 'pair' and c['active'] != raw.get(c['id'])
                 and isinstance(walked, str) and raw.get(c['id']) == walked and walked in c['members'] and walked != c.get('primary')]
        out = {c['id']: c['active'] for c in (model or {}).get('channels', [])
               if c.get('role') == 'pair' and raw.get(c['id']) == c['active'] and c['active'] != c.get('primary')}
        # critic -111 H2 (S12): the owner's choice of a member of the RESERVE holds too - also before the move (the tier moves it when it
        # answers; ov_provctl reads {channel: member})
        for c in (model or {}).get('channels', []):
            r = c.get('reserve') if c.get('role') == 'pair' and isinstance(c.get('reserve'), dict) else {}
            if raw.get(c['id']) in (r.get('members') or []):
                out[c['id']] = raw[c['id']]
        keep = dict(out, **{c['id']: walked for c in pairs})
        if keep != raw and (raw or keep):
            ov_exec.write_json(self.p('manual.json'), keep, sync=True)
        return out

    def set_manual(self, model, cid, tid):
        """The owner moved channel `cid` to member `tid`: a non-primary member is held, the primary is the default."""
        raw = ov_exec.read_json(self.p('manual.json'))
        raw = dict(raw) if isinstance(raw, dict) else {}
        c = next((x for x in model.get('channels', []) if x.get('id') == cid), None)
        if c is not None and tid != c.get('primary'):
            raw[cid] = tid
        else:
            raw.pop(cid, None)
        ov_exec.write_json(self.p('manual.json'), raw, sync=True)

    MODES = ('off', 'on', 'enabling', 'restoring')

    def mode(self):
        """Opus 22.11 OP-M7: an unreadable / empty file or a value outside MODES is `unknown` - never `off`: off would drop the kill
        switch and the boot block (VPN-OWN-147). A81-10: a MISSING mode.json is `off` (never enabled) only without a takeover mark
        (a copy of GL, a GL file parked by the hand-off); with one it is `unknown` too (VPN-OWN-227). The one truth table:
        ov_mode.owner (the init, the watchdog and the Auto side answer alike)."""
        return ov_mode.owner(ov_exec.read_json(self.p('mode.json')),
                             lambda: [m for m in ov_mode.TAKEOVER_MARKS if ov_exec.ro_exists(os.path.join(self.conf, m))])  # a12-107 M-3

    def set_mode(self, mode):
        ov_exec.write_json(self.p('mode.json'), {'mode': mode}, sync=True)
        if mode in ('off', 'enabling'):
            # a12-98 G-07: the crash-loop evidence (daemon_note) belongs to one run of the mode: the starts procd makes after the mode went off
            # (each daemon exits at once) and those of an earlier run never make one crash after a new enable a crash loop (VPN-OWN-354)
            try:
                os.remove(self.r(self.STARTS_FILE))
            except OSError:
                pass
        if mode == 'off':  # a96 B95-03: «the mode works as before» (VPN-OWN-329) is over once control is back with GL
            try:
                os.remove(self.r('off-result.json'))
            except OSError:
                pass

    # kernel ---------------------------------------------------------------------------------------------------------
    def idpub(self, model):
        if self._idpub is None:
            self._idpub = ov_exec.identity_pubs(self.ctx, model)
        return self._idpub

    def hint(self):
        st = ov_exec.read_json(self.r('state.json'))
        jr = ov_exec.read_json(self.r('journal.json'))
        texts, peers = [], []
        if isinstance(st, dict):
            if isinstance(st.get('nft'), str):
                texts.append(st['nft'])
            peers = st.get('peers') or []
        sec = list(texts)
        if isinstance(jr, dict) and isinstance(jr.get('plan'), dict):
            ph = (jr.get('journal') or {}).get('phase') if isinstance(jr.get('journal'), dict) else None
            # a13-137 R13 (Codex 6.3 r13 CRITICAL): the security signature trusts a transition's texts only WHILE it runs - after COMMITTED
            # only its final text, after ROLLED-BACK only the old one (a finished plan's `nft:old` with the exemptions the owner removed
            # never vouches for a table any more). R14 (Codex 6.3 r14 CRITICAL): a FINISHED plan whose state was not written after it
            # (state_written, _commit_state) - state.json is stale: only the plan's own text vouches; once written, only state.json
            done = ph in ('COMMITTED', 'ROLLED-BACK')
            # R15 (Codex 6.3 r15 MEDIUM): «written» counts only with a READABLE state text - a lost state.json falls back to the plan's
            # R16 (Codex 6.3 r16 MEDIUM): a state text that is not ours (empty / unparsable) is no reference; written = state.json is
            # newer than this journal whatever its phase (ROLLBACK-INCOMPLETE too): only state.json vouches
            if jr.get('state_written') is True and isinstance(st, dict) and ov_kernel.nft_meta_text(st.get('nft')) is not None:
                trust = ()
            else:
                trust = ('nft:final',) if ph == 'COMMITTED' else ('nft:old',) if ph == 'ROLLED-BACK' else ('nft:final', 'nft:union', 'nft:old')
                pt = jr['plan'].get('texts') if isinstance(jr['plan'].get('texts'), dict) else {}
                if done and any(ov_kernel.nft_meta_text(pt.get(k)) is not None for k in trust):  # R17 (r17 MEDIUM-2): an own text only
                    sec = []  # a plan with no nft text (a peer restart): the applied state stays the reference
                    # R18 (Codex 6.3 r18 HIGH-2): the reference is the applied state the rearm and the repair use (applied_ref) - a
                    # rollback whose live «old» table was not its prev (a resumed plan) never makes the guard and the rearm disagree
                    ref = self.applied_ref()
                    if isinstance(ref, dict):
                        sec = [ov_plan.after(ref)['nft']]
                        trust = ()
            for k in ('nft:final', 'nft:union', 'nft:old'):
                t = jr['plan'].get('texts', {}).get(k)
                if isinstance(t, str) and t not in texts:
                    texts.append(t)
                if isinstance(t, str) and k in trust and t not in sec:
                    sec.append(t)
        return {'nft_texts': texts, 'peers': peers, 'sec_texts': sec}

    def killswitch_routes(self, model):
        """Review 26.11: the routing kill switch of every path (early, boot, the tick repair after a firewall reload) covers the
        EFFECTIVE model - exactly the tables and pair rules the plans build (want() is effective too), so boot and the repair cover the
        same set and the next plan never removes what this wrote. A lane the owner switched off (LANE_OFF 'pair') has no mark, set or rule
        in the plans: its traffic goes with the pair, behind the pair's rule and blackhole; a blackhole in its table would be one no plan
        owns."""
        carry = self.net_plan()['carry']  # a12-107: + the carried networks (the pair rule iif <device>)
        if carry:
            return ov_exec.routing_killswitch(self.ctx, ov_model.effective(model), carry)
        return ov_exec.routing_killswitch(self.ctx, ov_model.effective(model))

    def kernel(self, model):
        self.fw_backend()  # a72c B7: sets ctx.fw before the kernel is read (the iptables part is read only under that backend)
        k = ov_exec.read_kernel(self.ctx, model, self.idpub(model), self.hint())
        self._klast, self._klast_t = k, self.ctx.clock()  # a13-137: the state of the same tick reuses this read (status_table)
        self._klast_key = self.kernel_key(model)  # Nano D9: ... only for the same model
        return k

    @staticmethod
    def kernel_key(model):
        """Nano D9: the model a kernel read belongs to (every tunnel: id, device, server, identity; every OpenVPN member: id, device; every
        channel: id, carrier) - the state reuses the tick's read only for the same model (a switch / a purge in the tick reads again).
        Lua twin: App.kernel_key"""
        m = model if isinstance(model, dict) else {}
        part = lambda xs, ks: ';'.join(':'.join(str(x.get(k)) for k in ks) for x in xs or [] if isinstance(x, dict))  # noqa: E731
        return '|'.join([part(m.get('tunnels'), ('id', 'dev', 'active', 'identity')), part(m.get('openvpn'), ('id', 'dev')),
                         part(m.get('channels'), ('id', 'active'))])

    def want(self, model, only=None):
        """The desired state with the user settings of Ф2 (LAN-side devices, the DNS redirect, conntrack deletion).
        a12-81: of the EFFECTIVE model (lanes and members the owner switched off are not in the state).
        a12-97 S-01: the first want() of every process reads the WAN devices first (cmd_early at S19 from uci, an owner command, the
        daemon's boot); later the WAN MTU read refreshes them every 30 s."""
        if not self._wan_read:
            self.wan_devs_read()
        model = ov_model.effective(model)
        plan = self.net_plan()  # a12-107: every LAN-side network GL has - through the VPN (carry), left to GL (direct) or blocked
        d = ov_model.desired(model, only, {'local': self.settings['local_ifaces'], 'direct': plan['direct'], 'carry': plan['carry'],
                                              'wan': self._wan_devs, 'wan_mtu': self._wan_mtu,
                                              'dns': self.settings['dns_port'] if self.settings['dns'] == 'tunnel' else None,
                                              'conntrack': self.settings['conntrack_old'] is not False,
                                              'lane_dns': [n for n, x in sorted(self.lanes_read(model).items())
                                                           if x['domains']] if self.settings['dns'] == 'tunnel' else [],
                                              'ovpn_dev': ov_mode.alive_devs(self._ovcheck),
                                              'ovpn_addr': self.ovpn_addr(model), 'fw': self.fw_backend(), 'noct': self.fw_noct(),
                                              'lane_follow_pair': self.settings.get('lane_follow_pair') is not False})
        if only is None:  # Nano a127 X1: a pair-only plan (boot / bring-up) has no lanes - never a false «back» (on=0)
            self.follow_say(d.get('follow') or [])
        return d

    def follow_say(self, follow):
        """a13-127: VPN-OWN-705 once per change of a lane that rides the pair's carrier (on=1 when it starts / the carrier changes, on=0
        when its own tunnel is back); only the daemon says it (a status read or an owner command computes the plan too)."""
        if not getattr(self, '_daemon', False):
            return
        now = {f['channel']: f for f in follow}
        first = getattr(self, '_follow', None) is None
        old = getattr(self, '_follow', None) or {}
        changed = first
        for ch in sorted(set(now) | set(old)):
            a, b = old.get(ch), now.get(ch)
            if b is not None and (a is None or a.get('via') != b.get('via') or a.get('dev') != b.get('dev')):
                self.say(C('OWN-LANE-FOLLOWS-PAIR'), [['channel', ch], ['on', 1], ['tunnel', b['tunnel']], ['via', b['via']], ['dev', b['dev']]])
                changed = True
            elif b is None and a is not None:
                self.say(C('OWN-LANE-FOLLOWS-PAIR'), [['channel', ch], ['on', 0], ['tunnel', a['tunnel']]])
                changed = True
        self._follow = now
        if changed:
            self.follow_write(follow)

    FOLLOW_FILE = 'follow.json'  # <ram>: the lanes that ride the pair's carrier now (a13-128: the page and the status read it)

    def follow_write(self, follow):
        """a13-128: the daemon's list of the lanes riding the pair's carrier, for the status (another process) - written on every change and at the
        first full plan (clears a stale file of a former daemon)."""
        try:
            ov_exec.write_json(self.r(self.FOLLOW_FILE), {'t': round(self.ctx.clock(), 3), 'rows': [dict(f) for f in follow]}, sync=False)
        except Exception:  # noqa: BLE001 - a status file never breaks the tick
            pass

    def follow_read(self):
        """a13-128: {channel: {'tunnel', 'via', 'dev'}} of the daemon's follow file; {} when the daemon is not alive or the file is absent / bad."""
        out = {}
        try:
            if not self._pid_alive():
                return out
            d = ov_exec.read_json(self.r(self.FOLLOW_FILE))
            rows = d.get('rows') if isinstance(d, dict) else None
            for f in rows if isinstance(rows, list) else []:
                if isinstance(f, dict) and isinstance(f.get('channel'), str) and isinstance(f.get('via'), str):
                    out[f['channel']] = {'tunnel': f.get('tunnel'), 'via': f['via'], 'dev': f.get('dev')}
        except Exception:  # noqa: BLE001
            return {}
        return out

    # Ф3 lanes ---------------------------------------------------------------------------------------------------------
    def lanes_read(self, model):
        """{set: {'path', 'nets', 'domains', 'refused', 'refused_n', 'error', 'text_hash'}} of every lane channel: its GL
        list file parsed (ov_lanes.parse_list; private/local networks refused). A missing/unreadable file = no targets.
        -81: the owner's own list (<conf>/lists/<set>.own, saved by the page) wins over GL's list and over its copy; an unreadable own
        list is reported (VPN-OWN-079) and the lane goes on with GL's list / the copy. 'source' = own | bad | gl | copy, 'text' = what
        the lane runs with, 'base' = the list without the owner's (GL's / the copy)."""
        out = {}
        for c in model.get('channels', []):
            if c.get('role') != 'lane':
                continue
            name, path = c['targets']['set'], c['targets'].get('list')
            text, err, from_gl = None, None, False
            gl = c['targets'].get('gl_list')
            if isinstance(gl, str) and gl != path and self.settings['gl_lists'] != 'copy':  # gl_lists copy: never a read of GL
                # -73 indep: the lane follows GL's list while GL has one (the owner edits the sites there) and keeps its own copy current;
                # GL's list gone / unreadable / empty (GL's VPN deleted) -> the module's copy
                try:
                    with open(gl) as f:
                        t = f.read(256 * 1024)
                    if ov_import._list_key(t) is not None:
                        text, from_gl = t, True
                        if not self._status_only and self._read_own(path) != t:
                            self._write_text(path, t)
                except (OSError, UnicodeDecodeError):
                    pass
            if text is None and path:
                try:
                    with open(path) as f:
                        text = f.read(256 * 1024)
                except (OSError, UnicodeDecodeError):
                    err = 'unreadable'
            base, source = text, 'gl' if from_gl else 'copy'
            own, state = self.lane_own(name, c['targets'])
            if state == 'ok':
                text, path, err, source = own, self.lane_own_path(name), None, 'own'
            elif state == 'bad':
                path, err, source = self.lane_own_path(name), 'own-unreadable', 'bad'
            x = ov_lanes.parse_list(text)
            if state == 'foreign':  # the saved list belongs to another GL rule: never applied (VPN-OWN-190), the file is kept
                source = 'foreign'
            x.update({'source': source, 'text': text, 'base': base, 'saved': own if state == 'foreign' else None})
            x.update({'path': path, 'error': err, 'text_hash': hashlib.sha256((text or '').encode()).hexdigest()[:16]})
            out[name] = x
        return out

    # -81: the owner's own address list of a lane -----------------------------------------------------------------------
    def lane_own_path(self, name):
        return os.path.join(self.conf, ov_import.LIST_DIR, name + '.own')

    LANE_ID = re.compile(r'# lane-id: ([!-~]{1,120})\n')

    def lane_own(self, name, targets, path=None):
        """-> (text, 'ok') | (None, 'absent') | (None, 'bad'): the file exists but cannot be used (unreadable, too big, not ASCII, no
        valid entry) - never written over, never taken for an empty list | (text, 'foreign'): it was saved for another GL rule (the first
        line '# lane-id: <identity>' differs from targets.gl_id) - never applied. A model without gl_id was imported before -81 and not
        since: the lane is the one the list was saved for."""
        if not isinstance(name, str) or not ov_lanes.SETNAME.match(name):
            return None, 'absent'
        try:
            with open(path or self.lane_own_path(name), 'rb') as f:
                raw = f.read(ov_lanes.LIST_TEXT_MAX + 201)
        except (FileNotFoundError, NotADirectoryError):
            return None, 'absent'
        except OSError:
            return None, 'bad'
        if len(raw) > ov_lanes.LIST_TEXT_MAX + 200 or any(b > 127 for b in raw):
            return None, 'bad'
        text = raw.decode('ascii')
        x = ov_lanes.parse_list(text)
        if not x['nets'] and not x['domains']:
            return None, 'bad'
        m = self.LANE_ID.match(text)
        gid = targets.get('gl_id') if isinstance(targets, dict) else None
        if m and m.group(1) == '-' and isinstance(gid, str):
            # a12-81 review: saved while the lane's GL rule was not known ('-'): bound to the first known id - the header is rewritten
            # (not in a status read; a write that fails binds next time). Once bound, another id is 'foreign' as before.
            text = '# lane-id: %s\n' % gid + text[m.end():]
            if path is None and not self._status_only:
                try:
                    self._write_text(self.lane_own_path(name), text)
                except OSError:
                    pass
            return text, 'ok'
        return text, 'ok' if m and (gid is None or gid == m.group(1)) else 'foreign'

    def lane_own_files(self):
        try:
            return sorted(x[:-4] for x in ov_exec.ro_listdir(os.path.join(self.conf, ov_import.LIST_DIR)) if re.match(r'[A-Za-z0-9_]{1,31}\.own\Z', x))
        except OSError:
            return []

    def lane_view(self, name):
        """The address list of one EXISTING lane for the page -> dict | None (no such lane). Read only (the copy is not refreshed)."""
        if not isinstance(name, str) or not ov_lanes.SETNAME.match(name):
            return None
        chan = next((c for c in (self.model() or {}).get('channels') or [] if c.get('role') == 'lane'
                     and isinstance(c.get('targets'), dict) and c['targets'].get('set') == name), None)
        if chan is None:
            return None
        was, self._status_only = self._status_only, True
        try:
            x = self.lanes_read({'channels': [chan]})[name]
        finally:
            self._status_only = was
        r, b = ov_lanes.check_list(x['text']), ov_lanes.check_list(x['base'])
        prev = x['saved'] if x['saved'] is not None else self.lane_own(name, {}, self.lane_own_path(name) + '.prev')[0]
        return {'set': name, 'targets': chan['targets'], 'source': x['source'], 'rev': ov_lanes.list_rev(x['source'], r['items']), 'items': r['items'],
                'domains': r['domains'], 'nets': r['nets'], 'bad_n': r['bad_n'], 'gl_items': b['items'],
                'prev_items': ov_lanes.check_list(prev)['items'],
                'max_domains': ov_lanes.MAX_DOMAINS, 'max_nets': ov_lanes.MAX_NETS, 'max_text': ov_lanes.LIST_TEXT_MAX}

    def cmd_lane_put(self, name, rev, text):
        """-81 (under the module lock): the owner's address list of one existing lane -> <conf>/lists/<set>.own (atomic). Refused whole
        (VPN-OWN-189, nothing written): lane | size | form (any bad entry) | empty | unreadable (an own list that cannot be read is never
        written over) | revision (the list changed since the page read it) | write. GL's files are never touched; «Обновить из GL»
        rewrites only <set>.list. The same list again = saved (a repeated request after a lost answer). -> (code, why, checked)"""
        def no(why, r=None):
            return self.say(C('OWN-LANE-LIST-REFUSED'), [['lane', name if why != 'lane' else '-'], ['why', why],
                                                         ['bad', r['bad_n'] if r else 0]]), why, r
        refused = self.owner_write_refused('lane-list')  # a12-107 (Nano integ107 X1)
        if refused:
            return refused, 'flash-ro', None
        v = self.lane_view(name)
        if v is None:
            return no('lane')
        if not isinstance(text, str) or len(text.encode('utf-8', 'surrogatepass')) > ov_lanes.LIST_TEXT_MAX:
            return no('size')
        r = ov_lanes.check_list(text)
        if r['bad_n']:
            return no('form', r)
        if not r['items']:
            return no('empty', r)
        out = '\n'.join(r['items']) + '\n'
        if len(out) > ov_lanes.LIST_TEXT_MAX:
            return no('size', r)
        if v['source'] == 'bad':
            return no('unreadable', r)
        f = [['how', 'edit'], ['lane', name], ['domains', r['domains']], ['nets', r['nets']], ['lists', 1]]
        if v['source'] == 'own' and v['items'] == r['items']:
            return self.say(C('OWN-STORE-SAVED'), f + [['changed', 0]]), None, r
        if rev != v['rev']:
            return no('revision', r)
        path = self.lane_own_path(name)
        t = v['targets']
        gid = t.get('gl_id')
        if gid is None:  # a model imported before -81: the rule GL has now
            rc, rp, _ = self.ctx.run(['uci', '-q', 'show', 'route_policy'])
            gid = ov_import.lane_gl_id(rp if rc == 0 else '', name, t.get('gl_list') or t.get('list'))
        try:
            if v['source'] == 'foreign':  # the list of the other rule stays recoverable
                os.replace(path, path + '.prev')
            self._write_text(path, '# lane-id: %s\n' % (gid or '-') + out)
        except OSError:
            try:
                os.remove(path + '.pending')
            except OSError:
                pass
            return no('write', r)
        return self.say(C('OWN-STORE-SAVED'), f), None, r

    def cmd_lane_gl(self, name, rev):
        """-81 (under the module lock): «Вернуться к списку GL»: <set>.own is renamed to <set>.own.prev (recoverable), the lane follows GL's
        list / the copy again. Refused (VPN-OWN-189): lane | revision | nogl (no GL list and no copy with entries: the lane would have no
        targets) | write. Nothing to return = saved (a repeated request). -> (code, why, None)"""
        def no(why):
            return self.say(C('OWN-LANE-LIST-REFUSED'), [['lane', name if why != 'lane' else '-'], ['why', why], ['bad', 0]]), why, None
        refused = self.owner_write_refused('lane-list')  # a12-107 (Nano integ107 X1)
        if refused:
            return refused, 'flash-ro', None
        v = self.lane_view(name)
        if v is None:
            return no('lane')
        f = [['how', 'gl-list'], ['lane', name], ['lists', 1]]
        if v['source'] in ('gl', 'copy'):
            return self.say(C('OWN-STORE-SAVED'), f + [['changed', 0]]), None, None
        if rev != v['rev']:
            return no('revision')
        if not v['gl_items']:
            return no('nogl')
        path = self.lane_own_path(name)
        try:
            os.replace(path, path + '.prev')
        except OSError:
            return no('write')
        return self.say(C('OWN-STORE-SAVED'), f), None, None

    def lanes_cfg(self, model):
        d = {'probe_targets': self.settings['probe_targets'], 'dns_servers': self.settings['dns_servers'],
             'return_after': self.settings['lane_return_after']}
        lanes = {k: dict(x) for k, x in self.settings['lanes'].items() if isinstance(x, dict)}
        for name, ch in self._lane_chars.items():  # owner 23.11: the character of a lane is the product setting lanes_character
            lanes[name] = dict(lanes.get(name) or {}, character=ch)
        for c in model.get('channels', []):  # a product lane that is not listed is normal (the product default)
            n = (c.get('targets') or {}).get('set')
            if 'lane_chars' in self._prod and c.get('role') == 'lane' and isinstance(n, str) and re.match(r'dst_net[0-9]+\Z', n) \
                    and n not in self._lane_chars:
                lanes[n] = dict(lanes.get(n) or {}, character='normal')
        for c in model.get('channels', []):  # a12-81: what the owner chose on the page wins over settings.json
            n = (c.get('targets') or {}).get('set')
            if c.get('role') == 'lane' and isinstance(n, str):
                on = ov_model.lane_fallback(c).get('on')
                own = dict({'other_country': on} if isinstance(on, bool) else {},
                           **({'other_protocol': c['other_protocol']} if isinstance(c.get('other_protocol'), bool) else {}))
                if own:
                    lanes[n] = dict(lanes.get(n) or {}, **own)
        return {c['targets']['set']: ov_lanes.lane_cfg(lanes, c['targets']['set'], d)
                for c in model.get('channels', []) if c.get('role') == 'lane'}

    def lanes_sync(self, model, force=False):
        """The list networks into lane_<set>_n (ONE atomic nft transaction each: flush + add) when the list changed, after
        `lane_refill` s, or forced (a re-created kill switch table); refused entries reported once per list version."""
        model = ov_model.effective(model)  # a12-81: an off lane has no set to fill
        lanes = self.lanes_read(model)
        mem = ov_exec.read_json(self.r('lanefill.json'))
        mem = mem if isinstance(mem, dict) else {}
        now = self.ctx.clock()
        changed = False
        for name, x in sorted(lanes.items()):
            m = mem.get(name) if isinstance(mem.get(name), dict) else {}
            if (x['error'] or x['refused_n']) and m.get('bad') != x['text_hash']:
                self.say(C('OWN-LANE-LIST-BAD'), [['lane', name], ['path', x['path']], ['error', x['error']],
                                                  ['refused', x['refused_n']], ['sample', ','.join(x['refused'][:3])]])
                m['bad'] = x['text_hash']
                changed = True
            if (x['source'] == 'foreign') != bool(m.get('foreign')):  # -81: said once, until it is settled
                m['foreign'] = x['source'] == 'foreign'
                changed = True
                if m['foreign']:
                    self.say(C('OWN-LANE-LIST-FOREIGN'), [['lane', name], ['follows', 'gl']])
            stale = not isinstance(m.get('t'), (int, float)) or now - m['t'] >= self.settings['lane_refill'] or now < m['t']
            if force or m.get('hash') != x['text_hash'] or stale:
                t_f = self.ctx.clock()
                rc, _o, err = self.ctx.run(['nft', '-f', '/dev/stdin'], ov_lanes.nets_fill_text(name, x['nets']))
                self.ptrace('lanefill %s rc=%d ms=%d nets=%d' % (name, rc, (self.ctx.clock() - t_f) * 1000, len(x['nets'])))  # a12-107 probe
                if rc == 0:
                    if m.get('hash') != x['text_hash'] or force:
                        self.say(C('OWN-LANE-FILL'), [['lane', name], ['nets', len(x['nets'])],
                                                      ['domains', len(x['domains'])], ['refused', x['refused_n']]])
                    m.update({'hash': x['text_hash'], 't': now})
                else:
                    self.say(C('OWN-STEP-FAILED'), [['cmd', 'nft lane fill'], ['lane', name], ['err', err.strip()[:80]]])
                    m.pop('hash', None)
                changed = True
            mem[name] = m
        if changed:
            ov_exec.write_json(self.r('lanefill.json'), mem, sync=False)
        return lanes

    def lane_resolver_conf(self, model, lanes=None):
        model = ov_model.effective(model)
        lanes = lanes if lanes is not None else self.lanes_read(model)
        cfgs = self.lanes_cfg(model)
        items = []
        for c in model.get('channels', []):
            if c.get('role') != 'lane':
                continue
            name = c['targets']['set']
            if lanes.get(name, {}).get('domains'):
                items.append({'set': name, 'domains': lanes[name]['domains'], 'servers': cfgs[name]['dns_servers'],
                              'sport': ov_lanes.lane_sport(c['mark'])})
        return ov_lanes.resolver_conf(items, self.settings['lane_dns_port'], self.settings['lane_ttl_min'],
                                      self.settings['lane_ttl_grace'])

    def _lanedns_pid(self):
        try:
            with open(self.r('lanedns.pid')) as f:
                pid = f.read().strip()
            with open('/proc/%s/cmdline' % pid, 'rb') as f:
                return pid if pid.isdigit() and b'ov_lanedns' in f.read() else None
        except OSError:
            return None

    def lanedns_ensure(self, conf):
        """The lane resolver runs while some lane has domains (and the module DNS is on); its configuration file is
        rewritten only when it changed - the resolver re-reads it by itself (no restart)."""
        if not conf['lanes']:
            return self.lanedns_stop()
        self._write_if_changed(self.r('lanedns.json'), json.dumps(conf, sort_keys=True))
        if self._lanedns_pid():
            return True
        exe = [sys.executable or 'python3', os.path.join(HERE, 'ov_lanedns.py')]
        self.ctx.run(['sh', '-c', 'exec "$@" </dev/null >/dev/null 2>&1 &', 'ov'] + exe + ['--ram', self.ram])
        t0 = self.ctx.clock()
        # stage A kernel rerun: a python start under load took > 2 s (pid written later, 080 never logged): wait <= 5 s
        while not self._lanedns_pid() and self.ctx.clock() - t0 < LANEDNS_START_WAIT:
            self.ctx.sleep(0.1)
        if not self._lanedns_pid():
            self.say(C('OWN-LANE-DNS-FAIL'), [['port', conf['port']]])
            return False
        self.say(C('OWN-LANE-DNS-UP'), [['port', conf['port']], ['lanes', ','.join(l['set'] for l in conf['lanes'])],
                                         ['domains', sum(len(l['domains']) for l in conf['lanes'])]])
        self.say(C('OWN-DOH-WARNING'), [['canary', ov_dns.CANARY]])
        return True

    def lanedns_stop(self):
        pid = self._lanedns_pid()
        if pid:
            self.ctx.run(['kill', pid])
        for name in ('lanedns.json', 'lanedns.pid'):
            try:
                os.remove(self.r(name))
            except OSError:
                pass
        return True

    # a12-107 probe (stand -106 29.11: the module's own probe of t1 lost a single answer about every 62 s - 091 / silent misses - while
    # the LAN PC pinged through the same tunnel with 0/60 lost in those seconds; the daemon runs its probes synchronously after its 60-s
    # jobs (product_apply, gl_watch with the family read, lanes_sync) and nothing in the code proves which local event drops or delays the
    # ping): the router-side trace that measures it. The stand creates <ram>/probe-trace.on; the daemon then appends to
    # <ram>/probe-trace.log (tmpfs; PTRACE_MAX bytes, one older copy .1): every loop the durations of its parts (ms), every lane list
    # refill, every probed tunnel (ov_health.trace_probe: each target's exit code / rtt / error line, the verdict, the rx window) and for
    # a failed one the route the kernel picks for the target through the device and the load. Removing the flag stops it and removes
    # both files. Only device names, addresses, numbers and the ping's own error line are written (no secret is ever in them).
    PTRACE_FLAG = 'probe-trace.on'
    PTRACE_LOG = 'probe-trace.log'
    PTRACE_MAX = 262144

    def ptrace_on(self):
        """Once per daemon loop: the flag decides; the trace files go when the flag is gone. -> on"""
        on = os.path.exists(self.r(self.PTRACE_FLAG))
        if not on:
            for name in (self.PTRACE_LOG, self.PTRACE_LOG + '.1'):
                try:
                    os.remove(self.r(name))
                except OSError:
                    pass
        self._ptrace = on
        return on

    def ptrace(self, text):
        """One line `<uptime s> <text>` of the probe trace (nothing when it is off; a full RAM never stops the daemon)."""
        if not self._ptrace:
            return
        f = self.r(self.PTRACE_LOG)
        try:
            if os.path.getsize(f) >= self.PTRACE_MAX:
                os.replace(f, f + '.1')
        except OSError:
            pass
        try:
            with open(f, 'a') as fh:
                fh.write('%.2f %s\n' % (self.ctx.clock(), text))
        except OSError:
            pass

    PING_WHY = re.compile(r'^(?:ping: .*|.*[Uu]nreachable.*|.*[Ii]nvalid.*|.*[Pp]ermitted.*)$', re.M)

    def ptrace_miss(self, tid, dev, targets):
        """The extra line of a failed probe: the route of the first target through `dev` and the load average."""
        ip = targets[0] if targets else None
        route = '-'
        if ip and ov_import.ipv4(ip) and ov_kernel.DEV.match(dev or ''):
            rc, out, err = self.ctx.run(['ip', '-4', 'route', 'get', ip, 'oif', dev])
            route = ov_health.trace_word(((out or '') if rc == 0 else 'rc%d:%s' % (rc, err or '')).strip().split('\n')[0].strip(), 120)
        try:
            with open('/proc/loadavg') as f:
                load = ov_health.trace_word(' '.join(f.read().split()[:3]))
        except OSError:
            load = '-'
        self.ptrace('miss %s route=%s load=%s' % (ov_health.trace_word(tid, 31), route, load))

    def probe_many(self, items):
        """Ф3 (lesson A-5): the probes of ALL tunnels at once (one shell, every ping in the background), so a dead lane
        never delays the pair's detection. items [(tid, dev, timeout, targets)] -> {tid: {'ok', 'rtt'}}. Every token is
        checked (device, address, id), no secret is involved."""
        d = self.r('probe')
        os.makedirs(d, mode=0o700, exist_ok=True)
        jobs, script = [], []
        need = int(self.settings.get('probe_need') or 1)  # a12-110: k of the targets must answer (1 = any, as before)
        many = {}
        for tid, dev, tmo, targets in items:
            if not TOKEN.match(tid or '') or not ov_kernel.DEV.match(dev or ''):
                continue
            many[tid] = len([x for x in targets if ov_import.ipv4(x)][:max(2, need)])
            for i, t in enumerate([x for x in targets if ov_import.ipv4(x)][:max(2, need)]):
                f = os.path.join(d, 'p.%s.%d' % (tid, i))
                jobs.append((tid, i, f))
                script.append('( ping -n -q -c 1 -W %d -I %s %s >%s 2>&1; echo "rc=$?" >>%s ) &' % (int(tmo), dev, t, f, f))
        out = {tid: {'ok': False, 'rtt': None} for tid, _d, _t, _x in items}
        if not script:
            return out
        ans = {}  # a12-110: {tid: [answers, rtt of the first answer]}
        for _tid, _i, f in jobs:
            try:
                os.remove(f)
            except OSError:
                pass
        tmax = max(int(x[2]) for x in items)
        t0 = self.ctx.clock()
        self.ctx.run(['sh', '-c', ' '.join(script) + ' wait'], timeout=tmax + 3)
        self._ptms, self._ptp = (self.ctx.clock() - t0) * 1000, {}  # a12-107 probe: the trace's view (ptrace)
        for tid, i, f in sorted(jobs, key=lambda j: (j[0], j[1])):
            try:
                with open(f) as fh:
                    text = fh.read()
            except OSError:
                text = None
            if self._ptrace:
                rc = re.search(r'rc=([0-9]+)', text or '')
                m = self.RTT.search(text or '')
                why = self.PING_WHY.search(text or '') if not (rc and rc.group(1) == '0') else None
                tg = [x for x in next(it[3] for it in items if it[0] == tid) if ov_import.ipv4(x)][i]
                self._ptp.setdefault(tid, []).append([tg, int(rc.group(1)) if rc else None, float(m.group(1)) if m else None,
                                                      why.group(0) if why else ('nofile' if text is None else None)])
            if text is None or 'rc=0' not in text:
                continue
            m = self.RTT.search(text)
            a = ans.setdefault(tid, [0, float(m.group(1)) if m else None])
            a[0] += 1
        for tid, (n, rtt) in sorted(ans.items()):
            if n >= min(need, many.get(tid) or 1):
                out[tid] = {'ok': True, 'rtt': rtt}
        return out

    def committed(self):
        st = ov_exec.read_json(self.r('state.json'))
        return st.get('desired') if isinstance(st, dict) else None

    def settings_changed(self, model):
        """Only the Ф2 setting parts of a fully committed state (never a closed / half-booted one: the controller's own
        actions bring those up - a re-plan there would wait for a dead carrier every tick)."""
        c, w = self.applied_ref(), self.want(model)  # R18 (Codex 6.3 r18 HIGH-1): compared with the trusted applied state
        if not isinstance(c, dict) or c.get('closed'):
            return False
        # stage A (R10): the tunnel MTU follows the WAN - a changed WAN MTU is applied by one diff plan (no break)
        mtu = [l.get('mtu') for l in c.get('links') or []] != [l['mtu'] for l in w['links']] \
            and len(c.get('links') or []) == len(w['links'])
        if mtu or any(c.get(x) != w.get(x) for x in ('local', 'dns', 'conntrack', 'lanes', 'carry', 'direct')):  # a12-107: + carry
            return True
        # a12-81: the owner's edit changed which tunnels are in the state (a lane on / off, a member without servers): one diff plan,
        # tried at most every OWN_PLAN_EVERY s (never a re-plan every tick of a half-booted state)
        if ov_import.own_of(model).get('edits') is not True or not c.get('links') \
                or sorted(l.get('dev') for l in c['links']) == sorted(l['dev'] for l in w['links']):
            return False
        now = self.ctx.clock()
        if self._own_plan_t is not None and 0 <= now - self._own_plan_t < self.OWN_PLAN_EVERY:
            return False
        self._own_plan_t = now
        return True

    OWN_PLAN_EVERY = 10
    _own_plan_t = None

    def own_async(self, model):
        """a12-81: a plan that follows the owner's edit never waits for a handshake (the carriers do not change in it).
        a12-86: in every other settings plan the lane tunnels never block either (like the enable / boot: ov_model.lane_devs) - a lane
        «Обновить из GL» added while the mode runs is built without waiting for its server; the probes judge it (the golden rule)."""
        return [t['dev'] for t in model['tunnels']] if ov_import.own_of(model).get('edits') is True else ov_model.lane_devs(model)

    # one process at a time changes the kernel (Nano F1-X5: daemon tick vs an owner command) -------------------------
    def lock(self, wait=S.val('plan_lock')):  # a12-73: the safety rule plan_lock of ov_stops
        if self._locked:
            return True
        path = self.r('lock')
        t0 = self.ctx.clock()
        while True:
            try:
                os.mkdir(path, 0o700)
                with open(os.path.join(path, 'pid'), 'w') as f:
                    f.write(str(os.getpid()))
                self._locked = True
                return True
            except FileExistsError:
                try:
                    with open(os.path.join(path, 'pid')) as f:
                        pid = f.read().strip()
                except OSError:
                    pid = ''
                if (pid and not os.path.exists('/proc/' + pid)) or (not pid and self._age(path) > 10):
                    self.lock_break(path, pid)  # the holder is dead: a stale lock never blocks the module
                    continue
                if self.ctx.clock() - t0 >= wait:
                    return False
                self.ctx.sleep(0.2)

    def lock_break(self, path, pid):
        """Fable 22.11 F-L1: an ATOMIC takeover of a stale lock. The lock directory is renamed away (only one breaker
        can rename that directory); the pid inside the renamed one must be the dead holder that was judged, else it
        was a fresh lock taken meanwhile and it is put back. Then mkdir decides between the waiting processes."""
        tmp = '%s.stale.%d.%d' % (path, os.getpid(), int(self.ctx.clock() * 1000))
        try:
            os.rename(path, tmp)
        except OSError:
            return False  # another breaker was first (or the holder released it)
        try:
            with open(os.path.join(tmp, 'pid')) as f:
                now = f.read().strip()
        except OSError:
            now = ''
        if now != pid:
            try:
                os.rename(tmp, path)
            except OSError:
                pass
            return False
        for fn in (lambda: os.remove(os.path.join(tmp, 'pid')), lambda: os.rmdir(tmp)):
            try:
                fn()
            except OSError:
                pass
        return True

    def _age(self, path):
        try:
            return self.ctx.wall() - os.stat(path).st_mtime
        except OSError:
            return 0

    def unlock(self, force=False):
        if not (self._locked or force):
            return
        for fn in (lambda: os.remove(os.path.join(self.r('lock'), 'pid')), lambda: os.rmdir(self.r('lock'))):
            try:
                fn()
            except OSError:
                pass
        self._locked = False

    def converge(self, model, desired, kind='apply', fail_closed=True, async_devs=None, hs=None, ready_add=None):
        """Live kernel -> plan -> executor. -> result dict (code, phase, waited) or None when the kernel is unreadable.
        hs (a12-98) = the handshake wait of this plan instead of the setting handshake_wait (the owner's leave: leave_hs)."""
        if self._daemon:
            self.heartbeat()  # a boot can take a minute (WAN + handshakes): the watchdog must see us alive (F1-X2)
        k = self.kernel(model)
        if k['observed'] is None:
            self.say(k['code'])
            return None
        if k.get('foreign_routes'):  # stage A (№13): never plan over a route that is not ours
            f = k['foreign_routes'][0]
            return self._refuse(C('OWN-ROUTE-FOREIGN'), [['table', f['table']], ['dst', f['dst']], ['dev', f['dev']],
                                                         ['count', len(k['foreign_routes'])]])
        plan = ov_plan.build(desired, k['observed'], fail_closed)
        if ov_plan.check_secrets(plan, self.ctx.secrets) is not None:
            return self._refuse(C('OWN-SECRET-IN-ARGV'), [])
        self._refused = None  # a12-83 R82-07: the refusal is over (a plan is built again)
        if not plan['steps']:
            self._commit_state(desired)
            return {'code': plan['code'], 'phase': 'COMMITTED', 'failed': None, 'waited': [], 'steps': 0}
        res = ov_exec.apply(self.ctx, plan, desired, self.applied_ref(), self.r('journal.json'), kind, fail_closed,  # R16: the trusted prev
                            sync=False, wait_opts={'handshake': hs or self.settings['handshake_wait'], 'async': async_devs or [],
                                                   'ready': list(self._ready if self._ready is not None
                                                                 else self.ready_devs(model, k)) + list(ready_add or [])},
                            model=model)
        res['steps'] = len(plan['steps'])
        ov_exec.loose_rp(self.ctx, [l['dev'] for l in desired['links']])
        res['conntrack'] = [s['argv'][-1] for s in plan['steps'] if s['kind'] == 'cmd' and s['argv'][0] == 'conntrack']
        if res['phase'] == 'COMMITTED':
            self._commit_state(desired)
        elif desired.get('noct') is not True:
            why = ov_exec.ct_load_refused(res.get('failed_cmd'))
            if why is not None:  # a12-89 F88-05: the kernel refused the ct match only at the real load - the same plan once more without it
                self.ct_refused(why)
                return self.converge(model, dict(desired, noct=True), kind, fail_closed, async_devs, hs, ready_add)
        return res

    def ct_refused(self, why):
        """a12-89 (Fable F88-05): `nft -c` took the original-port conntrack match, the real load of the module table refused it (a kernel
        without the match): the same as a refused probe - ct = False kept for the boot (the backend record), VPN-OWN-300 said once, every
        later plan leaves the two rules out; the caller retries its plan without them at once (the table is never left down for it)."""
        self._ct = False
        self.say(C('OWN-DNS-CT-NONE'), [['why', why]])
        rec = ov_exec.read_json(self.r(self.FW_FILE))
        if isinstance(rec, dict) and rec.get('boot') == self.ctx.boot_id():
            ov_exec.write_json(self.r(self.FW_FILE), dict(rec, ct=False), sync=False)

    # a12-83 R82-07 (review -82): a PERMANENT refusal of every plan (a foreign route in our table, a key that would reach a command line)
    # gave «no plan = no verdict» (A81-07): the controller repeated the same switch every tick with a log line per second and the walk
    # never moved on. Now the refusal is said once per REFUSE_HOLD s (retry_in) and no decided plan of the controller is tried meanwhile
    # (refuse_skip: neither executed nor judged - no server is blamed for a local fault); then one attempt checks again.
    REFUSE_HOLD = 60
    _refused = None  # [code, monotonic s of the last refusal said]

    def _refuse(self, code, fields):
        now = self.ctx.clock()
        r = self._refused
        if r is None or r[0] != code or not 0 <= now - r[1] < self.REFUSE_HOLD:
            self._refused = [code, now]
            self.say(code, fields + [['retry_in', self.REFUSE_HOLD]])
        return None

    def refuse_skip(self, model, a):
        """a12-83 R82-07: True = the decided plan `a` (a switch, a WireGuard server change / restart) waits for the refusal hold."""
        if a.get('do') not in ('switch', 'restart', 'server') or (a['do'] != 'switch' and ov_mode.is_ovpn(model, a.get('tunnel'))):
            return False
        r = self._refused
        return r is not None and 0 <= self.ctx.clock() - r[1] < self.REFUSE_HOLD

    def ready_devs(self, model, k):
        """Stage A (T11/T5) for an owner command (no tick ran in this process): devices whose current handshake is <= 180 s
        old - by the daemon's monotonic memory (health.json), else (first sight) by the wall age only while the clock
        is synchronised."""
        hf = ov_exec.read_json(self.r('health.json'))
        peers = ((hf.get('h') or {}).get('peers') or {}) if isinstance(hf, dict) else {}
        now, wall, synced = self.ctx.clock(), self.ctx.wall(), self.clock_synced()
        out = []
        for t in model.get('tunnels', []):
            s = next((x for x in model['servers'] if x['id'] == t['active']), None)
            hs = (k.get('handshakes') or {}).get(t['dev'], {}).get(s['pub']) if s else None
            if not isinstance(hs, int) or hs <= 0:
                continue
            m = peers.get(t['id']) if isinstance(peers.get(t['id']), dict) else {}
            if m.get('pub') == s['pub'] and m.get('hs') == hs and isinstance(m.get('seen'), (int, float)):
                age = now - m['seen']
            elif synced:
                age = wall - hs
            else:
                continue
            if 0 <= age <= ov_health.STALE:
                out.append(t['dev'])
        return out

    OPEN_PHASES = ('APPLYING', 'ROLLING-BACK', 'ROLLBACK-INCOMPLETE')

    def _commit_state(self, desired):
        """the applied state written. a13-137 R14..R16 (Codex 6.3 r14/r15/r16): the journal and state.json never disagree in a way that
        lets an old text vouch: (1) an OPEN plan this commit supersedes (a resume / rollback the kernel already reached: no steps) is
        closed FIRST - phase COMMITTED, its only text the new one - and a journal that cannot be written is removed (never left open);
        (2) state.json; (3) the mark state_written (failing it leaves «COMMITTED, the plan's own text» = the same new text)."""
        a = ov_plan.after(desired)
        path = self.r('journal.json')
        jr = ov_exec.read_json(path)
        if isinstance(jr, dict) and isinstance(jr.get('journal'), dict) and jr['journal'].get('phase') in self.OPEN_PHASES:
            jr = dict(jr, journal=dict(jr['journal'], phase='COMMITTED'), plan={'texts': {'nft:final': a['nft']}, 'steps': []},
                      target=desired, superseded=True, state_written=False)
            try:
                ov_exec.write_json(path, jr, sync=False)
            except OSError:
                jr = None
                try:
                    os.remove(path)
                except OSError:
                    pass
        ov_exec.write_json(self.r('state.json'), {'desired': desired, 'nft': a['nft'], 'peers': a['peers']}, sync=False)
        if isinstance(jr, dict) and jr.get('state_written') is not True:
            jr['state_written'] = True
            try:
                ov_exec.write_json(path, jr, sync=False)
            except OSError:
                pass

    # gate -----------------------------------------------------------------------------------------------------------
    def _read(self, path):
        try:
            with open(path, 'rb') as f:
                return f.read()
        except OSError:
            return None

    def _uci_get(self, key):
        rc, out, _ = self.ctx.run(['uci', '-q', 'get', key])
        return out.strip() if rc == 0 else None

    def _which(self, name):
        for d in os.environ.get('PATH', '/usr/sbin:/usr/bin:/sbin:/bin').split(':'):
            if os.access(os.path.join(d, name), os.X_OK):
                return True
        return False

    def _uci_fact(self, key, name, unread):
        """Fable F-M3: `uci -q get` rc 1 = not set (a read value: None); any other failure = the fact is unread."""
        rc, out, _ = self.ctx.run(['uci', '-q', 'get', key])
        if rc == 0:
            return out.strip()
        if rc != 1 and name not in unread:
            unread.append(name)
        return None

    def _read_fact(self, path, name, unread):
        """Fable F-M3: «no such file» is a read value (None); any other read failure = the fact is unread."""
        try:
            with open(path, 'rb') as f:
                return f.read()
        except FileNotFoundError:
            return None
        except OSError:
            unread.append(name)
            return None

    PRODUCT_RUNTIME, PRODUCT_PERSIST = '/var/run/homensai-vpn', '/etc/homensai-vpn'

    def auto_fact(self, unread):
        """a72c B0: the product's REAL Auto state (ov_gate.auto_running): `ubus call homensai-vpn auto_live`, else the product's own
        state files. Never the uci option `auto_enabled` (the product writes it nowhere). The module never stops Auto itself
        (ARCHITECTURE §6): a running Auto refuses the enable with VPN-OWN-047, the owner presses the product's Stop. Unknown =
        refused too (and an unread fact, so a boot check never hands the mode back because of it)."""
        rc, out, _ = self.ctx.run(['ubus', '-t', '8', 'call', 'homensai-vpn', 'auto_live'])
        live = None
        if rc == 0:
            try:
                live = json.loads(out)
            except ValueError:
                live = None
        files = {'pair': ov_exec.read_json(self.root + self.PRODUCT_RUNTIME + '/pair-auto-control.json'),
                 'legacy': ov_exec.read_json(self.root + self.PRODUCT_RUNTIME + '/auto-control.json'),
                 'stop': ov_exec.read_json(self.root + self.PRODUCT_PERSIST + '/native-stop.json')}
        v = ov_gate.auto_running(live, files)
        if v is None and 'auto_on' not in unread:
            unread.append('auto_on')
        return v

    # A81-09 (Fable review of -81, the race «M2»): the module and the product's Auto Start both checked the other's flag and only then wrote
    # their own - seconds wide in Lua. Now each side writes first and checks after: the module writes mode 'enabling' and then reads the
    # product's Start (its intent files and its claim <product RAM>/auto-claim.json, written by the product BEFORE it reads mode.json and
    # removed after its intent is written: auto_control.own_claim_write / control_request.lua); whoever sees the other backs off. Proof:
    # if both went on, the module's read came before the claim was written, so the product's read of mode.json came after 'enabling'.
    AUTO_CLAIM = 'auto-claim.json'
    CLAIM_TTL = 30  # s of wall time: a claim older than this is stale (with or without a pid)
    CLAIM_CMD = b'homensai-vpn'  # Nano n82mode X1: the command line of the process that holds a claim names the Auto product

    def auto_claimed(self):
        """A81-09: does the product accept (or is it accepting) an Auto Start now? -> '' (no) | 'intent' | 'claim' | 'unread'."""
        rd = lambda path: ov_exec.read_json(self.root + path)  # noqa: E731
        v = ov_gate.auto_running(None, {'pair': rd(self.PRODUCT_RUNTIME + '/pair-auto-control.json'),
                                        'legacy': rd(self.PRODUCT_RUNTIME + '/auto-control.json'),
                                        'stop': rd(self.PRODUCT_PERSIST + '/native-stop.json')})
        if v is None:
            return 'unread'
        if v:
            return 'intent'
        c = rd(self.PRODUCT_RUNTIME + '/' + self.AUTO_CLAIM)
        if c is None:
            return ''
        if not isinstance(c, dict):
            return 'claim'  # closed until proven open
        pid, t = c.get('pid'), c.get('t')
        fresh = isinstance(t, (int, float)) and not isinstance(t, bool) and abs(self.ctx.wall() - t) < self.CLAIM_TTL
        if isinstance(pid, int) and not isinstance(pid, bool):
            # Nano n82mode X1: a claim left by a killed Start whose pid the kernel gave to another process blocked the enable forever;
            # a pid claim counts only while that pid lives, IS the Auto product (its command line) and the claim is younger than the TTL
            try:
                with open('%s/proc/%d/cmdline' % (self.root, pid), 'rb') as f:
                    cmd = f.read(4096)
            except OSError:
                return ''
            return 'claim' if fresh and self.CLAIM_CMD in cmd else ''
        return 'claim' if fresh else ''

    def enable_claim(self, kept):
        """A81-09: mode 'enabling' written, THEN the product's Start checked -> None (the enable goes on) or the code of the back-off
        (VPN-OWN-228: the mode is 'off' again before any change of GL; a copy taken by this enable is spent).
        a12-103 flash: the open record of the enable goes to the flash journal first (the mode file 'enabling' is the boot's intent)."""
        self.tlog_begin('enable', 'enable')
        self.set_mode('enabling')
        try:  # a12-104: the LAN watch of an earlier return ends now (its raise runs only under the lock with the mode off; explicit)
            os.remove(self.r(self.LAN_WATCH_FILE))
        except OSError:
            pass
        race = self.auto_claimed()
        if not race:
            return None
        self.set_mode('off')
        if not kept:
            self.gl_backup_retire()
        return self.say(C('OWN-ENABLE-RACE'), [['auto', race]])

    FW_FILE = 'fw-backend.json'

    def fw_backend(self):
        """a72c B7: 'nft' | 'ipt' | None - the NAT path of the data plane, detected ONCE per boot (the RAM file keeps the answer
        for every process; a failed detection is never kept, the next call asks again). Recorded in the events and the status."""
        if self._fw is not None:
            self._ct_again()
            return self._fw
        rec = ov_exec.read_json(self.r(self.FW_FILE))
        if isinstance(rec, dict) and rec.get('fw') in ('nft', 'ipt') and rec.get('boot') == self.ctx.boot_id():
            self._fw = rec['fw']
            if rec.get('ct') in (True, False):
                self._ct = rec['ct']
            else:  # not known yet (a probe that could not tell, or a record of an older package in this boot): only the ct probe is asked
                self._ct_again()
        else:
            if self._status_only:  # a status poll never probes the kernel (two probes at once would disturb each other)
                return None
            now = self.ctx.clock()
            if self._fw_fail is not None and 0 <= now - self._fw_fail < 30:
                return None  # a failed detection is repeated at most every 30 s (no kernel probe per call)
            res = ov_exec.detect_fw(self.ctx)
            if res['fw'] is None:
                self._fw_fail = now
                self.say(C('OWN-GATE-NO-FW'), [['why', res['why']]])
                return None
            self._fw = res['fw']
            self.say(C('OWN-FW-BACKEND'), [['backend', 'iptables' if self._fw == 'ipt' else 'nft'], ['why', res['why']]])
            ov_exec.write_json(self.r(self.FW_FILE), {'fw': self._fw, 'boot': self.ctx.boot_id(), 'why': res['why']}, sync=False)
            self._ct_again()
        self.ctx.fw = self._fw
        return self._fw

    def _ct_again(self):
        """a12-86 (Nano n85dnsct X1): the conntrack match of the original-port DNS deny, probed apart from the backend while its answer is not
        known. A clear answer is kept in the backend record for the boot (refused = VPN-OWN-300 once, the rules are left out, the post-NAT
        denies stay; the mode goes on). Nano n86dnsct X1: a probe that could not tell (a timeout, a transient error) is NOT kept - asked again
        at most every 30 s, the plans leave the rules out meanwhile. A status poll never probes."""
        if self._ct is not None or self._status_only:
            return
        now = self.ctx.clock()
        if self._ct_fail is not None and 0 <= now - self._ct_fail < 30:
            return
        r = ov_exec.detect_ct(self.ctx)
        if r['ct'] is None:
            self._ct_fail = now
            return
        self._ct = r['ct']
        if not r['ct']:
            self.say(C('OWN-DNS-CT-NONE'), [['why', r['why']]])
        rec = ov_exec.read_json(self.r(self.FW_FILE))
        if isinstance(rec, dict) and rec.get('boot') == self.ctx.boot_id():
            ov_exec.write_json(self.r(self.FW_FILE), dict(rec, ct=self._ct), sync=False)

    def fw_noct(self):
        """a12-86: True = the plans leave the original-port DNS deny out: this nft refuses it, or its probe could not tell yet (retried)."""
        self.fw_backend()
        return self._ct is not True

    SFE_CM = ('fast_classifier', 'shortcut_fe_cm')

    def sfe_fact(self):
        """a12-111 mt6000fit F2 (MT6000 01.12: shortcut_fe + shortcut_fe_ipv6 loaded, NO connection manager, refcount 0): Shortcut-FE
        accelerates - and so bypasses netfilter / ip rule like flow offloading - only through a connection manager (fast_classifier or
        shortcut_fe_cm). A loaded manager (/sys/module/<name>/initstate 'live') -> '1' (offload, VPN-OWN-049); shortcut_fe alone ->
        None (nothing is accelerated). Lua twin: App:sfe_fact."""
        for name in self.SFE_CM:
            try:
                with open('%s/sys/module/%s/initstate' % (self.root or '', name), 'rb') as f:
                    if f.read(16).strip() == b'live':
                        return '1'
            except OSError:
                pass
        return None

    def gate_facts(self):
        unread = []
        init = self._read_fact('/etc/init.d/vpn-client', 'init_sha256', unread)
        jr = ov_exec.read_json(self.r('journal.json'))
        gj = ov_exec.read_json(self.p('gl-journal.json'))
        open_j = any(isinstance(x, dict) and isinstance(x.get('journal'), dict)
                     and x['journal'].get('phase') in ('APPLYING', 'ROLLING-BACK') for x in (jr, gj))
        board = self._read_fact('/tmp/sysinfo/board_name', 'board', unread)
        fw = self._read_fact('/etc/glversion', 'firmware', unread)
        # a12-111 (MT6000-COMPAT-111 3.2, safety «never direct»): + MediaTek HNAT - GL's «Hardware Acceleration» switch writes
        # mtkhnat.global.enable; a bound PPE flow passes netfilter / ip rule / the conntrack flush, exactly like flow offloading.
        # No such option (rc 1: no mtkhnat package) = off; any other read failure = the fact is unread (as for the firewall keys).
        off = [self._uci_fact(k, 'offload', unread)
               for k in ('firewall.@defaults[0].flow_offloading', 'firewall.@defaults[0].flow_offloading_hw', 'mtkhnat.global.enable')]
        off.append(self.sfe_fact())  # a12-111 mt6000fit F2: the software acceleration with a connection manager is offload too
        self._gate_off = off[:2]  # a12-111 stick week 2: the raw flow_offloading values for the acceleration record (VPN-OWN-689)
        if '1' in off and 'offload' in unread:
            unread.remove('offload')  # one key read as on = offload confirmed on
        # a72c B4: ONE source of truth for «full control confirmed» = the module's own settings.json, the file the page's confirm
        # writes (ov_mode.allowed: the setting AND the consent of the current warning text). The uci option the gate read
        # before was written by nobody, so the button «Enable» always ended with VPN-OWN-001.
        if self.settings_bad:  # an unreadable file is not «off»: the fact is unread (the strictest variant keeps running)
            unread.append('setting')
        if self.fw_backend() is None and 'fw' not in unread:
            unread.append('fw')  # Nano a72c X1: a detection that did not finish is no confirmed refusal (a boot check never hands the mode back)
        allowed = self.mode_allowed()['ok']
        # a72c B1: the experiment mark of the phases 1-3 is the owner's confirmation now (the file still counts when it exists)
        return {'setting': 'on' if allowed else None,
                'mark': allowed or ov_exec.ro_exists(self.p('experiment-mark')),
                'board': board.decode().strip() if board else None, 'firmware': fw.decode().strip() if fw else None,
                # -73 indep (full replacement of GL's VPN): GL's VPN service script removed = 'absent' - the hand-off never calls it
                'init_sha256': hashlib.sha256(init).hexdigest() if init is not None else (
                    None if 'init_sha256' in unread else ov_gate.ABSENT),
                'tools': {'wg': self._which('wg'), 'nft': self._which('nft'),
                          'proto': os.path.exists('/lib/netifd/proto/wireguard.sh'),
                          'fw': self.fw_backend() or False},  # False = the detection did not finish (the twin: fwb or false)
                'offload': '1' in off,
                'auto_on': self.auto_fact(unread),
                'journal_open': open_j, 'gl_switching': 'tunnel-switch.sh' in self.gl_failover()['running'],
                'mark_conflict': bool(self.foreign_marks()),
                'unread': sorted(unread)}

    def foreign_marks(self):
        """Stage A (№14): priorities of foreign ip rules matching marks inside our lane mask (pbr & co.)."""
        rc, out, _ = self.ctx.run(['ip', '-j', '-4', 'rule', 'show'])
        return (ov_kernel.foreign_marks(out) or []) if rc == 0 else []

    def clock_synced(self):
        """Stage A (T4): the NTP hotplug (service/homensai-ov-ntp.hotplug) writes <ram>/clock-synced after the first
        stratum/step event; the lab sets the setting clock='trusted'."""
        if self.settings['clock'] == 'trusted' or os.path.exists(self.r('clock-synced')):
            return True
        # a72d O3: GL runs chrony (no sysntpd hotplug event): ask it, at most every CLOCK_EVERY s; no chronyc at all = a plausible wall clock
        now = self.ctx.clock()
        c = getattr(self, '_clk', None)
        if c is not None and 0 <= now - c[0] < self.CLOCK_EVERY:
            return c[1]
        rc, out, _ = self.ctx.run(['chronyc', 'tracking'], timeout=2)
        if rc == 127:
            ok = ov_health.wall_plausible(self.ctx.wall())
        else:
            ok = ov_health.chrony_synced(out) is True if rc == 0 else False
        self._clk = (now, ok)
        return ok

    CLOCK_EVERY = 15

    def default_routes(self):
        """`ip -j -4 route show default` (table main) parsed; None = unreadable."""
        rc, out, _ = self.ctx.run(['ip', '-j', '-4', 'route', 'show', 'default'])
        try:
            return json.loads(out) if rc == 0 else None
        except ValueError:
            return None

    def wan_devs_read(self, routes=None):
        """a12-97 S-01 (lab sec-leaks sl-misconfig-wan): the WAN devices (ov_model.wan_devs: the default routes of main that are not
        ours + the devices of GL's WAN-side interfaces from `ubus call network.interface dump`, or from `uci -q show network` when netifd
        does not answer - S19) -> sorted list. Kept for the whole process (a WAN device that went down stays one); want() drops them from
        local_ifaces / direct_ifaces. Read with the WAN MTU (every 30 s) and by the first want() of the process."""
        if routes is None:
            routes = self.default_routes()
        rc, out, _ = self.ctx.run(['ubus', '-t', '4', 'call', 'network.interface', 'dump'])
        try:
            dump = json.loads(out) if rc == 0 else None
        except ValueError:
            dump = None
        secs = None
        if not (isinstance(dump, dict) and isinstance(dump.get('interface'), list)):
            dump = None
            rc, out, _ = self.ctx.run(['uci', '-q', 'show', 'network'])
            secs = ov_uci.parse_show(out or '')[0] if rc == 0 else None
        self._wan_devs = sorted(set(self._wan_devs) | set(ov_model.wan_devs(routes, dump, secs)))
        self._wan_read = True
        return self._wan_devs

    # a12-107 (stand -106, 29.11: the owner's phone on GL's guest Wi-Fi had no internet - only br-lan went into the tunnels): GL's own
    # network and firewall files, read every time the plan is wanted (no process: two small files); parsed again only when they change
    NET_FILES = ('/etc/config/network', '/etc/config/firewall')
    _nets = None
    _nets_key = None
    _nets_unread = None
    _nets_said = None

    def nets_read(self):
        """a12-107: the LAN-side networks of GL (ov_model.lan_nets of /etc/config/network + /etc/config/firewall) -> list. A network GL
        adds or switches on is in the list at the next read (the tick: within one tick). A file read before that cannot be read now keeps
        the last list (VPN-OWN-412 once; a network outside it stays blocked by hv_ov_out); never read = only br-lan."""
        texts = []
        for path in self.NET_FILES:
            try:
                with open(path, 'rb') as f:
                    texts.append(f.read().decode('utf-8', 'replace'))
            except OSError:
                texts.append(None)
        key = texts + [','.join(self._wan_devs)]
        if self._nets is not None and key == self._nets_key:
            return self._nets
        lost = [self.NET_FILES[i] for i, t in enumerate(texts) if t is None and self._nets_key is not None and self._nets_key[i] is not None]
        if lost:
            if lost != self._nets_unread:
                self.say(C('OWN-NETS-UNREAD'), [['file', ','.join(lost)]])
                self._nets_unread = lost
            return self._nets
        self._nets_unread = None
        net, fw = (ov_uci.parse_file(t)[0] if t is not None else [] for t in texts)
        self._nets = ov_model.lan_nets(net, fw, self._wan_devs)
        self._nets_key = key
        return self._nets

    def net_plan(self):
        """a12-107: the path of every LAN-side network (ov_model.net_plan with the settings net_mode / direct_ifaces)."""
        return ov_model.net_plan(self.nets_read(), self.settings['net_mode'], self.settings['direct_ifaces'], self._wan_devs)

    def nets_note(self):
        """a12-107: the networks and their paths - said once per change (VPN-OWN-410); silent while the router has only br-lan."""
        pl = self.net_plan()
        key = [','.join(pl[k]) or '-' for k in ('carry', 'direct', 'block')]
        if key != self._nets_said:
            if len(pl['nets']) > 1 or self._nets_said is not None:
                self.say(C('OWN-NETS'), [['vpn', ','.join([ov_import.LAN] + pl['carry'])], ['direct', key[1]], ['block', key[2]]])
            self._nets_said = key

    _wan_said = None

    def wan_note(self):
        """a12-97 S-01: a WAN device in local_ifaces / direct_ifaces is skipped (want) - said once per change (VPN-OWN-357)."""
        s = ov_model.wan_skipped(self.settings['local_ifaces'], self.settings['direct_ifaces'], self._wan_devs)
        if s != self._wan_said:
            if s:
                self.say(C('OWN-LOCAL-IS-WAN'), [['local', ','.join(d for k, d in s if k == 'local') or '-'],
                                                 ['direct', ','.join(d for k, d in s if k == 'direct') or '-'],
                                                 ['wan', ','.join(self._wan_devs)]])
            self._wan_said = s

    def wan_mtu_read(self):
        """Stage A (R10): the MTU of the device of main's default route that is not ours (cable / repeater apcli0 /
        PPPoE) -> int | None. Logged when it changes (VPN-OWN-108). a12-97 S-01: the WAN devices are read with it (wan_devs_read)."""
        routes = self.default_routes()
        dev = next((x.get('dev') for x in routes if isinstance(x, dict) and x.get('dst') == 'default'
                    and isinstance(x.get('dev'), str) and not x['dev'].startswith(ov_import.DEV_PREFIX)), None) \
            if isinstance(routes, list) else None
        self.wan_devs_read(routes)
        mtu = None
        if dev and TOKEN.match(dev):
            rc, out, _ = self.ctx.run(['ip', '-j', 'link', 'show', 'dev', dev])
            try:
                v = json.loads(out) if rc == 0 else None
                mtu = v[0].get('mtu') if isinstance(v, list) and v and isinstance(v[0], dict) else None
            except ValueError:
                mtu = None
        mtu = mtu if isinstance(mtu, int) and not isinstance(mtu, bool) else None
        if mtu is not None and mtu != self._wan_mtu:
            self.say(C('OWN-WAN-MTU'), [['dev', dev], ['wan_mtu', mtu], ['tunnel_mtu', mtu - 80]])
        if mtu is not None:
            self._wan_mtu = mtu
        return self._wan_mtu

    # stage Б: the mode setting and the OpenVPN members ------------------------------------------------------------------
    def mode_allowed(self):
        """The product setting (ov_mode.allowed). An unreadable settings file never enables the mode, and never hands a
        running mode back by itself (the strictest variant keeps running, VPN-OWN-103) -> {'ok', 'code', 'bad'}."""
        if self.settings_bad:
            return {'ok': False, 'code': C('OWN-MODE-NOT-ALLOWED'), 'bad': True}
        a = ov_mode.allowed(self.settings)
        a['bad'] = False
        return a

    OVPN_CAPS_FILE = 'ovpn-caps.json'
    OVHOSTS_FILE = 'ovpn-hosts.json'  # a12-95 F95G-06: RAM, {member: {'soft', 'held'}} - the executor's host memory across a daemon restart

    WALK_FILES = ('ctl.json', OVHOSTS_FILE)  # a12-95: the walk memory in RAM (episode starts, blocks, the OpenVPN host memory)

    def walk_clear(self):
        """a12-95 (Fable OG2-03, Nano n95og2): the ONE place that forgets the walk memory when the mode is left (the return to GL, the
        held block confirmed, the blind return, an unknown mode without a GL copy): ctl.json and ovpn-hosts.json (+ the in-memory copy).
        The next enable starts every walk clean - never with the 30-minute holds of the earlier run. a12-96 (Fable OG2-07): the flash copy
        (walk-state.json, walk_forget) goes here too, so every exit from the mode - also «unknown mode, no GL copy» - clears the flash."""
        for name in self.WALK_FILES:
            try:
                os.remove(self.r(name))
            except OSError:
                pass
        self._ovhosts = None
        self.walk_forget()

    def _ovhosts_in(self, tid, t):
        """a12-95 F95G-06 (Fable -95): a NEW executor of member `tid` (a daemon restart, a changed profile) takes the host memory of the
        earlier one from the RAM file (soft = the failures, held = their holds; per server address, the uptime clock of this boot):
        a restart in the middle of a failure episode never makes the tried IPs fresh again (walk_ep, the gap and the account pause
        survive it already). A reboot clears it with the RAM, like the episode itself."""
        if getattr(self, '_ovhosts', None) is None:
            x = ov_exec.read_json(self.r(self.OVHOSTS_FILE))
            self._ovhosts = x if isinstance(x, dict) else {}
        rec = self._ovhosts.get(tid)
        if isinstance(rec, dict):
            st = dict(t.st if isinstance(t.st, dict) else {})
            for k in ('soft', 'held'):
                if isinstance(rec.get(k), dict) and rec[k]:
                    st[k] = rec[k]
            t.st = st

    def _ovhosts_out(self, tid, t):
        """a12-95 F95G-06: the member's host memory after its step - written when it changed (RAM file, no flash wear)."""
        st = t.st if isinstance(t.st, dict) else {}
        rec = {k: st[k] for k in ('soft', 'held') if isinstance(st.get(k), dict) and st[k]}
        if getattr(self, '_ovhosts', None) is None:
            self._ovhosts = {}
        if (self._ovhosts.get(tid) or {}) == rec:
            return
        if rec:
            self._ovhosts[tid] = json.loads(json.dumps(rec))
        else:
            self._ovhosts.pop(tid, None)
        try:
            ov_exec.write_json(self.r(self.OVHOSTS_FILE), self._ovhosts, sync=False)
        except OSError:
            pass
    # -----------------------------------------------------------------------------------------------------------------------------
    # a12-96 (owner 27.11 ~16:40): the walk memory on flash (ov_persist; design the internal design notes). A power
    # cut / reboot / crash never makes the tried servers of a failure episode fresh again, never forgets the holds and the bridge.
    # -----------------------------------------------------------------------------------------------------------------------------
    def walk_restore(self):
        """Once per process, before the first tick (cmd_daemon before the boot, cmd_tick): no RAM controller memory (a boot) -> the flash
        copy on this boot's clock into ctl.json / ovpn-hosts.json (VPN-OWN-333 / 334 / 335). A RAM ctl.json (a daemon restart in the same
        boot) is newer than the flash: nothing is read then (the re-age of an earlier restore of this boot comes from the RAM meta)."""
        if getattr(self, '_wrest', False):
            return None
        self._wrest = True
        if os.path.exists(self.r('ctl.json')):
            meta = ov_exec.read_json(self.r(ov_persist.META))
            if isinstance(meta, dict) and isinstance(meta.get('reage'), dict):
                self._wre = meta['reage']
            return None
        path = self.p(ov_persist.FILE)
        saved = ov_exec.read_json(path)
        if saved is None:
            return None
        now, wall = self.ctx.clock(), self.ctx.wall()
        snap, info = ov_persist.restore(saved, self.ctx.boot_id(), now, wall, self.clock_synced(), self.ctl_cfg())
        code = info.get('code')
        if code == 'OWN-PERSIST-DAMAGED':
            try:  # the damaged copy is kept in RAM for the report; the flash one is replaced by the next write
                with open(path, 'rb') as f:
                    data = f.read(65536)
                with open(self.r(ov_persist.BAD), 'wb') as f:
                    f.write(data)
            except OSError:
                pass
            self._wforeign = True
            return self.say(C(code), [['why', info['why']], ['file', path]])
        if snap is None:  # older than MAX_AGE: nothing of it is valid; the file goes (a later boot without NTP must not take it)
            try:
                os.remove(path)
            except OSError:
                pass
            return self.say(C(code), [['why', info['why']], ['off_s', info.get('off')], ['clock', info.get('clock')]])
        if snap['ctl']:
            ov_exec.write_json(self.r('ctl.json'), snap['ctl'], sync=False)
        if snap['hosts'] and not os.path.exists(self.r(self.OVHOSTS_FILE)):
            ov_exec.write_json(self.r(self.OVHOSTS_FILE), snap['hosts'], sync=False)
            self._ovhosts = None  # read again by the first executor (_ovhosts_in)
        if info['clock'] == 'same-boot':
            self._wsaved = snap
        else:
            self._wforeign = True  # the file is on another boot's clock: written anew at the first tick
        self._wre = info.get('reage')
        if self._wre:
            try:
                ov_exec.write_json(self.r(ov_persist.META), {'reage': self._wre}, sync=False)
            except OSError:
                pass
        return self.say(C(code), [['why', info['why']], ['clock', info['clock']], ['off_s', info.get('off')],
                                  ['episodes', info['episodes']], ['tried', info['tried']], ['held', info['held']],
                                  ['blocked', info['blocked']], ['ntp_later', bool(self._wre)]])

    def walk_reage(self, raw, now, cfg):
        """NTP came after a restore with an unknown power-off gap: the restored values move by the real gap once (VPN-OWN-338; a gap of
        failed_memory or more ends the restored episodes). raw = the RAM ctl dict of this tick (changed in place)."""
        rec = getattr(self, '_wre', None)
        if not rec or not self.clock_synced():
            return raw
        self._wre = None
        try:
            os.remove(self.r(ov_persist.META))
        except OSError:
            pass
        wall = self.ctx.wall()
        hosts = self._walk_hosts()
        _, info = ov_persist.reage({'ctl': raw, 'hosts': hosts}, rec, now, wall, cfg)
        for tid in sorted(getattr(self, '_ov', None) or {}):  # the live executors hold their own copy of the host memory
            t = self._ov[tid]
            if isinstance(t.st, dict):
                view = {'hosts': {tid: {k: t.st[k] for k in ('soft', 'held') if isinstance(t.st.get(k), dict)}}}
                ov_persist.reage(view, rec, now, wall, cfg)
        if hosts:
            try:
                ov_exec.write_json(self.r(self.OVHOSTS_FILE), hosts, sync=False)
            except OSError:
                pass
        self.say(C('OWN-PERSIST-REAGED'), [['off_s', info['off']], ['moved', info['n']], ['episodes_end', info['long']]])
        return raw

    def _walk_hosts(self):
        """The executor's host memory as the daemon keeps it (ovpn-hosts.json read once when no executor did it yet)."""
        if getattr(self, '_ovhosts', None) is None:
            x = ov_exec.read_json(self.r(self.OVHOSTS_FILE))
            self._ovhosts = x if isinstance(x, dict) else {}
        return self._ovhosts

    def walk_wan(self, raw, st, act, now):
        """ROADMAP 11 / Nano a12-95: the WAN-down verdict withdraws the failures marked within WAN_GRACE s before it (VPN-OWN-337); the
        WAN back and a late tick keep the open episodes while the failures count again (ov_persist.keep_episodes)."""
        if raw.get('wan') != 'down' and st.get('wan') == 'down':
            st, sids = ov_persist.withdraw(st, now - ov_persist.WAN_GRACE, now)
            if sids:
                self._wurg = True  # a12-98 (critic A-06): the withdrawal is written at the urgent cadence, never deferred by the WAN-down rule
                self.say(C('OWN-WAN-FAIL-WITHDRAWN'), [['servers', ','.join(sids)], ['seconds', ov_persist.WAN_GRACE]])
        elif raw.get('wan') == 'down' and st.get('wan') == 'up':
            st = ov_persist.keep_episodes(st, now)
        if act.get('code') == C('OWN-TICK-LATE'):
            st = ov_persist.keep_episodes(st, now)
        return st

    def walk_freeze(self, raw, now):
        """While the WAN is down the walk memory does not age (ov_persist.freeze, at most FREEZE_MAX s per outage)."""
        last, self._wlast = getattr(self, '_wlast', None), now
        if raw.get('wan') != 'down':
            self._wfrz = 0
            return raw
        d = now - last if last is not None else 0
        frz = getattr(self, '_wfrz', 0) or 0
        if 0 < d <= 30 and frz + d <= ov_persist.FREEZE_MAX:
            rec = getattr(self, '_wre', None)
            ov_persist.freeze(raw, d, rec)  # Nano n96persist X1: a pending re-age moves with the freeze
            self._wfrz = frz + d
            self._walk_freeze_hosts(raw, d)
            if rec:
                try:
                    ov_exec.write_json(self.r(ov_persist.META), {'reage': rec}, sync=False)
                except OSError:
                    pass
        return raw

    def _walk_freeze_hosts(self, raw, d):
        """a12-96 (review O1-01): the OpenVPN host records (soft / held of every executor and of the RAM host memory) and the WAN-down
        verdict time move d s forward with failed_at / walk_ep - a record before the outage never falls before the moved episode start."""
        if isinstance(raw.get('wan_since'), (int, float)) and not isinstance(raw.get('wan_since'), bool):
            raw['wan_since'] += d

        seen = set()  # the executor's soft / held may be the very dicts of the RAM host memory (_ovhosts_in): each moved once

        def move(st):
            if not isinstance(st, dict):
                return
            soft, held = st.get('soft'), st.get('held')
            if isinstance(soft, dict) and id(soft) not in seen:
                seen.add(id(soft))
                for r in soft.values():
                    if isinstance(r, list) and len(r) == 2 and isinstance(r[1], (int, float)) and id(r) not in seen:
                        seen.add(id(r))
                        r[1] += d
            if isinstance(held, dict) and id(held) not in seen:
                seen.add(id(held))
                for h, v in list(held.items()):
                    if isinstance(v, (int, float)) and not isinstance(v, bool):
                        held[h] = v + d
        for t in (getattr(self, '_ov', None) or {}).values():
            move(t.st)
        cache = getattr(self, '_ovhosts', None)
        if cache is None:
            x = ov_exec.read_json(self.r(self.OVHOSTS_FILE))
            cache = x if isinstance(x, dict) else {}
        for tid in sorted(cache):
            move(cache[tid])
        self._ovhosts = cache
        if cache:
            try:
                ov_exec.write_json(self.r(self.OVHOSTS_FILE), cache, sync=False)
            except OSError:
                pass

    def walk_save(self, st, now):
        """The persisted part changed -> <conf>/walk-state.json (fsync), at the cadence of ov_persist.due (VPN-OWN-336 when it fails)."""
        if not getattr(self, '_wsinit', False):
            self._wsinit = True
            self._wt, self._wn = None, []
            if not hasattr(self, '_wsaved') and not getattr(self, '_wforeign', False):
                x = ov_exec.read_json(self.p(ov_persist.FILE))
                if x is not None and (ov_persist.valid(x) or x.get('boot') != self.ctx.boot_id()):
                    self._wforeign = True  # another boot's / a damaged file: replaced at once
                elif isinstance(x, dict):
                    self._wsaved = {'ctl': x['ctl'], 'hosts': x.get('hosts') or {}}
        snap = ov_persist.snapshot(st, self._walk_hosts())
        kind = ov_persist.change(getattr(self, '_wsaved', None), snap)
        if kind is None:
            self._wurg = False  # a12-98 A-06: the flash copy already holds the withdrawal
        if kind is not None and st.get('wan') == 'down' and not getattr(self, '_wurg', False):
            kind = 'idle'  # nothing is judged while the WAN is down: only the freeze moves times - lazily (a12-98 A-06: never a withdrawal)
        elif getattr(self, '_wurg', False) and kind is not None:
            kind = 'fail' if kind == 'fail' else 'urgent'  # a12-108: a newly tried server keeps its own cadence (ov_persist.gap)
        if getattr(self, '_wforeign', False):
            kind = kind or 'normal'
        if not ov_persist.due(self._wt, kind, self._wn, now):
            return
        self._wt = now
        try:
            ov_exec.write_json(self.p(ov_persist.FILE), ov_persist.file(snap, self.ctx.boot_id(), now, self.ctx.wall(),
                                                                        self.clock_synced(), ov_persist.used(st, now),
                                                                        getattr(self, '_wre', None)), sync=True)  # a12-97 A-02; a12-98 A-04
        except OSError as e:
            if not getattr(self, '_wfail', False):
                self._wfail = True
                self.say(C('OWN-PERSIST-WRITE-FAILED'), [['error', type(e).__name__], ['retry_s', ov_persist.gap(kind, self._wn, now)]])
            return
        self._wfail, self._wforeign, self._wsaved, self._wurg = False, False, snap, False
        self._wn = [t for t in self._wn if 0 <= now - t < 3600] + [now]

    def walk_forget(self):
        """The return to GL is complete: the walk memory of the module goes with it (a later enable starts clean)."""
        for path in (self.p(ov_persist.FILE), self.r(ov_persist.META)):
            try:
                os.remove(path)
            except OSError:
                pass
        self._wsaved, self._wre, self._wforeign = {'ctl': {}, 'hosts': {}}, None, False

    CAPS_RETRY = 600

    def ovpn_caps(self, fresh=False):
        """a12-73: how this router's openvpn runs (ov_ovrun.caps: GL 4.11 openvpn 2.6.12 has no management interface) ->
        {'launch': 'mgmt' | 'nomgmt' | None (cannot run at all), 'run', 'mgmt', 'why', 'version'} or None (a status poll).
        Probed once per boot (the RAM file keeps it for every process) and again at every import (fresh); VPN-OWN-168 names the
        launch, VPN-OWN-167 a binary that cannot run. Nano a73 p2 X1: every call reads the RAM file again (an import after
        openvpn was repaired rewrites it, the daemon follows at its next tick); «cannot run» is probed again after CAPS_RETRY s."""
        rec = ov_exec.read_json(self.r(self.OVPN_CAPS_FILE))
        if not fresh and isinstance(rec, dict) and rec.get('boot') == self.ctx.boot_id() \
                and rec.get('launch') in ('mgmt', 'nomgmt', None) and isinstance(rec.get('run'), bool) \
                and (rec.get('launch') is not None or self._status_only or not isinstance(rec.get('t'), (int, float))
                     or 0 <= self.ctx.clock() - rec['t'] < self.CAPS_RETRY):
            self._ovcaps = rec
            return rec
        if self._status_only:
            return None
        import ov_ovrun  # lazily: a model without OpenVPN never loads the executor

        def run(argv):
            rc, out, err = self.ctx.run(argv)
            return rc, (out or '') + (err or '')
        c = ov_ovrun.caps(run, self.r('ovpn') + '/probe')
        c['boot'], c['t'] = self.ctx.boot_id(), self.ctx.clock()
        ov_exec.write_json(self.r(self.OVPN_CAPS_FILE), c, sync=False)
        if c['launch'] is not None:
            self.say(C('OWN-OVPN-LAUNCH'), [['management', 'yes' if c['launch'] == 'mgmt' else 'no'],
                                           ['version', c.get('version') or '-']])
        else:
            self.say(C('OWN-OVPN-UNRUNNABLE'), [['why', c['why']], ['version', c.get('version') or '-']])
        self._ovcaps = c
        return c

    def ovpn_addr(self, model):
        if not ov_mode.ovpn_members(model):
            return {}
        rc, out, _ = self.ctx.run(['ip', '-j', '-4', 'addr', 'show'])
        return ov_mode.ovpn_addr(out) if rc == 0 else {}

    def _ovlog(self, code, fields):
        if code:
            t = self._ov.get(fields.get('tunnel')) if code == C('OWN-OVPN-HOST-TRY') else None
            if t is not None:
                # a12-95 (kernel lab ovgolden-d, Lua -94: a stop between this line and the step's end tried the host again after the
                # restart): the host memory is on disk BEFORE the attempt's line
                self._ovhosts_out(fields['tunnel'], t)
            ov_ovprobed.login(self, code, fields)  # a12-111 ovprobe: a real login succeeded -> the key calibration of that host
            self.say(code, sorted([k, v] for k, v in fields.items()))

    def _ovlogin_keep(self):
        return ov_ovpn.login_keep(self.settings['ovpn'])  # Fable a1279 L5: the window of the setting ovpn.login_window

    def _ovlogins_in(self, t, now):
        """Fable a1279 H3: the login pace (ovpn_login_pace, VPN-OWN-174) counts the logins of the ACCOUNT, not of one member: every
        OpenVPN member (the pair, a lane) gets the one list before its step, and it survives a daemon restart, «Обновить из GL» and
        (F79-6) a reboot. <conf>/ovpn-logins.json = ov_ovpn.logins_file: UPTIME seconds + the boot they belong to."""
        # a12-111 (c, spec 1.3): ONE list per PROVIDER account ('main' = the main provider; ovpn-logins.json v2 when another one logged in,
        # an old v1 file = the main provider's list): a refusal / the pace of Proton never pauses NordVPN and back (G23)
        key = self._ovkey(t)
        acc = getattr(self, '_ovacc', None)
        if acc is None:
            acc = self._ovacc = {}
            if getattr(self, '_ovlg', None) is not None:  # set before (a test): the main account's list
                acc['main'] = [self._ovlg, getattr(self, '_ovlg_t', None), self._ovmarks]
            else:
                saved = ov_exec.read_json(self.p('ovpn-logins.json'))
                docs = ov_prov.logins_split(saved, 'main') if isinstance(saved, dict) else {'main': saved}  # the bare list of -79 = the main one
                for name in sorted(docs):
                    lg0, same = ov_ovpn.logins_load(docs[name], self.ctx.boot_id(), now, self._ovlogin_keep())
                    acc[name] = [lg0, docs[name].get('t') if same else None, ov_ovpn.marks_load(docs[name], self.ctx.boot_id(), now)]
        lg, self._ovlg_t, self._ovmarks = acc.get(key) or [[], None, {}]
        self._ovlg = sorted(x for x in lg if 0 <= now - x < self._ovlogin_keep())
        acc[key] = [self._ovlg, self._ovlg_t, self._ovmarks]
        st = dict(t.st if isinstance(t.st, dict) else {}, logins=list(self._ovlg))
        for k in ('last', 'unclean'):  # a12-82: the ACCOUNT's anchors (every member, the pair and the lanes, shares them)
            st.pop(k, None)
            if k in self._ovmarks:
                st[k] = self._ovmarks[k]
        st.pop('closed', None)
        c = self._ovclosed_get(key, now)  # a12-111 sessgap: the exit of the account's last OpenVPN process (RAM only)
        if c is not None:
            st['closed'] = c
        st.pop('glcool', None)
        g = self._glcool_now(now)  # a12-97 C1/C2: the hosts GL's OpenVPN client just left (every member, the pair and the lanes)
        if g is not None:
            st['glcool'] = g
        st.pop('linger', None)
        if self._linger is not None:  # a12-103: the account's one retry after a boot that interrupted our session
            st['linger'] = dict(self._linger)
        t.st = st

    def _ovlogins_out(self, t, now):
        """Fable a1279 H3: the member's step may have logged in - the account list follows it (written on a new login; F79-6: logins of
        an earlier boot (<= 0 on this boot's clock) are written again every SAVE_EVERY s: repeated reboots never restart their wait)."""
        st = t.st if isinstance(t.st, dict) else {}
        self._ovclosed_out(t)  # a12-111 sessgap: an exit of the step (RAM only, never in ovpn-logins.json)
        lg = ov_ovpn.linger_norm(st.get('linger'))
        if lg is not None and lg['used'] and self._linger is not None and not self._linger.get('used'):
            self._linger = dict(self._linger, used=True)  # a12-103: the one retry is spent for the whole account
            try:
                ov_exec.write_json(self.r(self.LINGER_FILE), self._linger, sync=False)
            except OSError:
                pass
        key = self._ovkey(t)  # a12-111 (c): this member's provider account
        acc = getattr(self, '_ovacc', None)
        if isinstance(acc, dict) and key in acc:
            self._ovlg, self._ovlg_t, self._ovmarks = acc[key]
        got = st.get('logins') if isinstance(st.get('logins'), list) else []
        new = sorted(x for x in got if isinstance(x, (int, float)) and not isinstance(x, bool) and 0 <= now - x < self._ovlogin_keep())
        # a12-82: the member's step got the account's anchors in _ovlogins_in and may only have moved them (a start, an unclean end, a start
        # that never spawned) - its values are the account's now (the steps of the members never overlap)
        marks = {k: st[k] for k in ('last', 'unclean') if isinstance(st.get(k), (int, float)) and not isinstance(st.get(k), bool)}
        again = (any(x <= 0 for x in new) or any(v <= 0 for v in marks.values())) and \
            (self._ovlg_t is None or now - self._ovlg_t >= ov_ovpn.SAVE_EVERY)
        if new == self._ovlg and marks == self._ovmarks and not again:
            return
        self._ovlg, self._ovlg_t, self._ovmarks = new, now, marks
        acc = getattr(self, '_ovacc', None)
        acc = acc if isinstance(acc, dict) else {}
        acc[key] = [new, now, marks]
        self._ovacc = acc
        docs = {k: ov_ovpn.logins_file(v[0], self.ctx.boot_id(), now, v[2]) for k, v in acc.items()}
        out = docs['main'] if set(docs) == {'main'} else ov_prov.logins_join(docs, self.ctx.boot_id(), now)  # v1 while only the main one
        try:
            ov_exec.write_json(self.p('ovpn-logins.json'), out, sync=True)
        except OSError:
            pass

    def ovpn_flight(self):
        """Fable P6 (G11.3 / 561): ({member: True} of an executor connecting now - in flight even when it began on its own,
        {member: the host attempts of its current failure episode}). Lua twin: App:ovpn_flight."""
        busy = {tid: True for tid in sorted(self._ov) if getattr(self._ov[tid], 'job', None) is not None}
        tried = {}
        for tid in sorted(self._ov):
            a = getattr(self._ov[tid], 'att', None)
            if isinstance(a, list) and len(a) > 1 and a[0] == self._ov[tid].ep and isinstance(a[1], int) and a[1] > 0:
                tried[tid] = a[1]
        return busy, tried

    CLOSED_FILE = 'ovpn-closed.json'

    def _ovclosed_get(self, key, now=None):
        """a12-111 sessgap (owner 01.12): the exit time of the last OpenVPN process of provider account `key` (the module clock) or None. Kept
        in RAM only (<ram>/ovpn-closed.json: a daemon restart of the same boot keeps it, a boot forgets it - no flash wear)."""
        d = getattr(self, '_ovclosed', None)
        if d is None:
            d = self._ovclosed = {}
            saved = ov_exec.read_json(self.r(self.CLOSED_FILE))
            if isinstance(saved, dict) and saved.get('boot') == self.ctx.boot_id() and isinstance(saved.get('closed'), dict):
                for k, v in saved['closed'].items():
                    if isinstance(k, str) and isinstance(v, (int, float)) and not isinstance(v, bool):
                        d[k] = v
        v = d.get(key)
        return v if v is not None and (now is None or v - now < 3600) else None

    def _ovclosed_out(self, t):
        """a12-111 sessgap: a member's step / stop moved its account's session-gap anchor (t.st 'closed', ov_ovrun.Tunnel._closed) - the
        account keeps the latest exit (every member of the account, the pair, the lanes and the reserve, shares it); RAM file only."""
        st = t.st if isinstance(getattr(t, 'st', None), dict) else {}
        v = st.get('closed')
        if not isinstance(v, (int, float)) or isinstance(v, bool):
            return
        key = self._ovkey(t)
        old = self._ovclosed_get(key)
        if old is not None and v <= old:
            return
        self._ovclosed[key] = v
        try:
            ov_exec.write_json(self.r(self.CLOSED_FILE), {'boot': self.ctx.boot_id(), 'closed': dict(self._ovclosed)}, sync=False)
        except OSError:
            pass

    def _ovdown(self, t, now):
        """a12-111 sessgap: a member's processes stop (t.down) - their exits are the account's session-gap anchor."""
        t.down(now)
        self._ovclosed_out(t)

    def _ovkey(self, t):
        """a12-111 (c): the provider account of an OpenVPN member's logins: 'main' (the main provider - every GL profile) or the name of
        another provider its entry names (a profile of the reserve added on the page)."""
        e = t.entry if isinstance(getattr(t, 'entry', None), dict) else {}
        p = e.get('provider') if isinstance(e.get('provider'), str) else ov_ovpn.provider_of_entry(e)['id']  # step 3: the profile / host names
        prim = getattr(self, '_prov_primary', None)
        return p if isinstance(p, str) and p in ov_prov.NAMES and p not in ('other', prim) and prim is not None else 'main'

    def ovpn_acct_ids(self):
        """a12-111 onesession: {profile: 'a<N>'} - the same N = the same OpenVPN account (login); the login itself never leaves."""
        sec = self.ctx.secrets if isinstance(self.ctx.secrets, dict) else {}
        keys, out = {}, {}
        for k in sorted(sec):
            if k.startswith('ovpn:') and isinstance(sec[k], dict):
                u = self._ovacct_key(k[5:])
                keys.setdefault(u, 'a%d' % (len(keys) + 1))
                out[k[5:]] = keys[u]
        return out

    def _ovacct_key(self, tid):
        """The provider account of a member = the login of its profile (kept in RAM only; '' = unknown)."""
        sec = self.ctx.secrets.get('ovpn:' + tid) if isinstance(self.ctx.secrets, dict) else None
        u = sec.get('user') if isinstance(sec, dict) else None
        return u if isinstance(u, str) else ''

    def _ovacct_in(self, tid, t, now):
        """a12-80: the login pause after AUTH_FAILED (ovpn_auth_pause) is the ACCOUNT's, not the member's - every member of the account
        (the pair, a lane) gets the one row before its step. It survives a daemon restart (Fable FR73 #4: a restart never sends the
        refused login again at once) and a reboot (F79-6)."""
        if getattr(self, '_ovacct', None) is None:
            saved = ov_exec.read_json(self.p('ovpn-acct.json'))
            rows, same = ov_ovpn.accounts_load(saved, self.ctx.boot_id(), now, self.settings['ovpn'])
            self._ovacct, self._ovacct_names = {}, {}
            for name in sorted(rows):
                k = self._ovacct_key(name)
                if k not in self._ovacct or self._ovacct[k]['until'] < rows[name]['until']:
                    self._ovacct[k], self._ovacct_names[k] = rows[name], name
            self._ovacct_file = rows if same else None if rows else {}  # the live rows of the file (None = write it anew)
            self._ovacct_t = saved['t'] if same else None
        t.st = dict(t.st if isinstance(t.st, dict) else {}, account=ov_ovpn.account_row({'account': self._ovacct.get(self._ovacct_key(tid))}))
        # a12-111 (BACKLOG-110 item 28): the provider profile of the member's account - its login pace over the module's settings the owner
        # did not set (ov_ovpn.account_cfg) and its limit of simultaneous sessions (the OTHER members of the same account that hold or open
        # a process; VPN-OWN-583). NOTE: the login list of the pace is still the module's one list (every account counts every login).
        sec = self.ctx.secrets.get('ovpn:' + tid) if isinstance(self.ctx.secrets, dict) else None
        lim = ov_ovpn.limits(ov_ovpn.provider_of_entry(getattr(t, 'entry', None), sec.get('ca') if isinstance(sec, dict) else None))
        t.cfg = ov_ovpn.account_cfg(dict(self.settings['ovpn'], stops=self.settings['stops']), lim)
        key = self._ovacct_key(tid)
        t.acct = {'max': ov_ovpn.account_sessions(getattr(t, 'entry', None), sec.get('ca') if isinstance(sec, dict) else None,
                                                  self.settings['ovpn'])[0], 'open': sum(1 for k, o in self._ov.items() if k != tid and self._ovacct_key(k) == key and (
            getattr(o, 'dev', None) is not None or getattr(o, 'job', None) is not None)),
            'slot': (getattr(self, '_ovslot', None) or {}).get(tid, True)}  # a12-111 onesession: the session plan's word

    # a12-111 onesession (owner 01.12 ~11:00, the stand: a second persistent OpenVPN session of the same NordVPN account made AUTH_FAILED already
    # on the 2nd login): the OpenVPN sessions per account (the provider table ov_ovpn.PROVIDERS; rc4 owner 02.12: NordVPN 2 / Proton Free 1 / unknown 2),
    # module-wide. The pair's carrier first, then the lanes' carriers, then the spares (ov_ovpn.session_plan); a member without a place holds
    # no session - a spare's liveness then comes from the probe without a login (facts['ovprobe'], a12-111 ovprobe), and it logs in only when
    # it must carry: its channel's carrier is dead and the controller starts it (a CLAIM, CLAIM_TTL s) or it became the carrier - break-before-
    # make: the lower member gives its session back first (VPN-OWN-583 step=release); a start without a place waits (VPN-OWN-583).
    CLAIM_TTL = 300

    def ovpn_slots(self, model, now):
        """-> {member: may hold / open a session} for every OpenVPN member of the channels (also kept in self._ovslot). Lua: App:ovpn_slots."""
        ents = {e['id']: e for e in ov_mode.ovpn_members(model)}
        rank, chans = {}, {}
        for c in model.get('channels') or []:
            pair = c.get('role') == 'pair'
            for tid in c.get('members') or []:
                if tid not in ents:
                    continue
                cl = self._ovclaim.get(tid)
                claim = isinstance(cl, list) and len(cl) == 2 and cl[1] == c.get('id') and 0 <= now - cl[0] < self.CLAIM_TTL
                fl = getattr(self, '_ovfails', None) or {}
                fv = fl.get(c.get('active'))
                if claim and c.get('active') != tid and isinstance(fv, (int, float)) and not isinstance(fv, bool) and fv == 0:
                    # walkfix R1 (cross A on B): the channel's carrier answers again (the LAN went back) - the claim is over at once, the
                    # lane takes its session back now (not after CLAIM_TTL); while the pair is dark or carries on the member it stays
                    claim = False
                    self._ovclaim.pop(tid, None)
                carry = c.get('active') == tid or claim
                r = (ov_ovpn.RANK_PAIR if pair else ov_ovpn.RANK_LANE) if carry else (ov_ovpn.RANK_PAIR_SPARE if pair else ov_ovpn.RANK_LANE_SPARE)
                rank[tid] = min(rank.get(tid, 9), r)
                if carry:
                    chans.setdefault(tid, []).append(c.get('id'))  # the channels that want this member as their OpenVPN carrier
        self._ovclaim = {k: v for k, v in self._ovclaim.items() if k in rank and isinstance(v, list) and 0 <= now - v[0] < self.CLAIM_TTL}
        rows = []
        for tid in sorted(rank):
            sec = self.ctx.secrets.get('ovpn:' + tid) if isinstance(self.ctx.secrets, dict) else None
            n, _by = ov_ovpn.account_sessions(ents[tid], sec.get('ca') if isinstance(sec, dict) else None, self.settings['ovpn'])
            t = self._ov.get(tid)
            rows.append({'tid': tid, 'key': self._ovacct_key(tid), 'max': n, 'rank': rank[tid],
                         'holds': t is not None and (t.dev is not None or t.job is not None)})
        self._ovslot = ov_ovpn.session_plan(rows)
        self._ovrank = rank
        self.ovpn_need(rows, chans)
        return self._ovslot

    def ovpn_need(self, rows, chans):
        """a12-111 onesession (owner 01.12 ~12:45, multi-lane): per account N = the channels that want an OpenVPN carrier of it (the pair + each
        lane carrying over OpenVPN; a spare needs none - the probe), M = the sessions allowed. N > M: the lower lines wait (VPN-OWN-583) and
        VPN-OWN-587 is said once per change (Telegram); never a raised limit. <ram>/ovpn-need.json {member: {need, allowed, wait: [lines]}}
        feeds the page. Lua twin: App:ovpn_need."""
        need, allow, wait, tids = {}, {}, {}, {}
        for r in rows:
            k = r['key']
            tids.setdefault(k, []).append(r['tid'])
            allow[k] = max(allow.get(k, 0), r['max'] if isinstance(r['max'], int) else 0)
            need[k] = need.get(k, 0) + len(chans.get(r['tid']) or [])
            if self._ovslot.get(r['tid']) is False:
                wait.setdefault(k, []).extend(chans.get(r['tid']) or [])
        said = getattr(self, '_ovneed_said', None) or {}
        out = {}
        for k in sorted(tids):
            w = sorted(set(wait.get(k) or []))
            for tid in tids[k]:
                out[tid] = {'need': need.get(k, 0), 'allowed': allow.get(k, 0), 'wait': w}
            sig = [need.get(k, 0), allow.get(k, 0), w] if need.get(k, 0) > allow.get(k, 0) else None
            if sig is not None and said.get(k) != sig:
                self.say(C('OWN-OVPN-SESSIONS-NEED'), [['need', sig[0]], ['allowed', sig[1]], ['lines', ','.join(w) or '-'],
                                                        ['tunnels', ','.join(sorted(tids[k]))], ['reason', 'need%d-allowed%d' % (sig[0], sig[1])]])
            said[k] = sig
        self._ovneed_said = {k: v for k, v in said.items() if k in tids}
        if out != getattr(self, '_ovneed', None):
            self._ovneed = out
            try:
                ov_exec.write_json(self.r('ovpn-need.json'), out, sync=False)
            except OSError:
                pass

    def ovpn_release(self, model, now):
        """Break-before-make: every member the plan left without a place gives its session back (stopped; said VPN-OWN-583 step=release)."""
        for tid in sorted(self._ovslot):
            t = self._ov.get(tid)
            if self._ovslot[tid] is False and t is not None and (t.dev is not None or t.job is not None):
                self._ovdown(t, now)  # Fable stage 6 M-2: the release is a close too - the session gap (586) counts from it
                self._ovjob.pop(tid, None)
                self._ovcheck[tid] = {'dev': None, 'verdict': 'held', 'code': C('OWN-OVPN-ACCT-SESSIONS'), 'connecting': False}
                self.say(C('OWN-OVPN-ACCT-SESSIONS'), [['tunnel', tid], ['step', 'release'], ['rank', self._ovrank.get(tid)]])

    def ovpn_claim(self, tid, st, cfg, model, now):
        """The controller starts member tid: when the carrier of one of its channels is dead it must carry there - it claims that channel's
        rank for CLAIM_TTL s (the plan then gives it the account's session; the lower member gives its own back first)."""
        need = (cfg or {}).get('fails_needed') if isinstance((cfg or {}).get('fails_needed'), int) else 2
        fails = st.get('fails') if isinstance(st, dict) and isinstance(st.get('fails'), dict) else {}
        for c in (model or {}).get('channels') or []:
            if tid in (c.get('members') or []) and c.get('active') != tid and int(fails.get(c.get('active')) or 0) >= need:
                self._ovclaim[tid] = [now, c.get('id')]
                return True
        return False

    # Fable stage 6 B-1: a spare without the account's session waits this many ovpn_probe_every periods for a probe verdict
    UNJUDGED_PERIODS = 2

    def ovpn_unjudged(self, tid, now):
        """Fable stage 6 B-1 (blocker): a spare without the account's session and without a fresh probe answer used to be left out of the
        controller's tick for good (skip): never dead, so never walked after the carrier died, never `exhausted` (no 561 / Proton / GL) -
        when the probe is off, its profile calibrated 'bad', without a static key, or its helper does not start. -> True = judge it now as
        NOT alive (the controller then claims the session for it and a real login decides): at once with the probe off, else after
        UNJUDGED_PERIODS x ovpn_probe_every s (120 s by default) without a verdict."""
        since = self._ovnull.setdefault(tid, now)
        if self.settings.get('ovpn_probe') == 0:
            return True
        every = self.settings.get('ovpn_probe_every')
        every = every if isinstance(every, int) and every > 0 else 60
        return now - since >= self.UNJUDGED_PERIODS * every

    def ovpn_held(self, tid, e, now):
        """A spare without a session: its liveness from the probe without a login (ovprobe facts of the last tick, fresh ones only) -> True /
        False / None (not known: the controller gets no verdict for it this tick)."""
        fx = self._ovprobe_seen if isinstance(self._ovprobe_seen, dict) else {}
        fresh = self.settings.get('ovpn_probe_fresh') if isinstance(self.settings.get('ovpn_probe_fresh'), int) else 600
        # walkfix (Fable stage 7 #3, the residual R1 loop: the pair's WireGuard dead, a lane holds the account's session, the logins fail
        # while the probe answers): a probe answer is no carrier when the account's login pause runs (AUTH) or the host refused a REAL login
        # within HELD_VOID s - else the member read «alive by the probe» / «dead by its process» in turn, the all-dead clock kept starting
        # anew and the reserve provider (561) never came
        t = self._ov.get(tid)
        tst = t.st if t is not None and isinstance(getattr(t, 'st', None), dict) else {}
        acct = tst.get('account') if isinstance(tst.get('account'), dict) else {}
        if isinstance(acct.get('until'), (int, float)) and now < acct['until']:
            return False
        got = []
        for s in e.get('servers') or []:
            if isinstance(s, dict) and ov_ovprof.host_ok(e, s) and isinstance(fx.get(s.get('host')), dict):
                # a13-137 C10 (Codex 12.12): ONE reader of the probe (ov_ovprof.probe_alive): the record counts only for this row's
                # port + protocol and only while younger than `fresh` (the walk's boundary; was: any port / protocol of the IP, <= fresh)
                v = ov_ovprof.probe_alive(s, fx[s['host']], now, fresh)
                if v is not None:
                    fa = ov_ovpn.failed_at(tst, s['host'])
                    void = isinstance(fa, (int, float)) and fa != 0 and 0 <= now - fa < self.HELD_VOID
                    got.append(v and not void)
        if any(got):
            return True
        return False if got else None

    HELD_VOID = 900  # walkfix (Fable 7 #3): s a real login failure on a host voids its probe answers for the held verdict

    def _ovacct_out(self, tid, t, now, t0=None):
        """The member's step may have been refused / accepted: the account's row follows it. A success of a login that began (t0) before
        the last refusal says nothing about the refusal - the pause stays. The file holds the live pauses only, written on a change and
        (F79-6) every SAVE_EVERY s while one lives: a reboot never restarts a pause."""
        key = self._ovacct_key(tid)
        cur, new = self._ovacct.get(key) or ov_ovpn.account_row({}), ov_ovpn.account_row(t.st)
        stale = new['until'] is None and cur['until'] is not None and cur['until'] > now and t0 is not None \
            and cur['last'] is not None and t0 < cur['last']
        if new != cur and not stale:
            self._ovacct[key] = new
            names = sorted(k[5:] for k in self.ctx.secrets if k.startswith('ovpn:') and self._ovacct_key(k[5:]) == key) \
                if isinstance(self.ctx.secrets, dict) else []
            self._ovacct_names[key] = names[0] if names else tid
        out = {self._ovacct_names[k]: v for k, v in self._ovacct.items() if v['until'] is not None and v['until'] > now}
        if out == self._ovacct_file and not (out and (self._ovacct_t is None or now - self._ovacct_t >= ov_ovpn.SAVE_EVERY)):
            return
        self._ovacct_file, self._ovacct_t = out, now
        try:
            ov_exec.write_json(self.p('ovpn-acct.json'), ov_ovpn.accounts_file(out, self.ctx.boot_id(), now), sync=True)
        except OSError:
            pass

    def _ov_step(self, tid, t, now, fn):
        """One step of a member (a start, a poll, a rotation, a check) inside the account's login list and pause. Nano X1: an error in
        the step never loses the login it already made (procd restarts the daemon, which would log in over the pace)."""
        self._ovlogins_in(t, now)
        self._ovacct_in(tid, t, now)
        job = getattr(t, 'job', None)
        t0 = job.get('t0') if isinstance(job, dict) else None
        try:
            return fn()
        finally:
            self._ovlogins_out(t, now)
            self._ovacct_out(tid, t, now, t0)

    def ovpn_probe(self, model, now):
        """Every OpenVPN member of a channel gets a Tunnel: a member without a process is started (the hot reserve is up
        and checked; the carrier owns its channel table, a reserve owns none - ov_ovprof.switch_plan table None), then
        one check -> {tid: {'ok', 'rtt': None}} for ov_ctl; self._ovcheck feeds desired 'ovpn_dev' (alive only).
        Stage B part 2: the tick NEVER waits for CONNECTED (up to 30 s before): a start/repair is an executor job
        (Tunnel.begin -> one short poll per tick, generation numbers); while a job runs, the old device (if any) is still
        checked for the routing (ovpn_dev), but ov_ctl gets no answer for the member (its pending action is held)."""
        import ov_ovrun  # lazily: a model without OpenVPN never loads the executor
        tables = {c['active']: c['table'] for c in model['channels']}
        out, seen = {}, []
        caps = self.ovpn_caps() if ov_mode.ovpn_members(model) else None
        launch = caps.get('launch') if isinstance(caps, dict) else 'mgmt'
        self.ovpn_refresh(now)  # a12-98: an adopted process of an older launch is restarted once (one member at a time, the account's pace)
        self._ovmodel = model
        self.ovpn_slots(model, now)  # a12-111 onesession: who may hold a session; the others give theirs back first (break-before-make)
        self.ovpn_release(model, now)
        for e in ov_mode.ovpn_members(model):
            tid = e['id']
            seen.append(tid)
            t = self._ov.get(tid)
            # the profile changed, or the launch of the binary (a12-73, Nano a73 p2 X1: openvpn repaired): the old processes go first
            keep = False
            if t is not None and t.entry != e and getattr(t, 'launch', 'mgmt') == launch:
                # a12-81: only the host list / order / switches changed (an edit, «Обновить из GL») - the running process goes on and
                # its index follows; a connecting job keeps its own list until it ends
                keep, idx, run = ov_ovprof.adopt(t.entry, e, t.idx)
                if keep and t.job is None:
                    t.entry, t.idx = run, idx
            if t is not None and not keep and (t.entry != e or getattr(t, 'launch', 'mgmt') != launch):
                self._ovdown(t, now)  # a12-111 sessgap
                t = None
                self._ovjob.pop(tid, None)  # the job ov_ctl waited for is gone: its pending action times out
            if t is None:
                t = ov_ovrun.Tunnel(e, tables.get(tid), self.ctx.secrets.get('ovpn:' + tid) or {}, self.r('ovpn'),
                                    list(self.settings['probe_targets']), log=self._ovlog,
                                    cfg=dict(self.settings['ovpn'], stops=self.settings['stops']),
                                    wan_up=self.wan_up,  # Nano 77046709 X3: the WAN fact always comes from here
                                    launch=launch or 'mgmt')  # a12-73: the launch of this openvpn binary
                t.launch = launch
                if launch is None:  # a12-73: the binary cannot run at all (VPN-OWN-167 said once by ovpn_caps): never started
                    t.bad = {'code': C('OWN-OVPN-UNRUNNABLE'), 'why': caps.get('why') or 'options'}
                self._ov[tid] = t
                self._ovhosts_in(tid, t)  # a12-95 F95G-06: the host memory of the earlier executor (a daemon restart)
                t.table = tables.get(tid)
                # a12-82 (owner rule 3, A81-13): a restart of the daemon adopts the live process of this member (zero logins); one that is
                # not ours or not healthy is stopped as an unclean end and the normal start follows under the login gap
                for dev in ov_ovprof.devs(e):
                    if dev in self._ovadopt and t.dev is None:
                        self._ovadopt.pop(dev)
                        self._ov_step(tid, t, now, lambda d=dev: t.adopt(d, now))
            t.table = tables.get(tid)
            r = None
            slot = self._ovslot.get(tid, True)  # a12-111 onesession
            if t.job is not None:  # every step runs inside the account's login list and pause (_ov_step)
                r = self._ov_step(tid, t, now, lambda: t.poll(now))
            elif t.dev is None and t.bad is None and slot:  # Nano a73 p2 X2: a binary that cannot run is never asked to start
                r = self._ov_step(tid, t, now, lambda: t.switch(now, wait=False))
            if r is not None and not r.get('pending'):
                self._ovfin[tid] = r
            if t.dev is not None:
                verdict, code = self._ov_step(tid, t, now, lambda: t.check(now))
            elif t.job is not None:
                verdict, code = 'connecting', None
            elif not slot:  # a12-111 onesession: no session of the account for it - a carrier is dead for the controller, a spare is judged
                # by the probe without a login (alive -> the controller may make it carry; then it gets the account's session)
                hv = None if self._ovrank.get(tid, 9) <= ov_ovpn.RANK_LANE else self.ovpn_held(tid, e, now)
                self._ovcheck[tid] = {'dev': None, 'verdict': 'held', 'code': C('OWN-OVPN-ACCT-SESSIONS'), 'connecting': False,
                                      'probe': hv}
                self._ovhosts_out(tid, t)
                if hv is None and self._ovrank.get(tid, 9) > ov_ovpn.RANK_LANE and not self.ovpn_unjudged(tid, now):
                    out[tid] = {'ok': False, 'rtt': None, 'skip': True}
                else:
                    # walkfix R1: 'held' = no session - a switch onto it is a login that claims the session (ov_ctl._carry_held)
                    out[tid] = {'ok': hv is True, 'rtt': None, 'held': True}
                if hv is not None:
                    self._ovnull.pop(tid, None)
                continue
            else:
                verdict, code = 'dead', (t.bad or {}).get('code') or (r or {}).get('code') or C('OWN-OVPN-FATAL')
            self._ovnull.pop(tid, None)  # Fable stage 6 B-1: a member with its session is judged by its process
            self._ovcheck[tid] = {'dev': t.dev, 'verdict': verdict, 'code': code,
                                  'connecting': t.job is not None}
            self._ovhosts_out(tid, t)  # a12-95 F95G-06
            # Nano 7181cdc9 X1: the real verdict of the (old) device - a live carrier is never counted dead while a job
            # runs; only the member whose ov_ctl pending action IS this job is left out of the tick (no fails, no early
            # resolve by the old device - the job's own answer resolves it, ovpn_settle)
            out[tid] = {'ok': verdict == 'alive', 'rtt': None,
                        'skip': t.job is not None and (self._ovjob.get(tid) == t.job['gen'] or self._ovref.get(tid) == t.job['gen'])}
            if verdict == 'alive' and code == C('OWN-PASSIVE-ALIVE'):
                out[tid]['passive'] = True  # walkfix R2: alive by its bytecount only (the probe failed) - capped by ov_ctl (passive_max)
        gone = [x for x in self._ov if x not in seen]
        for tid in gone:  # a member left the model
            t = self._ov.pop(tid)
            self._ovdown(t, now)  # a12-111 sessgap
            self._ovcheck.pop(tid, None)
            self._ovjob.pop(tid, None)
            t.st = {}
            self._ovhosts_out(tid, t)  # a12-95 Fable OG2-04: its host memory goes (a later member with the same id starts clean)
        if self._ovadopt:  # a12-82: a live process of the earlier run that no member took - stopped, an unclean end of the account
            # a12-108: each one is said with the reason (VPN-OWN-246): twin - its member had already taken its other device; tunnel - no
            # member of the channels owns this device (the member left the model / is in no channel now)
            own = {d: e['id'] for e in ov_mode.ovpn_members(model) for d in ov_ovprof.devs(e)}
            self.ovpn_orphans(now, {n: ([['tunnel', own[n]]] if n in own else []) + [['why', 'twin' if n in own else 'tunnel']]
                                    for n in self._ovadopt})
        if self._ov or seen or gone:  # the status page reads this file (the processes live in this daemon only); a13-137 O9: the last
            ov_exec.write_json(self.r('ovpn.json'), self.ovpn_view(), sync=False)  # member gone is written too (no ghost of it)
        return out

    # a12-98 (stand -97 28.11: after the package upgrade the daemon ADOPTED two -96 OpenVPN processes that lacked the new --pull-filter /
    # --allow-compression): the executor marks such a member stale (Tunnel.stale = ov_ovpn.argv_drift of its command line against the
    # launch built now, VPN-OWN-364 step=found). The daemon restarts it ONCE through the normal plan (Tunnel.restart: the same host, the
    # account's login gap / unclean pause / pace - ov_ovpn.may_login + may_try), never two at a time and never while another start runs; a
    # member that does not carry (a hot reserve, or the bridge carries) first; a CARRIER only after REFRESH_CARRIER_AFTER s (its host change
    # is break-before-make: a short gap with the kill switch up, so a natural host change has the time to do it first).
    REFRESH_CARRIER_AFTER = 600
    REFRESH_RETRY = 300  # a12-98 (Nano core98 X1): a restart that could not even begin (no WAN, a spec / start error) is tried again then
    _ovref = {}

    def ovpn_refresh(self, now):
        """a12-98: one controlled restart of a stale adopted member per tick at most (see above). -> the member id restarted or None."""
        ref = dict(self._ovref)
        for tid in sorted(ref):  # a refresh still connecting holds every other one
            t = self._ov.get(tid)
            if t is not None and t.job is not None and t.job['gen'] == ref[tid]:
                return None
            ref.pop(tid)
        self._ovref = ref
        if any(t.job is not None for t in self._ov.values()):
            return None
        cands = [tid for tid in sorted(self._ov) if getattr(self._ov[tid], 'stale', None) and self._ov[tid].dev is not None
                 and (self._ovcheck.get(tid) or {}).get('verdict') == 'alive']
        for tid in sorted(cands, key=lambda x: (self._ov[x].table is not None, x)):
            t = self._ov[tid]
            carrier = t.table is not None
            if getattr(t, 'stale_t', None) is None:
                t.stale_t = now
            if carrier and now - t.stale_t < self.REFRESH_CARRIER_AFTER:
                continue
            rt = getattr(t, 'stale_retry', None)
            if isinstance(rt, (int, float)) and now < rt:
                continue
            self._ovlogins_in(t, now)
            self._ovacct_in(tid, t, now)
            if not ov_ovpn.may_login(t.st, now, t.cfg)[0]:
                continue  # the account's gap / unclean pause: a later tick
            dev0 = t.dev
            res = self._ov_step(tid, t, now, lambda: t.restart(now, wait=False)) or {}
            if res.get('wait'):
                continue  # nothing attempted (the pace / a hold): still stale
            flags = t.stale
            # Nano core98 X1: the mark goes only when the old process is gone (a job started, the new one carries, or the plan stopped
            # the old one - the walk's next start uses the launch of now); still the old process (no WAN, a spec error before the plan)
            # -> stale again after REFRESH_RETRY s
            done = bool(res.get('pending') or res.get('ok')) or t.dev is None or t.dev != dev0
            if done:
                t.stale, t.stale_retry = None, None
            else:
                t.stale_retry = now + self.REFRESH_RETRY
            if res.get('pending'):
                self._ovref[tid] = res['gen']
            self.say(C('OWN-OVPN-ARGV-STALE'), [['tunnel', tid], ['step', 'restart' if done else 'retry'], ['carrier', carrier],
                                                ['n', len(flags)], ['code', res.get('code')], ['pending', bool(res.get('pending'))]]
                     + ([] if done else [['retry_in', self.REFRESH_RETRY]]))
            return tid
        return None

    def ovpn_next(self, now):
        """{OpenVPN member id: True | False} - the executor still has a host it may try (the same ov_ovprof.pick that
        Tunnel.switch uses: held / paused hosts and the account guards are «known dead or not now», skipped)."""
        out = {}
        for tid in sorted(self._ov):
            t = self._ov[tid]
            self._ovlogins_in(t, now)  # a12-80: the account's facts of NOW (another member may have logged in / been refused since)
            self._ovacct_in(tid, t, now)
            # a12-96 (review O1-02): the binary refused the profile (VPN-OWN-167, t.bad) or the start back-off runs (VPN-OWN-120): no host
            # may start - never «a host to try» (decide sent a useless attempt every tick, the LAN stayed dark, WG was never walked)
            out[tid] = not App._ovpn_stuck(t, now) and \
                (ov_ovprof.pick(t.entry, t.idx, t.st, now, t.cfg, _ovpn_epf(t))[0] is not None
                 or (getattr(t, 'again', None) is not None and t.again_ok(now)))  # a12-98 X2: the same-host retry may start
        return out

    def ovpn_retry(self):
        """a12-111 lanespare: {OpenVPN member id: [s...]} the steps of its calm retry ovpn_self_retry (the member's settings ovpn.self_retry,
        each step capped by its ovpn_fail_hold - the same waits ov_ovpn.may_try gives a lone host): ov_ctl paces the repair of a dead spare
        of a healthy lane by them. No new timing: the owner's settings only."""
        out = {}
        for tid in sorted(self._ov):
            t = self._ov[tid]
            cap = ov_ovpn.fail_hold(t.cfg)
            out[tid] = [min(x, cap) for x in ov_ovpn.cfg_now(t.cfg)['self_retry']]
        return out

    def ovpn_untried(self, now):
        """a12-110: {OpenVPN member id: True | False} - a host of the executor's candidates is still untried in the member's failure episode
        (ov_ovpn.tried with its episode). False = the walk of this episode is over: what the executor offers now is a LATER round (the
        continuous test of the all-dead state; ov_ctl says VPN-OWN-159 for it once)."""
        out = {}
        for tid in sorted(self._ov):
            t = self._ov[tid]
            srv = t.entry.get('servers') or []
            ep = getattr(t, 'ep', None)
            out[tid] = any(not ov_ovpn.tried(t.st, srv[i]['host'], now, ep)  # a12-111 probewalk: a fresh probe-dead host is no candidate
                           for i in ov_ovprof.candidates(t.entry, t.idx, t.st, now, ep, getattr(t, 'probe', None)))
        return out

    def ovpn_probe_in(self, facts, now):
        """a12-111 probewalk (owner 01.12, DESIGN ovprobe §2.1): the pre-auth liveness probe's answers (facts ovprobe {IPv4: {alive, at, rtt_ms,
        proto, port}}, ovprobe_on, ovprobe_cal {tid: 'ok' | 'bad'}, ovprobe_fresh - the producer ov_ovprobed.facts) reach every executor's walk: t.probe =
        ov_ovprof.probe_view (a fresh «dead» host is skipped without a login and never marked tried, a fresh «alive» one goes first among the
        untried; None = the probe off / nothing fresh = the walk as before). For ov_ctl: facts ovpn_pdead {tid: n} (the hosts skipped now only
        by the probe - VPN-OWN-159 why=probe_dead) and ovpn_ahead {tid: [IPv4...]} (the next untried hosts without a fresh answer - the
        controller asks for them in facts ovprobe_req while the member walks). Before ovpn_next / ovpn_waits / ovpn_untried (they read t.probe)."""
        import ov_ovprof
        op = facts.get('ovprobe')
        on = facts.get('ovprobe_on') is True and isinstance(op, dict)
        cal = facts.get('ovprobe_cal') if isinstance(facts.get('ovprobe_cal'), dict) else {}
        fr = facts.get('ovprobe_fresh', self.settings.get('ovpn_probe_fresh'))  # the producer's copy of the setting (ov_ovprobed)
        sk, ah = {}, {}
        for tid in sorted(self._ov):
            t = self._ov[tid]
            t.probe = ov_ovprof.probe_view(t.entry, op, now, fr, cal.get(tid), getattr(t, 'ep', None)) if on else None  # R2 M-1: + ep
            if not on:
                continue
            ep = getattr(t, 'ep', None)
            n = ov_ovprof.probe_skipped(t.entry, t.idx, t.st, now, ep, t.probe)
            if n:
                sk[tid] = n
            a = ov_ovprof.probe_ahead(t.entry, t.idx, t.st, now, ep, op, fr)
            if a:
                ah[tid] = a
        if sk:
            facts['ovpn_pdead'] = sk
        if ah:
            facts['ovpn_ahead'] = ah

    def ovpn_try(self, now):
        """a12-111 probeguard: {OpenVPN member id: {host: {'ok': a login there may start now (Tunnel.may_host: its own hold, the account's
        login gap / pace / pause / sessions), 'failed': the host's last failure (0 = never)}}} - every host the owner left on (the rows of
        one host = one entry). ov_ctl takes a host whose pre-auth probe answered only when it is ok and did not fail after that answer."""
        out = {}
        for tid in sorted(self._ov):
            t = self._ov[tid]
            hs = {}
            may = getattr(t, 'may_host', None)  # an executor without the check (a test double) = no host may be taken on a probe
            for s in t.entry.get('servers') or []:
                if not isinstance(s, dict) or not isinstance(s.get('host'), str) or s.get('away') or not ov_ovprof.host_ok(t.entry, s) \
                        or s['host'] in hs:
                    continue
                fa = ov_ovpn.failed_at(t.st, s['host'])
                hs[s['host']] = {'ok': callable(may) and may(s['host'], now, True)[0] is True, 'failed': fa if isinstance(fa, (int, float)) else 0}
                if callable(may) and (getattr(self, '_ovslot', None) or {}).get(tid) is False:
                    # walkfix R1 (cross B on A): the member holds no session - may_host refuses 583 (the lane holds it); the pair's carry
                    # login claims the session (the lane gives it back first): 'carry' = may a login start there but for the session limit
                    hs[s['host']]['carry'] = may(s['host'], now, True, False)[0] is True
            out[tid] = hs
        return out

    @staticmethod
    def _ovpn_stuck(t, now):
        """a12-96 (review O1-02): -> 'bad' (VPN-OWN-167) | 'backoff' (VPN-OWN-120 until t.errs[1]) | None."""
        if getattr(t, 'bad', None) is not None:
            return 'bad'
        errs = getattr(t, 'errs', None)
        if isinstance(errs, list) and len(errs) == 2 and isinstance(errs[1], (int, float)) and now < errs[1]:
            return 'backoff'
        return None

    def ovpn_ep(self, st):
        """a12-83 R82-06 (W1 for OpenVPN): every executor learns the start of its member's current failure episode (ov_ctl walk_ep) - a
        host held by an EARLIER episode is tried once in this one (ov_ovpn.tried / may_try, ov_ovprof.candidates)."""
        ep = ov_provctl.walk_eps(st)  # a12-111 (d): + the reserve tier's episodes (prov.rst)
        for tid in sorted(self._ov):
            v = ep.get(tid)
            self._ov[tid].ep = v if isinstance(v, (int, float)) and not isinstance(v, bool) else None

    def ovpn_countries(self):
        """a12-82: {OpenVPN member id: the country of the host its running process stands on ('' = unknown)} - for the held country."""
        out = {}
        for tid in sorted(self._ov):
            t = self._ov[tid]
            srv = t.entry.get('servers') or []
            if t.dev is not None and t.idx is not None and 0 <= t.idx < len(srv):
                out[tid] = srv[t.idx].get('country') or ''  # '' = unknown (the Lua twin has no null in a table)
        return out

    def ovpn_wait(self, now):
        """Fable a1279 M4: {OpenVPN member id: [code, retry_at]} - nothing may start now only because an UNTRIED host waits for its time
        (the login pace VPN-OWN-174, the account pause): not the end of the walk. A held TRIED host is no wait (it had its turn)."""
        return self.ovpn_waits(now)[0]

    # a12-95 F95G-01; a12-97 C1: + the wait of a host GL's OpenVPN client just left (VPN-OWN-360, the rule ovpn_unclean_pause)
    PACE_CODES = (C('OWN-OVPN-LOGIN-GAP'), C('OWN-OVPN-UNCLEAN'), C('OWN-OVPN-LOGIN-PACE'), C('OWN-OVPN-GL-SESSION'),
                  C('OWN-OVPN-SESSION-GAP'))  # a12-111 sessgap: an untried host waiting for the session gap keeps the walk open

    def ovpn_hosts_now(self):
        """a12-110 golden3 (decision 10, A-6): {OpenVPN member id: the host its running process stands on} - the WireGuard walk of the pair
        takes a server on that host only when no other one is left (ov_ctl.walk_pick late_hosts)."""
        out = {}
        for tid in sorted(self._ov):
            t = self._ov[tid]
            srv = t.entry.get('servers') or []
            if t.dev is not None and isinstance(t.idx, int) and 0 <= t.idx < len(srv) and isinstance(srv[t.idx], dict) \
                    and isinstance(srv[t.idx].get('host'), str):
                out[tid] = srv[t.idx]['host']
        return out

    def ovpn_cap_facts(self):
        """a12-110 golden3 (decision 8): the walk cap facts of ov_ctl only when the owner switched the optional safety cap on (setting
        ovpn_walk_cap 1); off (the default) = None: an OpenVPN walk never ends while a host is left (the golden rule)."""
        return self.ovpn_walk_cap() if int(self.settings.get('ovpn_walk_cap') or 0) == 1 else None

    def ovpn_walk_cap(self):
        """a12-95 (Fable A95-01): {OpenVPN member id: s} the longest a walk of its distinct IPs may wait for the account's pacing -
        distinct IPs x (the login gap / unclean pause + the connect wait) x 2 (ov_ctl ovpn_capped)."""
        import ov_ovpn
        import ov_ovprof
        import ov_ovrun
        out = {}
        for tid in sorted(self._ov):
            t = self._ov[tid]
            n = len({s.get('host') for s in t.entry.get('servers') or [] if isinstance(s, dict) and ov_ovprof.host_ok(t.entry, s)})
            if n:
                c = ov_ovpn.cfg_now(t.cfg)
                # a12-111 sessgap: a host attempt is followed by the session gap before the next login (connect + gap)
                out[tid] = n * (max(c['login_gap'], ov_ovpn.unclean_wait(t.cfg)) + ov_ovrun.CONNECT_WAIT + ov_ovpn.session_wait(t.cfg)) * 2
        return out

    def ovpn_waits(self, now):
        """-> (ovpn_wait as above, {OpenVPN member id: True}). a12-95 (stand -93 golden83: VPN-OWN-012 of the pair's dead WireGuard member
        while five untried OpenVPN hosts waited for the login gap): the second map names a member one of whose WAITING hosts is UNTRIED in
        its current failure episode - the golden rule's walk of that member is not over (decide does not walk the other protocol
        meanwhile). A tried host held only by the account's gap / unclean pause (a later round) is a wait, but not «untried»."""
        import ov_ovprof
        import ov_ovpn
        import ov_ovrun
        out, fresh = {}, {}
        PACE_CODES = self.PACE_CODES
        for tid in sorted(self._ov):
            t = self._ov[tid]
            stuck = App._ovpn_stuck(t, now)
            if stuck == 'backoff':  # a12-96 (review O1-02): VPN-OWN-120 until the back-off ends - no pacing wait, the walk is over
                out[tid] = [C('OWN-OVPN-FATAL'), t.errs[1]]
                continue
            if stuck == 'bad':
                continue
            if getattr(t, 'again', None) is not None and t.again_ok(now):
                continue  # a12-98 X2: the same-host retry may start now - no wait
            idx, _code, why = ov_ovprof.pick(t.entry, t.idx, t.st, now, t.cfg, _ovpn_epf(t))
            ep = getattr(t, 'ep', None)
            # a12-82: the account's login gap / unclean pause holds a TRIED host whose own hold is over too - a wait, not the end
            ws = [] if idx is not None else [
                w for w in why if isinstance(w.get('at'), (int, float)) and w['at'] > now
                and (w.get('code') in ov_ovrun.WAIT_CODES or not ov_ovpn.tried(t.st, t.entry['servers'][w['idx']]['host'], now, ep))]
            if ws:
                w = min(ws, key=lambda x: (x['at'], x['idx']))
                out[tid] = [w['code'], w['at']]
                # a12-95 F95G-01 (Fable -95): only a PACING wait (login gap / unclean pause / login pace) keeps the walk open - a refused
                # login (the account pause VPN-OWN-111/113) can hold for hours: those hosts end the walk at once (the other protocol's turn)
                if any(x.get('code') in PACE_CODES and not ov_ovpn.tried(t.st, t.entry['servers'][x['idx']]['host'], now, ep) for x in ws):
                    fresh[tid] = True
        return out, fresh

    def ovpn_view(self):
        """{tid: {'dev', 'verdict', 'code', 'host', 'held': {host: until}}} - the status of the OpenVPN members."""
        out = {}
        for tid in sorted(self._ov):
            t, c = self._ov[tid], self._ovcheck.get(tid) or {}
            held = (t.st or {}).get('held') if isinstance(t.st, dict) else None
            out[tid] = {'dev': t.dev, 'verdict': c.get('verdict'), 'code': c.get('code'),
                        'connecting': t.job is not None,
                        'host': t.entry['servers'][t.idx]['host'] if t.idx is not None else None,
                        'held': dict(held) if isinstance(held, dict) else {}}
            # a12-81: which server row it is (and the one being connected), the failed hosts - for the page «Servers and lines»
            srv = t.entry['servers']
            for k, i in (('now', t.idx), ('next', t.job['idx'] if t.job is not None else None)):
                if i is not None and 0 <= i < len(srv):
                    out[tid][k] = [srv[i].get('host'), srv[i].get('port'), srv[i].get('proto')]
            soft = (t.st or {}).get('soft') if isinstance(t.st, dict) else None
            if isinstance(soft, dict) and soft:
                out[tid]['soft'] = dict(soft)
        return out

    def ovpn_action(self, act, st, now, cfg, model=None):
        """A restart / server change of an OpenVPN member decided by ov_ctl: the executor runs it (make-before-break
        inside the tunnel). Stage B part 2: asynchronously - the job starts the process and the tick goes on; ov_ctl
        keeps a pending action (start_pending) that ovpn_settle holds while the job connects and resolves with the job's
        result (generation-checked). Only a job that fails before the wait (held host, start error) is judged at once."""
        t = self._ov.get(act['tunnel'])
        res = None
        if t is not None:
            self.ovpn_ep(st)  # a12-83 R82-06: the episode decide() / decide_lanes() just opened counts for this very change
            # both kinds = the executor's next allowed server (host -> port -> protocol, make-before-break): ov_ctl has no
            # server list of an OpenVPN tunnel (select_server answers OWN-UNKNOWN-ID), a restart of a dead one rotates
            # (23.11: a 'server' action = the next host; a 'restart' action = the current host again, ov_ovrun.Tunnel.restart)
            # F79-5 (stand 25.11: 6 rotations, none in ovpn-logins.json): the controller's own rotation logs in HERE, outside ovpn_probe -
            # without the account list around it the next tick overwrote the login and the pace never counted a rotation
            # merge a12-81: the owner's leave (blame=False) runs inside _ov_step like every rotation (F79-5: the login is counted)
            if act.get('leave') is True:  # a12-81: the owner took the host away - it did not fail
                step = lambda: t.switch(now, wait=False, blame=False)
            elif act['do'] == 'server' and isinstance(act.get('owner_pick_id'), str) and isinstance(act.get('probe'), dict):
                step = lambda: t.switch_owner(act['owner_pick_id'], act['probe'], now)
            elif act['do'] == 'server':
                # a12-111 probeguard: a host whose pre-auth probe answered (the outage guard / the all-dead probe round) - THAT host
                step = lambda: t.switch(now, wait=False, want=act.get('probe') if isinstance(act.get('probe'), dict) else None)
            else:
                step = lambda: t.restart(now, wait=False)
            m0 = model if isinstance(model, dict) else getattr(self, '_ovmodel', None)
            if isinstance(m0, dict) and self.ovpn_claim(act['tunnel'], st, cfg, m0, now):  # a12-111 onesession: it must carry - its place
                self.ovpn_slots(m0, now)
                self.ovpn_release(m0, now)
            res = self._ov_step(act['tunnel'], t, now, step)
        a2 = dict(act, do='restart', server=None, rotate=act['do'] == 'server')  # a rotation keeps the restart clock
        if act.get('owner_pick_id') and not (res and (res.get('pending') or res.get('ok'))):
            self.say((res or {}).get('code') or C('OWN-OVPN-NO-CANDIDATE'), [['tunnel', act['tunnel']], ['server', act['owner_pick_id']], ['why', 'owner-pick-not-started'], ['retry_at', (res or {}).get('retry_at')]])
        if not (res and res.get('wait')):
            self._ovwait.pop(act['tunnel'], None)  # a12-96: an attempt (or no executor) ends the wait that was said
        if res and res.get('pending'):  # a running first-start job (busy) is adopted the same way
            self._ovjob[act['tunnel']] = res['gen']
            st = ov_provctl.start_pending_tier(st, a2, now, cfg)
            self.say(act['code'], [['tunnel', act['tunnel']], ['live', 'pending'], ['ovpn', True], ['async', True],
                                   ['gen', res['gen']]] + ([['spare', True]] if act.get('spare_fix') else []))  # a12-111 lanespare
            return st
        ok = bool(res and res.get('ok'))
        if ok:  # the executor probed the new device: the plan's ovpn_dev follows at once (never the stopped old device)
            self._ovcheck[act['tunnel']] = {'dev': t.dev, 'verdict': 'alive', 'code': res.get('code')}
        if not ok and res and res.get('wait'):
            # a12-82: nothing was attempted - the login waits for the account's gap / unclean pause (said once by the executor, VPN-OWN-243 /
            # 244); no attempt for ov_ctl either (kernel lab m73: counted, these waits tripped the storm guard VPN-OWN-098 of the walk)
            # a12-96 (stand -93 27.11: `065 tunnel=v3 live=wait` every tick = 346 of 1090 events.log lines, the rotation pushed the evidence out):
            # said once per wait - again only when the wait code / retry_at changes or after an attempt
            key = (act['code'], res.get('code'), res.get('retry_at'))
            if self._ovwait.get(act['tunnel']) != key:
                self._ovwait[act['tunnel']] = key
                self.say(act['code'], [['tunnel', act['tunnel']], ['live', 'wait'], ['ovpn', True], ['code', res.get('code')],
                                       ['retry_at', res.get('retry_at')]])
            return st
        if not ok and res and res.get('wan_down'):
            ok = None  # a12-82: no WAN - nothing was started, nobody failed
        elif not ok and self.wan_up() is False:
            ok = None  # owner decision 21.11 #11: nobody is judged while the WAN is down
        st = ov_provctl.after_tier(st, a2, ok, now, cfg, model)  # the executor chose the host; a12-88: model scopes the account check
        self.say(act['code'], [['tunnel', act['tunnel']], ['live', ok], ['ovpn', True],
                               ['code', (res or {}).get('code')]] + ([['spare', True]] if act.get('spare_fix') else []))
        return st

    @staticmethod
    def dev_moves(committed, wanted):
        """a12-115: the tables whose route in the APPLIED state (state.json) sits on an OpenVPN device (ovo*) while the wanted plan has
        the same table on another OpenVPN device -> [(table, old dev, new dev)]. Only a device change inside OpenVPN counts (a switch of
        the channel to another member is the controller's own action)."""
        if not isinstance(committed, dict) or committed.get('closed') or not isinstance(wanted, dict):
            return []
        def by_table(st):
            out = {}
            for r in st.get('routes') or []:
                if isinstance(r, dict) and isinstance(r.get('dev'), str) and r.get('table') is not None:
                    out[r['table']] = r['dev']
            return out
        c, w = by_table(committed), by_table(wanted)
        return [(tb, c[tb], w[tb]) for tb in sorted(c, key=str) if tb in w and c[tb] != w[tb]
                and c[tb].startswith('ovo') and w[tb].startswith('ovo')]

    @staticmethod
    def ride_tables(model):
        """a13-127: the tables of the lanes whose active member is a member of the pair (they ride the pair's tunnel; VPN-OWN-705)."""
        chans = (model or {}).get('channels') or []
        pm = [m for c in chans if c.get('role') == 'pair' for m in (c.get('members') or [])]
        return [c['table'] for c in chans if c.get('role') == 'lane' and c.get('active') in pm and c.get('table') is not None]

    @staticmethod
    def ride_moves(committed, wanted, ride):
        """a13-127: a lane riding a pair member follows the pair's carrier while its own OpenVPN device is down and comes back when it is
        up (ov_model.desired, VPN-OWN-705) - the applied route of such a table differs from the wanted one -> [(table, old dev | None, new dev)]
        (a wanted blackhole is never a move here: the pair's own carrier is dead then, the controller's business)."""
        if not isinstance(committed, dict) or committed.get('closed') or not isinstance(wanted, dict) or not ride:
            return []
        def by_table(st):
            return {r['table']: r['dev'] for r in st.get('routes') or [] if isinstance(r, dict) and isinstance(r.get('dev'), str)
                    and r.get('table') is not None}
        c, w = by_table(committed), by_table(wanted)
        return [(tb, c.get(tb), w[tb]) for tb in sorted(set(ride), key=str) if tb in w and c.get(tb) != w[tb]]

    def ovpn_dev_follow(self, model):
        """a12-115 (incident 03.12 09:23, MT6000: 17 min without internet): an OpenVPN member that CARRIES a channel changed its host
        make-before-break (ovo1 -> ovo51) and the old process was stopped - the kernel dropped the channel route with the old device, the
        applied state still named it, so the guard repair put back the dead device and the LAN stood on the kill switch while every module
        probe (through the new device) answered. Here: the wanted plan (the alive devices of _ovcheck) moves the route to the new device."""
        try:
            c = self.committed()
            w = self.want(model)
        except Exception:  # noqa: BLE001 - never break the tick for this follow step
            return None
        moves = self.dev_moves(c, w)
        ride = self.ride_moves(c, w, self.ride_tables(ov_model.effective(model)))  # a13-127 (VPN-OWN-705, said by want)
        moves = [x for x in moves if x[0] not in [r[0] for r in ride]]
        if not moves and not ride:
            return None
        res = self.converge(model, w, 'ovpn-dev')
        for tb, a, b in moves:
            self.say(C('OWN-OVPN-DEV-FOLLOW'), [['table', tb], ['from', a], ['to', b],
                                                 ['phase', res['phase'] if res else None]])
        return res

    def ovpn_settle(self, st, now, cfg, model=None):
        """Stage B part 2: the executor jobs vs ov_ctl's pending actions, before decide(): a job still connecting holds
        its pending action (ov_ctl.hold_pending: CONNECT_WAIT 30 s > pending_wait); a finished job resolves it
        (ov_ctl.resolve_pending) only when its generation is the one ov_ctl waits for (an older job's late answer and a
        first start nobody decided are only logged by the executor)."""
        for tid in sorted(self._ovjob):
            t = self._ov.get(tid)
            if t is not None and t.job is not None and t.job['gen'] == self._ovjob[tid]:
                st = ov_provctl.hold_pending_tier(st, tid, now, cfg, ov_provctl.tier_of(model, tid))  # a12-111 (d)
        for tid in sorted(self._ovfin):
            r = self._ovfin.pop(tid)
            if tid not in self._ovjob or self._ovjob[tid] != r.get('gen'):
                continue
            self._ovjob.pop(tid)
            ok = bool(r.get('ok'))
            if not ok and (r.get('wait') or r.get('wan_down')):
                ok = None  # a12-82: the login waits for the account's gap / pause, or no WAN - nobody failed
            elif not ok and self.wan_up() is False:
                ok = None  # owner decision 21.11 #11: nobody is judged while the WAN is down
            if ov_provctl.tier_of(model, tid) == 'reserve':  # a12-111 (d): the reserve's OpenVPN is judged on the reserve tier's state
                st, rs = ov_provctl.resolve_pending_tier(st, tid, ok, now, cfg, 'reserve')
            else:
                st, rs = ov_ctl.resolve_pending(st, tid, ok, now, cfg, model)  # a12-88: model scopes the account check
            if rs is not None and ok is not None:
                self.say(C('OWN-ASYNC-OK') if ok else C('OWN-ASYNC-FAIL'),
                         [['tunnel', tid], ['do', rs['do']], ['ovpn', True], ['code', r.get('code')], ['gen', r['gen']]])
        return st

    # a12-103 (stand -102 trans102 S1, see ov_ovpn.linger_norm): <conf>/ovpn-live.json {boot, hosts} = the hosts our OpenVPN processes
    # stand on (written on flash by the daemon when that set changes; emptied by a stop of all of them). A daemon that starts in another
    # boot and finds hosts there = the power (or a crash of the router) interrupted our sessions: st['linger'] for every member
    # (<ram>/ovpn-linger.json, so a daemon restart of the same boot keeps it), and the mark starts empty for this boot.
    LIVE_FILE = 'ovpn-live.json'
    LINGER_FILE = 'ovpn-linger.json'
    _linger = None
    _ovlive = None

    def linger_boot(self):
        """At the daemon start -> the linger record of this boot or None."""
        boot = self.ctx.boot_id()
        live = ov_exec.read_json(self.p(self.LIVE_FILE))
        if isinstance(live, dict) and live.get('boot') != boot:
            hosts = [h for h in live.get('hosts') or [] if isinstance(h, str) and h] if isinstance(live.get('hosts'), list) else []
            if hosts:
                self._linger = {'at': self.ctx.clock(), 'used': False}
                try:
                    ov_exec.write_json(self.r(self.LINGER_FILE), self._linger, sync=False)
                except OSError:
                    pass
            try:
                ov_exec.write_json(self.p(self.LIVE_FILE), {'boot': boot, 'hosts': []}, sync=True)
            except OSError:
                pass
            self._ovlive = []
        else:
            self._linger = ov_ovpn.linger_norm(ov_exec.read_json(self.r(self.LINGER_FILE)))
        return self._linger

    def ovlive_write(self, hosts=None):
        """The hosts of our OpenVPN processes now -> the flash mark when they changed (hosts=[]: every process was stopped)."""
        if hosts is None:
            hosts = sorted({t.hosts.get(d) for t in self._ov.values() for d in t.procs if isinstance(t.hosts.get(d), str) and t.hosts.get(d)})
        if hosts == self._ovlive:
            return False
        try:
            ov_exec.write_json(self.p(self.LIVE_FILE), {'boot': self.ctx.boot_id(), 'hosts': hosts}, sync=True)
        except OSError:
            return False
        self._ovlive = hosts
        return True

    def ovpn_down(self, force=False):
        try:
            now = self.ctx.clock()  # a12-111 sessgap: the exits of the stopped processes (the module clock)
        except Exception:  # noqa: BLE001 - a clock that cannot be read never keeps a process running
            now = None
        for tid in sorted(self._ov):
            self._ovdown(self._ov.pop(tid), now)
        self._ovcheck = {}
        self._ovjob, self._ovfin, self._ovref = {}, {}, {}  # a12-98: + the refresh jobs
        self._ovadopt = {}
        self.ovpn_sweep(force)
        if self._daemon or force:
            self.ovlive_write([])  # a12-103: our sessions ended cleanly (the boot after it finds no interrupted session)

    def ovpn_orphans(self, now, why=None):
        """a12-82: the processes kept for adoption that no member took are stopped (ours only) - an unclean end of the account
        (VPN-OWN-244 why=orphan): the provider may still hold their sessions. a12-108 (stand -106 restart82): every one is said first
        (VPN-OWN-246 dev + why: twin / tunnel from ovpn_probe, mode - the mode left 'on' before the first tick) - never stopped silently."""
        import ov_ovrun
        names, self._ovadopt = sorted(self._ovadopt), {}
        for n in names:
            self.say(C('OWN-OVPN-ADOPT-REFUSED'), [['dev', n]] + ((why or {}).get(n) or [['why', 'mode']]))
        pids = ov_ovrun.sweep(self.r('ovpn'), only=names)
        if pids:
            self.say(C('OWN-OVPN-ORPHAN'), [['pids', ','.join(str(p) for p in pids)]])
            self.ovpn_unclean(now, 'orphan')

    def ovpn_unclean(self, now, why):
        """a12-82: an unclean end that belongs to no member (an orphan of an earlier run): the account's anchor moves (ovpn-logins.json)."""
        t = type('Acct', (), {})()
        t.st = {}
        self._ovlogins_in(t, now)
        t.st = ov_ovpn.session_end(ov_ovpn.unclean_end(t.st, now), now)  # a12-111 sessgap: the orphans exited too
        self._ovlogins_out(t, now)
        up = ov_ovpn.unclean_wait(dict(self.settings['ovpn'], stops=self.settings['stops']))
        if up > 0:
            self.say(C('OWN-OVPN-UNCLEAN'), [['why', why], ['retry_in', up]])

    def other_daemon(self):
        """Nano 404c3e26 X3: the pid of ANOTHER live module daemon (r('daemon.pid'), its /proc cmdline names ov_main)
        or None."""
        try:
            pid = int(open(self.r('daemon.pid')).read().split()[0])
            cmd = open('/proc/%d/cmdline' % pid, 'rb').read()
        except (OSError, ValueError, IndexError):
            return None
        return pid if pid != os.getpid() and b'ov_main' in cmd else None

    def ovpn_sweep(self, force=False, adopt=False):
        """Nano 5199b7f6 X1: openvpn processes of an earlier run (a killed/respawned daemon, a one-shot restore in a fresh
        process) are found by their pid files in r('ovpn') and stopped - never left running after the return to GL.
        Nano 404c3e26 X3: never while another daemon lives (its processes are its own; it stops them when the mode goes
        off)."""
        # a12-73 stand (25.11 04:30): force = the return to GL from the RPC process (the button / `mode off`): the daemon's own
        # OpenVPN processes go too - the mode is 'restoring', the daemon starts none until it is 'on' again (a rolled-back return:
        # its next ovpn_probe finds them dead and starts them anew); else GL's login meets ours at the same host (AUTH_FAILED)
        if not os.path.isdir(self.r('ovpn')) or (self.other_daemon() and not force):
            return []
        import ov_ovrun  # lazily: a model without OpenVPN never loads the executor
        # a12-82 (owner rule 3, A81-13): at the daemon start the live processes of the earlier run are KEPT for adoption (ovpn_probe takes
        # each by its member's device; what nobody takes is stopped then); anything else in r('ovpn') goes as before
        self._ovadopt = ov_ovrun.live_runs(self.r('ovpn')) if adopt else {}
        pids = ov_ovrun.sweep(self.r('ovpn'), keep=set(self._ovadopt))
        if pids:
            self.say(C('OWN-OVPN-ORPHAN'), [['pids', ','.join(str(p) for p in pids)]])
            if adopt:
                self.ovpn_unclean(self.ctx.clock(), 'orphan')
        return pids

    def gate(self, boot=False):
        allow = ov_gate.effective_allow(ov_exec.read_json(self.p('gate-allow.json')))  # a72c B1: shipped values + the owner's file
        f = self.gate_facts()
        g = ov_gate.check(f, allow, boot)
        g['unread'] = list(f.get('unread') or [])
        if not boot:
            # a12-108 fw (owner 29.11 20:13 «if not compatible - an error is shown and we cannot work on it»): the enable on a firmware the
            # module is not verified for is refused with THAT code first (VPN-OWN-466); the check is recorded (the page's banner follows)
            fw = self.fw_check('enable')
            if fw['state'] == 'incompatible':
                g = dict(g, ok=False, code=fw['code'], reasons=[fw['code']] + [x for x in g['reasons'] if x != fw['code']])
        return g

    # a12-108 fw: THE FIRMWARE COMPATIBILITY CHECK of the module (ov_gate.fw_compat; the init runs `fwcheck boot` at every start, the
    # package's postinst `fwcheck install`, the enable gate 'enable', the page's «Проверить снова» 'owner'). Its record <conf>/fw-compat.json
    # (flash, kept by a firmware upgrade with «keep settings») holds the fingerprint of the firmware it saw, the verdict and the list it used;
    # it is written only when something in it changes (never one flash write per boot), and only then the code is said (journal, page,
    # Telegram: kinds fw-changed / fw-incompatible - the latter only where the module matters: a module board or a router it was used on).
    # The record <conf>/fw-upgrade.json of the init's fw_prepare (the pre-upgrade return to GL) is said once by the first check after it
    # (VPN-OWN-467 / 468) and kept aside as fw-upgrade.prev.json.
    FW_STATE = 'fw-compat.json'
    FW_UPGRADE = 'fw-upgrade.json'
    FW_BY = ('boot', 'install', 'enable', 'owner')
    FW_CMP = ('state', 'code', 'why', 'changed', 'relevant', 'facts', 'allow')

    def fw_facts(self):
        """The firmware's fingerprint and the tools the module needs (read-only; a12-108 fw)."""
        unread = []
        root = self.root or ''
        raw = {k: self._read_fact(root + p, k, unread) for k, p in (
            ('board', '/tmp/sysinfo/board_name'), ('firmware', '/etc/glversion'), ('build', '/etc/version.build'),
            ('kernel', '/proc/sys/kernel/osrelease'), ('init_sha256', '/etc/init.d/vpn-client'))}

        def txt(b):
            s = b.decode('utf-8', 'replace').strip() if isinstance(b, bytes) else ''
            return s if s and len(s) <= 120 and re.fullmatch(r'[A-Za-z0-9,._+~-]+', s) else None
        init = raw['init_sha256']
        f = {k: txt(raw[k]) for k in ('board', 'firmware', 'build', 'kernel')}
        f['init_sha256'] = hashlib.sha256(init).hexdigest() if init is not None else (
            None if 'init_sha256' in unread else ov_gate.ABSENT)
        f['tools'] = {'wg': self._which('wg'), 'nft': self._which('nft'), 'proto': os.path.exists(root + '/lib/netifd/proto/wireguard.sh')}
        f['unread'] = sorted(unread)
        return f

    def fw_state(self):
        """The record of the last check (a dict) or None."""
        s = ov_exec.read_json(self.p(self.FW_STATE))
        return s if isinstance(s, dict) else None

    def fw_check(self, by):
        """-> the verdict of ov_gate.fw_compat; the record is written and the code said when they change (or for the owner / the install)."""
        by = by if by in self.FW_BY else 'boot'
        f = self.fw_facts()
        old = self.fw_state() or {}
        seen = old.get('facts') if isinstance(old.get('facts'), dict) else None
        if seen is not None:
            seen = {k: (seen.get(k) if isinstance(seen.get(k), str) else None) for k in ov_gate.FP_KEYS}
        allow = ov_gate.effective_allow(ov_exec.read_json(self.p('gate-allow.json')))
        used = ov_exec.ro_exists(self.p('mode.json'))
        r = ov_gate.fw_compat(f, allow, seen, used)
        fp = {k: f.get(k) for k in ov_gate.FP_KEYS}
        prev = {k: seen.get(k) for k in ov_gate.FP_KEYS} if r['changed'] else (old.get('prev') if isinstance(old.get('prev'), dict) else None)
        st = {'v': 1, 'state': r['state'], 'code': r['code'], 'why': r['why'], 'changed': r['changed'], 'relevant': r['relevant'],
              'facts': fp, 'prev': prev, 'allow': allow['boards'], 'by': by, 't': int(self.ctx.wall())}
        new = any(st[k] != old.get(k) for k in self.FW_CMP)
        if new:
            try:
                ov_exec.write_json(self.p(self.FW_STATE), st)
            except OSError:
                pass  # the verdict still answers; the next check writes it again
        # the first boot after a changed-ok one returns to ok: written, not said again (the change was said)
        quiet = r['state'] == 'ok' and old.get('state') == 'changed-ok' and by in ('boot', 'enable')
        if (new and not quiet) or by in ('owner', 'install'):
            fields = [['by', by], ['board', fp['board'] or '-'], ['firmware', fp['firmware'] or '-'], ['build', fp['build'] or '-'],
                      ['kernel', fp['kernel'] or '-']]
            if r['changed']:
                fields += [['changed', ','.join(r['changed'])], ['prev', (seen or {}).get('firmware') or '-']]
            if r['why']:
                fields += [['why', ','.join(r['why'])], ['relevant', r['relevant']]]
            self.say(r['code'], fields)
        self.fw_upgrade_note()
        return r

    def fw_upgrade_note(self):
        """The init's record of the pre-upgrade return (fw_prepare) is said once and kept aside (a12-108 fw)."""
        u = ov_exec.read_json(self.p(self.FW_UPGRADE))
        if u is None:
            return
        u = u if isinstance(u, dict) else {}
        word = lambda v: v if isinstance(v, str) and re.fullmatch(r'[a-z-]{1,20}', v) else '-'  # noqa: E731
        if u.get('ok') is True:
            self.say(C('OWN-FW-UPGRADE-PREPARED'), [['how', word(u.get('how'))], ['mode', word(u.get('mode'))], ['t', u.get('t')]])
        else:
            self.say(C('OWN-FW-UPGRADE-UNPREPARED'), [['why', word(u.get('why'))], ['mode', word(u.get('mode'))], ['t', u.get('t')]])
        try:
            ov_exec.replace_durable(self.p(self.FW_UPGRADE), self.p('fw-upgrade.prev.json'))
        except OSError:
            pass

    def cmd_fwcheck(self, by='boot'):
        return self.fw_check(by)['code']

    def fw_view(self):
        """status.fwcompat: the last check for the page (banner = an incompatible firmware where the module matters)."""
        s = self.fw_state()
        if s is None:
            return None
        ok = lambda v: v if isinstance(v, str) and len(v) <= 120 else None  # noqa: E731
        lst = lambda v: [x for x in v if isinstance(x, str)][:8] if isinstance(v, list) else []  # noqa: E731
        fp = lambda v: {k: ok(v.get(k)) for k in ov_gate.FP_KEYS} if isinstance(v, dict) else None  # noqa: E731
        state = s.get('state') if s.get('state') in ('ok', 'changed-ok', 'incompatible') else 'incompatible'
        rel = s.get('relevant') is True
        return {'state': state, 'code': ok(s.get('code')), 'why': lst(s.get('why')), 'changed': lst(s.get('changed')), 'relevant': rel,
                'facts': fp(s.get('facts')), 'prev': fp(s.get('prev')), 'by': ok(s.get('by')),
                't': s.get('t') if isinstance(s.get('t'), int) and not isinstance(s.get('t'), bool) else None,
                'banner': state == 'incompatible' and rel}

    def tick_gate(self, now):
        """The gate while the mode is on (every 30 s; flow offload / firmware changed under us, F1-X3) -> None (keep
        steering) or the code of the return to GL. Fable F-M3: GATE_CONFIRM consecutive confirmed refusals, read
        GATE_CONFIRM_GAP s apart inside this check, before restore('tick-gate'); a good reading ends the check; a refusal
        resting on an unread fact is VPN-OWN-143: the current state and the kill switch stay, the next check in 30 s."""
        if self._gate_t is not None and now - self._gate_t < 30:
            return None
        self._gate_t = now
        self.wan_mtu_read()  # stage A (R10): the WAN MTU (cable / repeater / PPPoE) every 30 s
        n = 0
        while True:
            g = self.gate(boot=True)
            self.nl_offload()  # a12-111 stick week 2: the acceleration state into the journal when it changed (never raises)
            if g['ok']:
                self._frozen = False  # Opus 22.11 OP-M4: the gate reads good again - steering resumes
                self._frozen_code = None
                return None
            conf = ov_gate.confirmed(g, g.get('unread'))
            if not conf:
                self.say(C('OWN-GATE-UNREADABLE'), [['facts', ','.join(g.get('unread') or [])],
                                                   ['reasons', ','.join(g['reasons'])], ['when', 'tick']])
                return None
            n += 1
            self.say(conf[0], [['reasons', ','.join(conf)], ['when', 'tick'], ['confirm', '%d/%d' % (n, GATE_CONFIRM)]])
            if n >= GATE_CONFIRM:
                break
            self.ctx.sleep(GATE_CONFIRM_GAP)
        code = self.restore('tick-gate')
        if code in (C('OWN-RESTORE-GIVEN-UP'), C('OWN-FLASH-RO-REFUSED')):  # a12-107 (critic M-2): the read-only flash = paused
            return None  # Opus 22.11 OP-H1: returns are paused (3 rollbacks) - keep steering, the check goes on
        if self.mode() != 'off':
            # GL cannot take over (e.g. the copy is damaged, Nano F1r2-X1): stop changing the kernel, keep the
            # kill switch, repeat the alarm every 30 s - never keep steering past a failed gate
            self._frozen = True
            self._frozen_code = code
        return code

    # commands -------------------------------------------------------------------------------------------------------
    def _read_small(self, path, limit=65536):
        """a12-72e Ф6: one small GL file the import reads (a GL server list, an OpenVPN profile, a GL auth file, a lane target
        list) -> text, or None (missing, unreadable, larger than `limit` bytes, not UTF-8). Only read, never written."""
        try:
            with open(self.root + path, 'rb') as f:
                raw = f.read(limit + 1)
        except OSError:
            return None
        if len(raw) > limit:
            return None
        try:
            return raw.decode('utf-8')
        except UnicodeDecodeError:
            return None

    def gl_ovpn_texts(self, texts):
        """a12-72e Ф6: the GL files behind the OpenVPN clients and the lanes (the paths are chosen by the pure ov_import
        helpers: GL's server lists /etc/vpn_profiles.d/profileN -> the profiles of their ovpnclient sections (/etc/openvpn/...)
        -> the auth files those profiles name (/etc/openvpn/...); the lane target lists) -> texts for import_gl. The login
        goes only to secrets.json (0600), never to the model, a journal or a log line."""
        lists = {}
        ok = ov_import.read_ok  # Nano p3 D3: every path is checked again right before the read (defence in depth)
        for rule, path in sorted(ov_import.ovpn_list_paths(texts).items()):
            t = self._read_small(path) if ok(path, 'list') else None
            if t is not None:
                lists[rule] = t
        profiles = {}
        for sec, path in sorted(ov_import.ovpn_profile_paths(texts, lists).items()):
            t = self._read_small(path) if ok(path, 'ovpn') else None
            if t is not None:
                profiles[sec] = t
        auth = {}
        for path in ov_import.ovpn_auth_paths(profiles):
            t = self._read_small(path, 1024) if ok(path, 'ovpn') else None
            if t is not None:
                auth[path] = t
        wlists = {}  # a12-72e merge (s14): the WireGuard tunnels' GL lists - the source of their server lists
        for rule, path in sorted(ov_import.wg_list_paths(texts).items()):
            t = self._read_small(path) if ok(path, 'list') else None
            if t is not None:
                wlists[rule] = t
        llists = {}
        for path in ov_import.lane_list_paths(texts):
            t = self._read_small(path, LANE_LIST_MAX) if ok(path, 'lane') else None
            if t is not None:
                llists[path] = t
        out = dict(texts)
        out.update({'ovpn_lists': lists, 'ovpn_profiles': profiles, 'ovpn_auth': auth, 'lane_lists': llists, 'wg_lists': wlists})
        return out

    def prev_secrets(self):
        """a12-85 (Nano n85ids X1): the replaced copy's secrets.json for ov_import.renumber -> dict | None (missing) | False (damaged);
        never an exception (the import goes on: ov_import.secrets_fit / VPN-OWN-291)."""
        try:
            return ov_exec.read_json(self.p('secrets.json'))
        except Exception:  # noqa: BLE001 - whatever the file holds, the import never stops on it
            return False

    def gl_texts(self):
        """The GL VPN data as it is NOW: `uci -q show` of network / wireguard / ovpnclient / route_policy + GL's files behind them
        (gl_ovpn_texts). Only read, never written."""
        texts = {}
        for name in ('network', 'wireguard', 'ovpnclient', 'route_policy'):
            rc, out, _ = self.ctx.run(['uci', '-q', 'show', name])
            texts[name] = out if rc == 0 else ''
        return self.gl_ovpn_texts(texts)  # a12-72e Ф6: GL's OpenVPN profiles, server lists, login; the lane lists

    def cmd_import(self, how='import'):
        """-73 indep (owner 24.11 ~15:15: «если я в GL вообще выключу VPN... чтобы наш VPN работал без GL»): GL is read into the
        module's OWN copy - model.json (servers of every tunnel in GL's order, OpenVPN profiles, lanes and which targets go through which
        tunnel), secrets.json 0600 (the WireGuard keys, the OpenVPN login: never a log, never argv) and lists/<set>.list (the lane target
        lists). From then on the module runs from the copy only: GL's VPN switched off, its tunnels / rules disabled or deleted change
        nothing. how 'import' (the first start / the command) | 'refresh' («Обновить из GL»). A GL without usable VPN data never touches an
        existing copy (VPN-OWN-171). Mode off: the copy is replaced (VPN-OWN-170 added / gone); mode on: additions only (store_merge)."""
        how = how if how in ('refresh', 'auto', 'upgrade', 'replace') else 'import'
        if how in ('import', 'refresh', 'replace'):  # a12-107 (Nano integ107 X1): the owner's import; 'auto' (gl_sync) stays runtime
            refused = self.owner_write_refused('import-' + how)
            if refused:
                return refused
        texts = self.gl_texts()
        # a72c B3: GL keeps the end_point of its WireGuard servers by NAME: the names are resolved here, on the router
        old = self.model()
        running = old is not None and self.mode() != 'off'
        if running:  # a12-81: under a running mode the lock never waits a minute on DNS (like gl_sync)
            opts = {'resolved': ov_import.known_names(old), 'resolve': ov_exec.resolver(self.ctx, S.val('gl_sync_resolve'))}
        else:
            opts = {'resolve': ov_exec.resolver(self.ctx)}
        opts['nord_keys'] = self.settings.get('nord_keys', ov_nordkeys.DEFAULT)  # a12-111 nordkeys (F3): the keyless NordVPN peers
        if (texts.get('ovpnclient') or '').strip():  # a12-73: GL has OpenVPN clients - can this openvpn run them at all?
            caps = self.ovpn_caps(fresh=True)
            if isinstance(caps, dict) and caps.get('launch') is None:
                opts['ovpn_unrunnable'] = caps.get('why') or 'options'
        model, secrets = ov_import.import_gl(texts, opts)
        if not model.get('channels'):
            if old is not None:
                return self.say(C('OWN-GL-EMPTY'), [['how', how], ['store', 'kept'], ['tunnels', len(old['tunnels'])],
                                                    ['servers', len(old['servers'])]])
            return self.say(C('OWN-NO-WG-SERVER'))
        if how == 'replace':
            if running:  # a12-86: «Заменить копию из GL» only with the mode off (checked again under the lock: cmd_replace)
                return self.say(C('OWN-REPLACE-REFUSED'), [['why', 'mode'], ['mode', self.mode()]])
        elif old is not None and (ov_import.own_of(old).get('edits') is True or (running and how == 'refresh')):
            # a12-81 (owner 25.11): «Обновить из GL» on an edited copy - and on any copy while the mode runs - only ADDS new servers (a12-86:
            # and the lanes GL has and the copy lacks); it never brings back what the owner removed and never overwrites his names,
            # countries, order, switches or lines
            self.secrets_reload()
            return self.store_merge(old, model, secrets, texts, how)
        if running:
            # coordinator 24.11 19:20: «Обновить из GL» while the own VPN is ON is deferred - the copy changes only with the mode off
            # (the additions-only merge stays for the opt-in daemon comparison gl_sync=add)
            return self.say(C('OWN-PLAN-NOOP'), [['mode', self.mode()], ['action', how], ['why', 'mode-off-only']])
        # a12-85 (Nano n84small X1): import_gl numbers by position - the same records keep their ids of the replaced copy, every other
        # record gets an id above everything it ever gave (ov_import.renumber), before anything stores or references the fresh copy
        psec = self.prev_secrets() if old is not None else None
        why = ov_import.secrets_fit(old, psec)
        if why is not None:  # Nano n85ids X1: the accounts are recognised by addresses + MTU, never a crash, never another record's id
            self.say(C('OWN-IMPORT-KEYS-UNREAD'), [['how', how], ['why', why], ['accounts', len(old.get('identities') or [])]])
        model, secrets = ov_import.renumber(model, secrets, old, psec if isinstance(psec, dict) else None)
        if how == 'replace' and old is not None:  # a12-86: the copy before goes to a backup file first - never replaced without it
            try:
                bk = self.copy_backup()
            except OSError:
                return self.say(C('OWN-REPLACE-REFUSED'), [['why', 'backup'], ['mode', self.mode()]])
            self.say(C('OWN-COPY-BACKUP'), [['file', bk or '-'], ['rev', ov_import.own_rev(old)],
                                            ['edits', ov_import.own_of(old).get('edits') is True]])
        d = ov_import.compare(old, model) if old is not None else None
        lists = ov_import.own_lists(model, texts.get('lane_lists'), self.conf)
        ov_import.lane_ids(model, texts.get('route_policy'))  # -81
        self.store_write(model, secrets, lists, how)
        f = [['how', how], ['servers', len(model['servers'])], ['tunnels', len(model['tunnels']) + len(model.get('openvpn') or [])],
             ['lists', len(lists)]]
        if d is not None:
            f += [['added', d['new']], ['gone', d['gone']]]
        states = {c['targets']['set']: self.lane_own(c['targets']['set'], c['targets'])[1] for c in model['channels'] if c.get('role') == 'lane'}
        kept = [n for n in sorted(states) if states[n] in ('ok', 'bad')]
        if kept:  # -81: the owner's own lane lists stay in force, said aloud
            f += [['own_lists', ','.join(kept)]]
        for n in self.lane_own_files():  # -81: a saved list whose lane is gone or is another GL rule now: kept, not applied, named
            if states.get(n) in (None, 'foreign'):
                self.say(C('OWN-LANE-LIST-FOREIGN'), [['lane', n], ['follows', 'gl' if n in states else 'no-lane']])
        self.say(C('OWN-STORE-SAVED'), f)
        return self.say(C('OWN-PLAN-READY'), [['tunnels', len(model['tunnels'])], ['channels', len(model['channels'])],
                                              ['servers', len(model['servers'])]])

    def secrets_reload(self):
        """a12-81: secrets.json as it is NOW (another process - the page's edit, «Обновить из GL» - may have written it)."""
        s = ov_exec.read_json(self.p('secrets.json'))
        if isinstance(s, dict):
            self.ctx.secrets = s
            self._idpub = None

    def own_sync(self, model):
        """a12-81: the copy got another revision (an edit, an addition from GL): its new keys are read before anything is planned."""
        r = ov_import.own_rev(model)
        if r != getattr(self, '_own_rev', None):
            self._own_rev = r
            self.secrets_reload()

    def _write_text(self, path, text):
        """-73 indep: one file of the module's copy (a lane list): atomic, on flash before the rename."""
        ov_exec.write_bytes(path, text.encode('utf-8'), True, 0o644, path + '.pending')  # a12-103 flash: the one durable helper (+ dir fsync)

    def _read_own(self, path):
        """A file of the module's own copy -> text | None (never GL's)."""
        try:
            with open(ov_exec.ro_read_path(path), 'rb') as f:
                raw = f.read(LANE_LIST_MAX + 1)
            return raw.decode('utf-8') if len(raw) <= LANE_LIST_MAX else None
        except (OSError, UnicodeDecodeError):
            return None

    def store_write(self, model, secrets, lists, how, forget=None):
        """-73 indep: the module's copy on flash - the lane lists first, then secrets.json (0600), the model LAST (a copy is complete
        when the model names it; a power cut in between leaves the previous model working). Lists nobody names any more are removed.
        Security review 111 L-6: forget = the secret keys an account removal drops. They are written into a journal (secrets.forget.json)
        BEFORE the previous pair, and taken out of secrets.prev.json right after the new model is saved, before the writer's mark goes;
        a cut anywhere in between is finished by store_recover at the next start of any module process (forget_finish), so the key of a
        removed account never stays in the previous copy. The previous pair itself stays whole until the model is saved (the torn-copy
        recovery needs it)."""
        d = os.path.join(self.conf, ov_import.LIST_DIR)
        forget = sorted({k for k in forget or [] if isinstance(k, str)})
        self._forget_state = None
        for path, text in sorted(lists.items()):
            self._write_text(path, text)
        try:  # Fable FR73 #3: the writer's mark - store_recover of another process never takes a copy being written for a torn one
            with open(self.p('store.writing'), 'w') as f:
                f.write('%d %s' % (os.getpid(), boot_id() or '-'))
        except OSError:
            pass
        if forget:
            ov_exec.write_json(self.p(FORGET_FILE), {'v': 1, 'keys': forget}, sync=True)
        # Nano indep p2 X2: the previous pair first (model.prev.json + secrets.prev.json): a power cut after the new secrets and before the
        # new model is put back whole at the next start (store_recover) - never an old model with new keys
        for name in ('model.json', 'secrets.json'):
            try:
                with open(ov_exec.ro_read_path(self.p(name)), 'rb') as f:
                    data = f.read()
                ov_exec.write_bytes(self.p(name.replace('.json', '.prev.json')), data, True, 0o600)  # a12-103 flash: the one helper
            except OSError:
                pass
        # a12-81: every written copy has the own block, the stable OpenVPN host ids and a higher revision (the page's edit.base)
        prev = self.model()
        rev = max(ov_import.own_rev(prev), ov_import.own_rev(model)) + 1
        up = ov_import.seal_ids(ov_import.upgrade(model), prev)  # a12-84: an import / GL refresh never gives an id of the copy it replaces
        up['own']['rev'] = rev
        model.clear()
        model.update(up)
        model['store'] = {'schema': ov_import.STORE_SCHEMA, 'how': how, 't': int(time.time())}
        ov_exec.write_json(self.p('secrets.json'), secrets, sync=True)
        self.save_model(model)
        if forget:  # L-6: the model is saved - the removed keys leave the previous copy, then the journal
            self._forget_state = forget_strip(self.conf, forget)
            if self._forget_state != 'failed':
                try:
                    ov_exec.remove_durable(self.p(FORGET_FILE))
                except OSError:
                    pass
        try:
            os.remove(self.p('store.writing'))  # Fable FR73 #3: the pair is whole again
        except OSError:
            pass
        self.ctx.secrets = secrets
        keep = set(lists) | {c['targets'].get('list') for c in model.get('channels') or []
                             if c.get('role') == 'lane' and isinstance(c.get('targets'), dict)}
        try:
            for n in ov_exec.ro_listdir(d):
                if n.endswith('.list') and os.path.join(d, n) not in keep:
                    ov_exec.remove_durable(os.path.join(d, n))
        except OSError:
            pass

    def _own_texts(self, model):
        """{copy path: text} of the lane lists of the module's copy."""
        out = {}
        for c in model.get('channels') or []:
            t = c.get('targets') if c.get('role') == 'lane' else None
            if isinstance(t, dict) and isinstance(t.get('gl_list'), str) and isinstance(t.get('list'), str) and t['list'] != t['gl_list']:
                out[t['list']] = self._read_own(t['list'])
        return out

    def store_merge(self, old, fresh, fsec, texts, how):
        """-73 indep: while the mode runs, GL's newer data goes into the copy ONLY as additions (ov_import.merge_new: new servers of the
        same account / login; a GL lane list that changed, for the same lane) - nothing is removed or restructured under the running
        controller. What cannot go in now (servers gone in GL, new / gone GL clients, servers not usable yet) is named by VPN-OWN-169."""
        sec = self.ctx.secrets if isinstance(self.ctx.secrets, dict) else {}
        gl = texts.get('lane_lists') if isinstance(texts.get('lane_lists'), dict) else {}
        own = self._own_texts(old)
        d = ov_import.compare(old, fresh, own, gl)
        m, sec2, added = ov_import.merge_new(old, sec, fresh, fsec)
        lists = {}
        for c in m.get('channels') or []:
            t = c.get('targets') if c.get('role') == 'lane' else None
            if isinstance(t, dict) and t.get('set') in d['lists'] and isinstance(gl.get(t.get('gl_list')), str):
                lists[t['list']] = gl[t['gl_list']]
        # a12-86: a lane GL has and the copy lacked (ov_import.lanes_new) gets its own copy of the GL list and its GL rule identity,
        # exactly as a full import gives them (own_lists / lane_ids)
        new = [c for c in m.get('channels') or [] if c.get('role') == 'lane'
               and ov_import.lane_key((c.get('targets') or {}).get('set')) in added]
        lists.update(ov_import.own_lists({'channels': new}, gl, self.conf))
        ov_import.lane_ids({'channels': new}, texts.get('route_policy'))
        srv = [x for x in added if not x.startswith('lane:')]
        code = None
        if added or lists:
            self.store_write(m, sec2, lists, how)
            f = [['how', how], ['servers', len(m['servers'])], ['added', len(srv)], ['lists', len(lists)]]
            if new:
                f.append(['lanes', ','.join(c['targets']['set'] for c in new)])
            code = self.say(C('OWN-STORE-SAVED'), f)
            for c in new:  # the running daemon builds it with its next plan (settings_changed: the lanes of the state differ)
                self.say(C('OWN-LANE-ADDED'), [['how', how], ['lane', c['targets']['set']], ['line', c['id']],
                                               ['members', ','.join(c['members'])],
                                               ['applies', 'now' if self.mode() == 'on' else 'enable']])
            own.update(lists)
        rest = ov_import.compare(m, fresh, own, gl)
        if ov_import.diff_any(rest):
            key = ov_import.diff_key(rest)
            last = ov_exec.read_json(self.r('gl-sync.json'))
            if how != 'auto' or not isinstance(last, dict) or last.get('key') != key:
                code = self.say(C('OWN-GL-DIFF'), [['how', how], ['new', rest['new']], ['usable', rest['usable']], ['gone', rest['gone']],
                                                   ['tunnels_new', ','.join(rest['tunnels_new']) or '-'],
                                                   ['tunnels_gone', ','.join(rest['tunnels_gone']) or '-'],
                                                   ['lists', ','.join(x for x in rest['lists'] if isinstance(x, str)) or '-'],
                                                   ['channels', ','.join(rest.get('channels') or []) or '-']])
            self._sync_note(key)
        else:
            self._sync_note('same')
        if code is None and how != 'auto':  # the daemon's comparison says nothing when nothing changed
            code = self.say(C('OWN-PLAN-NOOP'), [['how', how], ['gl', 'same']])
        return code

    def _sync_note(self, key):
        try:
            ov_exec.write_json(self.r('gl-sync.json'), {'key': key, 't': int(time.time())}, sync=False)
        except OSError:
            pass

    def gl_sync(self, force=False):
        """-73 indep: the daemon compares GL with the module's copy every gl_sync_every s (mode on, inside the lock; the first time one
        period after the daemon started). GL is read without waiting on DNS: the copy's resolved names + at most gl_sync_resolve s for
        new ones. GL empty -> VPN-OWN-171 once; a difference -> VPN-OWN-169 once per difference; gl_sync 'add' (the default) -> the
        additions go into the copy (VPN-OWN-170 how=auto); 'off' -> reported only."""
        now = self.ctx.clock()
        if self.mode() != 'on' or self.settings['gl_sync'] not in ('report', 'add'):  # coordinator 19:20: off by default
            return None
        if self._gls_t is None and not force:
            self._gls_t = now
            return None
        if not force and now - self._gls_t < self.settings['gl_sync_every']:
            return None
        self._gls_t = now
        old = self.model()
        if old is None:
            return None
        texts = self.gl_texts()
        fresh, fsec = ov_import.import_gl(texts, {'resolved': ov_import.known_names(old),
                                                  'resolve': ov_exec.resolver(self.ctx, S.val('gl_sync_resolve')),
                                                  'nord_keys': self.settings.get('nord_keys', ov_nordkeys.DEFAULT)})  # a12-111 nordkeys
        if not fresh.get('channels'):
            last = ov_exec.read_json(self.r('gl-sync.json'))
            if not isinstance(last, dict) or last.get('key') != 'empty':
                self._sync_note('empty')
                return self.say(C('OWN-GL-EMPTY'), [['how', 'auto'], ['store', 'kept'], ['tunnels', len(old['tunnels'])],
                                                    ['servers', len(old['servers'])]])
            return None
        if self.settings['gl_sync'] != 'add':
            return self._sync_report(old, fresh, texts)
        return self.store_merge(old, fresh, fsec, texts, 'auto')

    def _sync_report(self, old, fresh, texts):
        """gl_sync 'off': the difference is only reported (once per difference), the copy stays as it is."""
        gl = texts.get('lane_lists') if isinstance(texts.get('lane_lists'), dict) else {}
        d = ov_import.compare(old, fresh, self._own_texts(old), gl)
        if not ov_import.diff_any(d):
            self._sync_note('same')
            return None
        key = ov_import.diff_key(d)
        last = ov_exec.read_json(self.r('gl-sync.json'))
        self._sync_note(key)
        if isinstance(last, dict) and last.get('key') == key:
            return None
        return self.say(C('OWN-GL-DIFF'), [['how', 'auto'], ['new', d['new']], ['usable', d['usable']], ['gone', d['gone']],
                                           ['tunnels_new', ','.join(d['tunnels_new']) or '-'],
                                           ['tunnels_gone', ','.join(d['tunnels_gone']) or '-'],
                                           ['lists', ','.join(x for x in d['lists'] if isinstance(x, str)) or '-'],
                                           ['channels', ','.join(d.get('channels') or []) or '-'], ['gl_sync', 'off']])

    def cmd_refresh(self):
        """-73 indep: «Обновить из GL» (the command; the page starts it in the background, rpc action 'refresh') -> the final code in
        <ram>/refresh.json (status.store.refresh)."""
        code = None
        try:
            code = self.cmd_import('refresh')
        finally:
            ov_exec.write_json(self.r('refresh.json'), {'code': code or C('OWN-STATE-UNKNOWN'), 't': int(time.time())}, sync=False)
        return code

    def spawn_refresh(self, cmd='refresh', args=()):
        """-73 indep: `refresh` in the background (it takes the module lock itself; reading GL and resolving names may take longer
        than a LuCI call). Under --root (tests) the command line goes to <root>/spawned.json. a12-86: also `replace <base>`."""
        cmd = 'replace' if cmd == 'replace' else 'refresh'
        argv = [sys.executable or 'python3', os.path.abspath(__file__), '--conf', self.conf, '--ram', self.ram, cmd] + list(args)
        ov_exec.write_json(self.r('refresh.json'), {'code': C('OWN-REFRESH-STARTED'), 't': int(time.time())}, sync=False)
        try:
            if self.root:
                ov_exec.write_json(os.path.join(self.root, 'spawned.json'), argv, sync=False)
            else:
                subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 close_fds=True, start_new_session=True)
        except OSError:
            ov_exec.write_json(self.r('refresh.json'), {'code': C('OWN-STATE-UNKNOWN'), 't': int(time.time())}, sync=False)
            return self.say(C('OWN-STATE-UNKNOWN'), [['action', cmd], ['spawn', 'failed']])
        return self.say(C('OWN-REFRESH-STARTED'), [['action', cmd]])

    BACKUP_DIR = 'backup'
    BACKUP_KEEP = 3
    BACKUP_NAME = re.compile(r'model-([0-9]{8}-[0-9]{6})(?:-([0-9]{1,3}))?\.json\Z')

    def copy_backup(self):
        """a12-86 («Заменить копию из GL»): the copy before (model.json + secrets.json, 0600) -> <conf>/backup/model-<time>.json and
        secrets-<time>.json (on flash before the rename; a name already taken gets -2, -3 ...); the BACKUP_KEEP newest pairs stay, older
        ones are removed. -> the model backup path | None (no copy). OSError = no backup: the caller does not replace the copy."""
        d = os.path.join(self.conf, self.BACKUP_DIR)
        os.makedirs(d, mode=0o700, exist_ok=True)
        try:
            with open(ov_exec.ro_read_path(self.p('model.json')), 'rb') as f:
                model = f.read()
        except FileNotFoundError:
            return None
        try:
            with open(ov_exec.ro_read_path(self.p('secrets.json')), 'rb') as f:
                secret = f.read()
        except FileNotFoundError:
            secret = None
        stamp = time.strftime('%Y%m%d-%H%M%S')
        same = [int(mm.group(2) or 1) for mm in (self.BACKUP_NAME.match(n) for n in ov_exec.ro_listdir(d)) if mm and mm.group(1) == stamp]
        tag = '%s-%d' % (stamp, max(same) + 1) if same else stamp  # always above every backup of this second (a pruned name stays free)
        out = None
        for name, data in (('secrets', secret), ('model', model)):  # the model last: a model backup always has its keys beside it
            if data is None:
                continue
            path = os.path.join(d, '%s-%s.json' % (name, tag))
            ov_exec.write_bytes(path, data, True, 0o600)  # a12-103 flash: the one durable helper
            out = path
        got = []
        for n in ov_exec.ro_listdir(d):
            mm = self.BACKUP_NAME.match(n)
            if mm:
                got.append(((mm.group(1), int(mm.group(2) or 1)), n))
        for _k, n in sorted(got)[:-self.BACKUP_KEEP]:
            for x in (n, 'secrets' + n[5:]):
                ov_exec.remove_durable(os.path.join(d, x))  # a12-107: the shadow's too while the flash is read-only
        return out

    def cmd_replace(self, base=''):
        """a12-86 «Заменить копию из GL» (the page asks for a confirmation; rpc action 'replace' starts this in the background): only with
        the mode off and the copy at the revision the owner confirmed (`base`); the copy before goes to a backup file (VPN-OWN-323), then
        GL is imported as a whole (cmd_import 'replace': the ids of the same records kept, ov_import.renumber) - the owner's edits, order,
        switches and tombstones are dropped. -> the final code in <ram>/refresh.json (status.store.refresh), like «Обновить из GL»."""
        code = None
        try:
            old = self.model()
            rev = ov_import.own_rev(old or {})
            if self.mode() != 'off':
                code = self.say(C('OWN-REPLACE-REFUSED'), [['why', 'mode'], ['mode', self.mode()]])
            elif old is not None and base != '%d' % rev:
                code = self.say(C('OWN-REPLACE-REFUSED'), [['why', 'revision'], ['rev', rev]])
            else:
                code = self.cmd_import('replace')
        finally:
            ov_exec.write_json(self.r('refresh.json'), {'code': code or C('OWN-STATE-UNKNOWN'), 't': int(time.time())}, sync=False)
        return code

    def pair_ids(self, model):
        return [c['id'] for c in model['channels'] if c['role'] == 'pair']

    # a12-98 (stand -97 28.11, enable 248 s after a power cut: ONE WireGuard host silent for 10.7 s -> enable-abort, the mode stayed off
    # without a word, a second press 13 min later worked): the enable's pair plan walks the other WireGuard servers of the pair (the carrier
    # first, then the other WireGuard members) for at most ENABLE_WALK s before it gives up; each try waits leave_hs() for the handshake
    # (GL still carries the LAN: no hurry). An OpenVPN member is NOT tried before the hand-off: GL's own OpenVPN client holds the account's
    # session until gl_off_steps (a12-97 C1/C2) and the executor lives in the daemon. The give-up is said with VPN-OWN-366 (Telegram).
    ENABLE_WALK = 120
    _enable_walk = _enable_model = None

    def bring_up(self, model):
        """kill switch -> pair first -> everything (boot path «first VPN as early as possible»). a12-98: a silent pair server -> the
        enable walk (enable_walk); the model the enable runs with is self._enable_model (the server the walk found)."""
        self._enable_model, self._enable_walk = model, None
        full = self.want(model)
        r0 = self.converge(model, ov_exec.closed(full), 'killswitch')
        if not r0 or r0['phase'] != 'COMMITTED':
            return False
        self.say(C('OWN-BOOT-KILLSWITCH'), [['owned', ','.join(full['owned'])]])
        self.lanes_sync(model, force=True)  # a12-108 laneboot: the lane sets BEFORE the pair carries (see cmd_boot)
        r1 = self.converge(model, self.want(model, self.pair_ids(model)), 'boot-pair', hs=self.leave_hs())
        if not r1 or r1['phase'] != 'COMMITTED':
            model, r1 = self.enable_walk(model, r1)
            if not r1 or r1['phase'] != 'COMMITTED':
                return False
            self._enable_model = model
            full = self.want(model)
        # -73 indep (stage V Н4): a silent lane server never rolls the enable back - the lane walks to its next server
        r2 = self.converge(model, full, 'boot-all', async_devs=ov_model.lane_devs(model))
        if r2 and r2['phase'] == 'COMMITTED':
            self.lanes_sync(model)  # Ф3: a list changed meanwhile / a fill that failed above (a12-108: no second forced fill)
        return bool(r2 and r2['phase'] == 'COMMITTED')

    @staticmethod
    def _hs_silent(res):
        """a12-98: the plan failed only because a required handshake did not come (ov_exec.apply 'waited': [dev, s, live, ...])."""
        return isinstance(res, dict) and any(isinstance(w, list) and len(w) > 2 and w[2] is False for w in res.get('waited') or [])

    def enable_walk(self, model, r1):
        """a12-98: the enable's pair plan failed on a silent handshake -> the other WireGuard servers of the pair channel (its carrier
        first, then its other WireGuard members, each in ov_model.select_server order), one plan each, until one answers or ENABLE_WALK s
        are spent. -> (model, result) of the last try; self._enable_walk = {'tried': [tunnel:server ...], 's', 'ovpn': [members not tried]}."""
        t0 = self.ctx.clock()
        tried, ovpn = [], []
        walk = {'tried': tried, 's': 0, 'ovpn': ovpn, 'why': 'plan'}  # a12-102: why = silent (every try silent) | plan
        self._enable_walk = walk
        chans = [c for c in model.get('channels', []) if c.get('role') == 'pair']
        if not chans or not self._hs_silent(r1):
            return model, r1
        c = chans[0]
        members = [c['active']] + [m for m in c.get('members') or [] if m != c['active']]
        for tid in members:
            if ov_mode.is_ovpn(model, tid):
                ovpn.append(tid)
                continue
            t = next((x for x in model['tunnels'] if x['id'] == tid), None)
            if t is None:
                continue
            base = model if tid == c['active'] else ov_model.switch_member(model, c['id'], tid)[0]
            if tid != c['active']:
                cand = t.get('active')
            else:
                tried.append('%s:%s' % (tid, t.get('active')))
                cand = None
            while self.ctx.clock() - t0 < self.ENABLE_WALK:
                if cand is None:
                    blocked = {x.split(':', 1)[1]: t0 + 86400 for x in tried if x.startswith(tid + ':')}
                    sel = ov_model.select_server(base, tid, {'now': self.ctx.clock(), 'blocked': blocked})
                    if sel.get('code') != C('OWN-SERVER-CHANGE'):
                        break
                    cand = sel['to']
                m2 = ov_model.apply_server(base, tid, cand)
                tried.append('%s:%s' % (tid, cand))
                cand = None
                r1 = self.converge(m2, self.want(m2, self.pair_ids(m2)), 'boot-pair', hs=self.leave_hs())
                ok = bool(r1 and r1['phase'] == 'COMMITTED')
                self.say(C('OWN-SERVER-CHANGE'), [['tunnel', tid], ['server', tried[-1].split(':', 1)[1]], ['enable', True],
                                                  ['phase', r1['phase'] if r1 else None]])
                if ok:
                    self.save_model(m2)
                    walk['s'] = int(self.ctx.clock() - t0)
                    return m2, r1
                if not self._hs_silent(r1):
                    walk['s'] = int(self.ctx.clock() - t0)
                    return model, r1  # not a silent server (a command failed, no kernel read): the enable stops here
        walk['s'] = int(self.ctx.clock() - t0)
        if self._hs_silent(r1):
            walk['why'] = 'silent'  # a12-102: every WireGuard try of the walk was silent (the OpenVPN try may follow, cmd_enable)
        return model, r1

    # a12-102 (owner decision 28.11 ~21:20): enabling «Свой VPN» also tries OpenVPN. When EVERY WireGuard member of the pair stayed silent
    # in the enable walk (and only then), the hand-off to the module still runs the normal way (our kill switch is up since bring_up, GL's
    # clients go down with gl_off_steps, never a direct way out) with the pair moved to its OpenVPN member; the daemon's OpenVPN executor
    # walks its hosts by the golden rule (distinct IPs, the account's login gap / pace <= 6 logins in 10 min, the GL session cool-down,
    # the PULL filters) while the enable waits at most enable_ovpn_wait s and enable_ovpn_hosts logins for the pair to carry (VPN-OWN-374
    # in status.enable meanwhile). Carried -> the mode stays on (WireGuard is walked in the background as usual); not carried -> the usual
    # return to GL (restore, with the hold / re-raise rules) and VPN-OWN-366 why=ovpn (Telegram). Only the owner's button (confirm_daemon:
    # the daemon is started and confirmed by the enable); a CLI enable keeps the old answer (VPN-OWN-366 why=silent, GL untouched).
    ENABLE_OVPN_STEP = 2  # s between two looks at the daemon's egress / login records (no lock held: the daemon ticks meanwhile)
    ENABLE_OVPN_FRESH = 15  # s an egress record of the daemon counts as «now» (it is written every tick)
    _enable_ovpn = None

    def enable_ovpn_pick(self, model, walk):
        """a12-102: -> the model with the pair on its first OpenVPN member, or None (no try: the setting 0, not the owner's button, the
        walk did not end silent, no OpenVPN member). self._enable_ovpn = {'tid', 'from', 'channel'} of the move."""
        self._enable_ovpn = None
        if not self.confirm_daemon or self.settings['enable_ovpn_wait'] <= 0:
            return None
        w = walk if isinstance(walk, dict) else {}
        if w.get('why', 'silent' if w.get('tried') else 'plan') != 'silent' or not w.get('tried'):
            return None
        c = next((x for x in model.get('channels') or [] if x.get('role') == 'pair'), None)
        tid = next((m for m in w.get('ovpn') or [] if c is not None and m in (c.get('members') or []) and ov_mode.is_ovpn(model, m)), None)
        if tid is None:
            return None
        m2, code = ov_model.switch_member(model, c['id'], tid)
        if code != C('OWN-CHANNEL-SWITCH'):
            return None
        self._enable_ovpn = {'tid': tid, 'from': c['active'], 'channel': c['id']}
        return m2

    def enable_ovpn_carried(self, now):
        """a12-102: the pair carries through the module now: a fresh egress record of the daemon (<= ENABLE_OVPN_FRESH s) names a pair
        member that answered its probe in that tick -> its tunnel id, else None."""
        e = ov_exec.read_json(self.r(self.EGRESS_FILE))
        up = e.get('up') if isinstance(e, dict) else None
        if not isinstance(up, (int, float)) or isinstance(up, bool) or not 0 <= now - up <= self.ENABLE_OVPN_FRESH:
            return None
        for d in e.get('devs') or []:
            if not isinstance(d, dict) or d.get('role') != 'pair' or not isinstance(d.get('tunnel'), str):
                continue
            ok = d.get('ok')
            if isinstance(ok, (int, float)) and not isinstance(ok, bool) and up - ok <= 1:
                return d['tunnel']
        return None

    def enable_ovpn_logins(self, t0, now):
        """a12-102: the OpenVPN logins of the account since t0 (<conf>/ovpn-logins.json, written by the daemon's executor) -> (n, last)."""
        lg, _same = ov_ovpn.logins_load(ov_exec.read_json(self.p('ovpn-logins.json')), self.ctx.boot_id(), now, self._ovlogin_keep())
        mine = [x for x in lg if x >= t0]
        return len(mine), (max(mine) if mine else None)

    def enable_ovpn_wait(self, walk, t_enable, t0):
        """a12-102: the OpenVPN try after the hand-off (the mode is on, the daemon confirmed) -> the final code of the enable. t0 = the
        hand-off (before the daemon's start: its first tick may log in already) - the window and the login count start there."""
        o = self._enable_ovpn or {}
        wait, cap = self.settings['enable_ovpn_wait'], self.settings['enable_ovpn_hosts']
        wg = ','.join(walk.get('tried') or []) or '-'
        ov_exec.write_json(self.r('enable.json'), {'code': C('OWN-ENABLE-OVPN'), 't': int(time.time()), 'wait': wait, 'hosts': cap,
                                                   'ovpn': o.get('tid')}, sync=False)
        self.say(C('OWN-ENABLE-OVPN'), [['wg_tried', wg], ['ovpn', o.get('tid')], ['wait', wait], ['hosts', cap]])
        self.unlock()  # the daemon ticks (and logs in) meanwhile; the owner's «off» may come too
        connect = S.val('ovpn_connect_wait')  # the executor's wait for one host (ov_ovrun.CONNECT_WAIT)
        end = 'timeout'
        while True:
            now = self.ctx.clock()
            n, last = self.enable_ovpn_logins(t0, now)
            if self.mode() != 'on':
                en = ov_exec.read_json(self.r('enable.json'))
                if isinstance(en, dict) and en.get('code') == C('OWN-ENABLE-CANCELLED'):
                    return C('OWN-ENABLE-CANCELLED')  # the owner's «off» during the wait (enable_cancel said it; its return runs)
                end = 'returned'  # the module gave control back by itself (a setting, the watchdog): its return runs already
                break
            got = self.enable_ovpn_carried(now)
            if got is not None:
                return self.say(C('OWN-ENABLED'), [['tunnels', len((self._enable_model or {}).get('tunnels') or [])], ['ovpn', True],
                                                   ['carrier', got], ['ovpn_tried', n], ['seconds', int(now - t_enable)]])
            if cap > 0 and n >= cap and last is not None and now - last >= connect + 2 * self.ENABLE_OVPN_STEP:
                end = 'hosts'  # the last allowed login had its connect wait: no answer
                break
            if now - t0 >= wait:
                break
            self.ctx.sleep(self.ENABLE_OVPN_STEP)
        n, _last = self.enable_ovpn_logins(t0, self.ctx.clock())
        if end != 'returned':
            if not self.lock(60):
                end = 'lock'  # the mode stays on: the kill switch holds, the daemon goes on walking (never a direct way out)
            elif self.mode() == 'on':
                self.restore('enable-ovpn-failed')
                self.enable_ovpn_undo()
        code = self.say(C('OWN-ENABLE-ABORTED'), [['wg_tried', wg], ['seconds', int(self.ctx.clock() - t_enable)],
                                                  ['ovpn', ','.join(walk.get('ovpn') or []) or '-'], ['ovpn_tried', n], ['why', 'ovpn'],
                                                  ['end', end], ['wait', wait], ['mode', self.mode()]])
        return code

    def enable_ovpn_undo(self):
        """a12-102: after the return to GL the pair goes back to the WireGuard member it had before the OpenVPN try (the next enable starts
        with the WireGuard walk again, never straight on the OpenVPN member of a failed try). Only while the copy still shows the move."""
        o = self._enable_ovpn or {}
        m = self.model()
        if m is None or self.mode() != 'off' or not o.get('from'):
            return None
        c = next((x for x in m.get('channels') or [] if x.get('id') == o.get('channel')), None)
        if c is None or c.get('active') != o.get('tid'):
            return None
        m2, code = ov_model.switch_member(m, c['id'], o['from'])
        if code == C('OWN-CHANNEL-SWITCH'):
            self.save_model(m2)
            return o['from']
        return None

    def gl_backup(self):
        rc, out, _ = self.ctx.run(['uci', '-q', 'show', 'network'])
        sections, _bad = ov_uci.parse_show(out if rc == 0 else '')
        try:
            links = sorted(os.listdir(self.root + '/etc/rc.d'))
        except OSError:
            links = []
        up = []
        for s in sections:
            name = s.get('.name')
            if s.get('proto') in ('wgclient', 'ovpnclient') and isinstance(name, str):
                rc, st, _ = self.ctx.run(['ubus', 'call', 'network.interface.' + name, 'status'])
                try:
                    if rc == 0 and json.loads(st).get('up') is True:
                        up.append(name)
                except ValueError:
                    pass
        rtp, rules, via, lan = None, None, None, None
        if self.settings['gl_takeover'] != 'off':  # a12-72e: GL's route policy is taken when its global option is '1'
            rtp = {'enabled': self._rp_enabled(), 'booted': os.path.exists(self.root + ov_plan.GL_BOOTED)}
            secs = self._rp_sections()  # -73 indep: GL's VPN off entirely - every GL VPN rule that is on (+ its client: Nano p3 X3)
            if secs is not None:
                rules, via, lan = ov_plan.rules_on(secs), ov_plan.rules_via(secs), ov_plan.rules_lan(secs)
        init = os.path.exists(self.root + GL_INIT) or any(ov_plan.LINK.match(x) for x in links)  # -73 indep: GL's VPN service may be gone
        return ov_plan.gl_backup(sections, links, up, os.path.exists(self.root + ov_plan.GL_HOTPLUG), rtp, rules, via,
                                 init, lan, self.settings['gl_takeover'] != 'off')  # the failover trigger of GL; a12-84: the family

    def _rp_sections(self):
        """-73 indep: `uci -q show route_policy` parsed; None = unreadable / absent."""
        rc, out, _ = self.ctx.run(['uci', '-q', 'show', 'route_policy'])
        return ov_uci.parse_show(out or '')[0] if rc == 0 else None

    def _rules_on(self):
        """-73 indep: the route_policy rules GL has switched on now (ov_plan.rules_on); None = route_policy unreadable / absent."""
        secs = self._rp_sections()
        return ov_plan.rules_on(secs) if secs is not None else None

    def _rp_enabled(self):
        """route_policy.global.enabled as uci prints it (None = absent or unreadable)."""
        rc, out, _ = self.ctx.run(['uci', '-q', 'get', 'route_policy.global.enabled'])
        return (out or '').strip() if rc == 0 else None

    def gl_facts(self, auto=False, up=False, full=False):
        """a12-72e: GL's own state of the taken items now (ov_plan.gl_drift / gl_take_state / gl_diff); None = could not be read.
        a12-84: full = GL's VPN family read too (ov_plan.FULL_READ, one shell: 'full' = {item: pieces of GL found} or None) - only where
        GL's VPN machinery exists; 'full_records' = the records of the family still on flash (always: files only)."""
        try:
            links = sorted(n for n in os.listdir(self.root + '/etc/rc.d') if ov_plan.LINK.match(n))
        except OSError:
            links = None
        f = {'hotplug': os.path.exists(self.root + ov_plan.GL_HOTPLUG), 'links': links, 'rp': self._rp_enabled(),
             'booted': os.path.exists(self.root + ov_plan.GL_BOOTED), 'auto': None, 'rules_on': self._rules_on()}
        if auto:
            rc, out, _ = self.ctx.run(['uci', '-q', 'show', 'network'])
            if rc == 0:
                sections, _bad = ov_uci.parse_show(out or '')
                f['auto'] = {s['.name']: (s.get('auto') if s.get('auto') in ('0', '1') else None) for s in sections
                             if s.get('proto') in ('wgclient', 'ovpnclient') and isinstance(s.get('.name'), str)}
                f['names'] = sorted(f['auto'])  # -73 indep: the GL VPN clients that exist now
                # Nano a73-netrules X1: GL's uci network VPN rules that exist now (ov_plan.NETRULE_SEC; the healer takes them again)
                f['netrules'] = sorted(s['.name'] for s in sections if s.get('.type') == 'rule' and isinstance(s.get('.name'), str)
                                       and ov_plan.NETRULE_SEC.match(s['.name']))
                f['tables'] = ov_plan.gl_client_table_map(sections)  # a12-98 G-04: {GL client: its table} (the kernel rules of the snapshot)
                if up:  # -73 indep: the GL VPN clients up now (the healer: GL's VPN must stay off while the mode runs)
                    f['up'] = []
                    for name in sorted(f['auto']):
                        rc2, st, _ = self.ctx.run(['ubus', 'call', 'network.interface.' + name, 'status'])
                        try:
                            nup = rc2 == 0 and json.loads(st).get('up') is True
                        except (ValueError, AttributeError):
                            nup = False
                        # F79-4 (stand -79 15:16: a rolled-back return to GL left wgclient2 in the kernel with a live handshake while
                        # netifd said down): a GL client whose kernel link exists counts as up too
                        if nup or os.path.exists(self.root + '/sys/class/net/' + name + '/operstate'):
                            f['up'].append(name)
                    # F80-2: GL's client rules (mark -> its table) that stayed in the kernel
                    tables = ov_plan.gl_client_tables(sections)
                    if tables:
                        rc2, rt, _ = self.ctx.run(['ip', '-4', 'rule', 'show'])
                        f['iprules'] = ov_plan.gl_rules_left(rt, tables) if rc2 == 0 else None
        if full and self.gl_vpn_present():
            rc3, ft, _ = self.ctx.run(['sh', '-s'], ov_plan.FULL_READ, timeout=ov_plan.FULL_READ_TIMEOUT)  # F84-01: bounded
            f['full'] = ov_plan.full_facts(ft) if rc3 == 0 else None
        f['full_records'] = self.full_records()
        return f

    # a12-84 (owner 26.11 18:12, THE MAIN GOAL): GL's VPN off COMPLETELY while the mode is on - the rest of GL's VPN family (ov_plan.FULL_ITEMS:
    # its iptables hooks, its fw3 VPN rules, its mptun cron line, the init links of its VPN-family services, the DNS leftovers of its clients)
    def gl_vpn_present(self):
        """GL's VPN machinery is on this firmware (its route-policy script): only then the family is taken (never a plain OpenWrt's own
        openvpn service)."""
        return os.path.exists(self.root + ov_plan.GL_RTP)

    def full_records(self):
        """The records of the family on flash (the state before the take, ov_plan.FULL_RECORD_NAMES)."""
        return [n for n in ov_plan.FULL_RECORD_NAMES if os.path.exists(self.root + ov_plan.GL_FULL_DIR + '/' + n)]

    def _full(self, b, take=False):
        """The copy as the module uses it: 'full' when the copy says so, when the module takes the family now (take: the setting
        gl_takeover - also for a copy of an older build) or when a record of the family is on flash (the return gives it back)."""
        if not isinstance(b, dict) or b.get('full') is True:
            return b
        if (take and self.settings['gl_takeover'] != 'off') or self.full_records():
            return dict(b, full=True)
        return b

    def gl_full_take(self, why):
        """Take the family off GL now (the hand-off / a rolled-back return): VPN-OWN-280 says what was found and taken. A piece that stays
        is the healer's next check (VPN-OWN-157), never a reason to give the router back to GL."""
        if not self.gl_vpn_present():
            return None
        rc, out, _ = self.ctx.run(['sh', '-s'], ov_plan.full_off_text(ov_plan.FULL_TAKE, False), timeout=60)  # a12-86: no leftovers
        summ = ov_plan.full_summary(out)
        code = self.say(C('OWN-GL-FULL-TAKEN'), [['why', why], ['ok', rc == 0 and summ is not None]] + (summ or []))
        sv = dict(summ or [])
        if summ is not None:
            self._gl_family_said({'kept': [x for x in sv['kept'].split(',') if x and x != '-'],
                                  'unread': ['hooks'] if sv['hooks'] == 'unread' else []})
        return code

    def gl_full_give(self, reason):
        """The return: what the records say goes back to GL (after GL's own start); VPN-OWN-281 names the records left (- = none)."""
        if not self.full_records():
            return None
        rc, out, _ = self.ctx.run(['sh', '-s'], ov_plan.full_on_text(), timeout=60)
        left = ov_plan.full_left(out) if rc == 0 else None
        return self.say(C('OWN-GL-FULL-RETURNED'), [['reason', reason], ['ok', left == []],
                                                     ['left', ','.join(left or []) or ('-' if left == [] else None)]])

    def cmd_enable(self):
        """a12-103 flash: the enable's record in the flash journal ends with the code the enable returns (begun in enable_claim)."""
        code = self._cmd_enable()
        self.tlog_end('enable', code)
        return code

    def _cmd_enable(self):
        refused = self.flash_ro_refused('enable', 'owner')  # a12-107: the enable writes GL's settings and the copies
        if refused:
            return refused
        a = self.mode_allowed()  # stage Б: never without the owner's setting and the confirmed warning
        if not a['ok']:
            return self.say(a['code'], [['full_control', self.settings['full_control']],
                                        ['consent', self.settings['full_control_consent']],
                                        ['warning_version', ov_mode.WARNING_VERSION]])
        if self.mode() != 'off':
            # Nano n82mode X2: like enable_check / cmd_start - an enable over a running / enabling / restoring / unknown mode would let
            # its race back-off (enable_claim) write 'off' over it; nothing is started twice
            return self.say(C('OWN-PLAN-NOOP'), [['mode', self.mode()], ['action', 'enable']])
        g = self.gate()
        if not g['ok']:
            return self.say(g['code'], [['reasons', ','.join(g['reasons'])]])
        # a12-111 rc4c W1: the boot service of the accepted install, before anything is touched. rc5 (critic B2 LOW-1): after the gate -
        # a refused enable (VPN-OWN-466 ...) installs nothing
        svc = self.service_ensure('enable')
        if svc is not None:
            return svc
        model = self.model()
        if model is None:
            return self.say(C('OWN-UCI-UNREADABLE'))
        # Codex 22.11 H5: a GL copy left by an unfinished return to GL is the ORIGINAL GL state: never overwritten
        b = self.gl_backup_read('enable')
        kept = b is not None
        refreshed = False
        if kept and self.mode() == 'off':
            # a12-72e FIX Н6: a copy is kept only while GL still shows our hand-off (an unfinished return); GL running as GL = the copy is
            # stale (the owner may have changed GL since): it goes to gl-backup.prev.json and a fresh copy is taken
            facts = dict(self.gl_facts(auto=True), neutral=os.path.exists(self.root + ov_plan.GL_NEUTRAL))
            if not ov_plan.gl_backup_unfinished(b, facts):
                self.gl_backup_retire()
                kept, refreshed = False, True
        if not kept:
            b = self.gl_backup()
            if not self.gl_backup_write(b):  # A81-08: both copies on flash and read back BEFORE the first change
                return self.say(C('OWN-GL-BACKUP-UNVERIFIED'), [['copies', ','.join(self.GL_COPIES)]])
            # a12-98 G-06 / G-04: GL runs as GL - family records of an earlier episode go aside, the snapshot «before» of THIS takeover
            self.records_stale('enable')
            self.gl_before_write()
        self.boot_notes(model)
        self.wan_mtu_read()
        code = self.enable_claim(kept)  # A81-09: write first, check after
        if code is not None:
            return code
        # a12-97 (critic CRITIC-96-A A-05): an enable starts every walk clean - a walk memory left by an earlier run (a rollback, a
        # reinstall, an exit that did not clear it) is never restored by the first tick of this run (walk_restore)
        self.walk_clear()
        self.stale_devs_drop(model)  # a12-97: a tunnel of ours left from an earlier run never comes up again with its old peer
        t_enable = self.ctx.clock()
        ovtry = False
        if not self.bring_up(model):
            w = self._enable_walk or {}
            # a12-102: every WireGuard member silent -> the pair moves to its OpenVPN member, the full state (pair blackholed until the
            # daemon's OpenVPN carries: the kill switch, never a direct way out; lanes without a wait), then the normal hand-off below
            m2 = self.enable_ovpn_pick(model, w)
            r2 = self.converge(m2, self.want(m2), 'enable-ovpn', async_devs=ov_model.lane_devs(m2)) if m2 is not None else None
            if r2 is not None and r2['phase'] == 'COMMITTED':
                self.save_model(m2)
                self._enable_model, ovtry = m2, True
                self.lanes_sync(m2, force=True)
            else:
                # GL is still on: take ours away completely (no fail-closed - GL's own kill switch is in charge)
                self.converge(model, {'links': [], 'peers': [], 'routes': [], 'rules': [], 'owned': [], 'lanes': []},
                              'enable-abort', fail_closed=False)
                self.set_mode('off')
                if not kept:
                    self.gl_backup_retire()  # GL was never touched: the copy is spent
                # a12-98: the give-up is said with its own code (the page, the journal and Telegram): which servers were tried, how long,
                # which OpenVPN members there are (a12-102: not tried - none, the setting 0, a CLI enable); GL keeps the internet as before
                self.say(C('OWN-ENABLE-ABORTED'), [['wg_tried', ','.join(w.get('tried') or []) or '-'], ['seconds', w.get('s', 0)],
                                                   ['ovpn', ','.join(w.get('ovpn') or []) or '-'], ['ovpn_tried', 0],
                                                   ['why', w.get('why', 'silent' if w.get('tried') else 'plan')
                                                    if m2 is None else 'plan']])
                return self.say(C('OWN-JOURNAL-ROLLED-BACK'), [['step', 'enable']])
        model = self._enable_model or model  # a12-98: the server the enable walk found
        self.dns_ensure(model)
        glo = self.gl_ovpn_read(b)  # a12-97 C1: the hosts GL's OpenVPN clients use, read BEFORE the hand-off stops them
        off = ov_plan.gl_off_steps(b)
        res = ov_exec.apply(self.ctx, off, None, None, self.p('gl-journal.json'), 'gl-off', sync=True)
        if res['phase'] != 'COMMITTED':
            self.restore('enable-gl-off-failed')
            self.enable_ovpn_undo()  # nanohigh (Nano A-hunt H17): the pair back on its WireGuard member (only when the OpenVPN try moved it)
            return res['code']
        self.gl_cool_write(glo)  # from now on the provider may still hold GL's sessions at those hosts
        self.gl_ovpn_gone(glo)  # a12-104 (stand -103 toggle82): no GL OpenVPN process lives on into the mode «on»
        b = self._full(b, take=True)  # a12-84: the rest of GL's VPN family (also when an older copy was kept)
        if ov_plan.gl_full(b):
            self.gl_full_take('enable')
        self.say(C('OWN-GL-TAKEN'), [['items', ','.join(ov_plan.gl_taken(b)) or '-']])  # a12-72e: what GL no longer runs
        self.set_mode('on')
        # a12-98 G-03: an orphan block of the init ends - our own kill switch stands now (its loop sees the mark gone); a12-103 flash: durably
        ov_exec.remove_durable(self.p(self.ORPHAN_MARK))
        t_hand = self.ctx.clock()  # a12-102: the OpenVPN try counts its window and the account's logins from here
        if self.confirm_daemon:  # Codex 22.11 H4: the «enable» button: the controller daemon must be alive and through
            ok, code = self.daemon_start()  # its first pass, else the enable is rolled back to GL
            if not ok:
                if self._locked:  # nanohigh (Nano A-hunt H17): rolled back under our lock - the pair back on its WireGuard member
                    self.enable_ovpn_undo()
                return code
        if ovtry:  # a12-102: the daemon walks the OpenVPN member now; the enable waits for it to carry (or returns to GL)
            return self.enable_ovpn_wait(self._enable_walk or {}, t_enable, t_hand)
        return self.say(C('OWN-ENABLED'), [['tunnels', len(model['tunnels'])],
                                           ['gl_backup', 'kept' if kept else ('refreshed' if refreshed else 'new')]])

    # a12-97 (C1/C2, the internal design notes §3): the GL stop record - which hosts GL's OpenVPN clients were
    # logged in to when the enable stopped them, at which uptime (RAM: a reboot ends every provider session anyway; the boot id guards a
    # record of another boot). The daemon hands it to every OpenVPN executor (_ovlogins_in -> st['glcool'], ov_ovpn.may_try / auth_failed).
    GL_COOL_FILE = 'gl-ovpn-cool.json'

    def gl_ovpn_read(self, b):
        """a12-97 C1: -> {'devs', 'hosts', 'any'} of GL's running OpenVPN clients (ov_plan.GL_OVPN_READ), or None when the copy knows no
        GL OpenVPN client up (nothing to wait for). A client up whose host could not be read -> any=True (every host waits: the safe
        side; the walk's WireGuard carries meanwhile)."""
        up = [i for i in (b or {}).get('up') or [] if isinstance(i, str) and ov_import.GL_OVPN_CLIENT.match(i)]
        if not up:
            return None
        rc, out, _ = self.ctx.run(['sh', '-s'], ov_plan.GL_OVPN_READ, timeout=10)
        r = ov_plan.gl_ovpn_hosts(out if rc == 0 else '')
        if r is None:
            return {'devs': sorted(up), 'hosts': [], 'any': True}
        return {'devs': r['devs'] or sorted(up), 'hosts': r['hosts'], 'any': not r['hosts']}

    def gl_ovpn_gone(self, glo):
        """a12-104 (stand -103 toggle82: GL's OpenVPN got the SIGTERM of `vpn-client stop` at the very end of the gl-off plan and lived
        ~5 s more - its exit notification - while the enable already said «on»; also a client GL brought up after the copy was read, e.g.
        after a raise of the LAN watch: netifd starts it asynchronously): right after the hand-off every GL OpenVPN process
        (ov_plan.GL_OVPN_PIDS, any GL client) is waited for up to GL_GONE_WAIT s; one still there is killed (its command line checked
        again right before the SIGKILL). VPN-OWN-384 when any was seen (devs, waited_s, killed); a client the copy did not know joins the
        stop record (any=true: every host waits gl_cool_wait - the provider may hold its session). The kill switch stands meanwhile.
        -> the clients seen."""
        t0 = self.ctx.clock()
        seen = last = None
        for _ in range(int(ov_plan.GL_GONE_WAIT / ov_plan.GL_GONE_POLL) + 1):  # bounded also with a clock that stands still
            rc, out, _e = self.ctx.run(['sh', '-s'], ov_plan.GL_OVPN_PIDS, timeout=10)
            last = ov_plan.gl_ovpn_pids(out if rc == 0 else '')
            if last is None or not last['pids']:
                break
            seen = last
            if self.ctx.clock() - t0 >= ov_plan.GL_GONE_WAIT:
                break
            self.ctx.sleep(ov_plan.GL_GONE_POLL)
        if seen is None:
            return []
        left = last if last is not None and last['pids'] else None
        if left is not None:
            self.ctx.run(['sh', '-s', 'kill'], ov_plan.GL_OVPN_PIDS, timeout=10)
        self.say(C('OWN-GL-OVPN-LEFT'), [['devs', ','.join(seen['devs'])], ['waited_s', '%.1f' % (self.ctx.clock() - t0)],
                                         ['killed', len(left['pids']) if left else 0]])
        known = (glo or {}).get('devs') or []
        if any(d not in known for d in seen['devs']):
            self.gl_cool_write({'devs': sorted(set(known) | set(seen['devs'])), 'hosts': list((glo or {}).get('hosts') or []), 'any': True})
        return seen['devs']

    def gl_cool_write(self, glo):
        """a12-97 C1: the GL client(s) just stopped (gl_off_steps COMMITTED): the record for the daemon (none = an old one goes) +
        VPN-OWN-360 once (hosts, any, wait_s = ov_ovpn.gl_cool_wait of the owner's settings)."""
        try:
            os.remove(self.r(self.GL_COOL_FILE))
        except OSError:
            pass
        self._glc = None
        if glo is None:
            return
        try:
            ov_exec.write_json(self.r(self.GL_COOL_FILE), {'boot': self.ctx.boot_id(), 'at': self.ctx.clock(), 'hosts': glo['hosts'],
                                                           'any': glo['any'] is True}, sync=False)
        except OSError:
            pass
        wait = ov_ovpn.gl_cool_wait(dict(self.settings['ovpn'], stops=self.settings['stops']))
        self.say(C('OWN-OVPN-GL-SESSION'), [['hosts', ','.join(glo['hosts']) or '-'], ['any', glo['any'] is True],
                                            ['devs', ','.join(glo['devs']) or '-'], ['wait_s', wait]])

    def _glcool_now(self, now):
        """a12-97 C1/C2: the GL stop record of this boot while its window lasts (ov_ovpn.GL_COOL_AUTH) -> the st['glcool'] value or None.
        a12-98 (Nano ret97 X1): the file is looked at on every call (a few bytes in RAM) and parsed again only when its text changed -
        the enable writes it in ANOTHER process (the RPC worker): a second enable of the same boot (off, on again while the daemon lives)
        replaces the record, and the daemon follows (before, the first record stayed cached forever and the new window never applied)."""
        try:
            with open(self.r(self.GL_COOL_FILE), 'rb') as f:
                raw = f.read()
        except OSError:
            raw = None
        if raw is None:
            self._glc = None
            return None
        c = getattr(self, '_glc', None)
        if not (isinstance(c, tuple) and c[0] == raw):
            try:
                x = ov_exec.twin_norm(self.GL_COOL_FILE, json.loads(raw.decode('utf-8')))
            except ValueError:
                x = None
            c = self._glc = (raw, x)
        g = c[1]
        if not isinstance(g, dict) or g.get('boot') != self.ctx.boot_id():
            return None
        v = ov_ovpn.glcool_norm(g)
        if v is None or not 0 <= now - v['at'] < ov_ovpn.GL_COOL_AUTH:
            return None
        return v

    def stale_devs_drop(self, model):
        """a12-97 (toggle82 -96 11:26: own_tunnels_up FAIL after «return to GL -> enable again»): the enable starts from mode 'off' - a link
        of a tunnel of ours that still exists (a removal at the return that failed silently, a crash) would be taken over by the bring-up
        with its old peer, keys and handshake. Such links are removed first (blind, like _remove_ours), VPN-OWN-362 names them; the
        bring-up then creates every tunnel anew (WireGuard: a fresh handshake)."""
        devs = [t['dev'] for t in model.get('tunnels', []) if isinstance(t.get('dev'), str)
                and os.path.exists('%s/sys/class/net/%s/ifindex' % (self.root, t['dev']))]
        for d in devs:
            self.ctx.run(['ip', 'link', 'del', 'dev', d])
        if devs:
            self.say(C('OWN-ENABLE-STALE-DEV'), [['devs', ','.join(devs)]])
        return devs

    confirm_daemon = False
    daemon_wait = 120

    # A81-08 (Fable review of -81): the return to GL rested on ONE file. Now two copies are written at the hand-off (each atomic and synced,
    # then read back and compared with what was written - else the enable stops before the first change, VPN-OWN-223); the reader takes
    # the first good one (the second = VPN-OWN-224). Neither good: an automatic return never hands the router to GL blind - the kill switch
    # stays and the owner is told (VPN-OWN-226); the owner's button runs the emergency return (ov_plan.gl_backup_emergency, VPN-OWN-225).
    GL_COPIES = ('gl-backup.json', 'gl-backup.2.json')

    def gl_backup_read(self, say=None):
        """-> the first good copy of GL (A81-06: a Lua-written one reads alike, ov_exec.read_json) or None. say = the reason named in
        VPN-OWN-224 when only the second copy is good (None = quietly)."""
        for i, name in enumerate(self.GL_COPIES):
            b = ov_exec.read_json(self.p(name))
            if ov_plan.gl_backup_ok(b):
                if i and say:
                    self.say(C('OWN-GL-BACKUP-SPARE'), [['reason', say], ['copy', name]])
                return b
        return None

    def gl_backup_any(self):
        """A81-08: a copy file exists (good or not): GL was switched off by the module and is not back yet."""
        return any(ov_exec.ro_exists(self.p(n)) for n in self.GL_COPIES)

    def gl_backup_write(self, b):
        """A81-08: both copies written (atomic, synced) and each read back equal to b -> True; else the copies are removed (GL is still
        untouched) -> False."""
        try:
            for name in self.GL_COPIES:
                ov_exec.write_json(self.p(name), b, sync=True)
            ok = all(ov_exec.read_json(self.p(n)) == b for n in self.GL_COPIES)
        except (OSError, ValueError, TypeError):
            ok = False
        if not ok:
            for name in self.GL_COPIES:
                try:
                    os.remove(self.p(name))
                except OSError:
                    pass
        return ok

    def gl_backup_retire(self):
        """The copy is spent (GL back, or GL never touched): kept as gl-backup.prev.json; the second copy goes (A81-08)."""
        for name in self.GL_COPIES:  # a12-103 flash: the rename and the removal are on flash at return (directory fsync)
            if ov_exec.replace_durable(self.p(name), self.p('gl-backup.prev.json')):
                break
        ov_exec.remove_durable(self.p('gl-backup.2.json'))

    def _return_needs_owner(self, reason):
        """A81-08: no copy of GL reads - an automatic return never hands the router to GL blind: the kill switch stays, the owner is told
        once per reason in this process (VPN-OWN-226); the button «Вернуть управление GL» runs the emergency return."""
        if reason not in self._needs_owner:
            self._needs_owner.add(reason)
            self.say(C('OWN-RETURN-NEEDS-OWNER'), [['reason', reason], ['mode', self.mode()],
                                                   ['copies', ','.join(n for n in self.GL_COPIES if ov_exec.ro_exists(self.p(n))) or '-']])
        return C('OWN-RETURN-NEEDS-OWNER')

    def daemon_alive(self, pid):
        """Codex 22.11 H4/M5: the pid is a live module daemon (its cmdline names ov_main and daemon), not a reused pid."""
        if not isinstance(pid, int) or isinstance(pid, bool):
            return False
        try:
            with open('%s/proc/%d/cmdline' % (self.root, pid), 'rb') as f:
                cmd = f.read(4096)
        except OSError:
            return False
        return b'ov_main' in cmd and b'daemon' in cmd

    def daemon_start(self):
        """Codex 22.11 H4: start the service (procd -> early + daemon) and wait for a heartbeat of the first controller
        pass (ready) from a live module daemon; on failure the enable is rolled back to GL -> (ok, code)."""
        self.unlock()  # the init's `early` and the daemon take the module lock themselves
        if self.root:
            ov_exec.write_json(os.path.join(self.root, 'daemon-start.json'), [self.SERVICE_DST, 'start'], sync=False)
        else:
            self.ctx.run([self.SERVICE_DST, 'start'])
        t0 = self.ctx.clock()
        why = 'timeout'
        while True:
            hb = ov_exec.read_json(self.r('heartbeat.json'))
            if isinstance(hb, dict) and hb.get('ready') is True and self.daemon_alive(hb.get('pid')):
                return True, None
            if self.mode() != 'on':  # the daemon's own boot handed control back
                why = 'mode-' + self.mode()
                break
            if self.ctx.clock() - t0 >= self.daemon_wait:
                break
            self.ctx.sleep(0.5)
        code = self.say(C('OWN-DAEMON-DEAD'), [['why', why], ['waited', self.daemon_wait]])
        if why == 'timeout' and self.lock(60):
            self.restore('enable-daemon-dead')
        return False, code

    def wan_ready(self):
        rc, out, _ = self.ctx.run(['ip', '-j', '-4', 'route', 'show', 'default'])
        try:
            return rc == 0 and any(isinstance(x, dict) and x.get('dst') == 'default'
                                   and not str(x.get('dev', '')).startswith(ov_import.DEV_PREFIX) for x in json.loads(out))
        except ValueError:
            return False

    def boot_notes(self, model):
        """Stage A: unreadable settings = the strictest variant (№22, VPN-OWN-103); more tunnels than free account
        sessions (№7, VPN-OWN-097 - a server change needs one more session for a moment, make-before-break)."""
        if self.settings_bad:
            self.say(C('OWN-SETTINGS-UNREADABLE'), [['file', self.p('settings.json')], ['mode', 'strict']])
        budget = self.settings['account_sessions'] - self.settings['sessions_others']
        if len(model.get('tunnels', [])) + 1 > budget:
            self.say(C('OWN-SESSION-BUDGET'), [['tunnels', len(model.get('tunnels', []))], ['budget', budget],
                                               ['others', self.settings['sessions_others']]])

    def cmd_early(self):
        """Run SYNCHRONOUSLY by the init script (START=19): rc.d finishes S19 before netifd (S20) brings br-lan and the
        WAN up, so the LAN can never forward before both kill switches stand (the daemon starts asynchronously and
        could lose that race). Routing kill switch + nft kill-switch-only state; nothing else, no waiting."""
        mode = self.mode()
        # Codex 22.11 H3: anything but both kill switches proven = VPN-OWN-136 (perm, exit 1): the init then sets its
        # independent minimal block (forwarding off) that the module lifts only at a proven state (guard_lift)
        if mode == 'unknown':  # Opus 22.11 OP-M7: an unreadable mode file is never «off»: the guard, the daemon decides
            self.say(C('OWN-MODE-MISSING') if ov_exec.read_json(self.p('mode.json')) is None else C('OWN-MODE-UNKNOWN'),
                     [['when', 'early']])
            return self.say(C('OWN-BOOT-GUARD'), [['mode', mode], ['why', 'mode-unknown']])
        if mode in ('enabling', 'restoring'):  # Codex 22.11 H2: interrupted transition, the daemon recovers it
            return self.say(C('OWN-BOOT-GUARD'), [['mode', mode], ['why', 'interrupted']])
        if mode != 'on':
            return self.say(C('OWN-OFF'))
        model = self.model()
        if model is None:
            self.say(C('OWN-UCI-UNREADABLE'))
            return self.say(C('OWN-BOOT-GUARD'), [['why', 'no-model']])
        if self.settings_bad:  # stage A (№22): the strictest variant already at S19
            self.say(C('OWN-SETTINGS-UNREADABLE'), [['file', self.p('settings.json')], ['mode', 'strict']])
        full = self.want(model)
        routed = self.killswitch_routes(model)
        live = self.kernel(model)['observed']
        if live is not None and live.get('links') and live.get('nft_present'):
            r0 = {'phase': 'COMMITTED', 'kept': True}  # a service start on a running mode (H4) keeps the live tunnels
        else:
            r0 = self.converge(model, ov_exec.closed(full), 'killswitch')
        nft = bool(r0 and r0['phase'] == 'COMMITTED')
        if not (routed and nft):
            return self.say(C('OWN-BOOT-GUARD'), [['owned', ','.join(full['owned'])], ['routing', routed], ['nft', nft],
                                                  ['why', 'killswitch']])
        return self.say(C('OWN-BOOT-KILLSWITCH'), [['owned', ','.join(full['owned'])], ['routing', routed],
                                                    ['nft', nft], ['kept', bool(r0.get('kept'))], ['early', True]])

    GUARD_TABLE = 'homensai_ov_guard'

    def guard_lift(self, by):
        """Codex 22.11 H3: lift the init's minimal block (<ram>/guard.json) at a proven state: our nft kill switch
        committed or GL back with its route confirmed; the forwarding values from before the block come back."""
        g = ov_exec.read_json(self.r('guard.json'))
        if g is None:
            return False
        g = g if isinstance(g, dict) else {}
        f4 = g.get('forward4') if g.get('forward4') in ('0', '1') else '1'
        f6 = g.get('forward6') if g.get('forward6') in ('0', '1') else '1'
        # Opus 22.11 OP-L3: the results are checked; a block that is still there (or a forwarding value not set) keeps
        # guard.json - the lift is repeated at the next proven state, never forgotten (VPN-OWN-146)
        failed = []
        if self.ctx.run(['nft', 'delete', 'table', 'inet', self.GUARD_TABLE])[0] != 0 and \
                self.ctx.run(['nft', 'list', 'table', 'inet', self.GUARD_TABLE])[0] == 0:
            failed.append('nft')  # the delete failed and the table is still listed (a missing table is fine)
        ipt = os.path.exists(self.r(ov_plan.GUARD_IPT_MARK))  # a12-106: the init's iptables fallback of the guard (VPN-OWN-387)
        if ipt and self.ctx.run(['sh', '-c', ov_plan.GUARD_IPT_LIFT])[0] != 0:
            failed.append('iptables')
        for key, val in (('net.ipv4.ip_forward', f4), ('net.ipv6.conf.all.forwarding', f6)):
            if self.ctx.run(['sysctl', '-w', '%s=%s' % (key, val)])[0] != 0:
                failed.append(key)
        if failed:
            self.say(C('OWN-GUARD-LIFT-FAILED'), [['by', by], ['failed', ','.join(failed)]])
            return False
        for name in ('guard.json',) + ((ov_plan.GUARD_IPT_MARK,) if ipt else ()):
            try:
                os.remove(self.r(name))
            except OSError:
                pass
        self.say(C('OWN-BOOT-KILLSWITCH'), [['guard', 'lifted'], ['by', by], ['forward_ipv_four', f4], ['forward_ipv_six', f6]])
        return True

    def cmd_recover(self, by='watchdog'):
        """Codex 22.11 H2/H6: the watchdog's way out of an interrupted enabling/restoring (nobody holds the lock)."""
        mode = self.mode()
        if mode == 'unknown':
            return self._unknown_mode(by)
        if mode not in ('enabling', 'restoring'):
            return self.say(C('OWN-PLAN-NOOP'), [['mode', mode], ['action', 'recover']])
        if mode == 'restoring' and self.holding():  # (14): not an interrupted return - the block waits for GL's VPN
            return self.hold_check(by)
        self.say(C('OWN-INTERRUPTED'), [['mode', mode], ['by', by]])
        return self.restore(by + '-' + mode)

    def _unknown_mode(self, by):
        """Opus 22.11 OP-M7: mode.json unreadable / empty / unknown value. With a GL copy the return to GL runs (the safe
        side: our kill switch and the boot block stay until GL is proven back); without a copy GL was never touched: the
        mode is `off`, the block goes."""
        marks = ov_mode.takeover_marks(self.conf)
        if ov_exec.read_json(self.p('mode.json')) is None:  # A81-10: the file is gone, a takeover mark says GL was switched off by us
            self.say(C('OWN-MODE-MISSING'), [['when', by], ['marks', ','.join(marks) or '-']])
        else:
            self.say(C('OWN-MODE-UNKNOWN'), [['when', by]])
        if self.gl_backup_read(by) is not None:
            return self.restore(by + '-unknown')
        if marks:  # A81-08/10: a copy that does not read or a GL file parked by the hand-off: GL is off by us - never «off» blind
            return self._return_needs_owner(by + '-unknown')
        self.set_mode('off')
        self.guard_lift(by + '-no-copy')
        self.walk_clear()  # a12-95 (Nano n95og2): this way to `off` forgets the walk memory too
        return C('OWN-MODE-UNKNOWN')

    def cmd_boot(self):
        mode = self.mode()
        # a12-103 flash (owner 29.11: «гарантия после обрыва»): the temporary files of a write the power cut go, and every transition
        # the cut interrupted is recorded with what this boot does with it - before the boot's own transitions open their records
        self.flash_sweep()
        self.tlog_boot({'on': 'continue', 'off': 'none', 'enabling': 'return-gl', 'restoring': 'return-gl'}.get(mode, 'unknown'))
        if mode == 'unknown':
            return self._unknown_mode('boot')
        if mode in ('enabling', 'restoring'):  # power cut in the middle of enable / restore: GL back, finish cleanly
            self.say(C('OWN-INTERRUPTED'), [['mode', mode]])
            return self.restore('boot-' + mode)  # the init's guard holds the LAN closed until GL is proven back
        if mode != 'on':
            return self.say(C('OWN-OFF'))
        a = self.mode_allowed()
        if not a['ok'] and not a['bad']:  # stage Б: the owner turned the setting off - everything goes back to GL
            self.say(a['code'], [['when', 'boot']])
            return self.restore('setting-off')
        g = self.gate(boot=True)
        if not g['ok'] and not ov_gate.confirmed(g, g.get('unread')):
            # Fable F-M3: an unread fact is not a refusal - stay with the kill switch, the tick gate reads again
            self.say(C('OWN-GATE-UNREADABLE'), [['facts', ','.join(g.get('unread') or [])],
                                               ['reasons', ','.join(g['reasons'])], ['when', 'boot']])
        elif not g['ok']:
            self.say(g['code'], [['reasons', ','.join(g['reasons'])]])
            return self.restore('boot-gate')
        gj = ov_exec.read_json(self.p('gl-journal.json'))
        if isinstance(gj, dict) and isinstance(gj.get('journal'), dict):
            act = ov_journal.on_boot(gj['journal'], self.ctx.boot_id())
            if act['action'] in ('gl-revert', 'gl-restore'):
                self.say(act['code'], [['action', act['action']]])
                return self.restore('boot-' + act['action'])
        model = self.model()
        if model is None:
            return self.restore('boot-no-model')
        model, moved = ov_prov.boot_model(model)  # critic -111 C1 / M1 (G20): the boot starts on the main provider, the lanes on their own
        if moved:
            self.save_model(model)
        self.boot_notes(model)
        full = self.want(model)
        routed = self.killswitch_routes(model)  # nft-independent: LAN -> blackhole until our route
        live = self.kernel(model)['observed']
        if live is not None and live['links'] and live.get('nft_present'):
            # Ф2 kernel-lab finding: a daemon restart in the SAME boot (procd respawn, an owner restart) found our live
            # tunnels and planned them down to the kill-switch-only state = a full LAN outage + new interfaces. Our
            # objects and the kill switch are there: keep them, the pair plan below is a diff (usually empty)
            r0 = {'phase': 'COMMITTED', 'kept': True}
        else:
            r0 = self.converge(model, ov_exec.closed(full), 'killswitch')
        self.say(C('OWN-BOOT-KILLSWITCH'), [['owned', ','.join(full['owned'])], ['routing', routed],
                                             ['nft', bool(r0 and r0['phase'] == 'COMMITTED')], ['kept', bool(r0 and r0.get('kept'))]])
        if r0 and r0['phase'] == 'COMMITTED':
            self.guard_lift('boot-killswitch')  # Codex 22.11 H3: the policy is proven
            # a12-108 laneboot (stand -107 30.11 01:12:02, reboot_lanes83: the PC probe to a lane-list address left through the PAIR, DE,
            # 0.5 s after the pair began to carry): the kill switch has the lane rules, blackholes and mark rules, but after a reboot the
            # lane sets are new and EMPTY - filled only after boot-all, so for the whole boot-pair -> boot-all window a lane target got no
            # mark and the pair's `iif br-lan` rule carried it. The sets are filled here, before boot-pair: a lane target is marked from the
            # first packet and finds only the lane table's blackhole until the lane tunnel is up (the strict lane rule). A lane the owner
            # switched off (LANE_OFF 'pair') has no set or rule (lanes_sync and the plans work on the effective model): it goes with the pair
            self.lanes_sync(model, force=True)
        t0 = self.ctx.clock()
        while not self.wan_ready():
            if self._daemon:
                self.heartbeat()
            if self.ctx.clock() - t0 >= self.settings['wan_wait']:
                self.say(C('OWN-WAN-WAIT'), [['seconds', self.settings['wan_wait']]])
                break
            self.ctx.sleep(0.5)
        self.wan_mtu_read()  # stage A (R10): the tunnels get WAN MTU - 80 from the first plan with a WAN
        if r0 and r0.get('kept'):
            # a72d O5: our tunnels are already up (a service start right after «Включить», a respawn): the pair-only plan would take the
            # other tunnels (lanes) DOWN and boot-all would build them again with a new handshake wait (stage V: VPN-OWN-051 after 44 s
            # instead of ~10 s). Straight to the full state - a diff, usually empty.
            r1 = r0
        else:
            r1 = self.converge(model, self.want(model, self.pair_ids(model)), 'boot-pair')
        if r1 and r1['phase'] == 'COMMITTED':
            self.bt_mark('tun')  # a12-108 tg: the «Own VPN» tunnels of the boot are up (the Telegram timeline)
            self.dns_ensure(model)
            # Nano ae70095b X2: the full state AFTER the WAN MTU read (else boot-all would undo the WAN MTU of boot-pair)
            # a12-103 (stand powercut t4: the lanes came back minutes after the pair): like the enable (-73 indep, ov_model.lane_devs) the boot
            # never waits for a lane tunnel's handshake - a silent lane server rolled the whole boot-all back (lanes down, lanes_sync skipped)
            # and every lane was rebuilt only by the tick's lane walk, which runs only on a tick the pair has nothing to do; the lane's own walk
            # judges it by the next probes
            r2 = self.converge(model, self.want(model), 'boot-all', async_devs=ov_model.lane_devs(model))
            if r2 and r2['phase'] == 'COMMITTED':
                self.lanes_sync(model, force=not (r0 and r0['phase'] == 'COMMITTED'))  # Ф3: forced only when the kill switch did not fill (a12-108)
        else:
            self.boot_cold()  # a12-102: the boot pair got no handshake - the cold WAN window of the boot
        return C('OWN-PLAN-READY')

    def boot_cold(self):
        """a12-102 (stand -101 c3, power cut: the default route of the Wi-Fi repeater WAN was there, the WAN itself answered only at ~123 s;
        the boot pair waited 10 s -> VPN-OWN-085 -> rollback): after a boot pair that did not come up the cold WAN window starts now
        (ctl.json wan_up); while the WAN does not answer yet the controller is told it is down (wan 'down', wan_dn, wan_since), so its
        first WAN-up starts the window again and forgets the marks made meanwhile (ov_ctl.decide). Setting wan_cold 0 = nothing."""
        if not (self.settings.get('wan_cold') or 0) > 0:
            return None
        now = self.ctx.clock()
        up = self.wan_up()
        if up:
            # walkfix M1 (review B M1): the WAN answers outside the VPN already - the boot pair's silence is the servers' (a power cut during a
            # provider outage): no cold window, the walk and the reserve hand-over (exhausted, G11 / VPN-OWN-560) follow the same rules as
            # without a reboot (before: exhausted() was False for the whole 180 s window). The window stays for a WAN that does not answer yet
            return None
        st = ov_exec.read_json(self.r('ctl.json'))
        st = st if isinstance(st, dict) else {}
        st['wan_up'] = now
        if not up:
            st['wan'] = 'down'
            st['wan_dn'] = now
            st['wan_since'] = now
        ov_exec.write_json(self.r('ctl.json'), st, sync=False)
        return self.say(C('OWN-WAN-COLD'), [['seconds', self.settings['wan_cold']], ['boot', True], ['wan', bool(up)]])

    RTT = re.compile(r'= [0-9.]+/([0-9.]+)/')

    def probe(self, dev, timeout=1):
        """Ф2 (C-3): a probe THROUGH the tunnel (ping -I dev), two independent targets, timeout from the measured RTT ->
        {'ok', 'rtt' (ms, the summary average of iputils and busybox ping)}."""
        for t in self.settings['probe_targets'][:2]:
            rc, out, _ = self.ctx.run(['ping', '-n', '-q', '-c', '1', '-W', str(timeout), '-I', dev, t], timeout=timeout + 2)
            if rc == 0:
                m = self.RTT.search(out)
                return {'ok': True, 'rtt': float(m.group(1)) if m else None}
        return {'ok': False, 'rtt': None}

    def wan_up(self):
        """Ф2 (ROADMAP 11): «no WAN» != «tunnel dead». The WAN is up when main has a default route that is not ours AND
        a probe OUTSIDE the VPN (the router's own ping through main, never LAN traffic) answers."""
        if not self.wan_ready():
            return False
        for t in ((self.settings['wan_targets'] or []) or self.settings['probe_targets'])[:2]:
            if self.ctx.run(['ping', '-n', '-q', '-c', '1', '-W', '1', t], timeout=3)[0] == 0:
                self._wan_tcp = False
                return True
        # Ф3 (Ф2 open item): a provider that filters ICMP must not make the module think the WAN is down - a TCP
        # connection outside the VPN (curl through main: 0 = answer, 52/56/35 = connected then closed) counts as up
        for hp in (self.settings['wan_tcp'] or [])[:2]:
            m = HOSTPORT.match(hp) if isinstance(hp, str) else None
            if not m or not ov_import.ipv4(m.group(1)) or not 1 <= int(m.group(2)) <= 65535:
                continue
            rc = self.ctx.run(['curl', '-s', '-o', '/dev/null', '--connect-timeout', '1', '--max-time', '2',
                               'http://%s:%s/' % (m.group(1), m.group(2))], timeout=4)[0]
            if rc in (0, 1, 8, 18, 35, 52, 56):
                if not self._wan_tcp:
                    self.say(C('OWN-WAN-TCP'), [['target', hp], ['rc', rc]])
                self._wan_tcp = True
                return True
        return False

    # owner 23.11 (stage V behaves LIKE THE PRODUCT): the product's own recovery/walk settings (UCI homensai_vpn.main) are the
    # source of truth for the return after an emergency switch and the walk order; read when the daemon starts and every
    # PRODUCT_EVERY s. a12-98 AR-06 (the precedence, one rule - product_apply): a value the product's UCI gives WINS over the same key of
    # the module's settings.json; settings.json is only the fallback for a value that cannot be read (VPN-OWN-140, the strict fallback)
    # and the home of the module-only keys (bridge, hold_gl, stops, ovpn, the lanes) - those are never read from the UCI.
    PRODUCT_UCI = ('recovery_return_policy', 'recovery_primary_stable', 'recovery_rescue_stable', 'recovery_priority_member',
                   'server_order', 'server_first', 'server_first_total', 'server_warm', 'server_warm_every', 'server_first_fresh_s',
                   'lanes_character', 'net_freeze_reboot', 'account_sessions_limit', 'account_sessions_other',
                   'online_carrier_s', 'online_reserve_s', 'online_sweep_s', 'online_fresh_s', 'online_strict')  # a13-137 stage 5
    PRODUCT_EVERY = 60

    # owner 23.11 (17:00, «мы забираем на себя всё»): while the mode is on the tunnels have ONE owner. GL's own switching scripts
    # (/usr/bin/tunnel-switch.sh, 99-vpn-client-tunnel-switch, vpn-failover-watcher.sh; GL itself reorders /etc/vpn_profiles.d/profile*)
    # must not compete. The mode turns GL's client off (uci auto=0, vpn-client disable/stop, interfaces down: ov_plan.gl_off_steps), the
    # scripts act only on GL's own interfaces. Read-only here: a switch in progress (tunnel-switch.sh) refuses the enabling (VPN-OWN-048),
    # and the daemon reports (VPN-OWN-152, once per change) when a script runs or the profile files change while the mode is on.
    GL_SWITCH_PROCS = ('tunnel-switch.sh', 'vpn-failover-watcher.sh')
    GL_PROFILES_CMD = ['sh', '-c', 'cat /etc/vpn_profiles.d/* 2>/dev/null | sha256sum']
    GL_WATCH_EVERY = 60

    def gl_failover(self):
        """-> {'running': [GL switching scripts found in `ps w`], 'profiles': 12 hex of the hash of /etc/vpn_profiles.d | None}"""
        rc, out, _ = self.ctx.run(['ps', 'w'])
        running = sorted(n for n in self.GL_SWITCH_PROCS if rc == 0 and n in (out or ''))
        rc, out, _ = self.ctx.run(self.GL_PROFILES_CMD)
        m = re.match(r'([0-9a-f]{64})\b', out or '') if rc == 0 else None
        return {'running': running, 'profiles': m.group(1)[:12] if m else None,
                'hotplug': os.path.exists(self.root + ov_plan.GL_HOTPLUG)}  # True = GL's failover trigger is in the hotplug directory

    def gl_watch(self, force=False):
        now = self.ctx.clock()
        if not force and self._glw_t is not None and now - self._glw_t < self.settings['gl_watch']:
            return
        self._glw_t = now
        self.service_refresh()  # F80-3
        self.gl_heal(now)  # a12-93: the check's own time (see gl_heal)
        g = self.gl_failover()
        if self._glw0 is None:
            self._glw0 = g['profiles']  # the profile files as they were when the daemon started
            ov_exec.write_json(self.r('gl-profiles.json'), {'profiles': g['profiles']}, sync=False)  # the status (a separate process) compares with it
        changed = g['profiles'] is not None and self._glw0 is not None and g['profiles'] != self._glw0
        key = (tuple(g['running']), changed, g['hotplug'])
        if (g['running'] or changed or g['hotplug']) and key != self._glw_key:
            self.say(C('OWN-GL-FAILOVER-ACTIVE'), [['scripts', ','.join(g['running']) or '-'], ['profiles_changed', changed],
                                                    ['gl_hotplug', g['hotplug']]])
        self._glw_key = key

    # a12-72e (owner 24.11 08:20): the healer. While the mode is on, a taken GL item that came back (a firmware / GL package update, the GL
    # pages) is taken again the same way (VPN-OWN-157, ok=false = retried at the next check, said once per item until it works again).
    # Runs under the module lock (the daemon calls gl_watch inside it), never during a return to GL (mode not 'on').
    # a12-93 (stand -91 reboot 27.11 09:37, VPN-OWN-157 hooks at 35 s then only at 150 s): `t0` = the time the check STARTED (gl_watch's
    # own clock). The pause of an item counts from it, not from the end of the reads (the family read takes up to FULL_READ_TIMEOUT s):
    # with the end time a faster read at the next check found the item still «not due» and GL's hook stayed one more period (120 s).
    def gl_heal(self, t0=None):
        t0 = self.ctx.clock() if t0 is None else t0
        if self.mode() != 'on':
            return []
        b = self.gl_backup_read()
        if b is None:
            return []
        b = self._full(b, take=True)  # a12-84: the family is watched too (a copy of an older build as well)
        full = ov_plan.gl_full(b)
        facts = self.gl_facts(True, True, full)  # -73 indep: the clients' autostart and state too
        if full and 'full' in facts:
            self._beat()  # F84-01: the family read may take up to FULL_READ_TIMEOUT s - the watchdog sees us alive
            self._gl_family_said(facts.get('full'))
        drift = ov_plan.gl_drift(b, facts)
        st = ov_exec.read_json(self.r('gl-takeover.json'))
        st = st if isinstance(st, dict) else {}
        fam = facts.get('full') if full and 'full' in facts else st.get('family')
        if not drift and fam == st.get('family'):
            return []
        healed = st.get('healed') if isinstance(st.get('healed'), dict) else {}
        failed = st.get('failed') if isinstance(st.get('failed'), list) else []
        nxt = st.get('next') if isinstance(st.get('next'), dict) else {}
        fails = st.get('fails') if isinstance(st.get('fails'), dict) else {}
        now = t0
        due = [i for i in drift if not (isinstance(nxt.get(i), (int, float)) and not isinstance(nxt.get(i), bool)
                                        and now < nxt[i] - ov_plan.HEAL_EARLY)]

        def took(item, ok, family):
            nonlocal failed
            if ok:
                n = healed.get(item)
                healed[item] = (n if isinstance(n, int) and not isinstance(n, bool) else 0) + 1
                nxt[item] = now + ov_plan.gl_heal_wait(healed[item], self.settings['gl_watch'], self.settings, item)  # Nano a72e p2 X3: back-off
                failed = [x for x in failed if x != item]
                fails.pop(item, None)
                self.say(C('OWN-GL-RETAKEN'), [['item', item], ['ok', True]])
                return
            if family:  # F84-04: a family piece that does not go is retried with a growing pause (no flash write every minute)
                k = fails.get(item)
                fails[item] = (k if isinstance(k, int) and not isinstance(k, bool) else 0) + 1
                nxt[item] = now + ov_plan.gl_heal_wait(fails[item], self.settings['gl_watch'], self.settings)
            if item not in failed:
                failed.append(item)
                self.say(C('OWN-GL-RETAKEN'), [['item', item], ['ok', False]])
        for item in [i for i in due if i not in ov_plan.FULL_ITEMS]:
            # -73 indep: the command from the facts just read (the GL VPN rules / clients / autostart that came back)
            argv, stdin = ov_plan.gl_heal_cmd(item, b, facts)
            rc, _, _ = self.ctx.run(argv, stdin)
            took(item, rc == 0, False)
        batch = ov_plan.gl_heal_batch([i for i in due if i in ov_plan.FULL_ITEMS])
        if batch:  # F84-01: ONE family command per tick (bounded), a heartbeat after it; the rest stays due for the next ticks
            rc, _, _ = self.ctx.run(['sh', '-s'], ov_plan.full_off_text(batch, True), timeout=ov_plan.FULL_ITEM_TIMEOUT)
            self._beat()
            for item in batch:
                took(item, rc == 0, True)
        try:  # a full tmpfs never stops the daemon (the counters are for the observer only)
            ov_exec.write_json(self.r('gl-takeover.json'), {'healed': healed, 'failed': failed, 'next': nxt, 'fails': fails,
                                                            'family': fam}, sync=False)  # F84-06: the last family read (the status)
        except OSError:
            pass
        return drift

    def _beat(self):
        """F84-01: a heartbeat in the middle of a long step of the daemon (the readiness it already had)."""
        if self._daemon:
            self.heartbeat(self._hb_ready)

    def _gl_family_said(self, fam):
        """F84-03 / F84-08: a remote-access service left running (VPN-OWN-282) and GL's hooks not checked on fw4 (VPN-OWN-283) - said when
        they change (RAM: gl-family-said.json), never every minute."""
        if not isinstance(fam, dict):
            return
        kept, unread = sorted(fam.get('kept') or []), sorted(fam.get('unread') or [])
        old = ov_exec.read_json(self.r('gl-family-said.json'))
        old = old if isinstance(old, dict) else {}
        if old.get('kept') == kept and old.get('unread') == unread:
            return
        if kept and kept != old.get('kept'):
            self.say(C('OWN-GL-REMOTE-KEPT'), [['kept', ','.join(kept)]])
        if unread and unread != old.get('unread'):
            self.say(C('OWN-GL-HOOKS-UNREAD'), [['items', ','.join(unread)], ['why', 'fw4']])
        try:
            ov_exec.write_json(self.r('gl-family-said.json'), {'kept': kept, 'unread': unread}, sync=False)
        except OSError:
            pass

    def status_guard_of(self, k, fw=None):
        """a12-94 B-06: status.guard of a kernel read (the tests of both twins call it through the App; fw = the backend to judge by,
        default the detected one)."""
        return status_guard(k, fw or self.fw_backend())

    def product_apply(self, force=False):
        """One source of truth (owner 23.11): what the product's Settings say is applied whenever it can be read; the module's own
        settings.json is only the fallback for a value that cannot be read (and the home of the module-only keys)."""
        if self.settings['follow_product'] is not True:
            return
        now = self.ctx.clock()
        if not force and self._prod_t is not None and now - self._prod_t < self.PRODUCT_EVERY:
            return
        self._prod_t = now
        unread = []
        vals = {k: self._uci_fact('homensai_vpn.main.' + k, k, unread) for k in self.PRODUCT_UCI}
        applied = product_map({k: v for k, v in vals.items() if k not in unread})
        chars = applied.pop('lane_chars', None)
        nw = applied.pop('netwd_enabled', None)
        self.settings.update(applied)
        if chars is not None:
            self._lane_chars = chars
        if nw is not None:
            self.settings['netwd'] = dict(self.settings['netwd'] if isinstance(self.settings['netwd'], dict) else {}, enabled=nw)
        shown = dict(applied, **({'lane_chars': chars} if chars is not None else {}), **({'netwd_enabled': nw} if nw is not None else {}))
        # Fable a1280 H1: the one-shot status has no memory (_prod is empty every time): its line at every poll pushed the real events out.
        # a12-108 (stand 29.11 19:17: a line every ~11 s - every one-shot RPC process (servers_get, edit, ...) has the same empty _prod):
        # ONLY the daemon says it, and only on a real change; a one-shot process never
        if self._daemon and shown != self._prod and not self._status_only:
            self._event('product-settings ' + json.dumps(shown, sort_keys=True))
        self._prod = shown

    # E82-03 (review -82): the keys the page «Настройки» saves (cmd_setting) - the running daemon takes them over when cmd_setting (another
    # process) marks <ram>/settings.changed; the other keys of settings.json (lanes, lab keys) still apply at the next start of the mode
    RELOAD_KEYS = ('warm_best', 'fails_needed') + BRIDGE_KEYS + ('hold_gl', 'bridge', 'stops', 'ovpn', 'net_mode', 'direct_ifaces',  # a12-107
                                                              'usb_logs', 'usb_state', 'usb_warn_new', 'news', 'news_channel', 'gl_ui', 'nord_keys',  # a12-111 nordkeys: + nord_keys; a12-111 glui: + gl_ui; a12-111 glog / wear: + 'glog', 'glog_flash', 'glog_flash_mb', 'glog_usb_mb', 'glog_flash_hours', 'glog_flash_hours_nostick', 'glog_usb_days', 'flash_rated_cycles'
                                                              'glog', 'glog_flash', 'glog_flash_mb', 'glog_usb_mb', 'glog_flash_hours', 'glog_flash_hours_nostick', 'glog_usb_days', 'flash_rated_cycles') + ANALOG_KEYS + ('tput_url', 'test') + TEST_KEYS + PROV_KEYS + LOSS_KEYS + ONLINE_KEYS  # a13-137: + ONLINE_KEYS; a12-112 loss: + LOSS_KEYS; a12-107: + usb_logs; a12-108: + usb_state; a12-110: + usb_warn_new, news, news_channel, the analog keys, tput_url
    RELOAD_FLAG = 'settings.changed'

    def settings_reload(self):
        """The daemon (mode on): the mark of a saved page setting -> settings.json is read again and ONLY the RELOAD_KEYS are taken (a
        missing or wrong value = the default, like at the start); the running OpenVPN members get the new login values; the product's own
        values win again at once (product_apply). The mark goes first, then the file is read (a save in between marks again). An unreadable
        file changes nothing (the start values stay); a file unreadable at the start keeps its strictest variant. -> the changed keys."""
        f = self.r(self.RELOAD_FLAG)
        if not os.path.exists(f):
            return []
        try:
            os.remove(f)
        except OSError:
            return []
        s = ov_exec.read_json(self.p('settings.json'))
        if self.settings_bad or not isinstance(s, dict):
            return []
        before = {k: self.settings[k] for k in self.RELOAD_KEYS}
        for k in self.RELOAD_KEYS:
            self.settings[k] = s[k] if k in s and _same_type(k, SETTINGS[k], s[k]) else SETTINGS[k]
        self.product_apply(True)
        changed = sorted(k for k in self.RELOAD_KEYS if self.settings[k] != before[k])
        if changed:
            cfg = dict(self.settings['ovpn'], stops=self.settings['stops'])
            for t in self._ov.values():
                t.cfg = dict(cfg)
            self._event('settings-reloaded ' + ','.join(changed))
        return changed

    def ctl_cfg(self):
        c = {k: self.settings[k] for k in CTL_KEYS + PROV_KEYS + LOSS_KEYS}  # a12-111: + the provider level (ov_ctl._cfg ignores them); a12-112: + loss_bad for the walk
        # Ф3: an asynchronous action is judged by the next probes; stage A (T2): only after the DEAD threshold (>= 11 s)
        c['pending_wait'] = self.settings['dead_wait']
        return c

    def note_once(self, st, code, fields):
        """A repeated state code (all dead, budget, WAN down) is logged when it changes, not every second."""
        if st.get('_note') != code:
            self.say(code, fields)
        st['_note'] = code

    _guard_note = None

    def tick_guard(self, full):
        """The safety self-check of every tick: ONE kernel read (the one the tick then steers with) -> are the kill switch objects there?
        - the nft table (someone removed it) and, under the iptables backend, our chains + jumps (a firewall reload of GL flushes them);
        - A81-04: every ip rule and every blackhole of the applied state (state.json; the wanted state when there is none) - netifd
          flushes the ip rules when it starts and on `network restart`: the LAN fell into the main table while the status was green.
        Anything missing = the boot repair (C-FIX lesson: guard repair): killswitch_routes (the same coverage as at boot) + one diff plan
        (it adds exactly the missing rules / blackholes / nft / iptables part). The routing repair is said with VPN-OWN-213 when its set
        changes (missing + whether the next read shows them back). An unread kernel changes nothing (A81-07). -> (kernel read, repaired)"""
        k = self.kernel(full)
        o = k['observed']
        if o is None:
            return k, False
        self.rule_foreign_note(k)
        if k.get('foreign_routes'):
            # a13-137 R2-1 (Codex 6.3 re-review №1, CRITICAL): a foreign route in the module's table made converge refuse BEFORE the nft
            # repair - a broken table + `203.0.113.0/24 via WAN table 5201` (more specific than our blackhole default) stayed a leak behind a
            # permissive firewall. Our tables (5200..5299) belong to the module: the guard removes the foreign route itself, confirms by the
            # next read (VPN-OWN-713) and repairs the nft table below whatever the plan says (killswitch_rearm when converge refused)
            broken0 = not o.get('nft_present') or o.get('nft_broken') is True or (self.fw_backend() == 'ipt' and not o.get('ipt_hooked'))
            rb0 = o.get('nft_broken') is True  # R11: a damaged table is rebuilt; a missing one / missing hooks: the plain rearm
            k = self.route_foreign_clear(full, k['foreign_routes'])
            o = k['observed']
            if o is None:
                if broken0:
                    # a13-137 R3-1 (Codex 6.3 r3 №1): the kernel could not be read again, but the table WAS seen broken - rewrite the nft
                    # table now (no plan, no read needed), never wait for the 10th unread tick
                    self.say(C('OWN-BOOT-KILLSWITCH'), [['repair', True], ['broken', True]])
                    self.killswitch_rearm(rb0)
                return k, True
        else:
            self._route_foreign_said = None
        # a13-137 C2: our table WITHOUT its LAN-blocking part (an empty `table inet homensai_ov { }`, the forward chain or a drop gone) is
        # repaired like a missing table (ov_kernel.nft_guard)
        table = not o.get('nft_present') or o.get('nft_broken') is True or (self.fw_backend() == 'ipt' and not o.get('ipt_hooked'))
        c = self.applied_ref()  # R18 (Codex 6.3 r18 HIGH-1): the guard repairs to the state it trusts (never a stale state.json)
        ref = c if isinstance(c, dict) else self.want(full)
        live = sorted(set(ov_mode.alive_devs(self._ovcheck).values()))  # a13-137 C1: the working routes on the alive OpenVPN devices too
        miss = ov_plan.routing_missing(ref, o, live)
        if not table and not miss:
            self._guard_note = None
            return k, False
        if table:
            self.say(C('OWN-BOOT-KILLSWITCH'), [['repair', True]] + ([['broken', True]] if o.get('nft_present') else []))
        self.killswitch_routes(full)  # review 26.11: the same coverage as at boot (effective inside)
        # a12-83 R82-12: a frozen tick (the copy of GL unreadable / the gate: the controller must not steer) repairs ONLY the guard - the
        # applied state again (its rules, blackholes, nft), never the wanted plan with its tunnels
        self.converge(full, ref if self._frozen else self.want(full), 'repair')
        k = self.kernel(full)
        if table:
            # a13-137 F1 (review C1): the repair is confirmed by the next kernel read; a table still missing / broken is said (the next tick
            # repairs again)
            done = self._nft_whole(k)
            if not done:
                # a13-137 R2-1: converge refused (a foreign route it could not remove, a secret in argv...) or failed - the nft table is
                # written WITHOUT the plan (ov_plan.rearm_steps: our blackholes + the whole nft text) and read again; R11: a table seen
                # broken is removed and written anew (one atomic nft -f)
                self.killswitch_rearm(True)
                k = self.kernel(full)
                done = self._nft_whole(k)
            if not done:
                self.say(C('OWN-BOOT-KILLSWITCH'), [['repair', True], ['ok', False]])
        if miss:
            left = ov_plan.routing_missing(ref, k['observed'], live) if k['observed'] is not None else None
            note = (tuple(miss), left == [])
            if note != self._guard_note:
                self.say(C('OWN-ROUTING-REPAIRED'), [['missing', ','.join(miss)], ['ok', left == []]]
                         + ([['left', ','.join(left)]] if left else []))
            self._guard_note = note
        return k, True

    _rule_foreign_said = None
    _route_foreign_said = None
    ROUTE_TYPES = ('unicast', 'local', 'broadcast', 'multicast', 'throw', 'unreachable', 'prohibit', 'blackhole', 'nat', 'anycast')
    _ROUTE_DST = re.compile(r'(default|[0-9A-Fa-f.:]+(/[0-9]{1,3})?)\Z')
    _ROUTE_DEV = re.compile(r'[A-Za-z0-9_.@-]{1,15}\Z')
    _ROUTE_PROTO = re.compile(r'[a-z0-9_]{1,16}\Z')  # a13-137 R11: `ip route` proto name / number

    def _nft_whole(self, k):
        o = k.get('observed') if isinstance(k, dict) else None
        return (isinstance(o, dict) and o.get('nft_present') is True and o.get('nft_broken') is not True
                and (self.fw_backend() != 'ipt' or o.get('ipt_hooked') is True))

    @classmethod
    def route_foreign_argv(cls, f):
        """a13-137 R2-1: the exact `ip route del` of one foreign route of our table, or None. A unicast route by dst + dev (never one of
        ours: those are on ovwN / ovoN or proto 199); a typed one (throw / unreachable / ...) by type + dst. A foreign `blackhole default`
        is left: `del blackhole default` could take OUR blackhole (another metric), and a blackhole never leaks."""
        dst, dev, t = f.get('dst'), f.get('dev'), f.get('table')
        if not isinstance(t, int) or not isinstance(dst, str) or not cls._ROUTE_DST.match(dst) or not isinstance(dev, str):
            return None
        if dev == '?':
            # a13-137 R11 (Codex 6.3 r11 CRITICAL): a multipath route (no top-level dev) - by dst + proto (+ metric), only a foreign
            # proto naming ONE route of the table (ov_kernel.parse_routes 'one'), never ours (proto 199)
            pr, m = f.get('proto'), f.get('metric')
            if f.get('one') is not True or not isinstance(pr, str) or not cls._ROUTE_PROTO.match(pr) or pr in ('199', '0', 'unspec'):
                return None  # R12: proto 0 / unspec names no protocol (a delete by it takes any route of the dst)
            return ['ip', 'route', 'del', dst, 'table', str(t), 'proto', pr] + \
                (['metric', str(m)] if isinstance(m, int) and not isinstance(m, bool) and m >= 0 else [])
        if dev in cls.ROUTE_TYPES:
            if dev == 'unicast' or (dev == 'blackhole' and dst == 'default'):  # R12: `del unicast <dst>` = any route of the dst
                return None
            return ['ip', 'route', 'del', dev, dst, 'table', str(t)]
        if not cls._ROUTE_DEV.match(dev):
            return None
        return ['ip', 'route', 'del', dst, 'dev', dev, 'table', str(t)]

    def route_foreign_clear(self, full, foreign):
        """a13-137 R2-1 (Codex 6.3 re-review №1): every foreign route of our tables is deleted (route_foreign_argv), the kernel read
        again; VPN-OWN-713 once per change (count, the first one, removed, left = still there after the read). -> the new kernel read."""
        removed = 0
        for f in foreign:
            argv = self.route_foreign_argv(f)
            if argv is not None and self.ctx.run(argv)[0] == 0:
                removed += 1
        k = self.kernel(full)
        left = (k.get('foreign_routes') or []) if k.get('observed') is not None else foreign
        f0 = foreign[0]
        key = ';'.join('%s/%s/%s' % (x.get('table'), x.get('dst'), x.get('dev')) for x in foreign) + '|%d' % len(left)
        if key != self._route_foreign_said:
            self.say(C('OWN-ROUTE-FOREIGN-REMOVED'), [['count', len(foreign)], ['table', f0.get('table')], ['dst', f0.get('dst')],
                                                       ['dev', f0.get('dev')], ['removed', removed], ['left', len(left)],
                                                       ['ok', not left]])
            self._route_foreign_said = key
        return k

    def rule_foreign_note(self, k):
        """a13-137 C6/C7 (independent audit 12.12): a rule in the module's priority range 5200..5299 that is not a shape of ours (GL or another
        package: `priority 5221 iif guest lookup 100`, `from 10.0.0.0/8 lookup 5220`) is never deleted and never planned against
        (ov_kernel.split_rules) - said once per change (VPN-OWN-711: count + the first one's priority, table and printed keys)."""
        f = k.get('foreign_rules') or []
        key = ';'.join('%s/%s/%s' % (x['prio'], x['table'], x['keys']) for x in f)
        if key != (self._rule_foreign_said or ''):
            if f:
                self.say(C('OWN-RULE-FOREIGN'), [['count', len(f)], ['prio', f[0]['prio']], ['table', f[0]['table']], ['keys', f[0]['keys']]])
            self._rule_foreign_said = key

    _direct_said = None

    def direct_note(self):
        """A81-02: the networks the owner set to «напрямую» (direct_ifaces) are left to GL's firewall - said once per change
        (VPN-OWN-215); every other network of the router is protected (hv_ov_out, the IPv6 drop, the DNS deny)."""
        d = ov_model.desired({'channels': [], 'tunnels': []}, None, {'direct': self.net_plan()['direct'],  # a12-107: + net_mode
                                                                     'wan': self._wan_devs}).get('direct') or []
        if d != self._direct_said:
            if d or self._direct_said:
                self.say(C('OWN-NET-DIRECT'), [['direct', ','.join(d) or '-']])
            self._direct_said = d

    KERNEL_UNREAD_SAY = 3  # A81-07: consecutive ticks with an unread kernel before it is said (VPN-OWN-214); one bad read is VPN-OWN-033 only
    _unread = 0

    def kernel_unread(self, k):
        """A81-07: the kernel could not be read (`wg`, `ip`, `nft` or `iptables-save` failed / timed out / unparsable) = UNKNOWN, never
        «every probe failed»: no probe, no decide(), no failure counter, no walk, no block, no plan; the kill switch (nft table, rules,
        blackholes) stays as it is. After KERNEL_UNREAD_SAY such ticks in a row it is said once per streak (VPN-OWN-214)."""
        self._unread += 1
        if self._unread == self.KERNEL_UNREAD_SAY:
            self.say(C('OWN-KERNEL-UNREAD'), [['ticks', self._unread], ['read', k.get('code')]])
        if self._unread % self.KERNEL_REARM_EVERY == 0:
            self.killswitch_rearm()
        return k.get('code') or C('OWN-STATE-UNKNOWN')

    # a12-98 (review ARCH-96 AR-20): a kernel unreadable for this many ticks in a row gets its kill switch installed again blindly (and again
    # every as many ticks while it stays unreadable): tick_guard repairs only what a read shows missing, so a long blind streak (`nft` /
    # `ip` hanging, a firewall reload that also broke the read) never left the guard unchecked AND unrepaired
    KERNEL_REARM_EVERY = 10
    _rearm_said = None

    def applied_ref(self):
        """a13-137 R15: the applied desired state by the same rule as hint(): a finished plan whose state was not written after it (a crash
        between the journal's end and state.json) -> its target (COMMITTED) / its previous state (ROLLED-BACK); else state.json"""
        st = ov_exec.read_json(self.r('state.json'))
        jr = ov_exec.read_json(self.r('journal.json'))
        written = isinstance(st, dict) and ov_kernel.nft_meta_text(st.get('nft')) is not None
        if isinstance(jr, dict) and isinstance(jr.get('journal'), dict) and not (jr.get('state_written') is True and written):
            ph = jr['journal'].get('phase')
            pt = (jr.get('plan') or {}).get('texts') if isinstance(jr.get('plan'), dict) else None
            ref = jr.get('target') if ph == 'COMMITTED' else jr.get('prev')
            if ph in self.OPEN_PHASES and isinstance(ref, dict):
                return ref  # R17 (Codex 6.3 r17 HIGH-2): an open plan started from its prev - a resume's new plan keeps it, never the stale state
            x = pt.get('nft:final' if ph == 'COMMITTED' else 'nft:old') if isinstance(pt, dict) else None
            if ph in ('COMMITTED', 'ROLLED-BACK') and isinstance(ref, dict) and ov_kernel.nft_meta_text(x) is not None:  # R17: an own text
                return ref
        return self.committed()

    def restart_journal(self, plan, d):
        """a13-137 R16/R17 (Codex 6.3 r16 MEDIUM, r17 HIGH-1 / MEDIUM-1): a peer restart touches no table - its journal names the table it
        runs under (the trusted applied state, applied_ref) as BOTH its final and its old text, and that applied state as its target (never
        the wanted one: a want not applied yet - an exemption still to come - must never become «applied» by a restart). -> (plan, target)"""
        if any(ov_kernel.nft_meta_text((plan.get('texts') or {}).get(k)) is not None for k in ('nft:final', 'nft:union', 'nft:old')):
            return plan, d
        ref = self.applied_ref()
        if not isinstance(ref, dict):
            return plan, d
        t = ov_plan.after(ref)['nft']
        return dict(plan, texts=dict(plan.get('texts') or {}, **{'nft:final': t, 'nft:old': t})), ref

    def killswitch_rearm(self, rebuild=False):
        """AR-20: the kill switch of the applied state (state.json; the wanted one when there is none) without a kernel read - every
        channel table's blackhole and our nft table (ov_plan.rearm_steps: idempotent, never an ip rule). VPN-OWN-363 once per streak and
        when its result changes. -> True when every step succeeded."""
        model = self.model()
        c = self.applied_ref()  # R15 (Codex 6.3 r15 HIGH): the same applied state the guard trusts (hint), never a stale state.json
        ref = c if isinstance(c, dict) else (self.want(model) if model is not None else None)
        steps = ov_plan.rearm_steps(ref, rebuild)  # a13-137 R11: rebuild when the table was seen broken
        if rebuild:
            # a13-137 R12 (Codex 6.3 r12 MEDIUM): a rebuilt table lost its lane sets' elements - the next readable tick refills them
            # (forced, whatever the paths before; a DNS-learned address comes back with its next answer)
            self._lanes_refill = True
        failed = [' '.join(s['argv'][:2]) for s in steps if self.ctx.run(s['argv'], s.get('stdin'))[0] != 0]
        ok = bool(steps) and not failed
        key = (ok, tuple(failed))
        if self._rearm_said is None or key != self._rearm_said:
            self.say(C('OWN-KILLSWITCH-REARM'), [['ticks', self._unread], ['ok', ok], ['steps', len(steps)]]
                     + ([['failed', ','.join(failed)]] if failed else []))
        self._rearm_said = key
        return ok

    def cmd_tick(self):
        if self.mode() != 'on':
            return self.say(C('OWN-OFF'))
        # A81-01 (b): the safety self-check (tick_guard) runs FIRST, in every state of the tick - before the automatic return to GL,
        # the gate and a frozen tick return: repairing the kill switch never depends on the controller being allowed to act. Its kernel
        # read is the one the tick steers with (no second read unless a return to GL was tried in between).
        model = self.model()
        guard = None
        if model is not None:
            self.own_sync(model)  # the keys of a new copy revision first: a repair plan may have to set a peer again
            full = self.own_purge(model)
            guard = self.tick_guard(full)
        a = self.mode_allowed()
        if not a['ok'] and not a['bad']:  # stage Б: the automatic return to GL when the setting goes off
            self.say(a['code'], [['when', 'tick']])
            code = self.restore('setting-off')
            # Opus 22.11 OP-H1: paused returns keep steering; A81-08: so does a return no copy allows (said once, the owner decides)
            if code not in (C('OWN-RESTORE-GIVEN-UP'), C('OWN-RETURN-NEEDS-OWNER'), C('OWN-FLASH-RO-REFUSED')):  # a12-107 critic M-2
                return code
            guard = None  # read the kernel again below
        if model is None:
            return self.restore('tick-no-model')
        model = ov_model.effective(full)  # a12-81: what the controller steers; `full` = the copy that is written back
        now = self.ctx.clock()
        code = self.tick_gate(now)
        if code is not None:
            return code
        if self._frozen:
            return self._frozen_code or C('OWN-GL-BACKUP-BAD')  # the real reason, not always «copy damaged» (OP-M4)
        self.walk_restore()  # a12-96: a boot - the walk memory from flash (once per process; the daemon did it before its boot)
        raw = ov_exec.read_json(self.r('ctl.json'))
        raw = raw if isinstance(raw, dict) else {}
        if 'rank' not in raw:  # Fable FR73 #5: the speed table survives a reboot / a GL return (flash copy, written at most every 600 s)
            rk = ov_exec.read_json(self.p('rank.json'))
            if isinstance(rk, dict):
                raw['rank'] = rk
        cfg = self.ctl_cfg()
        raw = self.walk_freeze(self.walk_reage(raw, now, cfg), now)  # a12-96: NTP after a restore; no aging while the WAN is down
        st = ov_ctl.prune(raw, now, cfg)
        st['_note'] = raw.get('_note')
        full, model = self.prov_attach(full, model, st)  # a12-111 item 31 (stage D): the reserve tier of the pair
        # a12-82 (owner 26.11 «Держать страну»): the ONE filter of the candidates of every channel that holds its country - the controller
        # and the OpenVPN executor work on it; the kernel plan keeps the full copy (want / converge take `full`)
        ovcc = self.ovpn_countries()
        model = ov_model.hold_view(model, ov_ctl.hold_out(st), ovcc)
        k, repaired = guard if guard is not None else self.tick_guard(full)  # Ф3: after a repair the lane sets are refilled (force)
        if not repaired and k['observed'] is not None and self.settings_changed(full):
            # Ф2: a user setting changed (LAN-side devices, DNS redirect, conntrack, Ф3 lane resolver): one diff plan
            self.converge(full, self.want(full), 'settings', async_devs=self.own_async(full))
            k = self.kernel(full)
        self.direct_note()
        self.nets_note()  # a12-107
        self.wan_note()  # a12-97 S-01
        if k['observed'] is None:
            return self.kernel_unread(k)
        if self._unread:
            self._unread = 0
            self._rearm_said = None  # a12-98 AR-20: a new streak says its rearm again
        t_l = self.ctx.clock()
        refill = self.__dict__.pop('_lanes_refill', False) is True  # R12: after a rebuild; R13 (Codex r13 LOW): taken whatever `repaired`
        lanes = self.lanes_sync(model, force=repaired or refill)
        if self._ptrace:  # a12-107 probe
            self.ptrace('lanes ms=%d' % ((self.ctx.clock() - t_l) * 1000))
        self.dns_ensure(model, lanes)
        devs = [l['dev'] for l in k['observed']['links']] if k['observed'] else []
        ov_exec.loose_rp(self.ctx, devs)
        wall = self.ctx.wall()
        lcfg = self.lanes_cfg(model)
        pair_channels = [c for c in model['channels'] if c['role'] == 'pair']
        pair_tids = [tid for c in pair_channels for tid in c['members']]
        pair_carriers = {c.get('active') for c in pair_channels}
        pair_reserves = set(pair_tids) - pair_carriers
        items, order = [], []
        for c in model['channels']:  # Ф3: the pair members and every lane tunnel, probed at once
            for tid in c['members']:  # a lane's other-protocol member is probed too (decide_lanes second stage)
                if tid in order or (c['role'] == 'lane' and tid in pair_tids):
                    continue
                if ov_mode.is_ovpn(model, tid):  # stage Б: probed by the OpenVPN executor (ovpn_probe)
                    order.append(tid)
                    continue
                t = next(x for x in model['tunnels'] if x['id'] == tid)
                targets = self.settings['probe_targets'] if c['role'] == 'pair' else \
                    lcfg[c['targets']['set']]['probe_targets']
                order.append(tid)
                if t['dev'] in devs:
                    items.append((tid, t['dev'], ov_ctl.probe_timeout(st, tid), targets))
        for c in pair_channels:  # a12-111: the reserve's kept WireGuard tunnel is probed every tick
            for tid in ov_model.reserve_up(c):
                if tid not in pair_carriers:
                    pair_reserves.add(tid)
                t = ov_model._by_id(model['tunnels'], tid)
                if t is None or tid in order:
                    continue
                order.append(tid)
                if t['dev'] in devs:
                    items.append((tid, t['dev'], ov_ctl.probe_timeout(st, tid), self.settings['probe_targets']))
        got = self.probe_many(items)
        self._ovfails = dict(st.get('fails') or {}) if isinstance(st.get('fails'), dict) else {}  # walkfix R1: ovpn_slots ends a claim
        got.update(self.ovpn_probe(model, now))
        st = self.ovpn_settle(st, now, cfg, model)  # stage B part 2: before decide() judges the pending actions
        self.ovpn_dev_follow(full)  # Nano a116 X1: the kernel plan takes the full copy; a12-115 (incident 03.12 09:23): the carrier route follows a new OpenVPN device
        window = self.rx_window(model, k, [x for x in items if not (got.get(x[0]) or {}).get('ok')])
        # stage A: tunnel health from the kernel counters and the clocks (ov_health): monotonic handshake age (T5),
        # passive liveness (№1), tx without rx (R1), tick-delay watchdog (№2), clock jump / NTP (T4/R4), standby (T11)
        hf = ov_exec.read_json(self.r('health.json'))
        hf = hf if isinstance(hf, dict) else {}
        notes = hf.get('notes') if isinstance(hf.get('notes'), dict) else {}
        kpeers = {}
        for t in model['tunnels']:
            s = next((x for x in model['servers'] if x['id'] == t['active']), None)
            hs = (k.get('handshakes') or {}).get(t['dev'], {}).get(s['pub']) if s else None
            xf = (k.get('transfer') or {}).get(t['dev'], {}).get(s['pub']) if s else None
            if s and t['dev'] in devs and hs is not None:
                kpeers[t['id']] = {'pub': s['pub'], 'hs': hs, 'rx': xf[0] if xf else None, 'tx': xf[1] if xf else None,
                                   'idn': self.judge_idn(t, s, st)}  # a13-137 C8
        synced = self.clock_synced()
        # kernel-lab finding: while / right after the WAN is down the rx/tx baselines start anew (no «tx without rx»)
        h, info = ov_health.track(hf.get('h'), now, wall, synced, kpeers, self.settings['tick'], raw.get('wan') == 'down')
        if info['jump']:
            self.say(C('OWN-CLOCK-JUMP'), [['seconds', info['jump']], ['no_penalty_s', round(h['nopen'] - now)]])
        if not synced and not notes.get('unsynced'):
            self.say(C('OWN-CLOCK-UNSYNCED'), [['flag', self.r('clock-synced')]])
        notes['unsynced'] = not synced
        probes = {}
        for tid in order:
            p = dict(got.get(tid) or {'ok': False, 'rtt': None})
            if p.pop('skip', False):  # Nano 7181cdc9 X1: judged by its running executor job only
                continue
            p['gen'] = st['gen']  # №18: the generation the probe was taken in
            probes[tid] = p
        probes = ov_health.adjust(probes, info, window)
        if not self.__dict__.get('_jboot'):  # all-variants 2 (dsflash F4): a new process - the controller's old waits start anew with its own
            st.pop('wsite', None)
            st.pop('wsgen', None)
            self._jboot = True
        try:  # a13-130 judge: the evidence of every WireGuard tunnel whose ping did not answer (never breaks the tick)
            probes = self.judge_tick(probes, items, info, kpeers, now, raw.get('wan') == 'down',
                                     {c.get('active') for c in model['channels']}, pair_reserves)
        except Exception as e:  # noqa: BLE001 - trio R4 (Nano D2): like the Lua pcall, the judge never breaks the tick
            self._event('judge %s' % type(e).__name__)
        try:  # a13-137 stage 5: the readiness map - every probe stamped (a LAN move only onto a fresh «yes»); never breaks the tick
            probes = self.online_tick(probes, items, kpeers, now, raw.get('wan') == 'down', {c.get('active') for c in model['channels']},
                                      ov_mode.alive_devs(self._ovcheck), model, st)
        except Exception as e:  # noqa: BLE001
            self._event('online %s' % type(e).__name__)
            probes = self.online_failed(probes)
        if self._ptrace:  # a12-107 probe: every probed WireGuard tunnel, a failed one with its route and the load
            for tid, dev, tmo, targets in items:
                self.ptrace(ov_health.trace_probe(tid, dev, tmo, self._ptms, self._ptp.get(tid), probes.get(tid), window.get(tid),
                                                  (info['tunnels'].get(tid) or {}).get('rx_grew')))
                if not (got.get(tid) or {}).get('ok'):
                    self.ptrace_miss(tid, dev, [x for x in targets if ov_import.ipv4(x)])
        try:  # a12-110: the quality thresholds and the throughput probe (failure signals on the probes; never breaks the tick)
            probes = self.analog_step(model, probes, st, now, hf)
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as e:
            self._event('analog-step %s' % type(e).__name__)
        self.trans_observe(model, probes, st, now)  # a12-82: the stopwatch only reads (never changes probes / st)
        pa = notes.get('passive') if isinstance(notes.get('passive'), dict) else {}
        for tid in sorted(probes):
            on = probes[tid].get('passive') is True
            if on and not pa.get(tid):
                self.say(C('OWN-PASSIVE-ALIVE'), [['tunnel', tid], ['hs_age', probes[tid].get('hs_age')]])
            pa[tid] = on
        notes['passive'] = pa
        self.ping_note(model, probes, st, now)  # a12-81: the last measured ping per server
        sb = notes.get('standby') if isinstance(notes.get('standby'), dict) else {}
        carriers = [c['active'] for c in model['channels'] if c['role'] == 'pair']
        self._ready = []
        for tid in pair_tids:
            if ov_mode.is_ovpn(model, tid):  # stage B: an OpenVPN reserve is ready when its last check was alive
                dv = ov_mode.alive_devs(self._ovcheck).get(tid)
                if dv:
                    self._ready.append(dv)
                continue
            t = next(x for x in model['tunnels'] if x['id'] == tid)
            state = (info['tunnels'].get(tid) or {}).get('standby')
            if state in ('ok', 'aging') or (probes.get(tid) or {}).get('ok'):
                self._ready.append(t['dev'])  # T11: a ready reserve needs no new handshake for a route move
            if tid in carriers:
                continue
            if state in ('aging', 'stale') and sb.get(tid) != state:
                self.say(C('OWN-RESERVE-AGING') if state == 'aging' else C('OWN-RESERVE-NOT-READY'),
                         [['tunnel', tid], ['hs_age', (info['tunnels'].get(tid) or {}).get('hs_age')]])
            sb[tid] = state
        notes['standby'] = sb
        # a12-89 (stand -88 04:10-04:16: ~25 ROLLED-BACK returns of lane c2 to t2, lab lane-off-carrier-89: 97 in 10 min, never home): a
        # WireGuard lane member that does not carry and answered THIS tick through its own tunnel (ping -I) is a ready reserve too (T11) -
        # the return (VPN-OWN-075) needs no NEW handshake: an idle peer's session makes the next one only at the rekey (~120 s), and that
        # one falls into the probe, never into the switch's wait
        # a12-92 (Nano n90c9 X1): never a member on a server the owner took away (ov_ctl.lane_ready: gone / must_leave) - a move onto it
        # waits for its own new handshake as before -89
        gone = self.own_gone(model)
        for dev in ov_ctl.lane_ready(model, probes, gone):
            if dev not in self._ready:
                self._ready.append(dev)
        # a12-111 rc4 reserve (stand MT3000 02.12 12:24: a move to the reserve provider's tunnel - 562 why=bridge / 560 - ROLLED BACK by
        # VPN-OWN-040 live=false required=true seconds=10.1 while the reserve worked): the reserve's kept-up members (c['reserve'] up) are
        # ready by the same criterion as the pair members - a WireGuard one that answered THIS tick through its own tunnel, an OpenVPN one
        # whose last check was alive; an idle peer makes its next handshake only at the rekey (~120 s), never inside the 10 s wait.
        # Never a member on a server the owner took away (gone) - a move onto it waits for its own new handshake as before
        for dev in ov_ctl.reserve_ready(model, probes, ov_mode.alive_devs(self._ovcheck), gone):
            if dev not in self._ready:
                self._ready.append(dev)
        # a12-72e Ф6: an OpenVPN process (carrier or hot reserve) is a session of the account too (the session budget, №7)
        sessions = len(kpeers) + sum(1 for t in self._ov.values() if t.dev is not None)
        facts = {'late': info['late'], 'no_penalty': info['no_penalty'], 'sessions': sessions,
                 'jumped': isinstance(h, dict) and h.get('nopen') is not None}  # walkfix L2: the no-penalty window of a clock JUMP (not a clock without NTP)
        holds = self.manual_holds(model, (st.get('bridge') or {}).get('from'))  # prune() read it through ov_ctl._st
        if holds:
            facts['manual'] = holds  # the owner's choice of a channel member holds the channel (see manual_holds)
        # a12-111 ovprobe: facts ovprobe / ovprobe_on / ovprobe_cal / ovprobe_fresh / ovprobe_req (never raises); a12-111 probewalk: BEFORE the
        # executors' facts below - their walk (ovpn_next / ovpn_waits / ovpn_untried) reads the probe's answers (ovpn_probe_in)
        ov_ovprobed.facts(self, model, facts, now)
        if self._ov:  # the golden rule: has the OpenVPN executor a host left to try (ov_ctl has no list of its hosts)
            self.ovpn_ep(st)  # a12-83 R82-06
            self.ovpn_probe_in(facts, now)  # a12-111 probewalk: the probe's answers to the executors (facts ovprobe* are set above)
            facts['ovpn_next'], (facts['ovpn_wait'], facts['ovpn_fresh']) = self.ovpn_next(now), self.ovpn_waits(now)  # a12-95: + ovpn_fresh
            facts['ovpn_host'], cap = self.ovpn_hosts_now(), self.ovpn_cap_facts()  # golden3 decisions 10 / 8 (see both)
            if cap is not None:
                facts['ovpn_cap'] = cap
            facts['ovpn_untried'] = self.ovpn_untried(now)  # a12-110: the walk of the episode is over (later rounds of the test)
            facts['ovpn_busy'], facts['ovpn_tried'] = self.ovpn_flight()  # Fable P6 (G11.3 / 561)
            facts['ovpn_try'] = self.ovpn_try(now)  # a12-111 probeguard: which probed host a real login may take now (ov_ctl.ovp_live)
            facts['ovpn_retry'] = self.ovpn_retry()  # a12-111 lanespare: the calm retry of a dead spare (ov_ctl._spare_wait)
        # a12-89: members on a server the owner took away - never the target of a move back (ov_ctl._gone); `gone` from above
        if gone:
            facts['gone'] = gone
        pair_probes = {tid: probes[tid] for tid in probes if tid in pair_tids}
        wan = None if all(p['ok'] for p in pair_probes.values()) and all(p['ok'] for p in probes.values()) \
            else self.wan_up()
        self.nl_observe(model, probes, st, wan, now, synced)  # a12-111 stick week: the internet-loss recorder only reads (never raises)
        if any(isinstance(c.get('reserve'), dict) for c in model['channels'] if c['role'] == 'pair'):  # a12-111: the reserve tier's facts
            facts['reserve'] = {x: facts[x] for x in ('ovpn_next', 'ovpn_wait', 'ovpn_fresh', 'ovpn_untried', 'ovpn_busy', 'ovpn_tried')
                                if x in facts}
        self._ovprobe_seen = facts.get('ovprobe')  # a12-111 onesession: the probe without a login judges a spare without a session next tick
        st = ov_lossd.facts(self, model, st, now)  # a12-112 loss: the fresh WAN loss / rtt of the servers for the walk's order (never raises)
        act, st = ov_provctl.decide_providers(model, st, probes, now, cfg, wan, facts)
        try:  # a12-97 T1: the carriers for the product's Telegram (never breaks the tick)
            self.egress_write(model, probes, devs, now)
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            pass
        if self._daemon:  # a12-111 shadow: the alternative detectors on the SAME probes and verdicts (read only; never raises)
            ov_shadowd.tick(self, probes, act, now, cfg, wan, info['late'])
        if raw.get('wan') == 'down' and st.get('wan') == 'up':  # a12-82 (Fable -81 L1/L5, rule R5): VPN-OWN-061 for OpenVPN too
            # a12-96 (review O1-01): only the host records made since the WAN-down verdict minus WAN_GRACE are forgiven (the verdict time
            # moves with the walk freeze like the records); a boot before the WAN has no record of its own - the restored memory stays
            ws = raw.get('wan_since')
            since = ws - ov_persist.WAN_GRACE if isinstance(ws, (int, float)) and not isinstance(ws, bool) else None
            for t in self._ov.values():
                t.wan_restored(now, since)
        if st.get('wan') == 'down':
            if raw.get('wan') != 'down' or not isinstance(st.get('wan_since'), (int, float)):
                st['wan_since'] = now
        else:
            st.pop('wan_since', None)
        st = self.walk_wan(raw, st, act, now)  # a12-96: failures just before the WAN-down verdict are not the servers'
        st['_note'] = raw.get('_note')  # decide() keeps only its own keys
        st['_lnote'] = raw.get('_lnote') if isinstance(raw.get('_lnote'), dict) else {}
        self.flush_ev(st)  # a12-72e Ф6: the controller's events (the end of a walk, VPN-OWN-159) BEFORE the action they lead to
        for d in act.get('dead_now') or []:
            p = probes.get(d['tunnel']) or {}
            self.say(d['code'], [['tunnel', d['tunnel']], ['loss', ov_ctl.loss(st, d['tunnel'])],
                                 ['rtt', (st['stats'].get(d['tunnel']) or {}).get('rtt')], ['hs_age', p.get('hs_age')]]
                     + ([['passive_s', d['passive_s']]] if d.get('passive_s') is not None else []))  # walkfix R2
        for r in act.get('resolved') or []:  # Ф3: the asynchronous actions judged by this tick's probes
            if r['ok'] is None:
                continue
            self.say(C('OWN-ASYNC-OK') if r['ok'] else C('OWN-ASYNC-FAIL'),
                     [['tunnel', r['tunnel']], ['do', r['do']], ['server', r['server']]])
            blocked = r['server'] in st['blocked']  # stage A: no penalty / suspect account = no block
            if r['ok'] is False and r['do'] == 'server' and r['server'] and blocked:
                self.say(C('OWN-SERVER-BLOCKED'), [['server', r['server']],
                                                   ['seconds', round(ov_ctl.blocked_for(st, r['server'], now))],
                                                   ['strike', (st['strikes'].get(r['server']) or [0])[0]]])
            if r['do'] == 'server' and r['server']:
                self.proof_outcome(r['server'], r['ok'] if (r['ok'] is not False or blocked) else None,
                                   act.get('all_dead') is True or st.get('dead_since') is not None)  # walkfix R3: nobody's fault
        code = act['code']
        if act['do'] == 'none':  # a12-113 (owner 02.12 21:40): the owner's OpenVPN host from «Перейти сейчас» (server_now), on a quiet tick
            pick = self.owner_pick_take(model, now)
            if pick is not None:
                act, code = dict(act, **pick), pick['code']
            else:  # a13-131 (owner 07.12): «Переключиться сюда» is a COMMAND - the owner walk over the chosen protocol's servers
                w = self.owner_walk_step(full, model, st, probes, now, raw.get('wan') == 'down' or act.get('wan') is False or st.get('wan') == 'down'
                                         or act.get('code') == C('OWN-TICK-LATE'))  # Codex r10: no step in a late tick either
                if w is not None:
                    act, code = dict(act, **w), w['code']
        if act.get('tier') == 'reserve' and act['do'] in ('server', 'restart') and (act.get('down') or act.get('up')):
            # a12-111 (d): one connection - the reserve's other tunnel goes down FIRST (break before make, 568 said by the controller); its
            # OpenVPN process starts at the next tick (ovpn_probe: the kept-up member, the pace of ITS account), never beside the WireGuard
            st = self.prov_move(full, dict(act, do='keep', quiet=True), st, now, cfg)
            if ov_mode.is_ovpn(model, act['tunnel']) and act['tunnel'] not in self._ov:
                st = ov_provctl.after_tier(st, act, None, now, cfg)
                act = dict(act, do='held')
        if self.refuse_skip(model, act):
            act = dict(act, do='held')  # a12-83 R82-07: every plan is refused now (said once by _refuse): not tried, not judged
        refused = ov_mode.switch_refused(model, act['tunnel'], ov_mode.alive_devs(self._ovcheck)) \
            if act['do'] == 'switch' else None
        if refused:  # stage Б: never route the pair onto an OpenVPN reserve that is not alive (the table would blackhole)
            # walkfix R1 (review A R1 / B H1): a member WITHOUT a session of its account (ov_ctl._carry_held turns such a switch into the
            # login; this is the safety net) - no penalty, and it claims the pair's rank: the lane gives the session back, the executor
            # logs in at the next tick (ovpn_probe: its place in the plan)
            slotless = refused == C('OWN-OVPN-RESERVE-NOT-ALIVE') and self._ovslot.get(act['tunnel']) is False \
                and (self._ovcheck.get(act['tunnel']) or {}).get('probe') is True \
                and self.ovpn_claim(act['tunnel'], st, cfg, model, now)  # (Nano) only a member the probe saw alive
            if slotless:
                self.ovpn_slots(model, now)
                self.ovpn_release(model, now)
            st = ov_provctl.after_tier(st, act, None if slotless else False, now, cfg)
            self.say(refused, [['channel', act['channel']], ['to', act['tunnel']], ['from', act.get('from')]]
                     + ([['claim', True]] if slotless else []))
        elif act['do'] in ('tier', 'keep'):  # a12-111 item 31: the provider move (one route replace) / the reserve's kept tunnel
            st = self.prov_move(full, act, st, now, cfg)
        elif act['do'] == 'switch' and act.get('tier') == 'reserve':  # a12-111: the LAN moves inside the reserve
            st = self.prov_move(full, dict(act, do='tier'), st, now, cfg)
        elif act['do'] == 'switch':
            m2, _c = ov_model.switch_member(full, act['channel'], act['tunnel'])
            # stage A: the emergency switch never waits for a lane (or any other) tunnel's handshake
            res = self.converge(m2, self.want(m2), 'switch', async_devs=ov_model.others_async(m2, act['tunnel']))
            ok = bool(res and res['phase'] == 'COMMITTED')
            if ok:
                self.save_model(m2)
            st = ov_provctl.after_tier(st, act, ok if res is not None else None, now, cfg)  # A81-07: no plan (kernel unread) = no verdict
            self.say(code, ov_ctl.switch_fields(act, res['phase'] if res else None))  # a12-82 L12: + bridge=start|back
            if ok and res.get('conntrack'):
                self.say(C('OWN-CONNTRACK-OLD'), [['addresses', ','.join(res['conntrack'])]])
        elif act['do'] in ('restart', 'server') and ov_mode.is_ovpn(model, act['tunnel']):
            st = self.ovpn_action(act, st, now, cfg, model)
        elif act['do'] in ('restart', 'server'):
            # Ф3 (A-5): the maintenance of a pair member that does not carry (optional) never waits in the tick
            # a fresh live server (the background check answered within the window) is applied WITHOUT a probe: no wait
            # a12-82 (Fable -81 L8): a step of the walk behind a live bridge too (ov_ctl.asynchronous)
            st = self.run_action(full, act, st, now, cfg, ov_ctl.asynchronous(act))
        elif act['do'] == 'held':
            pass
        elif act['do'] == 'gl-restore':
            self.say(code, [['all_dead', True], ['action', 'gl-restore']])
            self.flush_ev(st)
            ov_exec.write_json(self.r('ctl.json'), st, sync=False)
            code = self.restore('all-dead-setting')
            if code not in (C('OWN-RESTORE-GIVEN-UP'), C('OWN-FLASH-RO-REFUSED')):  # a12-107 critic M-2
                return code
        elif code == C('OWN-RETURN-PRIMARY') or code == C('OWN-RECOVERED') or code == C('OWN-WAN-BACK'):
            self.say(code, [['channel', act.get('channel')]])
        elif code != C('OWN-PLAN-NOOP'):
            self.note_once(st, code, [['all_dead', act['all_dead']], ['retry_at', act.get('retry_at')],
                                      ['tunnel', act.get('tunnel')]] + ([['rule', act['rule']]] if act.get('rule') else []))
        if code == C('OWN-PLAN-NOOP') or act['do'] != 'none':
            st['_note'] = None
        if act['do'] == 'none' and wan is not False:
            keep = (st.get('_note'), st.get('_lnote'))
            st, act = self.own_leave(full, model, st, act, probes, now, cfg, lcfg, wan, facts)  # a12-81: the owner's edit, the normal change
            st['_note'], st['_lnote'] = keep
        if act['do'] == 'none' and wan is not False:
            # Ф3: the lanes, after the pair (the pair's emergency always first; one plan per tick)
            la, st2 = ov_ctl.decide_lanes(ov_provctl.lanes_view(model, st), st, probes, now, cfg, lcfg, wan, facts)  # a12-111 (b)
            if la['do'] == 'none' and wan is not False:  # a12-111 (b): a lane's own walk is over and its flag «use the reserve» is on
                lr, st2 = ov_provctl.decide_lane_reserve(model, st2, probes, now, cfg, lcfg, facts, wan)
                if lr is not None:
                    st2 = self.prov_move(full, lr, st2, now, cfg)
            st2['_note'], st2['_lnote'] = st.get('_note'), st.get('_lnote') or {}
            st = st2
            self.flush_ev(st)  # a12-110 K110-3: the lane's walk end (VPN-OWN-159 lane=) BEFORE the move it leads to (034 lane=true)
            seen = []
            for n in la['notes']:
                seen.append(n['channel'])
                if st['_lnote'].get(n['channel']) != n['code']:
                    self.say(n['code'], [['lane', n['channel']], ['tunnel', n['tunnel']], ['retry_at', n['retry_at']]]
                             + ([['rule', n['rule']]] if n.get('rule') else []))
                st['_lnote'][n['channel']] = n['code']
            if la['do'] in ('restart', 'server', 'switch') and not self.refuse_skip(model, la):  # a12-83 R82-07
                seen.append(la['channel'])
                st['_lnote'][la['channel']] = None
                keep = (st.get('_note'), st['_lnote'])
                if la['do'] == 'switch':  # the second stage: the lane moves to its member of another protocol
                    st = self.lane_switch(full, la, st, now, cfg)
                elif ov_mode.is_ovpn(model, la['tunnel']):  # an OpenVPN lane: the executor rotates its hosts / restarts
                    st = self.ovpn_action(la, st, now, cfg, model)
                else:
                    st = self.run_action(full, la, st, now, cfg, bool(la.get('async')))
                st['_note'], st['_lnote'] = keep  # ov_ctl keeps only its own keys
            for ch in list(st['_lnote']):
                if ch not in seen:
                    st['_lnote'].pop(ch)
        keep = (st.get('_note'), st.get('_lnote'))
        st = ov_ctl.hold_track(model, st, now, wan, cfg, lcfg, dict(facts, ovpn_country=ovcc))  # a12-82: the wait of a held country
        st['_note'], st['_lnote'] = keep
        st = self.warm_step(model, st, act, wan, facts, now, cfg)
        st['_note'], st['_lnote'] = keep
        st = self.test_step(model, st, act, wan, facts, now, cfg)  # a12-110: the continuous test while every member is dead
        st['_note'], st['_lnote'] = keep
        ov_ovprobed.step(self, model, facts, wan, now)  # a12-111 ovprobe: the requests + the next batch of the helper (never raises)
        ov_lossd.step(self, model, st, wan, now)  # a12-112 loss: the background loss round (never while a walk runs; never raises)
        if self.ovpn_dns_devs() != getattr(self, '_dnsov', None):
            # a12-72e Ф6 (Nano p3 D1): an OpenVPN member got another device in THIS tick (make-before-break, a first start):
            # the module DNS follows now, not one tick later with a dead name
            self.dns_ensure(model, lanes)
        self.flush_ev(st)
        ov_exec.write_json(self.r('ctl.json'), st, sync=False)
        try:  # a12-96: the walk memory on flash (never stops the tick)
            self.walk_save(st, now)
        except (OSError, ValueError, TypeError) as e:
            self.say(C('OWN-PERSIST-WRITE-FAILED'), [['error', type(e).__name__]])
        if st.get('rank') and now - (getattr(self, '_rank_saved', None) or 0) >= 600:  # Fable FR73 #5: flash at most every 10 min
            try:
                ov_exec.write_json(self.p('rank.json'), st['rank'], sync=True)
                self._rank_saved = now
            except OSError:
                pass
        # stage A (№2): the next tick's lateness is measured from the END of this one (a plan inside a tick is no stall)
        hw = {'h': ov_health.tick_end(h, self.ctx.clock()), 'notes': notes}
        for x in ('q', 'tp', 'sig', 'once'):  # a12-110: the quality windows, the throughput memory, the signal budget, the hourly codes (RAM)
            if hf.get(x) is not None:
                hw[x] = hf[x]
        ov_exec.write_json(self.r('health.json'), hw, sync=False)
        return code

    def own_gone(self, model):
        """a12-81: the tunnels whose server the owner took away: WireGuard by the copy, OpenVPN by the executor's current host."""
        out = ov_model.leaving(model)
        for e in ov_mode.ovpn_members(model):
            t = self._ov.get(e['id'])
            if t is None or t.job is not None or t.idx is None or t.dev is None:
                continue
            srv = t.entry.get('servers') or []
            if 0 <= t.idx < len(srv) and not ov_ovprof.host_ok(t.entry, srv[t.idx]):
                out.append(e['id'])
        return out

    def own_leave(self, full, model, st, act, probes, now, cfg, lcfg, wan, facts):
        """a12-81: the normal change away from a server the owner switched off / removed / took out of the line (ov_ctl.decide_leave)
        -> (st, act): act is the leave action when one ran in this tick, else the caller's."""
        gone = self.own_gone(model)
        if not gone:
            self._own_note = None  # a12-89: the next leave is said again
            return st, act
        la, st = ov_ctl.decide_leave(model, st, probes, now, cfg, lcfg, wan, facts, gone)
        said = self._own_note or []  # a12-89: every (tunnel, code) once while it lasts (two leaving tunnels never repeat each other)
        for n in la['notes']:
            if [n['tunnel'], n['code']] not in said:
                self.say(n['code'], [['tunnel', n['tunnel']], ['leave', True], ['retry_at', n['retry_at']]]
                         + ([['rule', n['rule']]] if n.get('rule') else []))
        self._own_note = [[n['tunnel'], n['code']] for n in la['notes']] or None
        if self.refuse_skip(model, la):  # a12-83 R82-07
            return st, act
        if la['do'] == 'switch':
            refused = ov_mode.switch_refused(model, la['tunnel'], ov_mode.alive_devs(self._ovcheck))
            if refused:
                st = ov_ctl.after(st, la, False, now, cfg)
                self.say(refused, [['channel', la['channel']], ['to', la['tunnel']], ['from', la['from']], ['leave', True]])
            else:
                m2, _c = ov_model.switch_member(full, la['channel'], la['tunnel'])
                res = self.converge(m2, self.want(m2), 'switch', async_devs=ov_model.others_async(m2, la['tunnel']))
                ok = bool(res and res['phase'] == 'COMMITTED')
                if ok:
                    self.save_model(m2)
                st = ov_ctl.after(st, la, ok if res is not None else None, now, cfg)  # A81-07: no plan = no verdict
                self.say(la['code'], [['channel', la['channel']], ['to', la['tunnel']], ['from', la['from']], ['leave', True],
                                      ['phase', res['phase'] if res else None]])
        elif la['do'] == 'server':
            if ov_mode.is_ovpn(model, la['tunnel']):
                st = self.ovpn_action(la, st, now, cfg, model)
            else:
                st = self.run_action(full, la, st, now, cfg, not la.get('wait'))
        else:
            return st, act
        return st, la

    def own_purge(self, model):
        """a12-81: a removed server leaves the copy for good once nothing stands on it any more (VPN-OWN-178; the revision stays: the page
        saw it go already) -> the model to steer."""
        busy = []
        for t in self._ov.values():
            srv = t.entry.get('servers') or []
            for i in [t.idx] + ([t.job['idx']] if t.job is not None else []):
                if i is not None and 0 <= i < len(srv) and isinstance(srv[i].get('id'), str):
                    busy.append(srv[i]['id'])
        if not ov_servers.purgeable(model, busy):
            return model
        m, sec, gone, psk = ov_servers.purge(model, self.ctx.secrets, busy)
        if psk:
            ov_exec.write_json(self.p('secrets.json'), sec, sync=True)
            self.ctx.secrets = sec
        self.save_model(m)
        for sid in gone:
            self.say(C('OWN-EDIT-REMOVED'), [['server', sid]])
        return m

    _own_note = None

    def lane_switch(self, model, act, st, now, cfg):
        """The second stage of a lane (owner 23.11): it moves to its member of another protocol (the same route replace as the
        pair's switch; never onto an OpenVPN member that is not alive)."""
        refused = ov_mode.switch_refused(model, act['tunnel'], ov_mode.alive_devs(self._ovcheck))
        if refused:
            wait = refused == C('OWN-OVPN-RESERVE-NOT-ALIVE') and self._ovslot.get(act['tunnel']) is False
            got = False
            # -111 rc3 sess (stand 02.12 lanesess111: VPN-OWN-587 lines=c3 for a lane switched OFF): the caller hands the FULL copy (the one
            # written back); the session plan is the controller's - the effective model (no lane the owner switched off, like ovpn_probe):
            # a switched-off lane's member never ranks, never counts as «needed», never takes the account's session from a claiming lane
            eff = ov_model.effective(model)
            if wait and (self._ovcheck.get(act['tunnel']) or {}).get('probe') is True and self.ovpn_claim(act['tunnel'], st, cfg, eff, now):
                # walkfix R5 (review A R5 / cross B on A): the member holds no session of its account - the lane claims it with the lane's
                # rank (it beats a pair SPARE, never the pair's carrier: the pair first); granted = the executor logs in at the next tick
                self.ovpn_slots(eff, now)
                self.ovpn_release(eff, now)
                got = self._ovslot.get(act['tunnel']) is True
            st = ov_provctl.after_tier(st, act, None if got else False, now, cfg)  # no penalty for a granted claim
            # not granted: the lane WAITS for the session (VPN-OWN-583 step=wait), no dead reserve (131); retried after the switch hold
            self.say(C('OWN-OVPN-ACCT-SESSIONS') if wait else refused,
                     [['channel', act['channel']], ['to', act['tunnel']], ['from', act.get('from')], ['lane', True]]
                     + ([['step', 'claim' if got else 'wait']] if wait else []))
            return st
        m2, _c = ov_model.switch_member(model, act['channel'], act['tunnel'])
        res = self.converge(m2, self.want(m2), 'switch', async_devs=ov_model.others_async(m2, act['tunnel']))
        ok = bool(res and res['phase'] == 'COMMITTED')
        if ok:
            self.save_model(m2)
        st = ov_provctl.after_tier(st, act, ok if res is not None else None, now, cfg)  # A81-07: no plan = no verdict
        self.say(act['code'], [['channel', act['channel']], ['to', act['tunnel']], ['from', act.get('from')],
                               ['lane', True], ['phase', res['phase'] if res else None]])
        return st

    def warm_stop(self):
        """Remove the background check's interface (a restore, a finished or abandoned probe, a stray one of a dead daemon)."""
        self._warm = None
        self.ctx.run(ov_plan.warm_down(ov_plan.WARM_DEV))

    def warm_step(self, model, st, act, wan, facts, now, cfg):
        """The background check of the spare WireGuard servers (owner 23.11), one probe at a time and never inside a wait: a
        tick STARTS a throw-away interface (ov_plan.warm_steps), the next ticks only READ its handshake (<= dead_wait s),
        then the interface is removed and ov_ctl.warm_note records the answer (fresh live / fresh dead; no strike, no block).
        Anything real (an action of this tick, the WAN down, a late tick) abandons the probe without a verdict. OpenVPN is
        never probed (ov_ctl.warm_pick offers WireGuard carriers only). -> st"""
        w = self._warm
        real = act['do'] != 'none' or wan is False or facts.get('late') is True
        if w is not None:
            if real:
                self.warm_stop()
                return st
            hs = ov_exec._handshake(self.ctx, w['dev'], w['pub'])
            live = hs is not None and hs > 0
            if not live and now - w['t0'] < ov_ctl.warm_wait(cfg):  # a12-72e FIX Н7: 22 s, not 11 s, before «dead»
                return st
            self.warm_stop()
            keep = (st.get('_note'), st.get('_lnote'))
            st = ov_ctl.warm_note(st, w['server'], live, now, cfg)
            st['_note'], st['_lnote'] = keep
            self.say(C('OWN-WARM-OK') if live else C('OWN-WARM-FAIL'),
                     [['tunnel', w['tunnel']], ['server', w['server']], ['seconds', round(now - w['t0'], 1)]])
            return st
        if real or self.settings['warm'] != 'on':
            return st
        cand = ov_ctl.warm_pick(model, st, now, cfg, facts)
        if cand is None:
            return st
        srv = next((x for x in model['servers'] if x['id'] == cand['server']), None)
        keep = (st.get('_note'), st.get('_lnote'))
        st = ov_ctl.warm_note(st, cand['server'], None, now, cfg)  # the storm guard's clock starts with the START
        st['_note'], st['_lnote'] = keep
        if srv is None:
            return st
        self.ctx.run(ov_plan.warm_down(ov_plan.WARM_DEV))  # a stray interface of a dead daemon
        plan = ov_plan.warm_steps(ov_plan.WARM_DEV, srv)
        if ov_plan.check_secrets(plan, self.ctx.secrets) is not None:
            self.say(C('OWN-SECRET-IN-ARGV'))
            return st
        for s in plan['steps']:
            data, have = ov_exec._stdin(self.ctx, plan, s.get('stdin'))
            rc = self.ctx.run(s['argv'], data)[0] if have else 1
            if rc != 0:  # our own failure is no evidence about the server: no verdict, the clock only
                self.warm_stop()
                return st
        self._warm = {'dev': ov_plan.WARM_DEV, 'tunnel': cand['tunnel'], 'server': cand['server'], 'pub': srv['pub'], 't0': now}
        return st

    def test_stop(self, why=None, now=None):
        """a12-110: remove the continuous test's interface; with `why` the testing itself ends (VPN-OWN-541 once)."""
        t = self._test
        if t is not None and t.get('batch'):
            self.ctx.run(ov_plan.warm_down(ov_plan.TEST_DEV))
            t['batch'] = None
        if why is not None and t is not None:
            self._test = None
            self.say(C('OWN-TEST-STOP'), [['why', why]] + ([['seconds', math.floor((now - t['since']) * 10 + 0.5) / 10]] if now is not None else []))

    def test_step(self, model, st, act, wan, facts, now, cfg):
        """a12-110 (owner 30.11 ~16:30: «когда определили, что интернета нет, все хосты сдохли - мы всё равно должны постоянно тестировать
        по двум каналам, по двум протоколам; интернет может в любой момент появиться - моментально восстанавливаемся»): TESTING is
        separate from CARRYING. While every member of a pair is dead (ov_ctl.test_cands) the WireGuard servers of its dead WireGuard members
        are tested round after round: a throw-away interface (ov_plan.test_steps, TEST_DEV) with test_batch peers at once, handshakes only
        (no login, no traffic of ours), read every tick, removed after test_window s or at the first answer - the answers go to
        ov_ctl.warm_note (fresh live; decide takes such a server AT ONCE, tested_live). The OpenVPN members are tested by their executor
        (paced attempts). A real WireGuard action of this tick abandons the batch without a verdict (one key on two endpoints of one server
        breaks both); the WAN down / a late tick / the setting off stop the testing (VPN-OWN-541 why=wan|off: no verdict without the WAN,
        it goes on at once when the WAN is back); a member answering ends it (why=recovered). VPN-OWN-540 start, 542 an answer. -> st"""
        t = self._test
        cfg = ov_ctl._cfg(cfg)
        off = self.settings.get('test') != 'on'
        down = wan is False or facts.get('late') is True
        cands = None if off or down else ov_ctl.test_cands(model, st, now, cfg, facts)
        pair = {m for c in model.get('channels', []) if c.get('role') == 'pair' for m in (c.get('members') or [])}
        for tid, ex in (getattr(self, '_ov', None) or {}).items():
            # the OpenVPN members of the dead pair are tested at the account's pace (no soft hold: ov_ovpn.may_try facts testing)
            ex.testing = bool(cands) and tid in pair
        if not cands:
            if t is not None:
                self.test_stop('off' if off else ('wan' if wan is False else 'recovered'), now)
            return st
        tun = act.get('tunnel')
        wg_real = act.get('do') in ('server', 'restart') and isinstance(tun, str) and not ov_mode.is_ovpn(model, tun)
        beside, clash = test_beside(model, act, wg_real, cfg)
        if t is None:
            self.ctx.run(ov_plan.warm_down(ov_plan.TEST_DEV))  # a stray interface of a dead daemon
            t = self._test = {'since': now, 'cursor': 0, 'batch': None, 't0': None}
            self.say(C('OWN-TEST-START'), [['servers', len(cands)], ['batch', cfg['test_batch']], ['window', cfg['test_window']]])
        if t['batch']:
            if wg_real and (not beside or any(clash(x['server']) for x in t['batch'])):
                self.test_stop()  # abandoned without a verdict
                return st
            rc, out, _e = self.ctx.run(['wg', 'show', ov_plan.TEST_DEV, 'latest-handshakes'])
            live = [x for x in t['batch'] if rc == 0 and (ov_kernel.handshake_of(out, ov_plan.TEST_DEV, x['pub']) or 0) > 0]
            if not live and now - t['t0'] < cfg['test_window']:
                return st
            self.test_stop()  # the interface goes BEFORE a tunnel takes the answering server
            keep = (st.get('_note'), st.get('_lnote'))
            for x in live:
                st = ov_ctl.warm_note(st, x['server'], True, now, cfg)
                self.say(C('OWN-TEST-ANSWER'), [['tunnel', x['tunnel']], ['server', x['server']], ['seconds', math.floor((now - t['since']) * 10 + 0.5) / 10]])
            st['_note'], st['_lnote'] = keep
            if live:
                return st  # decide takes it in the next tick (tested_live)
        if wg_real and not beside:
            return st
        start = t['cursor'] % len(cands)
        ring = cands[start:] + cands[:start]
        batch, ident = [], None
        nxt = len(ring)
        for i, (tid, sid) in enumerate(ring):
            srv = next((x for x in model['servers'] if x['id'] == sid), None)
            if srv is None or not srv.get('pub') or (ident is not None and srv.get('identity') != ident) or (beside and clash(sid)):
                continue
            ident = srv.get('identity')
            batch.append({'tunnel': tid, 'server': sid, 'pub': srv['pub'], 'srv': srv})
            if len(batch) >= int(cfg['test_batch']):
                nxt = i + 1
                break
        t['cursor'] = (start + nxt) % len(cands)  # the next batch starts after the last server taken (one identity per batch)
        if not batch:
            return st
        plan = ov_plan.test_steps(ov_plan.TEST_DEV, [x['srv'] for x in batch])
        if ov_plan.check_secrets(plan, self.ctx.secrets) is not None:
            self.say(C('OWN-SECRET-IN-ARGV'))
            return st
        for s in plan['steps']:
            data, have = ov_exec._stdin(self.ctx, plan, s.get('stdin'))
            rc = self.ctx.run(s['argv'], data)[0] if have else 1
            if rc != 0:  # our own failure is no evidence about the servers: no verdict, the next batch next time
                self.ctx.run(ov_plan.warm_down(ov_plan.TEST_DEV))
                return st
        t['batch'] = [{'tunnel': x['tunnel'], 'server': x['server'], 'pub': x['pub']} for x in batch]
        t['t0'] = now
        return st

    def netwd_tick(self, smp=None):
        """Lesson 12: one network watchdog step (ov_netwd). The evidence is written to flash BEFORE the reboot; the reboot
        runs only for a verdict with reboot=True (setting on + the boot-loop guard). Never raises into the daemon loop."""
        try:
            if smp is None:
                if self._kmsg is None:
                    self._kmsg = ov_netwd.Kmsg()
                smp = ov_netwd.sample(self.settings['netwd_dev'], self._kmsg)
            self.usb_klog(smp.get('klog') if isinstance(smp, dict) else None)  # a12-107 usb: the stick's kernel findings (never raises)
            self.nl_klog(smp)  # a12-111 stick week: the kernel lines that explain an outage (VPN-OWN-673; never raises)
            persist = ov_exec.read_json(self.p('netwd.json'))  # False = damaged: the history is unknown, never a reboot
            smp = dict(smp)
            smp.setdefault('busy', self.mode() != 'on' or os.path.isdir(self.r('lock')))  # OP-M6: a transition is running
            self._nw, nper, v = ov_netwd.step(self._nw, persist, smp, self.settings['netwd'])
            base = persist if isinstance(persist, dict) else ({'chain': []} if persist is None else None)
            if nper is not False and nper != base:  # False = still an unknown history: the damaged file is left alone
                ov_exec.write_json(self.p('netwd.json'), nper)
            if v is None:
                return None
            ev = ov_netwd.evidence(smp, v)
            name = 'netwd-%s-%d.json' % (str(smp.get('boot'))[:8], int(smp.get('up') or 0))
            ov_exec.write_json(self.p(name), ev)  # flash, synced: survives the reboot that follows
            # Opus 22.11 OP-M6: the decision is published with its code (event log + notice), not only noticed
            self.say(v['code'], [['reason', v['reason']], ['frozen_s', v['frozen_s']], ['chain', v['chain']],
                                 ['evidence', name]])
            if v['reboot'] and not self.reboot_now():
                self._nw.pop('fired', None)  # the reboot did not start: the next step decides again (the chain is kept)
                self.say(C('OWN-NETWD-HANG'), [['reason', 'reboot-not-started'], ['evidence', name]])
            return v
        except Exception:  # noqa: BLE001 - the watchdog never stops the daemon
            return None

    REBOOT_CMD = ('(sleep 10; echo 1 >/proc/sys/kernel/sysrq; echo b >/proc/sysrq-trigger) >/dev/null 2>&1 & '
                  'sync; reboot -f >/dev/null 2>&1 &')

    def reboot_now(self):
        """Opus 22.11 OP-M6: like the product's watchdog - `reboot -f` in the background (a plain reboot goes through procd
        / rc.d and may never finish on a hung network block) and the sysrq `b` after 10 s. -> the shell started."""
        return self.ctx.run(['sh', '-c', self.REBOOT_CMD])[0] == 0

    # a12-110 (analogs research 107, ideas 1 and 2) ----------------------------------------------------------------------------------------
    TPUT_FILE = 'tput.out'
    TPUT_GRACE = 30  # critic -110 H-1: s after tput_timeout before a missing result is «unknown» (the DoH through the tunnel: up to 12 s first)
    ONCE_HOUR = 3600

    def dev_rx(self, dev):
        """The rx byte counter of a device (sysfs, under the test root) | None."""
        try:
            with open('%s/sys/class/net/%s/statistics/rx_bytes' % (self.root or '', dev)) as f:
                return int(f.read().strip())
        except (OSError, ValueError):
            return None

    def self_argv(self):
        """This module's own command line (the interpreter, the script, the folders) for a background process."""
        return [sys.executable or 'python3', os.path.abspath(__file__), '--conf', self.conf, '--ram', self.ram]

    def tput_start(self, cand):
        """One throughput probe in the background (never waits in the tick): the module's own short process `tput-fetch <dev>`
        (cmd_tput_fetch: the name through the tunnel, then curl bound to OUR WireGuard device), the result line into <ram>/tput.out.
        Started like news-fetch (a new session, never waited for). Critic -110 (found while fixing H-1): the -110 `sh -c` line carried single
        quotes, which the argv guard (ov_exec.argv_problem) refuses - every due tick said VPN-OWN-383 and the probe never ran. Under --root
        (tests) the command line goes to <root>/tput-spawned.json. -> True when started."""
        tid, _sid, dev = cand
        url = self.settings['tput_url']
        if not ov_kernel.DEV.match(dev or '') or not isinstance(url, str) or TPUT_URL.match(url) is None or ov_health.tput_target(url) is None:
            return False
        f = self.r(self.TPUT_FILE)
        try:
            os.remove(f)
        except OSError:
            pass
        argv = self.self_argv() + ['tput-fetch', dev]
        try:
            if self.root:
                ov_exec.write_json(os.path.join(self.root, 'tput-spawned.json'), argv, sync=False)
            else:
                subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 close_fds=True, start_new_session=True)
            return True
        except OSError:
            return False

    def cmd_loss_probe(self, token=None):
        """`loss-probe <token>` (a12-112 loss): one background loss round - ov_lossd.run (batches of at most 7 endpoints, each one argv
        command; the result into <ram>/loss.json after every batch). Started by the daemon tick (ov_lossd.step), never waited for."""
        try:
            ov_lossd.run(self, token)
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as e:
            self._event('loss-probe %s' % type(e).__name__)
        return C('OWN-PLAN-NOOP')

    def cmd_tput_fetch(self, dev=None):
        """`tput-fetch <dev>` (critic -110 H-1: the probe's own process): the host of tput_url is resolved THROUGH the same tunnel - DNS
        over HTTPS to dns.google pinned to 8.8.8.8, bound to `if!<dev>` (ov_news.doh_argv, the news' helper) - never by the router's
        resolver (GL's dnsmasq asks its servers through the WAN: the ISP would see the name of the test address every tput_every s); then
        the download pinned to that address (`--resolve`, ov_health.tput_argv). No address = ` rc=6` (VPN-OWN-524 why=rc6, never «slow»),
        nothing else runs. The result line goes into <ram>/tput.out at once (atomic: the tick never reads a half line)."""
        url = self.settings.get('tput_url')
        t = ov_health.tput_target(url) if isinstance(url, str) and TPUT_URL.match(url) else None
        line = ' rc=2'
        if isinstance(dev, str) and ov_kernel.DEV.match(dev) and t is not None:
            ip = None
            if not t[2]:
                argv = ov_news.doh_argv(dev, t[0])
                rc, out, _ = self.ctx.run(argv, timeout=12, max_out=ov_news.MAX_BYTES) if argv else (1, '', '')
                ip = ov_news.doh_address(out) if rc == 0 else None
            argv = ov_health.tput_argv(dev, url, ip, self.settings) if t[2] or ip is not None else None
            if argv is None:
                line = ' rc=%d' % ov_health.TPUT_DNS_RC
            else:
                rc, out, _ = self.ctx.run(argv, timeout=int(self.settings['tput_timeout']) + 5, max_out=256)
                line = '%s rc=%d' % ((out or '').strip()[:120], rc)
        try:
            ov_exec.write_bytes(self.r(self.TPUT_FILE), (line + '\n').encode('utf-8'), sync=False)
        except OSError:
            pass
        return C('OWN-PLAN-NOOP')

    def say_hourly(self, hf, key, code, fields, now):
        """A code said at most once an hour (its last time in health.json 'once')."""
        once = hf.get('once') if isinstance(hf.get('once'), dict) else {}
        t = once.get(key)
        if isinstance(t, (int, float)) and not isinstance(t, bool) and 0 <= now - t < self.ONCE_HOUR:
            return None
        once[key] = now
        hf['once'] = once
        return self.say(code, fields)

    def analog_step(self, model, probes, st, now, hf):
        """a12-110: after the probes, before decide(). (1) the quality of every probed tunnel (ov_health.quality: VPN-OWN-520 degraded /
        521 recovered; critic -110 M-4: field carrier - a spare tunnel's 520 is the journal only, never Telegram; with q_switch 1 a WireGuard carrier bad for q_hold s = a failure signal VPN-OWN-522); (2) the throughput probe of one
        WireGuard carrier at a time (ov_health.tput_*; a confirmed slow tunnel = a failure signal VPN-OWN-523; unknown = VPN-OWN-524 once an
        hour); (3) a signal with something to change to (ov_ctl.signal_target; none = only the report, signal=none) passes the hourly budget
        signal_max (VPN-OWN-525 once an hour when held) and only then marks the probe {'force': key} - the probe stays ok (a12-110 golden3
        H-2: the tunnel works): ov_ctl changes the tunnel's server to the next live one (never a dead verdict, a bridge or «all dead»). The
        memories live in health.json (q, tp, sig, once; RAM). -> probes"""
        cfg = self.settings
        need = int(cfg['fails_needed'])
        fails = st.get('fails') if isinstance(st.get('fails'), dict) else {}
        wg = {t['id']: t for t in model.get('tunnels', [])}
        carriers = sorted({c['active'] for c in model.get('channels', []) if isinstance(c.get('active'), str)
                           and c['active'] in wg and not ov_mode.is_ovpn(model, c['active'])})
        signals = []
        q = ov_health.quality_keep(hf.get('q'), sorted(probes))
        for tid in sorted(probes):
            p = probes[tid]
            sid = wg[tid]['active'] if tid in wg else None
            ok = p.get('ok') is True
            dead = int(fails.get(tid) or 0) + (0 if ok else 1) >= need or (p.get('txnorx') is True and not ok)
            q, o = ov_health.quality(q, tid, sid, ok, p.get('rtt'), now, cfg, dead, tid in carriers and tid not in st.get('pending', {}))
            f = [['tunnel', tid], ['server', sid], ['loss', o['loss']], ['rtt', o['rtt']], ['n', o['n']], ['carrier', tid in carriers]]
            if o['ev'] == 'degraded':
                self.say(C('OWN-QUALITY-DEGRADED'), f + [['fail_loss', cfg['q_fail_loss']], ['fail_rtt', cfg['q_fail_rtt']],
                                                         ['switch', int(cfg['q_switch'])]])
            elif o['ev'] == 'recovered':
                self.say(C('OWN-QUALITY-RECOVERED'), f + [['rec_loss', cfg['q_rec_loss']], ['rec_rtt', cfg['q_rec_rtt']]])
            if o['force']:
                signals.append((tid, 'OWN-QUALITY-FAIL', f + [['hold', cfg['q_hold']]]))
        hf['q'] = q
        tp = dict(hf['tp']) if isinstance(hf.get('tp'), dict) else {}
        run = tp.get('run') if isinstance(tp.get('run'), dict) else None
        if run is not None:
            try:
                with open(self.r(self.TPUT_FILE)) as fh:
                    text = fh.read(4096)
            except OSError:
                text = None
            res = ov_health.tput_parse(text)
            t0 = run.get('t0') if isinstance(run.get('t0'), (int, float)) else now
            if res is not None or not 0 <= now - t0 <= int(cfg['tput_timeout']) + self.TPUT_GRACE:
                cand = [run.get('tid'), run.get('sid'), run.get('dev')]
                rx1, rx0 = self.dev_rx(run.get('dev') or ''), run.get('rx0')
                rx = rx1 - rx0 - int((res or {}).get('bytes') or 0) if isinstance(rx1, int) and isinstance(rx0, int) and rx1 >= rx0 else None
                v = ov_health.tput_judge(res, cfg, rx)
                tp, confirmed = ov_health.tput_after(tp, cand, v, now)
                self._event('tput %s %s v=%s rate=%s why=%s' % (cand[0], cand[1], v['v'], v.get('rate'), v['why']))
                if v['v'] == 'unknown':
                    self.say_hourly(hf, 'tput-unknown', C('OWN-TPUT-UNKNOWN'), [['tunnel', cand[0]], ['why', v['why']]], now)
                if confirmed and cand[0] in wg and wg[cand[0]]['active'] == cand[1]:
                    signals.append((cand[0], 'OWN-TUNNEL-SLOW', [['tunnel', cand[0]], ['server', cand[1]], ['rate', v.get('rate')],
                                                                 ['limit', int(cfg['tput_rate'])], ['why', v['why']]]))
                try:
                    os.remove(self.r(self.TPUT_FILE))
                except OSError:
                    pass
        else:
            cands = [[tid, wg[tid]['active'], wg[tid]['dev']] for tid in carriers  # only OUR WireGuard devices (never a WAN device)
                     if (probes.get(tid) or {}).get('ok') is True and tid not in st.get('pending', {}) and ov_kernel.DEV.match(wg[tid].get('dev') or '')]
            c = ov_health.tput_due(tp, now, cfg, cands)
            if c is not None:
                if self.tput_start(c):
                    tp.update(run={'tid': c[0], 'sid': c[1], 'dev': c[2], 't0': now, 'rx0': self.dev_rx(c[2])})
                tp.update(last=now, rr=c[0])  # a start that failed is tried again after tput_every s, never every tick
        hf['tp'] = tp
        ctl = self.ctl_cfg() if signals else None
        for tid, key, f in signals:
            if (probes.get(tid) or {}).get('ok') is not True:
                continue  # already failing this tick: the usual machinery has it
            if ov_ctl.signal_target(model, st, tid, now, ctl) is None:
                # a12-110 golden3 H-2: nothing to change to - no signal (never a verdict, never a bridge, never «all dead»), only the report
                self.say(C(key), f + [['signal', 'none']])
                continue
            sig, allowed = ov_health.signal_take(hf.get('sig'), now, cfg['signal_max'])
            hf['sig'] = sig
            if key == 'OWN-TUNNEL-SLOW' or allowed:
                self.say(C(key), f + [['signal', 'yes' if allowed else 'held']])
            if allowed:
                # a12-110 golden3 H-2: the tunnel WORKS - the probe stays ok; ov_ctl changes its server (FORCE_KEYS, signal_target)
                probes[tid] = dict(probes[tid], force=key)
            else:
                self.say_hourly(hf, 'signal-held', C('OWN-SIGNAL-HELD'), [['tunnel', tid], ['why', key], ['used', len(sig)],
                                                                         ['limit', int(cfg['signal_max'])]], now)
        return probes

    # a13-130 judge of a tunnel's liveness (owner 07.12: one function in its own file, one call; design reviewed with Codex) ------------
    def judge_tick(self, probes, items, info, kpeers, now, wan_down, carriers, pair_reserves=()):
        """For every WireGuard tunnel whose ping did not answer: ov_judge.judge(evidence) -> the probe as the controller sees it.
        alive/active (a site answered) = an answer like a ping; alive/traffic (data arrives) on a CARRIER = passive, no cap (nocap); dead
        (six network failures, known RX below the traffic threshold) = a failed probe; unknown while the sites are (to be) checked = wait_sites, at most
        ov_judge.WAIT_MAX s per episode (the daemon's own clock - every reader of wait_sites gets a bounded mark). The six-site check runs in
        the BACKGROUND (judge_start / judge_collect), with a dedicated slot for a pair standby. Each result belongs to the tunnel's
        device + peer key (not the global generation) and counts WEB_FRESH s from its start, renewed while a tunnel lives by its sites."""
        rxh = self.__dict__.setdefault('_jrx', {})
        jobs = self.__dict__.setdefault('_jjob', {})
        res = self.__dict__.setdefault('_jres', {})
        last = self.__dict__.setdefault('_jlast', {})
        jw = self.__dict__.setdefault('_jwait', {})
        out = dict(probes)
        for tid, kp in (kpeers or {}).items():
            h = rxh.get(tid)
            rx = kp.get('rx') if isinstance(kp, dict) else None
            idn = self.judge_key_of(kp)  # a13-137 C8: the measurement identity (server, endpoint, connection), not the peer key alone
            if h is None or h['id'] != idn or not isinstance(rx, (int, float)) or (h['pts'] and rx < h['pts'][-1][1]):
                h = {'id': idn, 'pts': []}  # a new peer / server / connection, a counter reset: the window starts anew
            if isinstance(rx, (int, float)):
                h['pts'] = [x for x in h['pts'] if now - x[0] <= 12] + [(now, rx)]
            rxh[tid] = h
        if wan_down:  # trio R5/R6 (Codex, Nano): a result measured across a WAN outage proves nothing afterwards - the running check too
            res.clear()
            jw.clear()
            rxh.clear()  # a13-137 C9 (Codex 12.12): the RX window too - after the WAN returns only NEW data counts
            for job in jobs.values():
                self.__dict__.setdefault('_jlate', []).append(job['path'])
            jobs.clear()
        keys = {}
        for tid, dev, _tmo, _targets in items:
            keys[tid] = [dev, self.judge_key_of(kpeers.get(tid) if isinstance(kpeers, dict) else None)]  # a13-137 C8
        cache = self.__dict__.setdefault('_jdns', {})
        for tid, entry in list(cache.items()):
            if keys.get(tid) != entry['key']:
                del cache[tid]
        for tid, job in list(jobs.items()):  # trio R4 (Codex): a check of an older device / peer frees the slot at once
            if keys.get(tid) != job['key']:
                del jobs[tid]
                self.__dict__.setdefault('_jlate', []).append(job['path'])
        self.judge_collect(now)
        wg = set(keys)
        for tid, p in list(out.items()):
            # trio 07.12 (Codex R2 #1, R4): an OpenVPN CARRIER alive by its executor's bytecount = alive by its traffic, no cap
            if tid not in wg and tid in carriers and isinstance(p, dict) and p.get('ok') is True and p.get('passive'):
                out[tid] = dict(p, nocap=True, judged='traffic')
        due_now = []
        for tid, dev, _tmo, _targets in items:
            p = out.get(tid)
            key = keys[tid]
            if isinstance(p, dict) and p.get('ok') is True and not p.get('passive'):
                # the ping answered: a check of the earlier suspicion is void, its running job too (trio R2 #2 / R4)
                res.pop(tid, None)
                jw.pop(tid, None)
                job = jobs.pop(tid, None)
                if job is not None:
                    self.__dict__.setdefault('_jlate', []).append(job['path'])
                continue
            if not isinstance(p, dict):
                continue
            pts = [x for x in (rxh.get(tid) or {}).get('pts', []) if now - x[0] <= 10.5]
            rx10 = pts[-1][1] - pts[0][1] if len(pts) >= 2 and pts[-1][0] - pts[0][0] >= 5 else None
            r = res.get(tid)
            fresh = r if r is not None and r['key'] == key and 0 <= now - r['t'] < ov_judge.WEB_FRESH else None
            ev = {'ping': False, 'rx10': rx10, 'hs_age': ((info or {}).get('tunnels', {}).get(tid) or {}).get('hs_age'),
                  'txnorx': bool(p.get('txnorx')), 'sites': fresh['sites'] if fresh else None, 'wan': False if wan_down else None}
            j = ov_judge.judge(ev)
            if fresh is not None and j['why'] == 'sites' and not fresh.get('said'):
                w = fresh['sites']
                fields = [['tunnel', tid], ['answered', w['ok']], ['asked', w['asked']], ['net', w['net']], ['rx_ten', rx10]]
                if w.get('cache_hits'):
                    fields.append(['cache_hits', w['cache_hits']])
                fresh['said'] = self.probe_note(
                    C('OWN-WEB-CONFIRM-ALIVE') if j['verdict'] == 'alive' else C('OWN-WEB-CONFIRM-DEAD'),
                    fields)
            seen = last.get(tid) if last.get(tid, [None])[0] == key else None
            partial = j['kind'] == 'partial'
            renew = (partial or (j['why'] == 'sites' and j['verdict'] == 'alive')) and now - fresh['t'] >= ov_judge.WEB_FRESH / 2.0
            # trio R11 (Nano X2): a member that carries nothing and lives by stray data only is no target - its sites are asked like a
            # need (a site answer is the active proof a way back needs)
            need_x = j['kind'] == 'traffic' and tid not in carriers
            # all-variants (glm53 F2): after the wait episode (or for a member alive by stray data) the checks are paced - at most one
            # every WAIT_MAX s for that tunnel, never a check every tick for ever
            w0 = jw.get(tid)
            slow = (need_x or (w0 is not None and now - w0[1] >= ov_judge.WAIT_MAX)) and seen is not None \
                and 0 <= now - seen[1] < ov_judge.WAIT_MAX
            if slow:
                need_x = False
            if (j['need_sites'] and not slow) or renew or need_x or (j['kind'] == 'traffic' and tid in carriers and
                                                      (seen is None or now - seen[1] >= ov_judge.TRAFFIC_EVERY)):
                due_now.append((not (j['need_sites'] or renew or need_x), seen[1] if seen else -1, tid not in carriers, tid, dev, key))
            if j['verdict'] == 'alive' or j['verdict'] == 'dead' or j['why'] == 'wan':
                jw.pop(tid, None)  # the episode of waiting ends with a verdict (or no WAN)
            if j['verdict'] == 'alive' and j['kind'] == 'active':
                q = dict(p, ok=True, judged=j['why'])
                if j['why'] == 'sites':
                    q['web_age'] = now - fresh['t']  # trio R7: the controller moves the LAN only on a fresh one (ov_ctl._fresh_answer)
                q.pop('passive', None)
                q.pop('txnorx', None)
                out[tid] = q
            elif j['verdict'] == 'alive' and tid in carriers:
                # trio 07.12 (Codex F05): data arriving only KEEPS the tunnel that carries the LAN; a member that carries nothing is
                # never made a target by it (the old capped passive stays for it)
                out[tid] = dict(p, ok=True, passive=True, nocap=True, judged='traffic')
            elif partial and tid in carriers:
                # A verified site keeps the current path. A reserve still needs the site quorum or an active ping.
                jw.pop(tid, None)
                out[tid] = dict(p, ok=True, passive=True, nocap=True, judged='sites-partial')
            elif j['verdict'] == 'dead':
                # trio 07.12 (Codex F01): all six sites failed on the network and no data arrives - dead overrides a passive «ok»
                q = dict(p, ok=False, judged='dead')
                q.pop('passive', None)
                q.pop('nocap', None)
                out[tid] = q
            elif j['verdict'] == 'unknown' and j['why'] != 'wan' and (partial or j['need_sites'] or tid in jobs):
                w0 = jw.get(tid)
                if w0 is None or w0[0] != key or w0[1] > now:
                    w0 = jw[tid] = [key, now]
                if now - w0[1] < ov_judge.WAIT_MAX:  # trio R4: the wait is bounded at its source
                    out[tid] = dict(p, wait_sites=True)
        if due_now:
            # Keep each job's slot until collection, even if the pair switches while it runs.
            # In each slot, check urgent evidence first, then the tunnel checked longest ago.
            busy = {job.get('slot', 'main') for job in jobs.values()}
            for _n, _t, _c, tid, dev, key in sorted(due_now, key=lambda x: (x[0], x[1], x[2], x[3])):
                slot = 'reserve' if tid in pair_reserves else 'main'
                if slot not in busy and tid not in jobs and self.judge_start(tid, dev, key, now, slot):
                    busy.add(slot)
                    last[tid] = [key, now]
                    q = out.get(tid)
                    if isinstance(q, dict) and q.get('ok') is not True and 'wait_sites' not in q and \
                            now - jw.setdefault(tid, [key, now])[1] < ov_judge.WAIT_MAX:
                        out[tid] = dict(q, wait_sites=True)
        return out

    @staticmethod
    def judge_idn(t, s, st):
        """a13-137 C8 (Codex 12.12): the identity a liveness measurement belongs to - the peer key, the server id, its endpoint and the
        tunnel's connection generation (its last restart): two servers sharing one public key never share a site answer or an RX window"""
        def _rs(d):
            v = (d.get('restarts') or {}).get(t.get('id')) if isinstance(d, dict) and isinstance(d.get('restarts'), dict) else None
            return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None
        # a13-137 R4-2 (Codex 6.3 r4 №2): the reserve tier restarts its members in its own state (prov.rst.restarts): the generation is
        # the LATEST restart of either tier, so a «yes» of the reserve's connection before its restart never counts either
        pv = st.get('prov') if isinstance(st, dict) and isinstance(st.get('prov'), dict) else None
        rr = [x for x in (_rs(st), _rs(pv.get('rst') if pv else None)) if x is not None]
        r = max(rr) if rr else None
        return '|'.join([str(s.get('pub')), str(t.get('active')), str(s.get('host')), str(s.get('port')),
                         '%.3f' % r if isinstance(r, (int, float)) and not isinstance(r, bool) else '-'])

    @staticmethod
    def judge_key_of(kp):
        """the measurement identity of a kernel peer record (judge_idn; an older record without it: its public key)"""
        if not isinstance(kp, dict):
            return None
        return kp.get('idn') if kp.get('idn') is not None else kp.get('pub')

    def judge_start(self, tid, dev, key, now, slot='main'):
        """the six-site check of one tunnel in the background: <ram>/judge.<tid> when done (sh -s: the script on stdin)"""
        cached = ov_judge.dns_cached(self.__dict__.get('_jdns', {}).get(tid), key, now)
        script = ov_judge.web_script(dev, self.settings.get('dns_port'), cached=cached)
        path = self.judge_spawn(tid, script)
        if path is None:
            return False
        self._jjob[tid] = {'key': key, 'start': now, 'path': path, 'slot': slot}
        return True

    def judge_spawn(self, tid, script):
        """one site check in the background (sh -s: the script on stdin) -> the path of its result file | None (not started)"""
        if script is None or not TOKEN.match(tid or ''):
            return None
        # trio 07.12 (Codex F06): every attempt has its own file (judge.<tid>.<n>) - a late writer of an older attempt never answers a newer
        if '_jsalt' not in self.__dict__:  # the first check of this process: the leftovers of a killed daemon go (trio R4 Nano D4)
            d = os.path.dirname(self.r('judge.x'))
            for n in (os.listdir(d) if os.path.isdir(d) else []):
                if n.startswith('judge.'):
                    try:
                        os.remove(os.path.join(d, n))
                    except OSError:
                        pass
        self._jseq = (self.__dict__.get('_jseq') or 0) % 999999 + 1
        salt = self.__dict__.setdefault('_jsalt', '%d-%d' % (int(time.time()) % 1000000, os.getpid()))  # trio R4/R5: unique per process
        path = self.r('judge.%s.%s.%d' % (tid, salt, self._jseq))
        body = '( { %s } > %s.tmp 2>/dev/null; mv -f %s.tmp %s ) >/dev/null 2>&1 &\n' % (script.rstrip().rstrip(';') + ';', path, path, path)
        rc, _o, _e = self.ctx.run(['sh', '-s'], stdin=body, timeout=5)
        return path if rc == 0 else None

    def judge_collect(self, now):
        """a finished background check -> _jres[tid] {key, t = when it STARTED, sites (ov_judge.web_parse, None = incomplete), used}; a job
        older than WEB_TMO + 12 s is dropped and its late output is ignored (removed when it appears: judge.<tid>.<n> is never reused)"""
        for tid, job in list(self._jjob.items()):
            late = now - job['start'] > ov_judge.WEB_TMO + 12 or now < job['start']
            try:
                with open(job['path']) as f:
                    text = f.read()
            except OSError:
                if late:
                    del self._jjob[tid]
                    self.__dict__.setdefault('_jlate', []).append(job['path'])
                continue
            for f in (job['path'], job['path'] + '.tmp'):
                try:
                    os.remove(f)
                except OSError:
                    pass
            del self._jjob[tid]
            sites = None if late else ov_judge.web_parse(text)
            if sites is not None:
                self._jres[tid] = {'key': job['key'], 't': job['start'], 'sites': sites, 'used': False}
                cache = self.__dict__.setdefault('_jdns', {})
                entry = cache.get(tid)
                ov_judge.dns_forget(text, entry, job['key'])
                learned = ov_judge.dns_learn(text, job['start'])
                if learned:
                    if not entry or entry['key'] != job['key']:
                        entry = cache[tid] = {'key': job['key'], 'hosts': {}}
                    entry['hosts'].update(learned)
        gone = []
        for p in self.__dict__.get('_jlate') or []:  # the late output of a dropped attempt: removed when it shows up (at most 20 kept)
            try:
                os.remove(p)
                gone.append(p)
            except OSError:
                pass
        if self.__dict__.get('_jlate'):
            self._jlate = [p for p in self._jlate if p not in gone][-20:]

    # a13-137 stage 5 «ИНТЕРНЕТ ВСЕГДА» (owner 13.12, DESIGN-ALWAYS-ONLINE-137): the readiness map (ov_online) ---------------------------
    def judge_rx10(self, tid, now):
        """the transport bytes of `tid` over the last ~10 s (the judge's RX window) | None (not measured long enough)"""
        pts = [x for x in ((self.__dict__.get('_jrx') or {}).get(tid) or {}).get('pts', []) if now - x[0] <= 10.5]
        return pts[-1][1] - pts[0][1] if len(pts) >= 2 and pts[-1][0] - pts[0][0] >= 5 else None

    def online_ovpn_idn(self, tid, dev):
        """the measurement identity of an OpenVPN member's live device: the device + the host its process talks to"""
        t = (getattr(self, '_ov', None) or {}).get(tid)
        host = t.hosts.get(dev) if t is not None and isinstance(getattr(t, 'hosts', None), dict) else None
        # a13-137 R3-2 (Codex 6.3 r3 №2): + the process's pid = its connection generation (a reconnect = a new process = a new identity)
        proc = t.procs.get(dev) if t is not None and isinstance(getattr(t, 'procs', None), dict) else None
        pid = getattr(proc, 'pid', None)
        if pid is None:
            pid = getattr(getattr(proc, 'p', None), 'pid', None)
        return 'ovpn|%s|%s|%s' % (dev, host if isinstance(host, str) else '', pid if isinstance(pid, int) and not isinstance(pid, bool) else '')

    @staticmethod
    def online_failed(probes):
        """the readiness map failed this tick: no map = no move (every probe ready False) - Nano D6: a held OpenVPN member keeps
        ov_online.stamp's form (no `ready`: its move is the login that claims the session, ov_ctl._carry_held), the failed map never makes it
        unmovable. Lua twin: App.online_failed"""
        return {tid: (dict(p, ready=False) if isinstance(p, dict) and p.get('held') is not True else p) for tid, p in (probes or {}).items()}

    def online_tick(self, probes, items, kpeers, now, wan_down, carriers, ovdevs, model, st=None):
        """Every tick, after the judge: (1) the finished checks of the map and the judge's own fresh six-site results go into the map;
        (2) the due checks start - every kept-up tunnel (the WireGuard items with a measured peer + the live OpenVPN devices): a carrier
        (any channel's active member) every online_carrier s, any other every online_reserve s, a light check (ONE site, the circle) after a
        «yes», the full judge first / after a miss / after anything else; at most ov_online.JOBS at once, the urgent and the carriers
        first; (3) every probe is stamped (ov_online.stamp: `ready`, DEAD_N active failures = dead). Nothing is checked while the WAN is
        down (the map starts anew). The view goes to <ram>/ready.json for the core state. -> the stamped probes"""
        m = self.__dict__.setdefault('_omap', ov_online.new())
        c = ov_online.cfg(self.settings)
        jobs = self.__dict__.setdefault('_ojob', {})
        tun = {}
        tunnels = {t.get('id'): t for t in (model or {}).get('tunnels') or [] if isinstance(t, dict)}
        servers = {x.get('id'): x for x in (model or {}).get('servers') or [] if isinstance(x, dict)}
        for tid, dev, _tmo, _targets in items:
            idn = self.judge_key_of(kpeers.get(tid) if isinstance(kpeers, dict) else None)
            t = tunnels.get(tid)
            if idn is None and t is not None and t.get('active') in servers:
                # no handshake read yet: the identity from the model - with the restart generation (Codex 6.3 r5 №2: else an old «yes»
                # keeps its identity across a restart)
                idn = self.judge_idn(t, servers[t['active']], st)  # st = the controller's state (restarts)
            if idn is not None:
                tun[tid] = (dev, idn, (tunnels.get(tid) or {}).get('active'))
        rxh = self.__dict__.setdefault('_jrx', {})
        for tid in sorted(ovdevs or {}):
            if tid not in tun:
                tun[tid] = (ovdevs[tid], self.online_ovpn_idn(tid, ovdevs[tid]), None)
                if not wan_down:
                    # a13-137 F2 (review C2): an OpenVPN device's RX window from its own counter (the judge reads WireGuard peers only)
                    rx = self.dev_rx(ovdevs[tid])
                    h = rxh.get(tid)
                    if h is None or h['id'] != tun[tid][1] or rx is None or (h['pts'] and rx < h['pts'][-1][1]):
                        h = {'id': tun[tid][1], 'pts': []}  # a new device / host, an unread or reset counter: the window starts anew
                    if rx is not None:
                        h['pts'] = [x for x in h['pts'] if now - x[0] <= 12] + [(now, rx)]
                    rxh[tid] = h
        if wan_down:
            ov_online.wan_down(m)
            for job in jobs.values():
                self.__dict__.setdefault('_jlate', []).append(job['path'])
            jobs.clear()
        for tid, job in list(jobs.items()):  # (1) the map's own checks
            late = now - job['start'] > ov_online.JOB_MAX or now < job['start']
            cur = tun.get(tid)
            try:
                with open(job['path']) as f:
                    text = f.read()
            except OSError:
                if late or cur is None or cur[1] != job['idn']:
                    del jobs[tid]
                    self.__dict__.setdefault('_jlate', []).append(job['path'])
                continue
            for f in (job['path'], job['path'] + '.tmp'):
                try:
                    os.remove(f)
                except OSError:
                    pass
            del jobs[tid]
            if late or cur is None or cur[1] != job['idn']:
                continue  # a check of an older device / server proves nothing about the current one
            sites = ov_judge.web_parse(text, job['only'])
            ov_online.note(m, tid, tid, cur[2], cur[1], 'light' if job['only'] is not None else 'full', sites,
                           self.judge_rx10(tid, now), job['start'])
        for tid, r in (self.__dict__.get('_jres') or {}).items():  # the judge's own six-site results (the ping silent) count too
            cur = tun.get(tid)
            if cur is not None and not r.get('omap') and r.get('key') == [cur[0], cur[1]]:
                r['omap'] = True
                ov_online.note(m, tid, tid, cur[2], cur[1], 'full', r.get('sites'), self.judge_rx10(tid, now), r.get('t'))
        ov_online.prune(m, list(tun))
        if not wan_down:  # (2) the due checks
            due = []
            for tid in sorted(tun):
                dev, idn, _sid = tun[tid]
                role = 'carrier' if tid in (carriers or ()) else 'reserve'
                kind = ov_online.due(m, tid, idn, role, now, c)
                if kind is not None and tid not in jobs:
                    e = (m['items'].get(tid) or {})
                    due.append((0 if e.get('urgent') and e.get('idn') == idn else 1, 0 if role == 'carrier' else 1, tid, kind))
            for _u, _r, tid, kind in sorted(due):
                if len(jobs) >= ov_online.JOBS:
                    break
                dev, idn, sid = tun[tid]
                only = ov_online.light_site(m, tid) if kind == 'light' else None
                cached = ov_judge.dns_cached((self.__dict__.get('_jdns') or {}).get(tid), [dev, idn], now)
                path = self.judge_spawn(tid, ov_judge.web_script(dev, self.settings.get('dns_port'), cached=cached, only=only))
                if path is not None:
                    jobs[tid] = {'idn': idn, 'start': now, 'path': path, 'only': only}
                    ov_online.started(m, tid, tid, sid, idn, now, 'carrier' if tid in (carriers or ()) else 'reserve')
        view = ov_online.view(m, now, c)
        # a13-137 R11: the settings the map shows (fresh_s, strict, cadences) are part of the signature - a changed limit is written at once
        sig = [[x['key'], x['state'], x['at']] for x in view['items']] + [[k, c[k]] for k in sorted(c)]
        if sig != self.__dict__.get('_osig'):
            view['up'] = now
            try:
                ov_exec.write_json(self.r('ready.json'), view, sync=False)
                self._osig = sig  # a13-137 R5 (Codex 6.3 r5 №3): remembered only once written - a failed write is tried again next tick
            except OSError as e:
                self._osig = None
                self.usb_internal('ready', e)
        return ov_online.stamp(probes, m, {tid: x[1] for tid, x in tun.items()}, now, c)

    def rx_window(self, model, k, failed):
        """Stage A (emergency path): for the tunnels whose probe failed - did rx grow DURING the probe (the kernel read
        at the tick start vs one `wg show all transfer` now)? -> {tid: True|False|None}; no failed probe = no read."""
        if not failed:
            return {}
        rc, text, _ = self.ctx.run(['wg', 'show', 'all', 'transfer'])
        out = {}
        for tid, dev, _t, _g in failed:
            t = next(x for x in model['tunnels'] if x['id'] == tid)
            s = next((x for x in model['servers'] if x['id'] == t['active']), None)
            xf = (k.get('transfer') or {}).get(dev, {}).get(s['pub']) if s else None
            out[tid] = ov_health.rx_window(xf[0] if xf else None, ov_kernel.rx_of(text, dev, s['pub']) if s and rc == 0
                                           else None)
        return out

    def flush_ev(self, st):
        """Stage A: the controller's events (slow server, account check / suspect / ok, trusted again) into the log.
        a12-111: + the reserve tier's events (tier=reserve) of the provider level."""
        pv = st.get('prov') if isinstance(st.get('prov'), dict) else {}
        rs = pv.get('rst') if isinstance(pv.get('rst'), dict) else None
        for e in list(st.get('ev') or []) + [dict(x, tier='reserve') for x in ((rs or {}).get('ev') or [])]:
            self.say(e['code'], [[k, (','.join(v) if isinstance(v, list) else v)] for k, v in sorted(e.items())
                                 if k != 'code'])
        st['ev'] = []
        if rs is not None:
            rs['ev'] = []

    def prov_attach(self, full, model, st):
        """a12-111 item 31 (stage D): the pair gets its reserve tier (ov_prov.attach_reserve) when the owner chose a reserve provider:
        -> (full, model). First step (spec 5.1: the OpenVPN of a new provider comes with item 30 and its executor): the reserve is its
        WireGuard member only. The kept-up members follow the provider state (prov.up: after 568 / a boot - Nano S3)."""
        if ov_prov.reserve_name(full) is None:
            return full, model
        self._prov_primary = ov_prov.primary_name(full)  # a12-111 (c): the main provider of the per-provider login lists
        pv = st.get('prov') if isinstance(st.get('prov'), dict) else {}
        # a13-119: the reserve waits on its best MEASURED server (never while the reserve carries: then the walk of the tier decides)
        rank = st.get('loss') if pv.get('on') != 'reserve' and isinstance(st.get('loss'), dict) else None
        f2 = ov_prov.attach_reserve(full, self.settings.get('reserve_keep'), self.settings.get('reserve_plan'), rank)
        for c in f2['channels']:
            r = c.get('reserve') if c.get('role') == 'pair' and isinstance(c.get('reserve'), dict) else None
            if r is None:
                continue
            # a12-111 (d): its OpenVPN member too (an .ovpn of the reserve's account, item 30) - kept up only instead of its WireGuard
            if not r['members']:
                c.pop('reserve')
                continue
            r['primary'] = r['primary'] if r.get('primary') in r['members'] else r['members'][0]  # a13-119: the reserve's first protocol (variant_first)
            r['keep'] = [x for x in r['keep'] if x in r['members']] or [r['members'][0]]
            up = [x for x in (pv.get('up') or []) if x in r['members']]
            r['up'] = up or list(r['keep'])
        return f2, ov_model.hold_view(ov_model.effective(f2), ov_ctl.hold_out(st), self.ovpn_countries())

    def prov_move(self, full, act, st, now, cfg):
        """a12-111 item 31: the provider move (do 'tier': one route replace in the pair table, the blackhole stays - VPN-OWN-560 / 562 /
        563 / 564 / 570) or the reserve's kept tunnel (do 'keep'). The reserve members to take down / bring up come with the act."""
        pv = st.get('prov') if isinstance(st.get('prov'), dict) else {}
        m2 = full
        if act['do'] == 'tier':
            m2, _c = ov_model.switch_tier(full, act['channel'], act['tunnel'])
        m2 = dict(m2, channels=[dict(c, reserve=dict(c['reserve'], up=list(pv.get('up') or c['reserve'].get('keep') or [])))
                                if c.get('role') == 'pair' and isinstance(c.get('reserve'), dict) else c for c in m2['channels']])
        # a13-119 (owner 03.12; MT6000 22.11 test: the first Proton server had 40 % loss, its handshake did not grow within 10 s and the move
        # was rolled back, VPN-OWN-024/085): the move to ANOTHER PROVIDER is made once the main provider is exhausted - the LAN has no
        # internet meanwhile - so it waits for the reserve's handshake RESERVE_HS_WAIT s, never less than the setting
        hs = max(self.settings['handshake_wait'], RESERVE_HS_WAIT) if act['do'] == 'tier' and act.get('tier') == 'reserve' else None
        # a13-122 (stand 04.12: «Prefer» VPN-OWN-560 why=prefer ROLLED-BACK, 040 live=false for a kept reserve whose handshake was 35 s old): the controller
        # makes a move to the reserve only for a member its probes answer NOW (ov_provctl._reserve_live), but the health memory only tracks the pair's
        # own peers - a kept reserve tunnel needed a NEW handshake within the wait (none comes on a quiet tunnel) and the move was rolled back. The
        # device of that member is ready for the wait.
        radd = [t['dev'] for t in m2.get('tunnels', []) if t['id'] == act.get('tunnel')] if act['do'] == 'tier' and act.get('tier') == 'reserve' else None
        res = self.converge(m2, self.want(m2), 'switch', async_devs=ov_model.others_async(m2, act.get('tunnel')), hs=hs, ready_add=radd)
        ok = bool(res and res['phase'] == 'COMMITTED')
        if ok and act['do'] == 'tier':
            self.save_model(m2)
        frm =next((c['active'] for c in full['channels'] if c.get('id') == act.get('channel')), None)
        if act.get('quiet'):
            return st
        self.say(act['code'], [[k, act[k]] for k in ('channel', 'tunnel', 'tier', 'why', 'from_provider', 'to_provider', 'tried',
                                                      'seconds', 'seconds_on_reserve', 'stable_s', 'after') if act.get(k) is not None]
                 + [['from', act.get('from') or frm], ['to', act.get('tunnel')], ['phase', res['phase'] if res else None]])  # 203: from / to
        return st

    def leave_hs(self):
        """a12-98 (stand -96 o6: the leave of a lane took 95 s - s18, s22, s20 rolled back after a 10-s handshake wait, s21 then took it): the
        owner's leave is no emergency (the old server still carries while the new one is tried), so its make-before-break waits for the
        THIRD WireGuard initiation (~10.5 s after the first): the setting dead_wait + 1 s (12 s by default), never less than handshake_wait.
        A server that answers on its third initiation was rolled back as «silent» before (dead_wait itself counts 11 s as alive)."""
        return max(self.settings['handshake_wait'], self.settings['dead_wait'] + 1)

    def run_action(self, model, act, st, now, cfg, asynchronous):
        """A restart / server change of one tunnel decided by ov_ctl (pair or lane). asynchronous (Ф3, A-5): the plan does
        not wait for the new handshake; the action is judged by the next ticks' probes (ov_ctl.start_pending)."""
        code = act['code']
        tid = act['tunnel']
        dev = next(x['dev'] for x in model['tunnels'] if x['id'] == tid)
        fields = [['tunnel', tid]] + ([['lane', act['channel']]] if act.get('lane') else [])
        if self._test is not None and self._test.get('batch'):
            # a12-110: the continuous test's interface goes BEFORE a real WireGuard change (one key on two endpoints of one server breaks
            # both: its re-initiation could take the new peer's session during the handshake wait) - abandoned without a verdict.
            # a12-112 outage: with the bridge on only a batch that holds the step's own server (or its host) goes (test_beside)
            beside, clash = test_beside(model, act, not ov_mode.is_ovpn(model, tid), ov_ctl._cfg(cfg))
            if not beside or any(clash(x['server']) for x in self._test['batch']):
                self.test_stop()
        if ov_ctl.cold(st, now, cfg):
            # a12-102 (stand -101 c3): the WAN came up less than wan_cold s ago - the first handshake may take longer than the 10-s wait:
            # the step never waits in the tick (asynchronous: the next probes judge it, up to wan_cold_wait s) and a silence is no verdict
            act = dict(act, cold=True)
            asynchronous = True
            fields = fields + [['cold', True]]
        if act.get('probe') is True:
            fields = fields + [['probe', True]]  # a12-111 F5: the bridge probe (ov_trans: no tried)
        if act['do'] == 'restart':
            ok = self.restart(model, tid, asynchronous)
            if ok == 'pending':
                st = ov_provctl.start_pending_tier(st, act, now, cfg)
            else:
                if ok is False and self.wan_up() is False:
                    ok = None  # the WAN died meanwhile: nobody is judged
                st = ov_provctl.after_tier(st, act, ok, now, cfg, model)
            self.say(code, fields + [['live', ok], ['all_dead', act.get('all_dead', False)], ['async', asynchronous]])
            return st
        m2 = ov_model.apply_server(model, tid, act['server'])
        res = self.converge(m2, self.want(m2), 'server',
                            async_devs=ov_model.others_async(m2, tid) + ([dev] if asynchronous else []),
                            hs=self.leave_hs() if act.get('leave') is True and not asynchronous else None)
        ok = bool(res and res['phase'] == 'COMMITTED')
        if ok:
            self.save_model(m2)
            self.wg_kick(m2, tid, act['server'])  # a12-100: a member that does not carry gets its new handshake kicked
        if ok and asynchronous:
            st = ov_provctl.start_pending_tier(st, act, now, cfg)
            self.say(code, fields + [['server', act['server']], ['all_dead', act.get('all_dead', False)],
                                     ['phase', res['phase']], ['async', True]])
            return st
        mine = [w for w in (res or {}).get('waited', []) if w[0] == dev]
        live = [w[2] for w in mine]
        good = ok and (not live or live[-1])
        judged = good
        if res is None:
            judged = None  # A81-07: no plan was built (the kernel was not read, a foreign route): the server was never asked - no verdict
        elif not good and self.wan_up() is False:
            judged = None  # owner decision 21.11 #11: never penalise a server while the WAN is down
        a2 = dict(act)
        if not good and res is not None:
            a2['failed_now'] = True  # a72d O6: judged or not, the next pick skips it (ov_ctl.after); A81-07: never an unasked one
        if good and mine and isinstance(mine[-1][1], (int, float)):  # a12-73: the seconds to the first handshake -> speed table
            a2['hs_s'] = mine[-1][1]
        if not good and mine:  # stage A: silent seconds of this attempt (T2) and the counter diagnosis (T3)
            a2['silent'] = mine[-1][1]
            a2['diag'] = mine[-1][3] if len(mine[-1]) > 3 else None
        st = ov_provctl.after_tier(st, a2, judged, now, cfg, model)
        self.say(code, fields + [['server', act['server']], ['all_dead', act.get('all_dead', False)],
                                 ['phase', res['phase'] if res else None]])
        blocked = act['server'] in st['blocked']  # stage A: «slow» / no penalty / cookie / suspect = no block
        if judged is False and blocked:
            self.say(C('OWN-SERVER-BLOCKED'), [['server', act['server']],
                                               ['seconds', round(ov_ctl.blocked_for(st, act['server'], now))],
                                               ['strike', (st['strikes'].get(act['server']) or [0])[0]]])
        self.proof_outcome(act['server'], judged if (judged is not False or blocked) else None,
                           act.get('all_dead') is True or st.get('dead_since') is not None)  # walkfix R3
        return st

    def wg_kick(self, model, tid, sid):
        """a12-100 (stand -99: the first handshake of a new server came ~195 s after the change of a member that did not carry): after a
        committed server change of a WireGuard tunnel that carries no channel, the background kick of the new peer's handshake
        (ov_plan.WG_KICK_SH: keepalive 0 -> k after 6 s, then every 20 s, until a handshake, at most 7 times). A carrier's change waited
        for its handshake already (the required wait). No account pace is involved (WireGuard has none). -> the argv run or None."""
        if any(c.get('active') == tid for c in model.get('channels') or []):
            return None
        t = next((x for x in model.get('tunnels') or [] if x.get('id') == tid), None)
        s = next((x for x in model.get('servers') or [] if x.get('id') == sid), None)
        if t is None or s is None:
            return None
        argv = ov_plan.wg_kick_argv(t.get('dev'), s.get('pub'), s.get('keepalive'))
        if argv is None:
            return None
        rc, _o, _e = self.ctx.run(argv)
        self.say(C('OWN-WG-KICK'), [['tunnel', tid], ['server', sid], ['dev', t['dev']], ['rc', rc]])
        return argv

    def restart(self, model, tid, asynchronous=False):
        """Ф2 (N8): restart of a stuck tunnel = its peer set again on the SAME interface (ov_plan.restart_steps), journaled
        like any plan (resume target = the unchanged desired state). -> True (handshake) | False | 'pending' (Ф3:
        asynchronous, the next probes judge it)."""
        d = self.want(model)
        t = next(x for x in model['tunnels'] if x['id'] == tid)
        peer = next((p for p in d['peers'] if p['dev'] == t['dev']), None)
        if peer is None:
            return False
        # a12-102 (stand -101 c3: `wg set ovw1 peer` rc=1 «No such device» after a rollback removed ovw1): the device gone from the kernel
        # = the full build of the desired state (ov_plan.restart_plan -> converge: link, key, peer, addresses, MTU, routes), never the
        # peer remove / set on a device that is not there
        plan = ov_plan.restart_plan(peer, self.settings['restart_wait'], d, self.kernel(model)['observed'])
        if ov_plan.check_secrets(plan, self.ctx.secrets) is not None:
            self.say(C('OWN-SECRET-IN-ARGV'))
            return False
        # a13-137 R18 (Codex 6.3 r18 MEDIUM-1, the normal path): the wanted peer differs from the APPLIED one (a new endpoint / key not
        # applied yet) - the restart's own steps would set the wanted peer under a journal of the applied state: a full plan instead
        ref = self.applied_ref()
        ap = next((p for p in ref.get('peers') or [] if isinstance(p, dict) and p.get('dev') == t['dev']), None) if isinstance(ref, dict) else None
        if plan.get('rebuild') or (ap is not None and ap != peer):
            if plan.get('rebuild'):
                self.say(C('OWN-TUNNEL-REBUILD'), [['tunnel', tid], ['dev', t['dev']]])
            res = self.converge(model, d, 'restart', async_devs=ov_model.others_async(model, tid) + ([t['dev']] if asynchronous else []))
            if not res or res['phase'] != 'COMMITTED':
                return False
            if asynchronous:
                return 'pending'
            w = [x for x in res['waited'] if x[0] == t['dev']]
            return bool(w and w[-1][2])
        plan, target = self.restart_journal(plan, d)
        res = ov_exec.apply(self.ctx, plan, target, self.applied_ref(), self.r('journal.json'), 'restart', True, sync=False,
                            wait_opts={'handshake': self.settings['restart_wait'],
                                       'async': [t['dev']] if asynchronous else []}, model=model)
        if res['phase'] != 'COMMITTED':
            return False
        if asynchronous:
            return 'pending'
        return bool(res['waited'] and res['waited'][-1][2])

    # Ф2 module DNS (K12) ---------------------------------------------------------------------------------------------
    def _pid_alive(self):
        try:
            with open(self.r('dnsmasq.pid')) as f:
                pid = f.read().strip()
        except OSError:
            return None
        if not pid.isdigit():
            return None
        try:
            with open('/proc/%s/cmdline' % pid, 'rb') as f:
                # rc5 (critic A2 LOW-2): the pid of a dead instance taken by a GL dnsmasq is never ours (never killed / HUP-ed)
                return pid if ov_dnswd.own_cmdline(f.read(), self.r('dnsmasq.conf')) else None
        except OSError:
            return None

    def _write_if_changed(self, path, text):
        try:
            with open(path) as f:
                if f.read() == text:
                    return False
        except OSError:
            pass
        tmp = path + '.pending'
        with open(tmp, 'w') as f:
            f.write(text)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
        return True

    def dns_ensure(self, model, lanes=None):
        """The instance runs when the setting says 'tunnel'; a switch never touches it. A changed server list = SIGHUP.
        Ф3: the lane domains go to the lane resolver (its own process, started here), still by the servers-file."""
        self._dnsov = self.ovpn_dns_devs()  # a12-72e Ф6: the OpenVPN pair devices this call wrote (cmd_tick compares)
        if self.settings['dns'] != 'tunnel':
            return self.dns_stop()
        lconf = self.lane_resolver_conf(model, lanes)
        self.lanedns_ensure(lconf)
        # Ф2 kernel-lab finding: dnsmasq reads its servers-file AFTER dropping root (also on SIGHUP); in the 0700 RAM
        # dir it got «Permission denied» and answered every query REFUSED. The server list (IPs + device names, no
        # secret) lives in its own 0755 directory NEXT TO the 0700 RAM dir (a subdirectory cannot be reached through
        # 0700); the conf and the pid file stay in the 0700 dir (read/written as root)
        ddir = self.ram.rstrip('/') + '-dns'
        os.makedirs(ddir, exist_ok=True)
        os.chmod(ddir, 0o755)
        srv = ov_dns.servers_text(model, self.settings['dns_servers'],
                                  [d for l in lconf['lanes'] for d in l['domains']], self.settings['lane_dns_port'],
                                  self._dnsov)  # a12-72e Ф6: + the device of every OpenVPN pair member
        up, srv = ov_dns.split_upstream(srv)  # a13-129: the upstream lines go into the configuration (read while root)
        changed = self._write_if_changed(os.path.join(ddir, 'servers'), srv)
        conf_changed = self._write_if_changed(self.r('dnsmasq.conf'),
                                              ov_dns.conf_text(self.settings['dns_port'], os.path.join(ddir, 'servers'),
                                                               self.net_plan()['carry'], up))  # a12-107: + the carried networks
        pid = self._pid_alive()
        if pid and conf_changed:
            # a13-129 (Nano a129b X1): a changed tunnel set is now a restart (the upstream lines live in the conf) - the new instance starts
            # only after the old one left its port: up to 3 s (15 x 0.2 s) for SIGTERM, then SIGKILL and up to 1 s more. Nano a129c X1/X2:
            # «still there» = _pid_alive (the pid AND our conf in its cmdline: a reused pid is never killed); still ours after the wait =
            # no second instance on a busy port (DNS-FAIL, the next tick tries again)
            if not self.dns_stop_wait(pid):
                # Nano a129full X1 + Codex a129 (same finding): the new conf is already on disk - without it gone the next tick would see
                # «unchanged» and never restart the old instance (it keeps the old upstream devices). Removed = the next tick tries again.
                try:
                    os.remove(self.r('dnsmasq.conf'))
                except OSError:
                    pass
                self.say(C('OWN-DNS-FAIL'), [['rc', 'busy'], ['err', 'the old instance did not exit']])
                return False
            pid = None
        if pid:
            if changed:
                self.ctx.run(['kill', '-HUP', pid])
                self.say(C('OWN-DNS-UP'), [['reload', True]])
            return True
        rc, _, err = self.ctx.run(['dnsmasq', '--conf-file=' + self.r('dnsmasq.conf'), '--pid-file=' + self.r('dnsmasq.pid')])
        if rc != 0:
            self.say(C('OWN-DNS-FAIL'), [['rc', rc], ['err', err.strip()[:80]]])
            return False
        self.say(C('OWN-DNS-UP'), [['port', self.settings['dns_port']], ['devs', ','.join(ov_dns.pair_devs(model, self._dnsov))]])
        return True

    def dns_stop_wait(self, pid):
        """a13-129 (Nano a129b X1, a129c X1/X2): SIGTERM to the module dnsmasq, then up to 3 s for it to go, SIGKILL, up to 1 s more.
        «Still there» = _pid_alive (the pid with OUR conf in its cmdline - a reused pid is never killed). -> True = gone"""
        self.ctx.run(['kill', pid])
        for i in range(20):
            if self._pid_alive() != pid:
                return True
            if i == 15:
                self.ctx.run(['kill', '-9', pid])
            self.ctx.sleep(0.2)
        return self._pid_alive() != pid

    def ovpn_dns_devs(self):
        """a12-72e Ф6 (Nano p3 D4): {OpenVPN member id: its current device} while its process holds a device - not only after a
        passing check (one failed probe of a live carrier must not drop it from the module DNS and HUP dnsmasq twice)."""
        return {tid: t.dev for tid, t in sorted(self._ov.items()) if t.dev is not None}

    def dns_stop(self):
        self.lanedns_stop()
        pid = self._pid_alive()
        if pid:
            self.ctx.run(['kill', pid])
        for name in ('dnsmasq.pid',):
            try:
                os.remove(self.r(name))
            except OSError:
                pass
        return True

    # Ф2 NordVPN address proof (K13) -----------------------------------------------------------------------------------
    # a12-111 mt6000fit (F1/F3, MT6000 01.12): the proof runs through ANY live VPN device of the module - the pair's carrier, also an
    # OpenVPN one (ovoN: on the MT6000 the pair was only OpenVPN, the old search among the WireGuard tunnels never found a carrier) - the
    # rule of the news / the product Telegram (news_carrier: mode on = a module tunnel that answered its probe within 90 s, mode off = a
    # GL VPN client that is up). No carrier = not one command runs (VPN-OWN-680): NEVER the plain internet. The name of the API by DNS
    # over HTTPS through that device, every curl bound to it (`if!<dev>`), the name pinned (--resolve). The country lists (ov_proof)
    # give the station of a pool server (F1) and the key + station of a keyless one (F3); proven servers join the lines (ov_proof.join,
    # VPN-OWN-679). The daemon starts `prove-bg` (its own short process, never inside the tick) at most every proof_every s (6 h) while
    # servers wait, 15 min after a failed run; the network part runs without the module lock, only the write of the copy takes it.
    PROOF_FILE = 'proof.json'

    def proof_state(self):
        x = ov_exec.read_json(self.r(self.PROOF_FILE))
        return x if isinstance(x, dict) else {}

    def proof_fetch(self, dev, items):
        """The network part (no model write) -> (why | None, [(item, verdict)]). why: 'dns' | 'net' | 'answer' (nothing judged).
        RESOLVE-RULES (coordinator 01.12 17:10): the list of the pool's CITY when the countries answer knows it, else of the country; a
        pool server whose name is not in the list and does not resolve (NXDOMAIN, asked through the tunnel) is RETIRED by NordVPN (de1273
        on the MT6000) - then the server the pool answers with now (by its station in the same list) takes its place (proof_gone)."""
        b = ov_proof.api_base(self.settings.get('proof_url'))
        if b is None:
            return 'answer', []
        ip = None
        if b['ip'] is None:
            ip = self.proof_doh(dev, b['host'])[0]
            if ip is None:
                return 'dns', []
        cache = ov_exec.read_json(self.r('proof-countries.json'))
        cmap = cache.get('map') if isinstance(cache, dict) and isinstance(cache.get('map'), dict) else None
        if not cmap:
            rc, out, _ = self.ctx.run(ov_proof.fetch_argv(dev, ov_proof.countries_url(b), b, ip), timeout=25,
                                      max_out=ov_proof.LIST_MAX_BYTES)
            cmap = ov_proof.parse_countries(out) if rc == 0 else None
            if not cmap:
                return ('net' if rc != 0 else 'answer'), []
            ov_exec.write_json(self.r('proof-countries.json'), {'map': cmap}, sync=False)
        verdicts, why = [], None
        areas = ov_proof.countries_of(items, cmap)
        for x in items:
            if ov_proof.area_of(x, cmap) not in areas:  # an unknown country / over the lists of one run: judged at a later run
                verdicts.append((x, {'ok': False, 'code': C('OWN-SERVER-UNSUITABLE'), 'station': None, 'pub': None, 'reason': 'country'}))
        for area in areas:
            mine = [x for x in items if ov_proof.area_of(x, cmap) == area]
            rc, out, _ = self.ctx.run(ov_proof.fetch_argv(dev, ov_proof.servers_url(b, cmap[area], '/' in area), b, ip), timeout=25,
                                      max_out=ov_proof.LIST_MAX_BYTES)
            if rc == 63 or len(out or '') > ov_proof.LIST_MAX_BYTES:
                recs, bad = None, {'code': C('OWN-API-TOO-BIG'), 'reason': 'bytes'}
            elif rc != 0:
                recs, bad = None, {'code': C('OWN-PROOF-UNAVAILABLE'), 'reason': 'net'}
            else:
                recs, bad = ov_proof.parse_list(out)
            for x in mine:
                if recs is None:
                    why = why or ('net' if bad['reason'] == 'net' else 'answer')
                    verdicts.append((x, {'ok': False, 'code': bad['code'], 'station': None, 'pub': None, 'reason': bad['reason']}))
                    continue
                v = ov_proof.judge(recs.get(x['name']), x['name'], x.get('pub') if x['k'] == 'pool' else None)
                if x['k'] == 'pool' and not v['ok'] and v['reason'] == 'no-name':
                    v = self.proof_gone(dev, x, recs, v)
                verdicts.append((x, v))
        return why, verdicts

    def proof_doh(self, dev, name):
        """The A record of a name by DNS over HTTPS THROUGH the device -> (IPv4 | None, NXDOMAIN True | False)."""
        argv = ov_news.doh_argv(dev, name)
        if not argv:
            return None, False
        rc, out, _ = self.ctx.run(argv, timeout=12, max_out=ov_news.MAX_BYTES)
        if rc != 0:
            return None, False
        return ov_news.doh_address(out), ov_proof.doh_nx(out)

    def proof_gone(self, dev, x, recs, v):
        """A pool server's name is not in its list: retired (the name does not resolve either) -> the server the pool answers with now
        (its station in the same list, its key) | VPN-OWN-681 retired; still resolving = only missing now (v, asked again later)."""
        if not self.proof_doh(dev, x['name'])[1]:
            return v
        ip = self.proof_doh(dev, x['host'])[0] if isinstance(x.get('host'), str) else None
        name2, rec2 = ov_proof.by_station(recs, ip) if ip else (None, None)
        if rec2 is not None:
            v2 = ov_proof.judge(rec2, name2, None)
            if v2['ok']:
                return dict(v2, retired=True, swap=name2)
        return {'ok': False, 'code': C('OWN-SERVER-RETIRED'), 'station': None, 'pub': None, 'reason': 'retired', 'retired': True}

    def proof_commit(self, verdicts, dev):
        """Under the lock: the verdicts into the copy as it is NOW (another process may have changed it), the proven servers into the
        lines, the codes said -> the last code."""
        model = self.model()
        if model is None:
            return self.say(C('OWN-UCI-UNREADABLE'))
        code = C('OWN-PLAN-NOOP')
        changed = False
        for x, v in verdicts:
            if x['k'] == 'pool':
                sid = x['sid']
                s = next((y for y in model['servers'] if y.get('id') == sid), None)
                if s is None or s.get('proof') is not None or s.get('pub') != x.get('pub') or s.get('proposed_host') != x['name']:
                    continue  # the copy changed meanwhile: judged again at the next run
                if v.get('retired'):  # RESOLVE-RULES rule 4: retired by NordVPN - never «dead for now», out of the walk, said
                    self.say(C('OWN-SERVER-RETIRED'), [['server', sid], ['name', x['name']], ['swap', v.get('swap')]])
                if v['ok'] and v.get('swap'):
                    model, changed = ov_proof.apply_swap(model, sid, v['station'], v['swap'], v['pub']), True
                elif v['ok']:
                    model, changed = ov_proof.apply(model, sid, v['station']), True
                elif v['code'] in (C('OWN-PROOF-MISMATCH'), C('OWN-SERVER-RETIRED')):
                    model, changed = ov_proof.refuse(model, sid, v['reason']), True
            else:
                sid = None
                if v['ok']:
                    model, sid = ov_proof.apply_key(model, x['iface'], x['name'], v['station'], v['pub'])
                    changed = True
                elif v['code'] == C('OWN-PROOF-MISMATCH'):
                    model, changed = ov_proof.refuse_key(model, x['iface'], x['name'], v['reason']), True
            if v['code'] == C('OWN-SERVER-RETIRED'):
                code = v['code']
                continue
            # a12-111 codes review: the key in the provider list differs from GL's = the provider changed the key of the server
            vcode = C('OWN-SERVER-KEY-CHANGED') if v['code'] == C('OWN-PROOF-MISMATCH') and v.get('reason') == 'key' else v['code']
            code = self.say(vcode, [['server', sid], ['name', v.get('swap') or x['name']], ['station', v['station']],
                                    ['reason', v['reason']], ['via', dev]])
        model, joined = ov_proof.join(model)
        for j in joined:
            changed = True
            code = self.say(C('OWN-PROOF-JOINED'), [['tunnel', j['tunnel']], ['new', j['new']], ['servers', len(j['ids'])],
                                                    ['ids', ','.join(j['ids'][:12])], ['other', j['other']]])
        if changed:
            o = model.get('own')
            if isinstance(o, dict):  # a12-81: a changed copy has a higher revision (the page's edit.base sees it)
                o['rev'] = ov_import.own_rev(model) + 1
            self.save_model(model)
        return code

    def proof_note(self, why, n, now):
        st = self.proof_state()
        st.pop('run', None)
        st.update(v=1, t=now, why=why or '', n=n)
        ov_exec.write_json(self.r(self.PROOF_FILE), st, sync=False)

    def cmd_prove(self, bg=False):
        """`prove` (the owner / the CLI, under the module lock) | `prove-bg` (the daemon's process: the lock only for the write)."""
        now = self.ctx.clock()
        model = self.model()
        if model is None:
            self.proof_note('model', 0, now)
            return self.say(C('OWN-UCI-UNREADABLE'))
        items = ov_nordkeys.wanted(ov_proof.wanted(model), self.settings.get('nord_keys'))  # a12-111 nordkeys: off = no keyless asks
        if not items:
            self.proof_note('none', 0, now)
            return self.say(C('OWN-PLAN-NOOP'), [['proof', 'none']])
        via, dev = self.news_carrier()
        if dev is None:
            again = bg and self.proof_state().get('why') == 'no-vpn'  # the runs of the daemon say it once per streak
            self.proof_note('no-vpn', len(items), now)
            if again:
                return C('OWN-PROOF-NO-VPN')
            return self.say(C('OWN-PROOF-NO-VPN'), [['mode', self.mode()], ['servers', len(items)]])
        try:
            why, verdicts = self.proof_fetch(dev, items)
        except Exception:  # noqa: BLE001 - Nano F3: any failure of the network part = a failed run (the Lua twin's pcall)
            why, verdicts = 'net', []
        if why is not None and not verdicts:
            self.proof_note(why, len(items), now)
            return self.say(C('OWN-PROOF-UNAVAILABLE'), [['reason', why], ['via', dev], ['servers', len(items)]])
        if bg and not self.lock(15):
            self.proof_note('busy', len(items), now)
            return self.say(C('OWN-GATE-BUSY'), [['lock', 'prove']])
        try:
            code = self.proof_commit(verdicts, dev)
        except Exception:
            self.proof_note('error', len(items), now)  # Nano F2: a failed write is a failed run (retried in 15 min), never a stuck claim
            raise
        finally:
            if bg:
                self.unlock()
        self.proof_note(why, len(items), now)
        return code

    def proof_spawn(self):
        argv = [sys.executable or 'python3', os.path.abspath(__file__), '--conf', self.conf, '--ram', self.ram, 'prove-bg']
        try:
            if self.root:
                ov_exec.write_json(os.path.join(self.root, 'prove-spawned.json'), argv, sync=False)
            else:
                subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 close_fds=True, start_new_session=True)
            return True
        except OSError:
            return False

    def autopool_spawn(self):
        """a12-111 nordpool: the daemon's auto-pool process (ov_autopool.tick); tests: <root>/autopool-spawned.json."""
        argv = [sys.executable or 'python3', os.path.abspath(__file__), '--conf', self.conf, '--ram', self.ram, 'autopool-bg']
        try:
            if self.root:
                ov_exec.write_json(os.path.join(self.root, 'autopool-spawned.json'), argv, sync=False)
            else:
                subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 close_fds=True, start_new_session=True)
            return True
        except OSError:
            return False

    def proof_tick(self):
        """The daemon (mode on): `prove-bg` when servers wait and the run is due (looked at most every 60 s); never raises."""
        try:
            now = self.ctx.clock()
            nxt = getattr(self, '_proof_next', None)
            if nxt is not None and now < nxt:
                return False
            self._proof_next = now + 60
            if self.mode() != 'on':  # a return to GL runs: no proof now
                return False
            model = self.model()
            if model is None or not ov_proof.wanted(model):
                return False
            st = self.proof_state()
            if not ov_proof.due(st, now, self.settings.get('proof_every')):
                return False
            ov_exec.write_json(self.r(self.PROOF_FILE), dict(st, run=now), sync=False)
            return self.proof_spawn()
        except Exception:  # noqa: BLE001 - the proof never breaks the daemon
            return False

    def proof_outcome(self, sid, judged, outage=False):
        """A proven address is kept after its first handshake and reverted when it gave none (copy + rollback). walkfix R3: reverted only
        after ov_proof.PROOF_FAILS failed uses outside a general outage (outage = every member of the pair dead: not counted)."""
        if judged is None:
            return
        model = self.model()
        s = next((x for x in (model or {}).get('servers', []) if x['id'] == sid), None)
        if not s or not isinstance(s.get('proof'), dict) or 'old_host' not in s['proof'] or s['proof'].get('ok'):
            return
        if judged:
            self.save_model(ov_proof.mark_ok(model, sid))
            return
        m2, how = ov_proof.failed(model, sid, outage)
        if how in ('counted', 'reverted'):
            self.save_model(m2)
        if how == 'reverted':
            self.say(C('OWN-PROOF-REVERTED'), [['server', sid], ['station', s['proof'].get('station')]])
    _hb_ready = False
    # a12-97 R2/R3 (analysis -96 №1-7: procd stops a daemon that died 6 times in a row within 60 s each - `respawn 60 2 5` - and a return
    # to GL that ended VPN-OWN-226 / 139 / 144 left it dead for good, the kill switch up and nobody steering the tunnels): every daemon
    # start appends its uptime to <ram>/daemon.starts (the last STARTS_KEEP; a stamp from the future = another boot, dropped). The watchdog
    # counts the stamps of the last CRASH_WINDOW s: CRASH_STARTS or more with no live daemon = a crash loop -> `restore watchdog-crashloop`
    # (VPN-OWN-354). When that return does not finish and the daemon is dead, the watchdog starts the service again (at most 3 per hour)
    # and leaves <ram>/rearm.json {n, why}; the new daemon says it once (VPN-OWN-355) and the notice reaches Telegram. Lua twin: the same.
    STARTS_FILE = 'daemon.starts'
    STARTS_KEEP = 8
    CRASH_WINDOW = 600
    CRASH_STARTS = 3

    def starts_read(self):
        try:
            with open(self.r(self.STARTS_FILE), 'rb') as f:
                text = f.read(400).decode('ascii', 'replace')
        except OSError:
            return []
        return [int(t) for t in re.findall(r'[0-9]+', text) if len(t) <= 10]

    def starts_recent(self, now):
        return sum(1 for t in self.starts_read() if t <= now and now - t <= self.CRASH_WINDOW)

    def daemon_note(self):
        now = int(self.ctx.clock())
        keep = [t for t in self.starts_read() if t <= now] + [now]
        with open(self.r(self.STARTS_FILE), 'w') as f:
            f.write(' '.join('%d' % t for t in keep[-self.STARTS_KEEP:]) + '\n')

    def rearm_said(self):
        path = self.r('rearm.json')
        if not os.path.exists(path):
            return None
        x = ov_exec.read_json(path)
        try:
            os.remove(path)
        except OSError:
            pass
        x = x if isinstance(x, dict) else {}
        n = x.get('n') if isinstance(x.get('n'), int) and not isinstance(x.get('n'), bool) and 1 <= x['n'] <= 9 else None
        why = x.get('why') if isinstance(x.get('why'), str) and re.fullmatch(r'[a-z0-9-]{1,40}', x['why']) else None
        return self.say(C('OWN-DAEMON-REARM'), [['n', n], ['why', why]])

    _nospace = False  # nanohigh H13: a «no space left» streak of the daemon's ticks is said once

    def tick_nospace(self):
        """nanohigh (Nano A-hunt H13): a tick whose state write met ENOSPC (a full tmpfs: <ram>/ctl.json, health.json; a full flash) ends
        that tick only - the kill switch and the carriers stay as the last plan left them, the next tick tries again; VPN-OWN-033
        action=tick error=ENOSPC once per streak (the say itself may fail on the full RAM: never raised). Before: the OSError ended the
        daemon, procd's respawn crashed again on the same write - a crash loop and a watchdog return to GL nobody asked for."""
        if self._nospace:
            return None
        self._nospace = True
        try:
            return self.say(C('OWN-STATE-UNKNOWN'), [['action', 'tick'], ['error', 'ENOSPC']])
        except OSError:
            return None

    def heartbeat(self, ready=False):
        """Codex 22.11 M5: `up` = /proc/uptime (the watchdog's clock, never the wall clock); ready = past the first boot
        pass (H4). nanohigh H13: a heartbeat that cannot be written (a full tmpfs) never ends the daemon - its age then tells the
        watchdog (OV_STALE), the designed verdict."""
        try:
            with open('/proc/uptime') as f:
                up = float(f.read().split()[0])
        except (OSError, ValueError, IndexError):
            up = 0
        self._hb_ready = ready is True  # F84-01: _beat keeps it
        try:
            ov_exec.write_json(self.r('heartbeat.json'), {'t': self.ctx.clock(), 'up': up, 'pid': os.getpid(),
                                                          'ready': ready is True}, sync=False)
        except OSError as e:
            if e.errno != errno.ENOSPC:
                raise

    _nrel_t = None  # a12-110: the last look at the held Telegram notices (notice_release)

    def cmd_daemon(self):
        self._daemon = True
        self._trans = ov_trans.new()  # a12-82: a new daemon = no open transition (one begun before is dropped, never mis-timed)
        # E82-14 (review -82): the daemon loads the OpenVPN executor at its start (one-shot commands stay lazy): a package upgrade that replaces
        # the files under a daemon left running (enabling / restoring) never mixes a new ov_ovrun / ov_ovpn into the old ov_main
        import ov_ovrun  # noqa: F401
        self.ctx.lines_max = 0  # Codex 22.11 M6: the daemon logs through the event logger only, nothing kept in memory
        self.heartbeat()  # first thing: the watchdog never sees a live daemon without a heartbeat (F1-X2)
        try:
            if self.mode() != 'off':  # a12-98 G-07: a daemon procd starts after the mode went off exits at once - no crash evidence
                self.daemon_note()  # a12-97 R2: every start is stamped (the watchdog's crash-loop evidence)
        except OSError:
            pass
        self.daemon_settle()  # a12-105 (Nano X2): an enable / a return running in another process - wait for it, never exit-and-respawn
        if not self.lock():
            return self.say(C('OWN-GATE-BUSY'), [['lock', 'boot']])
        other = self.other_daemon()
        if other:  # Nano 404c3e26 X3: never two daemons fighting over the routes and ctl.json
            self.unlock()
            return self.say(C('OWN-GATE-BUSY'), [['daemon', other]])
        ov_exec.write_json(self.r('daemon.pid'), os.getpid(), sync=False)
        self.rpc_sweep('start')  # security review 111 L-4: the request files a cut rpcd call left in RAM
        self._rpc_sweep_t = self.ctx.clock()
        self.glog_start('daemon')  # a12-111 glog: the daemon's start in the state journal
        self.bt_start()  # a12-108 tg: the boot timeline (before the boot's own steps; the last alive stamp of the previous boot)
        self.rearm_said()  # a12-97 R3: the watchdog started us again after a return that did not finish (VPN-OWN-355)
        if self.mode() == 'on':  # a12-96: the walk memory from flash before the boot starts any member (ov_persist)
            try:
                self.walk_restore()
            except (OSError, ValueError, TypeError) as e:
                self.say(C('OWN-PERSIST-DAMAGED'), [['why', type(e).__name__]])
        try:
            self.linger_boot()  # a12-103: our OpenVPN session interrupted by the boot (the power cut) - the one retry after an AUTH_FAILED
        except (OSError, ValueError, TypeError):
            pass
        self.product_apply(True)  # owner 23.11: the product's return policy / walk order
        try:
            self.gl_watch(True)  # owner 23.11: GL's own switching scripts must not compete (Nano a72e p2 X2: inside the try - the lock is always released)
            # Nano 5199b7f6 X1 / a12-82: dead leftovers go, live ones of a killed predecessor are kept for adoption - only while the mode is
            # 'on' (a12-82 integration with the return to GL / hold_gl: during or after a return nothing is adopted, everything is stopped)
            self.ovpn_sweep(adopt=self.mode() == 'on')
            m0 = self.model()  # Nano a73 p2 X6: the openvpn launch is probed here, before the first tick (never inside one)
            if isinstance(m0, dict) and ov_mode.ovpn_members(m0):
                self.ovpn_caps()
            code = self.cmd_boot()
            self.off_boot()  # a96 B95-02: a pending off of the owner is resolved at once (never left for a later automatic return)
        except OSError as e:  # a12-107: a flash write refused with EROFS past ov_exec - the read-only flash, never a daemon crash
            if not ov_exec.erofs(e):
                raise
            self.flash_ro_enter('boot')
            code = C('OWN-FLASH-RO')
        finally:
            self.unlock()
        if self.flash_ro() and self.mode() not in ('on', 'off') and not self.holding():
            code = self.flash_ro_idle()  # a12-107: a transition that cannot be finished - alive (never a procd crash loop) until GL's VPN answers
        if self.mode() != 'on' and not self.holding():  # (14): a held block keeps the daemon (it checks GL's VPN)
            self.ovpn_down()
            self.core_publish()  # a12-108 tg: the boot timeline of a boot that ended in GL mode stays readable for Telegram
            self.daemon_retire()  # a12-105 G-07: the mode is off - procd must not start us again (no false crash loop)
            return code
        # Codex 22.11 H6: during a return to GL (restoring) the daemon stays and keeps its carriers (no tick) until GL's
        # route is confirmed and the mode is off - or the return is rolled back to on
        while True:
            m = self.mode()
            if m not in ('on', 'restoring'):
                break
            if m == 'restoring' and self.flash_ro() and not self.holding():  # a12-107 (critic M-1): the RAM-only end of the return
                self.flash_ro_idle()
                continue
            if m != 'on' and self._ovadopt:  # a12-82 integration: a return to GL began before the first tick adopted them - stopped
                self.ovpn_orphans(self.ctx.clock())
            self.heartbeat(True)
            t0 = self.ctx.clock()
            last = getattr(self, '_rpc_sweep_t', 0)
            if t0 - last >= self.RPC_SWEEP_EVERY or t0 < last:  # security review 111 L-4: the stale rpcd request files, every minute
                self._rpc_sweep_t = t0
                self.rpc_sweep('tick')
            pt = {} if self.ptrace_on() else None  # a12-107 probe: the durations of this loop's parts (ms)
            if m == 'on':
                self.settings_reload()  # E82-03: a value saved on the page works in the running module (no mode re-enable)
                self.product_apply()
            if pt is not None:
                pt['set'] = self.ctx.clock()
            if m == 'restoring' and self.holding() and self.ctx.clock() - (self._hold_t or 0) >= self.HOLD_EVERY and self.lock(wait=5):
                try:  # (14): the confirmation of GL's VPN, under the lock (never at the same time as the watchdog's `recover`)
                    self.hold_check('daemon')
                finally:
                    self.unlock()
            pend = self.restore_pending() if m == 'on' else None
            if pend == 'pickup':  # a12-103: the owner's return whose worker never ran - the daemon runs it now
                self.daemon_pickup()
            elif m == 'on' and pend is None and self.lock(wait=5):  # an owner command holds the lock: skip this tick, never queue up
                try:
                    self.gl_watch()  # a12-72e: inside the lock - the healer never races an owner's return to GL
                    if pt is not None:
                        pt['glw'] = self.ctx.clock()
                    try:  # Nano indep p2 X1: the opt-in comparison never stops the daemon (a flash write error is said, not raised)
                        self.gl_sync()  # -73 indep: GL vs the module's copy (rarely; never waits on DNS)
                    except (OSError, ValueError) as e:
                        self.say(C('OWN-STATE-UNKNOWN'), [['action', 'gl_sync'], ['error', type(e).__name__]])
                    if pt is not None:
                        pt['sync'] = self.ctx.clock()
                    self.cmd_tick()
                    if pt is not None:
                        pt['tick'] = self.ctx.clock()
                    self.ovlive_write()  # a12-103: the flash mark of our running OpenVPN sessions
                    self._nospace = False  # nanohigh H13: a whole tick again - the next «no space» streak is said
                except ov_exec.ArgvRefused as e:
                    # a12-104: an argument refusal raised past ov_exec.Ctx.run (which itself returns 126 + VPN-OWN-383) ends this tick only:
                    # said, never a daemon crash (stand -102: crash loop -> the watchdog returned to GL). The kill switch and the routes
                    # stay as the last committed plan left them (nothing is removed on this path); the next tick decides again.
                    self.say(C('OWN-ARGV-REFUSED'), [['where', 'tick'], ['error', str(e)[:96]]])
                except OSError as e:  # a12-107: EROFS raised past ov_exec ends this tick only: the read-only flash (said once)
                    if ov_exec.erofs(e):
                        self.flash_ro_enter('tick')
                    elif e.errno == errno.ENOSPC:
                        self.tick_nospace()  # nanohigh (Nano A-hunt H13): a full tmpfs / flash ends this tick only (never a crash loop)
                    else:
                        raise
                finally:
                    self.unlock()
            self.netwd_tick()  # lesson 12: outside the lock - a held lock never blinds the watchdog
            self.usb_tick()  # a12-107 usb: outside the lock; never raises
            self.glog_tick()  # a12-111 glog: the flash writer of the state journal (started / watched; never raises)
            self.wear_tick()  # a12-111 wear: the flash wear counters, at most once per hour (never raises)
            if self.ctx.clock() - (self._nrel_t if self._nrel_t is not None else -1e9) >= 30:  # a12-110: the held Telegram notices
                self._nrel_t = self.ctx.clock()
                try:
                    self.notice_release()
                except (OSError, ValueError, KeyError, TypeError):
                    pass
            self.news_tick()  # a12-110 news: at most every 6 h a separate short process (never inside the tick); never raises
            self.proof_tick()  # a12-111 mt6000fit: the NordVPN proof of the waiting servers (a separate short process); never raises
            ov_autopool.tick(self)  # a12-111 nordpool: the provider auto-pool refresh (`autopool-bg`, a separate short process); never raises
            core = self.core_publish()  # a12-108: the ONE published state (page, Telegram, the stick read it)
            self.state_publish(sig=self.state_sig(core))  # a13-137: the ONE state of the page (ov_state; F15: every TICK_S or on a change)
            self.alive_stamp()  # a12-108 tg: the last sign of life on flash (the power-cut timeline of the next boot)
            self.heartbeat(True)
            if pt is not None:
                self.ptrace(ptrace_loop(t0, pt, self.ctx.clock()))
            rest = self.settings['tick'] - (self.ctx.clock() - t0)
            # Fable FR73 #1: always a gap OUTSIDE the lock (the lock polls every 0.2 s) for an owner command after a long tick
            self.ctx.sleep(max(rest, 0.5))
        self.core_publish()  # a12-111 stick week 2: the last snapshot - the loss recorder closes its episodes (the LAN went to GL)
        self.ovpn_down()  # Nano 5199b7f6 X1: the mode went off elsewhere (restore command): our children go with us
        try:  # a12-107 usb: the last batch into the RAM spool (the writer drains it; never the stick here, never a delay - critic H-1)
            self._usb_last = None
            self.usb_flush(self.ctx.clock(), True)
        except Exception:  # noqa: BLE001
            pass
        self.daemon_retire()  # a12-105 G-07: the return to GL completed - the service leaves procd with the daemon
        return C('OWN-OFF')

    # a12-105 G-07 (stand -103 02:49:17 and -104 04:49:53, `procd: Instance homensai-ov::instance1 s in a crash loop 6 crashes` right after a
    # return to GL with no error): the service registers the daemon with `respawn 60 2 5`, and procd restarts ANY exit. A daemon that ends
    # because the mode went off was therefore started again 5 times (each start found the mode off and exited at once: VPN-OWN-001 every
    # ~2.5 s), then procd logged a crash loop and stopped the instance - a false crash loop in the log (a12-98 only stopped stamping the
    # starts for the watchdog). Now the daemon that ends with the mode `off` removes the module service from procd itself (`ubus call
    # service delete`: the daemon and the watchdog instance - with the mode off start_service registers nothing either, so this is the
    # state a fresh start would leave). Under the module lock and only with the mode read `off` again under it: an enable holds the lock
    # until its own `init start`, so the removal never meets a service an enable has just started. procd ends this process with SIGTERM
    # while it removes the instance - the last step, everything else is done; a lock left by it has a dead holder (lock_break). VPN-OWN-385
    # says it. Tests (root set): the argv is recorded in <root>/daemon-retire.json, nothing runs. Lua twin: App:daemon_retire.
    SERVICE_NAME = 'homensai-ov'
    RETIRE_ARGV = ['ubus', 'call', 'service', 'delete', '{"name":"homensai-ov"}']

    # a12-105 (Nano review X2): the lock busy at the retire (an owner command, e.g. the enable pressed right after the return) must not end in
    # an exit with the service still in procd - a respawn every 2 s that exits again while the enable runs is the false crash loop again.
    # The retire waits for the lock while the mode stays `off` (heartbeat, at most SETTLE_MAX s); when the mode leaves `off` meanwhile (an
    # enable wrote `enabling`) it gives up: the daemon ends ONCE and the one respawn waits for that enable in daemon_settle.
    SETTLE_MAX = 900

    def daemon_retire(self):
        """-> the code said (VPN-OWN-385) or None (not the daemon, the mode is not off / left off while waiting, a held block)."""
        if not self._daemon or self.mode() != 'off':
            return None
        t0 = self.ctx.clock()
        while not self.lock(wait=5):
            if self.mode() != 'off' or self.ctx.clock() - t0 >= self.SETTLE_MAX:
                return None  # an enable began: the respawned daemon waits for it (daemon_settle) - one start, no loop
            self.heartbeat()
            self.ctx.sleep(1)
        try:
            if self.mode() != 'off' or ov_exec.ro_exists(self.p(self.HOLD_FILE)):
                return None
            try:
                self.off_finish_retire()  # a13-137: the off the page call finished before (the page only reads now)
            except Exception as e:  # noqa: BLE001 - the retire goes on (the marker stays: off_finish_rpc of ownvpn_status still closes it)
                self.usb_internal('off-retire', e)
            try:
                os.remove(self.r(self.STATE_FILE))  # a13-137 F6: the core state of the run that ends goes with it (the page builds «off»)
            except OSError:
                pass
            code = self.say(C('OWN-DAEMON-RETIRED'), [['service', self.SERVICE_NAME], ['why', 'mode-off']])
            if self.root:
                ov_exec.write_json(os.path.join(self.root, 'daemon-retire.json'), list(self.RETIRE_ARGV), sync=False)
            else:
                self.ctx.run(list(self.RETIRE_ARGV))
            return code
        finally:
            self.unlock()

    def lock_held(self):
        """The module lock is held by another live process (the pid in <ram>/lock/pid exists and is not this process)."""
        try:
            with open(os.path.join(self.r('lock'), 'pid')) as f:
                pid = f.read().strip()
        except OSError:
            return False
        return pid.isdigit() and pid != str(os.getpid()) and os.path.exists('/proc/' + pid)

    def daemon_settle(self):
        """a12-105 (Nano review X2): a daemon procd starts while another process runs a transition under the module lock (mode `enabling`:
        the owner's enable; `restoring`: a return to GL) waits for it instead of failing the lock and exiting - every exit is restarted by
        procd (`respawn 60 2 5`) and six short runs are a crash loop. Heartbeat (not ready) while it waits: the watchdog sees a live module;
        the enable's own `init start` finds the service registered and keeps this process, which then boots with the settled mode (on: the
        normal start, off: the retire). At most SETTLE_MAX s; an interrupted transition (no live lock holder) is not waited for (the boot
        recovers it). -> True when it waited."""
        t0, waited = self.ctx.clock(), False
        while self.mode() in ('enabling', 'restoring') and self.lock_held() and self.ctx.clock() - t0 < self.SETTLE_MAX:
            waited = True
            self.heartbeat()
            self.ctx.sleep(1)
        return waited

    def cmd_server(self, tid, sid=None):
        if self.mode() != 'on':  # Nano F2 r2-D3: no plan (fail-closed kill switch) while GL is in charge
            return self.say(C('OWN-OFF'), [['tunnel', tid]])
        model = self.model()
        # Review R3 A04: the owner RPC must respect the same live server blocks as the daemon.
        raw = ov_exec.read_json(self.r('ctl.json'))
        blocked = raw.get('blocked') if isinstance(raw, dict) else None
        now = self.ctx.clock()
        if sid is not None and ov_ctl.blocked_for(raw, sid, now) > 0:
            return self.say(C('OWN-SERVER-EXHAUSTED'), [['tunnel', tid], ['server', sid], ['why', 'blocked']])
        sel = ov_model.select_server(model, tid, {'now': now, 'target': sid, 'blocked': blocked})
        if sel['code'] != C('OWN-SERVER-CHANGE'):
            return self.say(sel['code'], [['tunnel', tid]])
        m2 = ov_model.apply_server(model, tid, sel['to'])
        cur = next((t.get('active') for t in model.get('tunnels', []) if t.get('id') == tid), None)
        self.tlog_begin('server:' + tid, 'server', {'f': tid, 'fs': cur, 't': tid, 'ts': sel['to']})  # a12-103 flash
        res = self.converge(m2, self.want(m2), 'server', async_devs=ov_model.others_async(m2, tid))
        if res and res['phase'] == 'COMMITTED':
            self.save_model(m2)
            self.wg_kick(m2, tid, sel['to'])  # a12-102: the owner's change of a member that does not carry gets its handshake kicked too
        dev = next(t['dev'] for t in m2['tunnels'] if t['id'] == tid)
        w = [x for x in ((res or {}).get('waited') or []) if x[0] == dev]
        code = self.say(res['code'] if res else C('OWN-STATE-UNKNOWN'),
                        [['tunnel', tid], ['to', sel['to']], ['identity_change', sel['identity_change']],
                         ['wait', w[-1][1] if w else None], ['live', w[-1][2] if w else None]])
        if res:  # a proven address is kept or reverted on its first use, also by an owner command
            self.proof_outcome(sel['to'], bool(res['phase'] == 'COMMITTED' and (not w or w[-1][2])))
        self.tlog_end('server:' + tid, code)  # a12-103 flash
        return code

    def server_now(self, tid, sid):
        """a12-113 (owner 02.12 21:30 «переключать сервера, выбрав сервер в канале»): the RPC «Перейти сейчас» on the page «Servers
        and lines». Only a WireGuard tunnel of the model and one of its own servers; an OpenVPN member answers VPN-OWN-328 (not
        supported yet), anything else VPN-OWN-UNKNOWN-ID. The change itself is cmd_server under the module lock (the same
        transaction, handshake proof and rollback as every server change). Lua twin: App:server_now."""
        self._sn = {'server': None, 'lan': 'NONE'}  # round 2 A02: the stages of this command (the server change, the move of the LAN)
        if not isinstance(tid, str) or not isinstance(sid, str) or not tid or not sid:
            return self.say(C('OWN-UNKNOWN-ID'), [['action', 'server_now']])
        if self.mode() != 'on':
            return self.say(C('OWN-OFF'), [['action', 'server_now'], ['tunnel', tid]])
        model = self.model() or {}
        t = next((x for x in model.get('tunnels') or [] if isinstance(x, dict) and x.get('id') == tid), None)
        e = next((x for x in model.get('openvpn') or [] if isinstance(x, dict) and x.get('id') == tid), None)
        host = None
        if t is not None:
            if sid not in (t.get('servers') or []):
                return self.say(C('OWN-UNKNOWN-ID'), [['action', 'server_now'], ['tunnel', tid], ['server', sid]])
        elif e is not None and self.OWNER_PICK_OVPN:  # owner 02.12 21:40: OpenVPN too - the daemon's executor takes THAT host (make-before-break, account gap)
            host = next((h for h in e.get('servers') or [] if isinstance(h, dict) and h.get('id') == sid), None)
            if host is None or not isinstance(host.get('host'), str):
                return self.say(C('OWN-UNKNOWN-ID'), [['action', 'server_now'], ['tunnel', tid], ['server', sid]])
        elif e is not None:  # a12-114 (incident 03.12 09:23: the LAN lost the internet after an owner OpenVPN host change): closed until fixed
            return self.say(C('OWN-NOT-SUPPORTED'), [['action', 'server_now'], ['tunnel', tid], ['why', 'ovpn-closed']])
        else:
            return self.say(C('OWN-UNKNOWN-ID'), [['action', 'server_now'], ['tunnel', tid]])
        if not self.lock(15):
            return self.say(C('OWN-GATE-BUSY'), [['lock', 'ownvpn']])
        try:
            # Re-read after acquiring the transaction lock: neither a stale ID nor an active blocked peer may be requested.
            self.owner_walk_end()  # a13-131 (Nano walk X1): every new owner command ends an older walk (it starts its own when needed)
            if self.mode() != 'on':
                return self.say(C('OWN-OFF'), [['action', 'server_now'], ['tunnel', tid]])
            model = self.model() or {}
            t = next((x for x in model.get('tunnels') or [] if isinstance(x, dict) and x.get('id') == tid), None)
            e = next((x for x in model.get('openvpn') or [] if isinstance(x, dict) and x.get('id') == tid), None)
            if t is not None:
                if sid not in (t.get('servers') or []):
                    return self.say(C('OWN-UNKNOWN-ID'), [['tunnel', tid], ['server', sid]])
                raw = ov_exec.read_json(self.r('ctl.json'))
                if ov_ctl.blocked_for(raw, sid, self.ctx.clock()) > 0:
                    code = C('OWN-SERVER-EXHAUSTED')  # a13-131: a paused server is skipped - the walk takes the next one
                else:
                    code = self.cmd_server(tid, sid) if t.get('active') != sid else C('OWN-SERVER-SAME')
                if code not in (C('OWN-JOURNAL-COMMITTED'), C('OWN-SERVER-SAME')):
                    # a13-131 (owner 07.12 «это моя команда … если сервер не ответил, берём второй, третий …»): the command is NOT dropped -
                    # the daemon walks the other servers of this tunnel (golden-rule order), the LAN stays on its carrier meanwhile and moves
                    # as soon as one answers; only when none answers nothing moves (VPN-OWN-710)
                    if self.owner_walk_start(model, tid, sid):
                        self._sn['server'] = 'REQUESTED'
                        self._sn['lan'] = 'REQUESTED'
                        return C('OWN-OWNER-WALK')
                    self._sn['server'] = 'REFUSED'
                    return code
                self._sn['server'] = 'NOOP' if code == C('OWN-SERVER-SAME') else 'COMMITTED'
            else:
                if e is None or not self.OWNER_PICK_OVPN:
                    return self.say(C('OWN-UNKNOWN-ID'), [['tunnel', tid], ['server', sid]])
                host = next((h for h in e.get('servers') or [] if isinstance(h, dict) and h.get('id') == sid), None)
                if host is None or not isinstance(host.get('host'), str) or not ov_ovprof.host_ok(e, host):
                    self._sn['server'] = 'REFUSED'
                    return self.say(C('OWN-SERVER-EXHAUSTED'), [['tunnel', tid], ['server', sid], ['why', 'ineligible']])
                # Independent review (round 4): a COLD channel - an OpenVPN member the daemon runs no executor for (the reserve that is not kept up) - has
                # nobody to take the request: owner_pick_take drops it («executor-not-ready») after it was answered «accepted». The daemon's view of its
                # executors is ovpn.json (one key per running member): no key = refuse HERE, explicitly, before anything is queued.
                ovj = ov_exec.read_json(self.r('ovpn.json'))
                if not isinstance(ovj, dict) or tid not in ovj:
                    self._sn['server'] = 'REFUSED'
                    self._sn['why'] = 'ovpn-not-running'
                    return self.say(C('OWN-NOT-SUPPORTED'), [['tunnel', tid], ['server', sid], ['why', 'ovpn-not-running']])
                # One pending owner request must not be overwritten by a second click.
                old = ov_exec.read_json(self.r(self.OWNER_PICK))
                now = self.ctx.clock()
                if isinstance(old, dict) and isinstance(old.get('t'), (int, float)) and 0 <= now - old['t'] <= self.OWNER_PICK_TTL:
                    self._sn['server'] = 'REFUSED'
                    return self.say(C('OWN-GATE-BUSY'), [['tunnel', tid], ['server', sid], ['why', 'owner-pick-pending']])
                ov_exec.write_json(self.r(self.OWNER_PICK), {'tunnel': tid, 'server': sid, 't': now,
                                                             'want': {'host': host.get('host'), 'port': host.get('port'),
                                                                      'proto': host.get('proto')}}, sync=False)
                self.say(C('OWN-SERVER-CHANGE'), [['tunnel', tid], ['server', sid], ['owner', True], ['phase', 'REQUESTED']])
                self._sn['server'] = 'REQUESTED'
                code = C('OWN-JOURNAL-COMMITTED')
            # «держит этот канал, второй становится резервный»: the pair channel of this member carries it and holds it
            model = self.model() or {}
            ch = next((c for c in ov_model.effective(model)['channels'] if c.get('role') == 'pair' and tid in (c.get('members') or [])), None)
            if ch is None:
                # a12-118 (owner 03.12 «нажал перейти на Proton - он становится основным»): the tunnel is the RESERVE provider's member of the pair
                # (not a member of the pair itself) -> the same «switch here» as the reserve's card (cmd_switch: VPN-OWN-560 why=owner)
                # Nano a118 X4: only a WireGuard reserve tunnel (its server change is committed above); an OpenVPN member of the reserve is
                # only REQUESTED (the daemon changes the host), so the pair is not moved onto it from here
                if t is not None and ov_prov.reserve_name(model) is not None:
                    fr = ov_prov.attach_reserve(model, self.settings.get('reserve_keep'), self.settings.get('reserve_plan'))
                    pc = next((c for c in fr['channels'] if c.get('role') == 'pair' and tid in ((c.get('reserve') or {}).get('members') or [])), None)
                    if pc is not None:
                        c2 = self.cmd_switch(pc['id'], tid)
                        self._sn['lan'] = self._lan_stage(c2)
                        return c2
                return code
            if ch.get('active') != tid:
                c2 = self.cmd_switch(ch['id'], tid)
                self._sn['lan'] = self._lan_stage(c2)
                if t is not None and self._sn['lan'] == 'REFUSED' and self.owner_walk_start(model, tid, sid):
                    # a13-131 (Codex walk P1-2): the server was set but the member does not carry - the walk takes the next server
                    self._sn['lan'] = 'REQUESTED'
                    return C('OWN-OWNER-WALK')
                if self._sn['lan'] == 'COMMITTED':
                    self.owner_walk_end()  # a13-131: the command is done - an older walk never moves the LAN back later
                return c2
            self.set_manual(model, ch['id'], tid)
            self._sn['lan'] = 'CARRIER'  # it carries the LAN already: the choice only holds the channel
            self.owner_walk_end()
            return code
        finally:
            self.unlock()

    @staticmethod
    def _lan_stage(code):
        """round 2 A02: the stage of the LAN move from the answer of cmd_switch (a13-137 F5: the owner walk = REQUESTED)."""
        if code == C('OWN-JOURNAL-COMMITTED'):
            return 'COMMITTED'
        return 'REQUESTED' if code in (C('OWN-PROVIDER-FAILOVER'), C('OWN-OWNER-WALK')) else 'REFUSED'

    def owner_fresh(self, model, tid):
        """a13-137 F5: the readiness map's FRESH «yes» of member `tid` as the daemon wrote it last (<ram>/ready.json, the daemon's clock =
        this process's ctx.clock), for its CURRENT server (a WireGuard tunnel: the entry's server = its active one). No map = no."""
        v = ov_exec.read_json(self.r('ready.json'))
        if not isinstance(v, dict) or not isinstance(v.get('items'), list):
            return False
        lim = v.get('fresh_s') if isinstance(v.get('fresh_s'), (int, float)) and not isinstance(v.get('fresh_s'), bool) else ov_online.SETTINGS['online_fresh']
        # a13-137 R11 (Codex 6.3 r11 HIGH): the owner's CURRENT freshness setting too - a map written under a longer limit (120 s, then
        # lowered to 30 s) never lends a 60 s old «yes»
        lim = min(lim, ov_online.cfg(self.settings)['online_fresh'], ov_online.FRESH_MAX)
        now = self.ctx.clock()
        t = next((x for x in (model or {}).get('tunnels') or [] if isinstance(x, dict) and x.get('id') == tid), None)
        if t is None:
            # a13-137 R2-2: an OpenVPN member's measurement identity is the host its process talks to (daemon memory, online_ovpn_idn):
            # this process cannot check it, so the move is always the daemon's (the wait form; ov_online.stamp compares the whole idn)
            return False
        s = next((x for x in (model or {}).get('servers') or [] if isinstance(x, dict) and x.get('id') == t.get('active')), None)
        if s is None:
            return False
        # a13-137 R3-2 (Codex 6.3 r3 №2): the WHOLE identity incl. the connection generation - the controller's restart clock is in
        # <ram>/ctl.json (ov_ctl state `restarts`, written in the tick of the restart): a «yes» of the connection before a restart never counts
        ctl = ov_exec.read_json(self.r('ctl.json'))
        want = self.judge_idn(t, s, ctl if isinstance(ctl, dict) else None)
        for x in v['items']:
            if isinstance(x, dict) and x.get('key') == tid and x.get('state') == 'yes' and isinstance(x.get('at'), (int, float)) \
                    and not isinstance(x.get('at'), bool) and 0 <= now - x['at'] <= lim:
                # a13-137 R2-2 (Codex 6.3 re-review №2): the «yes» counts only for the SAME measurement identity (peer key, server, host,
                # port) as the member's current server - an answer of the previous OpenVPN host never moves the LAN onto a new one
                return x.get('server') == t.get('active') and isinstance(x.get('idn'), str) and x['idn'] == want
        return False

    def owner_switch_request(self, model, cid, tid):
        """a13-137 F5: hand the owner's «switch here» to the daemon. A WireGuard member of the pair with other servers = the owner walk
        (a13-131: its servers in the golden-rule order until one gives a fresh «yes», nothing marked tried yet); anything else (an OpenVPN
        member, one server, a lane) = the walk's WAIT form: the daemon moves the LAN as soon as THIS member has a fresh «yes» (its device is
        checked by the map every online_reserve s), the command expires after OWNER_WALK_TTL s (VPN-OWN-710). The LAN stays meanwhile."""
        t = next((x for x in model.get('tunnels') or [] if isinstance(x, dict) and x.get('id') == tid), None)
        pair = next((c for c in ov_model.effective(model)['channels'] if c.get('role') == 'pair' and tid in (c.get('members') or [])), None)
        now = self.ctx.clock()
        if t is not None and pair is not None and pair['id'] == cid and pair.get('active') != tid and len(t.get('servers') or []) >= 2:
            ov_exec.write_json(self.r(self.OWNER_WALK), {'tunnel': tid, 'channel': cid, 'tried': [], 't': now}, sync=False)
        else:
            ov_exec.write_json(self.r(self.OWNER_WALK), {'tunnel': tid, 'channel': cid, 'tried': [], 't': now, 'wait': True}, sync=False)
        self.probe_note(C('OWN-OWNER-WALK'), [['tunnel', tid], ['channel', cid], ['phase', 'START'], ['why', 'no-fresh-yes']])

    OWNER_WALK = 'owner-walk.json'  # a13-131: the owner's «Переключиться сюда» walk (RAM): {tunnel, tried, t, cur, at}
    OWNER_WALK_TTL = 900  # s: the walk gives up after this (each step is one server change: ~10-15 s)

    def owner_walk_start(self, model, tid, sid):
        """a13-131: the owner's command onto WireGuard tunnel `tid` did not get server `sid` (no answer / paused / the LAN move refused):
        the walk over its other servers starts (the quiet ticks run it: owner_walk_step). Only a member of the pair that does NOT carry the LAN
        (Codex walk P0/P1-5: a server change of the carrier itself would break the working LAN; the reserve provider and the lanes have their
        own machinery). -> True | False (not walked: the old answer stands)"""
        t = next((x for x in model.get('tunnels') or [] if isinstance(x, dict) and x.get('id') == tid), None)
        pair = next((c for c in ov_model.effective(model)['channels'] if c.get('role') == 'pair' and tid in (c.get('members') or [])), None)
        if t is None or pair is None or pair.get('active') == tid or len(t.get('servers') or []) < 2:
            return False
        ov_exec.write_json(self.r(self.OWNER_WALK), {'tunnel': tid, 'channel': pair['id'], 'tried': [sid], 't': self.ctx.clock()}, sync=False)
        self.probe_note(C('OWN-OWNER-WALK'), [['tunnel', tid], ['failed', sid], ['phase', 'START']])
        return True

    def owner_walk_allowed(self, model, t, st, now):
        """a13-131 (Codex walk r2 P1 «a disabled server»): the servers of tunnel `t` a walk step may take - usable, switched on, an IPv4
        host, inside the tunnel's countries (the hold-filtered model), not paused: the model's own rule of every server change"""
        out = []
        for sid in t.get('servers') or []:
            sv = next((x for x in model.get('servers') or [] if isinstance(x, dict) and x.get('id') == sid), None)
            if sv is None or not sv.get('usable') or not ov_ovprof.on(sv) or ov_import.ipv4(sv.get('host')) is None:
                continue
            if t.get('countries') is not None and sv.get('country') not in t['countries']:
                continue
            if ov_ctl.blocked_for(st, sid, now) > 0:
                continue
            out.append(sid)
        return out

    def owner_walk_end(self):
        """a13-131: a newer owner command (or a done one) ends a running walk - it never moves the LAN back later (Codex walk P1-6)"""
        try:
            os.unlink(self.r(self.OWNER_WALK))
        except OSError:
            pass

    def owner_walk_step(self, full, model, st, probes, now, wan_down=False):
        """a13-131: one step of the owner walk on a quiet tick -> an ov_ctl-like action | None.
        A step = one server change of the (non-carrying) member. Success = its change is no longer pending, the member runs THAT server and
        answers with a FRESH ACTIVE probe (a ping or a fresh site answer; never a passive / cached one - Codex walk P1-3) -> the LAN move
        (a switch of the pair) and the walk waits for it: the pair carries the member -> VPN-OWN-709 and the owner's hold; the move refused
        -> the server counts as tried. A failed step -> the next server: of the hold-filtered model (Codex P1-4), not tried, not paused, the
        golden-rule order; the configured server of the member first when untried. None left / TTL -> VPN-OWN-710, nothing moves. No step
        while the WAN is down."""
        raw = ov_exec.read_json(self.r(self.OWNER_WALK))
        if not isinstance(raw, dict) or wan_down:
            return None
        tid, t0 = raw.get('tunnel'), raw.get('t')
        tried = [x for x in raw.get('tried') if isinstance(x, str)] if isinstance(raw.get('tried'), list) else []

        def end(code, why, extra=None):
            self.owner_walk_end()
            self.probe_note(code, [['tunnel', tid], ['tried', len(tried)], ['why', why]] + (extra or []))
            return None

        def put(**kw):
            d = {'tunnel': tid, 'channel': raw.get('channel'), 'tried': tried, 't': t0}
            d.update(kw)
            ov_exec.write_json(self.r(self.OWNER_WALK), d, sync=False)
        if not isinstance(tid, str) or not isinstance(t0, (int, float)) or not 0 <= now - t0 <= self.OWNER_WALK_TTL:
            return end(C('OWN-OWNER-WALK-EXHAUSTED'), 'timeout')
        if raw.get('wait') is True:
            # a13-137 F5: the WAIT form - no server walk, only the move as soon as the chosen member has a fresh «yes» (owner_switch_request)
            ch = next((c for c in full.get('channels') or [] if c.get('id') == raw.get('channel') and tid in (c.get('members') or [])), None)
            if ch is None:
                return end(C('OWN-OWNER-WALK-EXHAUSTED'), 'gone')
            if ch.get('active') == tid:
                self.owner_walk_end()
                self.set_manual(full, ch['id'], tid)
                self.probe_note(C('OWN-OWNER-WALK-DONE'), [['tunnel', tid], ['tried', 0], ['why', 'carrier']])
                return None
            if raw.get('moving') and 0 <= now - (raw.get('at') or 0) < 3:
                return None
            p = probes.get(tid) if isinstance(probes, dict) else None
            if isinstance(p, dict) and p.get('ok') is True and ov_ctl._fresh_answer(probes, tid) and tid not in (st.get('pending') or {}) \
                    and not ov_ctl.switch_held(st, tid, now, self.settings):  # a13-137 (Nano a137fix X1): no retry storm after a failed switch
                put(wait=True, moving=True, at=now)
                return {'do': 'switch', 'channel': ch['id'], 'tunnel': tid, 'from': ch.get('active'), 'owner': True,
                        'code': C('OWN-CHANNEL-SWITCH')}
            if raw.get('moving'):
                put(wait=True)  # the move was refused: wait for the next fresh «yes»
            return None
        t = next((x for x in full.get('tunnels') or [] if isinstance(x, dict) and x.get('id') == tid), None)
        pair = next((c for c in full.get('channels') or [] if c.get('role') == 'pair' and tid in (c.get('members') or [])), None)
        if t is None or pair is None:
            return end(C('OWN-OWNER-WALK-EXHAUSTED'), 'gone')
        if tid in (st.get('pending') or {}):
            return None  # a change in flight: its verdict first
        cur = raw.get('cur') if isinstance(raw.get('cur'), str) else None
        p = probes.get(tid) if isinstance(probes, dict) else None
        if pair.get('active') == tid and not (raw.get('moving') and t.get('active') == cur):
            # Codex walk r2/r3 P0: the member carries the LAN now (another way, or on another server) - never a server change of the
            # carrier, in any phase: the command is done
            self.owner_walk_end()
            self.set_manual(full, pair['id'], tid)
            self.probe_note(C('OWN-OWNER-WALK-DONE'), [['tunnel', tid], ['server', t.get('active')], ['tried', len(tried)], ['why', 'carrier']])
            return None
        mt = next((x for x in model.get('tunnels') or [] if isinstance(x, dict) and x.get('id') == tid), None) or t
        ok_srv = set(self.owner_walk_allowed(model, mt, st, now))
        if raw.get('moving') and cur is not None:
            if pair.get('active') == tid and t.get('active') == cur:
                self.owner_walk_end()
                self.set_manual(full, pair['id'], tid)  # the owner's choice holds the channel (as server_now)
                self.probe_note(C('OWN-OWNER-WALK-DONE'), [['tunnel', tid], ['server', cur], ['tried', len(tried) + 1]])
                return None
            if 0 <= now - (raw.get('at') or 0) < 3:
                return None
            tried.append(cur)  # the LAN move onto it was refused: the next server
            cur = None
        fresh = isinstance(p, dict) and p.get('ok') is True and ov_ctl._fresh_answer(probes, tid)  # a13-137 F4: the one criterion
        if cur is not None and isinstance(p, dict) and (p.get('wait_sites') or (p.get('ok') is True and not fresh)) \
                and t.get('active') == cur and 0 <= now - (raw.get('at') or 0) < 60:
            return None  # trio R11: an aging / renewing answer of the step's server is waited for (at most 60 s)  # Codex r9: its sites are being checked - no verdict on the server yet (bounded by the judge's WAIT_MAX)
        if cur is not None:
            if t.get('active') == cur and fresh and cur in ok_srv:  # Codex walk r2 P1-4: the server must still be allowed
                put(cur=cur, at=now, moving=True)
                return {'do': 'switch', 'channel': pair['id'], 'tunnel': tid, 'from': pair.get('active'), 'owner': True,
                        'code': C('OWN-CHANNEL-SWITCH')}
            if 0 <= now - (raw.get('at') or 0) < 3:
                return None  # the step was just launched
            tried.append(cur)
        allowed = [x for x in mt.get('servers') or [] if x not in tried and x in ok_srv]
        act = t.get('active')
        if cur is None and act in allowed and isinstance(p, dict) and (p.get('wait_sites') or (p.get('ok') is True and not fresh)):
            put(cur=act, at=now)  # Codex r10: its sites are being checked - it is the step now (never dropped as «no server»)
            return None
        if act in allowed and fresh:  # the member already answers on an allowed server: the LAN moves at once
            put(cur=act, at=now, moving=True)
            return {'do': 'switch', 'channel': pair['id'], 'tunnel': tid, 'from': pair.get('active'), 'owner': True,
                    'code': C('OWN-CHANNEL-SWITCH')}
        cands = [x for x in allowed if x != act]
        if self.settings.get('server_order', 'fastest') != 'list':
            cands = ov_ctl.rank_order(st, cands)
        if not cands:
            return end(C('OWN-OWNER-WALK-EXHAUSTED'), 'no-server')
        nxt = cands[0]
        put(cur=nxt, at=now)
        self.probe_note(C('OWN-OWNER-WALK'), [['tunnel', tid], ['server', nxt], ['tried', len(tried)], ['phase', 'NEXT']])
        return {'do': 'server', 'code': C('OWN-SERVER-CHANGE'), 'tunnel': tid, 'server': nxt, 'owner': True}

    OWNER_PICK_OVPN = True  # a12-115: open again - ovpn_dev_follow moves the carrier route to the new device; a12-114: the OpenVPN owner pick stays closed until the LAN path after a host change is proven (incident 03.12)
    OWNER_PICK = 'owner-pick.json'  # a12-113: the owner's OpenVPN host for the daemon's next tick (RAM)
    OWNER_PICK_TTL = 120

    def owner_pick_take(self, model, now):
        """a12-113: the owner's pick of an OpenVPN host (server_now), once, while fresh (OWNER_PICK_TTL s) -> an ov_ctl-like action | None."""
        raw = ov_exec.read_json(self.r(self.OWNER_PICK))
        if not isinstance(raw, dict):
            return None
        try:
            os.unlink(self.r(self.OWNER_PICK))
        except OSError:
            pass
        tid, want, t0 = raw.get('tunnel'), raw.get('want'), raw.get('t')
        if not isinstance(tid, str) or not isinstance(want, dict) or not isinstance(t0, (int, float)) or not 0 <= now - t0 <= self.OWNER_PICK_TTL:
            return None
        if not ov_mode.is_ovpn(model, tid) or tid not in self._ov:
            self.say(C('OWN-OVPN-NO-CANDIDATE'), [['tunnel', tid], ['server', raw.get('server')], ['why', 'owner-pick-executor-not-ready']])
            return None
        # Revalidate the queued target against the current (country/hold filtered) model at consumption.
        entry = next((e for e in model.get('openvpn') or [] if isinstance(e, dict) and e.get('id') == tid), None)
        host = next((h for h in (entry or {}).get('servers') or [] if isinstance(h, dict) and h.get('id') == raw.get('server')), None)
        if host is None or not ov_ovprof.host_ok(entry, host) or any(host.get(k) != want.get(k) for k in ('host', 'port', 'proto')):
            self.say(C('OWN-SERVER-EXHAUSTED'), [['tunnel', tid], ['server', raw.get('server')], ['why', 'stale-owner-pick']])
            return None
        return {'do': 'server', 'tunnel': tid, 'probe': want, 'server': None, 'code': C('OWN-SERVER-CHANGE'), 'owner': True, 'owner_pick_id': raw['server']}

    def cmd_restart(self, tid):
        """Owner action / lab: restart tunnel T (its peer set again on the same interface, no ifdown)."""
        if self.mode() != 'on':  # Nano F2 p3-D3: never a plan (with its fail-closed kill switch) while GL is in charge
            return self.say(C('OWN-OFF'), [['tunnel', tid]])
        model = self.model()
        if model is None or not any(t['id'] == tid for t in model.get('tunnels', [])):
            return self.say(C('OWN-UNKNOWN-ID'), [['tunnel', tid]])
        ok = self.restart(model, tid)
        return self.say(C('OWN-TUNNEL-RESTART'), [['tunnel', tid], ['live', ok]])

    def cmd_switch(self, cid, tid):
        if self.mode() != 'on':  # Nano F2 r2-D3
            return self.say(C('OWN-OFF'), [['channel', cid]])
        model = self.model()
        if model is not None and ov_prov.reserve_name(model) is not None:  # critic -111 H2 (S12): «switch here» on the reserve's card
            fr = ov_prov.attach_reserve(model, self.settings.get('reserve_keep'), self.settings.get('reserve_plan'))
            pc = next((c for c in fr['channels'] if c.get('id') == cid and c.get('role') == 'pair'), None)
            if pc is not None and tid in ((pc.get('reserve') or {}).get('members') or []):
                self.set_manual(fr, cid, tid)  # the tick moves the LAN when that member answers (VPN-OWN-560 why=owner), else 565 why=manual
                return self.say(C('OWN-PROVIDER-FAILOVER'), [['channel', cid], ['to', tid], ['owner', True], ['phase', 'REQUESTED']])
        m2, code = ov_model.switch_member(model, cid, tid)
        if code == C('OWN-CHANNEL-SWITCH') and not any(c['id'] == cid and tid in c['members'] for c in ov_model.effective(model)['channels']):
            code = C('OWN-NOT-MEMBER')  # a12-81: every server of that member is switched off
        if code != C('OWN-CHANNEL-SWITCH'):
            return self.say(code, [['channel', cid], ['to', tid]])
        # Nano a94ea634/66701483 X1: the same refusal as the tick (VPN-OWN-131). An owner command runs in its own process:
        # the last checks of the OpenVPN members come from the daemon's view (ovpn.json), so want() routes onto a live ovoN
        if not self._ovcheck:
            ov = ov_exec.read_json(self.r('ovpn.json'))
            self._ovcheck = {k: {'dev': v.get('dev'), 'verdict': v.get('verdict'), 'code': v.get('code')}
                             for k, v in (ov.items() if isinstance(ov, dict) else []) if isinstance(v, dict)}
        refused = ov_mode.switch_refused(model, tid, ov_mode.alive_devs(self._ovcheck))
        if refused:
            return self.say(refused, [['channel', cid], ['to', tid], ['owner', True]])
        if not self.owner_fresh(model, tid):
            # a13-137 F5 (review C5, owner 07.12 «Переключиться сюда» = a command): the LAN moves ONLY onto a fresh site «yes» through the
            # chosen member - without one the daemon takes the command (owner_switch_request: the walk over its servers / the wait for its
            # check), the LAN stays on its carrier meanwhile and moves as soon as the map says «yes»
            self.owner_switch_request(model, cid, tid)
            return self.say(C('OWN-OWNER-WALK'), [['channel', cid], ['to', tid], ['owner', True], ['phase', 'REQUESTED']])
        res = self.converge(m2, self.want(m2), 'switch', async_devs=ov_model.others_async(m2, tid))
        if res and res['phase'] == 'COMMITTED':
            self.save_model(m2)
            self.set_manual(m2, cid, tid)  # owner 23.11: the choice holds the channel, not a server
            self.owner_walk_end()  # a13-131 (Codex r9/r10): a done owner switch ends an older walk (a refused one keeps it)
        return self.say(res['code'] if res else C('OWN-STATE-UNKNOWN'), [['channel', cid], ['to', tid]])

    def cmd_resume(self):
        if self.mode() != 'on':  # Nano F2 r3-X2: never finish a fail-closed plan while GL is (still) in charge
            return self.say(C('OWN-OFF'), [['action', 'resume']])
        jr = ov_exec.read_json(self.r('journal.json'))
        if not isinstance(jr, dict) or not isinstance(jr.get('journal'), dict):
            return self.say(C('OWN-PLAN-NOOP'))
        act = ov_journal.on_boot(jr['journal'], self.ctx.boot_id())
        if act['action'] != 'resume':
            return self.say(act['code'], [['action', act['action']]])
        model = self.model()
        rolling = jr['journal']['phase'] == 'ROLLING-BACK'
        target = jr.get('prev') if rolling else jr.get('target')
        if target is None:
            target = ov_exec.closed(jr['target']) if jr.get('fail_closed') else \
                {'links': [], 'peers': [], 'routes': [], 'rules': [], 'owned': [], 'lanes': []}
        self.say(act['code'], [['direction', 'back' if rolling else 'forward'], ['done', jr['journal']['done']],
                               ['total', jr['journal']['total']]])
        if not rolling:
            # Nano F2 p2-X1 / r2-D4 / r3-X1: the kill came after the route replace but before its targeted conntrack
            # deletions: the live kernel already shows the new route, so the re-built plan has none - run them NOW, before
            # the new plan rewrites the journal (a second kill must not lose them); targeted and idempotent (rc 1 =
            # nothing). «Moved» is read from the LIVE kernel (the kill may come after the replace ran but before the
            # journal recorded it)
            done = jr['journal']['done']
            steps = (jr.get('plan') or {}).get('steps') or []
            k = self.kernel(jr['model'] if isinstance(jr.get('model'), dict) else model)
            live = (k['observed'] or {}).get('routes') or []
            moved = any(s.get('kind') == 'cmd' and (s.get('argv') or [''])[:4] == ['ip', 'route', 'replace', 'default']
                        and len(s['argv']) >= 8 and s['argv'][7].isdigit()  # stage A: `... table T proto 199`
                        and {'table': int(s['argv'][7]), 'dev': s['argv'][5]} in live for s in steps)
            for s in steps:
                if moved and s.get('kind') == 'cmd' and (s.get('argv') or [''])[0] == 'conntrack' and s['n'] > done:
                    self.ctx.run(s['argv'])
        # a13-137 R18 (Codex 6.3 r18 MEDIUM-2): a peer restart's resume never requires a handshake (the restart itself does not): a
        # timeout would roll back and remove the peer it re-added - the tunnel left without a peer; its devices wait asynchronously
        adevs = [l.get('dev') for l in (target.get('links') or []) if isinstance(l, dict)] \
            if jr['journal'].get('kind') == 'restart' and isinstance(target, dict) else None
        res = self.converge(jr.get('model') if (not rolling and isinstance(jr.get('model'), dict)) else model, target,
                            'resume', bool(jr.get('fail_closed')), adevs)
        if res and res['phase'] == 'COMMITTED' and not rolling and isinstance(jr.get('model'), dict):
            self.save_model(jr['model'])  # the kill came before the model write: the model follows the kernel
        return self.say(res['code'] if res else C('OWN-STATE-UNKNOWN'), [['phase', res['phase'] if res else None]])

    def restore(self, reason):
        """a12-103 flash: the return's record in the flash journal ends with the code the return gives (begun before mode 'restoring';
        a hold that follows is a record of its own)."""
        code = self._restore(reason)
        self.tlog_end('return-gl', code)
        return code

    def _restore(self, reason):
        if self.flash_ro():  # a12-107: a return must write GL's settings - never halfway; critic M-1: its RAM-only end when GL's VPN answers
            if self.mode() != 'on' or reason == 'owner':
                done = self.flash_ro_release(reason)
                if done:
                    return done
            return self.flash_ro_refused('return-gl', reason)
        if reason == 'watchdog-crashloop':  # a12-97 R2: the watchdog found the daemon in a crash loop (procd stopped its respawn)
            self.say(C('OWN-DAEMON-CRASHLOOP'), [['reason', reason], ['starts', self.starts_recent(int(self.ctx.clock()))]])
        self.warm_stop()  # the background check's interface never outlives the mode
        self.test_stop('off')  # a12-110: nor does the continuous test's
        ov_ovprobed.stop(self)  # a12-111 ovprobe: nor does the probe helper
        ov_lossd.stop(self)  # a12-112 loss: nor does a loss round (it ends before its next batch)
        if self.holding():  # (14): GL is back already, the block waits for GL's VPN - only the check (never the return again)
            self.tlog_begin('hold', 'hold', {'why': reason})  # a12-103 flash: a hold found after a boot is timed again (once per boot)
            return self.hold_check(reason)
        self.hold_stale()
        b = self.gl_backup_read(reason)
        if b is None:
            if reason != 'owner':  # A81-08: never blind without the owner
                return self._return_needs_owner(reason)
            b = ov_plan.gl_backup_emergency(os.path.exists(self.root + GL_INIT))
            self.say(C('OWN-GL-EMERGENCY'), [['reason', reason], ['mode', self.mode()],
                                             ['copies', ','.join(n for n in self.GL_COPIES if ov_exec.ro_exists(self.p(n))) or '-']])
        b = self._full(b)  # a12-84: the records of GL's VPN family on flash are given back with GL (_restore_done)
        model = self.model() or {'servers': [], 'channels': [], 'identities': [], 'tunnels': []}
        was = self.mode()
        if was == 'on' and not self._restore_budget(reason):
            return C('OWN-RESTORE-GIVEN-UP')
        interrupted = was != 'on'  # Opus 22.11 OP-H1: enabling / restoring / unknown found by a boot or the watchdog
        self.tlog_begin('return-gl', 'return-gl', {'why': reason})  # a12-103 flash: before the first step of the return
        self.set_mode('restoring')
        if ov_plan.gl_ovpn_returns(b):  # a12-73 stand: GL's OpenVPN login must not meet ours at the same host (AUTH_FAILED)
            # 25.11 04:30: also when the return runs in the RPC process (the daemon owns the processes); Nano a77 X1: before the
            # blind return too
            self.ovpn_down(force=True)
        # a12-98 G-01: a return found by the boot (S19, the daemon starts before netifd) waits for netifd first - GL's route policy reload,
        # `vpn-client start` and `ubus ... up` of its clients before netifd did nothing (rc 4 passed silently, S95vpn-client was already read)
        self.net_wait(reason)
        names = self.gl_facts(auto=True).get('names') or None
        k = self.kernel(model)
        if k['observed'] is None:  # kernel unreadable (F1-X4): GL first, then a blind removal of everything we own
            return self._restore_blind(b, model, reason, interrupted)
        pf = self.r('gl-path')  # F80-1: the answer of the step «GL's way for the LAN is built»
        try:
            os.remove(pf)
        except OSError:
            pass
        # (14) owner 26.11: with the setting hold_gl our kill switch stays after GL is back (only our tunnels go) until GL's VPN is
        # confirmed; without a model of ours there is no block to keep (the return as before)
        keep = self.hold_keep(b, reason)
        if was == 'enabling' and self.gl_untouched(b):
            # a12-106 (stand -105 E1): the power cut came before the hand-off took anything of GL - nothing to give back, GL's own boot
            # starts its VPN; our objects go (the kill-switch-only state with the hold), the guard stays until GL's VPN is confirmed
            self.say(C('OWN-ENABLE-CUT-UNTOUCHED'), [['reason', reason], ['hold', keep is not None],
                                                    ['clients', ','.join(b['up']) or '-']])
            plan = ov_plan.gl_untouched_steps(b, k['observed'], keep)
        else:
            plan = ov_plan.gl_restore_steps(b, k['observed'], interrupted, pf, keep, names)
        res = ov_exec.apply(self.ctx, plan, None, None, self.p('gl-journal.json'), 'gl-restore', sync=True)
        if res['phase'] != 'COMMITTED':
            return self._restore_failed(b, plan, res, reason, was)
        self._restore_done(b, res, reason)
        path = self._gl_path(plan, pf, res, reason)
        if keep is not None:
            return self._hold_begin(b, reason, path)
        self.dns_stop()  # GL's own dnsmasq serves the LAN again (our redirect went with our nft table / the iptables chains of ov_plan.IPT_REMOVE above)
        self.ovpn_down()  # stage Б: our OpenVPN processes go (GL's own client is back)
        self.set_mode('off')
        self.gl_backup_retire()  # Codex 22.11 H5: the return to GL is complete, the copy is spent
        self._return_end(reason)  # a12-98 G-04 / G-06
        if interrupted:
            self.lan_watch_start(b, 'interrupted')  # a12-103: an interrupted return (a boot) - GL's LAN clients watched for a while
        self.guard_lift('gl-restored')
        self._restore_tries_clear()
        for name in ('state.json', 'journal.json', 'heartbeat.json', 'watchdog.starts', 'egress.json', 'daemon.starts', 'rearm.json'):
            try:
                os.remove(self.r(name))
            except OSError:
                pass
        self.walk_clear()  # a12-95: the walk memory (controller + OpenVPN hosts) goes with the mode
        code = self.say(C('OWN-RESTORED'), [['reason', reason]] + path)
        self.gl_settle_start()  # a12-100: the kernel items of the check, once GL settled
        return code

    def gl_untouched(self, b):
        """a12-106: GL exactly as the copy recorded it (ov_plan.gl_untouched: the hand-off took nothing - no neutral mark, no family
        record, every flash item as in the copy)."""
        return ov_plan.gl_untouched(b, self.gl_facts(auto=True), self.gl_marks(), self.full_records())

    def gl_marks(self):
        """The neutral takeover marks present (ov_plan.GL_UNTOUCHED_MARKS)."""
        return [m for m in ov_plan.GL_UNTOUCHED_MARKS if ov_exec.ro_exists(os.path.join(self.conf, m)) or
                os.path.exists(self.root + '/etc/homensai-ov/' + m)]

    def gl_ro_taken(self, b):
        """a12-107 (critic 107 HIGH-1): the items of GL still taken by the module (ov_plan.gl_ro_taken; [] = GL is whole)."""
        return ov_plan.gl_ro_taken(b, self.gl_facts(auto=True), self.gl_marks(), self.full_records(), self.gl_vpn_present())

    def hold_keep(self, b, reason):
        """(14) the kill-switch-only state a return to GL keeps until GL's VPN is confirmed (setting hold_gl), or None (no hold: the
        setting off, no model of ours, or - a12-83 R82-03 - GL has no VPN it would bring up: VPN-OWN-261, never a block that waits for
        nothing). a12-83 R82-02: the kept state denies every network's DNS to the router (GL's dnsmasq would answer through the WAN)."""
        if self.settings['hold_gl'] is not True or self.model() is None:
            return None
        none = ov_plan.gl_hold_none(b, self.gl_facts(auto=True).get('names'))
        if none is not None:
            self.say(C('OWN-GL-HOLD-NONE'), [['reason', reason], ['why', none]])
            return None
        keep = ov_exec.closed(self.want(self.model()))
        keep['deny53'] = True
        return keep

    def _gl_path(self, plan, pf, res, reason):
        """F80-1: what the step «GL's way for the LAN is built» answered -> the fields of VPN-OWN-058 ([] = the plan had no such step). A
        carrier of the LAN still not up = VPN-OWN-162 names it (a 'partial' proof has said it already)."""
        if not any(pf in x for s in plan['steps'] for x in (s.get('argv') or [])):
            return []
        try:
            with open(pf, 'r', encoding='utf-8') as f:
                a = ov_plan.gl_path_read(f.read(400))
        except (OSError, ValueError):
            a = None
        if a is None:
            return [['lan_path', 'unknown']]
        if a['late'] and res.get('gl_route') == 'clients':
            self.say(C('OWN-GL-PARTIAL'), [['reason', reason], ['late', ','.join(a['late'])], ['up', None], ['seconds', a['seconds']]])
        return [['lan_path', 'ready' if a['ready'] else 'late'], ['lan_path_s', a['seconds']]] + \
            ([['lan_path_miss', a['miss']]] if a['miss'] else [])

    # owner 26.11 (14) «При возврате к GL держать нашу блокировку до подтверждённого VPN GL» (setting hold_gl, default on). After the GL
    # part of the return our tunnels are gone (GL owns them: never both), our kill switch stays (plan keep = ov_exec.closed). The state is
    # on flash: gl-hold.json {t, reason, devs} + mode 'restoring' - a power cut / service restart keeps the block (init: the guard of an
    # interrupted transition) and the check goes on (boot, daemon every HOLD_EVERY s, watchdog `recover`). Confirmed (ov_plan.gl_hold_cmd)
    # -> our block goes, the return completes (VPN-OWN-230); never confirmed -> the LAN stays without internet, the page shows the state
    # (VPN-OWN-229 / 232) and offers «Снять блокировку» (RPC hold_release: the owner's explicit removal, VPN-OWN-231).
    HOLD_FILE = 'gl-hold.json'
    HOLD_EVERY = 10

    def holding(self):
        """(14) the block is held: the hold record AND the mode 'restoring'. a12-82 integration (kernel bridge-ovpn-walk «our openvpn
        processes are gone {left:1}»): an enable over a hold (the CLI, before Nano n82mode X2) left the record beside mode 'on'; every
        later return was then only a confirmation check - no return, our OpenVPN process and tunnels stayed. A record beside any other
        mode is stale (hold_stale drops it)."""
        return ov_exec.ro_exists(self.p(self.HOLD_FILE)) and self.mode() == 'restoring'

    def hold_stale(self):
        """A hold record beside a mode that is not 'restoring' (see holding) goes - it never turns a return into a mere check."""
        if ov_exec.ro_exists(self.p(self.HOLD_FILE)) and not self.holding():
            ov_exec.remove_durable(self.p(self.HOLD_FILE))  # a12-103 flash
            for p in (self.r('gl-hold-last.json'), self.r(self.RAISE_FILE)):
                try:
                    os.remove(p)
                except OSError:
                    pass

    def _hold_begin(self, b, reason, path):
        # our OpenVPN processes are tunnels too: GL owns the tunnels now. a12-82 integration (kernel bridge-ovpn-walk «our openvpn
        # processes are gone {left:1}»): force - the return usually runs in the RPC process while the daemon owns the processes; without
        # hold_gl the daemon stops them when the mode goes off, but a hold keeps the mode 'restoring' (the daemon starts none, stops none)
        # and our process stayed beside GL's tunnels for the whole hold (and could meet GL's login at the same host)
        self.ovpn_down(force=True)
        # Nano n83core X1 (twin parity): every GL client that exists (gl_facts 'names', like the Lua twin's f.names) - the same set as the
        # keys of 'auto' (a client without its autostart value is kept there with None), read from the one field both twins share
        names = list(self.gl_facts(auto=True).get('names') or [])
        devs = ov_plan.gl_hold_devs(b, names)
        self.tlog_begin('hold', 'hold', {'why': reason})  # a12-103 flash: the held block is a transition of its own
        ov_exec.write_json(self.p(self.HOLD_FILE), {'t': int(self.ctx.wall()), 'reason': reason, 'devs': devs}, sync=True)
        self.say(C('OWN-GL-HOLD'), [['reason', reason], ['devs', ','.join(devs) or '-']] + path)
        return self.hold_check(reason)

    def hold_check(self, by):
        """(14): one confirmation check -> VPN-OWN-230 (confirmed: the return completed) or VPN-OWN-229 (the block stays)."""
        self._hold_t = self.ctx.clock()
        if not self.holding():  # a12-98 (stand -97 14:28: VPN-OWN-232 miss=none 0.03 s after 230): the daemon saw the hold, waited for the
            return C('OWN-PLAN-NOOP')  # lock, and the owner's process had ended it meanwhile - nothing to check, nothing to say
        h = ov_exec.read_json(self.p(self.HOLD_FILE))
        h = h if isinstance(h, dict) else {}
        if isinstance(h.get('devs'), list) and ov_plan.gl_hold_none({}, h['devs']) == 'none':
            # a12-83 R82-03: the record knows no GL client (GL had none at the return; a record of -82): nothing would ever confirm
            return self.hold_finish(by, why='none')
        argv = ov_plan.gl_hold_cmd(h.get('devs'), self.settings['probe_targets'])
        a = None
        if argv is not None:  # Nano n82mode X3: its own deadline (ov_plan.gl_hold_budget), never the generic command one
            rc, out, _ = self.ctx.run(argv, timeout=ov_plan.gl_hold_budget(h.get('devs'), self.settings['probe_targets']))
            a = ov_plan.gl_hold_read(out if rc == 0 else '')
        if a is not None and a['ready']:
            return self.hold_finish(by, a['ready'])
        miss = a['miss'] if a is not None else ('none' if argv is None else 'unread')
        last = ov_exec.read_json(self.r('gl-hold-last.json'))
        if not isinstance(last, dict) or last.get('miss') != miss:  # said when what is missing changes, not at every check
            try:
                ov_exec.write_json(self.r('gl-hold-last.json'), {'miss': miss, 't': int(self.ctx.wall())}, sync=False)
            except OSError:
                pass
            self.say(C('OWN-GL-HOLD-WAIT'), [['by', by], ['miss', miss or '-']])
        self.hold_raise(by, h, miss)
        return C('OWN-GL-HOLD')

    # a12-98 G-02 (owner 28.11 ~14:05: ONE rule everywhere - never a direct way out, no time limit that releases the block): while GL's VPN is
    # not confirmed the module raises it again itself every HOLD_RAISE_EVERY s (ov_plan.gl_raise_text: GL's vpn-client start + its clients),
    # only once netifd answers (after a boot: net_ready), and says it (VPN-OWN-370, Telegram at most once per hour like every notice); the
    # page keeps «Снять блокировку». The record is in RAM (<ram>/gl-hold-raise.json). a12-101 (stand -99: the raise every 120 s pushed a GL
    # client that was going table -> nat -> probe by itself back to «table», GL confirmed at 359 s instead of ~150 s): ov_plan.gl_raise_step
    # decides - never while a GL client makes progress, never before GL_RAISE_FIRST s of this boot's hold, a client that reached nat or later
    # gets GL_RAISE_LATE s before the first raise; a stuck / absent client is still raised (the block never waits for nothing).
    HOLD_RAISE_EVERY = ov_plan.GL_RAISE_EVERY
    RAISE_FILE = 'gl-hold-raise.json'

    def hold_raise(self, by, h, miss):
        devs = [d for d in (h.get('devs') if isinstance(h.get('devs'), list) else []) if isinstance(d, str) and
                (ov_import.GL_WG_CLIENT.match(d) or ov_import.GL_OVPN_CLIENT.match(d))]
        if not devs:
            return None
        path, now = self.r(self.RAISE_FILE), self.ctx.clock()
        st, due = ov_plan.gl_raise_step(ov_exec.read_json(path), devs, miss, now)
        due = due and self.net_ready()
        if due:
            st['n'], st['at'] = st['n'] + 1, now
        n = st['n']
        try:
            ov_exec.write_json(path, st, sync=False)
        except OSError:
            return None
        if not due:
            return None
        self._beat()
        rc, out, _ = self.ctx.run(['sh', '-s'], ov_plan.gl_raise_text(devs), timeout=ov_plan.GL_RAISE_TIMEOUT)
        self._beat()
        t = h.get('t')
        waited = int(self.ctx.wall() - t) if isinstance(t, (int, float)) and not isinstance(t, bool) and t > 0 else None
        return self.say(C('OWN-GL-HOLD-RAISE'), [['by', by], ['n', n], ['devs', ','.join(devs)], ['miss', miss or '-'],
                                                  ['waited_s', waited], ['rc', rc]])

    # a12-98 G-01: netifd (GL's network daemon) is ready = it answers its interface dump over ubus (JSON with the interface list). The daemon
    # of a boot starts at S19, before netifd (S20); a return run then reached nothing of GL. Only where netifd exists. -98 stand 17:40: the
    # first version also waited for the GL clients in the dump - they are down / not even created by netifd until the return's own steps
    # (autostart back, network reload) bring them, so every return waited the full NET_WAIT (LAN dark 55 s instead of 16 s): never them.
    NET_WAIT = 120

    def net_ready(self):
        if not os.path.exists(self.root + '/sbin/netifd'):
            return True
        rc, out, _ = self.ctx.run(['ubus', '-t', '2', 'call', 'network.interface', 'dump'], timeout=5)
        return rc == 0 and (bool(ov_plan.net_dump_names(out)) or '"interface"' in (out or ''))

    def net_wait(self, why):
        """Wait (<= NET_WAIT s, the heartbeat kept) until netifd is ready -> True; VPN-OWN-371 says a wait that was needed (ready true /
        false). Not ready in time: the return goes on (its own steps and the gl-route wait decide, our kill switch stays)."""
        if self.net_ready():
            return True
        t0, steps, ok = self.ctx.clock(), 0, False
        while steps < self.NET_WAIT * 2 and self.ctx.clock() - t0 < self.NET_WAIT:  # counted too: never only the clock
            self._beat()
            self.ctx.sleep(0.5)
            steps += 1
            if self.net_ready():
                ok = True
                break
        self.say(C('OWN-NET-WAIT'), [['why', why], ['ready', ok], ['waited_s', int(self.ctx.clock() - t0)]])
        return ok

    def hold_finish(self, by, dev=None, why=None):
        """(14): our block goes (confirmed through `dev`, or released by the owner: dev None; a12-83 R82-03 why: nothing to wait for,
        VPN-OWN-261) and the return to GL completes. a12-98 G-04: the check «GL before = after» runs again here (after GL had the whole hold
        to come up; deep = GL's VPN was confirmed: also its kernel rules and its client dnsmasq) - VPN-OWN-158 when='hold-end'."""
        self._remove_ours(self.model() or {'channels': [], 'tunnels': []})
        self.dns_stop()
        self._settle = None  # a12-100: the check of the return is superseded by this one
        b = self.gl_backup_read()  # a12-103: also the LAN clients of the watch after the hold (lan_watch_start)
        try:
            self.gl_check(b, by, 'hold-end', deep=bool(dev))
        except (OSError, ValueError, TypeError, KeyError) as e:  # the check is a report: it never keeps the block
            self.say(C('OWN-STATE-UNKNOWN'), [['action', 'gl_check'], ['error', type(e).__name__]])
        self.set_mode('off')
        self.gl_backup_retire()
        self._return_end(by)  # a12-98 G-04 / G-06
        self.lan_watch_start(b, 'hold-end')  # a12-103: before the raise record goes (its timers continue in the watch)
        ov_exec.remove_durable(self.p(self.HOLD_FILE))  # a12-103 flash: never back after a power cut
        for p in (self.r('gl-hold-last.json'), self.r(self.RAISE_FILE)):
            try:
                os.remove(p)
            except OSError:
                pass
        self.guard_lift('gl-restored')
        self._restore_tries_clear()
        for name in ('state.json', 'journal.json', 'heartbeat.json', 'watchdog.starts', 'egress.json', 'daemon.starts', 'rearm.json'):
            try:
                os.remove(self.r(name))
            except OSError:
                pass
        self.walk_clear()  # a12-95: the walk memory (controller + OpenVPN hosts) goes with the mode
        if dev:
            res = self.say(C('OWN-GL-HOLD-CONFIRMED'), [['by', by], ['dev', dev]])
        elif why:
            res = self.say(C('OWN-GL-HOLD-NONE'), [['by', by], ['why', why]])
        else:
            res = self.say(C('OWN-GL-HOLD-RELEASED'), [['by', by]])
        self.tlog_end('hold', res)  # a12-103 flash
        try:
            self.off_finish()  # a94 B2: the held block is confirmed / released - a pending background off completes now
        except Exception as e:  # noqa: BLE001 - a96 B95-04: like cmd_restore_bg (F94-07)
            self._off_failed(e)
        self.gl_settle_start()  # a12-100: the kernel items of the hold-end check, once GL settled
        return res

    # a12-103 (stand -101 23:05, glrestore97 --powercut hold: the power cut 8.6 s into the hold; the hold was confirmed through wgclient2 and
    # the mode went off at ~132 s, but GL's route policy takes the LAN through ovpnclient3 (@rule[4]) and that client answered only later -
    # the PC got its internet back at 361 s; nobody raised GL's VPN any more once the block was released): after the hold ends (confirmed /
    # released / nothing to wait for) and after an interrupted return finishes at the boot, a background `gl-lan-watch <id>` watches the GL
    # clients the LAN rules go through (ov_plan.gl_carriers of the copy) for at most the setting gl_lan_watch s (ov_stops, 300; 0 = off):
    # every HOLD_EVERY s one check per client (the hold's confirmation check, ov_plan.gl_hold_cmd); a client still not up gets the hold's
    # gentle raise (ov_plan.gl_raise_step: never while it makes progress - the -101 G-02 rule -, the hold's record continues; only a client
    # GL has not disabled: gl_raise_text enabled) under the module lock with the mode still off; VPN-OWN-377 for every raise and at the end
    # (end=up: all up, the watch ends early; end=left: the time is over). The kill switch and the block are never touched (the mode is
    # off, the guard is lifted). A new enable (the mode not off) or a newer watch ends it silently.
    LAN_WATCH_FILE = 'gl-lan-watch.json'

    def lan_watch_start(self, b, by):
        """The return is complete (mode off): the background watch of GL's LAN clients -> its id or None (nothing to watch / off)."""
        secs = self.settings.get('gl_lan_watch') or 0
        devs = ov_plan.gl_carriers(b) if isinstance(b, dict) else []
        if not devs or not secs > 0 or self.mode() != 'off':
            return None
        rst = ov_exec.read_json(self.r(self.RAISE_FILE))  # the hold's raise record (its timers continue); None after a plain return
        wid = '%d-%s' % (int(self.ctx.wall()), os.urandom(4).hex())
        now = self.ctx.clock()
        argv = [sys.executable or 'python3', os.path.abspath(__file__), '--conf', self.conf, '--ram', self.ram, 'gl-lan-watch', wid]
        try:
            ov_exec.write_json(self.r(self.LAN_WATCH_FILE), {'id': wid, 'devs': devs, 't0': now, 'until': now + secs, 'by': by,
                                                             'rec': rst if isinstance(rst, dict) else None}, sync=False)
            if self.root:
                ov_exec.write_json(os.path.join(self.root, 'spawned-lanwatch.json'), argv, sync=False)
            else:
                subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 close_fds=True, start_new_session=True)
        except OSError:
            return None
        return wid

    def lan_check(self, devs):
        """One confirmation check per GL client -> (the clients up, the miss of the others)."""
        up, miss = [], []
        for d in devs:
            argv = ov_plan.gl_hold_cmd([d], self.settings['probe_targets'])
            if argv is None:
                continue
            rc, out, _ = self.ctx.run(argv, timeout=ov_plan.gl_hold_budget([d], self.settings['probe_targets']))
            a = ov_plan.gl_hold_read(out if rc == 0 else '')
            if a is not None and a['ready'] == d:
                up.append(d)
            elif a is not None and a['miss']:
                miss.append(a['miss'])
        return up, ','.join(miss)

    def lan_watch_round(self, wid):
        """One round of the watch -> 'end' (finished / not ours any more) or 'wait'."""
        path = self.r(self.LAN_WATCH_FILE)
        st = ov_exec.read_json(path)
        if not isinstance(st, dict) or st.get('id') != wid or not isinstance(st.get('devs'), list):
            return 'end'  # a newer watch owns the file
        if self.mode() != 'off':  # enabled again: GL is switched off by design
            self._lan_watch_drop(wid)
            return 'end'
        now = self.ctx.clock()
        devs = [d for d in st['devs'] if isinstance(d, str)]
        up, miss = self.lan_check(devs)
        left = [d for d in devs if d not in up]
        waited = int(now - st['t0']) if isinstance(st.get('t0'), (int, float)) else None
        if not left or not now < (st.get('until') or 0):
            self._lan_watch_drop(wid)
            self.say(C('OWN-GL-LAN-RAISE'), [['by', st.get('by')], ['end', 'left' if left else 'up'], ['devs', ','.join(st['devs'])],
                                            ['n', (st.get('rec') or {}).get('n') or 0], ['waited_s', waited]]
                     + ([['left', ','.join(left)], ['miss', miss or '-']] if left else []))
            return 'end'
        rst, due = ov_plan.gl_raise_step(st.get('rec'), left, miss, now, ov_plan.GL_LAN_RAISE_FIRST, ov_plan.GL_LAN_RAISE_QUIET)
        rc = None
        if due and self.net_ready() and self.lock(wait=5):
            try:
                if self.mode() == 'off':
                    rst['n'], rst['at'] = rst['n'] + 1, now
                    rc, _o, _e = self.ctx.run(['sh', '-s'], ov_plan.gl_raise_text(left, enabled=True), timeout=ov_plan.GL_RAISE_TIMEOUT)
            finally:
                self.unlock()
        cur = ov_exec.read_json(path)
        if not isinstance(cur, dict) or cur.get('id') != wid:
            return 'end'
        ov_exec.write_json(path, dict(cur, devs=left, rec=rst), sync=False)
        if rc is not None:
            self.say(C('OWN-GL-LAN-RAISE'), [['by', st.get('by')], ['n', rst['n']], ['devs', ','.join(left)], ['miss', miss or '-'],
                                            ['waited_s', waited], ['rc', rc]])
        return 'wait'

    def _lan_watch_drop(self, wid):
        cur = ov_exec.read_json(self.r(self.LAN_WATCH_FILE))
        if isinstance(cur, dict) and cur.get('id') == wid:
            try:
                os.remove(self.r(self.LAN_WATCH_FILE))
            except OSError:
                pass

    def cmd_gl_lan_watch(self, wid=None):
        """a12-103: the background watch of GL's LAN clients after the return (see lan_watch_start); takes the lock only for a raise."""
        if not wid:
            return C('OWN-PLAN-NOOP')
        while self.lan_watch_round(wid) == 'wait':
            self.ctx.sleep(self.HOLD_EVERY)
        return C('OWN-PLAN-NOOP')

    def hold_view(self):
        """(14) status.hold: None, or {since (wall s), reason, devs, miss (the last check: what was missing)} while the block is held."""
        if not self.holding():  # a stale record (mode not 'restoring') is never shown as a held block
            return self.orphan_hold_view()
        h = ov_exec.read_json(self.p(self.HOLD_FILE))
        if not isinstance(h, dict):
            return {'since': None, 'reason': None, 'devs': [], 'miss': 'unread'}
        last = ov_exec.read_json(self.r('gl-hold-last.json'))
        return {'since': h.get('t'), 'reason': h.get('reason'), 'devs': [d for d in h.get('devs') or [] if isinstance(d, str)],
                'miss': last.get('miss') if isinstance(last, dict) else None}

    def cmd_hold_release(self):
        """(14) the page's «Снять блокировку»: the owner's explicit removal of the held block (GL as it is)."""
        if not self.holding():
            if self.orphan_hold_view() is not None:  # a12-98 G-03: the block the init holds for GL's VPN (VPN-OWN-262), released here too
                return self.orphan_release('owner')
            return self.say(C('OWN-PLAN-NOOP'), [['action', 'hold_release'], ['mode', self.mode()]])
        return self.hold_finish('owner')

    # a12-98 G-03 (owner 28.11 ~14:05: the same rule as the hold): the init's orphan path (the module program gone, homensai-ov.init) keeps its
    # independent block until GL's VPN answers - no time limit; its mark <conf>/orphan-hold (devs=, tg=) keeps the block over a reboot. A
    # module that is back (reinstalled) shows it as the held block (status.hold, orphan true) and «Снять блокировку» removes it: the mark
    # goes (the init's loop then ends) and the block is lifted at once (VPN-OWN-231 orphan=true). The enable of the mode ends it too (our
    # own kill switch stands then).
    ORPHAN_MARK = 'orphan-hold'

    def orphan_hold_view(self):
        # Nano ret98 X1: only with the mode off - the mark lives on through an enable until our kill switch is committed (set_mode('on'));
        # during 'enabling' (or our own hold) a release here would let the init lift its block before our own block stands
        if self.mode() != 'off':
            return None
        try:
            with open(ov_exec.ro_read_path(self.p(self.ORPHAN_MARK)), 'rb') as f:
                text = f.read(400).decode('ascii', 'replace')
        except OSError:
            return None
        m, t = re.search(r'^devs=([a-z0-9 ]*)$', text, re.M), re.search(r'^t=([0-9]{1,12})$', text, re.M)
        devs = [d for d in (m.group(1).split() if m else []) if ov_import.GL_WG_CLIENT.match(d) or ov_import.GL_OVPN_CLIENT.match(d)]
        return {'since': int(t.group(1)) if t else None, 'reason': 'orphan', 'devs': devs, 'miss': None, 'orphan': True}

    def orphan_release(self, by):
        ov_exec.remove_durable(self.p(self.ORPHAN_MARK))  # a12-103 flash: a released orphan block never comes back after a power cut
        self.guard_lift('orphan-' + by)
        return self.say(C('OWN-GL-HOLD-RELEASED'), [['by', by], ['orphan', True]])

    def _remove_ours(self, model):
        """Every object of ours, blind (any may be gone already: errors are ignored): the nft table, the nat chains, our rules,
        tables and links."""
        # a12-105 (Nano -104 HIGH): every rule with its full spec (ov_plan.rule_del) - a foreign rule at the same priority is never touched
        cmds = [['nft', 'delete', 'table', 'inet', ov_plan.NFT_TABLE], list(ov_plan.IPT_REMOVE),  # a72c B7: also the nat chains
                ov_plan.suppress_rule_del()]
        for c in model.get('channels', []):
            cmds += [ov_plan.channel_rule_del(c), ['ip', 'route', 'flush', 'table', str(c['table'])]]
        # a12-107: the rules of the carried networks (iif <device>): those of the applied state and of the current plan
        c = self.committed()
        extra = [r for r in (c.get('rules') if isinstance(c, dict) and isinstance(c.get('rules'), list) else [])
                 if isinstance(r, dict) and isinstance(r.get('iif'), str) and r['iif'] != ov_import.LAN and isinstance(r.get('prio'), int)]
        carry = self.net_plan()['carry']
        extra += [{'prio': ov_import.SUPPRESS_PRIO, 'iif': x, 'table': 'main', 'suppress': 0} for x in carry]
        extra += [{'prio': ch['prio'], 'table': ch['table'], 'iif': x} for ch in model.get('channels', []) if ch.get('role') == 'pair'
                  for x in carry]
        for r in extra:
            argv = ov_plan.rule_del(r)
            if argv not in cmds:
                cmds.append(argv)
        for t in model.get('tunnels', []):
            cmds.append(['ip', 'link', 'del', 'dev', t['dev']])
        for argv in cmds:
            self.ctx.run(argv)

    # Opus 22.11 OP-H1: bounded automatic returns. A return that rolls back to `on` (VPN-OWN-139) counts; RESTORE_TRIES in a
    # row pause the automatic returns for RESTORE_PAUSE s (uptime), VPN-OWN-144 once; the owner's button always tries.
    RESTORE_TRIES = 3
    RESTORE_PAUSE = 1800

    def _restore_budget(self, reason):
        if reason == 'owner':
            return True
        st = ov_exec.read_json(self.r('restore-tries.json'))
        if not isinstance(st, dict):
            return True
        until, now = st.get('until'), self.ctx.clock()
        if isinstance(until, (int, float)) and not isinstance(until, bool) and now < until:
            if not st.get('said'):
                st['said'] = True
                try:
                    ov_exec.write_json(self.r('restore-tries.json'), st, sync=False)
                except OSError:
                    pass
                self.say(C('OWN-RESTORE-GIVEN-UP'), [['reason', reason], ['tries', st.get('tries')], ['left_s', int(until - now)]])
            return False
        return True

    def _restore_count(self, reason):
        if reason == 'owner':
            return  # the owner's button never starts or extends a pause
        st = ov_exec.read_json(self.r('restore-tries.json'))
        st = st if isinstance(st, dict) else {}
        n = st.get('n') if isinstance(st.get('n'), int) and not isinstance(st.get('n'), bool) else 0
        n += 1
        new = {'n': n}
        if n >= self.RESTORE_TRIES:
            new = {'n': 0, 'until': self.ctx.clock() + self.RESTORE_PAUSE, 'said': False, 'tries': n}
        try:
            ov_exec.write_json(self.r('restore-tries.json'), new, sync=False)
        except OSError:
            pass

    def _restore_tries_clear(self):
        try:
            os.remove(self.r('restore-tries.json'))
        except OSError:
            pass

    def _restore_done(self, b, res, reason):
        """The return to GL passed the route wait. 'default' proof with clients that were up at the copy = VPN-OWN-145.
        a12-72e: then the check «GL before == after» (ov_plan.gl_diff, report only: VPN-OWN-158)."""
        if res.get('gl_route') == 'default' and b.get('up'):
            self.say(C('OWN-RESTORE-NO-GL-VPN'), [['reason', reason], ['clients', ','.join(b['up'])]])
        elif res.get('gl_route') == 'partial':  # a12-72e FIX: GL carries, some of its clients are late (GL's failover goes on)
            late = [i for i in (res.get('gl_late') or []) if isinstance(i, str)]
            self.say(C('OWN-GL-PARTIAL'), [['reason', reason], ['late', ','.join(late) or None],
                                           ['up', ','.join(i for i in b['up'] if i not in late) or None],
                                           ['seconds', res.get('gl_seconds')]])
        if self._fw == 'ipt':  # Nano a72c p2 X2: whatever the plan saw, no chain of the nat backend outlives the return to GL
            self.ctx.run(list(ov_plan.IPT_REMOVE))
        self.gl_full_give(reason)  # a12-84: GL's VPN family back exactly as recorded (after GL's own start)
        self.gl_check(b, reason, 'return')
        try:
            os.remove(self.r('gl-takeover.json'))
        except OSError:
            pass

    # a12-98 G-04: the snapshot «GL before» (ov_plan.GL_SNAP_READ) at the enable and the check against it at every end of a return
    BEFORE_FILE = 'gl-before.json'

    def gl_snap(self, up=False):
        """GL's kernel / RAM / process parts now (ov_plan.gl_snap_read) + its uci network VPN rules and client tables (+ the GL clients up
        now when up) or None (not GL's VPN machinery here / unread)."""
        if not self.gl_vpn_present():
            return None
        f = self.gl_facts(auto=True, up=up)
        rc, out, _ = self.ctx.run(['sh', '-s'], ov_plan.GL_SNAP_READ, timeout=ov_plan.GL_SNAP_TIMEOUT)
        snap = ov_plan.gl_snap_read(out, f.get('tables')) if rc == 0 else None
        if snap is None or not isinstance(f.get('netrules'), list):
            return None
        snap.update({'netrules': f['netrules'], 'tables': f.get('tables') or {}})
        if up:
            snap['up'] = list(f.get('up') or [])
        return snap

    def gl_before_write(self):
        """At the enable with a fresh copy (GL runs as GL, nothing changed yet): the snapshot on flash; none readable = no old one stays."""
        snap = self.gl_snap()
        try:
            if snap is None:
                os.remove(self.p(self.BEFORE_FILE))
            else:
                ov_exec.write_json(self.p(self.BEFORE_FILE), snap, sync=True)
        except OSError:
            pass

    def gl_check(self, b, reason, when, deep=False):
        """The check «GL before == after» (report only, VPN-OWN-158): the copy's items (ov_plan.gl_diff) + the snapshot items.
        a12-100 (stand -99: «VPN-OWN-158 items=iprules when=hold-end» right after 230 at the end of every return, while GL was still
        building its rules - 229 lan_path=late lan_path_miss=wgclient2:table,firewall; the stand's own check 60 s later found GL's ip
        rules complete): the uci / flash / RAM items are said at once; the kernel items (SETTLE_ITEMS: GL's fw3 rules in the kernel, the
        ip rules and the dnsmasq of its clients) GL builds by itself after its start - a difference there is only kept (self._settle) and
        compared again after GL settled (gl_settle_start -> cmd_gl_settle): VPN-OWN-158 only when it is still there. -> every item that
        differs now."""
        diff = ov_plan.gl_diff(b, self.gl_facts(auto=True)) if ov_plan.gl_backup_ok(b) else []
        before = ov_exec.read_json(self.p(self.BEFORE_FILE))
        late = []
        if isinstance(before, dict):
            for i in ov_plan.gl_snap_diff(before, self.gl_snap(up=deep), deep):
                if i in self.SETTLE_ITEMS:
                    late.append(i)
                elif i not in diff:
                    diff.append(i)
        if diff:
            self.say(C('OWN-GL-RESTORE-DIFF'), [['items', ','.join(diff)], ['reason', reason], ['when', when]])
        self._settle = {'items': late, 'reason': reason, 'when': when, 'deep': bool(deep), 'before': before} if late else None
        return diff + late

    # a12-100: the kernel items of the check are compared again in a process of their own (never under the module lock, never delaying
    # the end of the return): up to SETTLE_TRIES times every SETTLE_STEP s (~90 s); settled = nothing said, still different = VPN-OWN-158
    # (settled_s = how long it waited). A new enable (mode not off) or a newer check (another id in <ram>/gl-settle.json) ends it silently.
    SETTLE_FILE = 'gl-settle.json'
    SETTLE_ITEMS = ('fwkernel', 'iprules', 'dnsmasq')
    SETTLE_STEP = 15
    SETTLE_TRIES = 6

    def gl_settle_start(self):
        """The end of a completed return (mode off): the kernel items still different go to `gl-settle <id>` in the background."""
        st, self._settle = self._settle, None
        if not isinstance(st, dict) or not st.get('items') or self.mode() != 'off':
            return None
        sid = '%d-%s' % (int(self.ctx.wall()), os.urandom(4).hex())
        argv = [sys.executable or 'python3', os.path.abspath(__file__), '--conf', self.conf, '--ram', self.ram, 'gl-settle', sid]
        try:
            ov_exec.write_json(self.r(self.SETTLE_FILE), dict(st, id=sid), sync=False)
            if self.root:
                ov_exec.write_json(os.path.join(self.root, 'spawned-settle.json'), argv, sync=False)
            else:
                subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 close_fds=True, start_new_session=True)
        except OSError:  # no second look possible: what differs now is said now (the -98 behaviour)
            return self.say(C('OWN-GL-RESTORE-DIFF'), [['items', ','.join(st['items'])], ['reason', st.get('reason')],
                                                       ['when', st.get('when')], ['settle', 'failed']])
        return sid

    def cmd_gl_settle(self, sid=None):
        """a12-100: the second look at the kernel items of the check «GL before = after» (see gl_settle_start), without the lock."""
        path = self.r(self.SETTLE_FILE)
        st = ov_exec.read_json(path)
        if not sid or not isinstance(st, dict) or st.get('id') != sid or not isinstance(st.get('before'), dict):
            return C('OWN-PLAN-NOOP')
        items = [i for i in st.get('items') or [] if i in self.SETTLE_ITEMS]
        before, deep, t0 = st['before'], st.get('deep') is True, self.ctx.clock()
        for _ in range(self.SETTLE_TRIES):
            if not items:
                break
            self.ctx.sleep(self.SETTLE_STEP)
            cur = ov_exec.read_json(path)
            if not isinstance(cur, dict) or cur.get('id') != sid:
                return C('OWN-PLAN-NOOP')  # a newer check owns the file
            if self.mode() != 'off':  # enabled again: GL is switched off by design, nothing to compare
                items = []
                break
            snap = self.gl_snap(up=deep)
            if snap is not None:  # unread: the last answer stands
                items = [i for i in ov_plan.gl_snap_diff(before, snap, deep) if i in self.SETTLE_ITEMS]
        cur = ov_exec.read_json(path)
        if isinstance(cur, dict) and cur.get('id') == sid:
            try:
                os.remove(path)
            except OSError:
                pass
        if not items:
            return C('OWN-PLAN-NOOP')
        return self.say(C('OWN-GL-RESTORE-DIFF'), [['items', ','.join(items)], ['reason', st.get('reason')], ['when', st.get('when')],
                                                   ['settled_s', int(self.ctx.clock() - t0)]])

    # a12-98 G-06: the records of GL's VPN family that a finished return could not give back belong to that episode: never carried into the
    # next enable (it records the state before ITS takeover). Kept as evidence in <conf>/gl-neutral.stale/ (the last episode), VPN-OWN-372.
    STALE_DIR = 'gl-neutral.stale'

    def records_stale(self, when):
        left = self.full_records()
        if not left:
            return []
        tops = sorted(set(n.split('/')[0] for n in left))
        rc, out, _ = self.ctx.run(['sh', '-c', ov_plan.RECORDS_STALE_SH, 'sh', self.root + ov_plan.GL_FULL_DIR, self.p(self.STALE_DIR)] + tops)
        moved = ov_plan.records_moved(out if rc == 0 else '')
        self.say(C('OWN-GL-RECORDS-STALE'), [['when', when], ['records', ','.join(left)], ['moved', ','.join(moved) or '-']])
        return moved

    def _return_end(self, reason):
        """a12-98: the return is complete (mode off): the family records left go aside (G-06), the snapshot is spent (G-04)."""
        try:
            self.records_stale('return')
        except OSError:
            pass
        ov_exec.replace_durable(self.p(self.BEFORE_FILE), self.p('gl-before.prev.json'))  # a12-103 flash: durably

    def _restore_failed(self, b, plan, res, reason, was):
        """Codex 22.11 H6: the return to GL failed. Up to the GL route wait our objects and carriers are untouched (the
        teardown comes after it): from a running mode GL goes off again by its own settings and the mode is `on` again
        (VPN-OWN-139). Otherwise (failure in our teardown, or GL could not be switched off) the mode stays `restoring`:
        the daemon keeps its carriers, the watchdog / the next boot retries the return (the kill switch stays)."""
        wait_n = next((s['n'] for s in plan['steps'] if s.get('kind') == 'wait' and s.get('wait') == 'gl-route'), None)
        # a12-72e FIX: GL's failover hotplug comes back AFTER the wait (ov_plan.gl_restore_steps) - a failure up to the last GL step
        # is still «our objects untouched»: GL off again, the mode on
        gl_last = max([s['n'] for s in plan['steps'] if s.get('phase') == 'gl-restore'] or [0])
        wait_n = max(wait_n, gl_last) if wait_n is not None else None
        failed = res.get('failed')
        if was == 'on' and wait_n is not None and isinstance(failed, int) and failed <= wait_n:
            back = ov_exec.apply(self.ctx, ov_plan.gl_off_steps(b, True), None, None, self.p('gl-journal.json'), 'gl-off',
                                 sync=True)
            if back['phase'] == 'COMMITTED':
                if ov_plan.gl_full(b):
                    self.gl_full_take('rollback')  # a12-84: the family goes off again with the rest of GL's VPN
                self.set_mode('on')
                self._restore_count(reason)
                return self.say(C('OWN-RESTORE-ROLLED-BACK'), [['reason', reason], ['failed', failed],
                                                               ['code', res['code']]])
        return self.say(res['code'], [['reason', reason], ['mode', 'restoring']])

    def _restore_blind(self, b, model, reason, interrupted=False):
        plan = ov_plan.gl_restore_steps(b, {}, interrupted)  # the GL part only (the teardown of an empty observed state is empty)
        res = ov_exec.apply(self.ctx, plan, None, None, self.p('gl-journal.json'), 'gl-restore', sync=True)
        if res['phase'] != 'COMMITTED':
            return self.say(res['code'], [['reason', reason], ['blind', True]])
        self._restore_done(b, res, reason)
        self._remove_ours(model)  # (the kernel is unreadable: no block can be kept - the return as before)
        self.dns_stop()
        self.ovpn_down()  # stage Б: our OpenVPN processes go
        self.set_mode('off')
        self.gl_backup_retire()
        self._return_end(reason)  # a12-98 G-04 / G-06
        self.guard_lift('gl-restored')
        self._restore_tries_clear()
        for name in ('state.json', 'journal.json', 'heartbeat.json', 'watchdog.starts', 'egress.json', 'daemon.starts', 'rearm.json'):
            try:
                os.remove(self.r(name))
            except OSError:
                pass
        self.walk_clear()  # a12-95: the walk memory (controller + OpenVPN hosts) goes with the mode
        code = self.say(C('OWN-RESTORED'), [['reason', reason], ['blind', True]])
        self.gl_settle_start()  # a12-100
        return code

    # stage Б part 4: the owner's setting command (RPC `ownvpn`) ---------------------------------------------------------
    SERVICE_SRC = '/usr/lib/homensai-ov/service/homensai-ov.init'
    SERVICE_DST = '/etc/init.d/homensai-ov'

    def cmd_mode(self, sub=None, version=None):
        """`mode confirm <warning version>` / `mode off` -> settings.json (atomic, other keys kept).
        confirm: only with the CURRENT ov_mode.WARNING_VERSION (anything else -> VPN-OWN-130, nothing written); an
        unreadable settings file is never overwritten by confirm (VPN-OWN-103); then the boot service is installed
        (it starts nothing while mode.json is not 'on') with the watchdog cron line and the NTP hotplug (part 5). The mode
        itself is NOT enabled here: only the owner's separate «enable» button (RPC action 'enable' -> `start`).
        off: no confirmation; an unreadable file is kept as settings.json.bad; a running mode hands everything back to
        GL (restore 'setting-off'); the service is removed only when the mode is really off afterwards."""
        if sub == 'confirm':
            if not isinstance(version, str) or not version.isdigit() or int(version) != ov_mode.WARNING_VERSION:
                return self.say(C('OWN-CONSENT-MISSING'), [['given', version], ['warning_version', ov_mode.WARNING_VERSION]])
            refused = self.owner_write_refused('confirm')  # a12-107 (Nano integ107 X1)
            if refused:
                return refused
            raw = ov_exec.read_json(self.p('settings.json'))
            if self.settings_bad or (raw is not None and not isinstance(raw, dict)):
                return self.say(C('OWN-SETTINGS-UNREADABLE'), [['file', self.p('settings.json')], ['write', 'refused']])
            s = dict(raw or {})
            s.update({'full_control': True, 'full_control_consent': ov_mode.WARNING_VERSION})
            ov_exec.write_json(self.p('settings.json'), s, sync=True)
            self.settings.update({'full_control': True, 'full_control_consent': ov_mode.WARNING_VERSION})
            self._off_drop()  # a94 B2: a new confirmation of the owner ends a pending background off (the consent stays)
            return self.say(C('OWN-MODE-CONFIRMED'), [['warning_version', ov_mode.WARNING_VERSION],
                                                      ['service', self.service_set(True)]] + self.extras_set(True))
        if sub == 'off':
            self._consent_clear()
            self._off_drop()  # a94 B2: the consent is cleared now - nothing pending any more
            self.enable_cancel('off')  # a12-86: a pending enable of the owner's press ends with the setting
            if self.mode() != 'off':
                code = self.restore('setting-off')
                if code != C('OWN-RESTORED'):
                    return code  # GL is not back yet: the service stays (boot retries the return to GL)
            return self.say(C('OWN-MODE-OFF-SAVED'), [['service', self.service_set(False)]] + self.extras_set(False))
        return self.say(C('OWN-CONSENT-MISSING'), [['given', sub], ['usage', 'mode confirm <version> | mode off']])

    def _consent_clear(self):
        """The setting «Свой VPN» and the owner's consent go (settings.json, atomic; an unreadable file is kept as settings.json.bad)."""
        raw = ov_exec.read_json(self.p('settings.json'))
        if raw is not None and not isinstance(raw, dict):
            try:
                os.replace(self.p('settings.json'), self.p('settings.json.bad'))
            except OSError:
                pass
            raw = None
        s = dict(raw or {})
        s.update({'full_control': False, 'full_control_consent': 0})
        ov_exec.write_json(self.p('settings.json'), s, sync=True)
        self.settings.update({'full_control': False, 'full_control_consent': 0})

    # a94 B2 (UI review A-01 / B-02): the page's «off» with the mode not off returns control to GL IN THE BACKGROUND (like the restore
    # button: 2-4 minutes do not fit a LuCI call). The consent is cleared only AFTER the return succeeded (off_finish); until then the
    # marker <conf>/off-pending.json {t} says «the owner wants it off». The marker goes without clearing the consent when the owner
    # confirms again (cmd_mode confirm) or a new enable is reserved (enable_check).
    OFF_PENDING = 'off-pending.json'

    def off_pending(self):
        return ov_exec.ro_exists(self.p(self.OFF_PENDING))

    def _off_drop(self):
        ov_exec.remove_durable(self.p(self.OFF_PENDING))  # a12-103 flash: never back after a power cut
        try:  # a95 F94-01: the shown outcome of an earlier off goes too
            os.remove(self.r(self.OFF_RESULT))
        except OSError:
            pass

    # a95 F94-01 (Fable review -94): an off whose return did not end with the mode off (rolled back VPN-OWN-139, broke off, never started)
    # must not leave the marker: the window would say VPN-OWN-325 forever and any later successful return would silently clear the consent.
    # The outcome the window shows (code + cause) lives in RAM: <ram>/off-result.json {code, cause, why, mode, t}.
    OFF_RESULT = 'off-result.json'

    def _off_return_running(self):
        op = ov_exec.read_json(self.r('restore-op.json'))
        now = self.ctx.clock()
        return isinstance(op, dict) and isinstance(op.get('t'), (int, float)) and 0 <= now - op['t'] < self.OP_TTL

    def off_settle(self, cause=None, why=None):
        """a95 F94-01 (under the module lock): the marker of a pending off is resolved by the real state -> the code or None.
        mode off = the return succeeded (off_finish); a return still reserved / running or a held block (mode 'restoring') = wait;
        mode on with no return running = the return did not end in GL: the marker goes, the consent STAYS, VPN-OWN-329 names the cause
        (the given one or the last result <ram>/restore.json). Any other mode (unknown, enabling) keeps the marker."""
        if not self.off_pending():
            return None
        mode = self.mode()
        if mode == 'off':
            return self.off_finish()
        if mode != 'on' or self._off_return_running():
            return None
        if cause is None:
            rs = ov_exec.read_json(self.r('restore.json'))
            cause = rs.get('code') if isinstance(rs, dict) and isinstance(rs.get('code'), str) else None
        why = why or ('rolled-back' if cause == C('OWN-RESTORE-ROLLED-BACK') else 'lost')
        self._off_drop()
        code = self.say(C('OWN-OFF-NOT-DONE'), [['cause', cause or '-'], ['why', why], ['mode', mode]])
        ov_exec.write_json(self.r(self.OFF_RESULT), {'code': code, 'cause': cause, 'why': why, 'mode': mode, 't': int(self.ctx.wall())},
                           sync=False)
        return code

    def off_boot(self):
        """a96 B95-02 (Fable -95; the daemon start = the boot, under the module lock): the marker of a pending off left by a power cut /
        a service restart. Decision (docs/DECISIONS.md D-2026-11-27-2): the off is NOT resumed by itself - the return is never started
        unattended at boot (boot = first the VPN; a return with «держать блокировку» may leave the LAN without internet while nobody
        watches); the marker goes, the consent STAYS and VPN-OWN-329 why=boot is said at once (journal / Telegram): the owner repeats the
        off. A return the boot itself finished (mode off) completes the off as asked (off_finish); a held block keeps the marker."""
        try:
            return self.off_settle(None, 'boot')
        except Exception as e:  # noqa: BLE001 - a95 F94-07: never breaks the start
            self._off_failed(e)
            return None

    def off_result(self):
        """a95 F94-01: the outcome of the last off that did not finish (status.full_control.off_result) or None."""
        x = ov_exec.read_json(self.r(self.OFF_RESULT))
        return x if isinstance(x, dict) and isinstance(x.get('code'), str) else None

    def _off_failed(self, e):
        """a95 F94-07: finishing a pending off failed (settings.json / the service) - said once per distinct error, never raised into a
        status read; the next call retries."""
        err = ('%s: %s' % (type(e).__name__, e))[:120]
        last = ov_exec.read_json(self.r('off-fail.json'))
        if not (isinstance(last, dict) and last.get('err') == err):
            self.say(C('OWN-OFF-FINISH-FAILED'), [['err', err]])
            try:
                ov_exec.write_json(self.r('off-fail.json'), {'err': err, 't': int(self.ctx.wall())}, sync=False)
            except OSError:
                pass

    def off_background(self):
        """The page's off while the mode is not off (under the module lock) -> (code, spawn?): the marker, the pending enable ends,
        ONE background return is reserved (restore_check); the caller spawns it (spawn_restore)."""
        self._off_drop()  # a95 F94-01: the outcome of an earlier off is not this one's
        ov_exec.write_json(self.p(self.OFF_PENDING), {'t': int(self.ctx.wall())}, sync=True)
        self.enable_cancel('off')
        code, spawn = self.restore_check()
        self.say(C('OWN-OFF-PENDING'), [['restore', 'started' if spawn else 'busy']])
        return code, spawn

    def off_finish(self):
        """a94 B2: the marker exists and the mode is off (the return succeeded) -> the setting and the consent go (VPN-OWN-124 off
        saved) and the boot service is removed. In the daemon the service `stop` would kill the daemon itself: the marker stays with
        consent_cleared and the next non-daemon call (off_finish_rpc) removes the service. Under the module lock. -> the code or None."""
        if not self.off_pending() or self.mode() != 'off':
            return None
        st = ov_exec.read_json(self.p(self.OFF_PENDING))
        st = st if isinstance(st, dict) else {}
        if not st.get('consent_cleared'):
            self._consent_clear()
        if self._daemon:
            ov_exec.write_json(self.p(self.OFF_PENDING), dict(st, consent_cleared=True), sync=True)
            return self.say(C('OWN-MODE-OFF-SAVED'), [['service', 'pending']])
        fields = [['service', self.service_set(False)]] + self.extras_set(False)
        self._off_drop()
        return self.say(C('OWN-MODE-OFF-SAVED'), fields)

    def off_finish_retire(self):
        """a13-137: the retiring daemon (the mode is off, the lock held) finishes a pending off like a page call did: the consent, the
        extras, the boot service (disabled and removed WITHOUT `stop`: the retire takes the instance out of procd next). -> code | None."""
        if not self.off_pending() or self.mode() != 'off':
            return None
        st = ov_exec.read_json(self.p(self.OFF_PENDING))
        st = st if isinstance(st, dict) else {}
        if not st.get('consent_cleared'):
            self._consent_clear()
        fields = [['service', self.service_set(False, True)]] + self.extras_set(False)
        self._off_drop()
        return self.say(C('OWN-MODE-OFF-SAVED'), fields)

    def off_finish_rpc(self):
        """The start of the page's RPC methods (a non-daemon process): a finished return whose marker is still there (the
        daemon's hold ended, a boot return) is closed now; a95 F94-01: a return that ended with the mode on drops the marker (off_settle).
        The lock is taken without waiting - busy = the next call does it. a95 F94-07: a failure is said (VPN-OWN-330), never raised: the
        status is answered always."""
        if self._daemon or not self.off_pending() or self.mode() not in ('off', 'on'):
            return
        if not self.lock(0):
            return
        try:
            self.off_settle()
        except Exception as e:  # noqa: BLE001 - a95 F94-07
            self._off_failed(e)
        finally:
            self.unlock()

    # a12-81 (owner 25.11): the page «Servers and lines» (private/ownvpn/ui-servers-mockup/API-CONTRACT.ru.md) ------------------------
    def own_busy(self, model):
        """{OpenVPN tunnel id: [ids of the hosts its processes stand on / connect to]} from the daemon's view (ovpn.json)."""
        ov = ov_exec.read_json(self.r('ovpn.json'))
        out = {}
        for e in ov_import.ov_entries(ov_import.upgrade(model)):
            o = ov.get(e['id']) if isinstance(ov, dict) and isinstance(ov.get(e['id']), dict) else {}
            for k in ('now', 'next'):
                h = o.get(k)
                if isinstance(h, list) and len(h) == 3:
                    out.setdefault(e['id'], []).extend(s['id'] for s in ov_import.ov_hosts(e)
                                                       if [s.get('host'), s.get('port'), s.get('proto')] == h)
        return out

    def own_ctx(self, model):
        lanes = self.lanes_cfg(model)
        return {'mode': self.mode(), 'busy': self.own_busy(model), 'stable': sorted(n for n, x in lanes.items() if x['character'] == 'stable'),
                'foreign': {n: x['other_country'] for n, x in lanes.items()}}

    def servers_view(self):
        """The read answer (action 'servers_get'): no lock, nothing written, no secrets."""
        self.product_apply(True)
        model = self.model()
        if model is None:
            return {'done': False, 'code': C('OWN-EDIT-REFUSED'), 'why': 'no_copy', 'rev': 0, 'mode': self.mode()}
        ctl = ov_exec.read_json(self.r('ctl.json'))
        now = self.ctx.clock()
        cfg = self.ctl_cfg()
        st = ov_ctl.prune(ctl if isinstance(ctl, dict) else {}, now, cfg)
        if 'rank' not in st:
            rk = ov_exec.read_json(self.p('rank.json'))
            if isinstance(rk, dict):
                st['rank'] = rk
        sec = self.ctx.secrets if isinstance(self.ctx.secrets, dict) else {}
        login = sorted(k[5:] for k, v in sec.items() if k.startswith('ovpn:') and isinstance(v, dict) and v.get('user'))
        v = ov_servers.view(model, {'mode': self.mode(), 'now': now, 'ctl': st, 'cfg': cfg, 'ovpn': ov_exec.read_json(self.r('ovpn.json')),
                                    'lanes': self.lanes_cfg(model), 'ping': self.ping_read(now), 'login': login,
                                    'ovpn_cfg': self.settings['ovpn'],  # a12-111: the account's pace as the executor uses it
                                    # a12-111 item 31: the reserve provider block (the provider state as the daemon wrote it + its settings)
                                    'prov': ctl.get('prov') if isinstance(ctl, dict) else None, 'prov_cfg': self.settings,
                                    'ovpn_ca': {k[5:]: v.get('ca') for k, v in sec.items() if k.startswith('ovpn:') and isinstance(v, dict)},
                                    'ovpn_acct': self.ovpn_acct_ids(), 'ovpn_need': ov_exec.read_json(self.r('ovpn-need.json')),
                                    'loss': ov_lossd.read(self), 'loss_bad': self.settings['loss_bad'],
                                    'loss_stale': ov_loss.stale_s(ov_loss.every(self.settings.get('loss_every')))})  # a12-112 loss: the page's loss / rtt  # a12-111 onesession: «сессий OpenVPN: n из m» per account
        return dict(v, done=True, code=None)

    PING_EVERY = 5

    def ping_note(self, model, probes, st, now):
        """a12-81: the last REALLY measured ping of each WireGuard server: the liveness probe of this tick went through its tunnel and was
        answered (no extra packet, no login). A tunnel whose change is still being judged says nothing about its new server. OpenVPN has
        none (its executor answers yes / no only). RAM only (<ram>/ping.json {id: [ms, uptime s]}), written at most every PING_EVERY s."""
        if self._ping is None:
            self._ping, self._ping_t = self.ping_read(now), None
        for tid in probes:
            p = probes[tid]
            t = next((x for x in model.get('tunnels', []) if x['id'] == tid), None)
            if t is None or tid in st['pending'] or p.get('ok') is not True or p.get('passive') is True \
                    or not isinstance(p.get('rtt'), (int, float)) or isinstance(p.get('rtt'), bool):
                continue
            self._ping[t['active']] = [math.floor(p['rtt'] * 10 + 0.5) / 10.0, round(now, 1)]
        if self._ping and (self._ping_t is None or now - self._ping_t >= self.PING_EVERY or now < self._ping_t):
            ids = {s['id'] for s in model.get('servers', [])}
            self._ping = {k: v for k, v in self._ping.items() if k in ids}
            self._ping_t = now
            try:
                ov_exec.write_json(self.r('ping.json'), self._ping, sync=False)
            except OSError:
                pass

    _ping, _ping_t = None, None

    def ping_read(self, now):
        d = ov_exec.read_json(self.r('ping.json'))
        return {k: v for k, v in d.items() if isinstance(v, list) and len(v) == 2 and all(
            isinstance(x, (int, float)) and not isinstance(x, bool) for x in v) and 0 <= now - v[1]} if isinstance(d, dict) else {}

    def cmd_edit(self, req):
        """Action 'edit': one batch of the page -> the answer (ov_servers.edit; all or nothing; under the module lock; the tunnels are not
        touched - the daemon makes the normal change when a server under a tunnel goes away)."""
        base, rid, ops = req.get('base'), req.get('rid'), req.get('ops')

        def no(why, rev, errors=(), code='OWN-EDIT-REFUSED'):
            c = self.say(C(code), [['why', why], ['errors', len(errors)]])
            return {'done': False, 'code': c, 'why': why, 'rev': rev, 'errors': list(errors)}
        if not isinstance(rid, str) or not ov_servers.RID.match(rid) or not isinstance(ops, list) \
                or not 1 <= len(ops) <= ov_servers.OPS_MAX or not isinstance(base, int) or isinstance(base, bool):
            return no('form', ov_import.own_rev(self.model() or {}))
        refused = self.owner_write_refused('edit')  # a12-107 (Nano integ107 X1): nothing changed
        if refused:
            return {'done': False, 'code': refused, 'why': 'flash-ro', 'rev': ov_import.own_rev(self.model() or {}), 'errors': []}
        # the names are resolved BEFORE the lock: a dead DNS never holds the daemon's tick
        fn = ov_exec.resolver(self.ctx, S.val('gl_sync_resolve'))
        resolved = {n: fn(n) for n in ov_servers.names_of(ops)}
        stash = self.stash_read()
        for op in ops:  # the names of a parsed file were resolved at its preview
            f = op.get('from') if isinstance(op, dict) else None
            st = stash.get(f.get('token')) if isinstance(f, dict) and isinstance(f.get('token'), str) else None
            if isinstance(st, dict) and isinstance(st.get('names'), dict):
                resolved.update(st['names'])
        if not self.lock(15):
            return no('busy', ov_import.own_rev(self.model() or {}), code='OWN-GATE-BUSY')
        try:
            model = self.model()
            if model is None:
                return no('no_copy', 0)
            rev = ov_import.own_rev(model)
            last = ov_import.own_of(model).get('last')
            if isinstance(last, dict) and last.get('rid') == rid:  # the same «Save» again (a lost answer, the Python fallback): done already
                old = ov_exec.read_json(self.r('edit-last.json'))
                ans = old.get('answer') if isinstance(old, dict) and old.get('rid') == rid else None
                return ans if isinstance(ans, dict) else {'done': True, 'code': C('OWN-STORE-SAVED'), 'why': None, 'rev': rev,
                                                          'results': [], 'leaving': [], 'notes': []}
            if self.mode() not in ('off', 'on'):
                return no('mode', rev)
            if base != rev:
                return no('revision', rev)
            self.secrets_reload()
            ctx = dict(self.own_ctx(model), resolved={k: v for k, v in resolved.items() if v}, stash=stash)
            r = ov_servers.edit(model, self.ctx.secrets, ops, ctx)
            if not r['ok']:
                return no(r['why'], rev, r['errors'])
            m = r['model']
            m['own']['last'] = {'code': C('OWN-STORE-SAVED'), 't': int(time.time()), 'rid': rid}
            lists = {self.lane_own_path(st): text for st, text in sorted((r.get('lists') or {}).items())}  # a12-111: a created lane's sites
            try:
                self.store_write(m, r['secrets'], lists, 'edit', r.get('forget'))  # security review 111 L-6: + the removed keys
            except OSError:
                return no('write', rev)
            prev = self.edit_after(r)
            for x in r['results']:
                op = ops[x['i']].get('op')
                if op in ('add', 'remove', 'enable', 'order', 'mode', 'pin', 'lane', 'lane_remove', 'account_remove', 'lane_create', 'provider',
                          'provider_reserve', 'sessions'):  # a12-111: + provider (ovpn import); + provider_reserve (item 31: the reserve chosen / removed)
                    self.say(x['code'], [['op', op], ['id', x['id'] if x['id'] is not None else '-']]
                             + ([['on', ops[x['i']].get('on')]] if op in ('enable', 'lane', 'provider_reserve') else [])
                             + ([['prev', prev]] if op == 'account_remove' else []))
            for x in r['notes']:  # a12-111: a server that leaves its tunnel through a members change (never a key)
                if x.get('code') == C('OWN-EDIT-LEAVING'):
                    self.say(x['code'], [['op', 'members'], ['id', x['server']], ['tunnel', x['tunnel']]])
            self.say(C('OWN-STORE-SAVED'), [['how', 'edit'], ['ops', len(ops)], ['rev', ov_import.own_rev(m)], ['servers', len(m['servers'])],
                                            ['leaving', ','.join(r['leaving']) or '-']])
            ans = {'done': True, 'code': C('OWN-STORE-SAVED'), 'why': None, 'rev': ov_import.own_rev(m), 'results': r['results'],
                   'leaving': r['leaving'], 'notes': r['notes']}
            try:
                ov_exec.write_json(self.r('edit-last.json'), {'rid': rid, 'answer': ans}, sync=False)
            except OSError:
                pass
            self.stash_drop(ops)
            return ans
        finally:
            self.unlock()

    def edit_after(self, r):
        """a12-111 (after the copy of an edit is written): the keys of a removed account leave the previous copy secrets.prev.json too
        (store_write keeps the pair before the write for a torn-write recovery; a key the owner removed must not stay there - an atomic
        0600 write, nothing else of it changes); the site lists of the lanes the owner created and removed leave the flash. Best effort:
        the copy is written already: a failure is named in the VPN-OWN-660 line, never raised). -> the state of secrets.prev.json:
        'clean' (the keys taken out) | 'none' (it had none of them) | 'failed' (not written: the next copy write replaces it)"""
        forget, state = [k for k in r.get('forget') or [] if isinstance(k, str)], 'none'
        if forget and getattr(self, '_forget_state', None) is not None:  # security review 111 L-6: store_write took them out already
            state, forget = self._forget_state, []
        if forget:
            path = self.p('secrets.prev.json')
            old = ov_exec.read_json(path)
            if isinstance(old, dict) and any(k in old for k in forget):
                try:
                    ov_exec.write_json(path, {k: v for k, v in old.items() if k not in forget}, sync=True)
                    state = 'clean'
                except OSError:
                    state = 'failed'
        for st in r.get('lists_gone') or []:
            if isinstance(st, str) and ov_lanes.SETNAME.match(st):
                for path in (self.lane_own_path(st), self.lane_own_path(st) + '.prev'):
                    ov_exec.remove_durable(path)
        return state

    UPLOAD = '/tmp/homensai-ov-upload'  # the ONE file LuCI's cgi-upload may write for this page (the ACL names exactly it)
    STASH = re.compile(r'upload-([0-9a-f]{32})\.json\Z')
    STASH_KEEP = 4

    def stash_list(self):
        """[(token, time)] of the parsed uploads in RAM (0600 files with keys), the oldest first; an expired / foreign one is removed."""
        out, now = [], self.ctx.clock()
        try:
            names = sorted(os.listdir(self.ram))
        except OSError:
            return []
        for n in names:
            m = self.STASH.match(n)
            if m is None:
                continue
            d = ov_exec.read_json(self.r(n))
            t = d.get('t') if isinstance(d, dict) else None
            if not isinstance(t, (int, float)) or not 0 <= now - t < ov_servers.TOKEN_TTL:
                self.stash_del(m.group(1))
                continue
            out.append((m.group(1), t))
        return sorted(out, key=lambda x: x[1])

    def stash_del(self, token):
        if isinstance(token, str) and re.fullmatch(r'[0-9a-f]{32}', token):
            try:
                os.remove(self.r('upload-%s.json' % token))
            except OSError:
                pass

    def stash_read(self):
        out = {}
        for token, _t in self.stash_list():
            d = ov_exec.read_json(self.r('upload-%s.json' % token))
            if isinstance(d, dict):
                out[token] = {'items': d.get('items'), 'names': d.get('names')}
        return out

    def stash_drop(self, ops):
        for op in ops:
            f = op.get('from') if isinstance(op, dict) else None
            if isinstance(f, dict):
                self.stash_del(f.get('token'))

    def upload_take(self):
        """The uploaded file (cgi-upload) -> bytes | None; it is moved away and erased at once. Never a link, never a device.
        Review 26.11: the name in /tmp is never trusted. It is first moved into the module's own RAM directory (0700; a rename moves a link
        itself, never its target), then read only as a regular file of the RAM directory's owner (root on the router) with exactly one
        link, opened without following a link and checked to be the inode looked at (lstat == fstat); at most UPLOAD_MAX + 1 bytes;
        erased right after the read, whatever it was. A refused one reads as no file ('missing'). Lua twin: the same rules."""
        import stat as st_
        src, dst = self.root + self.UPLOAD, self.r('upload.in')
        data, fd = None, None
        try:
            if not st_.S_ISREG(os.lstat(src).st_mode):
                os.remove(src)  # a link (itself, never its target), a device, a pipe ...
                return None
            os.rename(src, dst)
            a = os.lstat(dst)
            if st_.S_ISREG(a.st_mode) and a.st_nlink == 1 and a.st_uid == os.stat(self.ram).st_uid:
                fd = os.open(dst, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0))
                b = os.fstat(fd)
                if st_.S_ISREG(b.st_mode) and (b.st_dev, b.st_ino, b.st_nlink, b.st_uid) == (a.st_dev, a.st_ino, 1, a.st_uid):
                    chunks, left = [], ov_servers.UPLOAD_MAX + 1
                    while left > 0:
                        c = os.read(fd, min(left, 65536))
                        if not c:
                            break
                        chunks.append(c)
                        left -= len(c)
                    data = b''.join(chunks)
        except OSError:
            data = None
        finally:
            if fd is not None:
                os.close(fd)
            try:
                os.remove(dst)
            except OSError:
                try:
                    os.rmdir(dst)  # a directory moved in by a race: never left in the way of the next upload
                except OSError:
                    pass
        return data

    def cmd_parse(self, req):
        """Action 'parse': a .conf / .ovpn (in the request or uploaded) or an uploaded .zip -> a preview without any secret; the parsed items
        (with the keys) stay in RAM 0600 for TOKEN_TTL s. Nothing is added (no lock, the copy is only read)."""
        def no(why):
            return {'done': False, 'code': self.say(C('OWN-UPLOAD-BAD'), [['why', why]]), 'why': why, 'items': []}
        name, text = req.get('name'), req.get('text')
        if not ov_upload.name_safe(name):
            return no('type')
        if isinstance(text, str) and text != '':
            try:
                data = text.encode('utf-8')
            except UnicodeEncodeError:
                return no('type')
            if len(data) > ov_servers.TEXT_MAX:
                return no('size')
        else:
            data = self.upload_take()
            if data is None:
                return no('missing')
            if len(data) > ov_servers.UPLOAD_MAX:
                return no('size')
        if len(data) == 0:
            return no('empty')
        model = self.model()
        if model is None:
            return no('no_copy')
        kind = ov_upload.kind(name, data)
        if kind is None:
            return no('type')
        if kind == 'zip':
            files, why = ov_upload.unzip(data)
            if files is None:
                return no(why)
        else:
            files = [[name, data if len(data) <= ov_upload.MAX_FILE else None]]
        if not files:
            return no('empty')
        fn = ov_exec.resolver(self.ctx, S.val('gl_sync_resolve'))
        stash, rows, names = ov_upload.items(files, model, self.ctx.secrets, fn)
        token = os.urandom(16).hex()
        for old, _t in self.stash_list()[:-(self.STASH_KEEP - 1)]:
            self.stash_del(old)
        ov_exec.write_json(self.r('upload-%s.json' % token), {'t': self.ctx.clock(), 'items': stash, 'names': names}, sync=False)
        code = self.say(C('OWN-UPLOAD-READY'), [['files', len(files)], ['servers', len(stash)], ['rows', len(rows)]])
        return {'done': True, 'code': code, 'why': None, 'token': token, 'expires': ov_servers.TOKEN_TTL, 'items': rows}

    # 23.11 (2): the page «Full VPN control» shows and SAVES (only that) the settings of the golden rule; the defaults stay in
    # SETTINGS, the controller reads a saved value when the module starts (the daemon reads settings.json once)
    PAGE_ONOFF = ('warm', 'server_first')
    PAGE_NUM = ('warm_every', 'warm_fresh', 'warm_best', 'first_total', 'fails_needed') + BRIDGE_KEYS + ANALOG_KEYS + TEST_KEYS + PROV_KEYS + LOSS_KEYS + ONLINE_KEYS  # a12-110; a12-111; a12-112 loss; a13-137 online
    # owner 23.11: these are the product's own Settings (Settings -> Detector); the page only SHOWS them. The one module-only value
    # with no product analog is warm_best (and the other protocol of a lane, dormant)
    # a12-82: the bridge's values and fails_needed (ov_stops, owner 02.12: 2) have no product analog either - the page «Настройки» saves them
    PAGE_SAVE = ('warm_best', 'fails_needed') + BRIDGE_KEYS + ('usb_logs', 'usb_state', 'usb_warn_new', 'news', 'news_channel', 'gl_ui', 'nord_keys', 'glog', 'glog_flash', 'glog_flash_mb', 'glog_usb_mb', 'glog_flash_hours', 'glog_flash_hours_nostick', 'glog_usb_days', 'flash_rated_cycles') + ANALOG_KEYS + TEST_KEYS + PROV_KEYS + LOSS_KEYS + ONLINE_KEYS  # a13-137: + ONLINE_KEYS; a12-112 loss: + LOSS_KEYS; a12-111 nordkeys: + nord_keys; a12-111: + glog / wear; a12-107 usb: 0 off / 1 auto / 2 stick only; a12-108 (e) 0 / 1; a12-110 usb_warn_new, news, news_channel + the analog keys

    def settings_raw_ovpn(self):
        """a12-82: the ovpn keys of settings.json as written (the validation of a page value needs no more)."""
        raw = ov_exec.read_json(self.p('settings.json'))
        return raw.get('ovpn') if isinstance(raw, dict) and isinstance(raw.get('ovpn'), dict) else {}

    def cmd_setting(self, action, version):
        """`set:<key>` (warm | server_first: 1 = on, 0 = off; warm_every | warm_fresh | warm_best | first_total: the number) or
        `lane:<set>` (the lane's other_protocol: 1 = on, 0 = off) with the value in `version` -> settings.json (atomic, the other
        keys kept, never over an unreadable file). A value out of range is refused (VPN-OWN-151), nothing is written."""
        kind, _, name = action.partition(':')
        val = int(version) if isinstance(version, str) and version.isdigit() else None
        fields = [['setting', action], ['value', val]]
        self._note = None  # a94 B6: the extra code of this save (VPN-OWN-326), the rpc answers it as 'note'
        if val is None:
            return self.say(C('OWN-SETTING-REFUSED'), fields)
        refused = self.owner_write_refused('setting')  # a12-107 (Nano integ107 X1): nothing saved
        if refused:
            return refused
        if kind == 'set' and name in self.PAGE_SAVE and _same_type(name, SETTINGS[name], val):
            new = val
        elif kind == 'set' and name == 'hold_gl' and val in (0, 1):  # owner 26.11 (14): hold the block until GL's VPN is confirmed
            new = bool(val)
        elif kind == 'set' and name in ov_ovpn.PAGE:  # a12-82: the account's OpenVPN login values (settings.ovpn, ov_ovpn.page_set)
            if ov_ovpn.page_set(self.settings_raw_ovpn(), name, val) is None:
                return self.say(C('OWN-SETTING-REFUSED'), fields)
            new = val
        elif kind == 'set' and name == 'bridge' and val in (0, 1):  # owner 25.11: the bridge (a12-98 AR-06: module-only, no UCI key touches it)
            new = 'on' if val else 'off'
        elif kind == 'set' and name == 'test' and val in (0, 1):  # a12-110 integ: the continuous test while every member is dead
            new = 'on' if val else 'off'
        elif kind == 'stop' and val in (0, 1) and name == 'master':  # a12-83 «Остановки»: every switchable rule at once (ov_stops.conf)
            new = 'on' if val else 'off'
        elif kind == 'stop' and val in (0, 1) and S.rule(name) is not None and S.rule(name)['switchable'] and not S.rule(name)['safety']:
            new = bool(val)  # a12-83: one switchable rule of ov_stops (a safety rule is never switched off)
        elif kind == 'net' and val in (0, 1, 2) and name != ov_import.LAN and name in [n['dev'] for n in self.net_plan()['nets']]:
            new = ov_model.NET_MODES[val]  # a12-107: a detected LAN-side network: 0 through VPN, 1 direct (the page's risk ack), 2 block
        elif kind == 'lane' and val in (0, 1) and TOKEN.match(name or '') and any(
                c.get('role') == 'lane' and (c.get('targets') or {}).get('set') == name
                for c in (self.model() or {}).get('channels', [])):
            new = bool(val)
        else:
            return self.say(C('OWN-SETTING-REFUSED'), fields)
        raw = ov_exec.read_json(self.p('settings.json'))
        if self.settings_bad or (raw is not None and not isinstance(raw, dict)):
            return self.say(C('OWN-SETTINGS-UNREADABLE'), [['file', self.p('settings.json')], ['write', 'refused']])
        s = dict(raw or {})
        if kind == 'set' and name in ov_ovpn.PAGE:
            s['ovpn'] = ov_ovpn.page_set(s.get('ovpn'), name, val)  # the file's own ovpn keys kept (never the defaults written in)
        elif kind == 'lane':
            lanes = dict(s.get('lanes') if isinstance(s.get('lanes'), dict) else {})
            lanes[name] = dict(lanes.get(name) if isinstance(lanes.get(name), dict) else {}, other_protocol=new)
            s['lanes'] = lanes
        elif kind == 'net':  # a12-107: settings net_mode {device: mode}; the device leaves the older list direct_ifaces
            s['net_mode'] = dict(s['net_mode'] if isinstance(s.get('net_mode'), dict) else {}, **{name: new})
            if isinstance(s.get('direct_ifaces'), list) and name in s['direct_ifaces']:
                s['direct_ifaces'] = [x for x in s['direct_ifaces'] if x != name]
        elif kind == 'stop':
            st = S.conf(s)
            if name == 'master':
                st['master'] = new
            else:
                st['rules'][name] = new
            s['stops'] = st
        else:
            s[name] = new
        ov_exec.write_json(self.p('settings.json'), s, sync=True)
        # E82-03: the running daemon re-reads the page's keys (settings_reload); a lane's other protocol waits for the next start
        # Nano n83edge X2: 'now' only for a key the daemon re-reads (RELOAD_KEYS; an OpenVPN login value lives in 'ovpn'; a stop in 'stops')
        live = kind in ('stop', 'net') or (kind == 'set' and (name in self.RELOAD_KEYS or name in ov_ovpn.PAGE))  # a12-107: + net
        if live:
            ov_exec.write_json(self.r(self.RELOAD_FLAG), {'t': self.ctx.clock()}, sync=False)
        self._applies = 'now' if live and self.mode() == 'on' else 'next'
        # a12-111 glui: the GL admin page note follows its setting at once (the helper reads it: 1 = apply while the setting «Свой VPN»
        # is confirmed, 0 = every trace removed)
        glui = [['glui', self.glui_run('sync')]] if kind == 'set' and name == 'gl_ui' else []
        res = self.say(C('OWN-SETTING-SAVED'), [['setting', action], ['value', new],
                                                ['applies', 'now' if self._applies == 'now' else 'at the next start of the mode']] + glui)
        if kind == 'stop' and val == 0 and (name == 'master' or name in S.ACCOUNT_GUARDS):  # a94 B6: allowed (the owner's setting), but said
            self._note = self.say(C('OWN-ACCOUNT-GUARD-OFF'), [['rule', name]])
        return res

    def rpc(self, method, text):
        """a13-137: the state read (ownvpn_state) and the request id of the one command entry (O15) around rpc_run."""
        if method == 'ownvpn_state':  # the ONE read of the page
            lines = []
            out, self.out = self.out, lines.append
            try:
                try:
                    req = json.loads(text) if text and text.strip() else {}
                except ValueError:
                    req = {}
                return self.state_rpc(req if isinstance(req, dict) else {})
            finally:
                self.out = out
        rid = None
        if method == 'ownvpn':
            try:
                req = json.loads(text) if text and text.strip() else None
            except ValueError:
                req = None
            rid = self.rid_of(req)
            if rid:
                seen = self.rid_seen(rid)
                if seen:
                    if isinstance(seen.get('ans'), str):
                        try:
                            return json.loads(seen['ans'])
                        except ValueError:
                            pass
                    return {'done': False, 'code': C('OWN-GATE-BUSY'), 'why': 'rid', 'rid': rid, 'status': None}
                if not self.rid_claim(rid):  # claimed before anything runs: a crash after this never runs it again
                    # a13-137 F9: another call holds the same rid (or the claim could not be written): never a second run
                    return {'done': False, 'code': C('OWN-GATE-BUSY'), 'why': 'rid', 'rid': rid, 'status': None}
        try:
            res = self.rpc_run(method, text)
        except BaseException:
            if rid:  # a13-137 R8 (Nano a137r7 X2): the command may have run in part - finished, a repeat refused (and later swept)
                self._rid_end(rid, getattr(self, '_rid_tok_c', None), 'done')
            raise
        if rid and not isinstance(res, dict):
            self._rid_end(rid, getattr(self, '_rid_tok_c', None), 'done')  # R8: the same for a broken answer
        if rid and isinstance(res, dict) and res.get('done') is not True and res.get('accepted') is not True:
            # R9 (Codex 6.3 r9): an ACCEPTED command (server_now: the owner walk / the daemon does it) ran - its answer is kept like a done one
            # a refusal (busy, revision, form ...): nothing ran, the claim goes - the page sends the SAME rid again (lanes_home, ovservers);
            # only a done answer is remembered (a repeat of it answers it again, never runs twice)
            self.rid_put(rid, None, True)
        elif rid and isinstance(res, dict):  # done or accepted
            # + rid and seq = the state in which the result is seen (the next one the daemon writes)
            st = ov_exec.read_json(self.r(self.STATE_FILE))
            seq = st['meta']['seq'] + 1 if isinstance(st, dict) and isinstance(st.get('meta'), dict) and _numv(st['meta'].get('seq')) else None
            res = dict({'rid': rid, 'seq': seq}, **{k: v for k, v in res.items() if k not in ('rid', 'seq')})
            text_ans = json.dumps(res, sort_keys=True, ensure_ascii=False)
            if len(text_ans.encode('utf-8')) <= 16384:
                self.rid_put(rid, text_ans)
            else:
                # R10 (Codex 6.3 r10): the short answer keeps what a repeat needs (accepted / phase of an accepted command)
                short = {'done': res.get('done') is True, 'code': res.get('code'), 'rid': rid, 'status': None}
                short.update({k: res[k] for k in ('accepted', 'phase', 'moves_lan', 'lan_phase', 'server_phase', 'why') if k in res})
                self.rid_put(rid, json.dumps(short))
        return res

    def rpc_run(self, method, text):
        """rpcd 'homensai-vpn' methods (dispatcher -> `ov_main rpc <method>` with the request on stdin) -> answer dict.
        ownvpn_status (read ACL): the status object. ownvpn (write ACL) {action: ''|'confirm'|'off'|'enable'|'restore',
        version: int}: '' = status; lane_get:<set> / lane_put:<set> {rev, list} /
        lane_gl:<set> {rev} = the address list of a lane (-81); confirm/off = cmd_mode under the lock -> {done, code, status}. The checkbox is never
        set here for the owner: confirm needs the current warning version in the request.
        Part 5 (coordinator 22.11, two steps): 'enable' = the owner's separate button after the confirmation: the checks
        that answer at once (setting + consent, mode not on) run here, then `start` is started in the background (import
        when there is no model, then enable: handshakes take longer than a LuCI call) -> VPN-OWN-135, the result lands in
        status.enable; 'restore' = «give control back to GL» (restore 'owner', the confirmation stays)."""
        lines = []
        out, self.out = self.out, lines.append
        try:
            if method in ('ownvpn', 'ownvpn_status'):
                self.off_finish_rpc()  # a94 B2: a finished return with its off marker still there is closed now
            if method == 'ownvpn_view':  # a94 B7 (B-11): the READ ACL serves ONLY the server list and one lane's address list
                try:
                    req = json.loads(text) if text and text.strip() else {}
                except ValueError:
                    req = None
                action = req.get('action') if isinstance(req, dict) and isinstance(req.get('action'), str) else ''
                self._status_only = True  # a95 F94-08: the read method writes nothing (no product-settings event, no own list file)
                if action == 'servers_get':
                    return self.servers_view()
                if action == 'journal_get':  # a12-119: the journal by time (read only)
                    return self.journal_view(req)
                if action == 'shadow_get':  # a12-111 shadow: the card of the comparison of the methods (read only)
                    return ov_shadowd.get(self)
                if action == 'news_get':  # a12-110 news: the news line and the update offer (read only)
                    return {'done': True, 'code': None, 'why': None, 'news': self.news_view()}
                if action.startswith('lane_get:'):
                    v = self.lane_view(action[9:])
                    if v is None:
                        return {'done': False, 'code': C('OWN-LANE-LIST-REFUSED'), 'why': 'lane', 'lane': None}
                    v.pop('targets')
                    return {'done': True, 'code': None, 'why': None, 'lane': v}
                return {'done': False, 'code': C('OWN-VIEW-REFUSED'), 'why': 'action', 'status': None}  # a95 F94-08: answered, not logged
            if method == 'ownvpn':
                try:
                    req = json.loads(text) if text and text.strip() else {}
                except ValueError:
                    req = None
                if not isinstance(req, dict):  # a95 B-10: a broken / cut request never answers with the status (its code is not the file's)
                    return {'done': False, 'code': self.say(C('OWN-UNKNOWN-ACTION'), [['action', '-'], ['why', 'parse']]), 'why': 'parse',
                            'status': None}
                action = req.get('action') if isinstance(req.get('action'), str) else ''
                v = req.get('version')
                version = str(v) if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else ''
                if action.startswith('lane_get:'):  # -81: the address list of one lane (read only, no lock)
                    v = self.lane_view(action[9:])
                    if v is None:
                        return {'done': False, 'code': C('OWN-LANE-LIST-REFUSED'), 'why': 'lane', 'lane': None}
                    v.pop('targets')
                    return {'done': True, 'code': None, 'why': None, 'lane': v}
                if action.startswith(('lane_put:', 'lane_gl:')):  # -81: the owner's address list of one lane / back to GL's list
                    op, _, lname = action.partition(':')
                    chk = None
                    if not self.lock(15):
                        code, why = self.say(C('OWN-GATE-BUSY'), [['lock', 'ownvpn']]), 'busy'
                    else:
                        try:
                            code, why, chk = (self.cmd_lane_put(lname, req.get('rev'), req.get('list')) if op == 'lane_put'
                                              else self.cmd_lane_gl(lname, req.get('rev')))
                        finally:
                            self.unlock()
                    lv = self.lane_view(lname)
                    if lv is not None:
                        lv.pop('targets')
                    return {'done': code == C('OWN-STORE-SAVED'), 'code': code, 'why': why, 'bad': chk['bad'] if chk else [],
                            'bad_n': chk['bad_n'] if chk else 0, 'dup': chk['dup'] if chk else 0, 'lane': lv}
                if action == 'usb_keygen':  # a12-108 the owner's recovery key: text = the phrase (never stored)
                    code, key = self.usb_keygen(req.get('text'))
                    return {'done': code == C('OWN-USB-KEY'), 'code': code, 'key': key}
                if action == 'usb_recover_check':  # a12-108: the installed hs-recover.sh --check on the stick kit
                    code, out = self.usb_recover_check()
                    return {'done': code == C('OWN-USB-RECOVER'), 'code': code, 'lines': out}
                if action == 'usb_stick':  # 30.11 (a12-110): text = accept | refuse | forget, name = the token of the stick the page showed
                    code = self.usb_stick_ask(req.get('text'), req.get('name'), req.get('token'))  # a12-111: token = the PIN (never logged)
                    return {'done': code == C('OWN-USB-STICK-SAVED'), 'code': code, 'status': self.status_after(lines)}
                if action in ('usb_pin', 'usb_trust', 'usb_eject'):  # a12-111 (ov_stick): the PIN, the trust mode, «Безопасно извлечь»
                    r = (ov_stick.set_pin(self, req) if action == 'usb_pin' else ov_stick.set_mode(self, req.get('text'), req.get('token'))
                         if action == 'usb_trust' else ov_stick.eject_ask(self, req.get('token')))
                    return dict(r, status=self.status_after(lines))
                if action == 'usb_prepare':  # a12-108 «Подготовить флешку»: name = the USB disk, text = the typed word
                    gate = ov_stick.pin_gate(self, req.get('token'), 'page')  # a12-111: the PIN when one is set
                    if gate is not None:
                        return {'done': False, 'code': gate, 'status': self.status_after(lines)}
                    # critic 108 H-2: + size (MB) and disk (the identity) of the disk the owner saw on the page
                    code = self.usb_prepare_ask(req.get('name'), req.get('text'), req.get('size'), req.get('disk'))
                    return {'done': code == C('OWN-USB-PREPARE-STARTED'), 'code': code, 'status': self.status_after(lines)}
                if action.startswith(('set:', 'lane:', 'stop:', 'net:')):  # 23.11 (2): a setting (save only); a12-83: + stop:<rule>; a12-107: + net:<dev>
                    stop = action[5:] if action.startswith('stop:') else None
                    self._note = None
                    if action.startswith('net:') and version == '1' and req.get('ack') != 'risk':
                        # a12-107: «direct» lets the network out past the VPN - only with the page's risk confirmation; nothing is saved
                        code = self.say(C('OWN-NET-DIRECT-ACK'), [['net', action[4:]]])
                    elif stop is not None and version != '1' and (stop == 'master' or stop in S.ACCOUNT_GUARDS) and req.get('ack') != 'risk':
                        # a95 F94-06: switching an account protection off needs the page's risk confirmation in the request (the CLI of
                        # the owner's shell is not this path); nothing is saved. Nano n95uiM X1: only the value 1 (on) passes without it -
                        # 0, a missing / float / string value (what cmd_setting would refuse or read as off) all need the ack first
                        code = self.say(C('OWN-RISK-ACK-MISSING'), [['rule', stop]])
                    elif ovpn_risky(action, version) and req.get('ack') != 'risk':
                        # a12-108 (owner 29.11 ~19:54): the risk the page asks about is enforced here too; nothing is saved
                        code = self.say(C('OWN-OVPN-RISK-ACK'), [['setting', action[4:]], ['value', version]])
                    elif not self.lock(15):  # Fable FR73 #1: a tick may hold the lock ~10 s (WG handshake window)
                        code = self.say(C('OWN-GATE-BUSY'), [['lock', 'ownvpn']])
                    else:
                        try:
                            code = self.cmd_setting(action, version)
                        finally:
                            self.unlock()
                    saved = code == C('OWN-SETTING-SAVED')  # E82-03: 'now' = the running module took it, 'next' = at the next start
                    return {'done': saved, 'code': code, 'applies': getattr(self, '_applies', 'next') if saved else None,
                            'note': getattr(self, '_note', None) if saved else None, 'status': self.status_after(lines)}
                if action == 'fwcheck':  # a12-108 fw: «Проверить снова» - the owner re-runs the firmware check (no lock: it writes only its record)
                    code = self.cmd_fwcheck('owner')
                    return {'done': code != C('OWN-FW-INCOMPATIBLE'), 'code': code, 'status': self.status_after(lines)}
                if action in ('shadow_run', 'shadow_stop'):  # a12-111 shadow: start / stop a comparison run (a request for the daemon)
                    return ov_shadowd.request(self, req.get('version'), action == 'shadow_stop')
                if action == 'news_check':  # a12-110 news: «Проверить сейчас» (owner, rate-limited) / the page open (page, only when due)
                    return self.news_check(req.get('by'))
                if action == 'trans_reset':  # a12-119: «Сбросить» in the transitions section (a request for the daemon)
                    return self.trans_reset_request()
                if action == 'servers_get':  # a12-81: the page «Servers and lines»
                    return self.servers_view()
                if action == 'edit':
                    return self.cmd_edit(req)
                if action == 'parse':
                    return self.cmd_parse(req)
                if action == 'parse_drop':
                    self.stash_del(req.get('token'))
                    return {'done': True, 'code': None, 'why': None}
                if action in ('refresh', 'replace', 'hold_release', 'server_now') and self.lua_started(action):
                    # a94 B3 (B-07): the Lua RPC began this action less than RPC_MARK_TTL s ago (it crashed after it): never run twice here
                    code = self.say(C('OWN-PLAN-NOOP'), [['op', 'lua-started'], ['action', action]])
                    del lines[:]
                    try:
                        self.cmd_status()
                        status = json.loads(lines[-1])
                    except Exception:  # noqa: BLE001 - the answer carries the code in any case
                        status = None
                    return {'done': False, 'code': code, 'status': status}
                if action == 'refresh':  # -73 indep: «Обновить из GL» - in the background (the command takes the lock itself)
                    code = self.spawn_refresh()
                    return {'done': code == C('OWN-REFRESH-STARTED'), 'code': code, 'status': self.status_after(lines)}
                if action == 'replace':  # a12-86 «Заменить копию из GL»: base = the revision the owner confirmed on the page
                    base = req.get('base')
                    cur = self.model()
                    rev = ov_import.own_rev(cur or {})
                    why = None
                    if not isinstance(base, int) or isinstance(base, bool) or base < 0:
                        code, why = self.say(C('OWN-REPLACE-REFUSED'), [['why', 'form']]), 'form'
                    elif self.mode() != 'off':
                        code, why = self.say(C('OWN-REPLACE-REFUSED'), [['why', 'mode'], ['mode', self.mode()]]), 'mode'
                    elif cur is not None and base != rev:
                        code, why = self.say(C('OWN-REPLACE-REFUSED'), [['why', 'revision'], ['rev', rev]]), 'revision'
                    else:
                        code = self.spawn_refresh('replace', ['%d' % base])
                    return {'done': code == C('OWN-REFRESH-STARTED'), 'code': code, 'why': why, 'rev': rev,
                            'status': self.status_after(lines)}
                if action == 'check_now':  # a12-117 (owner 03.12): «Проверить сейчас» - a loss / latency round of every server now, the next tick
                    if self.mode() != 'on' or not self.settings.get('loss_every'):
                        return {'done': False, 'code': self.say(C('OWN-OFF'), [['action', 'check_now']]), 'why': 'off', 'status': self.status_after(lines)}
                    ov_exec.write_json(self.r('loss.now'), {'t': self.ctx.clock()}, sync=False)
                    return {'done': True, 'code': None, 'status': self.status_after(lines)}
                if action == 'server_now':  # a12-113 (owner 02.12 21:30): «Перейти сейчас» - this WireGuard server, now
                    code = self.server_now(req.get('tunnel'), req.get('server'))
                    ph = ov_servers.server_now_phase(self.model() or {}, code, req.get('tunnel'), getattr(self, '_sn', None))  # review A02: accepted / phase / moves_lan next to the old `done`
                    out = {'done': code == C('OWN-JOURNAL-COMMITTED'), 'accepted': ph['accepted'], 'phase': ph['phase'], 'moves_lan': ph['moves_lan'],
                           'lan_phase': ph['lan_phase'], 'code': code, 'status': self.status_after(lines)}
                    if 'server_phase' in ph:
                        out['server_phase'] = ph['server_phase']
                    sn = getattr(self, '_sn', None)
                    if isinstance(sn, dict) and isinstance(sn.get('why'), str):
                        out['why'] = sn['why']  # round 4: the reason of a refusal that has no code of its own (ovpn-not-running)
                    return out
                if action == 'hold_release':  # (14) «Снять блокировку»: the owner's explicit removal of the held block
                    if not self.lock(15):
                        code = self.say(C('OWN-GATE-BUSY'), [['lock', 'ownvpn']])
                    else:
                        try:
                            code = self.cmd_hold_release()
                        finally:
                            self.unlock()
                    return {'done': code == C('OWN-GL-HOLD-RELEASED'), 'code': code, 'status': self.status_after(lines)}
                if action in ('confirm', 'off', 'enable', 'restore'):
                    spawn = False
                    if self.lua_started(action):
                        # a12-73 (stand -72e: enable ran twice - the Lua RPC started it, crashed in the status, and this fallback
                        # started it again): the same mutating action the Lua RPC began less than RPC_MARK_TTL s ago is never run
                        # again here; the answer is the current status (VPN-OWN-015 op=lua-started)
                        code = self.say(C('OWN-PLAN-NOOP'), [['op', 'lua-started'], ['action', action]])
                    elif not self.lock(15):  # LuCI gives a call 20 s; Fable FR73 #1: a tick may hold the lock ~10 s
                        code = self.say(C('OWN-GATE-BUSY'), [['lock', 'ownvpn']])
                    else:
                        try:
                            if action == 'confirm':
                                code = self.cmd_mode(action, version)
                            elif action == 'off':
                                if self.mode() == 'off':  # as before: the setting goes, the service is removed (cheap, synchronous)
                                    code = self.cmd_mode('off')
                                else:  # a94 B2: control goes back to GL in the background, the consent goes after it succeeded
                                    code, spawn = self.off_background()
                            elif action == 'enable':
                                code, spawn = self.enable_check()
                            elif self.mode() == 'off':  # a12-86: «restore» cancels a pending enable (VPN-OWN-312)
                                code = self.enable_cancel('restore') or \
                                    self.say(C('OWN-PLAN-NOOP'), [['mode', 'off'], ['action', 'restore']])
                            else:
                                # a12-72e FIX Н4 (stage V 24.11: the return ran inside the RPC under the lock, 2-3 min; LuCI / ubus gave
                                # up after 30 s, «No response», the page never got the result): reserve ONE return, run it in the
                                # background (`restore-bg`), the page polls status.restore
                                code, spawn = self.restore_check()
                        finally:
                            self.unlock()
                    if spawn and action in ('restore', 'off'):
                        code = self.spawn_restore()
                        if action == 'off' and code != C('OWN-RESTORE-STARTED'):
                            self.off_finish_rpc()  # a95 F94-01: the return never started - the marker goes, the consent stays (VPN-OWN-329)
                    elif spawn:  # after the unlock: `start` takes the lock itself
                        code = self.spawn_start()
                    del lines[:]
                    try:  # a12-73: the action already ran - a status failure must not make the page (or rpcd) ask again
                        self.cmd_status()
                        status = json.loads(lines[-1])
                    except Exception:  # noqa: BLE001 - the answer carries the action's code in any case
                        status = None
                    return {'done': code in (C('OWN-MODE-CONFIRMED'), C('OWN-MODE-OFF-SAVED'), C('OWN-ENABLE-STARTED'),
                                             C('OWN-RESTORED'), C('OWN-RESTORE-STARTED'), C('OWN-ENABLE-CANCELLED')), 'code': code,
                            'status': status}
                if action:  # a95 B-10: an unknown action is said as such (never «no consent»); nothing is changed
                    shown = re.sub(r'[^A-Za-z0-9_:.-]', '?', action)[:40]
                    return {'done': False, 'code': self.say(C('OWN-UNKNOWN-ACTION'), [['action', shown], ['why', 'action']]),
                            'why': 'action', 'status': None}
            self.cmd_status()
            return json.loads(lines[-1])
        finally:
            if method == 'ownvpn':  # security review 111 L-4: after every write call; its line goes to the captured lines, never to stdout
                self.rpc_sweep('rpc')  # (the answer is the one JSON line on stdout)
            self.out = out

    def enable_check(self):
        """The answers the «enable» button gets at once -> (code, start?): no setting/consent -> its code; mode on / enabling
        / restoring -> VPN-OWN-015 with the mode (nothing started twice)."""
        refused = self.flash_ro_refused('enable', 'owner')  # a12-107
        if refused:
            return refused, False
        a = self.mode_allowed()
        if not a['ok']:
            return self.say(a['code'], [['action', 'enable']]), False
        if self.holding():  # a94 B4 (A-17): the held block of a return to GL - its own answer, not the generic one
            return self.say(C('OWN-ENABLE-HOLD'), [['mode', self.mode()], ['action', 'enable']]), False
        if self.mode() != 'off':
            return self.say(C('OWN-PLAN-NOOP'), [['mode', self.mode()], ['action', 'enable']]), False
        svc = self.service_ensure('enable')  # a12-111 rc4c W1: the button answers at once (VPN-OWN-699), never after a 120 s wait
        if svc is not None:
            return svc, False
        # Codex 22.11 H5 (runs under the module lock): ONE enable operation is reserved (<ram>/enable-op.json {id, t})
        op = ov_exec.read_json(self.r('enable-op.json'))
        now = self.ctx.clock()
        if isinstance(op, dict) and isinstance(op.get('t'), (int, float)) and 0 <= now - op['t'] < self.OP_TTL:
            en = ov_exec.read_json(self.r('enable.json'))
            waiting = isinstance(en, dict) and en.get('code') == C('OWN-ENABLE-WAITING')
            # a12-86: the press is waiting already - only while its worker checks in (Nano n86enable X2: a worker that died - crash,
            # killed - would leave «waiting» for every later press while nothing waits); a stale mark = the wait is cleared, a new start.
            # a12-89 Nano n89fable X1: the same for an enable whose worker is gone (enable_lost: its pid dead, or none after the grace)
            lost = self.enable_lost(en, op) if isinstance(en, dict) and en.get('code') in (C('OWN-ENABLE-WAITING'),
                                                                                          C('OWN-ENABLE-STARTED'),
                                                                                          C('OWN-ENABLE-OVPN')) else None
            if lost is None:
                if waiting:
                    return C('OWN-ENABLE-WAITING'), False
                return self.say(C('OWN-PLAN-NOOP'), [['op', 'busy'], ['action', 'enable']]), False
            self.say(C('OWN-PLAN-NOOP'), [['op', 'stale-wait' if waiting else 'stale-enable'], ['action', 'enable'], ['age', lost[1]]])
            try:
                os.remove(self.r('enable-op.json'))
            except OSError:
                pass
        self.op_id = '%d-%d-%s' % (os.getpid(), int(time.time()), os.urandom(4).hex())
        ov_exec.write_json(self.r('enable-op.json'), {'id': self.op_id, 't': now}, sync=False)
        self._off_drop()  # a94 B2: a new enable of the owner ends a pending background off (the consent stays)
        return None, True

    OP_TTL = 900  # an enable reservation older than this (uptime s) is stale (its worker died)
    RPC_MARK = 'rpc-lua.json'  # a12-73: {action, t} the Lua RPC writes before a mutating action (the Python fallback reads it)
    RPC_DIR = '/var/run/homensai-vpn'  # security review 111 L-4: where rpcd's plugin keeps its request files (rpc-in.*)
    RPC_SWEEP_EVERY = 60  # s between two sweeps of the daemon

    def rpc_sweep(self, where):
        """Security review 111 L-4: the stale request files rpcd left in RAM (a PIN, a password or a key may be inside) are removed at the
        daemon's start, after every write call (method ownvpn) and every RPC_SWEEP_EVERY s of the daemon -> VPN-OWN-635 when any went.
        Never raises."""
        try:
            n = ov_exec.rpc_in_sweep(self.RPC_DIR)
        except Exception:  # noqa: BLE001 - a sweep never stops a call or the daemon
            return None
        if n:
            try:
                return self.say(C('OWN-RPC-STALE-REMOVED'), [['n', n], ['where', where]])
            except OSError:
                return None
        return None
    RPC_MARK_TTL = 120
    op_id = None

    def status_after(self, lines):
        """a94 B3 (Nano X2): the status that follows an action that already ran - a failing status answers null, never a lost answer."""
        del lines[:]
        try:
            self.cmd_status()
            return json.loads(lines[-1])
        except Exception:  # noqa: BLE001
            return None

    def lua_started(self, action):
        """a12-73 / a94 B3: the Lua RPC wrote the mark of this mutating action less than RPC_MARK_TTL s ago (then crashed: rpcd runs this
        Python fallback with the same request) - the action is never run twice."""
        lua = ov_exec.read_json(self.r(self.RPC_MARK))
        now = self.ctx.clock()
        return isinstance(lua, dict) and lua.get('action') == action and isinstance(lua.get('t'), (int, float)) \
            and 0 <= now - lua['t'] < self.RPC_MARK_TTL

    def spawn_start(self):
        """`start` in the background (own session, no terminal): import + enable outlive the RPC call. Under --root (tests)
        nothing is started: the command line is written to <root>/spawned.json."""
        argv = [sys.executable or 'python3', os.path.abspath(__file__), '--conf', self.conf, '--ram', self.ram, 'start']
        if self.op_id:
            argv.append(self.op_id)
        ov_exec.write_json(self.r('enable.json'), {'code': C('OWN-ENABLE-STARTED'), 't': int(time.time())}, sync=False)
        try:
            os.remove(self.r('restore.json'))  # a12-72e FIX Н4: the result of an earlier return is not this session's
        except OSError:
            pass
        try:
            if self.root:
                ov_exec.write_json(os.path.join(self.root, 'spawned.json'), argv, sync=False)
            else:
                subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 close_fds=True, start_new_session=True)
        except OSError:
            try:
                os.remove(self.r('enable-op.json'))  # Opus 22.11 OP-L4: the worker never started - no reservation for 900 s
            except OSError:
                pass
            ov_exec.write_json(self.r('enable.json'), {'code': C('OWN-STATE-UNKNOWN'), 't': int(time.time())}, sync=False)
            return self.say(C('OWN-STATE-UNKNOWN'), [['action', 'enable'], ['spawn', 'failed']])
        return self.say(C('OWN-ENABLE-STARTED'), [['action', 'enable']])

    def restore_check(self):
        """a12-72e FIX Н4 (under the module lock): ONE background return to GL is reserved (<ram>/restore-op.json {id, t}); a fresh
        reservation = VPN-OWN-015 op=busy (nothing started twice). -> (code, spawn?)"""
        # A81-08: without a good copy the owner's button still returns GL (the emergency return, VPN-OWN-225) - refused only when
        # nothing of the module runs (mode off: nothing to give back)
        if self.gl_backup_read() is None and self.mode() == 'off':
            return self.say(C('OWN-GL-BACKUP-BAD'), [['reason', 'owner']]), False
        op = ov_exec.read_json(self.r('restore-op.json'))
        now = self.ctx.clock()
        if isinstance(op, dict) and isinstance(op.get('t'), (int, float)) and 0 <= now - op['t'] < self.OP_TTL:
            return self.say(C('OWN-PLAN-NOOP'), [['op', 'busy'], ['action', 'restore']]), False
        self.op_id = '%d-%d-%s' % (os.getpid(), int(time.time()), os.urandom(4).hex())
        ov_exec.write_json(self.r('restore-op.json'), {'id': self.op_id, 't': now}, sync=False)
        return C('OWN-RESTORE-STARTED'), True

    def spawn_restore(self):
        """a12-72e FIX Н4: `restore-bg <id>` in the background (own session); the result lands in <ram>/restore.json (status.restore).
        Under --root (tests) the command line goes to <root>/spawned.json."""
        argv = [sys.executable or 'python3', os.path.abspath(__file__), '--conf', self.conf, '--ram', self.ram, 'restore-bg', self.op_id]
        ov_exec.write_json(self.r('restore.json'), {'code': C('OWN-RESTORE-STARTED'), 't': int(time.time())}, sync=False)
        try:
            if self.root:
                ov_exec.write_json(os.path.join(self.root, 'spawned.json'), argv, sync=False)
            else:
                subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 close_fds=True, start_new_session=True)
        except OSError:
            try:
                os.remove(self.r('restore-op.json'))
            except OSError:
                pass
            ov_exec.write_json(self.r('restore.json'), {'code': C('OWN-STATE-UNKNOWN'), 't': int(time.time())}, sync=False)
            return self.say(C('OWN-STATE-UNKNOWN'), [['action', 'restore'], ['spawn', 'failed']])
        return self.say(C('OWN-RESTORE-STARTED'), [['action', 'restore']])

    def cmd_restore_bg(self, op_id=None):
        """a12-72e FIX Н4: the «Вернуть управление GL» button's background command (under the module lock, main): only the worker of
        the reservation runs; the final code -> <ram>/restore.json."""
        op = ov_exec.read_json(self.r('restore-op.json'))
        mine = op.get('id') if isinstance(op, dict) else None
        if mine is None or mine != op_id:
            return self.say(C('OWN-PLAN-NOOP'), [['op', 'stale'], ['action', 'restore']])
        ov_exec.write_json(self.r('restore-op.json'), dict(op, pid=os.getpid()), sync=False)  # a12-103: the return runs (restore_pending)
        try:
            code = self.say(C('OWN-PLAN-NOOP'), [['mode', 'off'], ['action', 'restore']]) if self.mode() == 'off' \
                else self.restore('owner')
        except Exception:  # Nano fix72e2 p1 X1: the page must not wait for VPN-OWN-163 forever
            ov_exec.write_json(self.r('restore.json'), {'code': C('OWN-STATE-UNKNOWN'), 't': int(time.time())}, sync=False)
            raise
        finally:
            try:
                os.remove(self.r('restore-op.json'))
            except OSError:
                pass
        ov_exec.write_json(self.r('restore.json'), {'code': code, 't': int(time.time())}, sync=False)
        # a94 B2: the return succeeded and the page's off was pending - the consent goes only now; a95 F94-01: a return that ended with
        # the mode on (rolled back) drops the marker, the consent stays; F94-07: a failure here never leaves «the return runs» behind
        try:
            self.off_settle(code)
        except Exception as e:  # noqa: BLE001
            self._off_failed(e)
        return code

    # a12-103 (stand -101 22:14, glrestore97 --powercut gl: the RPC answered VPN-OWN-163, the mode stayed «on» 600 s - the return never
    # started): the background worker `restore-bg` waits for the module lock at most 60 s and then gives up with VPN-OWN-048 lock=restore-bg
    # (a long tick, a boot in progress), or it never ran (killed with the RPC's process group); its reservation stayed fresh for OP_TTL (900 s),
    # status.restore kept saying 163 and a second press was «busy». The owner's main rule: the return to GL happens at once. Now the daemon
    # (1) gives the lock away while a fresh reservation waits for its worker (no tick: the worker takes the lock within one tick) and
    # (2) runs the return itself when RESTORE_PICKUP s passed and no live worker stamped the reservation (restore_pickup -> cmd_restore_bg:
    # the same id check, restore('owner'), status.restore, the pending off) - never twice (the id of the reservation decides).
    RESTORE_PICKUP = 30

    def restore_pending(self):
        """-> None (no fresh reservation of a return), 'yield' (a worker runs it or is starting: no tick) or 'pickup' (nobody runs it)."""
        op = ov_exec.read_json(self.r('restore-op.json'))
        if not isinstance(op, dict) or not isinstance(op.get('t'), (int, float)) or isinstance(op.get('t'), bool):
            return None
        age = self.ctx.clock() - op['t']
        if not 0 <= age < self.OP_TTL:
            return None
        if self.worker_alive(op.get('pid'), b'restore-bg') or age < self.RESTORE_PICKUP:
            return 'yield'
        return 'pickup'

    def daemon_pickup(self):
        """The daemon's branch: restore_pickup under the lock. Nano fix103 X1: a return that raised (cmd_restore_bg wrote status.restore =
        VPN-OWN-033 and dropped the reservation; the hold / kill switch stay as the failed return left them) never kills the daemon."""
        if not self.lock(wait=5):
            return None
        try:
            return self.restore_pickup()
        except Exception as e:  # noqa: BLE001
            return self.say(C('OWN-STATE-UNKNOWN'), [['action', 'restore_pickup'], ['error', type(e).__name__]])
        finally:
            self.unlock()

    def restore_pickup(self):
        """a12-103: the daemon runs the owner's reserved return (under its lock) -> the return's code or None (nothing to pick up)."""
        if self.restore_pending() != 'pickup':
            return None
        op = ov_exec.read_json(self.r('restore-op.json'))
        self.say(C('OWN-RESTORE-STARTED'), [['action', 'restore'], ['by', 'daemon'], ['why', 'worker-lost'],
                                            ['age_s', int(self.ctx.clock() - op['t'])]])
        return self.cmd_restore_bg(op.get('id'))

    def cmd_start(self, op_id=None):
        """The «enable» button's background command: import the GL VPN settings when there is no model yet, then `enable`
        (every check of enable runs again). The final code -> <ram>/enable.json (status.enable).
        Codex 22.11 H5: runs under the module lock; the worker re-checks its reservation id and the mode before any import
        or GL copy; a stale worker (another id, no reservation, mode not off) changes nothing, not even enable.json."""
        op = ov_exec.read_json(self.r('enable-op.json'))
        mine = op.get('id') if isinstance(op, dict) else None
        if mine != op_id:
            return self.say(C('OWN-PLAN-NOOP'), [['op', 'stale'], ['action', 'start']])
        if self.mode() != 'off':
            if mine:
                os.remove(self.r('enable-op.json'))
            return self.say(C('OWN-PLAN-NOOP'), [['mode', self.mode()], ['action', 'start']])
        if mine:  # a12-89 Nano n89fable X1: the worker's pid in its reservation - a crash inside the enable is visible (enable_lost)
            ov_exec.write_json(self.r('enable-op.json'), dict(op, pid=os.getpid()), sync=False)
        try:
            m0 = self.model()
            if m0 is None:
                code = self.cmd_import()
            elif ov_import.store_stale(m0):
                # -73 indep (stage V -72e Н4): a copy of an older build / format is refreshed from GL at this enable; GL without VPN
                # data (VPN-OWN-171) -> the old copy is used as it is
                code = self.cmd_import('upgrade')
                code = C('OWN-PLAN-READY') if code == C('OWN-GL-EMPTY') else code
            else:
                code = C('OWN-PLAN-READY')
            if code == C('OWN-PLAN-READY'):
                self.confirm_daemon = True  # Codex 22.11 H4
                code = self.enable_wait(self.cmd_enable(), op_id)
        finally:
            # a12-86: only this worker's reservation (a cancel + a new press is another one); no id = a CLI `start` without one
            mine = self.enable_op_drop(op_id) or op_id is None
        if mine:  # a12-86: a cancelled wait never writes over the owner's later press (enable.json = VPN-OWN-312 / VPN-OWN-135)
            ov_exec.write_json(self.r('enable.json'), {'code': code, 't': int(time.time())}, sync=False)
        return code

    ENABLE_WAIT = S.val('enable_wait')  # a12-86: s the owner's pressed «enable» waits for a busy gate (VPN-OWN-048) before VPN-OWN-311
    ENABLE_WAIT_STEP = S.val('enable_wait_step')  # s between two looks at the gate (the module lock is free in between)
    ENABLE_BEAT_STALE = S.val('enable_wait_beat')  # Nano n86enable X2: a waiting worker's mark older than this = the worker is gone

    def enable_beat(self, op_id):
        """a12-86 (Nano n86enable X2): the waiting worker checks in - 'beat' (uptime s) in its reservation; under the module lock
        only (a cancel removes the reservation under the lock: a mark written without it could bring a cancelled one back)."""
        op = ov_exec.read_json(self.r('enable-op.json'))
        if self._locked and isinstance(op, dict) and op.get('id') == op_id:
            ov_exec.write_json(self.r('enable-op.json'), dict(op, beat=self.ctx.clock()), sync=False)

    def enable_begin(self, op_id):
        """a12-89 (Fable F88-03): the waiting worker found the gate free and runs the enable itself (1-3 min; daemon_start lets the module
        lock go): status.enable = VPN-OWN-135 again (not «waiting»: a press meanwhile gets the usual «busy», VPN-OWN-015 op=busy, and
        never takes this worker's reservation as a stale wait - its result, a rollback reason too, reaches the status), and the
        reservation time restarts (OP_TTL counts the enable from now, not from the press). Under the module lock, this reservation only."""
        op = ov_exec.read_json(self.r('enable-op.json'))
        if not (self._locked and isinstance(op, dict) and op.get('id') == op_id):
            return
        now = self.ctx.clock()
        ov_exec.write_json(self.r('enable-op.json'), dict(op, t=now, beat=now), sync=False)
        ov_exec.write_json(self.r('enable.json'), {'code': C('OWN-ENABLE-STARTED'), 't': int(time.time()), 'after': 'wait'}, sync=False)

    ENABLE_START_GRACE = 120  # a12-89 Nano n89fable X1: s a reserved enable may run without a worker pid (the spawn, the worker's wait for the lock)
    ENABLE_DROP_GRACE = 60  # s between the worker's drop of its reservation and its final enable.json (a few ms; a crash in between = lost)

    def worker_alive(self, pid, word=b'start'):
        """a12-89 (Nano n89fable X1): the pid is a live `start` worker of the module (its cmdline names ov_main and start; a reused pid of
        another program is not). a12-103: word = b'restore-bg' for the worker of a return."""
        if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
            return False
        try:
            with open('%s/proc/%d/cmdline' % (self.root, pid), 'rb') as f:
                cmd = f.read(4096)
        except OSError:
            return False
        return b'ov_main' in cmd and word in cmd

    def enable_lost(self, en, op):
        """a12-89 (Fable F88-03, Nano n89fable X1): is the press shown by `en` (status.enable) still served by a worker? -> None (it may
        be) or [why, age]: VPN-OWN-310 - the waiting worker's mark ('beat') is missing or older than ENABLE_BEAT_STALE ('beat', s since the
        mark); VPN-OWN-135 - the worker ran the enable itself and is gone: its pid (written when it started) is not a live worker ('dead'),
        no pid ENABLE_START_GRACE s after the reservation ('no-worker'), or no reservation ENABLE_DROP_GRACE s after the press ('no-op')."""
        if not isinstance(en, dict):
            return None
        now = self.ctx.clock()
        if en.get('code') == C('OWN-ENABLE-WAITING'):
            beat = op.get('beat') if isinstance(op, dict) else None
            age = now - beat if isinstance(beat, (int, float)) and not isinstance(beat, bool) else None
            if age is not None and 0 <= age < self.ENABLE_BEAT_STALE:
                return None
            if beat is None and isinstance(op, dict) and 'pid' in op and self.worker_alive(op.get('pid')):
                return None  # a12-92 (Nano n90c9 X3): a live worker that has not reached its wait (no first beat yet) is not lost
            return ['beat', int(age) if age is not None and age >= 0 else None]
        if en.get('code') not in (C('OWN-ENABLE-STARTED'), C('OWN-ENABLE-OVPN')):  # a12-102: + the OpenVPN try of the same worker
            return None
        if not isinstance(op, dict):
            t = en.get('t')
            if isinstance(t, (int, float)) and not isinstance(t, bool) and self.ctx.wall() - t >= self.ENABLE_DROP_GRACE:
                return ['no-op', None]
            return None
        t = op.get('t')
        age = now - t if isinstance(t, (int, float)) and not isinstance(t, bool) else None
        age = int(age) if age is not None and age >= 0 else None
        if 'pid' in op:
            return None if self.worker_alive(op.get('pid')) else ['dead', age]
        return ['no-worker', age] if age is not None and age >= self.ENABLE_START_GRACE else None

    def enable_view(self, en):
        """a12-89 (Fable F88-03, Nano n89fable X1): status.enable as it is now. VPN-OWN-310 («waiting») or VPN-OWN-135 («enabling») whose
        worker is gone (enable_lost: crashed / killed) -> VPN-OWN-313 (the wait / the enable broke off, press again) with 'was' (the code
        shown before), 'why' and 'age'; everything else as written. A read only (the next press starts anew: enable_check)."""
        if not isinstance(en, dict):
            return None
        lost = self.enable_lost(en, ov_exec.read_json(self.r('enable-op.json')))
        if lost is None:
            return en
        return {'code': C('OWN-ENABLE-WAIT-LOST'), 't': en.get('t'), 'was': en.get('code'), 'why': lost[0], 'age': lost[1]}

    def enable_op_drop(self, op_id):
        """a12-86: removes <ram>/enable-op.json only while it is the reservation op_id -> True (it was this worker's)."""
        op = ov_exec.read_json(self.r('enable-op.json'))
        if not (isinstance(op, dict) and op.get('id') == op_id):
            return False
        try:
            os.remove(self.r('enable-op.json'))
        except OSError:
            pass
        return True

    def enable_wait(self, code, op_id):
        """a12-86 (stand -83 26.11 21:32: after «Вернуть управление GL» + import the owner's «enable» met GL's tunnel-switch.sh, the gate
        said VPN-OWN-048 «retried automatically», nothing retried: the mode stayed off 15 min until a second press). Only the `start`
        worker of the owner's press comes here (never a boot, a tick or a CLI `enable`). The gate refused ONLY for an open operation
        (VPN-OWN-048 = GL switching / a journal open; every other reason stays final at once) -> the reservation is kept, VPN-OWN-310 in
        status.enable («включение ждёт»), the module lock is released, the gate is read again every ENABLE_WAIT_STEP s and enable runs
        again once it is free; ENABLE_WAIT s after the first refusal -> VPN-OWN-311 (mode off, nothing changed). The owner's «off» /
        «restore» takes the reservation away (enable_cancel, VPN-OWN-312): the worker stops at its next look. RAM only: the reservation
        and this worker live in <ram> / a process - a reboot ends the wait and the owner presses again (an enable after a reboot
        without a new press would be an enable the owner did not ask for at that moment)."""
        if code != C('OWN-GATE-BUSY') or op_id is None:  # no reservation id = no press of the owner to keep
            return code
        t0 = self.ctx.clock()
        tries = 1
        self.say(C('OWN-ENABLE-WAITING'), [['wait', self.ENABLE_WAIT], ['step', self.ENABLE_WAIT_STEP]])
        ov_exec.write_json(self.r('enable.json'), {'code': C('OWN-ENABLE-WAITING'), 't': int(time.time()), 'wait': self.ENABLE_WAIT},
                           sync=False)
        self.enable_beat(op_id)
        while True:
            self.unlock()
            self.ctx.sleep(self.ENABLE_WAIT_STEP)
            waited = self.ctx.clock() - t0
            if self.lock(self.ENABLE_WAIT_STEP):
                op = ov_exec.read_json(self.r('enable-op.json'))
                if not (isinstance(op, dict) and op.get('id') == op_id):
                    return C('OWN-ENABLE-CANCELLED')  # enable_cancel said it and wrote status.enable
                if self.mode() != 'off':
                    return self.say(C('OWN-PLAN-NOOP'), [['mode', self.mode()], ['action', 'start']])
                self.enable_beat(op_id)
                tries += 1
                g = self.gate()
                if g['ok'] or g['reasons'] != [C('OWN-GATE-BUSY')]:
                    self.enable_begin(op_id)
                    code = self.cmd_enable()  # free (or another reason: its own final code); the gate is read again there
                    if code != C('OWN-GATE-BUSY'):
                        return code
                    if self._locked:  # busy again inside enable: waiting again (the status says so, a press gets VPN-OWN-310)
                        ov_exec.write_json(self.r('enable.json'), {'code': C('OWN-ENABLE-WAITING'), 't': int(time.time()),
                                                                   'wait': self.ENABLE_WAIT}, sync=False)
                        self.enable_beat(op_id)
            if waited >= self.ENABLE_WAIT:
                return self.say(C('OWN-ENABLE-WAIT-EXPIRED'), [['waited', int(waited)], ['tries', tries]])

    def enable_cancel(self, action):
        """a12-86: the owner's «off» / «restore» (under the module lock) ends a pending enable of his own press: the reservation goes,
        status.enable = VPN-OWN-312 -> the code or None (no reservation)."""
        op = ov_exec.read_json(self.r('enable-op.json'))
        if not isinstance(op, dict):
            return None
        en = ov_exec.read_json(self.r('enable.json'))
        try:
            os.remove(self.r('enable-op.json'))
        except OSError:
            return None
        ov_exec.write_json(self.r('enable.json'), {'code': C('OWN-ENABLE-CANCELLED'), 't': int(time.time())}, sync=False)
        return self.say(C('OWN-ENABLE-CANCELLED'), [['action', action],
                                                    ['waiting', isinstance(en, dict) and en.get('code') == C('OWN-ENABLE-WAITING')]])

    # the watchdog and the NTP hotplug go with the service. Owner 23.11 (stage V part A): the watchdog is NOT a cron line any more: on
    # the MT3000 /etc/crontabs is empty and GL runs its own `crond -c /tmp/gl_crontabs`; a line in /etc/crontabs/root plus a cron
    # restart would start a SECOND crond. The watchdog is an instance of the module's own procd service (init: `watchdog.sh loop`,
    # started with the service while the mode is on / enabling / restoring). A line an earlier build wrote is removed (only ours,
    # other lines byte for byte; a file that becomes empty is removed: the baseline is «no file»); /tmp/gl_crontabs is never touched.
    CRON_FILE = '/etc/crontabs/root'
    CRON_MARK = '# homensai-ov-watchdog'
    NTP_SRC = '/usr/lib/homensai-ov/service/homensai-ov-ntp.hotplug'
    NTP_DST = '/etc/hotplug.d/ntp/90-homensai-ov'

    # a12-108 fw: the firmware-upgrade hook (service/homensai-ov-upgrade.sh -> /lib/upgrade/homensai-ov.sh, sourced by sysupgrade): it gives
    # VPN control back to GL before a firmware upgrade (the init's fw_prepare). A copy made with the owner's confirmation, like the NTP hotplug.
    UPG_SRC = '/usr/lib/homensai-ov/service/homensai-ov-upgrade.sh'
    UPG_DST = '/lib/upgrade/homensai-ov.sh'

    # a12-111 glui (owner 30.11, BACKLOG-110 item 9): the note on GL's admin pages follows the setting like the other extras: on = the helper
    # installs OUR nginx include + GL rpc object (GL's own files never change), off = every trace goes. Only on the router (root '').
    GLUI_SH = '/usr/lib/homensai-ov/service/homensai-ov-glui.sh'
    GLUI_WORDS = ('installed', 'same', 'failed', 'removed', 'absent')

    def extras_set(self, on, glui_bg=False):
        """glui_bg (rc5, critic B2 LOW-2: service_ensure runs under the module lock, the helper may take up to 60 s): the note is synced
        in the background (glui_bg), never waited for"""
        return [['watchdog', self.cron_set(on)], ['ntp', self.hotplug_set(on)], ['upgrade', self.upghook_set(on)],
                ['glui', self.glui_bg() if glui_bg else self.glui_set(on)]]

    def glui_bg(self):
        """rc5: homensai-ov-glui.sh sync started in the background (bounded by `timeout`, the module never waits; sync = apply while the
        boot service exists, else remove - the state at the moment it runs; the helper keeps its own lock) -> 'bg' | 'absent' |
        'skipped' (a test root). The service's own start (daemon_start -> init start_service) syncs the note again anyway."""
        if not os.path.exists(self.root + self.GLUI_SH):
            return 'absent'
        if self.root:
            return 'skipped'
        self.ctx.run(['sh', '-c', 'timeout 60 /bin/sh %s sync </dev/null >/dev/null 2>&1 &' % self.GLUI_SH], timeout=5)
        return 'bg'

    def glui_set(self, on):
        """a12-111 glui: homensai-ov-glui.sh apply | remove (apply itself removes when the page setting gl_ui is 0)."""
        return self.glui_run('apply' if on else 'remove')

    def glui_run(self, op):
        """op = apply | remove | sync -> the helper's last word ('installed' | 'same' | 'failed' | 'removed' | 'absent'), 'absent'
        without the helper, 'skipped' under a test root, 'error' for anything else (never raises: the setting is saved anyway)."""
        src = self.root + self.GLUI_SH
        if not os.path.exists(src):
            return 'absent'
        if self.root:
            return 'skipped'
        rc, out, _ = self.ctx.run(['/bin/sh', src, op], timeout=60)
        words = (out or '').split()
        return words[-1] if rc == 0 and words and words[-1] in self.GLUI_WORDS else 'error'

    def upghook_set(self, on):
        """a12-108 fw: the firmware-upgrade hook installed (0644: sourced, never run) or removed -> 'installed' | 'removed' | 'absent' | 'error'."""
        src, dst = self.root + self.UPG_SRC, self.root + self.UPG_DST
        try:
            if on:
                if not os.path.exists(src):
                    return 'absent'
                with open(src, 'rb') as f:
                    data = f.read()
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                ov_exec.write_bytes(dst, data, True, 0o644)
                return 'installed'
            if not os.path.exists(dst):
                return 'absent'
            os.remove(dst)
            return 'removed'
        except OSError:
            return 'error'

    def cron_set(self, on):
        """-> 'service' (on: the watchdog is the procd instance of the module service, nothing is written) | 'removed' (an old own
        cron line was taken out) | 'absent' | 'error'. Never writes /etc/crontabs/root, never restarts cron unless it removed our line."""
        path = self.root + self.CRON_FILE
        try:
            try:
                with open(path, 'rb') as f:
                    lines = f.read().split(b'\n')
            except FileNotFoundError:
                return 'service' if on else 'absent'
            if lines and lines[-1] == b'':
                lines.pop()
            mark = self.CRON_MARK.encode()
            keep = [x for x in lines if mark not in x]
            if keep == lines:
                return 'service' if on else 'absent'
            if keep:
                ov_exec.write_bytes(path, b''.join(x + b'\n' for x in keep), True, 0o600)  # a12-103 flash: synced before the rename
            else:
                os.remove(path)
            if not self.root:
                self.ctx.run(['/etc/init.d/cron', 'restart'])
            return 'removed'
        except OSError:
            return 'error'

    def hotplug_set(self, on):
        """The NTP hotplug (<ram>/clock-synced) -> /etc/hotplug.d/ntp/90-homensai-ov, or removed."""
        src, dst = self.root + self.NTP_SRC, self.root + self.NTP_DST
        try:
            if on:
                if not os.path.exists(src):
                    return 'absent'
                with open(src, 'rb') as f:
                    data = f.read()
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                ov_exec.write_bytes(dst, data, True, 0o644)  # a12-103 flash: synced before the rename
                return 'installed'
            if not os.path.exists(dst):
                return 'absent'
            os.remove(dst)
            return 'removed'
        except OSError:
            return 'error'

    def service_refresh(self):
        """F80-3: /etc/init.d/homensai-ov is a COPY made at the confirmation; a package upgrade never touched it (the old init script ran
        on for ever). The running module brings an installed copy up to the package's file (atomic; used at the next service start);
        a half-written package file is never copied. -> 'refreshed' | 'same' | 'absent' | 'error'."""
        src, dst = self.root + self.SERVICE_SRC, self.root + self.SERVICE_DST
        try:
            if not (os.path.exists(src) and os.path.exists(dst)):
                return 'absent'
            with open(src, 'rb') as f:
                data = f.read()
            with open(dst, 'rb') as f:
                old = f.read()
            if data == old:
                return 'same'
            if not data.startswith(b'#!/bin/sh /etc/rc.common') or b'stop_service()' not in data or not data.endswith(b'}\n'):
                return 'error'
            ov_exec.write_bytes(dst, data, True, 0o755)  # a12-103 flash: synced before the rename (an empty init script = no boot block)
            return 'refreshed'
        except OSError:
            return 'error'

    def service_set(self, on, nostop=False):
        """Install / remove the boot service under self.root ('' on the router). -> 'installed' | 'removed' | 'absent' |
        'error'. On the router the rc.d link is made by the init script itself (`enable` / `disable`)."""
        src, dst = self.root + self.SERVICE_SRC, self.root + self.SERVICE_DST
        try:
            if on:
                if not os.path.exists(src):
                    return 'absent'
                with open(src, 'rb') as f:
                    data = f.read()
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                ov_exec.write_bytes(dst, data, True, 0o755)  # a12-103 flash: synced before the rename
                if not self.root:
                    self.ctx.run([dst, 'enable'])
                return 'installed'
            if not os.path.exists(dst):
                return 'absent'
            if not self.root:
                if not nostop:  # a13-137: the retiring daemon never stops itself (procd takes the instance out after)
                    self.ctx.run([dst, 'stop'])  # owner 23.11: the watchdog instance of the service goes with it
                self.ctx.run([dst, 'disable'])
            os.remove(dst)
            return 'removed'
        except OSError:
            return 'error'

    RC_D = '/etc/rc.d'

    def service_ensure(self, action):
        """a12-111 rc4c W1 (stand rc3 02.12: a same-version reinstall removed the boot service, the consent came back from a copy, the
        enable started an absent service, waited 120 s and rolled back, VPN-OWN-137): the enable of an ACCEPTED install (mode_allowed ok,
        checked by the caller) first makes sure the boot service exists and is enabled, exactly like `mode confirm` (service_set + the
        extras) - this is not a new acceptance, it only reinstalls the service of the accepted one -> VPN-OWN-698. Cannot be installed
        -> VPN-OWN-699 at once (nothing touched, no wait, no rollback). -> None (go on) | the refusal code.
        No package service file (a test layout; on the router the file comes with the very package this program runs from): nothing
        to ensure - the enable goes on as before."""
        src, dst = self.root + self.SERVICE_SRC, self.root + self.SERVICE_DST
        if os.path.exists(dst):
            if not self.root and not any(n.endswith('homensai-ov') and n.startswith('S') for n in self._ls(self.RC_D)):
                self.ctx.run([dst, 'enable'])  # the copy is there, its autostart link is not
                self.say(C('OWN-SERVICE-REINSTALLED'), [['service', 'enabled'], ['action', action]])
            return None
        if not os.path.exists(src):
            return None
        svc = self.service_set(True)
        if svc != 'installed':
            return self.say(C('OWN-SERVICE-MISSING'), [['service', svc], ['action', action]])
        # rc5 (critic B2 LOW-2): the GL page note in the background - enable_check answers the button at once (never up to 60 s of
        # nginx under the module lock)
        self.say(C('OWN-SERVICE-REINSTALLED'), [['service', svc], ['action', action]] + self.extras_set(True, glui_bg=True))
        return None

    @staticmethod
    def _ls(path):
        try:
            return os.listdir(path)
        except OSError:
            return []

    def store_status(self, model):
        st = model.get('store') if isinstance(model.get('store'), dict) else {}
        rf = ov_exec.read_json(self.r('refresh.json'))
        sy = ov_exec.read_json(self.r('gl-sync.json'))
        return {'how': st.get('how'), 't': st.get('t'), 'servers': len(model.get('servers') or []),
                'tunnels': len(model.get('tunnels') or []) + len(model.get('openvpn') or []),
                'lists': len([c for c in model.get('channels') or [] if isinstance(c.get('targets'), dict)
                              and isinstance(c['targets'].get('gl_list'), str) and c['targets'].get('list') != c['targets']['gl_list']]),
                'gl_sync': self.settings['gl_sync'], 'refresh': rf if isinstance(rf, dict) else None,
                'last_sync': sy.get('key') if isinstance(sy, dict) and sy.get('key') in ('same', 'empty') else (
                    'diff' if isinstance(sy, dict) and sy.get('key') else None)}

    EV_LINE = re.compile(r'^(\d+(?:\.\d+)?) (VPN-OWN-\d+)(?: (.*))?$')

    JOURNAL_FILES = ('events.log.4', 'events.log.3', 'events.log.2', 'events.log.1', 'events.log')
    JOURNAL_MAX = 3 * 1024 * 1024  # of each file: the newest part

    def journal_stick_lines(self):
        """a12-119: the lines of the event log copy on the USB stick (<usb-mirror.json base>/events.log and its rotated copies), or None without a
        stick. Never a link (O_NOFOLLOW), a regular file only, at most JOURNAL_MAX of each; only lines that are events are ever shown (ov_jview)."""
        m = ov_exec.read_json(self.r('usb-mirror.json'))
        base = m.get('base') if isinstance(m, dict) else None
        if not isinstance(base, str) or not base.startswith('/mnt/') or not ov_usb.path_ok(base):
            return None
        out, got = [], False
        for name in self.JOURNAL_FILES:
            try:
                fd = os.open(base + '/' + name, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
            except OSError:
                continue
            try:
                st = os.fstat(fd)
                if not stat.S_ISREG(st.st_mode):
                    continue
                cut = max(0, st.st_size - self.JOURNAL_MAX)
                if cut:
                    os.lseek(fd, cut, 0)
                data = b''
                while len(data) < self.JOURNAL_MAX + 65536:
                    chunk = os.read(fd, 65536)
                    if not chunk:
                        break
                    data += chunk
            except OSError:
                continue
            finally:
                os.close(fd)
            lines = data.decode('utf-8', 'replace').split('\n')
            out += lines[1:] if cut else lines
            got = True
        return out if got else None

    def journal_ram_lines(self):
        """The same lines from the RAM log (uptime only there): the wall time = now - (uptime now - uptime of the line)."""
        now_m, now_w = self.ctx.clock(), self.ctx.wall()
        out = []
        for name in ('events.log.1', 'events.log'):
            try:
                with open(self.r(name), 'rb') as f:
                    lines = f.read().decode('utf-8', 'replace').split('\n')
            except OSError:
                continue
            for ln in lines:
                m = self.EV_LINE.match(ln)
                if m:
                    out.append('%d %s %s%s' % (int(now_w - (now_m - float(m.group(1)))), m.group(1), m.group(2), (' ' + m.group(3)) if m.group(3) else ''))
        return out

    def journal_view(self, req):
        """Action 'journal_get' (read only): the journal by time {period: 6h | 1d | 3d | 7d | 10d, until: wall | null, limit} -> the rows newest first (probe
        runs collapsed), the source (usb | ram), the depth that is stored. a12-119 (owner 03.12)."""
        req = req if isinstance(req, dict) else {}
        if not self.clock_synced():
            return {'done': False, 'why': 'clock', 'rows': []}
        wall = int(self.ctx.wall())
        period = req.get('period') if req.get('period') in ov_jview.PERIODS else '6h'
        until = req.get('until') if isinstance(req.get('until'), int) and not isinstance(req.get('until'), bool) else None
        lines = self.journal_stick_lines()
        source = 'usb'
        if lines is None:
            lines, source = self.journal_ram_lines(), 'ram'
        before = req.get('before')  # a13-137 O7: the stable id cursor (the rows of one second never fall between two pages)
        before = before if isinstance(before, str) and len(before.encode('utf-8')) <= 80 else None
        r = ov_jview.select(lines, wall - ov_jview.period_s(period), until, req.get('limit') if isinstance(req.get('limit'), int) else 200,
                            before, 'up' if source == 'ram' else 'wup')
        return {'done': True, 'source': source, 'period': period, 'now': wall, 'since': wall - ov_jview.period_s(period), 'oldest': r['oldest'],
                'rows': r['rows'], 'more_before': r['more_before'], 'cursor': r.get('cursor')}

    def events_tail(self, n):
        """owner 25.11: the last `n` event lines -> [[uptime s, code, fields]] (RAM files). Fable a1280 H1: the lines that are no event
        go first, then the last n; events.log.1 (the rotated file) fills the rest. At most EVENTS_MAX of each file is read; a window that
        starts inside the file drops its first line (L4: it may be cut inside its time stamp)."""
        out = []
        for name in ('events.log', 'events.log.1'):
            try:
                with open(self.r(name), 'rb') as f:
                    f.seek(0, 2)
                    at = max(0, f.tell() - EVENTS_MAX)
                    f.seek(at)
                    lines = f.read().decode('utf-8', 'replace').split('\n')[1 if at else 0:]
            except OSError:
                continue
            ev = [[float(m.group(1)), m.group(2), (m.group(3) or '')[:200]] for m in map(self.EV_LINE.match, lines) if m]
            out = ev[-(n - len(out)):] + out
            if len(out) >= n:
                break
        return out

    def cmd_status(self):
        self._status_only = True  # a72c B7: the status shows the detected backend, it never detects
        try:
            return self._cmd_status()
        finally:
            self._status_only = False

    def _cmd_status(self):
        st = self.status_table()
        self.out(json.dumps(st, sort_keys=True))
        return st['code']

    def status_kernel(self, model):
        """a13-137: the kernel this daemon read in this tick (younger than STATE_KERNEL_AGE s) is reused by the state; else it is read."""
        kl, kt = getattr(self, '_klast', None), getattr(self, '_klast_t', None)
        if self._status_only and self._daemon and kl is not None and _numv(kt) and self.ctx.clock() - kt < self.STATE_KERNEL_AGE and \
                getattr(self, '_klast_key', None) == self.kernel_key(model):  # Nano D9: the same model only
            return kl
        return self.kernel(model)

    def status_table(self):
        """a13-137: the status object (the `detail` of the state; ownvpn_status for the older callers)."""
        if not self._daemon:  # Nano a72-4 X1: the status is a one-shot process - it reads the product Settings itself, like the daemon does
            self.product_apply(True)
        model = self.model() or {'servers': [], 'channels': [], 'tunnels': [], 'identities': []}
        # a95 F94-11: a copy with OpenVPN only is read too (status.guard was «unknown» while the mode ran on OpenVPN)
        k = self.status_kernel(model) if model.get('tunnels') or model.get('openvpn') else {'observed': None, 'leak_packets': None}
        chans = []
        ov = ov_exec.read_json(self.r('ovpn.json'))
        ov = ov if isinstance(ov, dict) else {}
        for c in model.get('channels', []):
            if ov_mode.is_ovpn(model, c['active']):  # stage Б: an OpenVPN carrier (device/host from the executor)
                x = ov.get(c['active']) if isinstance(ov.get(c['active']), dict) else {}
                chans.append({'channel': c['id'], 'role': c['role'], 'tunnel': c['active'], 'dev': x.get('dev'),
                              'server': None, 'host': x.get('host'), 'port': None, 'kind': 'ovpn'})
                continue
            t = next((x for x in model['tunnels'] if x['id'] == c['active']), None)
            s = next((x for x in model['servers'] if t is not None and x['id'] == t['active']), None)
            if t is None or s is None:  # a12-73 (stand -72e: the status crashed, the RPC fell back): shown, never a crash
                chans.append({'channel': c['id'], 'role': c['role'], 'tunnel': c['active'], 'dev': (t or {}).get('dev'),
                              'server': None, 'host': None, 'port': None})
                continue
            chans.append({'channel': c['id'], 'role': c['role'], 'tunnel': t['id'], 'dev': t['dev'], 'server': s['id'],
                          'host': s['host'], 'port': s['port']})
        jr = ov_exec.read_json(self.r('journal.json'))
        ctl = ov_exec.read_json(self.r('ctl.json'))
        cs = ov_ctl.prune(ctl if isinstance(ctl, dict) else {}, self.ctx.clock(), self.ctl_cfg())
        tunnels = []
        for t in model.get('tunnels', []):  # Ф2 (C-3 / N3): the probe statistics of every tunnel, one call
            x = cs['stats'].get(t['id']) or {}
            tunnels.append({'tunnel': t['id'], 'dev': t['dev'], 'server': t['active'], 'cost': t.get('cost', 0),
                            'loss': ov_ctl.loss(cs, t['id']), 'rtt': x.get('rtt'), 'fails': cs['fails'].get(t['id'], 0),
                            'ok_since': x.get('ok_since'), 'provider': ov_prov.provider_of_tunnel(model, t['id'])})  # a13-119: the page names the provider of a WireGuard tunnel
        lanes = []
        fol = self.follow_read()  # a13-128
        lr = self.lanes_read(model) if model.get('channels') else {}
        lc = self.lanes_cfg(model) if model.get('channels') else {}
        for c in model.get('channels', []):  # Ф3: every lane - tunnel, server, country, character, targets
            if c['role'] != 'lane':
                continue
            # a12-73 (stand -72e: lane c3 carried by OpenVPN v2 crashed the status of the Lua RPC and of its Python fallback): a lane
            # on an OpenVPN member (device/host from the executor) or with no known tunnel is shown, never a crash
            t = next((x for x in model['tunnels'] if x['id'] == c['active']), None) or {'id': c['active'], 'dev': None}
            sv = next((x for x in model['servers'] if x['id'] == t.get('active')), None) or {'id': None}
            if ov_mode.is_ovpn(model, c['active']):
                ox = ov.get(c['active']) if isinstance(ov.get(c['active']), dict) else {}
                t = dict(t, dev=ox.get('dev'))
            name = c['targets']['set']
            x = lr.get(name) or {}
            lanes.append({'channel': c['id'], 'set': name, 'name': c.get('label') or name, 'enabled': ov_model.lane_on(c), 'tunnel': t['id'], 'dev': t['dev'], 'server': sv['id'],
                          'country': sv.get('country'), 'home': t.get('countries'), 'character': lc[name]['character'],
                          'other_country': lc[name]['other_country'], 'other_protocol': lc[name]['other_protocol'],
                          'nets': len(x.get('nets') or []),
                          'domains': len(x.get('domains') or []), 'refused': x.get('refused_n', 0),
                          'pending': cs['pending'].get(t['id']),
                          'follow': {'via': fol[c['id']]['via'], 'dev': fol[c['id']]['dev']} if c['id'] in fol else None})  # a13-128: rides the pair's carrier now
        lst = ov_exec.read_json(self.r('lanedns.stat'))
        # owner 23.11: how fresh the background check of the spare servers is, per server: alive / dead and how long ago
        wm = cs.get('warm') or {}
        now = self.ctx.clock()
        fresh = min(900, max(120, self.settings['warm_fresh']))  # the window of ov_ctl._wcfg
        warm = {}
        for sid in sorted(set(wm.get('ok') or {}) | set(wm.get('fail') or {})):
            sv = next((x for x in model.get('servers', []) if x['id'] == sid), None)
            ok_t, bad_t = (wm.get('ok') or {}).get(sid), (wm.get('fail') or {}).get(sid)
            alive = ok_t is not None and (bad_t is None or ok_t >= bad_t)  # the later answer counts
            at = ok_t if alive else bad_t
            warm[sid] = {'state': 'alive' if alive else 'dead', 'ago': max(0, round(now - at)),
                         'fresh': 0 <= now - at <= fresh, 'host': sv.get('host') if sv else None,
                         'country': sv.get('country') if sv else None,
                         'tunnel': next((t['id'] for t in model.get('tunnels', []) if sid in (t.get('servers') or [])), None)}
        hf = ov_exec.read_json(self.r('health.json'))
        en = ov_exec.read_json(self.r('enable.json'))
        rs = ov_exec.read_json(self.r('restore.json'))  # a12-72e FIX Н4: the last result of «Вернуть управление GL»
        glf = self.gl_failover()  # owner 23.11: read once per status
        glbk = self.gl_backup_read()  # a12-72e: what was taken from GL and whether it is still off (A81-08: the first good copy)
        gtk = None
        if glbk is not None and self.mode() in ('on', 'enabling', 'restoring'):
            ht = ov_exec.read_json(self.r('gl-takeover.json'))
            ht = ht if isinstance(ht, dict) else {}
            # F84-06: the copy as the module uses it (a copy of an older build too) and the healer's last read of GL's VPN family
            gb = self._full(glbk, take=self.gl_vpn_present())
            gf = self.gl_facts()
            if ov_plan.gl_full(gb) and 'family' in ht:
                gf['full'] = ht.get('family') if isinstance(ht.get('family'), dict) else None
            gtk = {'taken': ov_plan.gl_taken(gb), 'state': ov_plan.gl_take_state(gb, gf),
                   'healed': ht.get('healed') if isinstance(ht.get('healed'), dict) else {},
                   'failed': ht.get('failed') if isinstance(ht.get('failed'), list) else []}
        glb = self._glw0 if self._glw0 is not None else (ov_exec.read_json(self.r('gl-profiles.json')) or {}).get('profiles')  # the baseline of the daemon
        # owner 25.11 («данные из единого источника»): with «Наш VPN» the page's Channels / Servers / Journal show the module's own data -
        # the server list of the copy (id, host, country, its tunnel) and the last events of events.log (uptime s, code, fields)
        # a12-82 (the page's one information module, read only): the display name of a server (the owner's label, else the GL name)
        srv = [{'id': s['id'], 'name': s.get('label') or s.get('name'), 'host': s.get('host'), 'country': s.get('country'), 'usable': s.get('usable') is not False,
                'tunnel': next((t['id'] for t in model.get('tunnels', []) if s['id'] in (t.get('servers') or [])), None)}
               for s in model.get('servers', []) if isinstance(s, dict) and isinstance(s.get('id'), str)]
        evs = self.events_tail(40)
        st = {'code': C('OWN-PLAN-NOOP'), 'mode': self.mode(), 'fw': self.fw_backend(), 'dns_ct': self._ct,  # a12-86: VPN-OWN-300 when False
              'flash_ro': self.flash_ro_view(),  # a12-107: the read-only flash (VPN-OWN-388): None = writable
              'channels': chans, 'tunnels': tunnels,
              'wan': cs['wan'], 'bridge': cs.get('bridge'),  # owner 25.11: the bridge {from, since} while it carries the LAN
              'lanes': lanes, 'lanedns': lst if isinstance(lst, dict) and self._lanedns_pid() else None,
              'doh_warning': any(l['domains'] for l in lanes), 'pending': cs['pending'],
              'blocked': cs['blocked'], 'strikes': cs['strikes'], 'dns': bool(self._pid_alive()),
              'journal': jr['journal'] if isinstance(jr, dict) else None, 'leak_packets': k.get('leak_packets'),
              # a12-94 B-06 (review -93): the page claims «LAN always through VPN» / «IPv6 closed» only when the firewall really holds our table
              'guard': status_guard(k, self.fw_backend()),
              'ctl': ctl,
              # stage A: clock / health / account / settings state
              'clock_synced': self.clock_synced(), 'settings_bad': self.settings_bad,
              'health': (hf.get('h') or {}).get('peers') if isinstance(hf, dict) else None,
              'check': cs['check'], 'cool': cs['cool'], 'silent': cs['silent'], 'prob': cs['prob'],
              # stage Б: the product setting and the OpenVPN members (hot reserve / carrier, host pauses with the code)
              'full_control': {'setting': self.settings['full_control'], 'consent': self.settings['full_control_consent'],
                               'warning_version': ov_mode.WARNING_VERSION, 'allowed': self.mode_allowed()['ok'],
                               'code': self.mode_allowed()['code'], 'off_pending': self.off_pending(),  # a94 B2
                               'off_result': self.off_result()},  # a95 F94-01: an off that did not finish (code + cause)
              'ovpn': ov,
              # owner 23.11: GL's own switching scripts (read only) and whether GL's profile files changed since the daemon started
              'gl_failover': dict(glf, changed=glb is not None and glf['profiles'] is not None and glf['profiles'] != glb),
              # a12-72e: the GL items the mode took ('off' = still off, 'gl' = GL has it back and the healer takes it again)
              'gl_takeover': gtk,
              # 23.11 (2): the settings of the golden rule (what the next start of the mode will use) and the freshness of the
              # background check of the spare servers
              'settings': dict({k: self.settings[k] for k in self.PAGE_ONOFF + self.PAGE_NUM}, bridge=self.settings['bridge'], test=self.settings['test'],  # a12-110 integ
                               hold_gl=self.settings['hold_gl'], direct_ifaces=list(self.settings['direct_ifaces'] or []),
                               net_mode=dict(self.settings['net_mode'] or {}),  # a12-107
                               usb_logs=ov_usb.setting(self.settings['usb_logs']),  # a12-107 usb
                               usb_state=ov_usb.rec_setting(self.settings.get('usb_state')),  # a12-108 (e)
                               usb_warn_new=ov_usb.warn_setting(self.settings.get('usb_warn_new')),  # 30.11 (a12-110)
                               news=1 if self.news_on() else 0, news_channel=self.news_channel(),  # a12-110 news
                               gl_ui=0 if self.settings.get('gl_ui') == 0 else 1,  # a12-111 glui
                               nord_keys=1 if ov_nordkeys.on(self.settings.get('nord_keys')) else 0,  # a12-111 nordkeys
                               glog=ov_glog.on(self.settings.get('glog')),  # a12-111 glog
                               glog_flash=ov_glog.flash_mode(self.settings.get('glog_flash')),
                               glog_flash_mb=ov_glog.setting(self.settings.get('glog_flash_mb'), ov_glog.FLASH_MB),
                               glog_usb_mb=ov_glog.setting(self.settings.get('glog_usb_mb'), ov_glog.USB_MB),
                               glog_flash_hours=ov_glog.setting(self.settings.get('glog_flash_hours'), ov_glog.FLASH_HOURS),
                               glog_flash_hours_nostick=ov_glog.setting(self.settings.get('glog_flash_hours_nostick'), ov_glog.NOSTICK_HOURS),
                               glog_usb_days=ov_glog.setting(self.settings.get('glog_usb_days'), ov_glog.USB_DAYS),
                               flash_rated_cycles=ov_wear.rated(self.settings.get('flash_rated_cycles')),  # a12-111 wear
                               stops=S.conf(self.settings),  # a12-83: the page «Остановки» (master + the per-rule flags)
                               stops_now=stops_now(self.settings),  # a94 B5: what each rule acts with now
                               # a12-82: the account's OpenVPN login values (the page «Настройки», section OpenVPN)
                               **ov_ovpn.page_view(self.settings['ovpn'])),
              # a12-82 (read only, the page's lines table): «Держать страну» of every channel that has it set (ov_model.hold_of)
              'holds': status_holds(model),
              # a12-82 (read only, the page's server lists): the OpenVPN hosts of the copy (they are not in `servers`)
              'hosts': status_hosts(model),
              'hold': self.hold_view(),
              # a12-107: every LAN-side network of GL and its path (vpn | direct | block; br-lan fixed) - the page's network rows
              'nets': self.net_plan()['nets'],
              'logs': self.core_logs(),  # a12-107 usb: where the logs go; a12-108: from the published core snapshot (one source)
              'core': self.core_view(),  # a12-108 «одно ядро данных»: the daemon's published snapshot, verbatim
              'glog': self.glog_view(),  # a12-111 glog: the state journal (settings, the flash writer, the stick copier)
              'flash_wear': self.wear_view(),  # a12-111 wear: the router flash wear (UBI erase counters; an estimate)
              # a12-111 (owner 30.11 ~19:05, BACKLOG-110 item 27): the time without internet per bridge position (ov_estim; the page shows it
              # at the bridge switch): the pair's hosts / servers, the account's login rules, the router's own statistics or the measured defaults
              'bridge_est': ov_estim.estimate(model, self.settings, self.trans_read()),
              # a12-111 item 31: which provider is the main one / the reserve and the reserve's readiness (ov_servers.providers_view)
              'providers': ov_servers.providers_view(model, {'mode': self.mode(), 'now': now, 'cfg': self.ctl_cfg(),
                                                             'prov': ctl.get('prov') if isinstance(ctl, dict) else None, 'prov_cfg': self.settings}),
              # a12-111 rc2 indicators (owner 01.12 ~17:15, «Главная › Режимы и настройки»): the OpenVPN sessions per account «нужно N /
              # разрешено M» as the daemon wrote them (ovpn_need: <ram>/ovpn-need.json {member: {need, allowed, wait}}; None = not written yet)
              'ovpn_need': _dict_or_none(ov_exec.read_json(self.r('ovpn-need.json'))),  # a damaged file (False) = None, as in the twin
              'stick': ov_stick.status(self),  # a12-111: the trust mode, the PIN state, the history of the sticks (the page «Флешка»)
              # a12-108 fw: the last firmware compatibility check (the page's red banner when the firmware is not verified)
              'fwcompat': self.fw_view(),
              # a12-110 news: {on, n (the fetch counter: the page reads news_get when it moves), due (the page may ask for a fetch)}
              'news': self.news_brief(),
              # owner 23.11: what the daemon takes from the product's settings (return policy, walk order) and what it runs with
              'product': {'applied': self._prod, 'return_primary': self.settings['return_primary'],
                          'return_after': self.settings['return_after'], 'server_order': self.settings['server_order'],
                          'block_steps': self.settings['block_steps']},
              'warm': warm, 'servers': srv, 'events': evs, 'clock': round(now, 3),
              # part 5: the last result of the «enable» button (VPN-OWN-135 while `start` runs)
              'enable': self.enable_view(en),  # a12-89 F88-03: a broken wait = VPN-OWN-313
              # a12-72e FIX Н4: the last result of «Вернуть управление GL» (VPN-OWN-163 while `restore-bg` runs)
              'restore': rs if isinstance(rs, dict) else None,
              # a12-73: the stop module - the master switch, the rules switched off, the last stops / overrides with their rule
              'stops': dict(S.summary(self.settings), last=ov_exec.read_json(self.r('stops.json')) or []),
              # -73 indep: the module's own copy of the GL data (what it runs from) and the last «Обновить из GL» / comparison
              'store': self.store_status(model),
              'edit_rev': ov_import.own_rev(model),  # a12-82: the transition statistics (count, average, worst, last per kind)
              'transitions': ov_tlog.merge(ov_trans.rows(self.trans_read(), int(self.ctx.wall())), self.tlog_read(), self.ctx.boot_id(), self.trans_read().get('since'))}  # E82-08: + the 24 h summary  # a12-81: the page «Servers and lines» reads its data again when it changed
        ov_shadowd.status(self, st)  # a12-111 shadow
        ov_ovprobed.status(self, st, model)  # a12-111 ovprobe: the lamp «отвечает / молчит» per OpenVPN host + the settings rows
        ov_tline.status(self, st)  # a12-112 stats: st['timeline'] (the 24-hour histogram of «Статистика»)
        ov_traffic.status(self, st)  # a12-117 stats: st['traffic'] (the 24-hour traffic and speed)
        ov_autopool.status(self, st, model)  # a12-111 nordpool: st['autopool'] {on, n_by_proto_city, last_refresh_ago, last_error_code} + rows
        if isinstance(st.get('settings'), dict):  # a12-111 rc4: the DNS watchdog switch (the page «DNS-сторож»)
            st['settings']['dns_watch'] = 0 if self.settings.get('dns_watch') == 0 else 1
        try:  # integ -111: st['netloss'] {day, week, last} of the internet-loss recorder (absent = no file: «нет данных»)
            nl = ov_netlog.status_view(ov_exec.read_json(self.r(ov_netlog.FILE)), ov_exec.read_json(self.p(ov_netlog.HIST_FILE)),
                                       self.ctx.wall())
        except (OSError, ValueError, TypeError, KeyError):
            nl = None
        if nl is not None:
            st['netloss'] = nl
        return st

    # a13-137 «ЕДИНОЕ ЯДРО ДАННЫХ» (owner 12.12): the daemon builds the ONE state (ov_state) once per state tick and writes it to RAM whole
    # (atomic rename); the rpc ownvpn_state gives the file back with its age (ov_state.serve) and writes nothing.
    STATE_FILE = 'core-state.json'  # NOT state.json: that is the APPLIED plan (routing)
    STATE_KERNEL_AGE = 10

    def state_inputs(self, st, model, source):
        chans = [{'id': c.get('id'), 'role': c.get('role'), 'active': c.get('active'),
                  'members': c.get('members') if c.get('members') is not None else []}
                 for c in model.get('channels') or [] if isinstance(c, dict)]
        ovh, seen = [], set()
        for e in ov_import.ov_entries(model):
            for s in ov_import.ov_hosts(e):
                if isinstance(s.get('id'), str) and s['id'] not in seen:
                    seen.add(s['id'])
                    ovh.append({'id': s['id'], 'entry': e.get('id'), 'name': s.get('label') if s.get('label') is not None else s.get('name'),
                                'host': s.get('host'), 'port': s.get('port'), 'proto': s.get('proto'), 'country': s.get('country'),
                                'enabled': ov_ovprof.on(s)})
        prov = {}
        for sec in ('tunnels', 'openvpn'):
            for t in model.get(sec) or []:
                if isinstance(t, dict) and isinstance(t.get('id'), str):
                    try:
                        pn = ov_prov.provider_of_tunnel(model, t['id'])
                    except Exception:  # noqa: BLE001 - a provider name never stops the state
                        pn = None
                    if pn is not None:
                        prov[t['id']] = pn
        ps = ov_exec.read_json(self.r(ov_ovprobed.FILE))
        try:
            jt = ov_jview.select(self.journal_ram_lines(), None, None, ov_state.TAIL, None, 'up')['rows']
        except Exception:  # noqa: BLE001
            jt = []
        cls = {}
        for r in jt:
            row = ov_codes.CODES.get(r[1])
            if row:
                cls[r[1]] = row.get('class')
        try:
            nv = self.news_view()
        except Exception:  # noqa: BLE001
            nv = None
        w = self.ctx.wall()
        return {'st': st, 'chans': chans, 'ovh': ovh,
                'probe': {'hosts': ps['hosts'] if isinstance(ps, dict) and isinstance(ps.get('hosts'), dict) else {}},
                'loss': ov_lossd.read(self), 'loss_stale': ov_loss.stale_s(ov_loss.every(self.settings.get('loss_every'))), 'prov': prov,
                'jtail': jt, 'cls': cls, 'news': nv, 'now': self.ctx.clock(), 'wall': w if _numv(w) and w > 0 else None,
                'ready': ov_exec.read_json(self.r('ready.json')),  # a13-137 stage 5: the readiness map (ov_online.view)
                'synced': self.clock_synced() is True,
                'meta': {'seq': getattr(self, '_state_seq', 0), 'boot': self.ctx.boot_id(), 'pid': os.getpid(), 'tick_s': ov_state.TICK_S,
                         'source': source}}

    def state_build(self, source):
        model = self.model() or {'servers': [], 'channels': [], 'tunnels': [], 'identities': []}
        st = self.status_table()
        return ov_state.build(self.state_inputs(st, model, source))

    @staticmethod
    def state_sig(core):
        """a13-137 F15 (review N-7): the cheap change signature of this loop's snapshot (core_build): the mode, the WAN, the bridge, the
        carriers and servers of every channel and tunnel, the open transitions and the last code said - a change publishes the state at
        once (MIN_GAP apart), otherwise the heavy build (status_table + the journal + the news) runs every TICK_S only. Lua twin: App.state_sig"""
        if not isinstance(core, dict):
            return None
        ch = ';'.join('%s:%s:%s' % (c.get('id'), c.get('carrier'), c.get('server')) for c in core.get('channels') or [] if isinstance(c, dict))
        tu = ';'.join('%s:%s' % (t.get('id'), t.get('server')) for t in core.get('tunnels') or [] if isinstance(t, dict))
        return '|'.join([str(core.get('mode')), str(core.get('wan')), str(core.get('bridge')), ch, tu,
                         ','.join(str(x) for x in core.get('trans') or []), str(core.get('last'))])

    def state_publish(self, force=False, sig=None):
        """a13-137 F15 (review N-7): the state is written at most every MIN_GAP s, and between TICK_S writes only when the loop's signature
        changed (sig, state_sig) - before: every loop once MIN_GAP passed (~3 s, status_table each time). force = at once."""
        now = self.ctx.clock()
        last = getattr(self, '_state_t', None)
        if not force and last is not None and 0 <= now - last:
            if now - last < ov_state.MIN_GAP:
                return None
            if now - last < ov_state.TICK_S and (sig is None or sig == getattr(self, '_state_sig', None)):
                return None
        self._state_t = now
        if sig is not None:
            self._state_sig = sig
        try:
            self._state_seq = getattr(self, '_state_seq', 0) + 1
            was = self._status_only
            self._status_only = True  # the status part only reads
            try:
                s = self.state_build('daemon')
            finally:
                self._status_only = was
            ov_exec.write_json(self.r(self.STATE_FILE), s, sync=False)
            return True
        except Exception as e:  # noqa: BLE001 - the state never stops the daemon
            self._state_sig = None  # a13-137 (Nano a137fix X2): a failed write is no publication - the next loop past MIN_GAP writes again
            self.usb_internal('state', e)
            return False

    def state_daemon_alive(self):
        """The pid the daemon wrote is a live module daemon (daemon_alive: its cmdline, never a reused pid)."""
        return self.daemon_alive(ov_exec.read_json(self.r('daemon.pid')))

    def state_rpc(self, req):
        """The rpc method ownvpn_state (read ACL): the written state + age_s (ov_state.serve); part = journal | servers | lane:<set> | news |
        shadow: the longer reads of the same module (read only). Nothing is written here: the mode off (no daemon) answers a state built
        now, read only."""
        req = req if isinstance(req, dict) else {}
        was = self._status_only
        self._status_only = True
        try:
            return self._state_rpc(req)
        finally:
            self._status_only = was  # Nano D8: the read's fast path never outlives this call (fw_backend / the kernel cache)

    def _state_rpc(self, req):
        part = req.get('part') if isinstance(req.get('part'), str) else ''
        if part == 'journal':
            return self.journal_view(req)
        if part == 'servers':
            return self.servers_view()
        if part == 'news':
            return {'done': True, 'code': None, 'why': None, 'news': self.news_view()}
        if part == 'shadow':
            return ov_shadowd.get(self)
        if part.startswith('lane:'):
            v = self.lane_view(part[5:])
            if v is None:
                return {'done': False, 'code': C('OWN-LANE-LIST-REFUSED'), 'why': 'lane', 'lane': None}
            v.pop('targets', None)
            return {'done': True, 'code': None, 'why': None, 'lane': v}
        mode = self.mode()
        alive = self.state_daemon_alive()
        s = ov_exec.read_json(self.r(self.STATE_FILE))
        s = s if isinstance(s, dict) else None
        boot = self.ctx.boot_id()
        # a13-137 F6 (review C6 / P2): the mode off without a daemon = the state built NOW, always - a file the daemon left behind (its last
        # «on», then «no fresh data» forever) is never served for it
        if not alive and mode not in ('on', 'enabling', 'restoring'):
            self._state_ro = True  # the mode is off: no daemon writes a state; this one is built now and written nowhere
            try:
                s = self.state_build('rpc')
            except Exception:  # noqa: BLE001 - the old file (or none) is served with its age
                pass
            finally:
                self._state_ro = False
        return ov_state.serve(s, self.ctx.clock(), boot, alive, mode)

    # a13-137 O15: one command entry with a request id - a repeated rid (the Python fallback of a Lua failure, a resent click) never runs twice
    RID_FILE = 'rid.json'
    RID_TTL = 120
    RID_KEEP = 32
    RID_RE = re.compile(r'[^A-Za-z0-9_.:-]')

    def rid_of(self, req):
        rid = req.get('rid') if isinstance(req, dict) else None
        if not isinstance(rid, str) or rid == '' or len(rid) > 64 or self.RID_RE.search(rid):
            return None
        return rid

    def rid_read(self):
        x = ov_exec.read_json(self.r(self.RID_FILE))
        return x if isinstance(x, dict) else {}

    def rid_seen(self, rid):
        x = self.rid_read().get(rid)
        now = self.ctx.clock()
        if not isinstance(x, dict) or not _numv(x.get('t')) or not 0 <= now - x['t'] < self.RID_TTL:
            return None
        return x

    RID_LOCK = 'rid.lock'
    RID_LOCK_WAIT = 3  # s
    RID_LOCK_STALE = 5  # s: a holder this old died (a claim / a put takes milliseconds)

    def rid_lock(self, wait=None):
        """a13-137 F9 (review C9, Nano X1): the short lock of rid.json between the rpc processes (mkdir is atomic) -> True | False (busy).
        Never the module lock: the command itself takes that one. wait = how long to wait (default RID_LOCK_WAIT s)."""
        path = self.r(self.RID_LOCK)
        t0 = self.ctx.clock()
        wait = self.RID_LOCK_WAIT if wait is None else wait
        tok = '%d-%.6f' % (os.getpid(), time.time())
        while True:
            try:
                os.mkdir(path, 0o700)
            except FileExistsError:
                if self._age(path) > self.RID_LOCK_STALE:
                    # R2-5: a dead holder's lock is moved aside atomically (one breaker wins), then removed. R3-5 (Codex 6.3 r3 №5): when
                    # the moved lock turns out young (another breaker took the path in between), it is put back - never a live one lost
                    side = '%s.stale.%s' % (path, tok)
                    try:
                        os.rename(path, side)
                    except OSError:
                        continue
                    if self._age(os.path.join(side, 'owner')) <= self.RID_LOCK_STALE and os.path.exists(os.path.join(side, 'owner')):
                        try:
                            os.rename(side, path)
                        except OSError:
                            # a13-137 R4-5 (Codex 6.3 r4 new №1): the path is taken again - the aside copy never stays as an orphan (its
                            # holder checks its own token at the path before every write, _rid_mine, and stops)
                            self._rid_rmside(side)
                    else:
                        self._rid_rmside(side)
                    continue
                if self.ctx.clock() - t0 >= wait:
                    return False
                self.ctx.sleep(0.05)
                continue
            except OSError:
                return False
            # a13-137 R2-5: the holder's token - rid_unlock removes only its own lock; R3-5: a token not written = no lock (never a claim
            # that can not be released)
            try:
                with open(os.path.join(path, 'owner'), 'w') as f:
                    f.write(tok)
            except OSError:
                try:
                    if os.path.exists(os.path.join(path, 'owner')):
                        os.remove(os.path.join(path, 'owner'))  # a13-137 R5 (Codex 6.3 r5 №5 low): as the Lua twin
                    os.rmdir(path)
                except OSError:
                    pass
                return False
            self._rid_tok = tok
            return True

    @staticmethod
    def _rid_rmside(side):
        try:
            for x in os.listdir(side):
                os.remove(os.path.join(side, x))
            os.rmdir(side)
        except OSError:
            pass

    def _rid_mine(self):
        """a13-137 R4-5 (Codex 6.3 r4 №5): the lock at the path is still this holder's (its token) - checked right before a write of
        rid.json, so a holder whose lock was broken in between never writes over the next holder"""
        try:
            with open(os.path.join(self.r(self.RID_LOCK), 'owner')) as f:
                return f.read() == getattr(self, '_rid_tok', None) and self._rid_tok is not None
        except OSError:
            return False

    def rid_unlock(self):
        """a13-137 R2-5: only the holder's own lock goes (a holder slower than RID_LOCK_STALE never removes the next one's)"""
        path = self.r(self.RID_LOCK)
        try:
            with open(os.path.join(path, 'owner')) as f:
                mine = f.read() == getattr(self, '_rid_tok', None)
        except OSError:
            mine = False
        if mine:
            try:
                os.remove(os.path.join(path, 'owner'))
                os.rmdir(path)
            except OSError:
                pass
        self._rid_tok = None

    def rid_claim(self, rid):
        """a13-137 F9: the check and the claim of rid in ONE step under rid_lock -> True (this call runs it) | False (another call holds or
        answered it meanwhile, or the claim was not written: never run twice)"""
        if not self.rid_lock():
            return False
        try:
            if self.rid_seen(rid) is not None or not self._rid_mine():
                return False
            # a13-137 R5-R7 (Codex 6.3 r5-r7): the claim itself is an ATOMIC per-rid marker <ram>/rid.d/<rid>/ whose state changes ONLY
            # by atomic operations: mkdir (the first claim) or rename released -> taken.<tok> (a claim after a refusal): exactly one caller
            # wins, wherever any caller pauses. The holder ends it by rename taken.<tok> -> done | released (a late caller without its
            # taken.<tok> changes nothing). The sweep retires only a FINISHED marker and takes its state file by rename first, so it never
            # races a claim. No time decides who runs; rid.json keeps only the answers to repeat.
            tok = self._rid_mark(rid)
            if tok is None:
                return False
            self._rid_tok_c = tok
            try:
                self._rid_write(rid, None, False)  # the «running» note (its loss changes nothing: the marker refuses a repeat)
            except OSError:  # Nano a137r5 X2: as the Lua twin (pcall)
                pass
            return True
        finally:
            self.rid_unlock()

    RID_DIR = 'rid.d'
    RID_SWEEP = 1200  # s after its end (the time written in its state file): a finished marker goes

    def _rid_path(self, rid):
        """a13-137 R8 (Codex 6.3 r8): the marker of rid is 'r-<rid>' - no rid ('.', '..', 'released', ...) can name the base, another
        marker's state file or a parent directory"""
        return os.path.join(self.r(self.RID_DIR), 'r-' + rid)

    def _rid_mark(self, rid):
        """a13-137 R7: the atomic claim of rid -> its token (this call won) | None (held / finished / not written)"""
        base = self.r(self.RID_DIR)
        p = self._rid_path(rid)
        tok = '%d-%.6f' % (os.getpid(), time.time())
        mine = os.path.join(p, 'taken.' + tok)
        try:
            os.makedirs(base, mode=0o700, exist_ok=True)
        except OSError:
            return None
        self._rid_sweep(base, 'r-' + rid)
        # R12 (Codex 6.3 r12 HIGH): the first claim is ONE atomic step - a private directory WITH the token inside (.t-<tok>/taken.<tok>)
        # renamed onto r-<rid>: rename(2) succeeds onto a missing name or an EMPTY directory (one left by a crash or a sweep in progress)
        # and fails onto one holding any state file - two claimers can never both own it (the old mkdir + a later token write could:
        # an empty marker swept between them and made anew by another claimer took the late write too)
        tmp = os.path.join(base, '.t-' + tok)
        try:
            os.mkdir(tmp, 0o700)
        except OSError:
            return None
        try:
            with open(os.path.join(tmp, 'taken.' + tok), 'w') as f:
                f.write(tok)
            os.rename(tmp, p)
            return tok
        except OSError:
            self._rid_drop_tmp(tmp, tok)
        try:
            os.rename(os.path.join(p, 'released'), mine)  # a claim after a refusal: one renamer wins
            return tok
        except OSError:
            return None  # held (taken.*), finished (done) or being retired

    @staticmethod
    def _rid_drop_tmp(tmp, tok):
        """our own private claim directory (never renamed onto the marker) goes"""
        try:
            os.remove(os.path.join(tmp, 'taken.' + tok))
        except OSError:
            pass
        try:
            os.rmdir(tmp)
        except OSError:
            pass

    def _rid_end(self, rid, tok, state):
        """a13-137 R7: the holder ends its claim: taken.<tok> -> done | released (the time of the end inside, for the sweep)"""
        if tok is None:
            return
        p = self._rid_path(rid)
        mine = os.path.join(p, 'taken.' + tok)
        # R9 (Codex 6.3 r9): rename FIRST (atomic, only the holder has taken.<tok>), THEN the end time (the monotonic clock: no wall
        # step retires a young marker); until the time is in, the state file holds the token - an unknown age the sweep never touches
        f = os.path.join(p, state)
        try:
            # R10 (Codex 6.3 r10): the token goes in BEFORE the rename - a claim after a refusal took the old «released» file with its old
            # end time inside; renamed as it is, a sweep would read that old time on the fresh done (never create: O_WRONLY only)
            fd = os.open(mine, os.O_WRONLY | os.O_TRUNC)
            try:
                os.write(fd, tok.encode())
            finally:
                os.close(fd)
            os.rename(mine, f)
        except OSError:
            return  # not its claim any more (or gone): nothing changes
        try:
            fd = os.open(f, os.O_WRONLY | os.O_TRUNC)  # never O_CREAT
            try:
                os.write(fd, ('%.3f' % self.ctx.clock()).encode())
            finally:
                os.close(fd)
        except OSError:
            pass  # no end time: never swept (busy until reboot - the safe side)

    def _rid_sweep(self, base, skip):
        """a13-137 R7: finished markers (done / released) RID_SWEEP s after their end go; the state file is taken by rename first (an
        atomic race with a claim's rename: one wins), then the empty directory. A running one (taken.*) is never touched."""
        now = self.ctx.clock()  # R9: the monotonic clock (the end time is written with it)
        try:
            names = os.listdir(base)
        except OSError:
            return
        old = lambda t: now - t > self.RID_SWEEP  # noqa: E731
        for x in names:
            if x.startswith('.t-'):
                self._rid_tmp_sweep(base, x)  # R12: a claimer's private directory a crash left
                continue
            if x.startswith('.x-'):
                self._rid_gone(os.path.join(base, x))  # R12: a swept private directory (nobody's claim any more)
                continue
            if not x.startswith('r-'):  # R9 (Codex 6.3 r9): its own old marker too (a rid repeated alone is never busy for ever)
                continue
            q = os.path.join(base, x)
            for st in ('done', 'released'):
                f = os.path.join(q, st)
                t = self._rid_time(f)
                if t is None:
                    continue
                if not old(t):
                    break
                gone = os.path.join(q, 'swept')
                try:
                    os.rename(f, gone)
                except OSError:
                    break  # a claim (or another sweeper) took it first
                # R8 (Codex 6.3 r8): re-read what was TAKEN - between the read above and the rename the marker may have been retired
                # and claimed anew; a young end goes back (nobody else can act on the directory meanwhile: no state file in it)
                t2 = self._rid_time(gone)
                if t2 is None or not old(t2):  # R9: an unreadable age = keep it
                    try:
                        os.rename(gone, f)
                    except OSError:
                        pass
                    break
                try:
                    os.remove(gone)
                    os.rmdir(q)
                except OSError:
                    pass
                break
            else:
                self._rid_orphan(q, old)

    def _rid_tmp_sweep(self, base, x):
        """a13-137 R12: `.t-<tok>` older than RID_SWEEP (wall mtime) - first renamed away to a name of ours (atomic against its claimer's
        rename onto the marker: one wins; a claimer that lost returns no token), then emptied and removed"""
        q = os.path.join(base, x)
        try:
            if time.time() - os.stat(q).st_mtime <= self.RID_SWEEP:
                return
            g = os.path.join(base, '.x-%d-%.6f' % (os.getpid(), time.time()))
            os.rename(q, g)
        except OSError:
            return
        self._rid_gone(g)

    @staticmethod
    def _rid_gone(g):
        try:
            for f in os.listdir(g):
                os.remove(os.path.join(g, f))
            os.rmdir(g)
        except OSError:
            pass

    def _rid_orphan(self, q, old):
        """a13-137 R11 (Nano a137r10 X1): a marker left by a crash - between mkdir and the token write (an EMPTY directory) or in the
        middle of a sweep (only `swept`) - is no claim at all: it goes once old, else the rid would be busy until the reboot. `swept` by its
        numeric end time (monotonic); an empty directory by its wall mtime (a claimer writes its token microseconds after mkdir; one whose
        directory went meanwhile fails its write and returns no token). A running claim (taken.*) is never touched."""
        try:
            have = os.listdir(q)
        except OSError:
            return
        if have == ['swept']:
            t = self._rid_time(os.path.join(q, 'swept'))
            if t is None or not old(t):
                return
            try:
                os.remove(os.path.join(q, 'swept'))
                os.rmdir(q)
            except OSError:
                pass
        elif not have:
            try:
                if time.time() - os.stat(q).st_mtime > self.RID_SWEEP:
                    os.rmdir(q)
            except OSError:
                pass

    @staticmethod
    def _rid_time(f):
        """the end time in a state file -> number | None (no file, or the token still there: the age is unknown)"""
        try:
            with open(f) as h:
                v = h.read().strip()
        except OSError:
            return None
        return float(v) if re.fullmatch(r'\d+(\.\d+)?', v) else None

    def rid_put(self, rid, ans, drop=False):
        """Remember the answer of rid (None = claimed, running); drop = the claim of rid goes. At most RID_KEEP, each RID_TTL s.
        a13-137 F9: under rid_lock (a parallel put of another rid never loses this one) -> True when written. R7: the marker ends first
        (done / released) - the answer in rid.json is only for a repeat (its loss: the repeat is refused, never run again)."""
        self._rid_end(rid, getattr(self, '_rid_tok_c', None), 'released' if drop else 'done')
        if not self.rid_lock(self.RID_LOCK_STALE + 1):
            return False
        try:
            return self._rid_mine() and self._rid_write(rid, ans, drop)
        finally:
            self.rid_unlock()

    def _rid_write(self, rid, ans, drop):
        now = self.ctx.clock()
        keep = [(k, v) for k, v in self.rid_read().items() if k != rid and isinstance(v, dict) and _numv(v.get('t')) and 0 <= now - v['t'] < self.RID_TTL]
        keep.sort(key=lambda kv: (-kv[1]['t'], kv[0]))
        out = dict(keep[:self.RID_KEEP - 1])
        if not drop:
            out[rid] = {'t': now, 'ans': ans}
        try:
            ov_exec.write_json(self.r(self.RID_FILE), out, sync=False)
        except OSError:
            return False
        got = self.rid_read()
        return (rid not in got) if drop else (isinstance(got.get(rid), dict) and _numv(got[rid].get('t')) and abs(got[rid]['t'] - now) < 0.01)


# a12-111 shadow: the two settings of the detector science shadow (ov_shadowd), their bounds, the page's save / reload lists
SETTINGS.update(ov_shadowd.SETTINGS)
MIN_SETTING.update(ov_shadowd.MIN)
MAX_SETTING.update(ov_shadowd.MAX)
App.PAGE_SAVE = App.PAGE_SAVE + ov_shadowd.KEYS
App.RELOAD_KEYS = App.RELOAD_KEYS + ov_shadowd.KEYS
# a12-111 ovprobe: the two settings of the OpenVPN probe without a login (ov_ovprobe: ovpn_probe 0 / 1, ovpn_probe_fresh s)
SETTINGS.update(ov_ovprobed.SETTINGS)
MIN_SETTING.update(ov_ovprobed.MIN)
MAX_SETTING.update(ov_ovprobed.MAX)
App.PAGE_SAVE = App.PAGE_SAVE + ov_ovprobed.KEYS
App.RELOAD_KEYS = App.RELOAD_KEYS + ov_ovprobed.KEYS
# a12-111 nordpool: the three settings of the provider auto-pool (autopool 0 / 1, autopool_max 1..50, autopool_every s)
SETTINGS.update(ov_autopool.SETTINGS)
MIN_SETTING.update(ov_autopool.MIN)
MAX_SETTING.update(ov_autopool.MAX)
App.PAGE_SAVE = App.PAGE_SAVE + ov_autopool.KEYS
App.RELOAD_KEYS = App.RELOAD_KEYS + ov_autopool.KEYS
# a12-111 rc4: the DNS watchdog switch (dns_watch 0 / 1, on by default)
SETTINGS.update(ov_dnswd.SETTINGS)
MIN_SETTING.update(ov_dnswd.MIN)
MAX_SETTING.update(ov_dnswd.MAX)
App.PAGE_SAVE = App.PAGE_SAVE + ov_dnswd.KEYS
App.RELOAD_KEYS = App.RELOAD_KEYS + ov_dnswd.KEYS


def main(argv):
    args = list(argv)
    conf, ram, root = '/etc/homensai-ov', '/var/run/homensai-ov', ''
    while args and args[0].startswith('--'):
        if args[0] == '--conf':
            conf = args[1]
        elif args[0] == '--ram':
            ram = args[1]
        elif args[0] == '--root':  # tests: the service files go under this prefix (never `enable` there)
            root = args[1]
        args = args[2:]
    if not args:
        print(__doc__)
        return 2
    app = App(conf, ram)
    app.root = root
    cmd, rest = args[0], args[1:]
    if cmd == 'rpc':  # stage Б part 4: rpcd methods ownvpn / ownvpn_status, one JSON answer on stdout
        if not rest or rest[0] not in ('ownvpn', 'ownvpn_status', 'ownvpn_view', 'ownvpn_state'):
            print(__doc__)
            return 2
        text = sys.stdin.read(65537) if rest[0] != 'ownvpn_status' else ''  # a94 B7: ownvpn_view carries a request too
        print(json.dumps(app.rpc(rest[0], text), sort_keys=True, ensure_ascii=False))
        return 0
    table = {'import': app.cmd_import, 'enable': app.cmd_enable, 'early': app.cmd_early, 'boot': app.cmd_boot,
             'daemon': app.cmd_daemon,
             'tick': app.cmd_tick, 'server': app.cmd_server, 'switch': app.cmd_switch, 'resume': app.cmd_resume,
             'restore': lambda *a: app.restore(a[0] if a else 'owner'), 'status': app.cmd_status,
             'prove': lambda *a: app.cmd_prove(False), 'prove-bg': lambda *a: app.cmd_prove(True), 'autopool': lambda *a: ov_autopool.run(app, False), 'autopool-bg': lambda *a: ov_autopool.run(app, True), 'restart': app.cmd_restart, 'mode': app.cmd_mode, 'start': app.cmd_start,
             'recover': app.cmd_recover, 'restore-bg': app.cmd_restore_bg, 'refresh': app.cmd_refresh,
             'replace': lambda *a: app.cmd_replace(a[0] if a else ''),  # a12-86 «Заменить копию из GL» (rpc action 'replace')
             'hold-release': lambda *a: app.cmd_hold_release(),  # E82-04: the package removal ends a held block it waited for
             'gl-settle': app.cmd_gl_settle,  # a12-100: the second look of the check «GL before = after» (no lock: it only reads)
             'gl-lan-watch': app.cmd_gl_lan_watch,  # a12-103: the watch of GL's LAN clients after the return (the lock only for a raise)
             'usb-writer': app.cmd_usb_writer,  # a12-107 usb (critic H-1): the stick writer process (no lock: RAM + the stick only)
             'news-fetch': lambda *a: app.cmd_news_fetch(a[0] if a else 'tick'),  # a12-110 news: the fetch process (no lock: RAM + its own files)
             'tput-fetch': lambda *a: app.cmd_tput_fetch(a[0] if a else None),  # critic -110 H-1: the throughput probe (no lock: RAM only)
             'loss-probe': lambda *a: app.cmd_loss_probe(a[0] if a else None),  # a12-112 loss: one background loss round (no lock: RAM only)
             'glog-writer': app.cmd_glog_writer,  # a12-111 glog: the flash writer of the state journal (no lock: RAM + its folder only)
             'glog-at': app.cmd_glog_at,  # a12-111 glog: the reader (no lock: it only reads)
             'fwcheck': lambda *a: app.cmd_fwcheck(a[0] if a else 'boot'),  # a12-108 fw: the firmware check (no lock: it writes only its record)
             'sync': lambda *a: app.gl_sync(True) or C('OWN-PLAN-NOOP')}
    if cmd not in table:
        print(__doc__)
        return 2
    if cmd in ('glog-writer', 'glog-at'):  # a12-111 glog: no lock (the RAM journal + its own folder / read only)
        code = table[cmd](*rest)
    elif cmd in ('status', 'daemon', 'gl-settle', 'gl-lan-watch', 'usb-writer', 'fwcheck'):
        code = table[cmd](*rest)
    elif cmd in ('prove-bg', 'autopool-bg'):  # a12-111 mt6000fit / nordpool: the daemon's process takes the lock for its write only
        code = table[cmd](*rest)
    elif cmd == 'news-fetch':  # a12-110 news: no lock (RAM + its own files only)
        app._news_proc = True  # critic -110 M-6: its codes go to the daemon as notes (one writer of notices.json)
        code = table[cmd](*rest)
    elif cmd in ('tput-fetch', 'loss-probe'):  # critic -110 H-1: no lock (RAM only); a12-112 loss: the same
        code = table[cmd](*rest)
    elif not app.lock(5 if cmd == 'early' else 60):
        # Opus 22.11 OP-L2: `early` never reports success without proving both kill switches: busy = VPN-OWN-136 (the init
        # sets its independent block); the wait is short (S19 must not stall the boot for a minute)
        code = app.say(C('OWN-BOOT-GUARD'), [['why', 'busy']]) if cmd == 'early' else app.say(C('OWN-GATE-BUSY'), [['lock', cmd]])
    else:
        try:
            code = table[cmd](*rest)
        finally:
            app.unlock()
    row = ov_codes.CODES.get(code)
    return 0 if row is None or row['class'] != 'perm' else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
