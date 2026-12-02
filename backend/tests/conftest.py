"""Tests run against fixed fixture personas, never the generated real-figure roster (offline, deterministic)."""
import os
from pathlib import Path

os.environ.setdefault("PERSONALITIES_PATH", str(Path(__file__).parent / "fixtures" / "test_personas.json"))
