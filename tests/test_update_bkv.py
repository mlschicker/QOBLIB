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


def _write_summary(inst_dir: Path, inst: str, date: str, value: int | None, proven: bool,
                   tts: float | None = None, bound: int | None = None,
                   feasible_runs: str = "5") -> None:
    row = {col: "N/A" for col in REQUIRED_COLUMNS}
    if bound is None and proven:
        bound = value
    row.update({
        "Problem": inst,
        "Submitter": "Jane Doe",
        "Date": date,
        "Best Objective Value": "N/A" if value is None else str(value),
        "Optimality Bound": "N/A" if bound is None else str(bound),
        "Time to Solution": "N/A" if tts is None else str(tts),
        "# Runs": "5",
        "# Feasible Runs": feasible_runs,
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

    def credit(self, inst: str) -> dict:
        """The value and first-finder columns of a record."""
        rec = self.record(inst)
        return {k: rec[k] for k in ("value", "status", "source", "date")}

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

    def submission(self, name: str, date: str, value: int, proven: bool = False,
                   tts: float | None = None, bound: int | None = None,
                   solution: bool = True) -> None:
        inst_dir = self.problem / "submissions" / name / INST
        inst_dir.mkdir(parents=True)
        _write_summary(inst_dir, INST, date, value, proven, tts=tts, bound=bound)
        if not solution:
            return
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
        self.assertEqual(self.repo.credit(INST), {"value": 90.0, "status": "optimal",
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
        self.assertEqual(self.repo.credit(INST),
                         {"value": 90.0, "status": "optimal", "source": "reference", "date": ""})
        # The curated optimum predates the submissions: the later proof is not credited.
        self.assertEqual(self.repo.record(INST)["proved_by"], "reference")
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
        self.assertEqual(self.repo.credit(INST),
                         {"value": 90.0, "status": "optimal", "source": "reference", "date": ""})
        self.assertEqual(self.repo.record(INST)["proved_by"], "reference")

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


class AttributionColumnTests(_TempRoot):
    """faster, proved_by/proof and bound/bound_source (08-network minimises)."""

    def setUp(self) -> None:
        super().setUp()
        self.repo = _Network(self.root)
        self.repo.reference(100, "bst")

    def test_faster_lists_each_later_speedup(self) -> None:
        self.repo.submission("20260101_A_Doe", "2026-01-01", 90, tts=50)
        self.repo.submission("20260201_B_Roe", "2026-02-01", 90, tts=60)   # slower
        self.repo.submission("20260301_C_Poe", "2026-03-01", 90, tts=10)   # faster
        self.repo.submission("20260401_D_Moe", "2026-04-01", 90)           # no time
        self.repo.submission("20260501_E_Zoe", "2026-05-01", 90, tts=5)    # faster again
        self.repo.submission("20260601_F_Loe", "2026-06-01", 95, tts=1)    # worse value
        self.repo.run()
        rec = self.repo.record(INST)
        self.assertEqual(rec["source"], "20260101_A_Doe")
        self.assertEqual(rec["faster"], ["20260301_C_Poe", "20260501_E_Zoe"])
        self.assertStable(self.repo)

    def test_first_reported_time_counts_when_the_finder_reports_none(self) -> None:
        self.repo.submission("20260101_A_Doe", "2026-01-01", 90)
        self.repo.submission("20260201_B_Roe", "2026-02-01", 90, tts=60)
        self.repo.run()
        self.assertEqual(self.repo.record(INST)["faster"], ["20260201_B_Roe"])

    def test_bound_only_proof(self) -> None:
        """A bound proves the value even if its own run, and file, are worse."""
        self.repo.submission("20260101_A_Doe", "2026-01-01", 90)
        self.repo.submission("20260201_B_Roe", "2026-02-01", 95, bound=90, solution=False)
        self.repo.run()
        rec = self.repo.record(INST)
        self.assertEqual((rec["status"], rec["source"]), ("optimal", "20260101_A_Doe"))
        self.assertEqual((rec["proved_by"], rec["proof"]), ("20260201_B_Roe", "bound"))
        self.assertEqual((rec["bound"], rec["bound_source"]), (90.0, "20260201_B_Roe"))
        self.assertStable(self.repo)

    def test_only_the_first_proof_is_credited(self) -> None:
        self.repo.submission("20260101_A_Doe", "2026-01-01", 90, proven=True)
        self.repo.submission("20260201_B_Roe", "2026-02-01", 90, proven=True)
        self.repo.run()
        rec = self.repo.record(INST)
        self.assertEqual((rec["proved_by"], rec["proof"]), ("20260101_A_Doe", "solution"))
        self.assertStable(self.repo)
        self.assertEqual(self.repo.record(INST)["proved_by"], "20260101_A_Doe")

    def test_tightest_unproven_bound(self) -> None:
        self.repo.submission("20260101_A_Doe", "2026-01-01", 90, bound=80)
        self.repo.submission("20260201_B_Roe", "2026-02-01", 92, bound=85)
        self.repo.submission("20260301_C_Poe", "2026-03-01", 93, bound=85)
        self.repo.run()
        rec = self.repo.record(INST)
        self.assertEqual((rec["status"], rec["proved_by"]), ("best_known", ""))
        self.assertEqual((rec["bound"], rec["bound_source"]), (85.0, "20260201_B_Roe"))

    def test_bound_beyond_the_best_value_is_ignored(self) -> None:
        self.repo.submission("20260101_A_Doe", "2026-01-01", 90, bound=95)
        self.repo.run()
        rec = self.repo.record(INST)
        self.assertEqual((rec["status"], rec["proved_by"], rec["bound"]), ("best_known", "", None))

    def test_readme_marks_bound_only_proofs(self) -> None:
        self.repo.submission("20260101_A_Doe", "2026-01-01", 90)
        self.repo.submission("20260201_B_Roe", "2026-02-01", 95, bound=90, solution=False)
        self.repo.run()
        readme = (self.repo.problem / "solutions" / "README.md").read_text(encoding="utf-8")
        self.assertIn("| [20260201_B_Roe](../submissions/20260201_B_Roe) *(bound)* | 90 |", readme)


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


class _MarketSplit(_Problem):
    """01-marketsplit: pure feasibility, solutions are plain 0/1 vectors."""

    INST = "ms_03_050_002"

    def __init__(self, root: Path) -> None:
        super().__init__(root, "01-marketsplit")

    def reference(self) -> None:
        (self.problem / "solutions" / f"{self.INST}.opt.sol").write_text("1 0 1\n", encoding="utf-8")

    def submission(self, name: str, date: str, feasible_runs: str = "5", value: int | None = None,
                   tts: float | None = None, solution: bool = True) -> None:
        inst_dir = self.problem / "submissions" / name / self.INST
        inst_dir.mkdir(parents=True)
        _write_summary(inst_dir, self.INST, date, value, proven=False, tts=tts,
                       feasible_runs=feasible_runs)
        if solution:
            (inst_dir / f"{self.INST}_solution.sol").write_text("1 0 1\n", encoding="utf-8")


class FeasibilityTests(_TempRoot):
    """A feasibility problem has no value to compare: the first submission that
    provides a solution found the instance, and that solution is the proof."""

    def setUp(self) -> None:
        super().setUp()
        self.repo = _MarketSplit(self.root)
        self.inst = self.repo.INST

    def test_earliest_submission_with_a_solution_is_credited(self) -> None:
        """Regression: every instance used to be credited to ``reference``."""
        self.repo.reference()
        self.repo.submission("20250715_Lattice_Roe", "2025-07-15")
        self.repo.submission("20241222_Abs2_Doe", "2024-12-22", value=0)
        self.repo.run()
        rec = self.repo.record(self.inst)
        self.assertEqual(
            {k: rec[k] for k in ("value", "status", "source", "date")},
            {"value": None, "status": "optimal", "source": "20241222_Abs2_Doe", "date": "2024-12-22"},
        )
        # The solution is its own proof, and there is no bound to report.
        self.assertEqual((rec["proved_by"], rec["proof"]), ("20241222_Abs2_Doe", "solution"))
        self.assertEqual((rec["bound"], rec["bound_source"]), (None, ""))
        # The reference file is left as it is.
        self.assertEqual(self.repo.files(self.inst), [f"{self.inst}.opt.sol"])
        self.assertStable(self.repo)

    def test_infeasible_unstated_and_file_less_rows_earn_nothing(self) -> None:
        self.repo.reference()
        self.repo.submission("20241201_Zero_Doe", "2024-12-01", feasible_runs="0", value=-7)
        self.repo.submission("20241202_Blank_Doe", "2024-12-02", feasible_runs="N/A", value=0)
        self.repo.submission("20241203_NoFile_Doe", "2024-12-03", solution=False)
        self.repo.submission("20250715_Lattice_Roe", "2025-07-15")
        self.repo.run()
        self.assertEqual(self.repo.record(self.inst)["source"], "20250715_Lattice_Roe")

    def test_reference_alone_keeps_both_credits(self) -> None:
        self.repo.reference()
        self.repo.submission("20241203_NoFile_Doe", "2024-12-03", solution=False)
        self.repo.run()
        rec = self.repo.record(self.inst)
        self.assertEqual((rec["source"], rec["date"]), ("reference", ""))
        self.assertEqual((rec["proved_by"], rec["proof"]), ("reference", ""))
        self.assertStable(self.repo)

    def test_later_reported_time_to_solution_counts_as_faster(self) -> None:
        self.repo.reference()
        self.repo.submission("20241222_Abs2_Doe", "2024-12-22", tts=2.0)
        self.repo.submission("20250101_Slow_Roe", "2025-01-01", tts=5.0)
        self.repo.submission("20250201_Fast_Poe", "2025-02-01", tts=0.5)
        self.repo.run()
        self.assertEqual(self.repo.record(self.inst)["faster"], ["20250201_Fast_Poe"])

    def test_first_solution_of_an_open_instance_is_copied_once(self) -> None:
        self.repo.submission("20250715_Lattice_Roe", "2025-07-15")
        changed, changes = self.repo.run()
        self.assertTrue(changed)
        self.assertEqual(sum(f"{self.inst}.opt.sol" in c and "-> feasible" in c for c in changes), 1)
        self.assertEqual(self.repo.files(self.inst), [f"{self.inst}.opt.sol"])
        self.assertEqual(self.repo.record(self.inst)["source"], "20250715_Lattice_Roe")
        self.assertStable(self.repo)

    def test_readme_explains_the_rule(self) -> None:
        self.repo.reference()
        self.repo.submission("20250715_Lattice_Roe", "2025-07-15")
        self.repo.run()
        readme = (self.repo.problem / "solutions" / "README.md").read_text(encoding="utf-8")
        self.assertIn("A solution is its own proof", readme)
        self.assertIn(
            f"| {self.inst} | feasible | optimal | [20250715_Lattice_Roe](../submissions/20250715_Lattice_Roe)"
            " | 2025-07-15 | — | [20250715_Lattice_Roe](../submissions/20250715_Lattice_Roe) | — |",
            readme,
        )


class RecordsTableTests(unittest.TestCase):
    def test_round_trip(self) -> None:
        records = {
            "b": {"value": 2.5, "status": "best_known", "source": "20260201_X_Doe", "date": "2026-02-01",
                  "faster": ["20260301_Y_Roe", "20260401_Z_Poe"], "proved_by": "", "proof": "",
                  "bound": 2.0, "bound_source": "20260301_Y_Roe"},
            "a": {"value": 1.0, "status": "optimal", "source": "reference", "date": "",
                  "faster": [], "proved_by": "20260201_X_Doe", "proof": "bound",
                  "bound": 1.0, "bound_source": "20260201_X_Doe"},
            "c": {"value": None, "status": "open", "source": "reference", "date": "",
                  "faster": [], "proved_by": "", "proof": "", "bound": None, "bound_source": ""},
        }
        text = render_records(records)
        self.assertEqual(text.splitlines()[:3], [
            "instance,value,status,source,date,faster,proved_by,proof,bound,bound_source",
            "a,1,optimal,reference,,,20260201_X_Doe,bound,1,20260201_X_Doe",
            "b,2.5,best_known,20260201_X_Doe,2026-02-01,20260301_Y_Roe;20260401_Z_Poe,,,2,20260301_Y_Roe",
        ])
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
