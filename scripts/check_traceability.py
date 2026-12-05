"""Fail if an acceptance criterion in specs/*.md is not referenced by any test.

A criterion is a line containing `AC-NN.M`; lines also containing `[planned]` are skipped
(criteria for slices not built yet). A test references it by containing the
same id in its name (`ac05_3`, `AC05_3`) or text (`AC-05.3`).
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC_AC = re.compile(r"\bAC-(\d{2})\.(\d+)\b")
TEST_AC = re.compile(r"AC[-_]?(\d{2})[._](\d+)", re.IGNORECASE)


def spec_criteria() -> set[tuple[str, str]]:
    found: set[tuple[str, str]] = set()
    for spec in sorted((ROOT / "specs").glob("*.md")):
        for line in spec.read_text(encoding="utf-8").splitlines():
            if "[planned]" in line:
                continue
            for match in SPEC_AC.finditer(line):
                found.add((match.group(1), match.group(2)))
    return found


def tested_criteria() -> set[tuple[str, str]]:
    found: set[tuple[str, str]] = set()
    for test_file in (ROOT / "tests").rglob("*.py"):
        for match in TEST_AC.finditer(test_file.read_text(encoding="utf-8")):
            found.add((match.group(1), match.group(2)))
    return found


def main() -> int:
    missing = sorted(spec_criteria() - tested_criteria(), key=lambda t: (t[0], int(t[1])))
    if missing:
        print("Acceptance criteria without a test:")
        for spec_no, ac_no in missing:
            print(f"  AC-{spec_no}.{ac_no}")
        return 1
    print("All acceptance criteria are covered by tests.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
