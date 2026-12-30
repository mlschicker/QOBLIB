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
"""Tests for the overview-page pre-render (``site_builder.overview_pages``).

Each renderer is exercised against the REAL page shell in ``website/`` (so the
tests catch drift if a container id or the loading placeholder changes), and the
pure helpers (problem card, number formatting, leaderboard champion) are unit
tested directly.
"""

from __future__ import annotations

import re
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "misc" / "ci"))

from site_builder import overview_pages as O  # noqa: E402

WEBSITE = REPO_ROOT / "website"


def _shell(name: str) -> str:
    return (WEBSITE / name).read_text(encoding="utf-8")


PROBLEMS = [
    {
        "id": "01", "slug": "marketsplit", "name": "Market Split",
        "short": "Multi-dimensional subset sum", "why": "Split a market fairly.",
        "type": "Feasibility", "formulation": "ILP", "minimize": True,
        "tags": ["subset-sum"], "vars_min": 50, "vars_max": 500,
        "instance_count": 4, "solved_count": 2, "solved_classical_count": 2,
        "classical_best_known_count": 1, "best_known_count": 1,
        "quantum_solved_count": 1, "quantum_best_known_count": 0,
        "github_url": "https://github.com/ZIB-AOPT/QOBLIB/tree/main/01-marketsplit",
    },
    {
        "id": "07", "slug": "independentset", "name": "Maximum Independent Set",
        "short": "Largest non-adjacent vertex set", "why": "Biggest independent set.",
        "type": "Graph", "formulation": "QUBO", "minimize": False,
        "tags": ["graph"], "vars_min": 45, "vars_max": 900,
        "instance_count": 2, "solved_count": 1,
        "github_url": "https://github.com/ZIB-AOPT/QOBLIB/tree/main/07-independentset",
    },
]

INDEX = {"built_at": "2026-01-01T00:00:00Z", "total_instances": 6, "total_submissions": 9, "problems": PROBLEMS}

INSTANCES_GROUPS = [
    {
        "id": "01", "name": "Market Split",
        "columns": [{"key": "m", "label": "Constraints", "numeric": True}],
        "instances": [
            {"name": "ms_03_050_002", "status": "optimal", "best_value": 0.0,
             "best_is_optimal": True, "best_source_url": "https://ex/sol", "best_source_label": "Reference solution",
             "raw_url": "https://ex/raw", "metrics": {"m": 3},
             "record": {"found_by": {"dir": "20260102_Abs2_Ada", "submitter": "Ada", "date": "2026-01-02",
                                     "category": "classical"},
                        "faster": [], "proved_by": {"dir": "reference"}, "proof": "",
                        "bound": 0.0, "bound_by": {"dir": "reference"}}},
            {"name": "ms_03_050_010", "status": "open", "best_value": None,
             "raw_url": "https://ex/raw2", "metrics": {"m": 3}},
        ],
    },
]

# instance_subs[problem_id][instance_name] = [submission rows]
INSTANCE_SUBS = {
    "01": {
        "ms_03_050_002": [
            {"submitter": "Ada", "value": 0.0, "n_feasible": "1", "date": "2026-01-02",
             "runtime_total": "0.1", "category": "classical", "_source_dir": "20260102_Abs2_Ada"},
            {"submitter": "Bogus", "value": -999, "n_feasible": "0", "date": "2026-01-05",
             "category": "classical", "_source_dir": "20260105_Bogus_Bot"},
        ],
    },
}

SUBMISSION_GROUPS = [
    {
        "id": "20260102_Abs2_Ada", "problem_id": "01", "source_dir": "20260102_Abs2_Ada",
        "category": "classical",
        "profile": {"submitter": "Ada", "affiliation": "Zuse Institute", "date": "2026-01-02"},
        "instances": [{"instance": "ms_03_050_002"}],
    },
]

LANDSCAPE = {"mip": '<svg id="mip-scatter"></svg>', "qubo": '<svg id="qubo-scatter"></svg>'}

# A full per-problem payload as build_data assembles it for the deep pages.
PROBLEM_DETAIL = {
    **PROBLEMS[0],
    "description": "Split a set of items across bins so each dimension balances.",
    "formula": "Ax = b, x in {0,1}^n",
    "columns": INSTANCES_GROUPS[0]["columns"],
    "instances": INSTANCES_GROUPS[0]["instances"],
    "submission_groups": SUBMISSION_GROUPS,
    "charts": {
        "size_label": "variables", "has_cactus": True, "has_tts": False,
        "has_profile": False, "has_scaling": False,
        "modes": {"paradigm": {"cactus": {"wide": "<svg id=\"cactus-wide\"></svg>", "narrow": "<svg/>"}}},
    },
}

SITE_DATA = {
    "index": INDEX, "problems": PROBLEMS, "instances_groups": INSTANCES_GROUPS,
    "submission_groups": SUBMISSION_GROUPS, "instance_subs": INSTANCE_SUBS,
    "landscape": LANDSCAPE, "problem_details": [PROBLEM_DETAIL],
}


