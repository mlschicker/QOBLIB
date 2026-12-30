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
"""Pre-render the two home-page progress plots.

``timeline``  Cumulative number of instances on which each paradigm (classical ·
              quantum hardware · quantum simulator) has matched today's
              best-known objective value, against the submission date.
``frontier``  One row per problem class on a shared log axis of instance size
              (number of variables): the span of the class's instances, and the
              largest instance each paradigm has matched the best-known value on.

Both are theme-aware SVG built once at build time, like the per-problem charts
(``charts.py``) and the complexity landscape (``landscape.py``); they reuse the
``conv-*`` chart classes and the paradigm colours (``CAT_INFO``).

What counts as "matched" mirrors the problem-card progress bars (``problem.py``):
a feasible submission whose objective lies within ``1e-6 · max(1, |best|)`` of
the instance's best-known value. Three rules are specific to these plots:

  • A repository reference solution counts as a classical result but carries no
    date, so instances it settles form the classical line's starting level
    rather than a step. The same goes for matching submissions without a date.
  • Everything is measured against *today's* best-known values: a submission
    that was the best at the time but has since been beaten does not count.
  • Portfolio Optimization lists one entry per risk-aversion λ. The timeline
    counts each data set once, on the day its last λ variant was matched, so
    the total agrees with the site-wide instance count.

Each plot is emitted twice, as a wide desktop figure and a narrower phone
figure; CSS shows one of them (``.prog-wide`` / ``.prog-narrow``).
"""

from __future__ import annotations

import math
import re
from datetime import date, timedelta

from .charts import CAT_INFO, _axes, _esc, _f1, _svg
from .classify import classify_submission, is_infeasible_sub
from .instances import portfolio_canonical_base

# Draw order (and legend order): the reference paradigm first.
CATS = ("classical", "quantum_hw", "quantum_sim")
_MATCHED_TIERS = ("optimal", "best_known")
_LAMBDA_RE = re.compile(r"_l[0-9.eE+-]+$")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

EMPTY_HTML = '<div class="empty-state" style="padding:2rem">No data available.</div>'

# viewBox width, and the margins around the plot area, per variant.
_TIMELINE_DIMS = {
    "wide": {"w": 560, "h": 368, "l": 44, "r": 48, "t": 26, "b": 24},
    "narrow": {"w": 360, "h": 320, "l": 38, "r": 44, "t": 26, "b": 24},
}
_FRONTIER_DIMS = {
    # ``row`` is the height of one problem-class row. The wide figure sets the
    # class name left of the track (``l`` leaves room for it); the narrow one
    # sets it on its own line above the track.
    "wide": {"w": 560, "l": 184, "r": 26, "t": 6, "b": 40, "row": 32, "name_above": False},
    "narrow": {"w": 360, "l": 12, "r": 22, "t": 4, "b": 40, "row": 58, "name_above": True},
}


# ---------- Shared helpers ----------

def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _parse_date(value) -> date | None:
    try:
        return date.fromisoformat(str(value or "").strip()[:10])
    except ValueError:
        return None


def _fmt_date(d: date) -> str:
    return f"{d.day} {_MONTHS[d.month - 1]} {d.year}"


def _fmt_compact(v: float) -> str:
    """Short size label: 3,408 · 772k · 3.0M."""
    a = abs(v)
    if a < 10_000:
        return f"{int(round(v)):,}"
    if a < 999_500:
        return f"{v / 1e3:.0f}k"
    return f"{v / 1e6:.1f}M"


def _fmt_decade(v: float) -> str:
    """Tick label for a power of ten: 1 · 10 · 100 · 1k · 10k · 100k · 1M · 10M."""
    if v < 1_000:
        return f"{v:g}"
    if v < 1_000_000:
        return f"{v / 1e3:g}k"
    if v < 1_000_000_000:
        return f"{v / 1e6:g}M"
    return f"1e{round(math.log10(v))}"


def _plural(n: int, word: str) -> str:
    return f"{n:,} {word}" + ("" if n == 1 else "s")


