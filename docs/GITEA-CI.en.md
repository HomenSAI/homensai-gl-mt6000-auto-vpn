<!-- doc-role: current-technical -->
# Gitea server CI (restricted, offline)

Pushes and pull requests to `main` and `integ/**` on the local Gitea run the same offline checks as
`scripts/offline-ci.ps1`, Python 3.9.15 + Lua matrix (`qa/run_offline_ci.py --runtime-only`), and produce a
status check named `CI / offline-ci (push)` / `CI / offline-ci (pull_request)`.
The Python 3.11 matrix (Node/UI regeneration, TLC) stays in the local launcher: it needs a 1.85 GB image.

## Pieces

| File | Role |
| --- | --- |
| `.gitea/workflows/ci.yml` | One job `offline-ci`, label `offline-py39`, `contents: read`, 30 min, one step: `python3 /opt/ci/ci-job.py`. No `uses:`, no secrets. |
| `scripts/gitea-ci/ci-job.py` | Trusted entry baked into the runner image: fetches the exact commit archive over the Gitea API with the job token, refuses symlinks/escapes, writes the manifest, runs `qa/run_offline_ci.py --runtime-only` without the token, checks the receipt (one `CI-RECEIPT`, PASS, same SHA). |
| `scripts/gitea-ci/Dockerfile.runner`, `config.yaml` | `act_runner` 0.2.13 on top of the pinned `homensai-vpn-python39:local`; user 10001; host mode (no job containers). |
| `scripts/gitea-ci/runner.sh` | `build`, `network`, `register`, `start`, `stop`, `status`, `remove`, `teardown`. |
| `tools/tests/test_gitea_ci.py` | Workflow shape, equality with the Windows launcher arguments, runner confinement, archive/receipt handling. |

Gitea 28.0.0 (checked via `/api/v1/version`) supports `.gitea/workflows` and `act_runner`.

## Isolation (why no privileged mode)

* Host-mode label `offline-py39:host`: the job runs inside the runner container itself, so no Docker socket and no
  `--privileged`/Docker-in-Docker is needed. The container is read-only, `--cap-drop=ALL`, `no-new-privileges`,
  UID 10001, 1 GiB RAM, 2 CPUs, 256 PIDs, 512 MiB tmpfs.
* Network `homensai-ci-net` is `--internal` (no Internet, no host, no LAN, no router route); only `local-gitea` is attached.
* No secrets: the runner holds only its own registration file in a volume; the job token is repository-scoped
  and is not passed to the tests; the workflow cannot publish, tag, release, or reach GitHub.
* Residual risk (honest): a pull request can edit the workflow, and the job runs inside the runner container, so a hostile PR could
  fake a green check. Mitigation: branch protection **file patterns** `.gitea/**;scripts/gitea-ci/**;qa/run_offline_ci.py`
  need approval from the owner, plus manual approval of workflow runs from untrusted authors. Only the owner pushes today.
  Releases still require the local `scripts/offline-ci.ps1` receipt; server CI is an additional gate, not a replacement.

## Start / stop

    scripts/gitea-ci/runner.sh build      # local images only (python39 + act_runner pulled once)
    scripts/gitea-ci/runner.sh network    # internal network, attaches local-gitea
    scripts/gitea-ci/runner.sh register   # token from `gitea actions generate-runner-token`, scope = this repo
    scripts/gitea-ci/runner.sh start
    scripts/gitea-ci/runner.sh status
    scripts/gitea-ci/runner.sh teardown   # removes runner, volume, network (fully reversible)

## Owner steps in the Gitea web UI (need your admin login; not done by an agent)

1. Repository Settings > Advanced: confirm "Actions" is enabled. The runner appears under Settings > Actions > Runners as idle.
2. Settings > Branches > rule for `main` and `integ/*`: enable "Status check", add the pattern `CI / offline-ci (pull_request)`
   (first run once so the exact name is visible), require pull requests, forbid force-push, add protected file patterns
   `.gitea/**;scripts/gitea-ci/**;qa/run_offline_ci.py`.
3. Check: a deliberately failing test on a PR blocks merge; a newer commit invalidates the old green.

Not covered: matching-SDK build, device, LAN, IPv6, soak. The Python 3.11 matrix and TLC are local.

## Verified on 2026-11-08

A push to an `integ/**` probe branch triggered the job; the runner ran the matrix and reported failure (21 failing
tests that reproduce identically in the canonical offline container, so the runner is a faithful twin). A passing run
was not demonstrated. A full run takes about 15 minutes on a busy host; the runner is limited to one job at a time.
If the runner container was stopped: `docker start homensai-gitea-ci-runner`.
