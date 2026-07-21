from pathlib import Path

from dbc.parser import Database
from decode.decoder import decode_frame
from sources.logfile_source import LogfileSource
from sources.synthetic_source import SyntheticSource

CAPTURE_PATH = Path(__file__).resolve().parent.parent / "data" / "captures" / "run_01.asc"


def test_synthetic_source_is_deterministic_under_a_seed(db: Database) -> None:
    frames_a = list(SyntheticSource(db, duration=2.0, seed=7).frames())
    frames_b = list(SyntheticSource(db, duration=2.0, seed=7).frames())

    assert len(frames_a) == len(frames_b)
    for fa, fb in zip(frames_a, frames_b, strict=True):
        assert fa == fb


def test_synthetic_source_differs_with_a_different_seed(db: Database) -> None:
    frames_a = list(SyntheticSource(db, duration=2.0, seed=1).frames())
    frames_b = list(SyntheticSource(db, duration=2.0, seed=2).frames())

    assert [f.data for f in frames_a] != [f.data for f in frames_b]


def test_synthetic_source_includes_unknown_ids(db: Database) -> None:
    frames = list(SyntheticSource(db, duration=10.0, seed=0).frames())
    unknown = [f for f in frames if db.get(f.arbitration_id) is None]
    assert len(unknown) > 0


def test_synthetic_source_timestamps_are_monotonic_non_decreasing(db: Database) -> None:
    frames = list(SyntheticSource(db, duration=3.0, seed=0).frames())
    timestamps = [f.timestamp for f in frames]
    assert timestamps == sorted(timestamps)


def test_synthetic_frames_all_decode_or_are_known_unknown(db: Database) -> None:
    frames = list(SyntheticSource(db, duration=2.0, seed=3).frames())
    for frame in frames:
        decoded = decode_frame(frame, db)
        if db.get(frame.arbitration_id) is not None:
            assert decoded is not None
            for signal in decoded.signals:
                assert signal.timestamp == frame.timestamp


def test_logfile_source_reads_committed_capture(db: Database) -> None:
    assert CAPTURE_PATH.exists(), "data/captures/run_01.asc must be committed"
    frames = list(LogfileSource(CAPTURE_PATH).frames())
    assert len(frames) > 0

    decoded_count = 0
    unknown_count = 0
    for frame in frames:
        decoded = decode_frame(frame, db)
        if decoded is None:
            unknown_count += 1
        else:
            decoded_count += 1
    assert decoded_count > 0
    assert unknown_count > 0  # the capture deliberately includes unmodeled IDs
