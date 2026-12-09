"""Single source for custom-IPK and SDK lifecycle hook bodies."""
from pathlib import Path
import re

SOURCE=Path(__file__).resolve().parent


def owner_fn():
    """A81-10: «who owns the tunnels» - the ONE shell truth table (ov_owner() of the module's init; the watchdog holds the same text and
    test_ov_a82m checks both). The prerm embeds that text, never a copy of its own: $1 = the conf dir -> $mode = off | on | enabling |
    restoring | unknown (py/ov_mode.owner)."""
    source=(SOURCE/'files/usr/lib/homensai-ov/service/homensai-ov.init').read_text(encoding='utf8')
    m=re.search(r'^ov_owner\(\) \{\n.*?^\}\n', source, re.S | re.M)
    if m is None:raise ValueError('ov_owner() not found in homensai-ov.init')
    return m.group(0)


# E82-04: the confirmation checks of GL's VPN a package removal waits for (10 s apart) before it ends a held block itself
HOLD_TRIES = 6
# E82-02 (review of -82): which operation opkg runs. The release package (build_ipk.py) calls this prerm with `upgrade <new>` / `remove`.
# An SDK package wraps it: its prerm is `default_prerm $0 $@` (scripts/check-sdk-evidence.py), which SOURCES our hook as prerm-pkg - there
# $1 is the wrapper's path and the operation is $2; newer opkg also exports PKG_UPGRADE=1 for an upgrade. `sdk` = we run inside that wrapper.
ACTION = ('case "${1:-}" in *.prerm) sdk=1 ;; *) sdk= ;; esac\n'
          'if [ "${1:-}" = upgrade ] || [ "${2:-}" = upgrade ] || [ "${PKG_UPGRADE:-0}" = 1 ]; then action=upgrade; else action=check; fi\n')
# E82-02: after our hook returns, default_prerm stops (and on a removal disables) every /etc/init.d script of the package - also after
# a refusal that just started the monitoring service again. Inside the wrapper a refusal therefore arms one detached re-enable + start a
# few seconds later (the package stays installed, opkg has aborted the operation).
SDK_REARM = ('if [ -n "$sdk" ]; then ( sleep 5; /etc/init.d/homensai-vpn enable; /etc/init.d/homensai-vpn start ) </dev/null >/dev/null 2>&1 & '
             'echo "LIFECYCLE-SDK-REARM: the SDK wrapper stops the service after this refusal; it starts again in 5 s" >&2; fi')


def guard_block(action):
    source=(SOURCE/'files/usr/lib/homensai-vpn/lifecycle_guard.py').read_text(encoding='utf8')
    if '\nHOMENSAI_LIFECYCLE_GUARD\n' in source:raise ValueError('hook delimiter collision')
    return "/usr/bin/python3 - "+action+" <<'HOMENSAI_LIFECYCLE_GUARD'\n"+source+"\nHOMENSAI_LIFECYCLE_GUARD\n"