class TestHelpers(unittest.TestCase):
    def test_fmt_num(self):
        self.assertEqual(O._fmt_num(1234), "1,234")
        self.assertEqual(O._fmt_num(1234.5), "1,234.5")
        self.assertEqual(O._fmt_num(None), "-")
        self.assertEqual(O._fmt_num(""), "-")
        self.assertEqual(O._fmt_num(0), "0")

    def test_fmt_int(self):
        self.assertEqual(O._fmt_int(1976), "1,976")
        self.assertEqual(O._fmt_int(None), "-")

    def test_status_pill(self):
        pill = O._status_pill("optimal")
        self.assertIn("Optimal", pill)
        self.assertIn("status-pill", pill)

    def test_cat_badge(self):
        self.assertIn("Classical", O._cat_badge("classical"))
        self.assertIn("Quantum HW", O._cat_badge("quantum_hw"))

    def test_problem_card_markup(self):
        card = O._problem_card(PROBLEMS[0])
        self.assertIn('class="pcard"', card)
        self.assertIn('href="problem/01/"', card)
        self.assertIn("Market Split", card)
        # Two progress bars (classical + quantum) with fills.
        self.assertIn("solved-classical", card)
        self.assertIn("solved-quantum", card)
        self.assertIn("50–500 vars", card)

    def test_problem_card_bars_use_progress_total(self):
        # Portfolio counts its bars per λ variant: 22 + 106 of 352 variants, not
        # of the 44 data sets the badge reports (which overfilled the bar).
        card = O._problem_card({
            **PROBLEMS[0], "instance_count": 44, "progress_total": 352,
            "solved_classical_count": 22, "classical_best_known_count": 106,
        })
        widths = dict(re.findall(r'pcard-bar-fill ([\w-]+)" style="width:([\d.]+)%', card))
        self.assertAlmostEqual(float(widths["solved-classical"]), 6.25)
        self.assertAlmostEqual(float(widths["best-known-classical"]), 100 * 106 / 352)
        self.assertAlmostEqual(float(widths["open-classical"]), 100 * 224 / 352)
        self.assertIn("44 inst.", card)

    def test_problem_card_bars_fall_back_to_instance_count(self):
        # PROBLEMS[0] predates progress_total: 2 of 4 instances solved classically.
        card = O._problem_card(PROBLEMS[0])
        self.assertIn('solved-classical" style="width:50.0%"', card)


class TestFmtSec(unittest.TestCase):
    """Runtimes in table cells always carry three decimals."""

    def test_fixed_three_decimals(self):
        self.assertEqual(O._fmt_sec(60), "60.000")
        self.assertEqual(O._fmt_sec("0.0318"), "0.032")
        self.assertEqual(O._fmt_sec(7200.0264), "7,200.026")
        self.assertEqual(O._fmt_sec(0), "0.000")

    def test_below_precision_and_missing(self):
        self.assertEqual(O._fmt_sec(0.00011), "&lt;0.001")
        self.assertEqual(O._fmt_sec(0.0005), "0.001")
        self.assertEqual(O._fmt_sec("N/A"), "-")
        self.assertEqual(O._fmt_sec(None), "-")


class TestShortSubmitter(unittest.TestCase):
    """Table cells cite long author lists like a paper would."""

    def test_single_author_is_kept_in_full(self):
        self.assertEqual(O.short_submitter("Alfred Wassermann"), "Alfred Wassermann")
        self.assertEqual(O.short_submitter("Othmane El Yaakoubi"), "Othmane El Yaakoubi")
        self.assertEqual(O.short_submitter("ParityQC Team"), "ParityQC Team")

    def test_single_author_loses_the_affiliation_marker(self):
        self.assertEqual(O.short_submitter("Jane Doe (ZIB)"), "Jane Doe")

    def test_two_authors_are_both_named(self):
        self.assertEqual(
            O.short_submitter("George Pennington (1), Naeimeh Mohseni (2)"),
            "Pennington & Mohseni",
        )
        self.assertEqual(O.short_submitter("Ada Lovelace and Alan Turing"), "Lovelace & Turing")

    def test_three_or_more_become_et_al(self):
        self.assertEqual(
            O.short_submitter(
                "Wenbo Liu (UCAS), Akang Wang (SRIBD/CUHKSZ), Dun Ma (UCAS), "
                "Hongyi Jiang (CityUHK), Jianghua Wu (SRIBD), Wenguo Yang (UCAS)"
            ),
            "Liu et al.",
        )
        self.assertEqual(
            O.short_submitter("Danel Arias [1], Manuel Martín Cordero [1], Daniel García [1]"),
            "Arias et al.",
        )
        # A missing space after the comma is still a separator.
        self.assertEqual(O.short_submitter("Vivek Dixit,Vaibhaw Kumar, Kentaro Ohno"), "Dixit et al.")

    def test_surname_keeps_its_particle(self):
        self.assertEqual(O.short_submitter("Jan van der Berg, A. One, B. Two"), "van der Berg et al.")

    def test_empty(self):
        self.assertEqual(O.short_submitter(""), "")
        self.assertEqual(O.short_submitter(None), "")
        self.assertEqual(O._submitter_html(None), "-")

    def test_cell_keeps_the_full_line_on_hover(self):
        self.assertEqual(O._submitter_html("Tim Bode"), "Tim Bode")
        self.assertEqual(
            O._submitter_html("A. One, B. Two, C. <Three>"),
            '<span title="A. One, B. Two, C. &lt;Three&gt;">One et al.</span>',
        )


