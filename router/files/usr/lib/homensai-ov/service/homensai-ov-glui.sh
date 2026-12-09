#!/bin/sh
# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
# a12-111 glui (owner 30.11 ~13:50, BACKLOG-110 item 9; design the internal design notes): «Свой VPN» on GL's admin pages.
# While the setting «Свой VPN» is on, GL's nginx gets OUR include file in GL's include directory (/etc/nginx/gl-conf.d/homensai-glui.conf:
# GL's page + one stylesheet/script pair, only while the module owns the VPN) and GL's /rpc gets OUR object homensai_ov (the state for
# the note, behind GL's own session check). GL's own files are NEVER changed. Every trace goes with `remove`.
#   apply   GL's layout checked (else VPN-OWN-602 why=layout and nothing of ours stays); the two files written only when they differ
#           (atomic); `nginx -t` (refused -> our files go, VPN-OWN-602 why=nginx-test, nginx keeps its running configuration); nginx is
#           reloaded (`nginx -s reload`: GL's /etc/init.d/nginx has no reload of its own) only when it runs (at boot S19 it starts later
#           and reads the file itself) -> VPN-OWN-600
#   remove  our two files (and any .new) go; nginx reloaded when it runs and a file was there -> VPN-OWN-601
#   sync    the module's boot service is installed (the setting is confirmed) -> apply, else remove
#   The page setting «Показывать в админке GL плашку и перехватывать кнопки VPN» (settings.json gl_ui, 1 by default): 0 = apply and
#   sync remove instead (VPN-OWN-601 why=setting) - owner rule «every behaviour follows the settings».
#   status  prints the state (conf= rpc=)
# The last word on stdout is the result: installed | same | failed | removed | absent (ov_main glui_set reads it).
# Lines with a code reach the system log and <ram>/events.log (like the watchdog's say).
# Env (tests only; never set on the router): OV_ROOT OV_RAM OV_CONF OV_NGINX OV_NGINX_PID OV_LOGGER OV_PROC.
R=${OV_ROOT:-}
OV_RAM=${OV_RAM:-/var/run/homensai-ov}
OV_CONF=${OV_CONF:-$R/etc/homensai-ov}
OV_NGINX=${OV_NGINX:-nginx}
OV_NGINX_PID=${OV_NGINX_PID:-$R/var/run/nginx.pid}
OV_LOGGER=${OV_LOGGER:-logger}
OV_PROC=${OV_PROC:-/proc}
SRC=$R/usr/lib/homensai-ov/glui
CONF=$R/etc/nginx/gl-conf.d/homensai-glui.conf
RPC=$R/usr/lib/oui-httpd/rpc/homensai_ov
SERVICE=$R/etc/init.d/homensai-ov
LOCK=$OV_RAM/glui.lock

say() {
	$OV_LOGGER -t homensai-ov "$1" >/dev/null 2>&1
	u=$(cut -d' ' -f1 "$OV_PROC/uptime" 2>/dev/null)
	case "$u" in ''|*[!0-9.]*) u=0 ;; esac
	mkdir -p "$OV_RAM" 2>/dev/null
	printf '%s %s\n' "$u" "$1" >>"$OV_RAM/events.log" 2>/dev/null
	return 0
}

lock() {  # one apply/remove at a time; a lock older than 60 s (a killed run) is taken over
	mkdir -p "$OV_RAM" 2>/dev/null
	mkdir "$LOCK" 2>/dev/null && return 0
	la=$(date -r "$LOCK" +%s 2>/dev/null); ln=$(date +%s)
	case "$la:$ln" in *[!0-9:]*|:*|*:) return 1 ;; esac
	[ $((ln - la)) -ge 60 ] || return 1
	rmdir "$LOCK" 2>/dev/null; mkdir "$LOCK" 2>/dev/null
}
unlock() { rmdir "$LOCK" 2>/dev/null; return 0; }

nginx_runs() {
	p=$(cat "$OV_NGINX_PID" 2>/dev/null)
	case "$p" in ''|*[!0-9]*) return 1 ;; esac
	kill -0 "$p" 2>/dev/null
}

reload() {  # -> 0 reloaded or nginx not running (it reads the files when it starts)
	nginx_runs || return 0
	$OV_NGINX -s reload >/dev/null 2>&1
}

