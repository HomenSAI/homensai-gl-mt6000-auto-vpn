#!/bin/sh
# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
# a12-72: the simulation of usr/sbin/homensai-vpn-kmemwatch (the tiny ash memory guard) over FAKE /proc files; no router, no real reboot
# (HV_SYSRQ is a plain file). Run it with the shell of the router: busybox ash (docker run --rm -v <repo>:/w:ro alpine:3 sh /w/router/tests/kmemwatch_sim.sh).
# Each case plays a list of "uptime MemAvailable_kB SUnreclaim_kB load" samples, 5 s apart, through the guard (HV_TICK stub = the next sample).
# Prints "ok <name>" / "FAIL <name>: why" and ends with "kmemwatch_sim: N cases OK" (exit 0) or the number of failures (exit 1).
HERE=$(cd "$(dirname "$0")" && pwd)
GUARD=${GUARD:-$HERE/../files/usr/sbin/homensai-vpn-kmemwatch}
SH=${KMEMWATCH_SH:-sh}
FAILS=0 CASES=0 DIRS=

new_case() { # new_case NAME -> sets D, creates the fake tree and the stubs
	NAME=$1
	D=$(mktemp -d)
	DIRS="$DIRS $D"
	mkdir -p "$D/proc" "$D/etc" "$D/bin"
	: > "$D/scenario"
	echo 0 > "$D/n"
	printf 'net_freeze_reboot=1\n' > "$D/uci.conf"
	cat > "$D/bin/uci" <<'EOF'
#!/bin/sh
# uci -q get homensai_vpn.main.KEY
key=${3#homensai_vpn.main.}
if [ "$key" = net_freeze_reboot ] && [ -f "$D_UCI/uci.fail" ]; then   # the first N readings of the option fail (uci or its fork)
	c=$(cat "$D_UCI/uci.fail"); if [ "$c" -gt 0 ]; then echo $((c - 1)) > "$D_UCI/uci.fail"; exit 1; fi
fi
v=$(grep "^$key=" "$D_UCI/uci.conf" | head -n 1 | cut -d= -f2)
[ -n "$v" ] || exit 1
echo "$v"
EOF
	cat > "$D/bin/logger" <<'EOF'
#!/bin/sh
shift 2
echo "$*" >> "$D_UCI/log"
EOF
	cat > "$D/bin/tick" <<'EOF'
#!/bin/sh
n=$(cat "$D_UCI/n"); n=$((n + 1)); echo "$n" > "$D_UCI/n"
line=$(sed -n "${n}p" "$D_UCI/scenario")
[ -n "$line" ] || exit 1
set -- $line
echo "$1.50 0.00" > "$D_UCI/proc/uptime"
printf 'MemTotal:  491320 kB\nMemFree:  10000 kB\nMemAvailable:  %s kB\nSlab:  150000 kB\nSUnreclaim:  %s kB\n' "$2" "$3" > "$D_UCI/proc/meminfo"
echo "$4 1.00 1.00 1/100 1234" > "$D_UCI/proc/loadavg"
EOF
	chmod +x "$D/bin/uci" "$D/bin/logger" "$D/bin/tick"
}

sample() { echo "$1 $2 $3 $4" >> "$D/scenario"; } # sample UP MA SU LOAD

# run the guard over the scenario; sample 1 is the starting state
run_guard() {
	local first
	first=$(sed -n 1p "$D/scenario"); sed -i 1d "$D/scenario"
	set -- $first
	echo "$1.50 0.00" > "$D/proc/uptime"
	printf 'MemAvailable:  %s kB\nSUnreclaim:  %s kB\n' "$2" "$3" > "$D/proc/meminfo"
	echo "$4 1.00 1.00 1/100 1234" > "$D/proc/loadavg"
	: > "$D/sysrq"
	D_UCI=$D PATH="$D/bin:$PATH" HV_PROC="$D/proc" HV_UCI="$D/bin/uci" HV_TICK="$D/bin/tick" HV_WAIT=true HV_SYSRQ="$D/sysrq" \
		HV_PERSIST="$D/etc" HV_STATE_TMP="$D/state" HV_OVERLAY_PERSIST="$D/overlay" HV_OOM_FILE="$D/oom" HV_EVID_WAIT=0 \
		$SH "$GUARD" > "$D/out" 2>&1
	# the background collector of the evidence: wait for it (only a reboot starts one)
	if rebooted; then sleep 1; fi
}

rebooted() { [ "$(cat "$D/sysrq" 2>/dev/null)" = b ]; }

verdict() { # verdict WANT(reboot|none) [why]
	CASES=$((CASES + 1))
	if [ "$1" = reboot ]; then rebooted || { echo "FAIL $NAME: no reboot expected sysrq b; out: $(cat "$D/out")"; FAILS=$((FAILS + 1)); return; }
	else rebooted && { echo "FAIL $NAME: rebooted, must not"; FAILS=$((FAILS + 1)); return; }; fi
	[ "$(cat "$D/oom")" = -1000 ] || { echo "FAIL $NAME: oom_score_adj is '$(cat "$D/oom")', want -1000"; FAILS=$((FAILS + 1)); return; }
	echo "ok $NAME"
}

fail() { CASES=$((CASES + 1)); FAILS=$((FAILS + 1)); echo "FAIL $NAME: $1"; }

# ---- 1. the hang of 23.11 17:25: SUnreclaim 49 -> 102 MB at ~1 MB/s, MemAvailable bounces back after the OOM kills ----
new_case "hang: su 49 -> 102 MB, MemAvailable 55-60 MB after the OOM kills: reboots, record + evidence"
up=600
for i in 1 2 3 4 5 6; do sample $up 70000 49000 2.0; up=$((up + 5)); done
su=49000
while [ $su -lt 104448 ]; do su=$((su + 5000)); sample $up 58000 $su 25; up=$((up + 5)); done
for i in 1 2 3 4 5 6 7 8 9 10 11 12; do sample $up 58000 104448 30; up=$((up + 5)); done
mkdir -p "$D/overlay"; printf 'line1\nline2\n' > "$D/overlay/hb.log"
run_guard
verdict reboot
rec=$(cat "$D/etc/net-kmem-ash-record" 2>/dev/null)
case "$rec" in "KMEM-ASH wall="*"reason=su_"*"evidence=$D/overlay/net-kmem-ash-evidence") ;; *) fail "record wrong: $rec";; esac
for f in meminfo.txt dmesg.txt slabinfo-top.txt ps.txt hb-last.txt; do [ -f "$D/overlay/net-kmem-ash-evidence/$f" ] || fail "evidence file $f missing"; done
grep -q "NET-FREEZE-KMEM-ASH-REBOOT" "$D/log" || fail "no log line with the code"
[ -f "$D/etc/net-kmem-ash-last" ] || fail "no last-reboot stamp"
[ ! -s "$D/etc/net-kmem-ash-last" ] || fail "the stamp of a reboot that did not happen (sysrq is a plain file here) was kept: '$(cat "$D/etc/net-kmem-ash-last")'"

