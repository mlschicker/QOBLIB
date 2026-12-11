#!/usr/bin/env python3
# This file is part of QOBLIB - Quantum Optimization Benchmarking Library
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
"""
validate_pr.py: validate the submissions that a pull request changes.

This is what ``.github/workflows/validate-submission.yml`` runs. It finds the
submission folders (``NN-problem/submissions/<name>``) changed between ``--base``
and ``--head``, runs ``check_submission.py`` on each of them, adds the
informational best-known-value check, and renders the sticky PR comment.

Two modes:

* **in place** (default): the working tree already *is* the pull request (for
  example the merge commit that ``actions/checkout`` provides, or your local
  branch). Everything in the tree is used as it is, including the checker.

* ``--overlay``: the working tree is the trusted base branch. Only the changed
  submission folders are copied in from ``--head``; nothing else from the pull
  request is used. The checker, the per-problem solution checkers and the
  instances therefore all come from the base branch, so a pull request cannot
  validate itself with a modified checker, and a pull request can be re-validated
  against the current checker at any time. Files that the pull request changes
  outside its submission folders are listed in the comment for manual review.
  The working tree is modified (and left modified) in this mode: use a scratch
  checkout.

A submission folder that already exists at the merge base was merged earlier and
is checked with ``--legacy`` (policy rules as warnings); new folders are checked
strictly.

Usage:
  qoblib-validate-pr --base BASE --head HEAD [--overlay] [--pr N] [--out DIR]
                     [--doc-url URL] [--no-check]

Exit codes: 0 = everything passed (or nothing to validate); 1 = at least one
submission folder failed; 2 = usage or git error.
"""

from __future__ import annotations

import argparse
import collections
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import traceback
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_bkv_updates  # noqa: E402
import check_submission as cs  # noqa: E402
from render_comment import render  # noqa: E402

TEMPLATE = Path(__file__).resolve().parent / "comment_template.md"

ROOT_RE = re.compile(r"^(\d{2}-[^/]+/submissions/[^/]+)/")
# Folder names end up in shell-free git calls and in the Markdown comment; anything
# beyond word characters, dots and dashes is rejected instead of escaped.
SAFE_ROOT_RE = re.compile(r"^\d{2}-[A-Za-z0-9_-]+/submissions/[\w.-]+$")

# The comment must stay below GitHub's size limit for an issue comment. The full
# output is always in the workflow log and the job summary.
COMMENT_BUDGET = 100_000
MAX_LISTED_PATHS = 25

LINK_MODES = {"120000": "symbolic link", "160000": "git submodule"}


class GitError(RuntimeError):
    pass


def git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    env = dict(os.environ, GIT_LITERAL_PATHSPECS="1")
    proc = subprocess.run(["git", *args], cwd=repo, env=env, capture_output=True, text=True)
    if check and proc.returncode != 0:
        raise GitError(f"git {' '.join(args)} failed (rc={proc.returncode}): {proc.stderr.strip()}")
    return proc


def rev_parse(repo: Path, rev: str) -> str:
    return git(repo, "rev-parse", "--verify", f"{rev}^{{commit}}").stdout.strip()


def changed_paths(repo: Path, base: str, head: str) -> list[str]:
    """Paths that differ between ``base`` and ``head`` (renames as delete + add)."""
    out = git(repo, "diff", "--name-only", "-z", "--no-renames", base, head).stdout
    return [p for p in out.split("\0") if p]


def split_roots(paths: list[str]) -> tuple[dict[str, int], list[str]]:
    """Group changed paths into submission roots; return (root -> #files, other paths)."""
    roots: dict[str, int] = {}
    outside: list[str] = []
    for path in paths:
        m = ROOT_RE.match(path)
        if m:
            roots[m.group(1)] = roots.get(m.group(1), 0) + 1
        else:
            outside.append(path)
    return dict(sorted(roots.items())), sorted(outside)


def exists_at(repo: Path, rev: str, path: str) -> bool:
    return git(repo, "cat-file", "-e", f"{rev}:{path}", check=False).returncode == 0


def links_in_tree(repo: Path, rev: str, root: str) -> list[str]:
    """Symbolic links and submodules below ``root`` at ``rev`` (never legitimate here).

    A link could point the checker at files outside the submission folder, so such
    a folder is rejected without being checked out.
    """
    out = git(repo, "ls-tree", "-r", "-z", rev, "--", root).stdout
    found = []
    for entry in out.split("\0"):
        if not entry:
            continue
        meta, _, path = entry.partition("\t")
        mode = meta.split(" ", 1)[0]
        if mode in LINK_MODES:
            found.append(f"{path} ({LINK_MODES[mode]})")
    return found


