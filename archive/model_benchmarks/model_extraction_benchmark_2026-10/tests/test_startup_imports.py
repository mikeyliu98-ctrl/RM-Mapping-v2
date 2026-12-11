"""Exercise startup in a fresh process so existing imports cannot hide collisions."""

import os
from pathlib import Path
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[2]

STARTUP_SCRIPT = """
from pathlib import Path
import sys

root = Path(sys.argv[1])
benchmark = root / "model_extraction_benchmark"
# Match Streamlit bootstrap: app directory first, project root already present.
sys.path.insert(0, str(root))
sys.path.insert(0, str(benchmark))
if sys.argv[2] == "cached":
    import config
    assert Path(config.__file__).resolve() == benchmark / "config.py"

from streamlit.testing.v1 import AppTest

app = AppTest.from_file(str(benchmark / "app.py")).run(timeout=20)
assert not app.exception, [error.message for error in app.exception]
assert app.title[0].value == "Model extraction benchmark"

import config
import knowledge_loader
from model_extraction_benchmark import config as benchmark_config

assert Path(config.__file__).resolve() == root / "config.py"
assert Path(benchmark_config.__file__).resolve() == benchmark / "config.py"
assert config is not benchmark_config
assert knowledge_loader.build_instructions("action_extraction")

app.run(timeout=20)
assert not app.exception, [error.message for error in app.exception]
assert sys.modules["config"] is config
"""


@pytest.mark.parametrize("initial_config", ["cold", "cached"])
def test_streamlit_startup_resolves_production_config(initial_config):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    env.pop("OPENAI_API_KEY", None)
    result = subprocess.run(
        [sys.executable, "-c", STARTUP_SCRIPT, str(ROOT), initial_config],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