# ---- 2. an ordinary OOM without kernel slab growth never reboots ----
new_case "ordinary OOM: MemAvailable 15 MB, load 40, SUnreclaim 50 MB for 10 minutes: no reboot"
up=600; i=0
while [ $i -lt 120 ]; do sample $up 15000 51200 40; up=$((up + 5)); i=$((i + 1)); done
run_guard
verdict none

# ---- 3. the normal day (SUnreclaim 47-50 MB, MemAvailable 60-77 MB, load up to 7.8) ----
new_case "normal day: su 47-50 MB, ma 60-77 MB, load 2-7.8: no reboot"
up=600; i=0
while [ $i -lt 240 ]; do
	case $((i % 4)) in 0) sample $up 63488 51200 2.0;; 1) sample $up 78848 50176 7.8;; 2) sample $up 61440 48128 3.0;; 3) sample $up 63000 50500 5.0;; esac
	up=$((up + 5)); i=$((i + 1))
done
run_guard
verdict none
[ -f "$D/state" ] || fail "no sign of life in RAM"
grep -q "^KW up=.* en=1 su_kb=.* H=-1 G=-1 L=-1 M=-1" "$D/state" || fail "the sign of life is wrong: $(cat "$D/state")"
[ "$(grep -c . "$D/state")" = 1 ] || fail "the sign of life is not one line"