# Owner decision 07.11.2026: a damaged or unverified package on upgrade rolls back to the previous working version
# instead of leaving the service stopped. The previous version is the pristine copy the last good installation saved
# (PERSIST/pristine/payload.tar.gz + .sha256; snapshot refuses to replace it with a damaged payload, so after exit 8 it
# still holds the previous version). This script is embedded in postinst (it never trusts the freshly unpacked, possibly
# damaged helper): it checks the copy against its sha256 and its own manifest, copies every listed program file back
# (never /etc/config or /etc/homensai-vpn: the owner's settings, terms, journal and history stay as they are), verifies
# the result against the restored manifest and records the outcome in PERSIST/upgrade-result.json for the page (a red
# reason line). Exit 0 rolled back and verified, 5 no usable previous copy (nothing copied), 6 copied but not verified.
# Files of the damaged new version that the previous one does not list are left in place (never referenced by it).
# BH-02 (bug hunt 07.11.2026): the pristine copy may be older than the running version (a snapshot refused with exit 7
# keeps the copy it had), so the rollback restores it only when its manifest version equals the version preinst
# recorded as running before this upgrade (PERSIST/upgrade-from); otherwise nothing is copied (exit 5, unavailable).
ROLLBACK_SCRIPT = r"""set -u
ROOT=${HOMENSAI_ROLLBACK_ROOT:-}
PERSIST=${HOMENSAI_ROLLBACK_PERSIST:-/etc/homensai-vpn}
reason=${1:-INTEGRITY-PAYLOAD-DAMAGED}
case "$reason" in INTEGRITY-PAYLOAD-DAMAGED|INTEGRITY-HELPER-FAILED) ;; *) reason=INTEGRITY-HELPER-FAILED ;; esac
MANIFEST_REL=usr/lib/homensai-vpn/integrity.sha256
PRISTINE=$PERSIST/pristine/payload.tar.gz
NOHASH=----------------------------------------------------------------
version_of() { v=$(sed -n 's/^# version //p' "$1" 2>/dev/null | head -n 1); case "$v" in *[!0-9A-Za-z.+~_-]*) v= ;; esac; printf '%s' "$v"; }
rows() { awk -v nohash="$NOHASH" '!/^#/ && NF==3 && $1!=nohash && length($1)==64 && $2 ~ /^0[0-7][0-7][0-7]$/ && $3 ~ /^\/[A-Za-z0-9_.+\/-]+$/ && $3 !~ /\.\./ {print}' "$1" 2>/dev/null; }
verified() { [ -n "$(rows "$2")" ] && rows "$2" | awk -v d="$1" '{print $1 "  " d $3}' | sha256sum -c >/dev/null 2>&1; }
record() {
    mkdir -p "$PERSIST" 2>/dev/null
    printf '{"code":"%s","reason":"%s","from":"%s","to":"%s","time":%s}\n' "$1" "$reason" "$new" "$2" "$(date +%s)" \
        > "$PERSIST/.upgrade-result.json.new" 2>/dev/null && mv -f "$PERSIST/.upgrade-result.json.new" "$PERSIST/upgrade-result.json" 2>/dev/null
    logger -t homensai-vpn "$1 $reason ${new:-?} -> ${2:-?}" 2>/dev/null || true
}
new=$(version_of "$ROOT/$MANIFEST_REL")
if ! { [ -f "$PRISTINE" ] && [ -f "$PRISTINE.sha256" ] &&
       [ "$(sha256sum "$PRISTINE" 2>/dev/null | cut -d' ' -f1)" = "$(head -n 1 "$PRISTINE.sha256" | cut -d' ' -f1)" ]; }; then
    record UPGRADE-ROLLBACK-UNAVAILABLE ''; exit 5
fi
work=$(mktemp -d "${TMPDIR:-/tmp}/homensai-rollback.XXXXXX") || { record UPGRADE-ROLLBACK-UNAVAILABLE ''; exit 5; }
trap 'rm -rf "$work"' EXIT
if ! { tar -xzf "$PRISTINE" -C "$work" 2>/dev/null && verified "$work" "$work/$MANIFEST_REL"; }; then
    record UPGRADE-ROLLBACK-UNAVAILABLE ''; exit 5
fi
old=$(version_of "$work/$MANIFEST_REL")
running=$(head -n 1 "$PERSIST/upgrade-from" 2>/dev/null)
case "$running" in *[!0-9A-Za-z.+~_-]*) running= ;; esac
if [ -z "$running" ] || [ "$old" != "$running" ]; then
    logger -t homensai-vpn "UPGRADE-ROLLBACK-VERSION kept ${old:-?} != running before ${running:-?}" 2>/dev/null || true
    record UPGRADE-ROLLBACK-UNAVAILABLE ''; exit 5
fi
failed=0
for row in $(rows "$work/$MANIFEST_REL" | awk '{print $2 ":" $3}') "0644:/$MANIFEST_REL"; do
    mode=${row%%:*}; path=${row#*:}
    case "$path" in /etc/config/*|/etc/homensai-vpn/*) continue ;; esac
    dst=$ROOT$path
    if mkdir -p "${dst%/*}" && cp "$work$path" "$dst.rollback-new" && chmod "$mode" "$dst.rollback-new" && mv -f "$dst.rollback-new" "$dst"; then :
    else rm -f "$dst.rollback-new"; failed=1; fi
done
sync
if [ "$failed" = 0 ] && cmp -s "$work/$MANIFEST_REL" "$ROOT/$MANIFEST_REL" && verified "$ROOT" "$ROOT/$MANIFEST_REL"; then
    record UPGRADE-ROLLED-BACK "$old"; exit 0
fi
record UPGRADE-ROLLBACK-FAILED "$old"; exit 6
"""


