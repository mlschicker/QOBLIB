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
"""Tests for misc/ci/site_builder/progress.py — the home-page progress plots.

Covers when an instance counts as matched by each paradigm (and on which date),
the portfolio per-λ folding, the cumulative timeline series, the per-class
frontier rows, and that the generated markup is well-formed.
"""

from __future__ import annotations

import sys
import unittest
import xml.dom.minidom as minidom
from datetime import date
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "misc" / "ci"))

from site_builder import progress  # noqa: E402


def _sub(category, value, when="", **extra):
    return {"category": category, "value": value, "date": when, **extra}


def _inst(name, best, subs=(), *, vars=None, classical_tier="open", ref=None, **extra):
    inst = {
        "name": name, "best_value": best, "vars": vars,
        "_classical_tier": classical_tier, "submissions": list(subs), **extra,
    }
    if ref is not None:
        inst["reference_solution_value"] = ref
    return inst


class TestReached(unittest.TestCase):
    def test_quantum_match_takes_earliest_date(self):
        inst = _inst("a", 10.0, [
            _sub("quantum_hw", 10.0, "2026-03-02"),
            _sub("quantum_hw", 10.0, "2025-11-20"),
            _sub("quantum_sim", 12.0, "2025-01-01"),  # worse value: no match
        ])
        self.assertEqual(progress._reached(inst), {"quantum_hw": "2025-11-20"})

    def test_match_uses_relative_tolerance(self):
        inst = _inst("a", 1_000_000.0, [
            _sub("quantum_sim", 1_000_000.5, "2026-01-01"),  # within 1e-6 · |best|
            _sub("quantum_hw", 1_000_002.0, "2026-01-01"),   # outside
        ])
        self.assertEqual(progress._reached(inst), {"quantum_sim": "2026-01-01"})

    def test_infeasible_run_never_matches(self):
        inst = _inst("a", 5.0, [_sub("quantum_hw", 5.0, "2026-01-01", n_feasible=0)])
        self.assertEqual(progress._reached(inst), {})

    def test_reference_solution_is_an_undated_classical_match(self):
        inst = _inst("a", 5.0, [_sub("classical", 5.0, "2026-01-01")], classical_tier="optimal", ref=5.0)
        self.assertEqual(progress._reached(inst), {"classical": ""})

    def test_classical_submission_that_beat_the_reference_is_dated(self):
        inst = _inst(
            "a", 4.0, [_sub("classical", 4.0, "2026-08-10"), _sub("classical", 4.0, "2026-08-12")],
            classical_tier="best_known", ref=5.0,
        )
        self.assertEqual(progress._reached(inst), {"classical": "2026-08-10"})

    def test_classical_needs_the_tier(self):
        # A matching value alone is not enough: the tier (problem.py) decides.
        inst = _inst("a", 4.0, [_sub("classical", 4.0, "2026-08-10")], classical_tier="found")
        self.assertEqual(progress._reached(inst), {})

    def test_reference_without_value_counts_unless_a_submission_holds_the_record(self):
        base = dict(classical_tier="optimal", reference_solution_url="https://example.org/sol")
        by_ref = _inst("a", 0.0, [_sub("classical", 0.0, "2025-02-01")], **base)
        self.assertEqual(progress._reached(by_ref), {"classical": ""})
        by_sub = _inst("a", 0.0, [_sub("classical", 0.0, "2025-02-01")], best_source_type="submission", **base)
        self.assertEqual(progress._reached(by_sub), {"classical": "2025-02-01"})

    def test_record_holder_matches_without_a_comparable_value(self):
        # Market Split: the credited solution reports no objective, and the
        # reference file it became must not hide its date.
        inst = _inst(
            "ms", 0.0,
            [_sub("classical", None, "2025-07-15", _source_dir="20250715_Lattice_Roe"),
             _sub("classical", None, "2024-12-24", _source_dir="20241224_Other_Doe")],
            classical_tier="optimal", reference_solution_url="https://example.org/sol",
            best_source_type="submission", record={"found_by": {"dir": "20250715_Lattice_Roe"}},
        )
        self.assertEqual(progress._reached(inst), {"classical": "2025-07-15"})

    def test_undated_match_pins_to_the_start(self):
        inst = _inst("a", 3.0, [_sub("quantum_hw", 3.0, ""), _sub("quantum_hw", 3.0, "2026-01-01")])
        self.assertEqual(progress._reached(inst), {"quantum_hw": ""})