class TestShortAffiliation(unittest.TestCase):
    """Affiliation cells name each organisation once."""

    def test_repeats_collapse(self):
        self.assertEqual(O.short_affiliation("IBM, IBM, IBM, IBM, Digital Woodside Energy"),
                         "IBM, Digital Woodside Energy")
        self.assertEqual(O.short_affiliation("JIJ, JIJ, JIJ"), "JIJ")

    def test_gloss_and_numbering_are_dropped(self):
        self.assertEqual(
            O.short_affiliation("(1) The Hartree Centre STFC (United Kingdom), (2) E.ON Digital Technology GmbH (Germany)"),
            "The Hartree Centre STFC, E.ON Digital Technology GmbH",
        )
        self.assertEqual(
            O.short_affiliation("UCAS (University of X), CUHKSZ (The University of Y, Shenzhen)"),
            "UCAS, CUHKSZ",
        )

    def test_corporate_suffix_stays_with_its_org(self):
        self.assertEqual(O.short_affiliation("Qunova Computing, Inc."), "Qunova Computing, Inc.")

    def test_plain_and_empty(self):
        self.assertEqual(O.short_affiliation("Zuse Institute Berlin"), "Zuse Institute Berlin")
        self.assertEqual(O.short_affiliation("(anonymous)"), "(anonymous)")
        self.assertEqual(O.short_affiliation(""), "")
        self.assertEqual(O._affiliation_html(None), "-")

    def test_cell_keeps_the_full_line_on_hover(self):
        self.assertEqual(O._affiliation_html("IBM"), "IBM")
        self.assertEqual(O._affiliation_html("IBM, IBM"), '<span title="IBM, IBM">IBM</span>')


class TestRenderProblems(unittest.TestCase):
    def test_cards_replace_loading(self):
        out = O._render_problems(_shell("problems.html"), PROBLEMS)
        self.assertIn('class="pcard"', out)
        self.assertIn("Maximum Independent Set", out)
        self.assertNotIn("Loading problem data", out)


class TestRenderIndex(unittest.TestCase):
    LANDSCAPE = {"mip": '<svg id="mip-scatter"></svg>', "qubo": '<svg id="qubo-scatter"></svg>'}

    def test_cards_and_stats(self):
        out = O._render_index(_shell("index.html"), PROBLEMS, INDEX, self.LANDSCAPE)
        self.assertIn('class="pcard"', out)
        self.assertNotIn('<div class="loading">Loading problem data</div>', out)
        # Counts in the hero sentence pre-filled (not the placeholder "0").
        import re
        self.assertEqual(re.search(r'id="s-inst"[^>]*>([^<]*)<', out).group(1), "6")
        self.assertEqual(re.search(r'id="s-subs"[^>]*>([^<]*)<', out).group(1), "9")
        # solved = 2 + 1
        self.assertEqual(re.search(r'id="s-solved"[^>]*>([^<]*)<', out).group(1), "3")

    def test_landscape_svgs_injected(self):
        out = O._render_index(_shell("index.html"), PROBLEMS, INDEX, self.LANDSCAPE)
        self.assertIn('<svg id="mip-scatter">', out)
        self.assertIn('<svg id="qubo-scatter">', out)
        self.assertNotIn("Loading landscape", out)

    def test_progress_plots_injected(self):
        progress = {"timeline": '<svg id="prog-timeline"></svg>', "frontier": '<svg id="prog-frontier"></svg>'}
        out = O._render_index(_shell("index.html"), PROBLEMS, INDEX, self.LANDSCAPE, progress=progress)
        self.assertIn('<svg id="prog-timeline">', out)
        self.assertIn('<svg id="prog-frontier">', out)
        self.assertNotIn("Loading plot", out)
        # Without the payload the placeholders stay for index.js to fill.
        out = O._render_index(_shell("index.html"), PROBLEMS, INDEX, self.LANDSCAPE)
        self.assertEqual(out.count("Loading plot"), 2)

    def test_landscape_grid_stays_balanced(self):
        # Regression: the loading placeholder is a NESTED <div>, so a naive
        # first-</div> match left a stray close tag that broke the subgrid (the
        # card rendered double-width). The grid must contain exactly its 2 cards
        # and close cleanly.
        out = O._render_index(_shell("index.html"), PROBLEMS, INDEX, self.LANDSCAPE)
        start = out.index('<div class="landscape-grid"')
        depth, end = 0, None
        for m in re.finditer(r"<(/?)div\b[^>]*>", out[start:]):
            depth += -1 if m.group(1) else 1
            if depth == 0:
                end = start + m.end()
                break
        self.assertIsNotNone(end)
        block = out[start:end]
        self.assertEqual(block.count("landscape-card"), 2)
        # Nothing dangling before the next section divider.
        self.assertRegex(out[end:end + 40], r"^\s*</section>")

    def test_affiliations_rendered(self):
        groups = [
            {"problem_id": "01", "id": "g1",
             "profile": {"affiliation": "Zuse Institute"}, "instances": [{"instance": "a"}, {"instance": "b"}]},
            {"problem_id": "07", "id": "g2",
             "profile": {"affiliation": "Qunova Computing, Inc."}, "instances": [{"instance": "c"}]},
        ]
        out = O._render_index(_shell("index.html"), PROBLEMS, INDEX, self.LANDSCAPE, groups)
        self.assertEqual(re.search(r'id="affil-count"[^>]*>([^<]*)<', out).group(1), "2")
        self.assertIn("Zuse Institute", out)
        # Corporate suffix healed back onto the org name (not split into two orgs).
        self.assertIn("Qunova Computing, Inc.", out)
        self.assertIn("2 instances", out)  # Zuse: 2 instances
        self.assertIn("1 instance", out)   # Qunova: 1 instance (singular)
        # Marquee animates without JS: the `running` class + speed var are baked in.
        self.assertRegex(out, r'class="affil-track running"[^>]*--affil-duration')


