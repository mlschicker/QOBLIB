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
"""Tests for update_bkv.py and the records table (solutions/records.csv).

Each test builds a tiny problem in a temporary directory and replays the updater
on it, including a second run to check that the result is stable.
"""

from __future__ import annotations

import csv
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "misc" / "ci"))

import update_bkv  # noqa: E402
from check_submission import REQUIRED_COLUMNS  # noqa: E402
from site_builder import config  # noqa: E402
from site_builder.records import load_records, render_records  # noqa: E402
from site_builder.solutions import load_reference_map  # noqa: E402

INST = "network05"


def _write_summary(inst_dir: Path, inst: str, date: str, value: int, proven: bool) -> None:
    row = {col: "N/A" for col in REQUIRED_COLUMNS}
    row.update({
        "Problem": inst,
        "Submitter": "Jane Doe",
        "Date": date,
        "Best Objective Value": str(value),
        "Optimality Bound": str(value) if proven else "N/A",
        "# Runs": "5",
        "# Feasible Runs": "5",
    })
    with (inst_dir / f"{inst}_summary.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=REQUIRED_COLUMNS)
        writer.writeheader()
        writer.writerow(row)


class _Problem:
    """A throwaway repository with one problem class."""

    def __init__(self, root: Path, name: str) -> None:
        self.problem = root / name
        (self.problem / "solutions").mkdir(parents=True)
        (self.problem / "submissions").mkdir()

    def run(self) -> tuple[bool, list[str]]:
        changes: list[str] = []
        changed = update_bkv.process_problem(self.problem, True, changes)
        return changed, changes

    def record(self, inst: str) -> dict:
        return load_records(self.problem)[inst]

    def files(self, inst: str) -> list[str]:
        return sorted(p.name for p in (self.problem / "solutions").glob(f"{inst}.*"))


class _Network(_Problem):
    """08-network: minimisation, solution files carry ``# Objective value = N``."""

    def __init__(self, root: Path) -> None:
        super().__init__(root, "08-network")

    def reference(self, value: int, marker: str) -> None:
        for old in (self.problem / "solutions").glob(f"{INST}.*"):
            old.unlink()
        (self.problem / "solutions" / f"{INST}.{marker}.sol").write_text(
            f"# Objective value = {value}\nz {value}\n", encoding="utf-8")

    def submission(self, name: str, date: str, value: int, proven: bool = False) -> None:
        inst_dir = self.problem / "submissions" / name / INST
        inst_dir.mkdir(parents=True)
        _write_summary(inst_dir, INST, date, value, proven)
        (inst_dir / f"{INST}_solution.sol").write_text(
            f"# Objective value = {value}\n# from {name}\nz {value}\n", encoding="utf-8")


class _TempRoot(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self._old_root = config.REPO_ROOT
        config.configure(root=self.root)
        self.addCleanup(lambda: config.configure(root=self._old_root))

    def assertStable(self, problem: _Problem) -> None:
        changed, changes = problem.run()
        self.assertFalse(changed, changes)


class AttributionTests(_TempRoot):
    def setUp(self) -> None:
        super().setUp()
        self.repo = _Network(self.root)

    def test_proven_optimum_keeps_submission_credit_on_rerun(self) -> None:
        """Regression: the credit used to flip to ``reference`` on the second run."""
        self.repo.reference(100, "bst")
        self.repo.submission("20260201_Exact_Doe", "2026-02-01", 90, proven=True)

        changed, _ = self.repo.run()
        self.assertTrue(changed)
        first = self.repo.record(INST)
        self.assertEqual(first, {"value": 90.0, "status": "optimal",
                                 "source": "20260201_Exact_Doe", "date": "2026-02-01"})
        # The winning file is now the optimal reference file ...
        self.assertEqual(self.repo.files(INST), [f"{INST}.opt.sol"])

        # ... and a second run must neither change anything nor drop the credit.
        self.assertStable(self.repo)
        self.assertEqual(self.repo.record(INST), first)

    def test_curated_optimal_reference_keeps_credit_when_reproduced(self) -> None:
        self.repo.reference(90, "opt")
        self.repo.submission("20260201_Heuristic_Doe", "2026-02-01", 90)
        self.repo.submission("20260301_Exact_Roe", "2026-03-01", 90, proven=True)

        self.repo.run()
        self.assertEqual(self.repo.record(INST),
                         {"value": 90.0, "status": "optimal", "source": "reference", "date": ""})
        self.assertStable(self.repo)

    def test_earlier_dated_submission_takes_over_a_submission_credit(self) -> None:
        """Among submissions the earliest Date wins, also for a proven optimum."""
        self.repo.reference(100, "bst")
        self.repo.submission("20260301_Exact_Roe", "2026-03-01", 90, proven=True)
        self.repo.run()
        self.assertEqual(self.repo.record(INST)["source"], "20260301_Exact_Roe")

        # Merged later, but dated earlier, and it did not assert optimality itself.
        self.repo.submission("20260201_Heuristic_Doe", "2026-02-01", 90)
        self.repo.run()
        rec = self.repo.record(INST)
        self.assertEqual((rec["source"], rec["status"]), ("20260201_Heuristic_Doe", "optimal"))
        # The solution file is not rewritten for a tie.
        self.assertIn("from 20260301_Exact_Roe",
                      (self.repo.problem / "solutions" / f"{INST}.opt.sol").read_text())
        self.assertStable(self.repo)

    def test_credit_returns_to_reference_when_the_submission_is_removed(self) -> None:
        self.repo.reference(100, "bst")
        self.repo.submission("20260201_Exact_Doe", "2026-02-01", 90, proven=True)
        self.repo.run()
        shutil.rmtree(self.repo.problem / "submissions" / "20260201_Exact_Doe")

        self.repo.run()
        self.assertEqual(self.repo.record(INST),
                         {"value": 90.0, "status": "optimal", "source": "reference", "date": ""})

    def test_submission_can_beat_a_reference_marked_optimal(self) -> None:
        """A wrong ``optimal`` label must not shield the reference (cf. 04-steiner)."""
        self.repo.reference(476, "opt")
        self.repo.submission("20260201_Heuristic_Doe", "2026-02-01", 475)

        self.repo.run()
        rec = self.repo.record(INST)
        self.assertEqual((rec["value"], rec["status"], rec["source"]),
                         (475.0, "best_known", "20260201_Heuristic_Doe"))
        self.assertEqual(self.repo.files(INST), [f"{INST}.bst.sol"])
        self.assertStable(self.repo)

    def test_best_known_value_goes_to_earliest_submission(self) -> None:
        self.repo.reference(100, "bst")
        self.repo.submission("20260301_B_Roe", "2026-03-01", 95)
        self.repo.submission("20260201_A_Doe", "2026-02-01", 95)

        self.repo.run()
        rec = self.repo.record(INST)
        self.assertEqual((rec["status"], rec["source"]), ("best_known", "20260201_A_Doe"))
        self.assertStable(self.repo)

    def test_readme_table_is_rendered_from_the_records(self) -> None:
        self.repo.reference(100, "bst")
        self.repo.submission("20260201_A_Doe", "2026-02-01", 95)
        self.repo.run()
        readme = (self.repo.problem / "solutions" / "README.md").read_text(encoding="utf-8")
        self.assertIn(f"| {INST} | 95 | best known | [20260201_A_Doe](../submissions/20260201_A_Doe) | 2026-02-01 |",
                      readme)

    def test_records_file_is_not_read_as_a_solution(self) -> None:
        self.repo.reference(100, "bst")
        self.repo.run()
        self.assertEqual(set(load_reference_map(self.repo.problem)), {INST})
        self.assertEqual(set(load_records(self.repo.problem)), {INST})


class BirkhoffTests(_TempRoot):
    """03-birkhoff: the reference map does not read the per-instance files the
    updater writes; the records table tells the updater what solutions/ holds."""

    INST = "B2_4_1"  # n = 2, target [[600, 400], [400, 600]]

    def setUp(self) -> None:
        super().setUp()
        self.repo = _Problem(self.root, "03-birkhoff")
        (self.repo.problem / "instances").mkdir()
        (self.repo.problem / "instances" / "qbench_02_dense.json").write_text(json.dumps({
            "1": {"id": self.INST, "n": 2, "scale": 1000,
                  "scaled_doubly_stochastic_matrix": [600, 400, 400, 600]},
        }), encoding="utf-8")
        # Curated bundle: a decomposition with three matrices, not proven optimal.
        (self.repo.problem / "solutions" / "qbench_02_dense.json").write_text(json.dumps({
            "1": {"id": self.INST, "k": 3, "optimal": False},
        }), encoding="utf-8")
        inst_dir = self.repo.problem / "submissions" / "20260201_Exact_Doe" / self.INST
        inst_dir.mkdir(parents=True)
        _write_summary(inst_dir, self.INST, "2026-02-01", 2, proven=False)
        (inst_dir / f"{self.INST}_solution.json").write_text(json.dumps({
            "1": {"id": self.INST, "weights": [600, 400], "permutations": [1, 2, 2, 1]},
        }), encoding="utf-8")

    def test_improving_solution_is_copied_once(self) -> None:
        changed, changes = self.repo.run()
        self.assertTrue(changed)
        self.assertEqual(sum("B2_4_1.bst.json" in c for c in changes), 1)
        self.assertEqual(self.repo.files(self.INST), [f"{self.INST}.bst.json"])
        self.assertEqual(self.repo.record(self.INST)["source"], "20260201_Exact_Doe")
        # Regression: every run used to copy the same file again.
        self.assertStable(self.repo)


class RecordsTableTests(unittest.TestCase):
    def test_round_trip(self) -> None:
        records = {
            "b": {"value": 2.5, "status": "best_known", "source": "20260201_X_Doe", "date": "2026-02-01"},
            "a": {"value": 1.0, "status": "optimal", "source": "reference", "date": ""},
            "c": {"value": None, "status": "open", "source": "reference", "date": ""},
        }
        text = render_records(records)
        self.assertEqual(text.splitlines()[:2], ["instance,value,status,source,date", "a,1,optimal,reference,"])
        with tempfile.TemporaryDirectory() as tmp:
            problem = Path(tmp)
            (problem / "solutions").mkdir()
            (problem / "solutions" / "records.csv").write_text(text, encoding="utf-8")
            self.assertEqual(load_records(problem), records)

    def test_missing_table(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(load_records(Path(tmp)), {})


if __name__ == "__main__":
    unittest.main()