class TestSnapshot(unittest.TestCase):
    def test_fields_and_date_range(self):
        data = {"name": "LABS", "instances": [
            _inst("labs002", 1.0, [_sub("quantum_hw", 1.0, "2025-01-15"), _sub("classical", 2.0, "2024-12-06")],
                  vars=2, classical_tier="optimal", ref=1.0),
        ]}
        snap = progress.snapshot_problem("02", data)
        self.assertEqual(snap["problem_name"], "LABS")
        self.assertEqual((snap["first_date"], snap["last_date"]), ("2024-12-06", "2025-01-15"))
        self.assertEqual(snap["instances"], [
            {"name": "labs002", "vars": 2, "reached": {"quantum_hw": "2025-01-15", "classical": ""}},
        ])

    def test_portfolio_entries_carry_their_data_set(self):
        data = {"name": "Portfolio", "instances": [
            _inst("a010_t10_orig_b004_l0", None), _inst("po_a010_t10_orig", None),
        ]}
        snap = progress.snapshot_problem("06", data, portfolio_budget={10: 4})
        self.assertEqual({i["group"] for i in snap["instances"]}, {"a010_t10_orig_b004"})
        self.assertEqual([i["is_variant"] for i in snap["instances"]], [True, False])


def _problem(pid, instances, first=None, last=None, name=None):
    return {"problem_id": pid, "problem_name": name or f"P{pid}", "instances": instances,
            "first_date": first, "last_date": last}


def _entry(name, reached, vars=None, **extra):
    return {"name": name, "vars": vars, "reached": reached, **extra}


class TestTimelineSeries(unittest.TestCase):
    def test_baseline_steps_and_totals(self):
        problems = [_problem("01", [
            _entry("a", {"classical": "", "quantum_hw": "2025-03-01"}),
            _entry("b", {"classical": "", "quantum_hw": "2025-03-01"}),
            _entry("c", {"classical": "2026-01-10", "quantum_hw": "2025-06-01"}),
            _entry("d", {}),
        ], first="2024-12-06", last="2026-02-01")]
        data = progress.timeline_series(problems)
        self.assertEqual(data["total"], 4)
        self.assertEqual((data["start"], data["end"]), (date(2024, 12, 6), date(2026, 2, 1)))
        self.assertEqual(data["series"]["classical"],
                         {"baseline": 2, "steps": [(date(2026, 1, 10), 3, 1)], "final": 3})
        self.assertEqual(data["series"]["quantum_hw"]["steps"],
                         [(date(2025, 3, 1), 2, 2), (date(2025, 6, 1), 3, 1)])
        self.assertEqual(data["series"]["quantum_sim"], {"baseline": 0, "steps": [], "final": 0})

    def test_portfolio_data_set_counts_once_when_every_variant_matched(self):
        def variant(base, lam, reached):
            return _entry(f"{base}_l{lam}", reached, group=base, is_variant=True)
        problems = [_problem("06", [
            # Complete: counted once, on the date of its last variant.
            variant("a_b1", "0", {"classical": ""}), variant("a_b1", "1e-02", {"classical": "2026-05-01"}),
            # One variant open: not counted.
            variant("b_b2", "0", {"classical": ""}), variant("b_b2", "1e-02", {}),
            # The budget-less alias is ignored next to real variants.
            variant("c_b3", "0", {"classical": ""}), _entry("po_c", {}, group="c_b3", is_variant=False),
        ])]
        data = progress.timeline_series(problems)
        self.assertEqual(data["total"], 3)
        self.assertEqual(data["series"]["classical"],
                         {"baseline": 1, "steps": [(date(2026, 5, 1), 2, 1)], "final": 2})


class TestMonthTicks(unittest.TestCase):
    def test_half_yearly_over_two_years(self):
        ticks = progress._month_ticks(date(2024, 12, 1), date(2026, 12, 1))
        self.assertEqual(ticks, [date(2025, 1, 1), date(2025, 7, 1), date(2026, 1, 1), date(2026, 7, 1)])

    def test_quarterly_over_a_short_span(self):
        ticks = progress._month_ticks(date(2026, 1, 1), date(2026, 8, 1))
        self.assertEqual(ticks, [date(2026, 1, 1), date(2026, 4, 1), date(2026, 7, 1)])


class TestFrontierRows(unittest.TestCase):
    def test_range_and_largest_match_per_paradigm(self):
        rows = progress.frontier_rows([_problem("07", [
            _entry("small", {"classical": "", "quantum_hw": "2026-01-01", "quantum_sim": "2026-01-01"}, vars=17),
            _entry("mid", {"classical": "", "quantum_hw": "2026-02-01"}, vars=200),
            _entry("big", {"classical": ""}, vars=4000),
            _entry("huge", {}, vars=9000),
            _entry("unsized", {"quantum_hw": "2026-01-01"}, vars=None),
        ], name="MIS")])
        row = rows[0]
        self.assertEqual((row["lo"], row["hi"]), (17, 9000))
        self.assertEqual(row["best"], {
            "classical": {"vars": 4000, "name": "big"},
            "quantum_hw": {"vars": 200, "name": "mid"},
            "quantum_sim": {"vars": 17, "name": "small"},
        })

    def test_class_without_sizes_keeps_an_empty_row(self):
        row = progress.frontier_rows([_problem("04", [_entry("x", {"classical": ""})])])[0]
        self.assertEqual((row["lo"], row["hi"], row["best"]), (None, None, {}))


