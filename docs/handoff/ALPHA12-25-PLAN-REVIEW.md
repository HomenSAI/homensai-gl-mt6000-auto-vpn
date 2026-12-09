# alpha12-25 — independent review of the findings AND of the plan (G00)

Date 14.11.2026. Reviewer: Claude (Opus 5.5), separate worktree `C:/homensai/wt/a1225`, branch `fix/a12-25-restore` from
`4b40f04672928183e7210d08bb27c262738304a0` (integ/a12-24, product source `4b1f1f50…` + release record). Reviewed inputs and their
SHA256 at review time:

| Input | SHA256 |
|---|---|
| docs/handoff/ALPHA12-25-SECURITY-PLAN.ru.md (original plan, copied unchanged from the root checkout) | `2a965f1d08b2a24b6ecff8b2b3d634902b6a81c070f2705b21d40547368797db` |
| docs/handoff/ALPHA12-25-SECURITY-TASKS.json (original register) | `0573357602b2562af199a6cbcdd97a0b0913eb873a8e20d6710dfbba206d6ad1` |
| NEXT-AI-ALPHA12-25.md | `d230025249d20f9fa001641bab66055a4306b94db4625eac2828cc77074ad81f` |
| private/security-cross-20261113/FINAL-REVIEW-20261114.ru.md, CODEX-REVIEW.md | read, private, not copied |

Baseline facts checked afresh (G01): `C:/homensai/wt/a1224-integ` is clean at `4b40f046`; `VERSION.json` = `2.1.0-alpha12`,
package revision 24. `git log --all -G'alpha12-25' -- VERSION.json` is empty and no ref named `*12-25*` exists locally or on the
canonical Gitea remote → **revision 25 is free**. The root checkout (`feature/minimum-ui-20261026`) has foreign staged/unstaged WIP;
it was not modified (only the three untracked handoff files were copied from it).

Reproductions (G02) are my own: `router/tests/test_restore_recovery.py` + the REAL Lua verifier through
`router/tests/lua/restore_verify_cli.lua`, valid names (`backup-20261113-101500.tar.gz`), real tar/gzip/sha256, the lock passed
as a context manager. Logs on the unchanged base: `docs/handoff/ALPHA12-25-EVIDENCE/red-base-4b40f046-*.log` (both canonical
images: every test fails by the defect it names; no import/fixture errors).

## 1. Verdict per finding

