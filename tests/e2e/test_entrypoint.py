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


def test_ac09_15_log_level_env_sends_logs_to_stderr_only(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    executable = Path(sys.executable).parent / "taxa"

    def run_with(level: str | None) -> subprocess.CompletedProcess[str]:
        env = {**os.environ, "TAXA_DATA_DIR": str(data_dir)}
        env.pop("TAXA_LOG_LEVEL", None)
        if level is not None:
            env["TAXA_LOG_LEVEL"] = level
        return subprocess.run(
            [str(executable), "import", str(FIXTURE)],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )

    quiet = run_with(None)
    verbose = run_with("info")
    invalid = run_with("loud")

    assert quiet.returncode == 0 and quiet.stderr == ""
    assert "import finished: 0 new, 5 duplicate, 0 failed" in verbose.stderr
    assert "INFO" not in verbose.stdout and "Total:" in verbose.stdout
    assert invalid.stderr == ""  # unknown level falls back to the CLI default (WARNING)