class TestHeroFontPreload(unittest.TestCase):
    LOCAL_LINK = '<link rel="stylesheet" href="assets/fonts.css" />'

    def test_preloads_when_selfhosted(self):
        # When the self-hosted fonts.css link is present, the home page emits a
        # crossorigin preload for each hero font, placed before the stylesheet.
        html = O._preload_hero_fonts(f"<head>{self.LOCAL_LINK}</head>")
        for href in O._HERO_PRELOAD_FONTS:
            self.assertIn(
                f'<link rel="preload" as="font" type="font/woff2" href="{href}" crossorigin />',
                html,
            )
        self.assertLess(html.index('rel="preload"'), html.index(self.LOCAL_LINK))
        # crossorigin is mandatory (else the font downloads twice).
        self.assertEqual(html.count("crossorigin"), len(O._HERO_PRELOAD_FONTS))
        # Only the `latin` subset is preloaded, never `latin-ext`.
        self.assertNotIn("latin-ext", html)

    def test_no_preload_on_google_fonts_fallback(self):
        # Raw source (Google Fonts tags, no local fonts.css) → no dead preloads.
        html = O._preload_hero_fonts(_shell("index.html"))
        self.assertNotIn('rel="preload"', html)

    def test_render_index_injects_preloads(self):
        # End to end: a shell carrying the local link comes out with the preloads.
        shell = _shell("index.html").replace(
            '<link href="https://fonts.googleapis.com/css2', "<!--x", 1
        ) + self.LOCAL_LINK
        out = O._render_index(shell, PROBLEMS, INDEX, TestRenderIndex.LANDSCAPE)
        self.assertIn('rel="preload"', out)
        self.assertIn("stix-two-text-400-normal-latin.woff2", out)


class TestAffiliationCounts(unittest.TestCase):
    def test_multi_author_org_counted_once_per_package(self):
        # An org repeated across co-authors in one package counts once.
        groups = [{"problem_id": "01", "id": "g",
                   "profile": {"affiliation": "JIJ, JIJ, JIJ"}, "instances": [{"instance": "x"}]}]
        self.assertEqual(O._affiliation_counts(groups), [("JIJ", 1)])

    def test_broken_parenthesis_healed(self):
        groups = [{"problem_id": "01", "id": "g",
                   "profile": {"affiliation": "Uni (Dept A, Dept B)"}, "instances": [{"instance": "x"}]}]
        self.assertEqual(O._affiliation_counts(groups), [("Uni (Dept A, Dept B)", 1)])

    def test_na_and_empty_skipped(self):
        groups = [{"problem_id": "01", "id": "g",
                   "profile": {"affiliation": "N/A"}, "instances": [{"instance": "x"}]}]
        self.assertEqual(O._affiliation_counts(groups), [])


