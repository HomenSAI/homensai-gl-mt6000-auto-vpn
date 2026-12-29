<!-- doc-role: current -->
# Known limitations and unfixable errors — HomenS.AI Auto VPN

Living document (started 19.11.2026 by the owner's decision). Every error that cannot be fully removed in the current
architecture is recorded here: what happens, why, why it is not fixed, what the product does now, and how to fix it if
the architecture changes. Each entry is linked to an error code in the HomenS.AI ERROR-DATABASE; the code itself carries
a "★ For developers" paragraph that links back here.

Status labels: **MITIGATED** — the product reduces the consequences; **WORKAROUND** — a user step is needed;
**ARCHITECTURE** — goes away completely only with an architecture change (own VPN module, other hardware or firmware).

Current architecture: the product drives a VPN that is run by the GL.iNet firmware (tunnels, server rotation, route
rules, GL kill switch). Most limitations follow from this: tunnels have two owners. Owner decision of 19.11.2026 — an own
VPN module that runs all tunnels itself after boot (nothing is handed to GL).

---

## L-01 · MT3000 router hang (H1)
- **Code:** `NET-FREEZE-REBOOT-ARMED` (VPN-SYS-070, 005-014-070 - reboot on a network freeze is on),
  `NET-FREEZE-UNSUPPORTED` (VPN-SYS-071, 005-014-071 - the firmware kernel has no hung task detection). From alpha12-65.
- **What the user sees:** the router stops responding (no internet, no page), sometimes reboots by itself after 1–3
  minutes, sometimes hangs until the power is cut.
- **Cause:** in the router kernel (MediaTek MT7981, GL firmware 4.11.0, kernel 5.4) the hardware-offload module `mtkhnat`
  runs a job that deletes entries by MAC address and gets stuck in the shared kernel work queue. WireGuard encryption is
  queued behind it, the network freezes, processes pile up and memory runs out. Most often it happens while a VPN tunnel
  fails or returns and the firmware restarts tunnels. Seen with internet over both Wi-Fi and cable (18–19.11.2026: 6
  cases). Science marathon 19–21.11.2026: 7 more, all in the lanes mode (5 tunnels); before each a healthy system (load
  0.5–1.3, 140–243 MB free, conntrack 1,000–2,000, the product idle); 3 times the router rebooted by itself after 4.4–10
  min, 4 times only the smart plug helped after 5–8.5 min.
- **Why the product cannot fix it:** it is a bug in the chip vendor's kernel and drivers. The module cannot be unloaded:
  the Wi-Fi driver and the Wi-Fi accelerator hold it, even when "hardware acceleration" is off in GL. Hung-task
  detection is not built into the firmware kernel, so the kernel does not reboot by itself.
- **What the product does now:** nothing except recording a trace (an own kernel watchdog planned for alpha12-60 is not in
  the package - checked in the alpha12-64 source). From alpha12-65 - the setting 'Reboot on a network freeze'
  (`net_freeze_reboot`, **OFF by default**, the owner has not decided yet): when on, the product sets
  `kernel.hung_task_panic=1` and `kernel.hung_task_timeout_secs=60` (and `kernel.panic=10` when it is 0 - else a panic without a reboot) if the kernel has them (`NET-FREEZE-REBOOT-ARMED`) - a
  kernel task blocked longer than 60 s panics and reboots in about 1.5–2 min instead of 4–10 min or a power cut; turning it
  off puts the earlier values back. When the GL kernel is built without hung task detection (as expected, see above) the
  product changes nothing and reports `NET-FREEZE-UNSUPPORTED`. **From alpha12-70** (MT3000 22.11.2026: three H1 hangs in one
  day, 06:08, 09:17, 10:43, dead 10–21 min each) the same setting on such a kernel arms the events-queue canary instead
  (`NET-FREEZE-CANARY-ARMED`, VPN-SYS-073, 005-014-073): every 30 s a short process writes `/proc/sys/vm/stat_refresh`, which
  the kernel runs on every CPU through the same shared events queue that `mtkhnat` blocks in H1, and waits for it. A canary
  stuck for 90 s writes the evidence on flash and reboots the router (`NET-FREEZE-CANARY-REBOOT`, VPN-SYS-074, 005-014-074) -
  about 2 min instead of 4–21 min; the next boot names it (`NET-FREEZE-CANARY-REBOOTED`, VPN-SYS-075, 005-014-075). Never in
  the first 300 s of uptime and never twice within 30 min and not more than 2 per hour (`NET-FREEZE-CANARY-HELD`, VPN-SYS-076, 005-014-076: no reboot loop).
  User space keeps running in H1, so procd still feeds the hardware watchdog - that is why the kernel queue itself is checked.
  **Also from alpha12-70 (NETWD)**, on any kernel, the same setting watches the MediaTek frame engine TX hang (the 15:50 hang of
  22.11: `mtk_soc_eth ... eth0: transmit timed out` every ~5 s, `No need to do FE reset !`, conntrack frozen): a kernel line
  `ethN: transmit timed out` that REPEATS (a second new line at least 15 s after the first, eth0 TX packets not growing;
  option `net_freeze_confirm_s`, 0 = the first line is enough), or eth0 TX packets and the conntrack count unchanged for 60 s
  (option `net_freeze_frozen_s`, 20-600) after the TX counter had been moving (3 moves within 5 min: an idle router is not
  frozen) while the link is up, a default route exists and LAN clients are present, saves bounded evidence on flash
  (`net-txhang-evidence`: dmesg tail, meminfo, `tc -s qdisc`) and reboots (`reboot -f`, sysrq b after 10 s) -
  `NET-FREEZE-TXHANG-REBOOT`, VPN-SYS-077, 005-014-077. WAN simply down (no carrier or no default route) never fires. The
  reboot needs the record on flash: when it cannot be written (flash full or read-only) there is no reboot -
  `NET-FREEZE-RECORD-FAILED`, VPN-SYS-078, 005-014-078 (the record is the only memory of the loop guard). The TX check reads
  eth0 and is made for the GL-MT3000 only: on the GL-MT6000 (eth0 is the DSA master of the LAN ports) and on an unknown board it is
  off - `NET-FREEZE-TXHANG-NOT-FOR-THIS-DEVICE`, VPN-SYS-079, 005-014-079.
  **Kernel memory pressure** (the hang of 22.11 20:37: the MediaTek Wi-Fi driver fails, the unreclaimable slab grows ~1 MB/s,
  OOM, load 44; conntrack alive, no TX timeout line): MemAvailable below 40 MB together with the 1 minute load at 8 or more, or
  SUnreclaim up 20 MB within 60 s or at 90 MB, held for 60 s, reboots the same way - `NET-FREEZE-KMEM-REBOOT`, VPN-SYS-080,
  005-014-080 (evidence `net-kmem-evidence`; options `net_freeze_kmem_ma_mb`, `_load`, `_su_grow_mb`, `_su_mb`, `_hold_s`;
  `net_freeze_kmem=0` switches the signal off; on every board). The cause is the kernel / the GL MediaTek driver, not the product.
  **a12-72 (the hang of 23.11 17:25):** the OOM killer gave memory back (MemAvailable 45-62 MB) while SUnreclaim stood at 102 MB and the
  load at 40, so the MemAvailable condition never held, and the monitor that carries the watch was killed by the OOM killer. Now:
  (1) a hard signal independent of MemAvailable: SUnreclaim at 90 MB or more, or up 20 MB within 60 s while at 65 MB or more, held 30 s
  (reason `su_hard`; the MemAvailable branch keeps its 60 s); (2) the episode survives a monitor restart (RAM file
  `/tmp/hv-kmem-episode`, ignored when older than 120 s); (3) the monitor runs with `oom_score_adj` -900 (its children inherit it);
  (4) an independent guard in plain ash, `/usr/sbin/homensai-vpn-kmemwatch`, its own service instance, `oom_score_adj` -1000, running only
  while `net_freeze_reboot` is 1: every 5 s it reads SUnreclaim, MemAvailable and the load, and on the hard signal held 30 s it writes the
  evidence (meminfo, slabinfo top, dmesg tail, process list; `net-kmem-ash-evidence`, in `/overlay/hv-persist` on the stand, else next to the
  settings) and `echo b > /proc/sysrq-trigger` - `NET-FREEZE-KMEM-ASH-REBOOT`, VPN-SYS-081, 005-014-081; never in the first 300 s, at most
  not more often than once in 10 min and at most 4 per hour of wall time (a12-72d, see below; a clock behind a last reboot holds too); an ordinary OOM without
  slab growth never reboots.
  **a12-72b (the hang of 23.11 21:23 on -72):** the monitor (-900) and the ash guard (-1000) lived but did not fire: SUnreclaim stuck at 79.7 MB
  (under the 90 MB mark) and the growth branch held 25 s of 30. The guard (both twins and the ash script, same numbers) now has four slab branches,
  each its own episode, none depends on the load: `su_hard` SUnreclaim >= 90 MB held 30 s; `su_grow` +20 MB within 60 s and >= 65 MB held **20 s** (was 30);
  `su_ma` >= 65 MB and MemAvailable < 40 MB held 30 s; `su_mid` >= 70 MB held 60 s. The marks follow `net_freeze_kmem_su_mb`: floor = max(65, su_mb - 25),
  mid = floor + 5, high = max(su_mb, floor). **GL-MT6000: the normal SUnreclaim is not measured; these numbers are those of the MT3000 (normal 47-50 MB).
  The guard acts only while `net_freeze_reboot` is 1 (default off): measure a day first, then raise `net_freeze_kmem_su_mb` if the normal is above 45 MB.**
  **a12-72d (the hang of 24.11 01:48 on -72b):** the guard was alive and both `su_ma` and `su_mid` were met (66 s held), but the router was NOT rebooted:
  the previous reboot of the guard was 29 min earlier and the old limit was one per 30 min, so the router stayed dead 9.5 min until the power was cut (the third
  hang in 3 hours). The limit of the KMEM path (the ash guard and the monitor twins `net_canary.py` / `lua/net_canary.lua`) is now **not more often than once in
  10 min and at most 4 per hour of wall time**; the first 300 s after the boot stay free, a clock behind a recorded reboot still holds (no RTC). The stamps of the last
  4 reboots of the guard are in `net-kmem-ash-last` (one wall second per line). A reboot held by the limit is written ONCE per episode to the log as
  `NET-FREEZE-KMEM-ASH-RATE-LIMITED`, VPN-SYS-082, 005-014-082, and as `RL=recent` (the 10 min) or `RL=hour` (4 per hour) into the sign of life; the guard tries again every
  30 s, so the next reboot comes as soon as the limit allows. The canary and the TX-hang paths keep their 30 min and 2 per hour. A reboot loop is still impossible
  in practice: at most 4 reboots an hour, each only after 300 s of uptime and a held leak signal. (Full Nano review of the ash guard: a clock BEHIND a recorded reboot holds only for the first 600 s of uptime, so a clock that never syncs cannot keep the guard off; without a readable clock the limit is judged by the uptime and no stamp is written; the stamp is rolled back when the service is stopped inside the ~8 s reboot window; the first reading of the option is repeated every 5 s, and after 3 failures the option is taken as on.)
  (The monitor twin and the ash guard keep separate
  records of their reboots, `net-canary-reboot.json` and `net-kmem-ash-last`; together they could reboot up to 8 times an hour in the worst case.)
  The ash guard writes a sign of life once a minute: `/tmp/hv-kmemwatch.state` (RAM) and, where `/overlay/hv-persist` exists (the stand),
  `/overlay/hv-persist/kmemwatch.state` (`KW up= en= su_kb= ma_kb= H= G= L= M= RL=`, seconds each branch has been held, -1 = quiet); the stand heartbeat
  shows its age as `kw=` (seconds; `-` = no file). Not fixed: the cause itself (the mt_wifi firmware stops answering) - the router is rebooted about 1-2 min
  after the start of the leak instead of staying dead; the persisted log still holds the repeated mt_wifi `AndesSendCmdMsg` dump lines (about 500
  of 4500 lines in the 23.11 hang; not filtered, the rotation bounds them). Both reboot paths share one boot-loop guard: never in the first 300 s of uptime, never
  within 30 min of the last one, at most 2 per hour; the time since an earlier boot's reboot is at least the current uptime, so a
  router without an RTC whose clock restarted behind the record is not held for ever (Codex M7).
  To turn on: `uci set homensai_vpn.main.net_freeze_reboot=1;
  uci commit homensai_vpn` (or the page setting once it is added to the interface).
- **What the user can do:** update the GL firmware when a fix is released; use a smart plug that restarts on loss of
  connectivity.
- **★ For developers (architecture):** the own VPN module must delete and create interfaces and neighbour entries as
  rarely as possible (switch the WireGuard server through `wg set peer` without recreating the interface, no mass
  restarts, no `ifdown/ifup` on every failure). Send dumps to the vendor (GL.iNet / MediaTek). Check: experiment with
  Wi-Fi off (19.11.2026, in progress). On other hardware (without mtkhnat) the error does not exist. A user-space watchdog
  most likely does not run during a full freeze (the observer on the router was silent in all 7 cases); check the SoC
  hardware watchdog (`/dev/watchdog`, who holds it in GL) - any automatic reboot is turned on only by the owner's decision.

## L-02 · The firmware changes the tunnel during our switch (W1)
- **Codes:** VENDOR-SETTLING · VPN-SRV-041 · 005-010-041; VENDOR-WORKER-BUSY · VPN-SRV-042 · 005-010-042;
  PROFILE-IDENTITY-CHANGED · VPN-SET-048 · 005-005-048.
- **What the user sees:** when the main channel fails, internet is lost for longer than usual (up to 85–100 s with lanes).
- **Cause:** the GL firmware's own watchdogs (vpn-failover-watcher, tunnel-switch) restart the failed WireGuard and change
  its server in the middle of our transition.
- **Why it is not fixed:** the firmware owns these mechanisms; they cannot be disabled without losing its functions.
- **Now:** since alpha12-57 the transition is completed instead of rolled back (MITIGATED).
- **★ For developers:** one owner of the tunnels — the own VPN module; a transition = one atomic route-rule change (a
  pre-raised standby), target under 1–2 s.

## L-03 · Long transition with lanes (85–100 s)
- **Code:** no separate code (visible in the transition time in the log).
- **Cause:** the firmware rules script rebuilds all rules on any change: a firewall reload for every tunnel (~8 s) and a
  restart of all DNS services.
- **Why it is not fixed:** it is a firmware script with no targeted mode.
- **★ For developers:** targeted changes (one routing table, one rule, one nft set) without reloading the whole firewall
  and without restarting DNS.

## L-04 · Shared city addresses of NordVPN servers in GL
- **Codes:** WG-ENDPOINT-POOL-KEY-MISMATCH · VPN-SRV-044 · 005-010-044; WG-ENDPOINT-CORRECTED · VPN-SRV-045;
  WG-ENDPOINT-UNVERIFIED · VPN-SRV-046; WG-ENDPOINT-ROLLBACK · VPN-SRV-047.
- **What the user sees:** WireGuard stays "Connecting…" forever or connects only by chance; the firmware rotates servers.
- **Cause:** the built-in NordVPN list in GL stores the key of one server and the shared address of the city; the address
  leads to another server with another key, which silently does not answer.
- **Status:** since 2.1.0-alpha12-59 the product never restarts tunnels itself: the corrected address is written to the
  settings and GL's own restart picks it up; if there is no handshake within 120 s, the address is rolled back (verified
  live on the stand 19.11.2026 13:54: the de688 pool address was corrected in about 40 s). The setting "Auto-correct server
  addresses" is on by default. Limitation: on every NordVPN server update in GL the firmware writes the city addresses
  again — the product corrects them again.