# ---- 3b. a12-72b: the branches of the hang of 21:23 (SUnreclaim stuck at 79.7 MB, MemAvailable 150 MB) ----
new_case "su_mid: su 76 MB, MemAvailable 150 MB, load 2 for 70 s: reboots (60 s hold), the sign of life is on the stand's overlay"
mkdir -p "$D/overlay"
up=600
i=0; while [ $i -lt 17 ]; do sample $up 150000 77824 2.0; up=$((up + 5)); i=$((i + 1)); done
run_guard
verdict reboot
grep -q "reason=su_mid" "$D/etc/net-kmem-ash-record" || fail "reason is not su_mid: $(cat "$D/etc/net-kmem-ash-record")"
grep -q "^KW up=" "$D/overlay/kmemwatch.state" || fail "no sign of life on the overlay"
new_case "su_mid: su 76 MB for 55 s only: no reboot"
up=600
i=0; while [ $i -lt 12 ]; do sample $up 150000 77824 2.0; up=$((up + 5)); i=$((i + 1)); done
for i in 1 2 3 4 5 6 7 8 9 10; do sample $up 150000 50000 2.0; up=$((up + 5)); done
run_guard
verdict none
new_case "su 69 MB (under the 70 MB mid mark), MemAvailable 150 MB for 10 minutes: no reboot"
up=600; i=0
while [ $i -lt 120 ]; do sample $up 150000 70656 2.0; up=$((up + 5)); i=$((i + 1)); done
run_guard
verdict none
new_case "su_ma: su 66 MB and MemAvailable 39 MB for 35 s: reboots (30 s hold)"
up=600
for i in 1 2 3; do sample $up 150000 50000 2.0; up=$((up + 5)); done
i=0; while [ $i -lt 9 ]; do sample $up 39936 67584 2.0; up=$((up + 5)); i=$((i + 1)); done
run_guard
verdict reboot
grep -q "reason=su_ma" "$D/etc/net-kmem-ash-record" || fail "reason is not su_ma: $(cat "$D/etc/net-kmem-ash-record")"
new_case "su 66 MB and MemAvailable 41 MB (not low): no su_ma"
up=600; i=0
while [ $i -lt 40 ]; do sample $up 41984 67584 2.0; up=$((up + 5)); i=$((i + 1)); done
run_guard
verdict none
new_case "su 60 MB and MemAvailable 20 MB (under the 65 MB floor): no reboot"
up=600; i=0
while [ $i -lt 40 ]; do sample $up 20480 61440 2.0; up=$((up + 5)); i=$((i + 1)); done
run_guard
verdict none
new_case "su_grow: +21 MB in 35 s to 83 MB, MemAvailable 150 MB: reboots after 20 s of the growth signal"
up=600
for i in 1 2 3 4 5 6; do sample $up 150000 50000 2.0; up=$((up + 5)); done
su=50000
for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14; do su=$((su + 3000)); [ $su -gt 85000 ] && su=85000; sample $up 150000 $su 2.0; up=$((up + 5)); done
run_guard
verdict reboot
grep -q "reason=su_grow" "$D/etc/net-kmem-ash-record" || fail "reason is not su_grow: $(cat "$D/etc/net-kmem-ash-record")"

# ---- 4. su 92 MB for only 25 s: not held 30 s ----
new_case "su 92 MB for 15 s only (under the 20 s growth hold too): no reboot"
up=600
for i in 1 2 3; do sample $up 60000 50000 2.0; up=$((up + 5)); done
for i in 1 2 3 4; do sample $up 56000 94208 4.0; up=$((up + 5)); done
for i in 1 2 3 4 5 6; do sample $up 60000 50000 2.0; up=$((up + 5)); done
run_guard
verdict none

