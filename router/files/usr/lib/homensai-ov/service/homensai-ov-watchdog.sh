#!/bin/sh
# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
# Own VPN module, stage Ф1: the watchdog (cron, every minute; Lab: run directly). Owner decision 21.11.2026 #3: GL gets
# control back ONLY when the module itself is broken - never because all servers are dead (that keeps the kill switch).
# Broken = mode on AND (no live module daemon OR heartbeat older than OV_STALE seconds) twice in a row (two runs), so one
# slow tick or a respawn in progress does not trigger it. Then: `ov_main restore watchdog` (GL first, ours removed).
# Codex 22.11 M5: the age is the heartbeat's own uptime stamp `up` against /proc/uptime (never the file mtime / wall
# clock; a stamp from the future is broken too) and the pid must be a module daemon (cmdline: ov_main ... daemon).
# Codex 22.11 H2/H6: mode enabling/restoring with NOBODY holding the module lock (the enable/restore commands always run
# under it) twice in a row = an interrupted transition -> `ov_main recover watchdog` (re-checks the mode under the lock).
# Every line starts with a module code (VPN-OWN-057 watchdog / VPN-OWN-015 nothing to do / VPN-OWN-355 the service started again).
# a12-97 R1 (analysis -96 №6: the loop sent every line to /dev/null): the lines that act or judge (VPN-OWN-057, VPN-OWN-355) also go to
# the system log (logger -t homensai-ov) and to the module's <ram>/events.log (uptime stamp, read by the page's event list and the
# journal); the routine «ok» / «idle» / «busy» stay on stdout only.
# a12-97 R2: no live daemon and >= OV_CRASH_STARTS (3) daemon starts within OV_CRASH_WINDOW (600) s (<ram>/daemon.starts, stamped by
# every daemon start) = a crash loop: why=crashloop, the return to GL runs with the reason watchdog-crashloop (VPN-OWN-354).
# a12-97 R3: a return that did not finish (the mode is still `on`: VPN-OWN-139 rolled back, 144 returns paused, 226 no copy) while no
# daemon runs left the kill switch up with nobody steering the tunnels for good: the watchdog starts the service again
# (OV_INIT start, default /etc/init.d/homensai-ov), at most OV_REARM_MAX (3) times per hour (<ram>/watchdog.rearm), and leaves
# <ram>/rearm.json for the new daemon (it says VPN-OWN-355 once, the notice reaches Telegram). A missing init script starts nothing.
# a12-107 (stand -105 E4: the UBIFS overlay turned read-only after a power cut; the daemon crash-looped on its flash writes and every return
# to GL this script started failed on the same flash): while the flash is read-only (<ram>/flash-ro.json of the module, or /overlay
# read-only in <proc>/mounts) the watchdog never starts a return to GL or a recover - both must write GL's settings and would stop
# halfway. A broken daemon (two strikes) is handled without the flash: a silent one is killed (procd starts it again), a gone one is
# started again by the rearm below (<= OV_REARM_MAX per hour, why=flash-ro). VPN-OWN-388 watchdog=flash-ro reaches the system log once
# per boot (<ram>/watchdog.ro), later passes print it on stdout only.
# Env (lab/tests): OV_CMD (the module command line without the subcommand), OV_CONF, OV_RAM, OV_STALE (default 90),
# OV_PROC (default /proc), OV_INIT, OV_LOGGER (default logger), OV_CRASH_STARTS, OV_CRASH_WINDOW, OV_REARM_MAX.
OV_CONF=${OV_CONF:-/etc/homensai-ov}
OV_RAM=${OV_RAM:-/var/run/homensai-ov}
OV_STALE=${OV_STALE:-90}
OV_PROC=${OV_PROC:-/proc}
OV_CMD=${OV_CMD:-/usr/bin/lua /usr/lib/homensai-ov/lua/ov_main.lua --conf $OV_CONF --ram $OV_RAM}
OV_INIT=${OV_INIT:-/etc/init.d/homensai-ov}
OV_LOGGER=${OV_LOGGER:-logger}
OV_CRASH_STARTS=${OV_CRASH_STARTS:-3}
OV_CRASH_WINDOW=${OV_CRASH_WINDOW:-600}
OV_REARM_MAX=${OV_REARM_MAX:-3}
strikes="$OV_RAM/watchdog.strikes"