- **★ For developers:** the own module stores each server's own address together with its key and verifies
  "name ↔ key ↔ address" against the vendor database on import.

## L-05 · A vendor update in GL rewrites neighbouring tunnels (W5)
- **Codes:** VENDOR-IDENTITY-UNKNOWN · VPN-SRV-035 · 005-010-035; PAIR-LANE-PAIR-DAMAGED · VPN-PAIR-373 · 005-001-373.
- **Cause:** when one vendor (NordVPN) has several WireGuard tunnels, an update or re-login in the GL interface rewrites
  the wrong tunnel, deletes an interface or binds a rule to a foreign tunnel.
- **Why it is not fixed:** the firmware does it on the user's command in its own interface.
- **Now:** the product no longer calls this mechanism itself (alpha12-59) and does not let it damage a pair; after the
  user edits in GL — an integrity check and a warning (WORKAROUND: recreate the line in GL).
- **★ For developers:** the own module stores the tunnel configuration itself and never calls GL's "provider" scripts.

## L-06 · OpenVPN standby — the same server
- **Code:** none.
- **Cause:** if both OpenVPN profiles of a pair point to one server (different ports), there is nowhere to switch.
- **WORKAROUND:** add profiles with different servers.
- **★ For developers:** a server list with different hosts; rotation "host → port → protocol".

