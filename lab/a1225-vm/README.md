# a1225-vm: disposable OpenWrt guests for the homensai-vpn restore feature

Offline only. Never talks to 192.168.12.1 / 192.168.8.1, never changes Windows networking.
Every container runs with `--network none` and `EMU_NET=offline` (QEMU user networks with `restrict=on`).

## What these images are

`homensai-x86-vm:*` and `homensai-mt3000-emu:*` are NOT plain OpenWrt containers. Each image runs
`qemu-system-*` (TCG, 1 vCPU) as the container's main process and boots a full OpenWrt guest from `/lab/disk.img`.
The guest console is a TCP socket at `127.0.0.1:4555` inside the container. Commands are sent with `qc.py`
(copy of the lab's serial helper). The disk lives in the container layer, so `docker rm -f` destroys everything.

| Image | Guest | Notes |
|---|---|---|
| `homensai-x86-vm:2410-fresh` | OpenWrt 24.10.8 x86/64, kernel 6.6, busybox 1.36.1 | Preferred for modern behaviour. Boots in about 1-2 min. |
| `homensai-x86-vm:2102-fresh` | OpenWrt 21.02.7 x86/64, kernel 5.4 | Closest x86 image to the MT3000 base (21.02), no GL.iNet userland. |
| `homensai-mt3000-emu:golden` | GL.iNet GL-MT3000 profile, "21.02-SNAPSHOT" mediatek/mt7981 aarch64, glversion 4.11.0, kernel 5.4, hostname GL-MT3000 | Closest to the real MT3000: same OpenWrt base, GL UCI configs (glipv6, mtkhnat, ovpnclient, route_policy, wireguard) and GL version file. Still QEMU `virt`, not the real SoC and no real GL services. |
| `homensai-openwrt-bare-emu:golden` | stock 21.02.7 aarch64 | NOT RUN here. Same launcher as the MT3000 emu. |
| `homensai-x86-vm:2305-*`, `2203-*` | 23.05 / 22.03 x86 | NOT RUN here (same launcher as 2410/2102, `-installed` variants have the package pre-installed). |

Verified inside all three images that were run (see `results/*.log`): `/sbin/sysupgrade`, `/bin/opkg`,
`/sbin/procd`, `/sbin/ubusd`, `/sbin/rpcd`, `/bin/ubus` exist and procd/ubusd/rpcd are running; `ubus list` works
(about 21-30 objects), `ubus call system board` answers, `ubus call session list` answers, `opkg install/remove` of a
local `.ipk` works offline, `sysupgrade -b` and `sysupgrade -r` work. No feeds are reachable, so `opkg install curl`
fails with "Unknown package" (2410, 2102) or finds it already installed (mt3000 emu).

## Start, use, destroy (by hand)

Git Bash on Windows rewrites `/lab/...` paths; set `MSYS_NO_PATHCONV=1` first (PowerShell does not need it).

```sh
export MSYS_NO_PATHCONV=1
IMG=homensai-x86-vm:2410-fresh
docker image inspect --format '{{.Id}}' $IMG
docker run -d --name a1225-vm --network none -m 1200m -e EMU_NET=offline $IMG   # use -m 1500m for homensai-mt3000-emu
docker cp lab/a1225-vm/qc.py a1225-vm:/tmp/qc.py
# wait for the guest: the image ships a stale /lab/console.log, so do not just grep it once. Poll until this prints HAVE_42
docker exec a1225-vm python3 /tmp/qc.py 'test -x /sbin/sysupgrade && echo HAVE_$((40+2))' --timeout 30
```

Do not type into the console while GRUB is still showing (about the first 30-60 s); it corrupts the boot.
`a1225vm.py up` waits for the boot message and then polls.

Run commands in the guest (each call is a separate shell, exit code is returned):

```sh
docker exec a1225-vm python3 /tmp/qc.py 'cat /etc/openwrt_release; opkg print-architecture' --timeout 30
```

Copy a file in. There is no `scp`, no `base64` in the guest and no network, so the helper writes bytes through the
serial console as `printf '\NNN'` octal escapes (fine up to a few hundred KB; a 2 MB package takes many minutes):

```sh
python -I lab/a1225-vm/a1225vm.py put a1225-vm path/to/homensai-vpn_X_all.ipk /tmp/homensai-vpn.ipk
```

Package lifecycle and backup/restore in the guest:

```sh
python -I lab/a1225-vm/a1225vm.py sh a1225-vm 'opkg install /tmp/homensai-vpn.ipk'      # first install
python -I lab/a1225-vm/a1225vm.py sh a1225-vm 'opkg install /tmp/homensai-vpn-NEW.ipk'  # upgrade (opkg install over an installed package upgrades it)
python -I lab/a1225-vm/a1225vm.py sh a1225-vm 'opkg remove homensai-vpn'
python -I lab/a1225-vm/a1225vm.py sh a1225-vm 'sysupgrade -b /tmp/b.tgz; tar -tzvf /tmp/b.tgz'   # create a backup, list it
python -I lab/a1225-vm/a1225vm.py sh a1225-vm 'sysupgrade -r /tmp/b.tgz'                         # restore (= tar -C / -xzf, see below)
```

Note: `opkg upgrade FILE.ipk` is not needed and was not used; `opkg install FILE.ipk` of a newer version
prints "Upgrading ... from X to Y". Dependencies that are not installed cannot be fetched (offline): the package's
own `Depends:` must already be satisfied in the image or the install is refused.

Destroy (also a virtual power cut: `docker kill` then `docker start` keeps the disk; `docker restart` reboots):

```sh
docker rm -f a1225-vm
```

## Automated run

```sh
cd lab/a1225-vm
python -I run_tar_probe.py homensai-x86-vm:2410-fresh      # fresh container, probe, opkg demo, container removed
A1225_MEM=1500m python -I run_tar_probe.py homensai-mt3000-emu:golden
```

It writes `results/<image>.log` (image id on the first lines, every command and raw output). Container names are
`a1225-vm-<image-tag>`; pass `--keep` to leave the container for inspection (remove it yourself).
Archives are built as bytes by `make_archives.py` (nothing is extracted on the host); extraction happens only in the guest.
The GNU tar reference listing runs in a separate `debian:12` container, `--network none`, read-only mount, listing only.

## The restore command in these images

Read from the guest's `/sbin/sysupgrade` (21.02 line 291, 24.10 line 337): with no `platform_restore_backup` hook
(none on x86 or in the MT3000 emu), `sysupgrade -r FILE` is exactly `tar -C / -x${TAR_V}zf "$CONF_RESTORE"` with
`TAR_V` empty (busybox tar, run as root, no member filtering, no path check). `sysupgrade -b` is
`tar c -C / -T <conffile list>` piped to gzip, with a generated `etc/uci-defaults/10_disable_services` member in 24.10 only.

## Limits

- It is QEMU TCG emulation, not an MT3000: no real flash/UBI/overlay layout, no real GL.iNet services or firmware
  hooks, no real MT7981 drivers, no real boot/upgrade partition logic. `sysupgrade -b/-r` are the stock scripts,
  but a real MT3000's GL firmware may carry a different busybox build or patches. The "can't create symlink/hardlink"
  refusals below come from busybox in these images; confirm the busybox version/applet on the real device before relying on them.
- The x86 images are not the MT3000's architecture (aarch64 vs x86-64). The `homensai-mt3000-emu:golden` image is aarch64
  and the closest, but it is a synthetic GL-like rootfs.
- `-installed` images were not used; the package itself was not installed or restored here (only a dummy `a1225-dummy` ipk).
- No network: nothing about downloads, feeds, DNS or real VPN tunnels is tested.
