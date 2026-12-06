"""Tests run against fixed fixture personas, never the generated real-figure roster (offline, deterministic)."""
import os
from pathlib import Path
import pytest

os.environ.setdefault("PERSONALITIES_PATH", str(Path(__file__).parent / "fixtures" / "test_personas.json"))


@pytest.fixture(autouse=True)
def offline_model_by_default(monkeypatch):
    # Never spend API quota merely by running the test suite.
    monkeypatch.setenv('MODEL_PROVIDER', 'mock')