## L-07 · Firmware timers use wall-clock time
- **Code:** VPN-FLT-046 · 005-011-046 (P4).
- **Cause:** the firmware watchdog counts time by the system clock; at power-on the clock jumps by +30…54 s after time
  sync → false server rotation, internet back after 125–148 s.
- **★ For developers:** all timers on the monotonic clock only; time — one request outside the VPN right after WAN appears.

## L-08 · Internet at boot no faster than ~80 s
- **Code:** none.
- **Cause:** GL's own boot sequence (interface renumbering, firewall reloads).
- **★ For developers:** the own module targets about 70 s: tunnels only after "WAN ready", WireGuard first.

## L-09 · Domain lanes: DNS and DoH
- **Code:** none.
- **Cause:** a restart of the firmware DNS service empties the lane's address set; a device with its own DNS-over-HTTPS
  bypasses the lane.
- **WORKAROUND:** turn DoH off in the browser/device for the lane's domains.
- **★ For developers:** an own resolver or a persistent nft set with TTL and no restarts.

## L-10 · Some NordVPN servers answer ping but reject the WireGuard handshake for a given key
- **Code:** WG-SERVER-NO-ANSWER · VPN-SRV-052 · 005-010-052 (and WG-SERVER-NO-HANDSHAKE · VPN-SRV-050 · 005-010-050).
- **Cause:** a few servers of the provider answer ping and a plain network path, but never complete a WireGuard handshake
  with the user's key (a clean test without the GL code, with the same key that works on other servers of the same
  country, gives the same result; the public keys of the servers were correct). An OpenVPN server can likewise answer
  AUTH_FAILED to a login that other servers accept.
- **Why it is not fixed:** the refusal is on the provider's side (server or key); the product cannot make a server accept a key.
- **Now:** before changing a WireGuard server the product checks the candidate with a test handshake from a
  temporary interface (since -70: up to 12 s, silent after two attempts, cookie replies = under load) and does not write anything when it does not answer; the server is skipped for 30 min and the next
  one is taken. Since -69 OpenVPN gets no test connection (see L-12): the change itself is the check, its result is read from the GL log and rolled back on a refusal.
- **WORKAROUND:** keep about 10 working servers on different hosts in every channel and remove those that never answer.
- **★ For developers:** keep a per-server memory of handshake answers (per key) between rounds, not only the 30 min refusal; mind the provider's session limit per host (L-12).

## L-11 · Dead servers: OpenVPN evidence and "alive by ping"
- **Code:** SERVER-FAILED-REPEATEDLY = VPN-SRV-070 (005-010-070; since 2.1.0-alpha12-70 it replaces SERVER-DEAD = VPN-SRV-057, invalid: «dead» was not proven by the evidence); evidence OVPN-SERVER-AUTH-FAILED / TLS-FAILED / NO-CONNECT = VPN-SRV-054..056.
- **Cause:** the reason of an OpenVPN failure after a server change is read from the system log (`logread`, GL client lines tagged `ovpnclientN[pid]:`);
  since -69 such lines are recognised (before, they never were - the evidence was always "did not connect in time", VPN-SRV-056). A replacement that only "answers ping" does not prove WireGuard (stand 21.11:
  de684/de688 answered ping in 22 ms but gave no handshake), so it is marked "not checked by a handshake". Two processes
  (the supervisor and the monitor) read-change-write the health record: at the same moment one stamp may be lost (harmless:
  the next check writes it again).
- **WORKAROUND:** none needed; deleting a server is always the owner's action in the GL panel.
- **★ For developers:** in the own module - one owner service of the health record and the management interface instead of parsing the log.

## L-12 · NordVPN: one OpenVPN session per host about every 60 s
- **Code:** OVPN-SERVER-AUTH-FAILED · VPN-SRV-054 · 005-010-054; SERVER-PICK-FAILED · VPN-SRV-017 · 005-010-017; OVPN-SERVER-NO-CONNECT · VPN-SRV-056 · 005-010-056.
- **What happens:** NordVPN accepts a new OpenVPN session of the same account to one host about once per 60 s. A second
  session in that window gets AUTH_FAILED, and a minute later the same host accepts the login. On the stand (22.11) an OpenVPN
  server change was rolled back three times in a row: the test session before the change took the slot and the real tunnel,
  1-3 s later, was refused.
- **Why an OpenVPN server cannot be probed with a real session:** the probe and the real tunnel go to the same host with
  the same account, so any probe eats the tunnel's slot. A WireGuard probe is safe (a handshake from a temporary interface
  takes no session); OpenVPN has no cheap probe.
- **What the product does (since -69):** no session is opened before an OpenVPN change; only checks without a connection are made:
  the profile exists, the host is not used by another channel (VPN-SRV-061), the account is not reconnecting another tunnel
  (< 30 s), no session to the host < 60 s ago. Busy - Auto asks later and writes nothing. The change itself is the check
  (up to 60 s, GL log, rollback). A failed server is skipped for 30 min together with its WHOLE host; a tunnel that came up
  but passes no traffic is not counted as a "dead server".
- **WORKAROUND:** keep about 10 working servers on different hosts in every channel; do not connect the same account to the same
  host by hand or from another device during a change.
- **★ For developers:** in the own OpenVPN module bring the new session up next to the old one (make-before-break) and
  count the host slot by the time of the last accepted login, not by a probe; one owner service of all sessions of the account.

## L-13 · NordVPN sometimes refuses OpenVPN logins (AUTH_FAILED) with valid credentials - provider side
- **Code:** ACCOUNT-SESSION-LIMIT-SUSPECTED · VPN-SRV-066 · 005-010-066 «login limited by the account or the login rate»; OVPN-AUTH-RETRY-PAUSED · VPN-SRV-067 · 005-010-067 «pause after a login refusal»; OVPN-AUTH-CLIENT-HELD · VPN-SRV-071 · 005-010-071.
- **What the user sees:** an OpenVPN tunnel does not come up or a lane cannot change server; the log has a login refusal (AUTH_FAILED).
- **What we checked on the stand (22.11.2026, 3 series, about 40 logins):** the refusal arrives in 1.3-1.5 s with no reason ("AUTH: Received control message: AUTH_FAILED"); refusals occur equally with 1 router tunnel (about 4-5 of 10 account connections) and with 8 of 10, so the account connection limit is not the cause; they come in clusters (another refusal about 7 s later; the same server accepts 2 minutes later) and depend strongly on the server (one accepted 8 of 8, another refused 3 of 8, several refused at the first try); explicit-exit-notify does not help (NordVPN pushes it to the client itself); the GL firmware OpenVPN client retries the login every ~7 s (up to 74 refusals in a row) and probably prolongs the limit.
- **Conclusion:** most likely a login-rate/series limit on NordVPN servers (per account, server or IP - not visible from the client). It cannot be fixed on the router, only not made worse.
- **What the product does (2.1.0-alpha12-70+):** a 120 s pause after a refusal; a server is excluded only after the 3rd refusal in a row (setting); refusals on different servers do not penalise servers; a lane client on pause is taken down so that the firmware stops retrying every 7 s (VPN-SRV-071); lanes do not cycle servers during a refusal wave.
- **WORKAROUND:** prefer WireGuard (NordLynx), it does not have this problem; keep OpenVPN servers that refuse less often in the pools ("failing checks" statistics); do not connect one account to many devices at once.
- **★ For developers:** evidence - private/fix-a1270/STAND-EXP-20261122.ru.md (X2, X2 with 1 tunnel); codes - ERROR-DATABASE.

