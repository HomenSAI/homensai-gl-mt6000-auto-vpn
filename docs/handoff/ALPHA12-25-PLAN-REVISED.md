# alpha12-25 — revised implementation plan (after G00 review)

Supersedes the order/design parts of [ALPHA12-25-SECURITY-PLAN.ru.md](ALPHA12-25-SECURITY-PLAN.ru.md) where
[ALPHA12-25-PLAN-REVIEW.md](ALPHA12-25-PLAN-REVIEW.md) corrects them; invariants §3, matrix §12 and completion rules §15 of the
original plan stay in force. Work: worktree `C:/homensai/wt/a1225`, branch `fix/a12-25-restore`, base `4b40f046`.

## Steps

1. **G02 RED** (done): `router/tests/test_restore_recovery.py` fails 12/12 on the base in both images, by defect.
2. **One change for F01+F03+F05+F04+F02** in `restore_point.py` (design in PLAN-REVIEW §4):
   owner flock `restore-owner.lock` (inherited by child and sysupgrade), staging copy of the verified bytes, durable
   `restore-state.json` phases with fsync, lazy boot classification, fence + `reconcile:true`, reboot/sync rc handling,
   `auto-resume.json` removal from APPLYING on, optional `sha256` binding.
3. **lifecycle_guard.py** (dependency-free twin of the liveness probe): refuse `LIFECYCLE-RESTORE-IN-PROGRESS` under the
   control lock after the maintenance mark, for every action; orphan restore markers do not block.
4. **N1**: `auto_control.maintenance_blocker` + Lua `control_request.maintenance` (FALLBACK on a restore marker).
5. **F06/F07** in both twins: sidecar grammar, member policy; Lua defers on links/unknown types and on any restore marker or
   fenced state (N7). Shared cases extended (`restore_point_cases.json`, Lua test, Python test, new corpus file).
6. **N2**: `02-install.sh` refuses while a restore marker exists.
7. **API/UI/docs**: rpc-list (`sha256`, `reconcile`), `router/ui/restore.js` (fence text, reconcile apply, new reasons,
   sha256 binding), help/error rows RU/EN, `docs/ERROR_CODES.md`, module docstrings. New codes:
   `PREINSTALL-RESTORE-RECONCILE-REQUIRED`, `PREINSTALL-RESTORE-POSSIBLY-PARTIAL`, `PREINSTALL-RESTORE-REBOOT-FAILED`,
   `LIFECYCLE-RESTORE-IN-PROGRESS`.
8. **GREEN** focused suites ×3 in both canonical images (restore, lifecycle, maintenance, control_request, UI restore test).
9. **G12** independent adversarial review of the changed code (agent + NanoGPT second opinions as hints only), fixes back
   through RED→GREEN.
10. **G13** `python scripts/bump-version.py --package-revision` → 2.1.0-alpha12-25, `--check`, commit; exact-commit
    `scripts/offline-ci.ps1` in python311:local and python39:night (LAN runner first if reachable), matching IPK SHA256.
11. **G14** disposable OpenWrt container: -24→-25 upgrade, restore normal/damaged/conflict/fault phases, boot with partial
    state, remove/reinstall; source bundle + SHA + restore check; handoff RU/EN.
12. G15/G16 (install/sign/publish): NOT_REQUESTED unless a current owner authorization exists; the MT3000 is occupied by the
    science run until 18:00 today and must not be touched.