class TestRenderInstances(unittest.TestCase):
    def test_rows_and_filter(self):
        out = O._render_instances(_shell("instances.html"), INSTANCES_GROUPS, PROBLEMS)
        self.assertIn("ms_03_050_002", out)
        self.assertIn("status-pill", out)
        self.assertIn('href="instance.html?problem=01&amp;name=ms_03_050_002"', out)
        # Optimal best value is bold; the instance's parameters are the tooltip
        # of its size cell.
        self.assertIn("<strong>0</strong>", out)
        self.assertIn('<td class="num" title="Constraints 3">-</td>', re.sub(r"\s*(<[^>]+>)\s*", r"\1", out))
        self.assertNotIn("Loading instances", out)
        # Problem filter option injected.
        self.assertIn('<option value="01">01 Market Split</option>', out)

    def test_numeric_sort(self):
        out = O._render_instances(_shell("instances.html"), INSTANCES_GROUPS, PROBLEMS)
        # ms_03_050_002 sorts before ms_03_050_010 (numeric-aware).
        self.assertLess(out.index("ms_03_050_002"), out.index("ms_03_050_010"))

    def test_default_order_is_problem_then_size(self):
        groups = [
            {"id": "02", "name": "B", "columns": [], "instances": [{"name": "b_small", "status": "open", "vars": 5}]},
            {"id": "01", "name": "A", "columns": [], "instances": [
                {"name": "a_unknown", "status": "open"},
                {"name": "a_big", "status": "open", "vars": 90},
                {"name": "a_small", "status": "open", "vars": 12},
            ]},
        ]
        out = O._render_instances(_shell("instances.html"), groups, PROBLEMS)
        order = [out.index(f"name={n}") for n in ("a_small", "a_big", "a_unknown", "b_small")]
        self.assertEqual(order, sorted(order))
        self.assertIn('<td class="num">90</td>', re.sub(r"\s*(<[^>]+>)\s*", r"\1", out))

    def test_quantum_reach_cell(self):
        groups = [{"id": "01", "name": "A", "columns": [], "instances": [
            {"name": "m", "status": "optimal", "quantum": "matched"},
            {"name": "f", "status": "open", "quantum": "feasible"},
            {"name": "n", "status": "open"},
        ]}]
        out = O._render_instances(_shell("instances.html"), groups, PROBLEMS)
        out = re.sub(r"\s*(<[^>]+>)\s*", r"\1", re.sub(r"\s+", " ", out))
        self.assertIn('<span class="cat-dot q-dot"></span>matched</span>', out)
        self.assertIn('<span class="cat-dot q-dot q-ring"></span>feasible</span>', out)
        self.assertEqual(out.count("q-reach\""), 1)

    def test_pagination_caps_prerendered_rows(self):
        # More instances than the page cap: only _INST_PAGE rows are pre-rendered,
        # and a no-JS note points to the full list.
        big = [{
            "id": "01", "name": "Big", "columns": [],
            "instances": [
                {"name": f"inst_{i:04d}", "status": "open", "raw_url": "https://ex/r"}
                for i in range(O._INST_PAGE + 25)
            ],
        }]
        out = O._render_instances(_shell("instances.html"), big, PROBLEMS)
        self.assertEqual(out.count('data-export-key'), O._INST_PAGE)
        self.assertIn(f"Showing the first {O._INST_PAGE:,} of {O._INST_PAGE + 25:,} instances", out)
        # The 101st instance is not in the pre-rendered HTML.
        self.assertNotIn("inst_0100", out)


class TestRenderSubmissions(unittest.TestCase):
    def test_rows_stats_filter(self):
        out = O._render_submissions(_shell("submissions.html"), SUBMISSION_GROUPS, PROBLEMS)
        self.assertIn("Ada", out)
        self.assertIn("Zuse Institute", out)
        self.assertIn("cat-badge", out)
        self.assertIn('href="submission.html?problem=01&amp;id=20260102_Abs2_Ada"', out)
        self.assertNotIn("Loading submissions", out)
        import re
        self.assertEqual(re.search(r'id="sub-stat-packages"[^>]*>([^<]*)<', out).group(1), "1")
        self.assertIn('<option value="01">01 - Market Split</option>', out)


def _record(found, **extra):
    rec = {"found_by": {"dir": found, "submitter": "Ada", "date": "2026-01-02", "category": "classical"},
           "faster": [], "proved_by": None, "proof": "", "bound": None, "bound_by": None}
    rec.update(extra)
    return rec