## L-14 · A held journal after a hang and a power cut: Auto is off, Start is refused until the owner presses Stop
- **Code:** PAIR-RECOVERY-REQUIRED · LIFECYCLE-STOP-AUTO-FIRST · AUTO-START-REFUSED (the stand script prints the same refusal as START-REFUSED-NOT-SETTLED; it is the stand's label, not a product code); the cause KERNEL-POLICY-UNVERIFIED.
- **What the user sees:** Auto is off, but the router holds the reserve (journal HELD-ON-RESERVE); Start is refused, and an upgrade of the package is refused LIFECYCLE-STOP-AUTO-FIRST.
- **Why it was a dead end (stand MT3000, 22.11.2026, -69 to -70):** (1) the age of the stuck hold (PERSIST/pair-stuck-held.json) was written only when the rollback of the journal was refused KERNEL-POLICY-UNVERIFIED; while the journal only waited for the owner's Stop (PAIR-CLEANUP-WAIT: SOURCE-NOT-VERIFIED) the rollback was never tried, so the mark stood still at 397 s and never reached the 900 s of the package guard; (2) the guard asked for the pair record to say KERNEL-POLICY-UNVERIFIED, but the supervisor's recovery had written PAIR-RECOVERY-REQUIRED there; (3) the switch showed Auto as off, so the only press was Start.
- **What the product does (2.1.0-alpha12-71):** a waiting pass that itself observes KERNEL-POLICY-UNVERIFIED (read-only attestation, only when a mark is due, at most once in 60 s) keeps the mark growing; the package guard accepts PAIR-RECOVERY-REQUIRED only together with the status naming KERNEL-POLICY-UNVERIFIED and a fresh mark of this journal of 900 s or more (a healthy hold of the owner, with no KPU, never passes); the switch offers Stop when Auto is off and the journal is held, and says so: "press Stop: the program returns the original route and finishes the recovery".
- **WORKAROUND on a version before -71:** one Stop of the owner (the Stop button of the page; ubus native_stop with request_source manual) at Auto off: the journal rolls back within about 2 minutes (STOPPING, RESTORING, ROLLED-BACK); then Start or the upgrade pass.
- **Not done (open decision):** the supervisor does not finish such a hold by itself: that would be an owner action made by the program; the bounded fallback VPN-PAIR-399/400 (a12-70) already closes a hold on a channel proven by the kernel and a live probe.
- **★ For developers:** evidence - private/fix-a1270/install-70/DEADEND.ru.md, private/fix-a1270/DEADEND-FIX-71.ru.md; in the own VPN module a "waiting" state must age the same clock as a "refused" state, and a recovery-error code must not hide its cause.

## L-15 · Own VPN page: the uploaded file has a fixed name in /tmp, and LuCI writes it as root (MITIGATED)
- **Code:** OWN-UPLOAD-BAD · VPN-OWN-183 · 005-015-183 «the uploaded file was not read» (why `missing`: no file, or a file the module refuses to read).
- **What happens:** a big file or a .zip of the page «Servers and lines» is uploaded by LuCI's `cgi-io` (a system program, root) to
  exactly `/tmp/homensai-ov-upload` (the only path the ACL allows). `/tmp` is writable by every local user. As far as we know the
  upstream `cgi-io` source (not checked against the binary of this firmware): the upload goes to an unnamed temporary file, then the
  name is unlinked and the file linked in; only if that fails the name is opened with create + truncate, and the mode is set by the
  name - both follow a symbolic link.
- **Who could use it:** only a local process that is not root (on OpenWrt almost everything runs as root; a root process can change the
  router anyway) that puts a link at that name exactly while the administrator uploads a file. The remote side must be a logged-in
  LuCI administrator. The Linux protection `fs.protected_symlinks=1` (OpenWrt's default) forbids root to follow such a link in `/tmp`.
  Measured: on the test router (GL-MT3000 firmware) `fs.protected_symlinks` reads 1 (26.11.2026); other firmwares are not checked.
- **What remains:** without that protection the administrator's own uploaded bytes could be written over the link's target (a damaged
  system file; the content is not the attacker's). The module's reader cannot prevent a write made by `cgi-io`.
- **What the product does (a12-81, review 26.11):** the module never trusts the name: it moves the file into its own RAM directory
  (0700; a rename moves a link itself), reads it only as a regular file of the directory's owner with exactly one link (a hard link to
  another file, a file of another owner, a link, a pipe are refused as `missing`; Python also opens without following a link and checks
  the same inode), reads at most the size limit and erases it right after the read, whatever it was.
- **★ For developers:** a complete fix needs an upload that never names a shared directory: the page sending the file through the
  module's own RPC (in parts) or a private directory for `cgi-io`. Tests: `router/ownvpn/tests/test_ov_srv.py` `Stage4UploadReader` (both twins), `Stage4UploadLs` (the
  Lua `ls -lnd` check against the BusyBox lines of the target router).

## L-16 · «Our VPN» mode: no IPv6 out of the router's networks (ARCHITECTURE)
- **Code:** none (a rule of the mode, not an error). Counters: nft rules `hv_ov_leak6` (forwarded IPv6) and `hv_ov_dns53` /
  `hv_ov_dns6` (DNS to the router that went past the module's redirect), `hv_ov_dns53o` / `hv_ov_dns6o` (a12-85: DNS to the router whose
  ORIGINAL port 53 / 853 another redirect - GL's AdGuard, secure DNS, Tor - sent to a port other than the module resolver's). a12-86: on a
  firmware whose nft refuses that conntrack match these two rules are left out (VPN-OWN-300, status `dns_ct=false`); the mode still runs.
- **What the user sees:** while «Our VPN» runs, devices work over IPv4 only. Sites and services that exist only on IPv6 do not open;
  a device that prefers IPv6 may wait a few seconds before it falls back to IPv4 (the IPv6 attempt is dropped, not refused). A
  DNS query sent to the router's IPv6 address under the GL 4.11 firewall (MT3000) gets no answer - the device asks again over IPv4.
- **Why:** the module's tunnels carry IPv4 only. Forwarded IPv6 would leave through the provider outside the VPN, and the router's own
  DNS (GL's dnsmasq) asks its upstream through the WAN - both would show the provider what the devices do. Owner decision 26.11.2026:
  block ALL IPv6 from every network of the router (LAN, guest network, clients of the router's own VPN server, any other LAN-side
  zone) until the module can carry IPv6 inside the tunnel.
- **What the product does (a12-82):** the first rule of the module's forward chain drops every forwarded IPv6 packet, whatever network
  it comes from - in the boot state, the early-boot kill switch and after every repair, under both firewall backends (nft / GL 4.11
  iptables). The module's input chain drops LAN DNS (port 53) that reached the router without the module's redirect (IPv4 and IPv6
  with the module DNS on; IPv6 only when the owner keeps GL's DNS). Turning the mode off removes all of it.
- **★ For developers:** the fix is IPv6 inside the tunnels (provider IPv6 addresses on ovwN, ip -6 rules/blackholes mirroring IPv4,
  an IPv6 DNS redirect, the same kill switch for IPv6) - a separate task. Tests: `router/ownvpn/tests/test_ov_a82.py` `Ipv6Blocked`,
  `DnsDeny`; kernel lab `ipv6-blocked`, `a82-dns-deny-and-rules`.

## L-17 · «Our VPN» mode: the guest network and the other networks of the router (RESOLVED in a12-107: carried through the VPN)
- **Codes:** OWN-NETS · VPN-OWN-410 · 005-015-410 «the networks and their paths»; OWN-NET-DIRECT-ACK · VPN-OWN-411 «direct needs the
  page's risk confirmation»; OWN-NETS-UNREAD · VPN-OWN-412 «GL's network files not read, the last list kept»; OWN-NET-DIRECT · VPN-OWN-215.
- **Before (a12-82 .. a12-106):** only br-lan was routed into the tunnels; the guest Wi-Fi, IoT and the clients of the router's VPN server
  were blocked by `hv_ov_out` (no leak, but no internet). Stand -106, 29.11.2026: the owner's phone on GL's guest Wi-Fi had no internet.
- **Now (a12-107):** the module reads GL's own files `/etc/config/network` and `/etc/config/firewall` (no process; parsed again only when
  they change, at every plan - within one tick): every network whose firewall zone has an enabled forwarding to the WAN zone is LAN-side.
  Each such network goes through the pair channel like br-lan by default: the pair rule and the suppress rule per device
  (`iif <dev> lookup <table>`), the forward accept into the tunnels (`hv_ov_carry`), the answers among the exits of `hv_ov_out`, the lane
  marks, the DNS redirect to the module DNS (which listens on the device too), the iptables part (HV_OV_FWD / HV_OV_DNS / HV_OV_RAW), the
  routing kill switch; the IPv6 drop and the DNS deny cover it as before. A network switched on in GL later is carried at the next read; a
  network the module does not know (no device in the files, the files unreadable) stays blocked - never direct. Per network the owner
  chooses on «Settings › Own VPN › Mode and bridge»: through VPN (default) / direct (outside the VPN, only with the page's risk
  confirmation, ack `risk`) / block (setting `net_mode` {device: mode}, RPC `ownvpn net:<device>` 0 / 1 / 2; the older `direct_ifaces`
  still counts). br-lan is always through VPN. The return to GL removes every rule of these networks (the teardown reads them from the
  kernel; the blind return names them) and changes nothing of GL.
- **Still open:** a device GL gives an interface only at run time (no device / ifname / bridge in the uci file, e.g. an OpenVPN server's
  tun) is not detected and stays blocked; IPv6 through the tunnels is a separate stage (all forwarded IPv6 is dropped).
- **DNS of a carried network (critic 107 HIGH-2):** its :53 is redirected (a DNAT) to the module DNS port (5358). GL's fw3 accepts a
  redirected packet in a zone's input only when that zone has a redirect of its own (`--ctstate DNAT` «Accept port redirections»);
  a guest zone with input REJECT and no redirect would reject it (its Allow-DNS names port 53). Since a12-107 the module accepts the
  module DNS port from the carried devices only (own chain HV_OV_IN, first rule of filter INPUT; removed with the return). Firmware
  with fw4 (nft) is not covered: an accept in the module's nft table cannot override a reject in fw4's own table (nft evaluates every
  base chain); the module supports GL's fw3 firmware (fw4 hooks are «not checked», VPN-OWN-283).
- **★ For developers:** `ov_uci.parse_file`, `ov_model.lan_nets` / `net_plan`, `desired` opts `carry`, `ov_plan.nft_text` carry,
  `ov_plan.ipt_text`, `ov_kernel` carry / carry_dns / carry_fwd, `ov_exec.routing_killswitch` carry, `ov_dns.conf_text` carry,
  `App.nets_read` / `net_plan` / `nets_note`. Tests: `router/ownvpn/tests/test_ov_guest107.py`, `router/tests/test_a12107_guest_ui.js`;
  the a12-82 block tests (`test_ov_a82.py` `AllNetworks`) still hold for a network that is not carried.

## L-18 · «Own VPN» across a package removal, a package upgrade and a firmware upgrade (MITIGATED; the firmware part is NOT verified on a real GL sysupgrade)
- **Codes:** VPN-OWN-233 (005-015-233, the removal refused: the return to GL failed), VPN-OWN-234 (005-015-234, at boot the module
  program is gone: GL's VPN settings returned from the kept copy), VPN-OWN-235 (005-015-235, the same but no return possible: boot
  block), VPN-OWN-236 (005-015-236, after a package upgrade the module service was not refreshed or restarted). Branch fix/a12-82-pkg
  (finding A81-03 of the architecture review of -81).
- **What happened before:** while «Own VPN» is on, GL's VPN clients, rules and kill switch are switched off and only the module protects
  the LAN. (a) Removing the package left the module's boot service copy `/etc/init.d/homensai-ov` (not a package file); at the next boot
  it found no program and set its boot block (forwarding off, drop-all) that only the removed module could lift: LAN without internet
  until SSH. (b) A firmware upgrade that keeps the settings kept `/etc/config` with GL's VPN switched off but not `/etc/homensai-ov`
  (the copy for the return, the mode) nor the package: no module, no protection, GL's VPN off - the LAN went out directly, silently.
  (c) A package upgrade left the module's daemon running the old code until a reboot.
- **What the product does now:**
  - **Removal** (`opkg remove`, `04-uninstall.sh`): with the mode not off (an unreadable mode file counts as on; a missing one counts
    as on while the copy for the return or the neutral files exist) the package's prerm runs the module's own return to GL (the one-shot
    form of the «Return control to GL» button) - since -83 only AFTER the last check of the Auto lifecycle guard (E82-05: its refusal no
    longer leaves «Own VPN» switched off already). A hold_gl block that waits for GL's VPN is waited for a bounded time (6 checks 10 s
    apart) and then ended by the removal itself (`hold-release`, like the «Remove the block» button): the module that would check GL's
    VPN is being removed, and a block without its module is no internet for good (E82-04). The removal goes ahead only when the mode
    reads off afterwards; otherwise VPN-OWN-233 refuses it, «Own VPN» keeps protecting the network and the monitoring service starts
    again. A package built through the SDK (the `default_prerm` wrapper) tells an upgrade apart the same way (E82-02); after a refusal the
    SDK wrapper stops the service and the hook starts it again 5 s later. Then the module's «setting off» (the confirmation withdrawn: a reinstall asks
    for it again) removes the boot service copy, its rc.d links and its NTP hotplug copy. The return can take a few minutes (GL's
    route wait).
  - **Package upgrade:** never returns GL. postinst replaces the boot service copy with the package file and, when the mode is `on`,
    restarts the module service: the stop keeps the kill switch and the tunnels, the start keeps live tunnels and runs the new daemon;
    the watchdog never counts a restart (F79-3/F80-3). Enabling/restoring/unknown are left to the module (new code at the next start).
  - **Firmware upgrade with kept settings:** `lib/upgrade/keep.d/homensai-vpn` now also keeps `/etc/homensai-ov/` (mode, the copy
    for the return, the neutral GL files, settings, secrets), `/etc/init.d/homensai-ov` and its links `S19`/`K89`. Packages are not
    kept, so at the first boot the kept boot service finds no module program: before netifd (S20) and GL's vpn-client (S95) it puts
    GL's VPN settings back from the kept copy in shell + the firmware's Lua/cjson (client autostart, the GL VPN rules, the route_policy
    switch, GL's uci network VPN rules; GL's hotplug and vpn-client links of the new firmware are left as they come), writes the mode
    off and logs VPN-OWN-234: GL boots its own VPN (and its own kill switch, if it had one) as before the mode. Without a readable copy
    (or when a uci write fails) it sets the boot block and logs VPN-OWN-235: the LAN stays closed rather than going out directly; every
    boot tries again; installing the package again resumes the mode or returns GL. The same path covers a forced removal
    (`opkg remove --force-remove`).
  - **a12-83 (review of -82):** (R82-05) when GL has a VPN of its own (clients it brings up by itself) and the setting «Hold the block until
    GL's VPN» is not off, the boot block stays after the return until one of those clients answers, at most 300 s after GL's VPN starts
    (VPN-OWN-262) - before, the LAN went by GL's rules for ~70 s without its VPN; (R82-04) the copy is read without lua-cjson too (a small
    JSON reader inside the service), and without a Lua interpreter VPN-OWN-235 says why=lua; (R82-02) the boot block also drops the DNS of
    every network to the router (:53 and :853); the owner's access (LuCI, SSH, DHCP) is untouched.
