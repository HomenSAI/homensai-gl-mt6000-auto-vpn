# Gitea CI progress (a12, 2026-11-08)

- [x] Findings read (commit 1cd979d2); Gitea 28.0.0, Actions work, no runner existed.
- [x] Workflow, ci-job.py, runner image/config, runner.sh, tests (tools/tests/test_gitea_ci.py, 9 cases, green), EN/RU docs.
- [x] Runner image built, internal network homensai-ci-net, repo-scoped runner registered and started locally.
- [x] End-to-end on the local Gitea (probe branch integ/a12-gitea-ci-probe-20261108, deleted afterwards): the push triggered the
  job, the runner fetched the exact commit archive, ran qa/run_offline_ci.py --runtime-only and reported FAILURE to Gitea.
  Lessons: act host mode does not export the job token (workflow passes `${{ github.token }}`); the archive is ~220 MB so it is
  streamed to /data/work, not held in RAM; a full run takes ~15 min on a busy host.
- [x] The failure is NOT caused by the runner: the same 21 failures (test_install_all, test_pc_prerequisites, test_integrity_faults
  package size 2098615 > 2097152, test_native_control ACL, test_sys.lua) reproduce in the canonical scripts/offline-ci.ps1-style
  container (user 65534, same image) on the same commit 4db59386. Needs the integrator of integ/a12.
- [ ] PASS path on Gitea not demonstrated (needs a green commit). Receipt checks are unit-tested only.
- [ ] Owner: check Actions switch, add branch protection with required check (needs admin login) - see docs/GITEA-CI.en.md.
- Runner container stopped after the probe to spare CPU: `scripts/gitea-ci/runner.sh start` is not enough (container exists) -> `docker start homensai-gitea-ci-runner`.