say() {  # a12-97 R1: one line -> stdout + the system log + <ram>/events.log
	echo "$1"
	$OV_LOGGER -t homensai-ov "$1" >/dev/null 2>&1
	u=$(cut -d' ' -f1 "$OV_PROC/uptime" 2>/dev/null)
	case "$u" in ''|*[!0-9.]*) u=0 ;; esac
	mkdir -p "$OV_RAM" 2>/dev/null
	printf '%s %s\n' "$u" "$1" >>"$OV_RAM/events.log" 2>/dev/null
	return 0
}

# owner 23.11: not cron (GL runs its own crond; /etc/crontabs is empty): `loop` = a second instance of the module service runs one
# pass of this script every OV_EVERY seconds (60). The pass itself is unchanged.
# F79-3 (stand -79 25.11 15:04: two service restarts 40 s apart = two strikes = an unwanted return to GL): the loop WAITS one period
# before its first pass - a (re)start of the service never judges the daemon procd is starting at the same moment
if [ "$1" = loop ]; then
	# F80-3: `loop <s>` = the first pass after <s> seconds (the init: a long chain of starts with no working daemon between them)
	s=$2
	while :; do
		if [ -n "$s" ]; then sleep "$s"; s=; else sleep "${OV_EVERY:-60}"; fi
		/bin/sh "$0" >/dev/null 2>&1  # a12-97 R1: the lines that matter reach the system log and events.log by say()
	done
fi

strike() {  # $1 = why, $2 = the module subcommand to run at the second strike
	mkdir -p "$OV_RAM" 2>/dev/null  # Opus 22.11 OP-L5: without the directory the counter would stay at 1 forever
	n=$(cat "$strikes" 2>/dev/null || echo 0)
	case "$n" in ''|*[!0-9]*) n=0 ;; esac
	n=$((n + 1))
	echo "$n" >"$strikes"
	if [ "$n" -lt 2 ]; then say "VPN-OWN-057 watchdog=strike strike=$n why=$1"; exit 0; fi
	say "VPN-OWN-057 watchdog=$2 why=$1"
	rm -f "$strikes"
}

flash_ro() {  # a12-107: the flash is read-only (the module found it, or the mount table says so)
	[ -e "$OV_RAM/flash-ro.json" ] && return 0
	awk '$2 == "/overlay" { ro = ($4 ~ /(^|,)ro(,|$)/) } END { exit ro ? 0 : 1 }' "$OV_PROC/mounts" 2>/dev/null
}

ro_say() {  # a12-107: the system log once per boot, then stdout only
	if [ -e "$OV_RAM/watchdog.ro" ]; then echo "$1"; return 0; fi
	say "$1"
	mkdir -p "$OV_RAM" 2>/dev/null
	: >"$OV_RAM/watchdog.ro"
}

is_daemon() {  # $1 = pid: a live module daemon, not a reused pid
	[ -n "$1" ] && [ -r "$OV_PROC/$1/cmdline" ] || return 1
	c=$(tr '\000' ' ' <"$OV_PROC/$1/cmdline" 2>/dev/null)
	case "$c" in *ov_main*daemon*) return 0 ;; esac
	return 1
}

is_module() {  # $1 = pid: a live module process (enable/restore/recover/daemon): the interpreter running ov_main.lua / ov_main.py
	[ -n "$1" ] && [ -r "$OV_PROC/$1/cmdline" ] || return 1
	c=$(tr '\000' ' ' <"$OV_PROC/$1/cmdline" 2>/dev/null)
	# Nano a72b-2nd round X2: not any process that merely names the file (grep / vi / tail of ov_main.lua): argv[0] must be the
	# Lua or Python interpreter and one argument must be the script itself
	first=${c%% *}
	case "${first##*/}" in lua|lua5.*|luajit|python|python3|python3.*) ;; *) return 1 ;; esac
	case "$c" in *"/ov_main.lua "*|*"/ov_main.py "*|*" ov_main.lua "*|*" ov_main.py "*) return 0 ;; esac
	return 1
}