- **What is NOT verified:** (1) GL's own firmware upgrade (web page or `sysupgrade` with «keep settings») was never run with the mode
  on: that it keeps `/etc/config/*`, honours `lib/upgrade/keep.d/*` (incl. the rc.d symbolic links) and restores them before the first
  boot, and that GL's own first-boot scripts of the new firmware do not rewrite the VPN settings afterwards, is OpenWrt behaviour from
  knowledge, not a measurement. (2) The shell return was tested with stubs (uci, vpn-client) and Lua 5.1/cjson on Debian sh (dash) and
  syntax-checked with BusyBox ash; not on the router. (3) The removal and upgrade hooks were tested with stubs only; that `opkg remove`
  aborts on a failing prerm and that `opkg install` of a newer version runs the old prerm with `upgrade` is opkg 21.02 behaviour from the
  earlier lifecycle work, not re-measured here. (4) A firmware upgrade made while an OLDER package (without this keep list) is installed
  keeps nothing of the module: (b) still happens. **Always press «Return control to GL» before a firmware upgrade** and enable the mode
  again after it.
- **Way out of VPN-OWN-235 without the package (SSH):** `nft delete table inet homensai_ov_guard; sysctl -w net.ipv4.ip_forward=1`; the
  LAN then follows GL's settings as they are: check GL's VPN.
- **★ For developers:** `router/package_hooks.py` (prerm own_return / own_cleanup, postinst block after the Auto restart),
  `router/files/usr/lib/homensai-ov/service/homensai-ov.init` (`ov_orphan`), `router/files/lib/upgrade/keep.d/homensai-vpn`; tests
  `router/tests/test_ownvpn_package_lifecycle.py`. The prerm uses a local shell copy of «who owns the tunnels» (to be merged with the
  unified check of A81-01/04).