def _legend(extra: str = "") -> str:
    items = "".join(
        f'<span class="conv-leg"><span class="conv-dot" style="background:{CAT_INFO[c][1]}"></span>'
        f"{_esc(CAT_INFO[c][0])}</span>"
        for c in CATS
    )
    return f'<div class="conv-legend prog-legend">{items}{extra}</div>'


def _variants(render) -> str:
    """Both viewport variants of one figure; CSS shows exactly one."""
    return "".join(f'<div class="prog-{v}">{render(v)}</div>' for v in ("wide", "narrow"))


# ---------- Snapshot (taken in build.py before the payload is trimmed) ----------

def _reached(inst: dict) -> dict:
    """``{category: date}`` for every paradigm that matched this instance's
    best-known value. The date is the earliest matching dated submission as an
    ISO string, or ``""`` when the match carries no date (reference solution,
    undated submission)."""
    best = inst.get("best_value")
    # The submission the records table credits with the value matched it by
    # definition, also where it reports no comparable objective (a feasibility
    # problem's solution has none).
    holder = ((inst.get("record") or {}).get("found_by") or {}).get("dir")
    dates: dict[str, list[str]] = {}
    if _is_num(best) or holder:
        tol = 1e-6 * max(1.0, abs(float(best))) if _is_num(best) else 0.0
        for sub in inst.get("submissions") or []:
            if is_infeasible_sub(sub):
                continue
            value = sub.get("value")
            at_best = _is_num(best) and _is_num(value) and abs(float(value) - float(best)) <= tol
            if not at_best and not (holder and sub.get("_source_dir") == holder):
                continue
            cat = sub.get("category") or classify_submission(sub)
            if cat not in CATS:
                continue
            parsed = _parse_date(sub.get("date"))
            dates.setdefault(cat, []).append(parsed.isoformat() if parsed else "")

    out: dict[str, str] = {}
    for cat in ("quantum_hw", "quantum_sim"):
        if cat in dates:
            # An undated match pins the instance to the start of the timeline.
            out[cat] = "" if "" in dates[cat] else min(dates[cat])

    if inst.get("_classical_tier") in _MATCHED_TIERS:
        ref = inst.get("reference_solution_value")
        if _is_num(ref) and _is_num(best):
            by_reference = abs(float(ref) - float(best)) <= 1e-6 * max(1.0, abs(float(best)))
        else:
            # No numeric reference value (feasibility problems, opaque archives):
            # the reference settles the instance unless a submission holds the record.
            by_reference = bool(inst.get("reference_solution_url")) and inst.get("best_source_type") != "submission"
        classical = dates.get("classical") or []
        if by_reference or not classical or "" in classical:
            out["classical"] = ""
        else:
            out["classical"] = min(classical)
    return out


def snapshot_problem(problem_id: str, data: dict, portfolio_budget: dict | None = None) -> dict:
    """Reduce one ``build_problem`` payload to the fields the plots need.

    Pass ``portfolio_budget`` (the manifest's budget-by-assets rule) for the
    portfolio problem so its per-λ entries can be folded into data sets."""
    instances = []
    all_dates: list[str] = []
    for inst in data.get("instances") or []:
        name = str(inst.get("name") or "")
        entry = {"name": name, "vars": inst.get("vars"), "reached": _reached(inst)}
        if portfolio_budget is not None:
            entry["group"] = portfolio_canonical_base(name, portfolio_budget)
            entry["is_variant"] = bool(_LAMBDA_RE.search(name))
        instances.append(entry)
        for sub in inst.get("submissions") or []:
            parsed = _parse_date(sub.get("date"))
            if parsed:
                all_dates.append(parsed.isoformat())
    return {
        "problem_id": problem_id,
        "problem_name": data.get("name") or problem_id,
        "instances": instances,
        "first_date": min(all_dates) if all_dates else None,
        "last_date": max(all_dates) if all_dates else None,
    }


# ---------- Timeline ----------

