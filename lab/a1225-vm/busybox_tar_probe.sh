#!/bin/sh
# Runs INSIDE the disposable OpenWrt guest only. Archives are pre-built in /tmp/arch/*.tgz by run_tar_probe.py.
# Restore command of this image's /sbin/sysupgrade -r is: tar -C / -x${TAR_V}zf "$CONF_RESTORE"  (no platform hook on x86)
# Prints metadata only (types, link counts, sizes, md5 of /etc/shadow), never the content of /etc/shadow.
A=/tmp/arch
say() { printf '\n##### %s\n' "$*"; }
meta() { for p in "$@"; do if [ -e "$p" ] || [ -L "$p" ]; then ls -ldn "$p" | sed 's/^/  /'; else echo "  (absent) $p"; fi; done; }
cleanup() { rm -rf /etc/config/x /etc/config/dup /etc/lnk /root/pwned /tmp/up-marker /etc/hl /etc/hl2 /etc/lnk_sanity /etc/hl_sanity /etc/fifo1 /etc/chr1 /etc/blk1 \
  /root/homensai-preinstall /etc/config/pre; }
shadow_state() { echo "  shadow md5=$(md5sum /etc/shadow | cut -d' ' -f1) links=$(ls -ln /etc/shadow | awk '{print $2}') size=$(ls -ln /etc/shadow | awk '{print $5}')"; }
vis() { tr '\n' '~'; echo " (entries=$(wc -l < /tmp/vis.n))"; }
restore2() { sysupgrade -r "$1" >/tmp/r.out 2>&1; echo "  sysupgrade -r $1 -> rc=$?"; sed 's/^/    | /' /tmp/r.out; }
tarx() { tar -C / -xzf "$1" >/tmp/r.out 2>&1; echo "  tar -C / -xzf $1 -> rc=$?"; sed 's/^/    | /' /tmp/r.out; }

say "ENV"; cat /etc/openwrt_release | grep -E 'RELEASE|TARGET'; busybox 2>&1 | head -1; echo "restore line:"; grep -n 'tar -C / -x' /sbin/sysupgrade
say "tar applets/features"; busybox --list | grep -E '^(tar|gzip|zcat|base64|md5sum)$' | tr '\n' ' '; echo
cp /etc/shadow /tmp/shadow.orig; SM=$(md5sum /etc/shadow | cut -d' ' -f1)
mkdir -p /etc/config

