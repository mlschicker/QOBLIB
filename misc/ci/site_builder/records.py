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
"""The best-known records table: ``NN-problem/solutions/records.csv``.

One row per instance with its best-known value and who is credited with it. It
is written by ``misc/ci/update_bkv.py`` and is the machine-readable source for
everything that needs the current best-known values: the updater itself on its
next run, the pull-request check and the ``solutions/README.md`` table, which is
rendered from it. Readers use this table instead of parsing solution files or the
README.

Columns:
  instance      instance name
  value         best-known objective; empty for pure-feasibility problems
  status        optimal | best_known | solved | open
  source        the first submission folder that reached ``value``, or ``reference``
  date          that submission's Date (YYYY-MM-DD); empty for ``reference``
  faster        later submissions that reached ``value`` with a reported Time to
                Solution below every earlier one, oldest first, separated by ``;``
                (the last one is the fastest)
  proved_by     the first submission whose Optimality Bound proves ``value``
                optimal, or ``reference`` for a curated optimum; empty if unproven
  proof         ``solution`` (the prover also reached ``value``) or ``bound`` (it
                only reported the bound); empty for ``reference``
  bound         the tightest Optimality Bound reported for the instance (equal to
                ``value`` when proven); bounds are claims and are not checked
  bound_source  the first submission that reported ``bound``, or ``reference``
"""

from __future__ import annotations

import csv
import io
from pathlib import Path

COLUMNS = ("instance", "value", "status", "source", "date",
           "faster", "proved_by", "proof", "bound", "bound_source")
FILE_NAME = "records.csv"
REFERENCE = "reference"


def records_path(problem_dir: Path) -> Path:
    return problem_dir / "solutions" / FILE_NAME


def fmt_value(value: float | None) -> str:
    """Render an objective compactly: integers without a trailing ``.0``."""
    if value is None:
        return ""
    if abs(value - round(value)) < 1e-9:
        return str(int(round(value)))
    return repr(value)


def _parse_value(text: str) -> float | None:
    text = (text or "").strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def load_records(problem_dir: Path) -> dict[str, dict]:
    """``{instance: {value, status, source, date}}``; empty if there is no table yet."""
    path = records_path(problem_dir)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return {}
    records: dict[str, dict] = {}
    for row in csv.DictReader(io.StringIO(text)):
        inst = (row.get("instance") or "").strip()
        if not inst:
            continue
        records[inst] = {
            "value": _parse_value(row.get("value", "")),
            "status": (row.get("status") or "").strip() or "best_known",
            "source": (row.get("source") or "").strip() or REFERENCE,
            "date": (row.get("date") or "").strip(),
            "faster": [f for f in (row.get("faster") or "").split(";") if f.strip()],
            "proved_by": (row.get("proved_by") or "").strip(),
            "proof": (row.get("proof") or "").strip(),
            "bound": _parse_value(row.get("bound", "")),
            "bound_source": (row.get("bound_source") or "").strip(),
        }
    return records


def render_records(records: dict[str, dict]) -> str:
    """The CSV text for ``records`` (rows sorted by instance name)."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(COLUMNS)
    for inst in sorted(records):
        rec = records[inst]
        writer.writerow([
            inst,
            fmt_value(rec.get("value")),
            rec.get("status") or "best_known",
            rec.get("source") or REFERENCE,
            rec.get("date") or "",
            ";".join(rec.get("faster") or ()),
            rec.get("proved_by") or "",
            rec.get("proof") or "",
            fmt_value(rec.get("bound")),
            rec.get("bound_source") or "",
        ])
    return buf.getvalue()
