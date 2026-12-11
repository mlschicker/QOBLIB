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
"""Tests for generate_readmes.py: instance READMEs are written from the CSV."""

from __future__ import annotations

import contextlib
import csv
import io
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "misc" / "ci"))

import generate_readmes  # noqa: E402
from check_submission import REQUIRED_COLUMNS, render_readme  # noqa: E402


def _csv(path: Path, inst: str, runtime: str = "10", bom: bool = False) -> list[dict]:
    row = {col: "N/A" for col in REQUIRED_COLUMNS}
    row.update({"Problem": inst, "Submitter": "Jane Doe", "Total Runtime": runtime})
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=REQUIRED_COLUMNS)
    writer.writeheader()
    writer.writerow(row)
    path.write_text(("﻿" if bom else "") + buf.getvalue(), encoding="utf-8")
    return [row]


class GenerateReadmesTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()
        self.sub = self.root / "08-network" / "submissions" / "20260101_X_Doe"
        self.inst = self.sub / "group" / "network05"
        self.inst.mkdir(parents=True)
        self.rows = _csv(self.inst / "network05_summary.csv", "network05", bom=True)
        (self.sub / "README.md").write_text("# My method\n\n## AI disclosure\n\nnone\n", encoding="utf-8")
        # A CSV in the submission root that is not an instance summary (cf. 09-routing).
        _csv(self.sub / "campaign_summary.csv", "campaign")

    def _main(self, *args: str) -> tuple[int, str]:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = generate_readmes.main(["--root", str(self.root), *args])
        return rc, buf.getvalue()

    def test_writes_missing_and_stale_readmes_and_is_stable(self) -> None:
        rc, out = self._main("--check")
        self.assertEqual(rc, 1)
        self.assertIn("1 instance README(s) out of date", out)
        self.assertFalse((self.inst / "README.md").exists())

        rc, _ = self._main()
        self.assertEqual(rc, 0)
        self.assertEqual((self.inst / "README.md").read_text(encoding="utf-8"),
                         render_readme("network05", self.rows))
        self.assertEqual(self._main("--check")[0], 0)

        # Editing the CSV makes the README stale again.
        _csv(self.inst / "network05_summary.csv", "network05", runtime="11")
        self.assertEqual(self._main("--check")[0], 1)
        self._main()
        self.assertIn("| Total Runtime | 11 |", (self.inst / "README.md").read_text(encoding="utf-8"))

    def test_submission_root_readme_is_never_touched(self) -> None:
        before = (self.sub / "README.md").read_text(encoding="utf-8")
        self._main()
        self.assertEqual((self.sub / "README.md").read_text(encoding="utf-8"), before)
        self.assertEqual(generate_readmes.instance_dirs(self.sub), [self.inst])

    def test_bom_does_not_reach_the_readme(self) -> None:
        self._main()
        self.assertNotIn("﻿", (self.inst / "README.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