## L-19 · «Own VPN» switches GL's VPN off completely: what is covered and what is not (MITIGATED; stand check pending)
- **Codes:** VPN-OWN-280 (005-015-280, what of GL's VPN family the hand-off took), VPN-OWN-281 (005-015-281, what the return gave back),
  VPN-OWN-157 (items hooks / fwrule / cron / services / leftovers taken again), VPN-OWN-158 (a record could not be given back).
- **What happened before (-83 stand, 26.11):** with the mode on, GL's iptables hooks of its VPN stayed attached (left by GL's rtp2.sh after a
  return to GL), its fw3 rule `explict_vpn_drop_wan_leaked` was on, the mptun cron line ran every minute, the init links of openvpn,
  openvpn_init_tap_s2s, gl_s2s, tor and zerotier were enabled and the DNS files of GL clients that were down stayed in /tmp.
- **What the product does now (a12-84):** on the hand-off and at every check of the healer (once a minute, no back-off for the cheap
  items) the module detaches GL's VPN jumps from the kernel's own chains (GL's chains stay as they are), switches GL's fw3 VPN rules off
  (uci enabled=0 + the kernel rule; no firewall reload), parks GL's mptun cron file and line, removes the init links of GL's VPN-family
  services (openvpn, openvpn_init_tap_s2s, gl_s2s, tor, zerotier, tailscale, mptun) and stops one that runs, deletes the DNS leftovers
  of GL clients that are down. The state before lies in `/etc/homensai-ov/gl-neutral` (flash); «Return control to GL» gives it back
  after GL's own start (link names, rule places, uci values, the cron line, a service that ran), also after a package removal without
  the module (the kept boot service, VPN-OWN-234 `full=`).
- **Not covered:** (1) edgerouter (GL's drop-in gateway: a network mode, not a VPN) and kmwan (WAN failover) are left alone; (2) Tailscale and
  ZeroTier are remote access to the router, not the network's VPN: switched on in GL (uci enable 1) they are left running and named once
  (VPN-OWN-282); off in GL their autostart goes (Fable F84-03, decision 26.11). The uci `enable` switches of tor / mptun are not changed -
  with a switch on, GL's own hotplug may start the service again; the healer stops it at its next check; (3) firmware with fw4 (nft) builds
  GL's VPN hooks in nft tables, which this item does not read: the item is shown «not checked» and VPN-OWN-283 says so (F84-08); (4) when GL has not rebuilt one of its chains at the return (a boot with the
  mode on), the jump into it is skipped and the later jumps of that chain keep their order but not an exact index; (5) after a package
  removal without the module, GL's fw3 VPN rules come back in uci and reach the kernel at GL's next firewall load.
- **a12-86 (stand -85, 26.11 22:10):** the DNS leftovers of a GL client that is down stayed while a STALE per-client config of
  GL (/var/etc/dnsmasq.conf.<client>, no process) named them. Now only the config of a RUNNING dnsmasq (its pid, its -C /
  --conf-file) keeps a file; the stale per-client configs of down clients go with the files they name. Only the healer removes them
  (mode «on»), only files older than 5 min of a client with autostart 0, each checked again right before it goes (Nano n86left):
  a client GL is starting (a return to GL, its config just written) keeps its files.
- **Fable review of -84 (F84-01..12):** the healer is bounded inside the daemon's tick (the family read <= 15 s, one family command
  <= 20 s per tick, a heartbeat after each: the watchdog never returns the router to GL because of it); a family piece that keeps failing
  is retried with a growing pause and nothing is written to flash when nothing changed; a GL fw3 VPN rule that appears while the mode
  runs is added to the record and comes back too; GL's openvpn service is stopped through procd, never through its init script; with
  the module DNS on, GL's AdGuard Home port 3053 is denied from the networks like :53 (and in the boot block); the records are written
  through a new file + rename, the cron marker before GL's file moves.
- **★ For developers:** `router/files/usr/lib/homensai-ov/py/ov_plan.py` (FULL_LIB, full_off_text / full_on_text / FULL_READ, gl_drift,
  gl_heal_cmd, gl_diff), `ov_main.py` (gl_full_take / gl_full_give / _full), the Lua twins, `homensai-ov.init` (`ov_orphan_full`); tests
  `router/ownvpn/tests/test_ov_glfull84.py` (the shell texts against an iptables / uci / ubus emulation), `router/tests/test_ownvpn_package_lifecycle.py`.

## L-20 · «Own VPN» and the GL firmware upgrade: the pre-upgrade return, the boot compatibility check (MITIGATED in a12-108; a real sysupgrade with the mode on is NOT yet run on the stand)
- **Codes:** VPN-OWN-480 (005-015-480, the firmware is in the compatibility list), VPN-OWN-465 (005-015-465, the firmware changed and is
  in the list), VPN-OWN-466 (005-015-466, the firmware or board is not verified for this version: «Own VPN» stays off, the enable is
  refused, a red bar on every page), VPN-OWN-467 (005-015-467, before the upgrade control went back to GL), VPN-OWN-468 (005-015-468, that
  return did not finish - the kept boot service catches it), VPN-OWN-469 (005-015-469, the program is gone and the mode is off: the kept
  service removed itself). Owner 29.11.2026 20:02 / 20:13.
- **What the product does now:** (1) `/lib/upgrade/homensai-ov.sh` (a package file) puts a hook FIRST into `sysupgrade_init_conffiles`,
  which `/sbin/sysupgrade` runs after the image check and before the list of kept files is made, for a real upgrade that keeps the
  settings (the GL page runs the same `sysupgrade` through `/usr/bin/one_click_upgrade`); the hook runs `/etc/init.d/homensai-ov
  fw_prepare`: the module's own return to GL (the hold rules, at most 180 s), else the settings part of the return in shell from the kept
  copy; the result is a kept record that the reinstalled module says once (467 / 468). (2) The kept boot service returns GL from the copy
  at the first boot when the program is gone (VPN-OWN-234, since a12-82) and now removes itself once the mode is off and no block waits
  (469). (3) Every start of the service, the package install and every enable run the firmware compatibility check (board + GL version +
  the pinned hash of GL's vpn-client script + wg / nft / the WireGuard protocol; the fingerprint of the last check is kept in
  `/etc/homensai-ov/fw-compat.json`); not verified = VPN-OWN-466, the module does not take control (its `early` does not run on that
  firmware: the shell block holds the LAN and the daemon's boot returns GL), the enable is refused, no override. The recovery kit uses
  `service/homensai-ov-fwcompat.sh` with the list `fw-compat.json` of the package it installs.
- **What cannot be guaranteed:** (a) an upgrade WITHOUT «Keep settings» (`sysupgrade -n`, the GL checkbox off) - no hook runs and the whole
  overlay is erased: the module, its settings and GL's VPN settings are gone; the router boots like a new GL router whose internet goes
  directly until GL's VPN is set up again (restore a GL backup, or the USB kit `--mode full`). (b) `sysupgrade -f <backup>` restores the
  settings of that backup; no hook runs - when that backup was taken with the mode on, the kept boot service returns GL at the first boot
  (234 / 262 / 235). (c) A power cut during the flash itself is the GL loader's matter. (d) A firmware upgrade made while an older package
  (before a12-108) is installed has no pre-upgrade hook: only the boot path (234 / 235) applies. (e) Not yet measured: a real sysupgrade
  with the mode on (the stand plan of a12-108), GL's own first-boot scripts (`/etc/uci-defaults/99-vpn-client` and others of the new
  firmware) after the return.
- **★ For developers:** `router/files/lib/upgrade/homensai-ov.sh`, `homensai-ov.init` (`fw_prepare`, `ov_fwcheck`, `ov_gone`),
  `py/ov_gate.py` `fw_compat` + `py/ov_main.py` `fw_check` / `fw_view` (Lua twins), `fw-compat.json`, `service/homensai-ov-fwcompat.sh`,
  the page bar `router/ui/shell.js` `fwBanner`; tests `router/ownvpn/tests/test_ov_fw108.py`, `router/tests/test_a12108_fw_ui.js`.

## L-21 · The GL / LuCI settings backup holds the secrets of «Own VPN» in clear - keep it like a password (ARCHITECTURE)
- **What:** the settings backup of the GL admin page or LuCI («Backup», `sysupgrade -b`) is a plain, unencrypted `.tar.gz` archive of the
  kept files. «Own VPN» keeps its settings in `/etc/homensai-ov/`, which is a kept directory (it must survive a firmware upgrade with
  «Keep settings»), so the archive carries: `secrets.json` (the WireGuard private keys and the OpenVPN logins and passwords of the
  module), `usb-pin.json` (the salted hash of the 4-digit stick PIN: with 10 000 possible PINs it is found offline in under a second -
  no hash can protect 4 digits), `usb-stick-key.json` (the router key of the stick trust marks: with it a mark for a known stick
  identity can be made) and the rest of the module settings. GL's own VPN settings and the Telegram token are in the same archive anyway.