# ---- 5. the boot grace: hard from uptime 100, nothing before 300 s ----
new_case "boot grace: su 100 MB from uptime 100 to 290: no reboot"
up=100
while [ $up -lt 295 ]; do sample $up 56000 102400 4.0; up=$((up + 5)); done
run_guard
verdict none
new_case "boot grace over: su 100 MB, the first sample at 300 s and later: reboot"
up=100
while [ $up -lt 340 ]; do sample $up 56000 102400 4.0; up=$((up + 5)); done
run_guard
verdict reboot

# ---- 6. the rate limit: one reboot per 30 min of wall time; the clock behind the last reboot holds ----
now=$(date +%s)
new_case "rate limit: the last reboot 100 s ago: no reboot, ONE log line with the code VPN-SYS-082, RL=recent in the sign of life"
echo $((now - 100)) > "$D/etc/net-kmem-ash-last"
up=600
while [ $up -lt 800 ]; do sample $up 56000 102400 4.0; up=$((up + 5)); done
run_guard
verdict none
grep -q "NET-FREEZE-KMEM-ASH-RATE-LIMITED" "$D/log" || fail "no rate limit line"
[ "$(grep -c 'RATE-LIMITED' "$D/log")" = 1 ] || fail "the rate limit line is not exactly one ($(grep -c 'RATE-LIMITED' "$D/log"))"
grep -q " RL=recent" "$D/state" || fail "no RL=recent in the sign of life: $(cat "$D/state")"
new_case "a second leak 29 min after the last reboot (the hang of 24.11 01:48): reboots"
echo $((now - 1740)) > "$D/etc/net-kmem-ash-last"
up=600
while [ $up -lt 700 ]; do sample $up 56000 102400 4.0; up=$((up + 5)); done
run_guard
verdict reboot
new_case "the last reboot 590 s ago: held (10 min limit)"
echo $((now - 590)) > "$D/etc/net-kmem-ash-last"
up=600
while [ $up -lt 700 ]; do sample $up 56000 102400 4.0; up=$((up + 5)); done
run_guard
verdict none
new_case "the last reboot 610 s ago: reboots"
echo $((now - 610)) > "$D/etc/net-kmem-ash-last"
up=600
while [ $up -lt 700 ]; do sample $up 56000 102400 4.0; up=$((up + 5)); done
run_guard
verdict reboot
new_case "three in a row within 25 min: the 2nd 15 min after the 1st, the 3rd only 10 min after the 2nd (5 min after: held)"
printf '%s\n%s\n' $((now - 1500)) $((now - 300)) > "$D/etc/net-kmem-ash-last"
up=600
while [ $up -lt 700 ]; do sample $up 56000 102400 4.0; up=$((up + 5)); done
run_guard
verdict none
new_case "three in a row within 25 min: the 3rd 10 min 5 s after the 2nd: reboots"
printf '%s\n%s\n' $((now - 1500)) $((now - 605)) > "$D/etc/net-kmem-ash-last"
up=600
while [ $up -lt 700 ]; do sample $up 56000 102400 4.0; up=$((up + 5)); done
run_guard
verdict reboot
[ "$(grep -c . "$D/etc/net-kmem-ash-last")" = 2 ] || fail "the stamp list after a refused reboot is not the old one: $(cat "$D/etc/net-kmem-ash-last")"
new_case "the 5th within an hour (4 stamps in the last 3600 s, the last one 700 s ago): held (hour)"
printf '%s\n%s\n%s\n%s\n' $((now - 3000)) $((now - 2200)) $((now - 1500)) $((now - 700)) > "$D/etc/net-kmem-ash-last"
up=600
while [ $up -lt 700 ]; do sample $up 56000 102400 4.0; up=$((up + 5)); done
run_guard
verdict none
grep -q " RL=hour" "$D/state" || fail "no RL=hour in the sign of life: $(cat "$D/state")"
grep -q "NET-FREEZE-KMEM-ASH-RATE-LIMITED" "$D/log" || fail "no rate limit line for the hour limit"
new_case "4 stamps but the oldest 3700 s ago (3 within the hour): reboots, the list keeps the last 4"
printf '%s\n%s\n%s\n%s\n' $((now - 3700)) $((now - 2200)) $((now - 1500)) $((now - 700)) > "$D/etc/net-kmem-ash-last"
up=600
while [ $up -lt 700 ]; do sample $up 56000 102400 4.0; up=$((up + 5)); done
run_guard
verdict reboot
new_case "an old stamp file with the single value 0 (the format of -72b): no limit"
echo 0 > "$D/etc/net-kmem-ash-last"
up=600
while [ $up -lt 700 ]; do sample $up 56000 102400 4.0; up=$((up + 5)); done
run_guard
verdict reboot
new_case "rate limit: the last reboot 2 h ago: reboots"
echo $((now - 7200)) > "$D/etc/net-kmem-ash-last"
up=600
while [ $up -lt 700 ]; do sample $up 56000 102400 4.0; up=$((up + 5)); done
run_guard
verdict reboot
new_case "rate limit: the wall clock is BEHIND the last reboot (no RTC, before NTP), uptime 300-400 s: no reboot"
echo $((now + 5000)) > "$D/etc/net-kmem-ash-last"
up=300
while [ $up -lt 400 ]; do sample $up 56000 102400 4.0; up=$((up + 5)); done
run_guard
verdict none
grep -q " RL=recent" "$D/state" || fail "no RL=recent while the clock is behind: $(cat "$D/state")"
new_case "the clock still BEHIND the stamp at uptime 600 s and later (a clock that never syncs): the hold ends, reboots (Nano X1)"
echo $((now + 5000)) > "$D/etc/net-kmem-ash-last"
up=600
while [ $up -lt 700 ]; do sample $up 56000 102400 4.0; up=$((up + 5)); done
run_guard
verdict reboot
new_case "four stamps all in the future and uptime 700 s: reboots too (the hour count does not hold a boot that old)"
printf '%s\n%s\n%s\n%s\n' $((now + 5000)) $((now + 5100)) $((now + 5200)) $((now + 5300)) > "$D/etc/net-kmem-ash-last"
up=700
while [ $up -lt 800 ]; do sample $up 56000 102400 4.0; up=$((up + 5)); done
run_guard
verdict reboot
new_case "date cannot run (fork failure), uptime 600 s or more: the uptime limit is open, the reboot goes on, NO stamp is written (Nano X2)"
printf '%s\n%s\n' $((now - 100)) $((now - 2000)) > "$D/etc/net-kmem-ash-last"
printf '#!/bin/sh\nexit 1\n' > "$D/bin/date"; chmod +x "$D/bin/date"
up=600
while [ $up -lt 700 ]; do sample $up 56000 102400 4.0; up=$((up + 5)); done
run_guard
verdict reboot
[ "$(grep -c . "$D/etc/net-kmem-ash-last")" = 2 ] || fail "the stamp list was changed without a clock: $(cat "$D/etc/net-kmem-ash-last")"
grep -q "^0$" "$D/etc/net-kmem-ash-last" && fail "a stamp 0 was written"
new_case "date cannot run, uptime 300-400 s (a boot younger than 600 s): the uptime limit holds, no reboot, no stamp"
printf '#!/bin/sh\nexit 1\n' > "$D/bin/date"; chmod +x "$D/bin/date"
up=300
while [ $up -lt 400 ]; do sample $up 56000 102400 4.0; up=$((up + 5)); done
run_guard
verdict none
[ ! -s "$D/etc/net-kmem-ash-last" ] || fail "a stamp was written without a clock: $(cat "$D/etc/net-kmem-ash-last")"
grep -q "NET-FREEZE-KMEM-ASH-RATE-LIMITED" "$D/log" || fail "no rate limit line without a clock"
new_case "SIGTERM inside the reboot window (the service is stopped): no reboot, the stamp list goes back (Nano X3)"
printf '%s\n' $((now - 3000)) > "$D/etc/net-kmem-ash-last"
up=600
while [ $up -lt 700 ]; do sample $up 56000 102400 4.0; up=$((up + 5)); done
first=$(sed -n 1p "$D/scenario"); sed -i 1d "$D/scenario"; set -- $first
echo "$1.50 0.00" > "$D/proc/uptime"; printf 'MemAvailable:  %s kB\nSUnreclaim:  %s kB\n' "$2" "$3" > "$D/proc/meminfo"; echo "$4 1.00 1.00 1/100 1234" > "$D/proc/loadavg"
: > "$D/sysrq"
D_UCI=$D PATH="$D/bin:$PATH" HV_PROC="$D/proc" HV_UCI="$D/bin/uci" HV_TICK="$D/bin/tick" HV_WAIT=sleep HV_SYSRQ="$D/sysrq" \
	HV_PERSIST="$D/etc" HV_STATE_TMP="$D/state" HV_OVERLAY_PERSIST="$D/overlay" HV_OOM_FILE="$D/oom" HV_EVID_WAIT=30 \
	$SH "$GUARD" > "$D/out" 2>&1 &
