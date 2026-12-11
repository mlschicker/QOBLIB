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
"""Tests for validate_pr.py: which parts of a pull request get validated, and how.

Each test builds a small git repository with a base commit and a pull-request
commit and runs the validation on it. The fake problem class has no ``check/``
directory, so no solution checker (and no cargo) is involved.
"""

from __future__ import annotations

import contextlib
import csv
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "misc" / "ci"))

import validate_pr  # noqa: E402
from check_submission import REQUIRED_COLUMNS, render_readme  # noqa: E402
from site_builder import config  # noqa: E402

PROBLEM = "08-network"
INST = "network05"


def _git(repo: Path, *args: str) -> str:
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.org",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.org")
    return subprocess.run(["git", *args], cwd=repo, env=env, check=True,
                          capture_output=True, text=True).stdout.strip()


def _write_submission(repo: Path, name: str, runs: int = 5, disclosure: bool = True,
                      total_runtime: str = "10") -> Path:
    root = repo / PROBLEM / "submissions" / name
    inst_dir = root / INST
    inst_dir.mkdir(parents=True, exist_ok=True)
    row = {col: "N/A" for col in REQUIRED_COLUMNS}
    row.update({
        "Problem": INST, "Submitter": "Jane Doe", "Affiliation": "University A",
        "Date": "2026-01-15", "Reference": "https://example.org/solver",
        "Best Objective Value": "100", "Algorithm Type": "Stochastic", "Paradigm": "Classical",
        "# Runs": str(runs), "# Feasible Runs": str(runs), "# Successful Runs": "1",
        "Hardware Specifications": "Example CPU", "Total Runtime": total_runtime,
        "Time to Solution": "1",
    })
    with (inst_dir / f"{INST}_summary.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=REQUIRED_COLUMNS)
        writer.writeheader()
        writer.writerow(row)
    (inst_dir / f"{INST}_solution.sol").write_text("# Objective value = 100\nz 100\n", encoding="utf-8")
    (inst_dir / "README.md").write_text(render_readme(INST, [row]), encoding="utf-8")
    text = "# Method\n\nSomething.\n" + ("\n## AI disclosure\n\nnone\n" if disclosure else "")
    (root / "README.md").write_text(text, encoding="utf-8")
    return root


class ValidatePrTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(self._tmp.name).resolve()
        _git(self.repo, "init", "-q", "-b", "main")
        (self.repo / PROBLEM / "solutions").mkdir(parents=True)
        (self.repo / PROBLEM / "solutions" / f"{INST}.bst.sol").write_text(
            "# Objective value = 120\nz 120\n", encoding="utf-8")
        (self.repo / "misc").mkdir()
        (self.repo / "misc" / "checker.py").write_text("TRUSTED = True\n", encoding="utf-8")
        # A submission merged long ago, before the policy rules: one run, no disclosure.
        _write_submission(self.repo, "20250101_Old_Doe", runs=1, disclosure=False)
        self.base = self._commit("base")
        _git(self.repo, "checkout", "-q", "-b", "pr")
        self._old_root = config.REPO_ROOT
        self.addCleanup(lambda: config.configure(root=self._old_root))

    def _commit(self, message: str) -> str:
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-q", "-m", message)
        return _git(self.repo, "rev-parse", "HEAD")

    def _validate(self, head: str, overlay: bool) -> dict:
        if overlay:
            _git(self.repo, "checkout", "-q", "--detach", self.base)
        with contextlib.redirect_stdout(io.StringIO()):
            return validate_pr.validate(self.repo, self.base, head, overlay=overlay, no_check=True)

    def _roots(self, outcome: dict) -> dict:
        return {r["root"].split("/")[-1]: r for r in outcome["roots"]}

    # -- overlay mode -----------------------------------------------------

    def test_overlay_takes_only_the_submission_folder_from_the_pr(self) -> None:
        _write_submission(self.repo, "20260115_New_Doe")
        (self.repo / "misc" / "checker.py").write_text("TRUSTED = False\n", encoding="utf-8")
        (self.repo / "NOTES.md").write_text("hello\n", encoding="utf-8")
        head = self._commit("submission plus unrelated changes")

        outcome = self._validate(head, overlay=True)

        self.assertFalse(outcome["failed"])
        self.assertTrue(self._roots(outcome)["20260115_New_Doe"]["ok"])
        self.assertEqual(outcome["outside"], ["NOTES.md", "misc/checker.py"])
        # The working tree got the submission, and nothing else, from the PR.
        self.assertTrue((self.repo / PROBLEM / "submissions" / "20260115_New_Doe" / "README.md").is_file())
        self.assertEqual((self.repo / "misc" / "checker.py").read_text(), "TRUSTED = True\n")
        self.assertFalse((self.repo / "NOTES.md").exists())
        self.assertIn("Files outside the submission folders", outcome["results_md"])
        self.assertIn("`misc/checker.py`", outcome["results_md"])
        self.assertIn(self.base[:8], outcome["results_md"])
        self.assertIn("All checks passed", outcome["verdict"])

    def test_new_submission_is_checked_strictly(self) -> None:
        _write_submission(self.repo, "20260115_New_Doe", runs=2)
        head = self._commit("too few runs")

        outcome = self._validate(head, overlay=True)

        self.assertTrue(outcome["failed"])
        root = self._roots(outcome)["20260115_New_Doe"]
        self.assertFalse(root["legacy"])
        self.assertEqual(root["findings"], {"error:min-runs": 1})
        self.assertIn("Validation failed", outcome["verdict"])
        self.assertIn("| `min-runs` | error | 1 |", outcome["results_md"])

    def test_folder_that_exists_on_the_base_is_checked_as_legacy(self) -> None:
        # Touch the old submission (which violates today's rules) without fixing it.
        _write_submission(self.repo, "20250101_Old_Doe", runs=1, disclosure=False, total_runtime="11")
        head = self._commit("fix a runtime in an old submission")

        outcome = self._validate(head, overlay=True)

        self.assertFalse(outcome["failed"])
        root = self._roots(outcome)["20250101_Old_Doe"]
        self.assertTrue(root["legacy"])
        self.assertEqual(root["findings"], {"warning:ai-disclosure": 1, "warning:min-runs": 1})
        self.assertIn("2 warning(s) for the reviewer", outcome["verdict"])

    def test_symlink_in_a_submission_is_rejected_and_not_checked_out(self) -> None:
        root = _write_submission(self.repo, "20260115_New_Doe")
        os.symlink("../../../../misc/checker.py", root / INST / "peek.txt")
        head = self._commit("with a symlink")

        outcome = self._validate(head, overlay=True)

        self.assertTrue(outcome["failed"])
        self.assertIn("Symbolic links", outcome["results_md"])
        self.assertFalse((self.repo / PROBLEM / "submissions" / "20260115_New_Doe").exists())

    def test_removed_folder_is_reported_and_does_not_fail(self) -> None:
        _git(self.repo, "rm", "-r", "-q", f"{PROBLEM}/submissions/20250101_Old_Doe")
        head = self._commit("withdraw")

        outcome = self._validate(head, overlay=True)

        self.assertFalse(outcome["failed"])
        self.assertEqual(outcome["removed"], [f"{PROBLEM}/submissions/20250101_Old_Doe"])
        self.assertFalse((self.repo / PROBLEM / "submissions" / "20250101_Old_Doe").exists())
        self.assertIn("Removed submission root(s)", outcome["results_md"])

    def test_unsafe_folder_name_fails_without_reaching_the_comment_verbatim(self) -> None:
        bad = self.repo / PROBLEM / "submissions" / "x`y z"
        bad.mkdir(parents=True)
        (bad / "README.md").write_text("hi\n", encoding="utf-8")
        head = self._commit("odd name")

        outcome = self._validate(head, overlay=True)

        self.assertTrue(outcome["failed"])
        self.assertIn("This folder name is not allowed", outcome["results_md"])
        self.assertNotIn("x`y", outcome["results_md"])
        self.assertFalse(bad.exists())

    def test_pr_without_submission_changes(self) -> None:
        (self.repo / "NOTES.md").write_text("hello\n", encoding="utf-8")
        head = self._commit("docs only")

        outcome = self._validate(head, overlay=True)

        self.assertFalse(outcome["failed"])
        self.assertEqual(outcome["roots"], [])
        self.assertIn("nothing to validate", outcome["results_md"])

    # -- in-place mode ----------------------------------------------------

    def test_in_place_uses_the_tree_as_it_is(self) -> None:
        _write_submission(self.repo, "20260115_New_Doe")
        (self.repo / "misc" / "checker.py").write_text("TRUSTED = False\n", encoding="utf-8")
        head = self._commit("maintainer PR: checker change plus submission")

        outcome = self._validate(head, overlay=False)

        self.assertFalse(outcome["failed"])
        self.assertEqual(outcome["outside"], [])
        self.assertEqual((self.repo / "misc" / "checker.py").read_text(), "TRUSTED = False\n")
        self.assertNotIn("Files outside the submission folders", outcome["results_md"])
        self.assertIn("the checker as it is in this pull request", outcome["results_md"])

    # -- command line -----------------------------------------------------

    def test_main_writes_the_comment_and_exit_code(self) -> None:
        _write_submission(self.repo, "20260115_New_Doe", runs=2)
        head = self._commit("too few runs")
        _git(self.repo, "checkout", "-q", "--detach", self.base)

        with contextlib.redirect_stdout(io.StringIO()):
            rc = validate_pr.main(["--root", str(self.repo), "--base", self.base, "--head", head,
                                   "--overlay", "--no-check", "--pr", "7", "--out", "_validation",
                                   "--doc-url", "https://example.org/contract"])

        self.assertEqual(rc, 1)
        out = self.repo / "_validation"
        comment = (out / "comment.md").read_text(encoding="utf-8")
        self.assertTrue(comment.startswith("<!-- qoblib-validation -->"))
        self.assertIn("https://example.org/contract", comment)
        self.assertNotIn("{{", comment)
        self.assertEqual((out / "pr-number.txt").read_text().strip(), "7")
        result = json.loads((out / "result.json").read_text())
        self.assertTrue(result["failed"])
        self.assertEqual(result["pr"], 7)
        self.assertEqual(result["head_sha"], head)

    def test_unknown_commit_is_a_usage_error(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            rc = validate_pr.main(["--root", str(self.repo), "--base", self.base, "--head", "0" * 40])
        self.assertEqual(rc, 2)


class RenderTests(unittest.TestCase):
    def _result(self, name: str, lines: int) -> validate_pr.RootResult:
        return validate_pr.RootResult(
            root=f"{PROBLEM}/submissions/{name}", ok=False, instances=lines, passed=lines - 1,
            output="".join(f"[inst{i}] OK\n" for i in range(lines)) + "[bad] FAILED\nERROR: x\n",
            quiet_output="[bad] FAILED\nERROR: x\n",
        )

    def test_long_output_falls_back_to_failing_instances(self) -> None:
        results = [self._result("big", 5000), self._result("small", 3)]
        text = validate_pr.render_results(results, [], [], True, "a" * 40, "b" * 40, "", budget=20_000)
        self.assertLessEqual(len(text), 20_000)
        self.assertIn("only failing instances are shown", text)
        self.assertIn("[bad] FAILED", text)
        self.assertNotIn("[inst4999] OK", text)
        # The small folder keeps its full output.
        self.assertIn("[inst2] OK", text)

    def test_checker_output_cannot_close_the_code_block(self) -> None:
        result = validate_pr.RootResult(root=f"{PROBLEM}/submissions/x", ok=True, instances=1, passed=1,
                                        output="value ``` @everyone\n")
        text = validate_pr.render_results([result], [], [], False, "a" * 40, "b" * 40, "")
        self.assertEqual(text.count("```"), 4)  # checker block + best-known block only


if __name__ == "__main__":
    unittest.main()