- **What it means:** whoever gets the archive gets the VPN accounts and can learn the stick PIN. «Restore from backup» writes
  `/etc/homensai-ov/*` back, so an administrator of the LuCI / GL page can also replace the PIN this way: against a person who is already
  an administrator of the router the PIN is a speed bump, not a boundary (it guards the stick actions on the page and in Telegram).
- **What to do:** keep the backup archive like a password - only on your own computer or an encrypted storage, never in a chat, an e-mail
  to others or a public cloud folder; delete old archives you do not need. The USB stick copy of the module settings is different: it is
  encrypted with your recovery phrase (only the settings without secrets go there in clear).
- **Why not fixed now:** the files must stay in the kept list (`/lib/upgrade/keep.d/homensai-vpn`), otherwise a firmware upgrade with
  «Keep settings» would lose the module's accounts; GL's backup format has no encryption. Possible later: drop `usb-stick-key.json` from
  the kept list (the marks are made again with a new key), an encrypted export of the module's own settings.
- **★ For developers:** `router/files/lib/upgrade/keep.d/homensai-vpn`, `py/ov_stick.py` (PIN_FILE, KEY_FILE), the Help topic
  «USB stick: trust, the PIN and Telegram»; security review of -111 (L-5).

## L-22 · Internet-loss recording does not run while GL holds the control (MITIGATED; for -112)
- **Codes:** VPN-OWN-669 (005-015-669, internet lost), VPN-OWN-670 (005-015-670, internet back), VPN-OWN-671 … 676 (daily summary, fold, kernel and system-log lines, previous boot, short drop), VPN-OWN-687 / 688 (DNS through the tunnel), VPN-OWN-689 (acceleration state).
- **What happens:** the recording of internet losses on the stick and the Telegram mode «Only when the internet is lost» work only while «Own VPN» holds the control. While GL's own VPN holds the control (the mode is off or was handed back to GL), no loss is recorded and no loss message is sent; an episode that began before the hand-over is closed at the hand-over (VPN-OWN-670).
- **Why not fixed now:** the probe that tells a loss from a normal state runs through the module's own carrier of the channel; with GL in charge the module has no carrier of its own. A way to record losses in the GL mode is for -112.
- **What the product does now:** the gap is stated in the Help; the daily summary (VPN-OWN-671) covers only the time the module held the control.
- **★ For developers:** the internet-loss recording of `py/ov_main.py` (status.netloss), codes in `py/ov_codes.py`, Help topic «What problems the project solves».

## L-23 · Name resolution at import over the WAN (MITIGATED; for -112)
- **What happens:** when a server is imported or completed from the provider's list (VPN-OWN-679, 681, 682), the module resolves names only through its own VPN tunnel (VPN-OWN-680: with no live tunnel nothing is asked). At an import with no tunnel yet (the very first import, before any module tunnel exists) the name is not resolved over the WAN, so such a server waits for the check (VPN-OWN-678) until a tunnel is alive.
- **Why not fixed now:** the rule is that nothing about the provider is asked directly over the internet (it would show the router's real address and break the kill switch). A safe resolution at import over the WAN is for -112.
- **What the product does now:** servers wait in the state «waits for the check» and join the module copy as soon as a live tunnel exists (VPN-OWN-679).
- **★ For developers:** `py/ov_autopool.py`, Help topic «Why a VPN provider's servers disappear».

## L-24 · Provider auto-pool: a longer walk (MITIGATED; the limit is configurable)
- **Codes:** VPN-OWN-684 (005-015-684, refreshed), VPN-OWN-685 (no refresh), VPN-OWN-686 (off), VPN-OWN-692 (address changed), VPN-OWN-690 (key changed).
- **What happens:** the auto-pool adds live NordVPN servers of the cities and protocols in use to the module copy. By the golden rule every live OpenVPN server gets a login before the module gives up on the protocol, so with a big pool the walk over the servers of one protocol is longer, and every login spends the account's pace budget (the pause between logins, the number of logins in 10 minutes).
- **Why not fixed now:** cutting the walk short would break the golden rule (all live servers of the protocol first).
- **What the product does now:** the pool size is limited by the settings `autopool_max` (per city and protocol) and `autopool_every` (refresh period); the pool can be switched off (`autopool`, VPN-OWN-686). The check of a long walk on the router runs in the night acceptance.
- **★ For developers:** `py/ov_autopool.py`, `py/ov_main.py` (the walk), the settings page «Own VPN».

## L-25 · Golden rule and judge: rare paths left open after the 149 audit (THEORETICAL; recorded by the review stop rule 21.12)
- **Codes:** VPN-OWN-560 (005-015-560, provider failover), VPN-OWN-575 (005-015-575, lane return), VPN-OWN-120 (005-015-120, OpenVPN start failure).
- **What happens:** the Codex 6.3 and Opus audits of 149 (22.12) found paths that neither the stand nor the fault matrices 144–148 have shown: (a) a transient OpenVPN process-start failure (VPN-OWN-120) counts as the end of that member's walk until its back-off ends; (b) a lane's route may follow the pair's device before the current tick's readiness check; (c) an OpenVPN carrier is declared dead by its ping/traffic counters, not only by a site verdict; (d) after a power cut while the LAN was on the reserve, the boot path opens the main pair's route before a fresh site answer (the kill switch holds, there is no plain-WAN leak); (e) an OpenVPN pre-auth answer may start a test login before the WireGuard walk ends; (f) the provider's dark timer is not frozen while the WAN is down (the bridge itself is held by the WAN guard since 149); (g) FIXED in 149: a reserve server that answers ping while the readiness map stays unsure (e.g. 1 of 6 sites) is waited for at most 30 s, then the reserve goes to its next server (VPN-OWN-573 why=unconfirmed); (i) Codex r5: a server that carries the LAN, answers ping and opens only some of the sites («unsure») stays the carrier: the internet works through it in part, and a change on every such check would only add switches; since 149 the spare tunnels and the reserve wait at most 30 s for a confirmation, the lanes as before; (j) Codex r5: for up to two site checks (about 10 s) after a server stopped opening sites while still answering ping, the page and the loss journal still say «internet works»; (k) Codex r5: the steady time for the return to the main provider counts the answers of the tunnel, the return itself needs a fresh site «yes»; (l) Codex r8: when the reserve provider is switched off while the LAN goes through its OpenVPN, the WireGuard tunnel of the same account comes up 1-2 seconds before the OpenVPN session is closed; the LAN is already on the main provider then; (h) the random harness ov_stateful111 trusts the act's own `silent` count (the agent's fuzz149.py checks it independently).
- **Why not fixed now:** each fix changes the core architecture (readiness of lanes, carrier verdicts, boot routing) or adds state, and none has field evidence; by the owner's stop rule of 21.12 such findings are recorded, not fixed.
- **What the product does now:** the LAN never leaves the VPN on any of these paths (kill switch); the fault matrix after every install watches for them.
- **★ For developers:** `private/proof149/COMPARE-golden-agent-vs-codex.ru.md`, `private/proof149/codex149-golden-REPORT.md`; `py/ov_provctl.py` (exhausted, _auto_ok), `py/ov_main.py` (ovpn_waits, boot), `py/ov_model.py` (lane route).

## L-26 · Unreadable files at the start of the module (RARE; recorded by the review stop rule 21.12)
- **Codes:** VPN-OWN-103 (005-015-103, settings.json could not be read).
- **What happens:** found while fixing 149, never seen on a router: (a) settings.json that cannot be read exactly at the start keeps the module in its strictest variant until its next restart, even when the file is readable again; (b) a mode.json that cannot be read at the boot leads to the return to GL (recorded decision A81-10); (c) the recovery kit's key: when the old key cannot be read and the new one cannot be written either, the old file is removed; (d) a write of the copy ended by an ERROR (not a power cut) inside the living daemon is put back only at the daemon's next start.
- **Why not fixed now:** each needs a flash read or write error at one exact moment; no field evidence.
- **What the product does now:** nothing goes past the VPN on any of these paths; a restart of the module ends (a) and (d); for (c) create the key again.
- **★ For developers:** `py/ov_main.py` (settings_reload, store_write, store_recover, usb_keygen).