def overlay_root(repo: Path, head: str, root: str) -> None:
    """Make ``root`` in the working tree identical to ``root`` at ``head``."""
    git(repo, "rm", "-r", "-q", "-f", "--ignore-unmatch", "--", root)
    leftover = repo / root
    if leftover.exists():
        shutil.rmtree(leftover)
    if exists_at(repo, head, root):
        git(repo, "checkout", head, "--", root)


def md_name(text: str) -> str:
    """A path shown in the comment: control characters and backticks neutralised."""
    return re.sub(r"[`\x00-\x1f\x7f]", "?", text)


def fenced(text: str) -> str:
    """Text for a ``` block; checker output quotes submission data, which must not
    be able to close the block."""
    return text.replace("```", "'''")


@dataclass
class RootResult:
    root: str
    ok: bool
    legacy: bool = False
    instances: int = 0
    passed: int = 0
    # (level, rule id) -> number of reports (instances, or the root) with that finding
    digest: dict[tuple[str, str], int] = field(default_factory=dict)
    other_errors: int = 0
    output: str = ""
    quiet_output: str = ""
    note: str = ""

    @property
    def warnings(self) -> int:
        return sum(n for (level, _), n in self.digest.items() if level == "warning")


def _printed(fn, *args, **kwargs) -> str:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        fn(*args, **kwargs)
    return buf.getvalue()


def check_root(repo: Path, root: str, legacy: bool, no_check: bool) -> RootResult:
    """Run check_submission on one submission folder of the working tree."""
    args = argparse.Namespace(
        instance_pattern=None, verbose=False, strict_problem_match=False,
        generate_readme=False, no_check=no_check, legacy=legacy, quiet=False,
    )
    path = (repo / root).resolve()
    try:
        reports = cs.validate_one_submission(path, args)
        root_report = cs.check_root_policy(path, legacy)
    except Exception:  # a crash of the checker must not look like a pass
        return RootResult(root, ok=False, legacy=legacy,
                          output="The checker crashed:\n" + traceback.format_exc())
    if not reports:
        return RootResult(
            root, ok=False, legacy=legacy,
            output="No instance directories found (an instance directory holds a "
                   "<instance>_summary.csv).\n",
        )

    digest: collections.Counter = collections.Counter()
    other_errors = 0
    for report in [root_report, *reports]:
        for hit in set(report.rule_hits):
            digest[hit] += 1
        if any(m.startswith("ERROR: ") and not m.startswith("ERROR: [") for m in report.messages):
            other_errors += 1

    return RootResult(
        root,
        ok=root_report.ok and all(r.ok for r in reports),
        legacy=legacy,
        instances=len(reports),
        passed=sum(1 for r in reports if r.ok),
        digest=dict(digest),
        other_errors=other_errors,
        output=_printed(cs.print_report, reports, root_report=root_report),
        quiet_output=_printed(cs.print_report, reports, quiet=True, root_report=root_report),
    )


def bkv_check(repo: Path, base: str, head: str) -> str:
    """Informational best-known-value comparison; never fails the validation."""
    buf = io.StringIO()
    cwd = os.getcwd()
    try:
        os.chdir(repo)
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            check_bkv_updates.main(["--warn-only", "--base", base, "--head", head])
    except SystemExit:
        pass
    except Exception:
        buf.write("The best-known-value check crashed:\n" + traceback.format_exc())
    finally:
        os.chdir(cwd)
    return buf.getvalue()


def _digest_table(result: RootResult) -> list[str]:
    if not result.digest and not result.other_errors:
        return []
    lines = ["| Finding | Level | Affected | Requirement |", "| :--- | :--- | ---: | :--- |"]
    if result.other_errors:
        lines.append(f"| format or solution check | error | {result.other_errors} | "
                     "See the checker output below. |")
    order = {"error": 0, "warning": 1}
    for (level, rule), count in sorted(result.digest.items(), key=lambda kv: (order[kv[0][0]], kv[0][1])):
        requirement = cs.POLICY_RULES[rule][1]
        if level == "warning" and cs.POLICY_RULES[rule][0] == "error":
            requirement += " _(not enforced: merged before this rule)_"
        lines.append(f"| `{rule}` | {level} | {count} | {requirement} |")
    return lines + [""]


