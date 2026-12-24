# entropyparadox/.github

Organization-wide reusable GitHub Actions workflows. No secrets live here.

## ep-pick: run on the company build pool, fall back to GitHub-hosted

`.github/workflows/ep-pick.yml` answers, per job, where it should run:

- `"ep-c<cpu>-m<GiB>"` (for example `ep-c2-m4` = 2 CPU / 4 GiB, `ep-c0p5-m8` = 0.5 CPU / 8 GiB): a runner of the
  EP build pool (k3s + Actions Runner Controller on company machines) sized from the job's measured history.
  CPU steps 0.5, 1, 2, 3, 4, 6, 8; memory steps 0.5, 1, 2, 3, 4, 6, 8, 12, 16, 24, 32 GiB.
- `"ep-aws-l"`: the pool has no room for that size after the room wait (one AWS Seoul spot server per job,
  4 vCPU / 16 GiB, `entropyparadox/ep-aws-runner`). Also every job while the repo variable `EP_POOL_OFF` is
  `1` (kill-switch: the m2 watchdog found the pool host down); then the picker itself runs on `ubuntu-latest`.
  `ep-aws-l` needs the ep-aws-runner `workflow_job` webhook on the calling repo.
- `"ubuntu-latest"`: the pool status file is missing, stale or malformed.

Use it in a workflow (one line per job; index with the job's display name: its `name:`, or the job id):

```yaml
jobs:
  pick:
    uses: entropyparadox/.github/.github/workflows/ep-pick.yml@<commit sha>
    # Optional: a fixed size for some jobs, wins over measured history (snapped up to the steps above).
    # with:
    #   sizes: '{"build": "cpu=4/ram=16"}'
  build:
    needs: pick
    runs-on: ${{ fromJSON(needs.pick.outputs.map)['build'] || fromJSON(needs.pick.outputs.runs-on) }}
    steps: ...
```

Callers pinned to `6c703f18` (v2) keep working: they get the older labels `ep-linux-x64-s`, `ep-linux-x64`,
`ep-linux-x64-l`. Move to the newest commit of branch `ep-pick-v1` to get the finer sizes.

Pool runners are plain Ubuntu 24.04 containers (official `actions-runner` image): git, python3, jq,
curl, unzip and the docker CLI are present; Node, build tools and a Docker daemon are not, and
`sudo` does not work. Use setup actions (`actions/setup-node`, ...) for toolchains. Jobs that need
`sudo apt-get`, a Docker daemon, `services:` containers, macOS or production deploy credentials
should keep `runs-on: ubuntu-latest`.

Operations notes (pool host, status publisher, watchdog) are kept with the pool infrastructure (Task 60).

## no-new-comments: block pull requests that add code comments

`no-new-comments/` is a composite action. It reads the pull request's merge commit (`HEAD^1..HEAD`), keeps only
the added lines of code files, and fails when one of them is a comment outside the five kinds the context-maintenance
rule allows (m2 `docs/agents/context-maintenance.md`). A comment that only moved, or kept its exact text on an edited
line, is not new; a reworded or shortened comment is new. Markdown, JSON, lock files and vendored files are skipped,
and so is a file whose first lines already carried an `@generated` or `DO NOT EDIT` comment before this PR (a marker
the PR adds does not count). YAML block scalars are scanned as code unless their key is prose (`value`,
`description`, `body`, ...). Same-repository PRs whose head is `main`, `master`, `dev`, `develop`, `upstream-base`,
`release-*` or `release/*` are skipped: their changes were checked in the feature PRs.

Allowed, decided mechanically:

1. License header: a comment starting in the first three lines of the file with an SPDX id, `Copyright <year>`,
   `© <year>`, "All rights reserved" or `@license <id>`.
2. Behaviour forced by an outside dependency, platform or vendor: at most four lines, with a vendor doc or issue link
   on a line this PR adds. Slack, Notion, pull request, commit, localhost and example.com links do not count.
3. Lint, format and tool markers in their exact syntax (`eslint-disable-next-line <rules> -- <why>`,
   `oxlint-disable…`, `biome-ignore <rule>: <why>`, `prettier-ignore`, `@ts-expect-error`, `noqa: E501`,
   `type: ignore[...]`, `shellcheck disable=SC2086`, `/// <reference …/>`, `@vitest-environment node`,
   `-- migrate:up`, `--> statement-breakpoint`, `# syntax=…`, Go `//go:generate`, `//nolint` without a space, ...).
   Free text after a marker fails, except the reason after `--` or `:` where the tool defines one. `// SAFETY: <invariant>` passes only right above a non-const
   `as` assertion (JS, TS) or an `unsafe` block (Rust) in the statement right below it.
4. Public API doc: a doc comment or docstring directly above an exported or `pub` declaration that carries `@public`.
5. Issue links, under the same link rule as 2.

A comment with a task number (`Task 712`, `TASK-060`), a date, a KST time, a Slack ts or a person's name fails, even
in the allowed kinds. A version label after a pinned action (`uses: owner/repo@<40-hex sha> # v4.2.2`) passes.

Use it in a workflow (a light job: it runs on the always-on picker runners, or `ep-aws-s` while the pool is off):

```yaml
name: no-new-comments
on:
  pull_request:
permissions:
  contents: read
jobs:
  no-new-comments:
    runs-on: ${{ vars.EP_POOL_OFF == '1' && 'ep-aws-s' || 'ep-pick' }}
    timeout-minutes: 10
    steps:
      - uses: entropyparadox/.github/no-new-comments@<commit sha>
```

Run it locally: `python3 no-new-comments/no_new_comments.py git origin/dev HEAD`, or `diff <file>` for a saved
unified diff. `hook` reads a Claude Code PreToolUse payload (Edit, Write, MultiEdit) and exits 2 when the edit adds
a comment. Before it blocks, it reads the same file at `HEAD` and at the origin default branch and lets a comment pass
when its exact text is there and the edit does not add more copies than that version has. Tests:
`python3 -m unittest discover -s no-new-comments -p 'test_*.py'`.
