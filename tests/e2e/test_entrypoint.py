from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

FIXTURE = Path(__file__).parent.parent / "fixtures" / "sparkasse_synthetic.csv"


def run(args: list[str], data_dir: Path) -> subprocess.CompletedProcess[str]:
    executable = Path(sys.executable).parent / "taxa"
    env = {**os.environ, "TAXA_DATA_DIR": str(data_dir)}
    return subprocess.run(
        [str(executable), *args], capture_output=True, text=True, env=env, check=False
    )


def test_ac09_7_installed_entrypoint_uses_env_data_dir(tmp_path: Path) -> None:
    data_dir = tmp_path / "custom-data"

    imported = run(["import", str(FIXTURE)], data_dir)
    summary = run(["summarize", "--year", "2025"], data_dir)

    assert imported.returncode == 0, imported.stderr
    assert summary.returncode == 0, summary.stderr
    assert (data_dir / "exports" / "summary-2025.csv").is_file()
    assert (
        "Not tax advice" in run(["--help"], data_dir).stdout
        or "not tax advice" in run(["--help"], data_dir).stdout.lower()
    )