def _root_block(result: RootResult, output: str) -> str:
    icon, status = ("✅", "OK") if result.ok else ("❌", "FAILED")
    lines = [f"### {icon} `{md_name(result.root)}` — {status}", ""]
    if result.note:
        lines += [result.note, ""]
    if result.instances:
        summary = f"**{result.passed}/{result.instances}** instances passed."
        if result.legacy:
            summary += (" This folder already exists on the base branch, so the submission "
                        "policy rules are reported as warnings.")
        lines += [summary, ""]
    lines += _digest_table(result)
    if output:
        lines += ["<details><summary>Checker output</summary>", "", "```",
                  fenced(output).rstrip("\n"), "```", "", "</details>", ""]
    return "\n".join(lines)


def _path_list(paths: list[str]) -> list[str]:
    lines = [f"- `{md_name(p)}`" for p in paths[:MAX_LISTED_PATHS]]
    if len(paths) > MAX_LISTED_PATHS:
        lines.append(f"- … and {len(paths) - MAX_LISTED_PATHS} more")
    return lines


def render_results(
    results: list[RootResult],
    removed: list[str],
    outside: list[str],
    overlay: bool,
    head_sha: str,
    checker_sha: str,
    bkv_output: str,
    budget: int = COMMENT_BUDGET,
) -> str:
    """The ``{{RESULTS}}`` block of the comment, shortened to fit ``budget``."""
    if overlay:
        source = f"the checker of the base branch (`{checker_sha[:8]}`)"
    else:
        source = "the checker as it is in this pull request"
    header = [f"Checked commit `{head_sha[:8]}` with {source}.", ""]

    if not results and not removed:
        return "\n".join(header + ["_No submission directories changed — nothing to validate._"])

    if results:
        header += [f"Validated **{len(results)}** submission root(s):", ""]
    if removed:
        header += ["### 🗑️ Removed submission root(s) — not validated", "", *_path_list(removed), "",
                   "_These paths no longer exist at the PR head (deleted or renamed), so there is "
                   "nothing to check._", ""]
    if overlay and outside:
        header += [
            "### ⚠️ Files outside the submission folders: not part of this validation", "",
            *_path_list(outside), "",
            "_Only the submission folders were taken from this pull request. These files were "
            "ignored here and need a maintainer's review._", "",
        ]

    footer = ["### ℹ️ Best-known value check", "", "<details><summary>Output</summary>", "", "```",
              fenced(bkv_output).rstrip("\n"), "```", "", "</details>"]

    # Prefer the full checker output; fall back to failing instances only, largest
    # folder first, and finally to a hard cut.
    outputs = {r.root: r.output for r in results}
    note = "\n… shortened: only failing instances are shown. The full output is in the workflow run.\n"

    def total() -> int:
        return (sum(len(_root_block(r, outputs[r.root])) for r in results)
                + len("\n".join(header)) + len("\n".join(footer)))

    for r in sorted(results, key=lambda r: len(r.output), reverse=True):
        if total() <= budget:
            break
        if r.quiet_output and len(r.quiet_output) < len(r.output):
            outputs[r.root] = r.quiet_output + note
    if total() > budget and results:
        share = max(2_000, (budget - 4_000 * len(results)) // len(results))
        for r in results:
            if len(outputs[r.root]) > share:
                outputs[r.root] = (outputs[r.root][:share]
                                   + "\n… cut off. The full output is in the workflow run.\n")

    blocks = [_root_block(r, outputs[r.root]) for r in results]
    return "\n".join(header + blocks + footer)


def render_verdict(results: list[RootResult]) -> str:
    failed = [r for r in results if not r.ok]
    if failed:
        lines = ["### ❌ Validation failed", "", "The following submission root(s) did not pass:"]
        lines += [f"- `{md_name(r.root)}`" for r in failed]
        return "\n".join(lines)
    verdict = "### ✅ All checks passed"
    warnings = sum(r.warnings for r in results)
    if warnings:
        verdict += f"\n\n⚠️ {warnings} warning(s) for the reviewer, see the tables below."
    return verdict


def validate(
    repo: Path, base: str, head: str, overlay: bool = False, no_check: bool = False,
) -> dict:
    """Validate the submissions changed between ``base`` and ``head``.

    Returns a dict with the results and the rendered comment parts.
    """
    head_sha = rev_parse(repo, head)
    merge_base = git(repo, "merge-base", base, head_sha).stdout.strip()
    checker_sha = rev_parse(repo, "HEAD")

    roots, outside = split_roots(changed_paths(repo, merge_base, head_sha))

    results: list[RootResult] = []
    removed: list[str] = []
    for root in roots:
        if not SAFE_ROOT_RE.match(root):
            results.append(RootResult(
                root, ok=False,
                note="This folder name is not allowed. Use letters, digits, `_`, `-` and `.` "
                     "only, as in `08-network/submissions/20260131_MyMethod_Doe`."))
            continue
        if not exists_at(repo, head_sha, root):
            if overlay:
                overlay_root(repo, head_sha, root)
            removed.append(root)
            continue
        links = links_in_tree(repo, head_sha, root)
        if links:
            results.append(RootResult(
                root, ok=False,
                note="Symbolic links and submodules are not allowed in a submission:\n\n"
                     + "\n".join(_path_list(links))))
            continue
        if overlay:
            overlay_root(repo, head_sha, root)
        legacy = exists_at(repo, merge_base, root)
        print(f"::group::Validating {root}" + (" (legacy rules)" if legacy else ""), flush=True)
        result = check_root(repo, root, legacy=legacy, no_check=no_check)
        print(result.output, end="")
        print("::endgroup::", flush=True)
        results.append(result)

    bkv_output = bkv_check(repo, merge_base, head_sha) if roots else ""
    if bkv_output:
        print("::group::Best-known value check")
        print(bkv_output, end="")
        print("::endgroup::", flush=True)

    return {
        "failed": any(not r.ok for r in results),
        "head_sha": head_sha,
        "checker_sha": checker_sha,
        "overlay": overlay,
        "roots": [
            {"root": r.root, "ok": r.ok, "legacy": r.legacy, "instances": r.instances,
             "passed": r.passed, "warnings": r.warnings,
             "findings": {f"{level}:{rule}": n for (level, rule), n in sorted(r.digest.items())}}
            for r in results
        ],
        "removed": removed,
        "outside": outside if overlay else [],
        "verdict": render_verdict(results),
        "results_md": render_results(results, removed, outside, overlay, head_sha, checker_sha, bkv_output),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate the submission folders a pull request changes and render the PR comment.")
    parser.add_argument("--base", required=True, help="Base commit or ref (the merge base with --head is used).")
    parser.add_argument("--head", required=True, help="Head commit or ref of the pull request.")
    parser.add_argument("--overlay", action="store_true",
                        help="The working tree is the trusted base branch: copy only the changed submission "
                             "folders in from --head and check them with the base branch's checker. "
                             "Modifies the working tree.")
    parser.add_argument("--pr", type=int, default=None, help="Pull request number (written to pr-number.txt).")
    parser.add_argument("--out", type=Path, default=None,
                        help="Directory for comment.md, result.json and pr-number.txt.")
    parser.add_argument("--doc-url", default="misc/ci/CHECKER_CONTRACT.md",
                        help="Link target for the checker contract in the comment footer.")
    parser.add_argument("--no-check", action="store_true",
                        help="Skip the per-problem solution checkers (fast structural pass).")
    parser.add_argument("--root", type=Path, default=Path("."), help="Repository root (default: .).")
    args = parser.parse_args(argv)

    repo = args.root.resolve()
    try:
        outcome = validate(repo, args.base, args.head, overlay=args.overlay, no_check=args.no_check)
    except GitError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    template = TEMPLATE if TEMPLATE.is_file() else repo / "misc" / "ci" / "comment_template.md"
    comment = render(template.read_text(encoding="utf-8"), {
        "VERDICT": outcome["verdict"],
        "RESULTS": outcome["results_md"],
        "DOC_URL": args.doc_url,
    })
    if args.out is not None:
        out = args.out if args.out.is_absolute() else repo / args.out
        out.mkdir(parents=True, exist_ok=True)
        (out / "comment.md").write_text(comment, encoding="utf-8")
        summary = {k: v for k, v in outcome.items() if k not in ("verdict", "results_md")}
        summary["pr"] = args.pr
        (out / "result.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        if args.pr is not None:
            (out / "pr-number.txt").write_text(f"{args.pr}\n", encoding="utf-8")

    print()
    print(outcome["verdict"].replace("### ", ""))
    return 1 if outcome["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