layout() {  # -> $miss = the first missing piece of GL's layout or of ours ('' = all there)
	miss=
	grep -q '^[[:space:]]*include[[:space:]]*/etc/nginx/gl-conf.d/\*\.conf;' "$R/etc/nginx/conf.d/gl.conf" 2>/dev/null || { miss=gl-conf-include; return 0; }
	for f in "$R/usr/share/gl-ngx/oui-access.lua" "$R/www/gl_home.html" "$R/usr/lib/lua/oui/rpc.lua" \
		"$SRC/nginx-glui.conf" "$SRC/serve.lua" "$SRC/glui.js" "$SRC/glui.css" "$SRC/glui_status.lua" "$SRC/rpc_homensai_ov.lua"; do
		[ -f "$f" ] || { miss=${f#$R}; return 0; }
	done
	[ -d "$R/usr/lib/oui-httpd/rpc" ] || miss=/usr/lib/oui-httpd/rpc
	[ -d "$R/etc/nginx/gl-conf.d" ] || miss=${miss:-/etc/nginx/gl-conf.d}
	return 0
}

drop() {  # our files go -> $had = 1 when one was there
	had=
	for f in "$CONF" "$RPC"; do
		if [ -e "$f" ]; then rm -f "$f"; had=1; fi
		rm -f "$f.new" 2>/dev/null
	done
	return 0
}

setting_off() {  # the page setting gl_ui is 0 (a missing / unreadable key = the default 1)
	v=$(sed -n 's/.*"gl_ui"[[:space:]]*:[[:space:]]*\([0-9][0-9]*\).*/\1/p' "$OV_CONF/settings.json" 2>/dev/null | head -n 1)
	[ "$v" = 0 ]
}

do_remove() {  # $1 = why (the line says it)
	drop
	if [ -n "$had" ]; then
		reload || say "VPN-OWN-602 glui=failed why=reload op=remove"
		say "VPN-OWN-601 glui=off${1:+ why=$1}"
		echo removed
	else
		echo absent
	fi
}

do_apply() {
	layout
	if [ -n "$miss" ]; then
		drop
		[ -z "$had" ] || reload
		say "VPN-OWN-602 glui=failed why=layout missing=$miss"
		echo failed; return 0
	fi
	v=$(cat "$SRC/glui.js" "$SRC/glui.css" | md5sum 2>/dev/null | cut -c1-12)
	case "$v" in ''|*[!0-9a-f]*) v=0 ;; esac
	sed "s/@V@/$v/g" "$SRC/nginx-glui.conf" >"$CONF.new" 2>/dev/null && cp "$SRC/rpc_homensai_ov.lua" "$RPC.new" 2>/dev/null || {
		rm -f "$CONF.new" "$RPC.new"
		say "VPN-OWN-602 glui=failed why=write"
		echo failed; return 0
	}
	how=same
	if ! cmp -s "$RPC.new" "$RPC"; then mv -f "$RPC.new" "$RPC"; how=updated; else rm -f "$RPC.new"; fi
	if ! cmp -s "$CONF.new" "$CONF"; then
		[ -e "$CONF" ] && how=updated || how=new
		mv -f "$CONF.new" "$CONF"
		if ! $OV_NGINX -t -q >/dev/null 2>&1; then
			drop
			say "VPN-OWN-602 glui=failed why=nginx-test"
			echo failed; return 0
		fi
	else
		rm -f "$CONF.new"
	fi
	sync 2>/dev/null
	if [ "$how" = same ]; then echo same; return 0; fi
	reload || say "VPN-OWN-602 glui=failed why=reload op=apply"
	say "VPN-OWN-600 glui=on conf=$how v=$v"
	echo installed
}

cmd=${1:-}
case "$cmd" in
	apply|remove|sync) ;;
	status)
		c=absent; r=absent
		[ -e "$CONF" ] && c=present
		[ -e "$RPC" ] && r=present
		echo "conf=$c rpc=$r"; exit 0 ;;
	*) echo "usage: $0 apply|remove|sync|status" >&2; exit 2 ;;
esac
if ! lock; then say "VPN-OWN-602 glui=failed why=busy op=$cmd"; echo failed; exit 0; fi
trap unlock EXIT
if [ "$cmd" = sync ]; then
	if [ -e "$SERVICE" ]; then cmd=apply; else cmd=remove; fi
fi
if [ "$cmd" = apply ] && setting_off; then do_remove setting
elif [ "$cmd" = apply ]; then do_apply; else do_remove; fi
exit 0