def rollback_block():
    if '\nHOMENSAI_ROLLBACK\n' in ROLLBACK_SCRIPT:
        raise ValueError('hook delimiter collision')
    return '''# Owner decision 07.11.2026: roll back to the previous working version and start it (Auto comes back only from an
# owner-started intent on disk, never from this start); without a usable previous copy nothing starts. Either way the
# package operation itself is reported as failed (exit 1): the new version is not installed. The page shows the reason.
rollback_and_start() {
    rollback=0
    sh -s "$1" <<'HOMENSAI_ROLLBACK' || rollback=$?
''' + ROLLBACK_SCRIPT + '''HOMENSAI_ROLLBACK
    case "$rollback" in
    0)
        echo "UPGRADE-ROLLED-BACK: $1; the previous working version was restored and started; Auto resumes only if you had started it" >&2
        rm -f /etc/homensai-vpn/maintenance.json
        /etc/init.d/homensai-vpn enable || true
        /etc/init.d/homensai-vpn restart || echo LIFECYCLE-RESTART-FAILED >&2
        /etc/init.d/rpcd reload || true
        /usr/bin/python3 /usr/lib/homensai-vpn/luci_cache.py || true ;;
    6) echo "UPGRADE-ROLLBACK-FAILED: $1; the previous version did not verify after the copy, the service is not started" >&2 ;;
    *) echo "UPGRADE-ROLLBACK-UNAVAILABLE: $1; no verified previous version is kept, the service is not started" >&2 ;;
    esac
    exit 1
}
'''


VERSION_RX=re.compile(r'[0-9A-Za-z.+~_-]{1,64}')
SDK_VERSION='@HOMENSAI-PACKAGE-VERSION@'   # sdk_fragment: make expands $(PKG_VERSION)-$(PKG_RELEASE) in its place


def package_version():
    """The package version (build_ipk.VERSION, the version both builds write into the payload manifest)."""
    found=re.search(r"^VERSION = '([^']*)'$",(SOURCE/'build_ipk.py').read_text(encoding='utf8'),re.M)
    if not found or not VERSION_RX.fullmatch(found.group(1)):raise ValueError('PACKAGE-VERSION-UNKNOWN')
    return found.group(1)