def _units(problem: dict) -> list[dict]:
    """The countable units of one problem as ``{category: date}`` dicts: one per
    instance, except that grouped (portfolio per-λ) entries fold into one unit
    per group, matched once every λ variant is, on the latest of their dates."""
    units: list[dict] = []
    groups: dict[str, list[dict]] = {}
    for inst in problem.get("instances") or []:
        if inst.get("group"):
            groups.setdefault(inst["group"], []).append(inst)
        else:
            units.append(inst.get("reached") or {})
    for members in groups.values():
        # A budget-less alias (po_a010_t10_orig) is not a λ variant; it only
        # stands in when the data set has no variants at all.
        variants = [m for m in members if m.get("is_variant")] or members
        unit: dict[str, str] = {}
        for cat in CATS:
            dates = [(m.get("reached") or {}).get(cat) for m in variants]
            if all(d is not None for d in dates):
                unit[cat] = "" if all(d == "" for d in dates) else max(dates)
        units.append(unit)
    return units


def timeline_series(problems: list[dict]) -> dict:
    """Aggregate the snapshots into cumulative step series.

    Returns ``{"total", "start", "end", "series": {cat: {"baseline", "steps",
    "final"}}}`` where ``steps`` is ``[(date, cumulative_count, added)]`` and
    ``start``/``end`` span every dated submission (``None`` without any)."""
    total = 0
    counts: dict[str, dict[str, int]] = {c: {} for c in CATS}
    for problem in problems:
        for unit in _units(problem):
            total += 1
            for cat, when in unit.items():
                if cat in counts:
                    counts[cat][when] = counts[cat].get(when, 0) + 1

    firsts = [p["first_date"] for p in problems if p.get("first_date")]
    lasts = [p["last_date"] for p in problems if p.get("last_date")]
    start = _parse_date(min(firsts)) if firsts else None
    end = _parse_date(max(lasts)) if lasts else None

    series = {}
    for cat in CATS:
        baseline = counts[cat].get("", 0)
        cum = baseline
        steps = []
        for iso in sorted(k for k in counts[cat] if k):
            cum += counts[cat][iso]
            steps.append((date.fromisoformat(iso), cum, counts[cat][iso]))
        series[cat] = {"baseline": baseline, "steps": steps, "final": cum}
    return {"total": total, "start": start, "end": end, "series": series}


def _month_ticks(start: date, end: date) -> list[date]:
    """Month-start ticks across [start, end]: quarterly for short spans, then
    half-yearly, then yearly — always landing on January."""
    months = (end.year - start.year) * 12 + (end.month - start.month) + 1
    step = 3 if months <= 15 else 6 if months <= 48 else 12
    ticks = []
    year, month = start.year, 1
    while date(year, month, 1) <= end:
        tick = date(year, month, 1)
        if tick >= start:
            ticks.append(tick)
        month += step
        if month > 12:
            year, month = year + 1, month - 12
    return ticks


def _spread(positions: list[float], gap: float, lo: float, hi: float) -> list[float]:
    """Nudge sorted 1-D label positions apart so neighbours keep ``gap``."""
    out = list(positions)
    for _ in range(8):
        moved = False
        for i in range(len(out) - 1):
            overlap = out[i] + gap - out[i + 1]
            if overlap > 0.01:
                out[i] -= overlap / 2
                out[i + 1] += overlap / 2
                moved = True
        if not moved:
            break
    return [min(hi, max(lo, v)) for v in out]


