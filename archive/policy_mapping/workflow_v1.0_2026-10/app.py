"""Compatibility entry point: v1.0 by default, or selected environment version."""
import runpy
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from policy_mapping_workflow import VERSION
runpy.run_path(str(Path(__file__).parent / VERSION / "app.py"),run_name="__main__")