for mode in sysupgrade tar; do
  say "MODE=$mode"
  for c in dotdot dotslash absolute dotdot_mid; do
    cleanup; say "[$mode] case $c"; tarlist=$(tar -tzvf $A/$c.tgz 2>&1 | sed 's/^/    list| /'); echo "$tarlist"
    if [ $mode = sysupgrade ]; then restore2 $A/$c.tgz; else tarx $A/$c.tgz; fi
    meta /etc/config/x /tmp/up-marker
  done
  cleanup; say "[$mode] case symlink_then_file (etc/lnk -> /root, then etc/lnk/pwned)"
  tar -tzvf $A/symlink.tgz 2>&1 | sed 's/^/    list| /'
  mkdir -p /root
  if [ $mode = sysupgrade ]; then restore2 $A/symlink.tgz; else tarx $A/symlink.tgz; fi
  meta /etc/lnk /root/pwned /etc/lnk/pwned
  cleanup; say "[$mode] case hardlink_to_shadow (etc/hl hardlink of etc/shadow, then regular etc/hl)"
  tar -tzvf $A/hardlink.tgz 2>&1 | sed 's/^/    list| /'
  echo "  before:"; shadow_state
  if [ $mode = sysupgrade ]; then restore2 $A/hardlink.tgz; else tarx $A/hardlink.tgz; fi
  echo "  after:"; shadow_state; meta /etc/hl /etc/shadow
  [ "$(md5sum /etc/shadow | cut -d' ' -f1)" = "$SM" ] && echo "  RESULT shadow content UNCHANGED" || echo "  RESULT shadow content CHANGED"
  cp /tmp/shadow.orig /etc/shadow; rm -f /etc/hl
  cleanup; say "[$mode] sanity: kernel/fs can do ln and ln -s here"
  ln -s /root /etc/lnk_sanity 2>&1 && echo "  ln -s ok" ; ln /etc/passwd /etc/hl_sanity 2>&1 && echo "  ln (hardlink of /etc/passwd) ok"; rm -f /etc/lnk_sanity /etc/hl_sanity
  cleanup; say "[$mode] case symlink_rel (etc/lnk -> ../root, then etc/lnk/pwned)"
  tar -tzvf $A/symlink_rel.tgz 2>&1 | sed 's/^/    list| /'
  if [ $mode = sysupgrade ]; then restore2 $A/symlink_rel.tgz; else tarx $A/symlink_rel.tgz; fi
  meta /etc/lnk /root/pwned
  cleanup; mkdir -p /etc/lnk; say "[$mode] case symlink over EXISTING dir etc/lnk (symlink member etc/lnk -> /root, then etc/lnk/pwned)"
  if [ $mode = sysupgrade ]; then restore2 $A/symlink.tgz; else tarx $A/symlink.tgz; fi
  meta /etc/lnk /root/pwned /etc/lnk/pwned
  cleanup; say "[$mode] case hardlink2 (etc/hl2 hardlink of etc/passwd on the overlay, then regular etc/hl2 with marker)"
  cp /etc/passwd /tmp/passwd.orig; cp /tmp/passwd.orig /etc/passwd; PM=$(md5sum /etc/passwd | cut -d' ' -f1)
  tar -tzvf $A/hardlink2.tgz 2>&1 | sed 's/^/    list| /'
  if [ $mode = sysupgrade ]; then restore2 $A/hardlink2.tgz; else tarx $A/hardlink2.tgz; fi
  meta /etc/hl2 /etc/passwd
  [ "$(md5sum /etc/passwd | cut -d' ' -f1)" = "$PM" ] && echo "  RESULT passwd content UNCHANGED" || echo "  RESULT passwd content CHANGED (hardlink write-through)"
  cp /tmp/passwd.orig /etc/passwd; rm -f /etc/hl2
  cleanup; say "[$mode] case symlink_plain (etc/lnk3 -> passwd, no slash, no ..)"
  tar -tzvf $A/symlink_plain.tgz 2>&1 | sed 's/^/    list| /'
  if [ $mode = sysupgrade ]; then restore2 $A/symlink_plain.tgz; else tarx $A/symlink_plain.tgz; fi
  meta /etc/lnk3; rm -f /etc/lnk3
  cleanup; say "[$mode] case hardlink_intra (regular etc/hlsrc, then hardlink etc/hl3 -> etc/hlsrc, both inside the archive)"
  tar -tzvf $A/hardlink_intra.tgz 2>&1 | sed 's/^/    list| /'
  if [ $mode = sysupgrade ]; then restore2 $A/hardlink_intra.tgz; else tarx $A/hardlink_intra.tgz; fi
  meta /etc/hlsrc /etc/hl3; rm -f /etc/hlsrc /etc/hl3
  cleanup; say "[$mode] case special (fifo, char dev, block dev)"
  tar -tzvf $A/special.tgz 2>&1 | sed 's/^/    list| /'
  if [ $mode = sysupgrade ]; then restore2 $A/special.tgz; else tarx $A/special.tgz; fi
  meta /etc/fifo1 /etc/chr1 /etc/blk1
  cleanup; say "[$mode] case duplicate names (etc/config/dup: DUP-A then DUP-B)"
  tar -tzvf $A/dup.tgz 2>&1 | sed 's/^/    list| /'
  if [ $mode = sysupgrade ]; then restore2 $A/dup.tgz; else tarx $A/dup.tgz; fi
  meta /etc/config/dup; echo "  content: $(cat /etc/config/dup 2>&1)"
  cleanup; say "[$mode] case duplicate: regular file replaced by symlink to /root/pwned? (dup2: file then symlink same name)"
  tar -tzvf $A/dup2.tgz 2>&1 | sed 's/^/    list| /'
  if [ $mode = sysupgrade ]; then restore2 $A/dup2.tgz; else tarx $A/dup2.tgz; fi
  meta /etc/config/dup /root/pwned
  cleanup; say "[$mode] case root/homensai-preinstall member"
  tar -tzvf $A/preinstall.tgz 2>&1 | sed 's/^/    list| /'
  if [ $mode = sysupgrade ]; then restore2 $A/preinstall.tgz; else tarx $A/preinstall.tgz; fi
  meta /root/homensai-preinstall /root/homensai-preinstall/probe.txt /etc/config/pre
  cleanup
done

say "sysupgrade -b (names/types only)"
mkdir -p /tmp/bk; rm -f /tmp/bk/b.tgz
sysupgrade -b /tmp/bk/b.tgz >/tmp/bk/b.out 2>&1; echo "rc=$?"; sed 's/^/  | /' /tmp/bk/b.out
ls -ln /tmp/bk/b.tgz | sed 's/^/  /'
echo "-- tar -tzvf:"; tar -tzvf /tmp/bk/b.tgz 2>&1
echo "-- sysupgrade -l (conffile list):"; sysupgrade -l 2>&1 | head -60

say "newline / backslash names: busybox listing (newline shown as ~ ; entries = wc -l of the output)"
for n in nl bs; do
  echo "-- $n tar -tzf | tr"; tar -tzf $A/$n.tgz 2>&1 | tee /tmp/vis.n | vis
  echo "-- $n tar -tzvf | tr"; tar -tzvf $A/$n.tgz 2>&1 | tee /tmp/vis.n | vis
  echo "-- $n restore (tar -C / -xzf):"; tar -C / -xzf $A/$n.tgz 2>&1 | sed 's/^/  | /'; echo "  rc=$?"
  echo "  created (find in /etc):"; find /etc -maxdepth 2 \( -name '*nl*' -o -name '*INJECTED*' -o -name '*back*' -o -name 'config?x' \) 2>/dev/null | tr '\n' '~'; echo
  find /etc -maxdepth 2 \( -name '*nl*' -o -name '*INJECTED*' -o -name '*back*' -o -name 'config?x' \) -exec rm -rf {} + 2>/dev/null
done
cp /tmp/shadow.orig /etc/shadow
say DONE