gpid=$!
i=0; while [ $i -lt 40 ] && [ "$(grep -c . "$D/etc/net-kmem-ash-last")" != 2 ]; do sleep 0.25; i=$((i + 1)); done   # the new stamp is on the file: the window is open
[ "$(grep -c . "$D/etc/net-kmem-ash-last")" = 2 ] || fail "the window did not open: $(cat "$D/etc/net-kmem-ash-last")"
kill -TERM $gpid
i=0; while kill -0 $gpid 2>/dev/null && [ $i -lt 20 ]; do sleep 0.25; i=$((i + 1)); done
if kill -0 $gpid 2>/dev/null; then fail "the guard did not end within 5 s of SIGTERM (a foreground sleep would hold it)"; kill -KILL $gpid; fi
verdict none
[ "$(grep -c . "$D/etc/net-kmem-ash-last")" = 1 ] && [ "$(head -n 1 "$D/etc/net-kmem-ash-last")" = "$((now - 3000))" ] || fail "the stamp list was not rolled back: $(cat "$D/etc/net-kmem-ash-last")"
new_case "the first readings of the option fail twice (uci or its fork): the guard asks again after 5 s and acts within 30 s of the leak"
echo 2 > "$D/uci.fail"
up=600
while [ $up -lt 650 ]; do sample $up 56000 102400 4.0; up=$((up + 5)); done
run_guard
verdict reboot
new_case "the readings of the option fail for good: after 3 tries the guard takes the option as on (the instance exists only while it is 1)"
echo 1000 > "$D/uci.fail"
up=600
while [ $up -lt 700 ]; do sample $up 56000 102400 4.0; up=$((up + 5)); done
run_guard
verdict reboot