class TestRenderLeaderboard(unittest.TestCase):
    def test_champion_and_exclusions(self):
        out = O._render_leaderboard(_shell("leaderboard.html"), PROBLEMS, INSTANCES_GROUPS, INSTANCE_SUBS)
        # One record for the instance that has a feasible submission.
        self.assertIn("ms_03_050_002", out)
        self.assertIn("Ada", out)
        # The infeasible "-999" submission must NOT become the champion.
        self.assertNotIn("Bogus", out)
        self.assertNotIn("-999", out)
        # The record links its first finder and is proven by the reference.
        self.assertIn('href="submission.html?problem=01&amp;id=20260102_Abs2_Ada"', out)
        self.assertIn("reference", out)
        self.assertIn("1 proven</span>", out)
        self.assertNotIn("Loading leaderboard", out)
        import re
        self.assertEqual(re.search(r'id="lb-count"[^>]*>([^<]*)<', out).group(1), "1 record")
        # The open instance with no submissions produces no row.
        self.assertNotIn("ms_03_050_010", out)

    def test_grouped_into_problem_sections(self):
        out = O._render_leaderboard(_shell("leaderboard.html"), PROBLEMS, INSTANCES_GROUPS, INSTANCE_SUBS)
        # Records live inside a collapsible per-problem <details> section, which
        # carries the problem name and its record count in the summary.
        self.assertIn('<details class="lb-prob-section"', out)
        self.assertIn('data-problem="01"', out)
        self.assertIn("Market Split", out)
        self.assertIn("1 record", out)
        # Every section starts collapsed on load — no <details> carries `open`.
        self.assertNotRegex(out, r'<details class="lb-prob-section"[^>]*\bopen\b')
        # Problem 07 has no submissions → no section for it.
        self.assertNotIn('data-problem="07"', out)

    def test_no_global_pagination_all_records_present(self):
        # A problem with more records than the old 100-row cap must render every
        # record without JS (grouping removes the cross-problem "Show more").
        n = 150
        groups = [{
            "id": "01", "name": "Market Split", "columns": [],
            "instances": [
                {"name": f"ms_{i:04d}", "status": "best_known", "best_value": 1.0 * i, "raw_url": "https://ex/r",
                 "record": _record("d")}
                for i in range(n)
            ],
        }]
        subs = {"01": {
            f"ms_{i:04d}": [{"submitter": "Ada", "value": 1.0 * i, "n_feasible": "1",
                             "date": "2026-01-02", "category": "classical", "_source_dir": "d"}]
            for i in range(n)
        }}
        out = O._render_leaderboard(_shell("leaderboard.html"), PROBLEMS, groups, subs)
        self.assertEqual(out.count("data-export-key"), n)
        self.assertNotIn("Enable JavaScript to load more", out)
        import re
        self.assertEqual(re.search(r'id="lb-count"[^>]*>([^<]*)<', out).group(1), f"{n} records")

    def test_records_sorted_numeric_aware(self):
        # The pre-rendered order must be numeric-aware (ms_2 before ms_10), matching
        # the JS getLeaderboardRows sort, so rows don't reshuffle on hydration.
        groups = [{
            "id": "01", "name": "Market Split", "columns": [],
            "instances": [
                {"name": nm, "status": "best_known", "best_value": 1.0, "raw_url": "https://ex/r",
                 "record": _record("d")}
                for nm in ("ms_10", "ms_2", "ms_1")
            ],
        }]
        subs = {"01": {
            nm: [{"submitter": "Ada", "value": 1.0, "n_feasible": "1",
                  "date": "2026-01-02", "category": "classical", "_source_dir": "d"}]
            for nm in ("ms_10", "ms_2", "ms_1")
        }}
        out = O._render_leaderboard(_shell("leaderboard.html"), PROBLEMS, groups, subs)
        order = re.findall(r"name=(ms_\d+)", out)
        self.assertEqual(order, ["ms_1", "ms_2", "ms_10"])

    def test_attribution_columns(self):
        """Faster, a bound-only proof and an unproven bound render as such."""
        groups = [{
            "id": "07", "name": "Independent Set", "columns": [],
            "instances": [
                {"name": "g1", "status": "optimal", "best_value": 10.0, "raw_url": "https://ex/r",
                 "record": _record("a", faster=[{"dir": "b", "submitter": "Bo", "time_to_solution": 1.5}],
                                   proved_by={"dir": "c", "submitter": "Cy"}, proof="bound",
                                   bound=10.0, bound_by={"dir": "c", "submitter": "Cy"})},
                {"name": "g2", "status": "best_known", "best_value": 7.0, "raw_url": "https://ex/r",
                 "record": _record("a", bound=9.0, bound_by={"dir": "c", "submitter": "Cy"})},
                # Reference only, no submissions: no row.
                {"name": "g3", "status": "optimal", "best_value": 3.0, "raw_url": "https://ex/r",
                 "record": {"found_by": {"dir": "reference"}, "faster": [], "proved_by": {"dir": "reference"},
                            "proof": "", "bound": 3.0, "bound_by": {"dir": "reference"}}},
            ],
        }]
        subs = {"07": {
            "g1": [{"submitter": "Ada", "value": 10.0, "n_feasible": "1", "_source_dir": "a"}],
            "g2": [{"submitter": "Ada", "value": 7.0, "n_feasible": "1", "_source_dir": "a"}],
        }}
        problems = [{"id": "07", "name": "Independent Set", "minimize": False}]
        out = O._render_leaderboard(_shell("leaderboard.html"), problems, groups, subs)
        out = re.sub(r"\s*(<[^>]+>)\s*", r"\1", re.sub(r"\s+", " ", out))
        self.assertEqual(out.count("data-export-key"), 2)
        self.assertNotIn("name=g3", out)
        # Fastest submitter and its TTS are separate cells.
        self.assertIn('id=b" title="Bo (b)">Bo</a></td><td class="num"><span class="mono" title="Time to solution (TTS)', out)
        self.assertIn('>1.500</span></td>', out)
        self.assertIn(">Fastest</th>", out)
        self.assertIn("TTS (s)", out)
        # A proof by a bound alone: the prover, then the hollow seal; no check mark.
        self.assertIn('title="Cy (c)">Cy</a><span class="rec-ico rec-bound rec-after"', out)
        self.assertNotIn('✓', out)
        # Maximisation: the bound is an upper bound on the optimum.
        self.assertIn('title="Optimum ≤ 9: upper bound reported by Cy; not checked">≤&nbsp;9</span>', out)

    def test_fastest_is_the_first_finder_without_later_speedups(self):
        groups = [{
            "id": "07", "name": "Independent Set", "columns": [],
            "instances": [{"name": "g1", "status": "best_known", "best_value": 10.0, "raw_url": "https://ex/r",
                           "record": _record("a", found_by={"dir": "a", "submitter": "Ada", "date": "2026-01-02",
                                                            "category": "classical", "time_to_solution": 3.0})}],
        }]
        subs = {"07": {"g1": [{"submitter": "Ada", "value": 10.0, "n_feasible": "1", "_source_dir": "a"}]}}
        problems = [{"id": "07", "name": "Independent Set", "minimize": False}]
        out = re.sub(r"\s*(<[^>]+>)\s*", r"\1", re.sub(r"\s+", " ", O._render_leaderboard(_shell("leaderboard.html"), problems, groups, subs)))
        self.assertIn('id=a" title="Ada (a)">Ada</a></td><td class="num"><span class="mono" title="Time to solution (TTS)', out)
        self.assertIn(">3.000</span></td>", out)