def _timeline_svg(data: dict, variant: str) -> str:
    dims = _TIMELINE_DIMS[variant]
    w, h, m_l, m_r, m_t, m_b = (dims[k] for k in ("w", "h", "l", "r", "t", "b"))
    total, series = data["total"], data["series"]
    # Pad the time axis to whole months so the first and last steps sit clear of the frame.
    x0 = data["start"].replace(day=1)
    x1 = (data["end"].replace(day=1) + timedelta(days=32)).replace(day=1)
    span = max(1, (x1 - x0).days)

    # Log axis in instance counts. It starts just below 1 so a line at a single
    # instance clears the axis, and ends above the total so the "all instances"
    # line has room for its label.
    y_lo, y_hi = 0.7, max(10.0, total * 1.9)
    l_lo, l_hi = math.log10(y_lo), math.log10(y_hi)

    def sx(d: date) -> float:
        return m_l + (d - x0).days / span * (w - m_l - m_r)

    def sy(v: float) -> float:
        return h - m_b - (math.log10(max(v, y_lo)) - l_lo) / (l_hi - l_lo) * (h - m_t - m_b)

    parts: list[str] = []
    decade = 1
    while decade <= y_hi:
        y = sy(decade)
        parts.append(f'<line class="conv-grid" x1="{m_l}" y1="{_f1(y)}" x2="{w - m_r}" y2="{_f1(y)}" />')
        parts.append(
            f'<text class="conv-tick" x="{m_l - 6}" y="{_f1(y + 3.5)}" text-anchor="end">{decade:,}</text>'
        )
        decade *= 10
    ticks = _month_ticks(x0, x1)
    for i, tick in enumerate(ticks):
        x = sx(tick)
        label = _MONTHS[tick.month - 1]
        if tick.month == 1 or i == 0:
            label += f" {tick.year}"
        parts.append(
            f'<text class="conv-tick" x="{_f1(x)}" y="{h - m_b + 15}" text-anchor="middle">{label}</text>'
        )
        parts.append(
            f'<line class="conv-axis-line" x1="{_f1(x)}" y1="{h - m_b}" x2="{_f1(x)}" y2="{h - m_b + 4}" />'
        )
    parts.append(_axes(m_l, m_t, m_b, m_r, w, h))
    # The dates label themselves; the count axis is titled above its ticks.
    parts.append(f'<text class="conv-axis-title" x="4" y="11">Instances matched (log scale)</text>')

    # Reference level: every instance in the library.
    y_total = sy(total)
    parts.append(
        f'<line class="prog-ref" x1="{m_l}" y1="{_f1(y_total)}" x2="{w - m_r}" y2="{_f1(y_total)}" />'
        f'<text class="conv-tick" x="{m_l + 6}" y="{_f1(y_total - 5)}">All {_plural(total, "instance")}</text>'
    )

    ends: list[tuple[str, float]] = []
    x_end = sx(x1)
    for cat in CATS:
        s = series[cat]
        if not s["final"]:
            continue
        label, color = CAT_INFO[cat]
        steps = s["steps"]
        # A series with a starting level runs from the left edge; one without
        # appears at its first step (a log axis has no zero to rise from).
        if s["baseline"]:
            path, rises = f'M{_f1(sx(x0))},{_f1(sy(s["baseline"]))}', steps
        else:
            path, rises = f'M{_f1(sx(steps[0][0]))},{_f1(sy(steps[0][1]))}', steps[1:]
        for when, cum, _ in rises:
            path += f" H{_f1(sx(when))} V{_f1(sy(cum))}"
        path += f" H{_f1(x_end)}"
        parts.append(f'<path class="prog-line" d="{path}" style="stroke:{color}" />')

        marks = []
        if s["baseline"]:
            marks.append((
                sx(x0), sy(s["baseline"]),
                f'{label}: {_plural(s["baseline"], "instance")} from the start '
                "(reference solutions and undated results)",
            ))
        for when, cum, added in steps:
            marks.append((
                sx(when), sy(cum),
                f'{label}: {_plural(cum, "instance")} by {_fmt_date(when)} (+{added:,})',
            ))
        for x, y, tip in marks:
            parts.append(
                f'<g><title>{_esc(tip)}</title>'
                f'<circle class="prog-pt" cx="{_f1(x)}" cy="{_f1(y)}" r="2.6" style="fill:{color}" />'
                f'<circle class="prog-hit" cx="{_f1(x)}" cy="{_f1(y)}" r="9" /></g>'
            )
        y_end = sy(s["final"])
        parts.append(
            f'<circle class="prog-pt" cx="{_f1(x_end)}" cy="{_f1(y_end)}" r="3.4" style="fill:{color}">'
            f'<title>{_esc(f"{label}: {_plural(s["final"], "instance")} to date")}</title></circle>'
        )
        ends.append((f'{s["final"]:,}', y_end))

    # Direct value labels at the line ends, nudged apart where lines finish close.
    ends.sort(key=lambda e: e[1])
    for (text, _), y in zip(ends, _spread([e[1] for e in ends], 12, m_t + 4, h - m_b)):
        parts.append(f'<text class="prog-val" x="{_f1(x_end + 8)}" y="{_f1(y + 3.8)}">{text}</text>')

    summary = ", ".join(
        f'{CAT_INFO[c][0].lower()} {series[c]["final"]:,}' for c in CATS
    )
    aria = (
        f"Instances on which each paradigm has matched the best-known value, over time. "
        f"To date: {summary}, of {total:,} instances."
    )
    return _svg(w, h, "".join(parts), aria)


