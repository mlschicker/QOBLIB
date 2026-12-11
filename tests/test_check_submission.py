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
"""Tests for check_submission.py — focusing on objective time series validation."""

from __future__ import annotations

import contextlib
import csv
import datetime
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "misc" / "ci"))

from check_submission import (  # noqa: E402
    POLICY_RULES,
    REQUIRED_COLUMNS,
    InstanceReport,
    check_instance_readme,
    check_root_policy,
    check_row_policy,
    load_ai_policy_exempt,
    parse_ai_disclosure,
    print_report,
    render_readme,
    validate_csv,
    validate_objective_time_series,
)


def _report(instance: str = "inst") -> InstanceReport:
    return InstanceReport(instance=instance, path=Path("."))


def _write_ts(tmp: Path, instance: str, data: object) -> None:
    """Write a time-series JSON file into a temp directory."""
    (tmp / f"{instance}_objective_time_series.json").write_text(
        json.dumps(data), encoding="utf-8"
    )


class TestObjectiveTimeSeriesMonotonicity(unittest.TestCase):
    """validate_objective_time_series enforces per-run monotonicity.

    Either direction is accepted (submissions use their own sign convention);
    the direction of the runs is reported as an INFO message."""

    def test_minimize_valid_strictly_decreasing(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            _write_ts(tmp, "inst", [[
                {"Time": 0.1, "Incumbent": 10.0},
                {"Time": 0.5, "Incumbent": 5.0},
                {"Time": 1.0, "Incumbent": 1.0},
            ]])
            r = _report()
            validate_objective_time_series("inst", tmp, r, minimize=True)
            self.assertTrue(r.ok)
            self.assertFalse(any("monoton" in m for m in r.messages))

    def test_minimize_valid_equal_incumbent(self):
        # Plateau (equal consecutive values) is allowed — not an improvement,
        # but also not a violation.
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            _write_ts(tmp, "inst", [[
                {"Time": 0.1, "Incumbent": 5.0},
                {"Time": 0.5, "Incumbent": 5.0},
                {"Time": 1.0, "Incumbent": 3.0},
            ]])
            r = _report()
            validate_objective_time_series("inst", tmp, r, minimize=True)
            self.assertTrue(r.ok)

    def test_decreasing_run_violation_detected(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            _write_ts(tmp, "inst", [[
                {"Time": 0.1, "Incumbent": 9.0},
                {"Time": 0.3, "Incumbent": 5.0},
                {"Time": 0.5, "Incumbent": 8.0},   # goes UP after going down — violation
            ]])
            r = _report()
            validate_objective_time_series("inst", tmp, r, minimize=True)
            self.assertFalse(r.ok)
            errors = " ".join(r.messages)
            self.assertIn("breaks non-increasing monotonicity", errors)
            self.assertIn("run 1 entry 3", errors)
            self.assertIn("5.0", errors)
            self.assertIn("8.0", errors)

    def test_maximize_valid_increasing(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            _write_ts(tmp, "inst", [[
                {"Time": 0.1, "Incumbent": 1.0},
                {"Time": 0.5, "Incumbent": 5.0},
                {"Time": 1.0, "Incumbent": 10.0},
            ]])
            r = _report()
            validate_objective_time_series("inst", tmp, r, minimize=False)
            self.assertTrue(r.ok)

    def test_increasing_run_violation_detected(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            _write_ts(tmp, "inst", [[
                {"Time": 0.1, "Incumbent": 5.0},
                {"Time": 0.3, "Incumbent": 10.0},
                {"Time": 0.5, "Incumbent": 7.0},   # goes DOWN after going up — violation
            ]])
            r = _report()
            validate_objective_time_series("inst", tmp, r, minimize=False)
            self.assertFalse(r.ok)
            errors = " ".join(r.messages)
            self.assertIn("breaks non-decreasing monotonicity", errors)
            self.assertIn("run 1 entry 3", errors)

    def test_plateau_does_not_set_direction(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            _write_ts(tmp, "inst", [[
                {"Time": 0.1, "Incumbent": 5.0},
                {"Time": 0.3, "Incumbent": 5.0},
                {"Time": 0.5, "Incumbent": 7.0},
                {"Time": 0.7, "Incumbent": 7.0},
                {"Time": 0.9, "Incumbent": 6.0},   # goes DOWN after going up — violation
            ]])
            r = _report()
            validate_objective_time_series("inst", tmp, r, minimize=True)
            self.assertFalse(r.ok)
            self.assertIn("run 1 entry 5 breaks non-decreasing monotonicity", " ".join(r.messages))

    def test_direction_opposite_to_problem_sense_is_accepted(self):
        # A maximization problem recorded as the minimization of the negated
        # objective: monotone, so accepted, and the direction is reported.
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            _write_ts(tmp, "inst", [[
                {"Time": 0.1, "Incumbent": -9.0},
                {"Time": 0.5, "Incumbent": -10.0},
                {"Time": 1.0, "Incumbent": -12.0},
            ]])
            r = _report()
            validate_objective_time_series("inst", tmp, r, minimize=False)
            self.assertTrue(r.ok, " ".join(r.messages))
            self.assertIn(
                "INFO: inst_objective_time_series.json: incumbent is "
                "non-increasing in 1 run(s) (maximization problem).",
                r.messages,
            )

    def test_direction_reported_per_run(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            _write_ts(tmp, "inst", [
                [{"Time": 0.1, "Incumbent": 5.0}, {"Time": 0.5, "Incumbent": 3.0}],
                [{"Time": 0.1, "Incumbent": 4.0}, {"Time": 0.5, "Incumbent": 6.0}],
                [{"Time": 0.1, "Incumbent": 4.0}, {"Time": 0.5, "Incumbent": 4.0}],
                [{"Time": 0.1, "Incumbent": 7.0}],
                [{"Time": 0.1, "Incumbent": None}],
            ])
            r = _report()
            validate_objective_time_series("inst", tmp, r, minimize=True)
            self.assertTrue(r.ok, " ".join(r.messages))
            self.assertIn(
                "INFO: inst_objective_time_series.json: incumbent is non-increasing in 1 run(s), "
                "non-decreasing in 1 run(s), constant in 2 run(s) (minimization problem).",
                r.messages,
            )

    def test_multiple_runs_violation_in_second_run(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            _write_ts(tmp, "inst", [
                [{"Time": 0.1, "Incumbent": 5.0}, {"Time": 0.5, "Incumbent": 3.0}],  # OK
                [{"Time": 0.1, "Incumbent": 4.0}, {"Time": 0.5, "Incumbent": 6.0},
                 {"Time": 0.9, "Incumbent": 5.0}],  # violation
            ])
            r = _report()
            validate_objective_time_series("inst", tmp, r, minimize=True)
            self.assertFalse(r.ok)
            errors = " ".join(r.messages)
            self.assertIn("run 2 entry 3", errors)
            # Only the monotone run is counted in the direction summary.
            self.assertIn("incumbent is non-increasing in 1 run(s) (", errors)

    def test_single_entry_run_is_valid(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            _write_ts(tmp, "inst", [[{"Time": 0.1, "Incumbent": 42.0}]])
            r = _report()
            validate_objective_time_series("inst", tmp, r, minimize=True)
            self.assertTrue(r.ok)


class TestObjectiveTimeSeriesNullIncumbent(unittest.TestCase):
    """A null 'Incumbent' means "no feasible solution yet" and is accepted
    before the run's first incumbent (e.g. Gurobi root-relaxation log rows)."""

    def test_leading_nulls_accepted(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            _write_ts(tmp, "inst", [[
                {"Time": 0.0, "Incumbent": None},
                {"Time": 0.0, "Incumbent": None},
                {"Time": 0.1, "Incumbent": 16.0},
                {"Time": 1.0, "Incumbent": 14.0},
            ]])
            r = _report()
            validate_objective_time_series("inst", tmp, r, minimize=True)
            self.assertTrue(r.ok, " ".join(r.messages))

    def test_all_null_run_accepted(self):
        # A run that never found a feasible solution is valid, just empty of
        # incumbents.
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            _write_ts(tmp, "inst", [[
                {"Time": 0.0, "Incumbent": None},
                {"Time": 5.0, "Incumbent": None},
            ]])
            r = _report()
            validate_objective_time_series("inst", tmp, r, minimize=True)
            self.assertTrue(r.ok, " ".join(r.messages))

    def test_null_after_incumbent_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            _write_ts(tmp, "inst", [[
                {"Time": 0.1, "Incumbent": 16.0},
                {"Time": 0.5, "Incumbent": None},   # lost the incumbent — impossible
            ]])
            r = _report()
            validate_objective_time_series("inst", tmp, r, minimize=True)
            self.assertFalse(r.ok)
            errors = " ".join(r.messages)
            self.assertIn("run 1 entry 2", errors)
            self.assertIn("null", errors)

    def test_nulls_do_not_mask_monotonicity_violation(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            _write_ts(tmp, "inst", [[
                {"Time": 0.0, "Incumbent": None},
                {"Time": 0.1, "Incumbent": 5.0},
                {"Time": 0.5, "Incumbent": 8.0},
                {"Time": 0.9, "Incumbent": 6.0},   # goes DOWN after going up — violation
            ]])
            r = _report()
            validate_objective_time_series("inst", tmp, r, minimize=True)
            self.assertFalse(r.ok)
            self.assertIn("monoton", " ".join(r.messages))

    def test_non_numeric_string_still_rejected(self):
        # A null is "no incumbent yet"; any other non-numeric value is still an error.
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            _write_ts(tmp, "inst", [[{"Time": 0.1, "Incumbent": "n/a"}]])
            r = _report()
            validate_objective_time_series("inst", tmp, r, minimize=True)
            self.assertFalse(r.ok)
            self.assertIn("must be numeric", " ".join(r.messages))


class TestObjectiveTimeSeriesStructure(unittest.TestCase):
    """Structural checks that are independent of the monotonicity policy."""

    def test_no_file_is_informational_only(self):
        with tempfile.TemporaryDirectory() as d:
            r = _report()
            validate_objective_time_series("inst", Path(d), r, minimize=True)
            self.assertTrue(r.ok)
            self.assertTrue(any("not provided" in m for m in r.messages))

    def test_non_numeric_incumbent_is_error(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            _write_ts(tmp, "inst", [[{"Time": 0.1, "Incumbent": "bad"}]])
            r = _report()
            validate_objective_time_series("inst", tmp, r, minimize=True)
            self.assertFalse(r.ok)
            self.assertTrue(any("numeric" in m for m in r.messages))

    def test_missing_keys_reported(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            _write_ts(tmp, "inst", [[{"Time": 0.1}]])  # missing Incumbent
            r = _report()
            validate_objective_time_series("inst", tmp, r, minimize=True)
            self.assertFalse(r.ok)
            self.assertTrue(any("Incumbent" in m for m in r.messages))


class TestValidateCsvFieldChecks(unittest.TestCase):
    """validate_csv enforces Date format, Algorithm Type, and Paradigm enums."""

    def _write_csv(self, tmp: Path, instance: str, overrides: dict) -> Path:
        """Write a minimal valid summary CSV with optional field overrides."""
        row = {col: "" for col in REQUIRED_COLUMNS}
        row.update({
            "Problem": instance,
            "Best Objective Value": "42",
            "Date": "2024-12-22",
            "Algorithm Type": "Deterministic",
            "Paradigm": "Classical",
        })
        row.update(overrides)
        csv_path = tmp / f"{instance}_summary.csv"
        with csv_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=REQUIRED_COLUMNS)
            writer.writeheader()
            writer.writerow(row)
        return csv_path

    def _validate(self, tmp: Path, instance: str, overrides: dict) -> InstanceReport:
        import argparse
        csv_path = self._write_csv(tmp, instance, overrides)
        report = InstanceReport(instance=instance, path=tmp)
        args = argparse.Namespace(strict_problem_match=False)
        validate_csv(instance, csv_path, args.strict_problem_match, report)
        return report

    # --- Date ---

    def test_date_valid_iso(self):
        with tempfile.TemporaryDirectory() as d:
            r = self._validate(Path(d), "inst", {"Date": "2024-12-22"})
            self.assertTrue(r.ok)

    def test_date_datetime_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            r = self._validate(Path(d), "inst", {"Date": "2024-12-22 09:32:08"})
            self.assertFalse(r.ok)
            self.assertTrue(any("Date" in m for m in r.messages))

    def test_date_two_digit_year_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            r = self._validate(Path(d), "inst", {"Date": "15.07.25"})
            self.assertFalse(r.ok)
            self.assertTrue(any("Date" in m for m in r.messages))

    def test_date_slash_format_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            r = self._validate(Path(d), "inst", {"Date": "09/03/2025"})
            self.assertFalse(r.ok)
            self.assertTrue(any("Date" in m for m in r.messages))

    def test_date_empty_allowed(self):
        with tempfile.TemporaryDirectory() as d:
            r = self._validate(Path(d), "inst", {"Date": ""})
            self.assertTrue(r.ok)

    # --- Algorithm Type ---

    def test_algorithm_type_deterministic_valid(self):
        with tempfile.TemporaryDirectory() as d:
            r = self._validate(Path(d), "inst", {"Algorithm Type": "Deterministic"})
            self.assertTrue(r.ok)

    def test_algorithm_type_stochastic_valid(self):
        with tempfile.TemporaryDirectory() as d:
            r = self._validate(Path(d), "inst", {"Algorithm Type": "Stochastic"})
            self.assertTrue(r.ok)

    def test_algorithm_type_lowercase_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            r = self._validate(Path(d), "inst", {"Algorithm Type": "stochastic"})
            self.assertFalse(r.ok)
            self.assertTrue(any("Algorithm Type" in m for m in r.messages))

    def test_algorithm_type_empty_allowed(self):
        with tempfile.TemporaryDirectory() as d:
            r = self._validate(Path(d), "inst", {"Algorithm Type": ""})
            self.assertTrue(r.ok)

    # --- Paradigm ---

    def test_paradigm_classical_valid(self):
        with tempfile.TemporaryDirectory() as d:
            r = self._validate(Path(d), "inst", {"Paradigm": "Classical"})
            self.assertTrue(r.ok)

    def test_paradigm_quantum_simulator_valid(self):
        with tempfile.TemporaryDirectory() as d:
            r = self._validate(Path(d), "inst", {"Paradigm": "Quantum Simulator"})
            self.assertTrue(r.ok)

    def test_paradigm_quantum_hardware_valid(self):
        with tempfile.TemporaryDirectory() as d:
            r = self._validate(Path(d), "inst", {"Paradigm": "Quantum Hardware"})
            self.assertTrue(r.ok)

    def test_paradigm_freeform_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            r = self._validate(Path(d), "inst", {"Paradigm": "Quantum Hardware / Hybrid"})
            self.assertFalse(r.ok)
            self.assertTrue(any("Paradigm" in m for m in r.messages))

    def test_paradigm_mixed_case_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            r = self._validate(Path(d), "inst", {"Paradigm": "Quantum and classical Hardware"})
            self.assertFalse(r.ok)
            self.assertTrue(any("Paradigm" in m for m in r.messages))

    def test_paradigm_empty_allowed(self):
        with tempfile.TemporaryDirectory() as d:
            r = self._validate(Path(d), "inst", {"Paradigm": ""})
            self.assertTrue(r.ok)


# ---------------------------------------------------------------------------
# Submission policy rules (POLICY_RULES)
# ---------------------------------------------------------------------------

TODAY = datetime.date(2026, 12, 11)


def _policy_row(**overrides: str) -> dict:
    """A CSV row that satisfies every policy rule; override single fields."""
    row = {col: "N/A" for col in REQUIRED_COLUMNS}
    row.update({
        "Problem": "inst",
        "Submitter": "Jane Doe",
        "Affiliation": "University A",
        "Date": "2026-12-01",
        "Reference": "https://example.org/solver",
        "Best Objective Value": "10",
        "Algorithm Type": "Stochastic",
        "Paradigm": "Classical",
        "# Runs": "5",
        "# Feasible Runs": "5",
        "# Successful Runs": "3",
        "Hardware Specifications": "1 core of an Example CPU, 16 GB RAM",
        "Total Runtime": "12.5",
        "Time to Solution": "4.0",
    })
    row.update(overrides)
    return row


def _row_findings(**overrides: str) -> InstanceReport:
    r = _report()
    check_row_policy([_policy_row(**overrides)], r, today=TODAY)
    return r


def _rules(report: InstanceReport, level: str) -> list:
    return [rule for lvl, rule in report.rule_hits if lvl == level]


class TestAiDisclosureParsing(unittest.TestCase):
    def test_plain_label(self):
        text = "# Method\n\ntext\n\n## AI disclosure\n\nassisted — code drafted with a tool, then reviewed.\n"
        self.assertEqual(parse_ai_disclosure(text), (True, "assisted"))

    def test_label_is_first_word_not_a_later_mention(self):
        text = "## AI disclosure\n\nnone. No AI-generated content in this submission.\n"
        self.assertEqual(parse_ai_disclosure(text), (True, "none"))

    def test_backquoted_label_in_a_list_item(self):
        text = "## AI-use disclosure\n\n- **Declaration:** `generated`.\n- **Responsible submitter:** Jane Doe\n"
        self.assertEqual(parse_ai_disclosure(text), (True, "generated"))

    def test_backquoted_label_wins_over_an_earlier_word(self):
        text = "## AI Disclosure\n\nNot generated by hand: `assisted`\n"
        self.assertEqual(parse_ai_disclosure(text), (True, "assisted"))

    def test_heading_variants(self):
        for heading in ("## AI disclosure", "### AI Disclosure", "## AI-use declaration", "# AI usage disclosure"):
            with self.subTest(heading=heading):
                self.assertEqual(parse_ai_disclosure(f"{heading}\n\n`none`\n"), (True, "none"))

    def test_section_without_a_label(self):
        text = "## AI disclosure\n\nWe used some tools.\n\n## Next\n\nassisted\n"
        self.assertEqual(parse_ai_disclosure(text), (True, None))

    def test_no_section(self):
        self.assertEqual(parse_ai_disclosure("# CREAIM runtime\n\nassisted by nobody\n"), (False, None))


class TestRootPolicy(unittest.TestCase):
    def test_missing_root_readme_fails(self):
        with tempfile.TemporaryDirectory() as d:
            r = check_root_policy(Path(d))
        self.assertFalse(r.ok)
        self.assertEqual(_rules(r, "error"), ["ai-disclosure"])

    def test_readme_without_section_fails(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "README.md").write_text("# My solver\n", encoding="utf-8")
            r = check_root_policy(Path(d))
        self.assertFalse(r.ok)

    def test_valid_disclosure_passes(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "README.md").write_text("## AI disclosure\n\nnone\n", encoding="utf-8")
            r = check_root_policy(Path(d))
        self.assertTrue(r.ok)
        self.assertEqual(r.rule_hits, [])

    def test_exempt_submission_needs_no_disclosure(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "08-network" / "submissions" / "20250101_Old_Doe"
            root.mkdir(parents=True)
            r = check_root_policy(root, exempt={"08-network/submissions/20250101_Old_Doe"})
            other = check_root_policy(root, exempt={"08-network/submissions/20250101_Other_Doe"})
        self.assertTrue(r.ok)
        self.assertEqual(r.rule_hits, [])
        self.assertFalse(other.ok)

    def test_exemption_matches_accented_names_in_either_unicode_form(self):
        import unicodedata
        with tempfile.TemporaryDirectory() as d:
            name = unicodedata.normalize("NFD", "20260805_ISQR_García")
            root = Path(d) / "06-portfolio" / "submissions" / name
            root.mkdir(parents=True)
            r = check_root_policy(root, exempt=load_ai_policy_exempt(REPO_ROOT / "misc" / "ci" / "ai_policy_exempt.txt"))
        self.assertTrue(r.ok)

    def test_exemption_list_is_fixed(self):
        # Only the 54 folders merged before the AI policy (2026-10-13); the list must not grow.
        exempt = load_ai_policy_exempt()
        self.assertEqual(len(exempt), 54)
        for key in exempt:
            date = key.rsplit("/", 1)[-1][:8]
            self.assertLessEqual(date, "20261013", key)


class TestRowPolicy(unittest.TestCase):
    def test_clean_row_has_no_findings(self):
        r = _row_findings()
        self.assertTrue(r.ok)
        self.assertEqual(r.rule_hits, [])

    def test_every_rule_is_registered_with_a_level(self):
        for rule, (level, description) in POLICY_RULES.items():
            self.assertIn(level, ("error", "warning"), rule)
            self.assertTrue(description, rule)

    def test_stochastic_needs_five_runs(self):
        r = _row_findings(**{"# Runs": "3", "# Feasible Runs": "3"})
        self.assertFalse(r.ok)
        self.assertEqual(_rules(r, "error"), ["min-runs"])
        self.assertTrue(any(m.startswith("ERROR: [min-runs]") for m in r.messages))

    def test_rule_table_in_the_ci_readme_is_in_sync(self):
        readme = (REPO_ROOT / "misc" / "ci" / "README.md").read_text(encoding="utf-8")
        for rule, (level, description) in POLICY_RULES.items():
            self.assertIn(f"| `{rule}` | {level} | {description} |", readme, rule)

    def test_deterministic_may_report_one_run(self):
        r = _row_findings(**{"Algorithm Type": "Deterministic", "# Runs": "1",
                             "# Feasible Runs": "1", "# Successful Runs": "1"})
        self.assertTrue(r.ok)

    def test_run_counts_must_be_ordered(self):
        self.assertEqual(_rules(_row_findings(**{"# Feasible Runs": "6"}), "error"), ["run-counts"])
        self.assertEqual(_rules(_row_findings(**{"# Successful Runs": "6"}), "error"), ["run-counts"])

    def test_required_fields(self):
        r = _row_findings(**{"Hardware Specifications": "", "Total Runtime": "N/A"})
        self.assertFalse(r.ok)
        self.assertEqual(_rules(r, "error"), ["required-field"])
        self.assertIn("Hardware Specifications, Total Runtime", r.messages[0])

    def test_time_to_solution_must_not_exceed_total_runtime(self):
        r = _row_findings(**{"Time to Solution": "72.4", "Total Runtime": "40"})
        self.assertEqual(_rules(r, "error"), ["tts-exceeds-total"])
        self.assertTrue(_row_findings(**{"Time to Solution": "40", "Total Runtime": "40"}).ok)

    def test_missing_time_to_solution_is_a_warning(self):
        r = _row_findings(**{"Time to Solution": "N/A"})
        self.assertTrue(r.ok)
        self.assertEqual(_rules(r, "warning"), ["tts-missing"])

    def test_no_time_to_solution_expected_without_a_feasible_run(self):
        r = _row_findings(**{"Time to Solution": "N/A", "# Feasible Runs": "0", "# Successful Runs": "0"})
        self.assertEqual(r.rule_hits, [])

    def test_reference_is_a_warning_for_the_reviewer(self):
        for value in ("", "N/A", "See README.md in this submission directory"):
            with self.subTest(value=value):
                r = _row_findings(Reference=value)
                self.assertTrue(r.ok)
                self.assertEqual(_rules(r, "warning"), ["reference"])

    def test_reference_accepts_links(self):
        for value in ("https://github.com/x/y", "Code: https://github.com/x/y",
                      "arXiv:2610.25837", "doi:10.5281/zenodo.1"):
            with self.subTest(value=value):
                self.assertEqual(_row_findings(Reference=value).rule_hits, [])

    def test_date_in_the_future_fails(self):
        self.assertEqual(_rules(_row_findings(Date="2027-01-15"), "error"), ["date-future"])
        # One day ahead is tolerated (time zones).
        self.assertTrue(_row_findings(Date="2026-12-12").ok)

    def test_bound_is_flagged_for_the_reviewer(self):
        proof = _row_findings(**{"Optimality Bound": "10"})
        self.assertTrue(proof.ok)
        self.assertEqual(_rules(proof, "warning"), ["bound-claim"])
        self.assertIn("claims a proven optimum", proof.warnings[0])
        gap = _row_findings(**{"Optimality Bound": "12"})
        self.assertEqual(_rules(gap, "warning"), ["bound-claim"])
        self.assertIn("reports a bound of 12", gap.warnings[0])
        self.assertEqual(_row_findings(**{"Optimality Bound": "N/A"}).rule_hits, [])


class TestInstanceReadme(unittest.TestCase):
    def _setup(self, d: str):
        root = Path(d) / "08-network" / "submissions" / "20260101_X_Doe"
        inst = root / "inst"
        inst.mkdir(parents=True)
        rows = [_policy_row()]
        with (inst / "inst_summary.csv").open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=REQUIRED_COLUMNS)
            writer.writeheader()
            writer.writerows(rows)
        return root, inst, rows

    def test_missing_readme_fails(self):
        with tempfile.TemporaryDirectory() as d:
            root, inst, _ = self._setup(d)
            r = _report()
            check_instance_readme(root, inst, r)
        self.assertFalse(r.ok)
        self.assertEqual(_rules(r, "error"), ["instance-readme"])
        self.assertIn("qoblib-generate-readmes", r.messages[0])

    def test_generated_readme_passes(self):
        with tempfile.TemporaryDirectory() as d:
            root, inst, rows = self._setup(d)
            (inst / "README.md").write_text(render_readme("inst", rows), encoding="utf-8")
            r = _report()
            check_instance_readme(root, inst, r)
        self.assertEqual(r.rule_hits, [])

    def test_any_edit_fails(self):
        for edit in (lambda t: t.replace("| 12.5 |", "| 12.4 |"),   # stale value
                     lambda t: t + "\nSome notes.\n"):           # hand-written text
            with self.subTest(), tempfile.TemporaryDirectory() as d:
                root, inst, rows = self._setup(d)
                (inst / "README.md").write_text(edit(render_readme("inst", rows)), encoding="utf-8")
                r = _report()
                check_instance_readme(root, inst, r)
                self.assertEqual(_rules(r, "error"), ["readme-stale"])

    def test_submission_root_is_not_an_instance(self):
        with tempfile.TemporaryDirectory() as d:
            root, _, _ = self._setup(d)
            r = _report()
            check_instance_readme(root, root, r)
        self.assertEqual(r.rule_hits, [])


class TestReportWithRoot(unittest.TestCase):
    def _printed(self, root_report: InstanceReport) -> str:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            print_report([_report("a"), _report("b")], root_report=root_report)
        return buf.getvalue()

    def test_failing_root_fails_the_submission_but_is_not_counted_as_instance(self):
        with tempfile.TemporaryDirectory() as d:
            out = self._printed(check_root_policy(Path(d)))
        self.assertIn("[submission root] FAILED", out)
        self.assertIn("Summary: 2/2 instances passed, 0 failed.", out)
        self.assertIn("Overall: FAILED", out)

    def test_passing_root(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "README.md").write_text("## AI disclosure\n\n`generated`\n", encoding="utf-8")
            out = self._printed(check_root_policy(Path(d)))
        self.assertIn("[submission root] OK", out)
        self.assertIn("Overall: OK", out)


if __name__ == "__main__":
    unittest.main()