class TestFormatters(unittest.TestCase):
    def test_compact(self):
        for value, text in [(7, "7"), (3408, "3,408"), (13249, "13k"), (771840, "772k"), (3003701, "3.0M")]:
            self.assertEqual(progress._fmt_compact(value), text)

    def test_decade(self):
        for value, text in [(1, "1"), (100, "100"), (1e3, "1k"), (1e5, "100k"), (1e6, "1M"), (1e7, "10M")]:
            self.assertEqual(progress._fmt_decade(value), text)


class TestBuildProgress(unittest.TestCase):
    PROBLEMS = [
        _problem("01", [
            _entry("ms_a", {"classical": "", "quantum_hw": "2026-08-01"}, vars=90),
            _entry("ms_b", {"classical": "2026-08-12"}, vars=110),
            _entry("ms_c", {}, vars=140),
        ], first="2024-12-06", last="2026-09-01", name="Market Split"),
        _problem("07", [
            _entry("g<1>", {"classical": "", "quantum_hw": "2026-07-01", "quantum_sim": "2026-07-02"}, vars=200),
        ], first="2025-01-10", last="2026-07-02", name="Max & Independent Set"),
        _problem("04", [_entry("stp", {})], name="Steiner Tree Packing"),
    ]

    def _fragments(self, html):
        """Parse the fragment as XML (raises on malformed markup) and return its SVGs."""
        doc = minidom.parseString(f"<root>{html}</root>")
        return doc.getElementsByTagName("svg")

    def test_both_plots_in_two_variants(self):
        out = progress.build_progress(self.PROBLEMS)
        self.assertEqual(set(out), {"timeline", "frontier"})
        for html in out.values():
            self.assertEqual(len(self._fragments(html)), 2)
            self.assertIn('class="prog-wide"', html)
            self.assertIn('class="prog-narrow"', html)
            self.assertIn("conv-legend", html)

    def test_timeline_labels_and_tooltips(self):
        html = progress.build_timeline(self.PROBLEMS)
        self.assertIn("All 5 instances", html)
        self.assertIn("Classical: 2 instances from the start", html)
        self.assertIn("Classical: 3 instances by 12 Aug 2026 (+1)", html)
        self.assertIn("Quantum hardware: 1 instance by 1 Jul 2026 (+1)", html)
        self.assertIn("classical 3, quantum hardware 2, quantum simulator 1, of 5 instances", html)
        # End-of-line value labels, one per series and variant.
        self.assertEqual(html.count('class="prog-val"'), 6)

    def test_frontier_rows_labels_and_escaping(self):
        html = progress.build_frontier(self.PROBLEMS)
        self.assertIn("07 Max &amp; Independent Set", html)
        self.assertIn("largest matched instance is g&lt;1&gt;, 200 variables", html)
        self.assertIn("Market Split: instances from 90 to 140 variables", html)
        # The class without sized instances keeps its row but gets no track.
        self.assertIn("04 Steiner Tree Packing", html)
        self.assertEqual(html.count('class="prog-track"'), 4)  # 2 sized classes × 2 variants

    def test_coinciding_quantum_markers_part_and_share_one_label(self):
        svg = self._fragments(progress.build_frontier(self.PROBLEMS))[0]
        texts = [t.firstChild.data for t in svg.getElementsByTagName("text")
                 if t.getAttribute("class") == "prog-val"]
        self.assertEqual(sorted(texts), ["110", "200", "90"])
        ys = {c.getAttribute("cy") for c in svg.getElementsByTagName("circle")
              if c.getAttribute("class") == "prog-pt" and "cat-quantum" in c.getAttribute("style")
              and c.parentNode.getElementsByTagName("title")[0].firstChild.data.endswith("200 variables")}
        self.assertEqual(len(ys), 2)

    def test_empty_inputs_give_an_empty_state(self):
        out = progress.build_progress([])
        self.assertEqual(out, {"timeline": progress.EMPTY_HTML, "frontier": progress.EMPTY_HTML})
        # Instances but no result at all: still nothing to draw on the timeline.
        idle = [_problem("01", [_entry("a", {}, vars=5)], first="2025-01-01", last="2025-02-01")]
        self.assertEqual(progress.build_timeline(idle), progress.EMPTY_HTML)


if __name__ == "__main__":
    unittest.main()