class TestRenderProblemDetail(unittest.TestCase):
    def setUp(self):
        self.body = O.render_problem_detail(PROBLEM_DETAIL)

    def test_header_and_description(self):
        self.assertIn('<h1 class="d-title">Market Split</h1>', self.body)
        self.assertIn("Split a set of items across bins", self.body)
        self.assertIn("Optimally solved", self.body)

    def test_bound_column_only_when_an_unproven_instance_reports_one(self):
        cols = []
        proven = {"name": "a", "best_value": 5, "record": {"proved_by": {"dir": "x"}, "bound": 5}}
        open_ = {"name": "b", "best_value": 7, "record": {"proved_by": None, "bound": 9}}
        plain = {"name": "c", "best_value": 3}
        # No open bound anywhere: no column.
        out = O._problem_instances_section("07", [proven, plain], cols)
        self.assertNotIn("bound</th>", out)
        # Maximisation: an upper bound, on the unproven row only.
        out = O._problem_instances_section("07", [proven, open_, plain], cols, minimize=False)
        self.assertIn(">Upper bound</th>", out)
        self.assertEqual(out.count('<td class="num">9</td>'), 1)
        self.assertEqual(out.count('<td class="num">-</td>'), 2)
        # Minimisation: the same number is a lower bound.
        self.assertIn(">Lower bound</th>", O._problem_instances_section("07", [open_], cols))

    def test_sections_present(self):
        # Collapsible Submissions + Instances sections with counts.
        self.assertIn("Submissions", self.body)
        self.assertIn("Instances", self.body)
        self.assertIn('id="prob-inst-tbody"', self.body)
        # A real instance row links to the instance page.
        self.assertIn('href="instance.html?problem=01&amp;name=ms_03_050_002"', self.body)
        self.assertIn("ms_03_050_010", self.body)  # both instances listed

    def test_performance_charts_injected(self):
        # The pre-baked cactus SVG (paradigm/wide) is embedded, not left empty.
        self.assertIn('id="cactus-body"', self.body)
        self.assertIn('<svg id="cactus-wide">', self.body)
        # Charts that don't exist for this problem are omitted.
        self.assertNotIn('id="tts-body"', self.body)

    def test_submission_row(self):
        self.assertIn("Ada", self.body)
        self.assertIn('href="submission.html?problem=01&amp;id=20260102_Abs2_Ada"', self.body)

    def test_illustration_laid_out_when_provided(self):
        body = O.render_problem_detail(PROBLEM_DETAIL, figure_svg='<svg class="pfig" id="ms-fig"></svg>')
        self.assertIn('class="d-desc-visual"', body)
        self.assertIn('<svg class="pfig" id="ms-fig">', body)
        self.assertIn("d-desc-columns", body)

    def test_no_illustration_renders_full_width(self):
        # Without a figure the description is a plain full-width .d-desc block.
        self.assertNotIn("d-desc-visual", self.body)
        self.assertIn('<div class="d-desc">', self.body)

    def test_prefers_rendered_markdown_over_plain_description(self):
        # When description_md is present it is rendered (matching the JS), and the
        # plain `description` / `formula` non-markdown branch is NOT used.
        detail = {**PROBLEM_DETAIL,
                  "description_md": "## Overview\n\nThe **real** intro with $x^2$ math.",
                  "description": "Terse fallback summary.",
                  "formula": "Ax=b"}
        body = O.render_problem_detail(detail)
        self.assertIn("<h2>Overview</h2>", body)
        self.assertIn("<strong>real</strong>", body)
        self.assertIn("$x^2$", body)                     # math preserved for KaTeX
        self.assertNotIn("Terse fallback summary.", body)  # plain desc not used
        self.assertNotIn("Ax=b", body)                     # formula only in non-md branch

    def test_markdown_lead_heading_hoisted_above_figure_columns(self):
        detail = {**PROBLEM_DETAIL, "description_md": "## Overview\n\nBody text here."}
        body = O.render_problem_detail(detail, figure_svg='<svg class="pfig"></svg>')
        # The <h2> sits before the columns; body + figure inside them.
        i_h2 = body.index("<h2>Overview</h2>")
        i_cols = body.index("d-desc-columns")
        self.assertLess(i_h2, i_cols)
        self.assertIn("Body text here.", body[i_cols:])