| ID | Verdict | Current code | Minimal trigger / rights | My evidence | Plan correction |
|---|---|---|---|---|---|
| F01 exclusion | **CONFIRMED, one-sided** | `lifecycle_guard.main` (no restore check); the other direction exists: `restore_point.apply` refuses a live maintenance marker under the same control lock | root installer (opkg/02-install.sh) during the ~10-130 s restore window | `F01Exclusion` RED: check/upgrade/prepare pass with a live `restore_point.py run` | Plan says “the hook ends before opkg, a checker-time lock is not enough”: **already solved on the restore side** — `maintenance.json` is persistent, refreshed by every hook, valid ≤900 s and cleared by postinst. Only the guard side is missing. New risk the plan missed: once the guard refuses on the restore marker, an **orphan marker would also block package operations** → F01 must ship together with F03 liveness. The **old prerm (-24) cannot know** the new rule: on a -24→-25 upgrade only the new preinst/postinst refuse. |
| F02 exact archive | **CONFIRMED** | `run`: `verify(inspect() or entry)` checks the newest copy, `sysupgrade -r` gets the confirmed name | concurrent root backup/prune (02-install.sh makes B and prunes old copies outside any lock) | `F02ExactArchive` RED: B appears, A corrupted → corrupt A bytes given to sysupgrade | Adopt the plan's preferred variant concretely: the **already verified bytes** are written by apply (under the control lock, before Stop) to a private exclusive staging file in RAM (`/var/run/homensai-vpn/restore-<op>.tar.gz`, 0600, O_EXCL/O_NOFOLLOW, ≤64 MiB, fsync); the run re-verifies the staged file against the confirmed digest and gives **only that path** to sysupgrade. Holding an fd is rejected: sysupgrade takes a path. The owner can bind the exact copy: `restore_info` returns `sha256`, `restore_apply` accepts the optional `sha256` (mismatch → COPY-CHANGED). |
| F03 marker liveness | **CONFIRMED** (and UI-visible) | `apply`: `lexists(marker)` → ALREADY-RUNNING; page `show()` refuses on `running` | a crash/kill of the agent or child after the marker | `F03Liveness` RED | Plan proposes PID+starttime+boot (+lease). **Changed:** liveness = an exclusive `flock` on `restore-owner.lock` taken by apply before the marker and **inherited** by the detached child (`pass_fds`) and by `sysupgrade -r` itself; the kernel drops it when the last holder dies → no PID reuse, no age, no gap between parent release and child acquire. Legacy (-24) markers have no lock: a `/proc` scan for `restore_point.py run` keeps them alive; an unreadable `/proc` or a lock error = UNKNOWN = alive. Orphan before APPLYING → reclaimed by the next owner request; orphan at/after APPLYING → fence (F05). |
| F04 sync/reboot rc | **CONFIRMED**, wider | `run`: rc of `sync` and `reboot` ignored; reboot exception → `fail()` says “nothing was replaced” after a successful apply | reboot binary failure | `RunOutcomes.test_f04` RED | New code `PREINSTALL-RESTORE-REBOOT-FAILED` (settings restored, reboot not done); `REBOOTING` only after reboot rc=0 and it still means *requested*, not boot-verified: the durable record stays `REBOOT_REQUESTED` until a different boot id is seen. Sync failure is recorded, reboot is still attempted (busybox reboot syncs). |
| F05 partial state | **CONFIRMED** + new N3 | `run` failure path: FAILED, marker removed, no durable phase; `auto-resume.json` only removed on success | sysupgrade rc≠0/timeout/crash after extraction began | `RunOutcomes.test_f05` RED | Durable record `restore-state.json` in `/root/homensai-preinstall` (outside the archive tree; members under it are refused by F07) written+fsynced (file and directory) **before** each phase; no APPLYING without a durable APPLYING. Fence = APPLYING without owner, POSSIBLY_PARTIAL, APPLIED/REBOOT_FAILED, REBOOT_REQUESTED in the same boot. A fenced restore needs the owner's explicit `reconcile:true`; nothing replays automatically. **N3:** a failed/partial restore could leave an `auto-resume.json` brought back by the archive → now removed after any outcome from APPLYING on. Package hooks and Start are *not* fenced by a partial state (owner may need a reinstall to recover) — documented, see §4. |
| F06 sidecar grammar | **CONFIRMED** + N5 | Python `SUM` vs Lua pattern | privileged sidecar edit; availability only | `TwinVerdicts.test_f06` RED (Python DAMAGED, Lua accepts) | Grammar: one line `^[0-9a-f]{64}([ \t]+\*?NAME)?[ \t]*(\r?\n)?$`, NAME = the copy's basename or a path ending in `/basename`; >4096 bytes refused. The install kit writes the bare digest (accepted); `sha256sum FILE > FILE.sha256` (accepted). **N5:** both twins read 4096 bytes and accepted a longer sidecar whose first 4096 bytes matched. A tail naming another file is now refused (stricter; only hand-made sidecars affected). |
| F07 archive paths | **CONFIRMED** + N6 | Python `lstrip('./')` strips any run of `.`/`/`; Lua strips one `./`; neither checks any other member | privileged backup creation/corruption; not a shown LAN path | `TwinVerdicts.test_f07` RED (Python accepts `../etc/config/x`, `././…`, `etc/config/x`+`../../root/x`) | **N6:** no member was validated at all (traversal, absolute, links, devices, duplicates, protected paths). One policy for every member (§3). Real busybox extraction behaviour is checked only in the disposable VM. |

## 2. New findings (not in the report)

