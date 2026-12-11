# `misc/ci/` — workflow & pipeline scripts

The scripts GitHub Actions runs to validate submissions, keep best-known values
current, and build the public site. They depend only on the Python standard
library and share the [`site_builder/`](site_builder/) package. Each is exposed
as a `qoblib-*` console script (see [`../pyproject.toml`](../pyproject.toml)) and
is also directly executable.

| Script / command | Used by workflow | Purpose |
| --- | --- | --- |
| `validate_pr.py` — `qoblib-validate-pr` | `validate-submission.yml` | Validates the submission folders a PR changes and renders the PR comment; calls the two scripts below. |
| `check_submission.py` — `qoblib-check-submission` | `validate-submission.yml` | Authoritative submission validator (structure, CSV format, policy rules, solution checks). |
| `check_bkv_updates.py` — `qoblib-check-bkv` | `validate-submission.yml` | Informational best-known-value diff for a PR (warn-only). |
| `update_bkv.py` — `qoblib-update-bkv` | `update-bkv.yml` | Recomputes best-known values, copies improving solutions, regenerates the `solutions/README.md` tables. |
| `build_site.py` — `qoblib-build-site` | `pages.yml` | Builds the static GitHub Pages site (JSON data + static frontend copy). |
| `generate_readmes.py` — `qoblib-generate-readmes` | — (submitters, before a PR) | Writes every instance `README.md` from its summary CSV. |
| `CHECKER_CONTRACT.md` | — | The exit-code contract shared by the per-problem Rust checkers and `check_submission.py`. |

Run any of them via uv from the repository root:

```bash
uv run --project misc qoblib-check-submission <problem>/submissions/<name>
uv run --project misc qoblib-update-bkv --check
uv run --project misc qoblib-build-site --out _site
```

## Testing the workflows locally

The workflows are thin wrappers around the commands above, so you can reproduce
them without Docker using [`local-ci.sh`](local-ci.sh):

```bash
misc/ci/local-ci.sh            # everything (default)
misc/ci/local-ci.sh tests      # unit tests                    (tests.yml)
misc/ci/local-ci.sh pages      # unit tests + build_site       (pages.yml)
misc/ci/local-ci.sh bkv        # update_bkv --check, no writes  (update-bkv.yml)
misc/ci/local-ci.sh validate   # validate_pr, in-place mode     (validate-submission.yml)
```

- `bkv` is non-destructive (`--check` writes nothing, exits non-zero if a table
  is stale).
- `validate` diffs against `origin/main` by default; override with `BASE=…
  HEAD=…`. It uses `--no-check` (fast structural pass); set `CHECK_ARGS=""` for
  the full run, which needs `cargo` + each problem's `check/` project.