# A81-10: WHO OWNS THE TUNNELS - the one truth table of py/ov_mode.owner (read it there), the SAME text in the init and the watchdog:
# $1 = the conf dir -> $mode = off | on | enabling | restoring | unknown. A missing mode file is `off` only without a takeover mark.
ov_owner() {
	# a12-107 (critic M-3): ov_file = a module file as the module sees it - its RAM shadow while the flash is read-only (<ram>/flash-ro.json);
	# defined here so every copy of this function (the init, the watchdog, the package scripts) carries it
	ov_file() {
		of=$1; or=${OV_RAM:-/var/run/homensai-ov}
		if [ -e "$or/flash-ro.json" ]; then
			os="$or/flash-ro/${1#/}"
			if [ -e "$os.ro-gone" ]; then of="$os.ro-gone.missing"; elif [ -e "$os" ]; then of=$os; fi
		fi
		echo "$of"
	}
	mf=$(ov_file "$1/mode.json")
	mode=$(sed -n 's/.*"mode": *"\([a-z]*\)".*/\1/p' "$mf" 2>/dev/null)
	if [ -e "$mf" ]; then
		case "$mode" in on|off|enabling|restoring) ;; *) mode=unknown ;; esac
	elif [ -e "$(ov_file "$1/gl-backup.json")" ] || [ -e "$(ov_file "$1/gl-backup.2.json")" ] ||
		[ -e "$(ov_file "$1/gl-neutral/99-vpn-client-tunnel-switch")" ] || [ -e "$(ov_file "$1/gl-neutral/network-rules")" ]; then
		mode=unknown
	else
		mode=off
	fi
}

# a12-98 (review ARCH-96 AR-09): the daemon is alive and stamps its heartbeat within OV_STALE s (the same test as the `on` branch below)
hb_fresh() {
	f="$OV_RAM/heartbeat.json"
	[ -f "$f" ] || return 1
	p=$(sed -n 's/.*"pid": *\([0-9]*\).*/\1/p' "$f")
	s=$(sed -n 's/.*"up": *\([0-9]*\).*/\1/p' "$f")
	n=$(cut -d' ' -f1 "$OV_PROC/uptime" 2>/dev/null)
	n=${n%%.*}
	is_daemon "$p" || return 1
	case "$s:$n" in *[!0-9:]*|:*|*:) return 1 ;; esac
	[ $((n - s)) -ge 0 ] && [ $((n - s)) -le "$OV_STALE" ]
}

# Opus 22.11 OP-M7: an existing mode file with nothing readable / an unknown value is `unknown`, handled like an interrupted transition
# (`recover` returns GL when a copy reads, A81-08: else the owner is told and the kill switch stays); A81-10: so is a missing file with a
# takeover mark; a missing file without one is just not-on
ov_owner "$OV_CONF"
case "$mode" in
	on) ;;
	enabling|restoring|unknown)
		lp=$(cat "$OV_RAM/lock/pid" 2>/dev/null)
		# Nano a72b-1: a lock holder is alive only when the pid is a module process (a reused pid would be `busy` for ever)
		if is_module "$lp"; then
			rm -f "$strikes"; echo "VPN-OWN-015 watchdog=busy mode=$mode"; exit 0
		fi
		# a12-98 AR-09: the return holds our block until GL's VPN is confirmed (setting hold_gl: mode `restoring` + <conf>/gl-hold.json) and
		# the live daemon checks it every 10 s - that is the normal state of the hold, never an interrupted transition (before: a `recover`
		# every 2 minutes and a false VPN-OWN-057 for as long as GL's VPN stayed down)
		if [ "$mode" = restoring ] && [ -e "$(ov_file "$OV_CONF/gl-hold.json")" ] && hb_fresh; then
			rm -f "$strikes"; echo "VPN-OWN-015 watchdog=hold mode=restoring"; exit 0
		fi
		# a12-107: a recover must write the flash - never while it is read-only (the boot block / kill switch stay as they are)
		if flash_ro; then rm -f "$strikes"; ro_say "VPN-OWN-388 watchdog=flash-ro mode=$mode action=none"; exit 0; fi
		strike "interrupted-$mode" recover
		$OV_CMD recover watchdog
		exit 0
		;;
	*) rm -f "$strikes" "$OV_RAM/watchdog.starts"; echo "VPN-OWN-015 watchdog=idle mode=not-on"; exit 0 ;;
esac

hb="$OV_RAM/heartbeat.json"
broken=""
if [ ! -f "$hb" ]; then
	broken="no-heartbeat"
else
	pid=$(sed -n 's/.*"pid": *\([0-9]*\).*/\1/p' "$hb")
	t=$(sed -n 's/.*"up": *\([0-9]*\).*/\1/p' "$hb")
	now=$(cut -d' ' -f1 "$OV_PROC/uptime" 2>/dev/null)
	now=${now%%.*}
	# Nano a72b p1-D4: an unreadable /proc/uptime is a problem of this script's environment, not of the daemon: judge nothing
	# (no strike, no kill)
	if [ -z "$now" ]; then echo "VPN-OWN-015 watchdog=skip why=no-uptime"; exit 0; fi
	if ! is_daemon "$pid"; then broken="no-daemon"
	elif [ -z "$t" ]; then broken="no-stamp"
	else
		age=$((now - t))
		if [ "$age" -lt 0 ]; then broken="future-${age}s"
		elif [ "$age" -gt "$OV_STALE" ]; then broken="silent-${age}s"
		fi
	fi