def scripts(version=None):
    version=package_version() if version is None else version
    if version!=SDK_VERSION and not VERSION_RX.fullmatch(version):raise ValueError('PACKAGE-VERSION-UNKNOWN')
    header='#!/bin/sh\nset -eu\n[ -n "${IPKG_INSTROOT:-}" ] && exit 0\n'
    # BH-02: the version running before this install (its payload manifest, still in place: opkg unpacks after preinst);
    # the rollback restores the pristine copy only when it is exactly this version. No manifest: no rollback.
    record_running='''running=$(sed -n 's/^# version //p' /usr/lib/homensai-vpn/integrity.sha256 2>/dev/null | head -n 1)
case "$running" in *[!0-9A-Za-z.+~_-]*) running= ;; esac
if [ -n "$running" ]; then
    mkdir -p /etc/homensai-vpn && chmod 0700 /etc/homensai-vpn && printf '%s\\n' "$running" > /etc/homensai-vpn/upgrade-from
else
    rm -f /etc/homensai-vpn/upgrade-from
fi
'''
    # BH-03: after a rollback opkg keeps this package unpacked but not configured; a later opkg run (configure, another
    # install) runs this postinst again over the rolled-back files, where the snapshot would pass, erase the reason and
    # let opkg mark the package installed. When upgrade-result.json says exactly this package was rolled back and the
    # installed files are still the version it was rolled back to, postinst refuses before touching anything (the
    # rolled-back version keeps running; the page keeps the reason). opkg install --force-reinstall unpacks the files
    # again (the installed version then differs) and installs normally.
    rolled_back_refusal='''package_version='''+"'"+version+"'"+'''
result=/etc/homensai-vpn/upgrade-result.json
if [ -f "$result" ] && [ "$(sed -n 's/.*"code":"\\([A-Z-]*\\)".*/\\1/p' "$result")" = UPGRADE-ROLLED-BACK ] &&
   [ "$(sed -n 's/.*"from":"\\([^"]*\\)".*/\\1/p' "$result")" = "$package_version" ] &&
   [ "$(sed -n 's/.*"to":"\\([^"]*\\)".*/\\1/p' "$result")" = "$(sed -n 's/^# version //p' /usr/lib/homensai-vpn/integrity.sha256 2>/dev/null | head -n 1)" ]; then
    echo "UPGRADE-NOT-INSTALLED: $package_version was rolled back; its files are not installed. Use opkg install --force-reinstall with a verified package" >&2
    exit 1
fi
'''
    # IR-08 (integration review 07.11.2026): on an upgrade the old prerm has already stopped the service when this preinst
    # runs. A refusal of the guard here (it removes the maintenance marker itself) aborts opkg, and nothing else would start
    # the still-installed old version again: monitoring must always run (owner decision 07.11.2026), so the refusal starts
    # the service again, as prerm does after its own refusal (R4-07a). Only when the init script is there (a first install
    # over leftover settings has none). The supervisor starts Auto only from an owner-started intent on disk.
    # E-7 (emulator install run 3): this guard and the one in postinst both printed the ready message, so an install over
    # existing settings showed LIFECYCLE-INSTALL-READY twice. The preinst guard's stdout is dropped: postinst prints the
    # one message once the files are in place; refusal codes go to stderr and stay visible.
    preinst=header+'''if [ -f /etc/config/homensai_vpn ] || [ -d /etc/homensai-vpn ]; then
[ -x /usr/bin/python3 ] || { echo LIFECYCLE-PYTHON-REQUIRED >&2; exit 1; }
refused=0
'''+guard_block('prepare').replace("<<'HOMENSAI_LIFECYCLE_GUARD'\n",">/dev/null <<'HOMENSAI_LIFECYCLE_GUARD' || refused=$?\n",1)+'''if [ "$refused" != 0 ]; then
    if [ -x /etc/init.d/homensai-vpn ]; then
        /etc/init.d/homensai-vpn start || echo LIFECYCLE-RESTART-FAILED: the service could not be started again after the refusal >&2
    fi
    echo LIFECYCLE-REFUSED-PREINST: the installed version keeps running, the package operation is aborted >&2
    exit "$refused"
fi
fi
'''+record_running+'exit 0\n'
    # Plan item 54 (F-16/F-17): the guard below (and prerm/preinst before it) wrote the maintenance marker; postinst is the
    # end of the package operation, so every exit removes it (trap), and a good install removes it before the service starts
    # (Auto may resume only after it). A refusal inside the guard removes it itself.
    postinst=header+"trap 'rm -f /etc/homensai-vpn/maintenance.json' EXIT\n"+'mkdir -p /etc/homensai-vpn\nchmod 0700 /etc/homensai-vpn\n[ ! -f /etc/config/homensai_vpn ] || chmod 0600 /etc/config/homensai_vpn\n'+rolled_back_refusal+guard_block('prepare')+'''
# Never launch an uncertified board's native instance if opkg replaced a
# pre-staged conffile. Lifecycle/recovery refusal above remains the first gate.
board=$(ubus call system board 2>/dev/null | jsonfilter -e '@.board_name' 2>/dev/null || true)
if [ "$board" != "glinet,gl-mt6000" ] && [ "$board" != "glinet,mt3000-snand" ]; then
    # Plain OpenWrt without GL.iNet firmware (ROADMAP item 7): monitoring only. The switch is set here, in the package's
    # own freshly installed conffile, so opkg never meets a pre-staged file (no homensai_vpn-opkg clash); an explicit
    # monitor_only already present is kept. GL.iNet firmware on another board still needs the administrator's switch.
    if [ ! -s /etc/glversion ] && grep -q "^DISTRIB_ID=.OpenWrt" /etc/openwrt_release 2>/dev/null &&
       [ -z "$(uci -q get homensai_vpn.main.monitor_only 2>/dev/null)" ]; then
        uci -q set homensai_vpn.main.monitor_only=1 && uci -q commit homensai_vpn &&
            echo "PLAIN-OPENWRT-MONITOR-ONLY: plain OpenWrt, monitor-only mode set (Auto is not offered)" >&2
    fi
    monitor_only=$(uci -q get homensai_vpn.main.monitor_only 2>/dev/null || true)
    [ "$monitor_only" = "1" ] || { echo MONITOR-ONLY-DEPLOYMENT >&2; exit 1; }
fi
/usr/bin/python3 -c "from pathlib import Path; p=Path('/usr/lib/homensai-vpn/__pycache__'); [x.unlink() for x in p.glob('*.pyc') if x.is_file() and not x.is_symlink()]"
# Self-restore source (TODO item 15): opkg 21.02 does not tell maintainer scripts where the .ipk is, so the pristine
# copy is made from the files opkg has just unpacked, each verified against the shipped manifest first.
# A refused copy (no space, permissions only: the documented exit 7) is a warning; a damaged freshly unpacked payload
# never starts (exit 8); any other exit (2 usage, 126/127 helper missing or not executable, a crash) means the helper
# itself is not trustworthy, so the installation is not verified and nothing starts either (R4-07b).
# Since 07.11.2026 (owner decision) exits 8 and "other" roll back to the previous working version when one is kept
# (rollback_and_start always ends with exit 1, before enable/restart below).
'''+rollback_block()+'''snapshot=0
/usr/sbin/homensai-vpn-integrity snapshot >/dev/null || snapshot=$?
case "$snapshot" in
    0) rm -f /etc/homensai-vpn/upgrade-result.json ;;
    7) echo INTEGRITY-SNAPSHOT-REFUSED >&2; rm -f /etc/homensai-vpn/upgrade-result.json ;;
    8) echo INTEGRITY-PAYLOAD-DAMAGED: the installed files do not match the package manifest >&2; rollback_and_start INTEGRITY-PAYLOAD-DAMAGED ;;
    *) echo "INTEGRITY-HELPER-FAILED: the integrity helper exited with $snapshot, the installation is not verified" >&2; rollback_and_start INTEGRITY-HELPER-FAILED ;;
esac
rm -f /etc/homensai-vpn/maintenance.json
/etc/init.d/homensai-vpn enable
# a12-36 (plug a1235 on -35, VPN-FLT-046): the early WireGuard seed of -34/-35 (/etc/init.d/homensai-wgseed START=18, WG-SEED-EARLY,
# VPN-SET-103) is gone. An upgrade from -34/-35 leaves nothing of it: the old boot script is disabled and removed with its rc.d links
# (the old prerm normally disabled it and opkg dropped the file; a dangling S18 link or a kept script would stay otherwise), and an early
# seed still waiting in RAM for the WAN (marker + its state; no hosts line was written yet) goes too.
if [ -x /etc/init.d/homensai-wgseed ]; then /etc/init.d/homensai-wgseed disable >/dev/null 2>&1 || true; fi
rm -f /etc/init.d/homensai-wgseed /etc/rc.d/S??homensai-wgseed /etc/rc.d/K??homensai-wgseed
if [ -e /tmp/homensai-wg-seed.wan ]; then rm -f /tmp/homensai-wg-seed.wan /tmp/homensai-wg-seed.json; fi
# G6 (emulator install run 1, 07.11.2026): restart = stop + start; on a first installation (and after the old prerm's stop
# on an upgrade) procd has no homensai-vpn service yet, so the stop half printed "Command failed: Not found" (ubus delete of
# an unknown service) - harmless, but it read as an error. A registered service is restarted as before; otherwise the
# stop runs quietly (its own clean-stop record) and the service starts.
if ubus call service list '{"name":"homensai-vpn"}' 2>/dev/null | grep -q '"homensai-vpn"'; then
    /etc/init.d/homensai-vpn restart
else
    /etc/init.d/homensai-vpn stop >/dev/null 2>&1 || true
    /etc/init.d/homensai-vpn start
fi
# A81-03 (review of -81): the own VPN module's boot service is a COPY (/etc/init.d/homensai-ov, made at the confirmation, kept for the
# early boot protection); opkg replaced the module's files under its running daemon, which went on with the old code. The copy follows
# the package file (verified above by the integrity snapshot; the same form check as ov_main.service_refresh), and a mode that is on
# restarts the service: stop keeps the kill switch and the tunnels (stop_service does nothing, fail closed), start runs the new `early`
# (a running mode keeps its live tunnels) and the new daemon; the watchdog waits one period after a start and a start clears its
# strikes (F79-3/F80-3: restarts never return GL). Enabling / restoring (a transition of the module's own processes) and unknown are
# left alone: the module finishes them, the next start runs the new code. Nothing here returns control to GL.
ov_init=/etc/init.d/homensai-ov
ov_src=/usr/lib/homensai-ov/service/homensai-ov.init
if [ -f "$ov_init" ] && [ -f "$ov_src" ]; then
    if ! cmp -s "$ov_src" "$ov_init"; then
        if [ "$(head -n 1 "$ov_src")" = '#!/bin/sh /etc/rc.common' ] && grep -q 'stop_service()' "$ov_src" && [ "$(tail -n 1 "$ov_src")" = '}' ] &&
           cp "$ov_src" "$ov_init.pending" && chmod 0755 "$ov_init.pending" && mv -f "$ov_init.pending" "$ov_init"; then :
        else
            rm -f "$ov_init.pending"
            echo "VPN-OWN-236 (005-015-236): the own VPN boot service copy was not refreshed (step=refresh); the previous copy stays" >&2
        fi
    fi
    if [ "$(sed -n 's/.*"mode": *"\\([a-z]*\\)".*/\\1/p' /etc/homensai-ov/mode.json 2>/dev/null)" = on ]; then
        "$ov_init" restart || echo "VPN-OWN-236 (005-015-236): the own VPN service did not restart with the new version (step=restart); its kill switch stays, reboot the router" >&2
    fi
fi
# a12-108 fw: a router whose owner confirmed the mode (the boot service copy exists) gets the firmware-upgrade hook of THIS package
# (/lib/upgrade/homensai-ov.sh: it gives VPN control back to GL before a sysupgrade); also an install made before a12-108.
if [ -f "$ov_init" ] && [ -f /usr/lib/homensai-ov/service/homensai-ov-upgrade.sh ]; then
    cp /usr/lib/homensai-ov/service/homensai-ov-upgrade.sh /lib/upgrade/homensai-ov.sh.pending && chmod 0644 /lib/upgrade/homensai-ov.sh.pending &&
        mv -f /lib/upgrade/homensai-ov.sh.pending /lib/upgrade/homensai-ov.sh || rm -f /lib/upgrade/homensai-ov.sh.pending
fi
# a12-111 rc4c W2 (stand rc3 02.12, upgrade111 glui_on): the note on GL's admin pages follows THIS package after every install, upgrade
# or reinstall, also while the mode is off (no service restart above): `sync` = the boot service copy exists (the setting is confirmed)
# and the kept page setting gl_ui is on -> our two files written from this package (only when they differ), else they go. Idempotent;
# never stops the install, never changes VPN.
if [ -f /usr/lib/homensai-ov/service/homensai-ov-glui.sh ]; then
    /bin/sh /usr/lib/homensai-ov/service/homensai-ov-glui.sh sync >/dev/null 2>&1 || true
fi
# a12-108 fw (owner 29.11 20:13): the firmware compatibility check of the installed module on THIS firmware (its record
# /etc/homensai-ov/fw-compat.json = the page's red bar and the refusal of the enable, VPN-OWN-466). A firmware the module is not verified
# for keeps the package (the product and its page work, GL keeps VPN with its own Kill Switch) but «Свой VPN» cannot be enabled; the
# code is printed where the module matters (a module board, or a router it was used on). Never stops the install, never changes VPN.
if [ -f /usr/lib/homensai-ov/lua/ov_main.lua ]; then
    mkdir -p /etc/homensai-ov && chmod 0700 /etc/homensai-ov
    ov_fw=$(/usr/bin/lua /usr/lib/homensai-ov/lua/ov_main.lua --conf /etc/homensai-ov --ram /var/run/homensai-ov fwcheck install 2>/dev/null) ||
        case "$ov_fw" in *"relevant=true"*) echo "VPN-OWN-466 (005-015-466): the own VPN module is not verified for this router firmware: «Свой VPN» stays off and cannot be enabled, GL keeps VPN with its own Kill Switch; install a HomenS.AI version whose list has this firmware or go back to the previous GL firmware keeping the settings" >&2 ;; esac
fi
/etc/init.d/rpcd reload
/usr/bin/python3 /usr/lib/homensai-vpn/luci_cache.py
exit 0
'''
    # opkg 21.02 runs the installed package's prerm with 'upgrade <new>' before the
    # new preinst; a removal passes 'remove'. Only an upgrade may proceed over a
    # journal whose apply worker is provably gone (the new supervisor recovers it).
    # The guard runs again after the stop, before anything is disabled or removed: a Start accepted between the first
    # assessment and the stop, or a shutdown whose recovery did not finish (pair session not STOPPED/FAILED, journal
    # not closed, records the controller could not read), refuses the removal/upgrade while the recovery code is still
    # installed. R4-07a: the refusal then starts the (still enabled, still installed) service again, so the supervisor
    # that owns the recovery is running when the package operation aborts - a stopped service has no recovery path.
    # The supervisor starts Auto only from an owner-started intent it finds on disk, never from this start.
    # Plan item 54 (F-16/F-17): the first guard writes the maintenance marker under the control lock before it assesses, so
    # a Start between the assessment and the stop is refused (MAINTENANCE-IN-PROGRESS). The second guard ('-stopped') first
    # waits (bounded, STOP_WAIT) until every service process has exited - init.d stop only asks procd - and refuses when
    # the supervisor's shutdown record says its recovery did not finish. Any refusal removes the marker; on success it
    # stays for the new package's preinst/postinst (an upgrade) or for good with the removed package (a removal).
    # A81-03 (review of -81): «Свой VPN» (the own VPN module, /usr/lib/homensai-ov) owns the router's VPN while its mode is not off: GL's
    # clients and rules are switched off and only the module's kill switch protects the LAN. A removal in that state left the module's
    # boot service copy (/etc/init.d/homensai-ov, not a package file) behind: its boot guard closed the LAN for good. So a removal
    # (never an upgrade: the module keeps running, postinst restarts it with the new code) first runs the module's own return to GL - the
    # one-shot form of the «Вернуть управление GL» button (`restore owner`, under the module lock) - and proceeds only when the mode reads
    # off afterwards; otherwise VPN-OWN-233 refuses the removal and nothing else is changed (the maintenance marker of the first guard
    # goes, like any refusal). «Who owns the tunnels» as the module and its init read it: an existing mode file owns unless it says off
    # (an unreadable one is not off); a missing one owns only while the hand-off's flash marks are there (the GL copy, the neutral files).
    # The owner check is the module's single truth table (owner_fn: ov_owner() of its init, the same text as its watchdog, py/ov_mode.owner).
    # E82-04 / E82-05 (review of -82): the return runs AFTER the last refusal of the product (the second guard, '-stopped'): a refusal
    # there never leaves «Свой VPN» already switched off. The return is then the last step that can refuse; its refusal starts the
    # monitoring service again (stopped above) and removes the maintenance marker, like the '-stopped' refusal.
    # With hold_gl (default on) `restore owner` gives GL its settings back and KEEPS the module's block until GL's VPN is confirmed (mode
    # 'restoring' + gl-hold.json). A removal never leaves that block behind (the module that would check GL's VPN is being removed - a
    # block without its module = no internet for good): it waits a bounded time (HOLD_TRIES checks, 10 s apart, each one `restore owner` =
    # one confirmation check) for GL's VPN, then ends the block itself (`hold-release`, the page's «Снять блокировку»): the network then
    # goes as GL is set up. Only a mode that still owns after that (the return failed / was rolled back) refuses with VPN-OWN-233.
    own_return=owner_fn()+'''ov_main='/usr/bin/lua /usr/lib/homensai-ov/lua/ov_main.lua --conf /etc/homensai-ov --ram /var/run/homensai-ov'
ov_owns() {
    ov_owner /etc/homensai-ov
    [ "$mode" != off ]
}
ov_holding() {
    ov_owner /etc/homensai-ov
    [ "$mode" = restoring ] && [ -e "$(ov_file /etc/homensai-ov/gl-hold.json)" ]  # a12-107: the RAM shadow on a read-only flash
}
if [ "$action" = check ] && ov_owns; then
    echo "own VPN mode is on: returning control to GL before the removal (this can take a few minutes)" >&2
    ov_out=$($ov_main restore owner 2>&1) || true
    ov_try=0
    while ov_holding && [ "$ov_try" -lt '''+str(HOLD_TRIES)+''' ]; do
        sleep 10
        $ov_main restore owner >/dev/null 2>&1 || true
        ov_try=$((ov_try + 1))
    done
    if ov_holding; then
        echo "VPN-OWN-229 (005-015-229): GL's VPN is not confirmed after the return to GL; the package removal ends the block of «Свой VPN» now (VPN-OWN-231): the network goes as GL is set up" >&2
        $ov_main hold-release >/dev/null 2>&1 || true
    fi
    if ov_owns; then
        printf '%s\n' "$ov_out" | tail -n 3 >&2
        rm -f /etc/homensai-vpn/maintenance.json
        /etc/init.d/homensai-vpn start || echo LIFECYCLE-RESTART-FAILED: the service could not be started again after the refusal >&2
        '''+SDK_REARM+'''
        echo "VPN-OWN-233 (005-015-233): «Свой VPN» could not return control to GL, the package is NOT removed; «Свой VPN» keeps protecting the network as before and the monitoring service runs again. When the mode reads on, press «Вернуть управление GL» on the page; while a return runs, wait until the mode is off; then remove the package again" >&2
        exit 1
    fi
fi
'''
    # A81-03: after a removal that goes ahead the mode is off (returned above, or never on): the module's own «setting off» (`mode off`:
    # the confirmation withdrawn, its boot service stopped, disabled and deleted, its NTP hotplug copy deleted) - a later reinstall asks
    # for the confirmation again instead of meeting a confirmed mode without its boot service. Whatever that leaves is removed here.
    own_cleanup='''    if [ -e /etc/init.d/homensai-ov ]; then
        $ov_main mode off >/dev/null 2>&1 || true
    fi
    if [ -e /etc/init.d/homensai-ov ]; then
        /etc/init.d/homensai-ov stop >/dev/null 2>&1 || true
        /etc/init.d/homensai-ov disable >/dev/null 2>&1 || true
        rm -f /etc/init.d/homensai-ov
    fi
    for f in /etc/rc.d/S??homensai-ov /etc/rc.d/K??homensai-ov /etc/hotplug.d/ntp/90-homensai-ov /lib/upgrade/homensai-ov.sh; do
        if [ -e "$f" ] || [ -L "$f" ]; then rm -f "$f"; fi
    done
    # a12-111 glui: the note on GL's admin pages (our nginx include + GL rpc object) goes with the package; GL's own files were never
    # changed. The helper removes and reloads nginx; whatever is left after it (no helper) is removed here (GL serves its page as before).
    if [ -f /usr/lib/homensai-ov/service/homensai-ov-glui.sh ]; then
        /bin/sh /usr/lib/homensai-ov/service/homensai-ov-glui.sh remove >/dev/null 2>&1 || true
    fi
    for f in /etc/nginx/gl-conf.d/homensai-glui.conf /usr/lib/oui-httpd/rpc/homensai_ov; do
        if [ -e "$f" ]; then rm -f "$f" "$f.new"; nginx -s reload >/dev/null 2>&1 || true; fi
    done
'''
    # a13-129 (stand 06.12, -127 -> -128 first attempt: opkg «prerm script failed» with no reason line): under `set -eu` a non-zero
    # stop / disable of the init script ended prerm silently. Both now say their exit code before the abort (a failed stop still aborts
    # with its own code: test_failed_stop_aborts_prerm_before_disabling_service).
    prerm=header+ACTION+guard_block('"$action"')+'''/etc/init.d/homensai-vpn stop || { rc=$?; echo "prerm: /etc/init.d/homensai-vpn stop returned rc=$rc; the package operation is aborted" >&2; exit $rc; }
if ! '''+guard_block('"$action-stopped"')+'''then
    /etc/init.d/homensai-vpn start || echo LIFECYCLE-RESTART-FAILED: the service could not be started again after the refusal >&2
    '''+SDK_REARM+'''
    echo LIFECYCLE-REFUSED-AFTER-STOP: the recovery is not finished, the service runs again, the package operation is aborted >&2
    exit 1
fi
'''+own_return+'''/etc/init.d/homensai-vpn disable || { rc=$?; echo "prerm: /etc/init.d/homensai-vpn disable returned rc=$rc; the package operation is aborted" >&2; exit $rc; }
# The optional active TCP reset (flow_reset_rst) leaves its own nft table behind; a removal or upgrade drops it (idempotent).
if nft list table inet homensai_vpn_rst 2>/dev/null | grep -q homensai-owned-rst; then
    nft delete table inet homensai_vpn_rst >/dev/null 2>&1 || true
fi
if [ "$action" = check ]; then
'''+own_cleanup+'''    # Removal: no DNS-through-both-tunnels snippet (dns_dual) stays behind; each GL per-tunnel dnsmasq runs GL's own
    # configuration again. Auto's Stop already removed them; this covers a stopped service with leftovers.
    for snippet in /tmp/dnsmasq.d.*/homensai-dns-dual.conf; do
        [ -f "$snippet" ] || continue
        instance=${snippet#/tmp/dnsmasq.d.}; instance=${instance%/homensai-dns-dual.conf}
        rm -f "$snippet" && /etc/init.d/dnsmasq restart "$instance" >/dev/null 2>&1 || true
    done
    # Item 159 F-17: bytecode Python wrote while the program ran is not a package file; without it opkg removes the
    # program directories instead of leaving them behind.
    rm -rf /usr/lib/homensai-vpn/__pycache__
    # Item 159 F-16: "Add a VPN channel" files hold VPN keys. A file no OpenVPN section uses any more (its channel was
    # removed, or "Restore as it was" brought back older settings) is deleted with its .auth; a file a configured
    # channel still uses stays, because deleting it would break that VPN; the line below says so.
    for f in /etc/openvpn/homensai_*.ovpn /etc/openvpn/homensai_*.auth; do
        [ -f "$f" ] || continue
        if grep -qsF "${f%.*}.ovpn" /etc/config/openvpn; then
            echo "kept $f: a configured OpenVPN channel still uses it (it holds VPN keys); remove the channel in LuCI, then delete the file" >&2
        else
            rm -f "$f"
        fi
    done
fi
exit 0
'''
    # Item 159 F-17 (VM OpenWrt 24.10.8): opkg removes the files but leaves the program's directories behind; after a
    # removal (not an upgrade, where the new files are already in place) postrm deletes those that are now empty.
    # rmdir never deletes a directory with anything left in it; the settings (/etc/config/homensai_vpn, /etc/homensai-vpn)
    # are not touched.
    postrm=header+'''[ "${1:-}" = upgrade ] && exit 0
for top in /usr/lib/homensai-vpn /www/luci-static/resources/homensai-vpn /www/luci-static/resources/view/homensai-vpn; do
    [ -d "$top" ] || continue
    for d in $(find "$top" -depth -type d 2>/dev/null); do rmdir "$d" 2>/dev/null || true; done
done
exit 0
'''
    return {'preinst':preinst,'postinst':postinst,'prerm':prerm,'postrm':postrm}


def sdk_fragment():
    rows=['# Generated by package_hooks.py; do not edit independently.']
    for name,body in scripts(SDK_VERSION).items():
        body=body.replace('$','$$').replace(SDK_VERSION,'$(PKG_VERSION)-$(PKG_RELEASE)')
        rows.extend(['define Package/homensai-auto-vpn/'+name,body.rstrip(),'endef',''])
    return '\n'.join(rows).rstrip()+'\n'


if __name__=='__main__':
    (SOURCE/'package-hooks.mk').write_bytes(sdk_fragment().encode('utf8'))