For full container-level fidelity, install Docker + [`act`](https://github.com/nektos/act)
and run e.g. `act pull_request -W .github/workflows/pages.yml`.

## `validate_pr.py`: validating a pull request

`validate-submission.yml` runs `qoblib-validate-pr`, which finds the submission
folders changed between `--base` and `--head`, checks each with
`check_submission.py`, adds the best-known-value check and renders the sticky
comment (digest table of the findings first, full checker output folded below).

**Which code is trusted.** With `--overlay` the working tree is the base branch
and only the changed submission folders are copied in from the pull request. The
checker, the Rust solution checkers and the instances come from the base branch;
files the PR changes elsewhere are listed in the comment and otherwise ignored.
Symbolic links and unusual folder names are rejected. CI always uses the
overlay, for every pull request including maintainers' own, so a change to the
checker has to be merged before submissions that rely on it. Without
`--overlay` the tree is used as it is; that is only for checking your own
branch locally (`local-ci.sh validate`).

| Trigger | Mode | Result goes to |
| --- | --- | --- |
| `pull_request` | overlay on the base branch | sticky comment via `validate-submission-comment.yml` |
| `workflow_dispatch` (maintainer) | overlay on the selected branch | sticky comment and the commit status "Validate Submission (maintainer run)" |

**Validating by hand.** In the Actions tab choose *Validate Submission* → *Run
workflow* and enter PR numbers (`101 103 44`) or `all`. Or from a terminal:

```bash
gh workflow run validate-submission.yml -f prs="101 103 44"
gh workflow run validate-submission.yml -f prs=all     # e.g. after a checker change
```

Use this instead of approving a fork's workflow run, when a run expired while
waiting for approval, or to re-validate open PRs against the current checker. The
manual run does not execute any code from the pull request.

Locally, in a scratch checkout of `main` (the overlay modifies the working tree):

```bash
git fetch origin pull/101/head
uv run --project misc qoblib-validate-pr --base HEAD --head FETCH_HEAD --overlay
```

## `check_submission.py`

Validates that a submission matches the QOBLIB contribution guidelines.

```bash
# Validate one submission root:
uv run --project misc qoblib-check-submission <path_to_submission>

# Validate every submission at once (point --all at the repo root, a problem
# dir, or a submissions/ dir):
uv run --project misc qoblib-check-submission --all .
uv run --project misc qoblib-check-submission --all 03-birkhoff

# Full option list:
uv run --project misc qoblib-check-submission -h
```

`--all` discovers every submission under `<root>/*/submissions/*`, validates each,
and prints a grand-total summary; it exits non-zero if any submission fails.
Combine with `--quiet` (failing instances only) and `--no-check` (skip the
per-problem solution checker for a fast structural pass).

**Solution-checker policy.** The per-problem checkers report a fact about each
solution file via a fixed exit-code contract, and this script turns that into a
pass/fail decision using what the submission declares in its `*_summary.csv`:

- A **malformed / unparseable** solution file always fails.
- **Infeasibility** fails only when the submission claims feasibility
  (`# Feasible Runs > 0` or blank); declare `# Feasible Runs = 0` to report a valid
  but infeasible run without failing.
- **Non-optimality** fails only when the submission asserts a proven optimum
  (`Optimality Bound == Best Objective Value`); a heuristic with
  `Optimality Bound = N/A` is accepted.

See [`CHECKER_CONTRACT.md`](CHECKER_CONTRACT.md) for the exit codes (`0`, `20`,
`21`, `10`, `2`) and the full decision table.

**Submission policy rules.** Besides the file format and the solution check, the
checker enforces the mechanical points of [`CONTRIBUTING.md`](../../CONTRIBUTING.md)
and [`AI_POLICY.md`](../../AI_POLICY.md). Every finding carries its rule id
(`ERROR: [min-runs] Row 1: ...`). An *error* fails the submission, a *warning* is
left for the reviewer to decide. The rules live in `POLICY_RULES` in
[`check_submission.py`](check_submission.py):

| Rule | Level | Requirement |
| --- | --- | --- |
| `ai-disclosure` | error | The README.md at the submission root has an 'AI disclosure' section that declares one of none / assisted / generated (AI_POLICY.md). |
| `instance-readme` | error | Every instance directory has a README.md generated from its summary CSV (qoblib-generate-readmes). |
| `readme-stale` | error | The instance README.md is exactly what qoblib-generate-readmes writes for the summary CSV: change the CSV, then regenerate; do not edit the README. |
| `required-field` | error | Submitter, Affiliation, Date, Algorithm Type, Paradigm, # Runs, Hardware Specifications and Total Runtime are filled in. |
| `reference` | warning | Reference links to a paper, a code repository or detailed documentation. |
| `min-runs` | error | A stochastic algorithm reports at least 5 runs. |
| `run-counts` | error | # Feasible Runs <= # Runs and # Successful Runs <= # Feasible Runs. |
| `tts-missing` | warning | Time to Solution is reported. |
| `tts-exceeds-total` | error | Time to Solution does not exceed Total Runtime (both are averages over all runs). |
| `date-future` | error | Date is not in the future (it decides who is credited with a best-known value). |
| `bound-claim` | warning | An Optimality Bound is not verified automatically: the reviewer checks the solver log or other evidence for it. |

Every rule applies to every submission. The only exception: the submission
folders listed in [`ai_policy_exempt.txt`](ai_policy_exempt.txt) were merged
before the AI policy (2026-10-13) and need no AI disclosure. That list is fixed.

## `generate_readmes.py`: instance READMEs

The `README.md` of an instance directory (`<instance>/` holding
`<instance>_summary.csv`) is generated from that CSV and overwritten completely.
Submitters run the generator before opening a pull request, so the README is in
the PR for review. The checker fails a submission whose instance README is missing
or differs from the generated text (`instance-readme`, `readme-stale`), so what a
reviewer reads always matches the CSV. Free text belongs in the README.md at the
submission root, which is never touched.

```bash
uv run --project misc qoblib-generate-readmes <submission_root>   # one submission
uv run --project misc qoblib-generate-readmes                     # all submissions
uv run --project misc qoblib-generate-readmes --check             # exit 1 if any is out of date
```

## `update_bkv.py` — best-known values

Replays every submission in release-date order, combines it with the curated
reference solutions, and writes one best-known value per instance:

- copies an improving submission solution into `NN-problem/solutions/` (one file
  per instance),
- writes `solutions/records.csv`, the machine-readable records table, and
- renders the attributed table inside each `solutions/README.md` between the
  `<!-- BKV:START … -->` / `<!-- BKV:END -->` markers from the same records.

The records table has one row per instance:

| Column | Meaning |
| :----- | :------ |
| `instance` | instance name |
| `value` | best-known objective (empty for pure-feasibility problems) |
| `status` | `optimal`, `best_known`, `solved` or `open` |
| `source`, `date` | the first submission (by Date) that reached `value` with a solution file, or `reference` |
| `faster` | later submissions that reached `value` with a reported Time to Solution below every earlier one, oldest first, `;`-separated |
| `proved_by` | the first submission whose Optimality Bound equals `value`, or `reference` for a curated optimum that predates the submissions; later proofs are not credited |
| `proof` | `solution` if the prover also reached `value` with a solution file, `bound` if it only reported the bound |
| `bound`, `bound_source` | the tightest reported Optimality Bound and the first submission that reported it (`value` and the prover once proven) |

A proof by a bound makes the status `optimal`. Bounds are claims and cannot be
checked; a bound beyond the best-known value contradicts a found solution, so the
updater prints a warning and ignores it. Times are compared as reported, without
normalising hardware.

`records.csv` is what other code reads for the current best-known values
(`site_builder/records.py`), including the updater itself on its next run and
`check_bkv_updates.py`. Nothing parses the README table or the solution files to
find out who holds a record. Running the updater twice in a row changes nothing.

Every problem class is handled; the format-aware objective readers live in
[`site_builder/solutions.py`](site_builder/solutions.py). Preview locally with
`--check` (exits non-zero if anything is stale, writes nothing).

## `check_bkv_updates.py`

Given a PR's base/head SHAs, reports any instance where a changed submission
beats the current reference best-known value. Run with `--warn-only` in CI so it
never blocks the PR — the reference files and tables are regenerated on merge by
`update-bkv.yml`.

## The submission-validation PR comment

`validate-submission.yml` posts a sticky PR comment. Its wording lives in an
editable template, [`comment_template.md`](comment_template.md), filled by
[`render_comment.py`](render_comment.py):

| Placeholder | Filled with |
| --- | --- |
| `{{VERDICT}}` | `### ✅ All checks passed`, or `### ❌ Validation failed` + the list of failing roots |
| `{{RESULTS}}` | the per-root checker sections and the best-known-value block (or the "nothing to validate" note) |
| `{{DOC_URL}}` | link to `CHECKER_CONTRACT.md` at the commit whose checker ran |

Edit `comment_template.md` for the static wording (title, layout, policy footer).
The per-root section wording and the two verdict phrases are assembled in
[`validate_pr.py`](validate_pr.py) (`render_results`, `render_verdict`). `render_comment.py` replaces
`{{KEY}}` tokens; a value of `@path` is read from a file (used for the multi-line
blocks). Test a render locally:

```bash
uv run --project misc python misc/ci/render_comment.py misc/ci/comment_template.md \
  "VERDICT=### ✅ All checks passed" "RESULTS=_demo_" "DOC_URL=https://example/CHECKER_CONTRACT.md"
```

> The `<!-- qoblib-validation -->` marker on the first line is how the companion
> `validate-submission-comment.yml` (and the `report` job of a manual run) finds
> and **updates** the existing comment instead of posting duplicates — keep it
> identical in the template and both workflows.

## Website data builder

The public site is a static frontend (committed under [`../../website/`](../../website))
driven entirely by JSON generated from the repository. The Python side produces
**only data — never HTML.**

```bash
uv run --project misc qoblib-build-site --out _site                     # full site
uv run --project misc qoblib-build-site --out _site --repo-url <url> --ref <sha>  # PR preview links
uv run --project misc qoblib-build-site --out _site --no-static         # data only
```

### `site_builder/`

The data builder, split into focused modules:

| Module | Responsibility |
| --- | --- |
| `config.py` | Build context (repo/ref URL helpers), problem metadata, table columns |
| `text.py` | Date / name / number parsing and README section extraction |
| `classify.py` | Quantum-hardware / quantum-sim / classical submission classification |
| `solutions.py` | Reference-solution / best-known-value readers (format-aware per problem) |
| `submissions.py` | Canonical `*_summary.csv` submission reader |
| `models.py` | Downloadable model-artifact scanning |
| `metrics.py` | Per-instance metric columns |
| `instances.py` | Instance discovery (flat, bundle, recursive, Birkhoff) |
| `problem.py` | Per-problem payload assembly + best-value resolution |
| `build.py` | Orchestration and JSON output / static-copy |

**Output layout** (consumed by the frontend's `fetch` calls):

```
<out>/data/index.json
<out>/data/leaderboard.json
<out>/data/problems/<id>/{meta,instances,solutions,submissions,submission_groups,instance_submissions}.json
```