## L-27 · The judge and the reserve provider: rare cases left in 150 (THEORETICAL except (c); written down by the stop rule of 21.12)
- **Codes:** VPN-OWN-092 (005-015-092, the tunnel does not answer), VPN-OWN-328 (005-015-328, the action is not supported), VPN-OWN-565 (005-015-565, the reserve provider does not answer), VPN-OWN-012 (005-015-012, a server change).
- **What happens:** (a) a tunnel nobody sends anything through, whose server drops ping, DNS, all six check sites and both addresses 1.1.1.1 and 9.9.9.9 at once, is judged dead after 11 s (40 s in 149); any traffic of the home network prevents it. (b) If the router clock is wrong at a start during an outage, the certificates of the sites do not pass and the reserve is not confirmed until the clock is right. (c) “Switch here” onto the OpenVPN of a reserve provider that allows one connection is not carried out while its WireGuard is up: the page answers VPN-OWN-328, the module writes VPN-OWN-565. (d) If every server of the main provider shakes hands but passes no data, the module goes round them every 11 s and writes the model to flash with every change.
- **Why it is not fixed now:** (a) without traffic such a tunnel cannot be told from a dead one; (b) a certificate cannot be checked without the time, and an answer without one is not safe to accept; (c) it needs its own order “WireGuard down, OpenVPN login, back on failure”; (d) a pause between the rounds is a timing setting, the owner decides it.
- **What the product does now:** on none of these paths does the network leave outside the VPN. For (c) choose a reserve with WireGuard; during an outage the reserve's OpenVPN comes up by itself.
- **★ For developers:** `py/ov_judge.py` (rule 7, addr_proven), `py/ov_provctl.py` (_on_primary, _maintain, _session_guard), `py/ov_main.py` (cmd_switch, server_now); `tests/test_ov_fix150.py`.

## L-28 · The judge does not see a tunnel that loses only big packets (seen only in an artificial fault, 23.12)
- **Codes:** VPN-OWN-706 (005-015-706, the sites answer, the server stays).
- **What happens:** if the path drops packets over about 1200 bytes and reports nothing (a PMTU black hole), ping and the module's small site checks pass, so the server is kept. A home device with a big first TLS packet (OpenSSL 3.5, current browsers) opens nothing; a device with a small one notices nothing. Measured in the fault matrix on the MT6000 with 147: about 148 s, the whole fault, 2 runs of 2.
- **Why it is not fixed now:** the fault was made by a firewall rule; no router has shown it in real work. It needs a check with a big packet and a rule for what to do when only that check fails.
- **What the product does now:** nothing leaves outside the VPN. “Switch here” moves the network to another server by hand.
- **★ For developers:** `py/ov_judge.py` (web_script: the size of the request); planned after 150.

## L-29 · Owner commands and the reserve: rare orders of events left in 150 (THEORETICAL; found by reading the code 23.12, stop rule of 21.12)
- **Codes:** VPN-OWN-012 (005-015-012, a server change), VPN-OWN-034 (005-015-034, the channel changed its tunnel), VPN-OWN-568 (005-015-568, the one session of the reserve goes to another tunnel).
- **What happens:** (a) “Switch here” on an OpenVPN server while its login has to wait: the network moves to OpenVPN through the server that is connected already, not through the chosen one. (b) Fixed in 152: “Switch here” on the tunnel that carries during a bridge ends the bridge. (c) While the module tries WireGuard servers by the owner's command, OpenVPN carries the network and is not checked for up to 10 s per silent server. (d) When the reserve provider with one connection changes its server, both of its servers are known to the router for up to 10 s. (e) Two checks begun at the same moment count as two failures. (f) A power cut in the second between two files: a command onto the reserve that is already done can be carried out once more.
- **Why it is not fixed now:** none has been seen on a router. (a) and (f) need one record for a command that several processes share; for (c) a wait in the background makes the command about three times slower when servers are dead; (d) was not refused by the provider in any fault matrix.
- **What the product does now:** on none of these paths does the network leave outside the VPN. Press “Switch here” again for (a).
- **★ For developers:** `py/ov_main.py` (server_now, owner_walk_step, set_manual, prov_move), `py/ov_online.py` (note), `py/ov_plan.py` (peers of one device).

## L-30 · Rare cases of the logic audit of 151, left in 152 (23.12)
- **Codes:** VPN-OWN-175 (005-015-175, the bridge), VPN-OWN-159 (005-015-159, every server of the protocol was tried), VPN-OWN-568 (005-015-568, the reserve).
- **What happens:** (a) If every server of the main provider shakes hands but passes no data, the reserve provider takes over after 28 to 118 s; servers that do not answer at all are replaced after 17 s. (b) OpenVPN chosen by hand stays silent longer than the round through all its servers takes: the choice is forgotten, and the network stays on WireGuard after OpenVPN answers again. (c) Behind a bridge the search can stop at a server that answers ping but opens only one or two check sites out of six; the network stays on the other protocol and works. (d) After a 20 s break of the provider's line, OpenVPN was judged dead 5 s after the line came back, and the network went to WireGuard (seen once, MT6000 23.12).
- **Why it is not fixed now:** (a), (b) and (d) change rules or times that the owner set, so the owner decides; (c) has been seen only in the model.
- **What the product does now:** on none of these paths does the network leave outside the VPN. For (b) and (c) press “Switch here”.
- **★ For developers:** `py/ov_provctl.py` (_silent), `py/ov_main.py` (manual_holds), `py/ov_ctl.py` (the time limit of a partial server).

## L-31 · Findings of the full reading of 152, left in 153 (24.12)
- **Codes:** VPN-OWN-568 (005-015-568, the only session of the reserve moves to another tunnel), VPN-OWN-575 (005-015-575, a line is back from the reserve), VPN-OWN-522 (005-015-522, the connection was poor for too long).
- **What happens:** (a) If a change of the tunnel of a one-connection reserve provider breaks half way, the module can take the new tunnel for up before the former one is closed. (b) The background check of spare servers can take the only connection of the reserve provider. (c) A line on the reserve whose own second protocol answers again can come back before its return time. (d) Two processes that find an abandoned lock at the same moment could in theory both take it. (e) The number of working servers in the editor of “Servers and lines” is counted from the draft, not from the core. (f) At about 50 % loss, when the sites open now and then, the server is not changed.
- **Why it is not fixed now:** (a) to (e) were found by reading the code, no router has shown them, and a fix changes the order of the core's steps; (f) is a threshold the owner set.
- **What the product does now:** on none of these paths does the network leave outside the VPN.
- **★ For developers:** `py/ov_provctl.py` (_session_guard, decide_lane_reserve), `py/ov_ctl.py` (warm_pick), `py/ov_main.py` (lock_break), `py/ov_servers.py` (alive_n), `py/ov_online.py` (_nos).

## L-32 · Findings of the review of 155, left in 155 (25.12)
- **Codes:** VPN-OWN-098 (005-015-098, too many attempts in a short time), VPN-OWN-073 (005-015-073, a line has no working server).
- **What happens:** (a) An attempt of a line counts twice against the limit of attempts per minute, so after three silent servers the next step waits up to about 30 s longer. (b) A successful change of a line's server starts the count of the main channel's silent servers anew. (c) A line that has moved to its other protocol checks the blocked servers of the first one only when their block ends (about 30 minutes); its sites work meanwhile. (d) When every server of the main provider is silent, the continuous test can ask a server again whose last answer proved useless; this can delay another server by one round.
- **Why it is not fixed now:** (a) and (b) are older than 155 and change how attempts are counted for every channel; in (c) the line works; (d) was found by reading the code, no router has shown it.
- **What the product does now:** on none of these paths does the network leave outside the VPN.
- **★ For developers:** `py/ov_ctl.py` (after, start_pending, _async_action, _recover_pick, decide_lanes / lmove).

## L-33 · What the big packet check sees (162, 29.12)
- **Codes:** OWN-BIG-PACKET-LOST · VPN-OWN-717 · 005-015-717; OWN-BIG-PACKET-PATH · VPN-OWN-718 · 005-015-718.
- **Seen:** large packets lost on the way OUT of the router (the fault of the matrix: mtu_blackhole).
- **Not seen:** large packets lost only on the way IN - the usual HTTPS requests of the check fail too, the round is «unknown» and this
  check does not reject the server.
- **Depends on:** HTTPS to 1.0.0.1 and 9.9.9.9 (or the tunnel's own two targets). When they cannot be reached, the check says nothing.
