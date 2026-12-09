# HomenS.AI / Serhii Khomenko / https://homensai.com -- see LICENSE
# a12-108 fw (owner 29.11 20:02 «what happens when the router firmware is upgraded?»): the own VPN module's hook of a firmware upgrade.
# Installed as /lib/upgrade/homensai-ov.sh by the module itself when the owner confirms the mode (ov_main.upghook_set, like the boot
# service copy and the NTP hotplug: a user who never turns «Свой VPN» on gets nothing of the module outside /usr/lib/homensai-ov); removed
# with the setting off and by the package removal. It is NOT kept by an upgrade (not in keep.d): the new firmware has no module program.
# /sbin/sysupgrade (GL 4.x / OpenWrt 21.02; GL's own page runs it too: /usr/bin/one_click_upgrade -> `sysupgrade [-k] [-n] <image>`)
# and its stage2 source every /lib/upgrade/*.sh (`include /lib/upgrade`): this file only DEFINES a function and puts it FIRST into the
# hook list sysupgrade_init_conffiles. do_save_conffiles runs that list after the image check and before the list of kept files is made
# (so whatever the hook writes to /etc/homensai-ov is in the kept copy). The same list also runs for `sysupgrade -b` (a settings backup)
# and `-l` (the list): the hook acts only for a real upgrade - an image is named, not -T, not -b / -l. Not run by sysupgrade at all: -n
# (no settings kept = a factory state, docs/KNOWN-LIMITATIONS) and -f <backup> (the settings come from that backup; the kept boot service
# handles it at the first boot). The hook never fails the upgrade and never exits the sysupgrade shell; the work is
# `/etc/init.d/homensai-ov fw_prepare` (the return of VPN control to GL, bounded in time; see the init).
homensai_ov_fw_prepare() {
	[ -n "${IMAGE:-}" ] || return 0
	[ "${TEST:-0}" = 0 ] || return 0
	[ -z "${CONF_BACKUP:-}" ] || return 0
	[ "${CONF_BACKUP_LIST:-0}" = 0 ] || return 0
	ovi=${OV_FW_INIT:-/etc/init.d/homensai-ov}  # tests only: a stand-in for the kept service
	[ -x "$ovi" ] || return 0
	echo "HomenS.AI own VPN: giving VPN control back to GL before the firmware upgrade (VPN-OWN-467 / 468 in the system log)" >&2
	( "$ovi" fw_prepare </dev/null >/dev/null 2>&1 ) || :
	return 0
}
case " ${sysupgrade_init_conffiles:-} " in
	*" homensai_ov_fw_prepare "*) ;;
	*) sysupgrade_init_conffiles="homensai_ov_fw_prepare ${sysupgrade_init_conffiles:-}" ;;
esac