fi
if [ -z "$broken" ]; then rm -f "$strikes"; echo "VPN-OWN-015 watchdog=ok"; exit 0; fi
# a12-97 R2: no daemon at all and OV_CRASH_STARTS starts within OV_CRASH_WINDOW s = procd gave up on a crash loop
reason=watchdog
case "$broken" in
	no-daemon|no-heartbeat)
		up=$(cut -d' ' -f1 "$OV_PROC/uptime" 2>/dev/null)
		up=${up%%.*}
		c=0
		case "$up" in
			''|*[!0-9]*) ;;
			*)
				for s in $(cat "$OV_RAM/daemon.starts" 2>/dev/null); do
					case "$s" in ''|*[!0-9]*) continue ;; esac
					if [ "$s" -le "$up" ] && [ $((up - s)) -le "$OV_CRASH_WINDOW" ]; then c=$((c + 1)); fi
				done
				;;
		esac
		if [ "$c" -ge "$OV_CRASH_STARTS" ]; then broken="crashloop"; reason=watchdog-crashloop; fi
		;;
esac
if flash_ro; then
	# a12-107: never a return to GL on a read-only flash: a silent daemon is killed (procd starts it again), a gone one is rearmed below
	strike "$broken" flash-ro-keep
	ro_say "VPN-OWN-388 watchdog=flash-ro broken=$broken action=keep"
	case "$broken" in silent-*|future-*|no-stamp) kill -9 "$pid" 2>/dev/null ;; esac
	out=flash-ro
else
	strike "$broken" restore
	# a silent but living daemon may hold the module lock: stop it first (procd's respawn then finds the mode off and exits)
	# (Nano a72b-2: also `no-stamp` - a live daemon without a readable stamp must not run in parallel with the restore;
	# kill only a pid that really is the module daemon: no-heartbeat/no-daemon mean there is nothing of ours to stop)
	case "$broken" in silent-*|future-*|no-stamp) kill -9 "$pid" 2>/dev/null ;; esac
	out=$($OV_CMD restore $reason 2>&1)
	[ -n "$out" ] && echo "$out"
fi

# a12-97 R3: the return did not finish (the mode is still `on`) and no daemon runs -> start the service again, at most OV_REARM_MAX per hour
ov_owner "$OV_CONF"
[ "$mode" = on ] || exit 0
hp=$(sed -n 's/.*"pid": *\([0-9]*\).*/\1/p' "$hb" 2>/dev/null)
if is_daemon "$hp"; then exit 0; fi
[ -f "$OV_INIT" ] || exit 0
case "$out" in
	*VPN-OWN-226*) why=226 ;;
	*VPN-OWN-139*) why=139 ;;
	*VPN-OWN-144*) why=144 ;;
	flash-ro) why=flash-ro ;;
	*) why=mode-on ;;
esac
up=$(cut -d' ' -f1 "$OV_PROC/uptime" 2>/dev/null)
up=${up%%.*}
case "$up" in ''|*[!0-9]*) exit 0 ;; esac
keep=; c=0
for s in $(cat "$OV_RAM/watchdog.rearm" 2>/dev/null); do
	case "$s" in ''|*[!0-9]*) continue ;; esac
	if [ "$s" -le "$up" ] && [ $((up - s)) -lt 3600 ]; then keep="$keep $s"; c=$((c + 1)); fi
done
if [ "$c" -ge "$OV_REARM_MAX" ]; then say "VPN-OWN-355 watchdog=rearm-limit n=$c why=$why"; exit 0; fi
c=$((c + 1))
echo "${keep# } $up" | sed 's/^ //' >"$OV_RAM/watchdog.rearm"
printf '{"n":%d,"why":"%s"}\n' "$c" "$why" >"$OV_RAM/rearm.json"
say "VPN-OWN-355 watchdog=rearm n=$c why=$why"
# detached: a new start of the service may restart this loop instance too (procd), the start itself must finish
( "$OV_INIT" start >/dev/null 2>&1 </dev/null & )
exit 0
