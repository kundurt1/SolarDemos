from pathlib import Path

import pandas as pd
import pytest

from decode import cli

CAPTURE_PATH = Path(__file__).resolve().parent.parent / "data" / "captures" / "run_01.asc"


def test_synthetic_tail_and_stats_smoke(capsys: pytest.CaptureFixture[str]) -> None:
    rc = cli.main(["--source", "synthetic", "--duration", "2", "--seed", "1", "--tail", "--stats"])

    assert rc == 0
    out = capsys.readouterr().out
    assert "pack_temp_c" in out or "rpm" in out  # some signal got tailed
    assert "unknown IDs" in out
    assert "decode errors" in out


def test_synthetic_writes_parquet(tmp_path: Path) -> None:
    out_path = tmp_path / "run.parquet"

    rc = cli.main(
        ["--source", "synthetic", "--duration", "2", "--seed", "1", "--out", str(out_path)]
    )

    assert rc == 0
    assert out_path.exists()
    df = pd.read_parquet(out_path)
    assert len(df) > 0
    assert set(df.columns) == {"timestamp", "message", "signal", "value", "unit"}


def test_logfile_replay_smoke(capsys: pytest.CaptureFixture[str]) -> None:
    rc = cli.main(["--source", "logfile", "--path", str(CAPTURE_PATH), "--stats"])

    assert rc == 0
    out = capsys.readouterr().out
    assert "frames:" in out


def test_logfile_requires_path() -> None:
    with pytest.raises(SystemExit):
        cli.main(["--source", "logfile"])