class TestRenderMarkdown(unittest.TestCase):
    def test_headings_bold_italic_code(self):
        html = O._render_markdown("## Title\n\nA **bold** and *thin* word with `code`.")
        self.assertIn("<h2>Title</h2>", html)
        self.assertIn("<strong>bold</strong>", html)
        self.assertIn("<em>thin</em>", html)
        self.assertIn("<code>code</code>", html)

    def test_paragraphs_separated_by_blank_lines(self):
        html = O._render_markdown("First para.\n\nSecond para.")
        self.assertEqual(html.count("<p>"), 2)
        self.assertIn("<p>First para.</p>", html)
        self.assertIn("<p>Second para.</p>", html)

    def test_soft_wrapped_lines_join(self):
        html = O._render_markdown("Line one\nline two.")
        self.assertEqual(html.count("<p>"), 1)
        self.assertIn("Line one line two.", html)

    def test_unordered_list(self):
        html = O._render_markdown("- alpha\n- beta")
        self.assertIn("<ul><li>alpha</li><li>beta</li></ul>", html)

    def test_math_preserved_verbatim(self):
        html = O._render_markdown("Given $G=(V,E)$ and $$\\sum_i x_i$$ done.")
        self.assertIn("$G=(V,E)$", html)
        self.assertIn("$$\\sum_i x_i$$", html)

    def test_figure_block_and_img_stripped(self):
        md = 'Intro.\n\n<p align="center">\n  <img src="./x.png" alt="fig">\n</p>\n\n## Next'
        html = O._render_markdown(md)
        self.assertNotIn("<img", html)
        self.assertNotIn("&lt;/p&gt;", html)  # no leaked close tag
        self.assertNotIn("align=", html)
        self.assertIn("<h2>Next</h2>", html)

    def test_link_rendered_and_unsafe_scheme_dropped(self):
        self.assertIn('<a href="https://ex.org"', O._render_markdown("[site](https://ex.org)"))
        # javascript: URL is not linkified — only the text survives.
        out = O._render_markdown("[x](javascript:alert(1))")
        self.assertNotIn("<a ", out)
        self.assertNotIn("javascript:", out)

    def test_html_escaped(self):
        self.assertIn("&lt;script&gt;", O._render_markdown("a <script> tag"))

    def test_empty(self):
        self.assertEqual(O._render_markdown(""), "")


class TestRenderOverviewPagesOrchestration(unittest.TestCase):
    def test_writes_all_pages(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            for name in ("index.html", "problems.html", "instances.html",
                         "submissions.html", "leaderboard.html"):
                (out / name).write_text(_shell(name), encoding="utf-8")

            O.render_overview_pages(out, SITE_DATA)

            self.assertIn('class="pcard"', (out / "index.html").read_text(encoding="utf-8"))
            self.assertIn("ms_03_050_002", (out / "instances.html").read_text(encoding="utf-8"))
            self.assertIn("Ada", (out / "submissions.html").read_text(encoding="utf-8"))
            self.assertIn("Ada", (out / "leaderboard.html").read_text(encoding="utf-8"))

    def test_missing_page_is_skipped(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            (out / "index.html").write_text(_shell("index.html"), encoding="utf-8")
            # Only index.html present — must not raise for the others.
            O.render_overview_pages(out, SITE_DATA)
            self.assertFalse((out / "leaderboard.html").exists())


class TestLoadProblemFigures(unittest.TestCase):
    def test_parses_generated_figures_js(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d)
            (out / "assets").mkdir()
            (out / "assets" / "problem_figures.js").write_text(
                '// banner\nwindow.QOBLIB_PROBLEM_FIGURES = '
                '{"marketsplit": "<svg id=\\"a\\"></svg>", "labs": "<svg/>"};\n',
                encoding="utf-8",
            )
            figs = O._load_problem_figures(out)
            self.assertEqual(set(figs), {"marketsplit", "labs"})
            self.assertIn('id="a"', figs["marketsplit"])

    def test_missing_file_returns_empty(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(O._load_problem_figures(Path(d)), {})


if __name__ == "__main__":
    unittest.main()
