from pathlib import Path

import pytest

from dbc import parser

DBC_PATH = Path(__file__).resolve().parent.parent / "dbc" / "solarcar.dbc"


@pytest.fixture(scope="session")
def db() -> parser.Database:
    return parser.load(DBC_PATH)