# ---- 7. the owner option ----
new_case "option net_freeze_reboot 0: no reboot at su 100 MB"
printf 'net_freeze_reboot=0\n' > "$D/uci.conf"
up=600
while [ $up -lt 800 ]; do sample $up 56000 102400 4.0; up=$((up + 5)); done
run_guard
verdict none
new_case "option net_freeze_kmem 0: no reboot at su 100 MB"
printf 'net_freeze_reboot=1\nnet_freeze_kmem=0\n' > "$D/uci.conf"
up=600
while [ $up -lt 800 ]; do sample $up 56000 102400 4.0; up=$((up + 5)); done
run_guard
verdict none
new_case "option net_freeze_kmem_su_mb 120 (floor 95, mid 100, high 120 MB): su 91 MB is under every mark"
printf 'net_freeze_reboot=1\nnet_freeze_kmem_su_mb=120\n' > "$D/uci.conf"
up=600
while [ $up -lt 800 ]; do sample $up 56000 93184 4.0; up=$((up + 5)); done
run_guard
verdict none
new_case "option net_freeze_kmem_su_mb 50 (range minimum): su 60 MB is under the 65 MB floor: no reboot"
printf 'net_freeze_reboot=1
net_freeze_kmem_su_mb=50
' > "$D/uci.conf"
up=600
while [ $up -lt 800 ]; do sample $up 56000 61440 4.0; up=$((up + 5)); done
run_guard
verdict none
new_case "option net_freeze_kmem_su_mb 50: su 70 MB is over the floor: reboot"
printf 'net_freeze_reboot=1
net_freeze_kmem_su_mb=50
' > "$D/uci.conf"
up=600
while [ $up -lt 700 ]; do sample $up 56000 71680 4.0; up=$((up + 5)); done
run_guard
verdict reboot
new_case "option net_freeze_kmem_su_mb garbage: the default 90 MB holds"
printf 'net_freeze_reboot=1\nnet_freeze_kmem_su_mb=abc\n' > "$D/uci.conf"
up=600
while [ $up -lt 700 ]; do sample $up 56000 102400 4.0; up=$((up + 5)); done
run_guard
verdict reboot