def build_timeline(problems: list[dict]) -> str:
    data = timeline_series(problems)
    if not data["total"] or data["start"] is None or not any(s["final"] for s in data["series"].values()):
        return EMPTY_HTML
    return _legend() + _variants(lambda v: _timeline_svg(data, v))


# ---------- Frontier ----------

def frontier_rows(problems: list[dict]) -> list[dict]:
    """One row per problem class: the span of instance sizes and, per paradigm,
    the largest instance it matched the best-known value on. Instances without a
    variable count cannot be placed and are left out."""
    rows = []
    for problem in problems:
        sized = [i for i in problem.get("instances") or [] if _is_num(i.get("vars")) and i["vars"] > 0]
        row = {
            "problem_id": problem["problem_id"],
            "problem_name": problem.get("problem_name") or problem["problem_id"],
            "lo": min((i["vars"] for i in sized), default=None),
            "hi": max((i["vars"] for i in sized), default=None),
            "best": {},
        }
        for cat in CATS:
            hits = [i for i in sized if cat in (i.get("reached") or {})]
            if hits:
                top = max(hits, key=lambda i: (i["vars"], i["name"]))
                row["best"][cat] = {"vars": top["vars"], "name": top["name"]}
        rows.append(row)
    return rows


def _frontier_svg(rows: list[dict], variant: str) -> str:
    dims = _FRONTIER_DIMS[variant]
    w, m_l, m_r, m_t, m_b, row_h = (dims[k] for k in ("w", "l", "r", "t", "b", "row"))
    name_above = dims["name_above"]
    h = m_t + row_h * len(rows) + m_b
    sizes = [v for r in rows for v in (r["lo"], r["hi"]) if v]
    e_lo = math.floor(math.log10(min(sizes)) + 1e-9)
    e_hi = max(e_lo + 1, math.ceil(math.log10(max(sizes)) - 1e-9))

    def sx(v: float) -> float:
        return m_l + (math.log10(v) - e_lo) / (e_hi - e_lo) * (w - m_l - m_r)

    parts: list[str] = []
    for e in range(e_lo, e_hi + 1):
        x = sx(10.0 ** e)
        parts.append(f'<line class="conv-grid" x1="{_f1(x)}" y1="{m_t}" x2="{_f1(x)}" y2="{h - m_b}" />')
        parts.append(
            f'<text class="conv-tick" x="{_f1(x)}" y="{h - m_b + 15}" text-anchor="middle">'
            f"{_fmt_decade(10.0 ** e)}</text>"
        )
    parts.append(
        f'<line class="conv-axis-line" x1="{m_l}" y1="{h - m_b}" x2="{w - m_r}" y2="{h - m_b}" />'
        f'<text class="conv-axis-title" x="{_f1((m_l + w - m_r) / 2)}" y="{h - 6}" text-anchor="middle">'
        "Number of variables (log scale)</text>"
    )

    summary = []
    for idx, row in enumerate(rows):
        top = m_t + idx * row_h
        cy = top + (row_h - 12 if name_above else row_h / 2 + 5)
        title = f'{row["problem_id"]} {row["problem_name"]}'
        if name_above:
            parts.append(f'<text class="prog-row" x="{m_l}" y="{_f1(top + 13)}">{_esc(title)}</text>')
        else:
            parts.append(
                f'<text class="prog-row" x="2" y="{_f1(cy + 3.8)}">{_esc(title)}</text>'
            )
        if not row["lo"]:
            continue
        xa, xb = sx(row["lo"]), sx(row["hi"])
        span = (
            f'{title}: instances from {row["lo"]:,} to {row["hi"]:,} variables'
            if row["hi"] != row["lo"] else f'{title}: all instances have {row["lo"]:,} variables'
        )
        parts.append(
            f'<line class="prog-track" x1="{_f1(xa)}" y1="{_f1(cy)}" x2="{_f1(xb)}" y2="{_f1(cy)}">'
            f"<title>{_esc(span)}</title></line>"
        )

        marks = [(cat, sx(row["best"][cat]["vars"]), row["best"][cat]) for cat in CATS if cat in row["best"]]
        labels: list[tuple[float, str]] = []
        for cat, x, hit in marks:
            # Markers that would sit on top of one another part vertically: the
            # classical one stays on the track, hardware moves up, simulator down.
            crowded = any(other != cat and abs(ox - x) < 9.5 for other, ox, _ in marks)
            dy = {"quantum_hw": -5, "quantum_sim": 5}.get(cat, 0) if crowded else 0
            label, color = CAT_INFO[cat]
            tip = f'{label}: largest matched instance is {hit["name"]}, {_plural(int(hit["vars"]), "variable")}'
            parts.append(
                f'<g><title>{_esc(tip)}</title>'
                f'<circle class="prog-pt" cx="{_f1(x)}" cy="{_f1(cy + dy)}" r="4.5" style="fill:{color}" />'
                f'<circle class="prog-hit" cx="{_f1(x)}" cy="{_f1(cy + dy)}" r="10" /></g>'
            )
            text = _fmt_compact(hit["vars"])
            if not any(abs(lx - x) < 0.05 and lt == text for lx, lt in labels):
                labels.append((x, text))
        # Value labels above the track, spread apart where markers sit close.
        labels.sort()
        widths = [5.6 * len(t) + 2 for _, t in labels]
        xs = [x for x, _ in labels]
        for _ in range(8):
            for i in range(len(xs) - 1):
                overlap = (xs[i] + widths[i] / 2 + 3) - (xs[i + 1] - widths[i + 1] / 2)
                if overlap > 0.01:
                    xs[i] -= overlap / 2
                    xs[i + 1] += overlap / 2
        for (_, text), x, width in zip(labels, xs, widths):
            x = min(w - 2 - width / 2, max(m_l - 6 + width / 2, x))
            parts.append(
                f'<text class="prog-val" x="{_f1(x)}" y="{_f1(cy - 11)}" text-anchor="middle">{text}</text>'
            )
        reach = ", ".join(
            f'{CAT_INFO[c][0].lower()} {row["best"][c]["vars"]:,}' for c in CATS if c in row["best"]
        )
        summary.append(f'{row["problem_name"]}: {reach or "no matched instance"}')

    aria = (
        "Largest instance, in variables, on which each paradigm has matched the best-known value. "
        + "; ".join(summary) + "."
    )
    return _svg(w, h, "".join(parts), aria)


def build_frontier(problems: list[dict]) -> str:
    rows = frontier_rows(problems)
    if not any(r["lo"] for r in rows):
        return EMPTY_HTML
    track_key = (
        '<span class="conv-leg"><span class="prog-key-track"></span>'
        "Range of instance sizes</span>"
    )
    return _legend(track_key) + _variants(lambda v: _frontier_svg(rows, v))


def build_progress(problems: list[dict]) -> dict:
    """``{"timeline": html, "frontier": html}`` for the home page."""
    return {"timeline": build_timeline(problems), "frontier": build_frontier(problems)}
