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
generate_readmes.py: write every instance README.md from its summary CSV.

An instance directory ``<instance>/`` of a submission holds
``<instance>_summary.csv``. Its ``README.md`` is generated from that CSV and
overwritten completely, so it never drifts from the data. Free text about a
submission belongs in the README.md at the submission root, which this script
never touches.

The update-bkv workflow runs this on ``main`` after every merge that touches a
submission and commits the result.

Usage:
  qoblib-generate-readmes [--root .] [--check] [submission_root ...]

  --check          Write nothing; exit 1 if a README.md is missing or out of date.
  submission_root  Restrict to these submission folders (default: all).
"""

from __future__ import annotations

import argparse
import csv
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from check_submission import render_readme  # noqa: E402

SUMMARY_SUFFIX = "_summary.csv"


def submission_roots(root: Path) -> list[Path]:
    return sorted(p for p in root.glob("[0-9][0-9]-*/submissions/*") if p.is_dir())


def instance_dirs(submission_root: Path) -> list[Path]:
    """Directories ``<instance>/`` below ``submission_root`` holding ``<instance>_summary.csv``.

    The submission root itself is never an instance directory: its README.md is
    written by the submitter.
    """
    found = []
    for summary in sorted(submission_root.rglob("*" + SUMMARY_SUFFIX)):
        inst_dir = summary.parent
        if (summary.is_file() and inst_dir != submission_root
                and summary.name == inst_dir.name + SUMMARY_SUFFIX):
            found.append(inst_dir)
    return found


def expected_readme(inst_dir: Path) -> str | None:
    """The README.md text for ``inst_dir``; None if its CSV has no data row."""
    text = (inst_dir / (inst_dir.name + SUMMARY_SUFFIX)).read_text(encoding="utf-8-sig")
    rows = list(csv.DictReader(io.StringIO(text)))
    return render_readme(inst_dir.name, rows) if rows else None


def generate(roots: list[Path], write: bool) -> list[Path]:
    """Return the README.md files that are (or were) missing or out of date."""
    stale = []
    for sroot in roots:
        for inst_dir in instance_dirs(sroot):
            want = expected_readme(inst_dir)
            if want is None:
                continue
            readme = inst_dir / "README.md"
            have = readme.read_text(encoding="utf-8") if readme.is_file() else None
            if have != want:
                stale.append(readme)
                if write:
                    readme.write_text(want, encoding="utf-8")
    return stale


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write every instance README.md from its summary CSV.")
    parser.add_argument("--root", type=Path, default=Path("."), help="Repository root (default: .).")
    parser.add_argument("--check", action="store_true",
                        help="Write nothing; exit 1 if a README.md is missing or out of date.")
    parser.add_argument("submissions", nargs="*", type=Path,
                        help="Submission folders to process (default: all).")
    args = parser.parse_args(argv)

    root = args.root.resolve()
    roots = [p.resolve() for p in args.submissions] if args.submissions else submission_roots(root)
    stale = generate(roots, write=not args.check)

    if not stale:
        print("Instance READMEs are up to date.")
        return 0
    verb = "out of date" if args.check else "written"
    print(f"{len(stale)} instance README(s) {verb}:")
    for path in stale:
        print(f"  {path.relative_to(root) if path.is_relative_to(root) else path}")
    return 1 if args.check else 0


if __name__ == "__main__":
    raise SystemExit(main())
