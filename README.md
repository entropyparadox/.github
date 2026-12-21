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
rule allows (m2 `docs/agents/context-maintenance.md`). Comments that only moved, or kept their text on an edited
line, are not new. Markdown, JSON, lock files, generated and vendored files are skipped. PRs whose head is an
integration branch (`main`, `dev`, `develop`, `release-*`, ...) are skipped: their changes were checked in the
feature PRs.

Allowed, decided mechanically:

1. License or legal header: a comment in the first lines of the file that names a copyright or license.
2. Behaviour forced by an outside dependency, platform or vendor: only with a link to the vendor doc or issue.
3. Lint and format markers (`eslint-disable…`, `oxlint-disable…`, `prettier-ignore`, `@ts-expect-error`, `noqa`,
   `# shellcheck disable=`, `/// <reference …>`, `@vitest-environment`, tool directives such as `-- migrate:up`),
   and the `// SAFETY:` line the anti-slop type-assertion rule asks for.
4. Public API doc: a doc comment directly above an exported or `pub` declaration. In JS and TS it must also carry
   the TSDoc release tag `@public`.
5. Issue or RFC links. Slack, Notion, pull request and commit links do not count.

A comment with a task number (`Task 712`, `TASK-060`), a date, a Slack ts or a person's name fails, even in the
allowed kinds. A version label after a pinned action (`uses: owner/repo@<40-hex sha> # v4.2.2`) passes.

Use it in a workflow:

```yaml
name: no-new-comments
on:
  pull_request:
permissions:
  contents: read
jobs:
  pick:
    uses: entropyparadox/.github/.github/workflows/ep-pick.yml@<commit sha>
  no-new-comments:
    needs: pick
    runs-on: ${{ fromJSON(needs.pick.outputs.map)['no-new-comments'] || fromJSON(needs.pick.outputs.runs-on) }}
    timeout-minutes: 10
    steps:
      - uses: entropyparadox/.github/no-new-comments@<commit sha>
```

Run it locally: `python3 no-new-comments/no_new_comments.py git origin/dev HEAD`, or `diff <file>` for a saved
unified diff. `hook` reads a Claude Code PreToolUse payload (Edit, Write, MultiEdit) and exits 2 when the edit adds
a comment. Tests: `python3 -m unittest discover -s no-new-comments -p 'test_*.py'`.