| ID | Severity | Finding | Fix |
|---|---|---|---|
| N1 | P2 | Start/return/fault/speed and the supervisor's new sessions are refused during a package operation (`maintenance_blocker`) but **not during a live restore**: the owner (write ACL) can start Auto in the DELAY/sysupgrade window. | `auto_control.maintenance_blocker()` also answers `PREINSTALL-RESTORE-ALREADY-RUNNING` for a live/unknown restore owner; Lua `control_request.maintenance` hands such requests to agent.py (FALLBACK) whenever the restore marker exists. |
| N2 | P3 | `02-install.sh` makes a new backup and prunes old copies before opkg, outside any lock, also during a restore. | The kit refuses to start while a restore marker exists (staging makes the restore itself independent of the originals). |
| N3 | P2 | see F05 (`auto-resume.json` after a partial restore). | remove after any outcome from APPLYING. |
| N4 | P2 | A backup containing `root/homensai-preinstall/…` would overwrite the copies, the journal and (new) the durable state during the restore. | protected path in F07. |
| N5 | P3 | see F06 (4096-byte truncation accepted). | refuse >4096. |
| N6 | P3 | see F07 (no member policy at all). | §3. |
| N7 | P3 | Lua `restore_info` reported `running` from the bare marker: with a liveness rule only Python can evaluate (flock), the twins would disagree. | Lua answers only when there is no restore marker and no fenced durable state; otherwise it gives no answer and the dispatcher's existing fallback runs agent.py (parity by construction). |

## 3. Shared archive member policy (Python and Lua)

For every member name (Python: tarfile member; Lua: `tar -tzf` line): refuse control characters and `\` (GNU tar escapes
control characters with `\` in listings); remove exactly one leading `./` and, for directories, one trailing `/`; the bare
root entries `.`/`./` are ignored; refuse absolute names, empty, `.` or `..` components; refuse protected prefixes
(`root/homensai-preinstall`, `var`, `tmp`, `proc`, `sys`, `dev`, `overlay`, `rom`, `usr/lib/homensai-vpn`,
`usr/libexec/rpcd/homensai-vpn`, `www/luci-static/resources/homensai-vpn`); refuse duplicates; at most 10000 members; at least
one non-directory member under `etc/config/`. Types: regular and directory allowed; symlinks allowed only when no other member
lies below a symlink member; hard links only to a policy-valid earlier name; devices/FIFOs refused. Lua cannot read link
types/targets portably: it checks types with `tar -tzvf` and **defers** (no answer → Python) for anything but plain files and
directories. Reasons: `member`, `protected`, `size`, `archive` (no config). Known residual: a name containing a newline can be
split into two lines by busybox `tar -t`; Lua may then show READY while Python apply refuses — display-only, fail-closed.

## 4. Revised design and decisions

* **Lock order:** control lock → owner flock (non-blocking) → staging → durable PREPARING → marker; the control lock is released
  before the owner's Stop (Stop takes it itself, no self-deadlock). The package guard takes the same control lock, writes its
  maintenance mark, then refuses a live/unknown restore owner. Mutual exclusion is decided under one lock in both orders.
* **Phases** (`restore-state.json`, schema 1): PREPARING → WAITING → VERIFYING → APPLYING → APPLIED → REBOOT_REQUESTED;
  terminal FAILED_NO_APPLY, FAILED_POSSIBLY_PARTIAL, APPLIED_REBOOT_FAILED. Classification is lazy (no boot-path change):
  REBOOT_REQUESTED with another boot id = completed; pre-APPLYING with another boot or without owner = no-apply.
* **Decision taken (documented, reversible):** a fenced partial state blocks a new restore until `reconcile:true`, but not Start
  and not package operations; the page shows the state. Physical rollback remains an owner action with a verified copy.
* Not changed (plan §14 respected): huge-integer DoS (rejected on runtimes), OpenVPN route policy, prune-by-substring (separate
  investigation), root tampering.

## 5. Plan corrections summary

1. F01 is one-sided; the opkg-lifetime concern is already covered by the persistent maintenance marker (plan overstated it).
2. F01 without F03 would create a new package-operation lockout — they are one change.
3. Lease/PID+starttime replaced by inherited flock (+legacy /proc scan); no time-based takeover anywhere.
4. Durable state must live outside the restored tree **and** be protected by the member policy (plan mentioned only the first).
5. Lua twin cannot evaluate flock liveness → deferral to Python instead of a transcribed rule.
6. Upgrade from -24: the old prerm cannot refuse; the new preinst/postinst do. VM test covers it.
7. Additional findings N1-N7 are in scope of this candidate.

Revised plan: [ALPHA12-25-PLAN-REVISED.md](ALPHA12-25-PLAN-REVISED.md). Gate G00 is marked DONE only after both files are
committed with their hashes in the register.