# ---- 8. the growth branch: +25 MB in 40 s to 75 MB (>= 65 MB floor) held 30 s; +20 MB ending at 60 MB (under the floor) never ----
new_case "growth +25 MB in 60 s to 87 MB (under the 90 MB mark), MemAvailable 50 MB: reboots"
up=600
for i in 1 2 3 4 5 6; do sample $up 70000 50000 2.0; up=$((up + 5)); done
su=50000
for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20 21 22 23 24; do su=$((su + 2500)); [ $su -gt 89000 ] && su=89000; sample $up 50000 $su 20; up=$((up + 5)); done
run_guard
verdict reboot
new_case "growth +20 MB but only to 60 MB (under the 65 MB floor): no reboot"
up=600
for i in 1 2 3 4 5 6; do sample $up 70000 40000 2.0; up=$((up + 5)); done
su=40000
for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20; do su=$((su + 1700)); [ $su -gt 61440 ] && su=61440; sample $up 50000 $su 20; up=$((up + 5)); done
run_guard
verdict none

# ---- 9. gaps: 20 s without the signal is bridged (the loop can be starved), 40 s starts a new episode ----
new_case "gap of 20 s inside the episode is bridged: reboots at 30 s of the first start"
up=600
for i in 1 2 3; do sample $up 60000 50000 2.0; up=$((up + 5)); done
for i in 1 2 3; do sample $up 56000 94208 4.0; up=$((up + 5)); done
for i in 1 2 3 4; do sample $up 56000 50000 4.0; up=$((up + 5)); done
for i in 1 2 3 4 5 6 7 8; do sample $up 56000 94208 4.0; up=$((up + 5)); done
run_guard
verdict reboot
new_case "gap of 40 s inside the episode: a new episode, no reboot yet"
up=600
for i in 1 2 3; do sample $up 60000 50000 2.0; up=$((up + 5)); done
for i in 1 2 3 4; do sample $up 56000 94208 4.0; up=$((up + 5)); done
for i in 1 2 3 4 5 6 7 8; do sample $up 56000 50000 4.0; up=$((up + 5)); done
for i in 1 2 3 4; do sample $up 56000 94208 4.0; up=$((up + 5)); done
run_guard
verdict none

# ---- 10. garbage / missing readings never reboot and never kill the loop ----
new_case "unreadable meminfo (garbage): no reboot, the loop runs to the end"
up=600
for i in 1 2 3 4; do sample $up 56000 102400 4.0; up=$((up + 5)); done
for i in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16; do sample $up 56000 x 4.0; up=$((up + 5)); done
run_guard
verdict none
[ "$(cat "$D/n")" -ge 14 ] || fail "the loop stopped early: n=$(cat "$D/n")"
grep -q "^KW up=.* en=1 su_kb=- ma_kb=-" "$D/state" || fail "no sign of life while meminfo is unreadable: $(cat "$D/state" 2>/dev/null)"

for d in $DIRS; do rm -rf "$d"; done
if [ "$FAILS" = 0 ]; then echo "kmemwatch_sim: $CASES cases OK"; exit 0; fi
echo "kmemwatch_sim: $FAILS of $CASES FAILED"; exit 1
