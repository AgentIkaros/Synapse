"""Compatibility test entry point: python -I -B test_uiux.py."""
import runpy
from pathlib import Path

if __name__ == "__main__":
    runpy.run_path(str(Path(__file__).resolve().parent / "tests/test_uiux.py"), run_name="__main__")
