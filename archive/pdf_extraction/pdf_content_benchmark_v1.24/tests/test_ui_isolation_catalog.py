import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest

from pdf_content_benchmark.catalog import load_catalog, refresh_catalog, unknown_model

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "pdf_content_benchmark" / "app.py"


def test_standalone_ui_and_required_controls(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY",raising=False)
    app = AppTest.from_file(str(APP)).run(timeout=20)
    assert not app.exception,[e.message for e in app.exception]
    assert app.title[0].value == "PDF content extraction benchmark"
    assert next(b for b in app.button if b.label == "Run Content Extraction Benchmark").disabled
    assert any(b.label == "Refresh verified pricing and capabilities" for b in app.button)
    assert next(c for c in app.checkbox if c.label == "Enable separately labelled chart value estimates").value is False


def test_repeated_models_have_independent_supported_settings(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY",raising=False)
    app = AppTest.from_file(str(APP))
    app.session_state["pdf_content_catalog"] = {"models":[{**unknown_model("offline"),"reasoning_efforts":["low","high"]}]}
    app.run(timeout=20)
    next(b for b in app.button if b.label == "Add model run").click().run(timeout=20)
    next(s for s in app.selectbox if s.label == "Reasoning effort · Run 1").select("low")
    next(s for s in app.selectbox if s.label == "Reasoning effort · Run 2").select("high")
    app.run(timeout=20)
    assert not app.exception
    assert [s.value for s in app.selectbox if s.label.startswith("Reasoning effort")] == ["low","high"]


def test_page_inspection_downloads_and_review(benchmark_run, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY",raising=False)
    app = AppTest.from_file(str(APP))
    app.session_state["pdf_content_run"] = benchmark_run
    app.run(timeout=20)
    assert not app.exception,[e.message for e in app.exception]
    assert len(app.get("download_button")) == 6
    next(s for s in app.selectbox if s.label == "Actual PDF page to inspect").select(3).run(timeout=20)
    assert any("PDF page 3" in code.value for code in app.code)
    next(b for b in app.button if b.label == "Save human review").click().run(timeout=20)
    assert not app.exception and any("Human review saved" in s.value for s in app.success)


def test_catalog_refresh_uses_separate_cache_and_verifies_explicitly(tmp_path):
    client = SimpleNamespace(models=SimpleNamespace(list=lambda:[SimpleNamespace(id="offline")]))
    path = tmp_path / "catalog.json"
    catalog = refresh_catalog(client,path=path)
    assert catalog["models"][0]["model_id"] == "offline"
    assert catalog["models"][0]["pricing"]["status"] != "verified"
    assert load_catalog(path)["models"] == catalog["models"]
    source = """offline Model
Text tokens
Per 1M tokens
Input
$2
Cached input
$0.2
Output
$8
Modalities
Image
Input only
Features
Structured outputs
Supported
"""
    catalog = refresh_catalog(client,path=path,verify_pricing=True,fetcher=lambda url:source)
    assert catalog["models"][0]["pricing"]["status"] == "verified"
    assert catalog["models"][0]["documentation_sha256"]
    assert (tmp_path / "sources").is_dir()


@pytest.mark.parametrize("cached_config",[False,True])
def test_new_app_does_not_load_policy_agents_and_all_three_apps_start(cached_config):
    script = '''
from pathlib import Path
import sys
root=Path(sys.argv[1])
sys.path.insert(0,str(root))
sys.path.insert(0,str(root/'pdf_content_benchmark'))
if sys.argv[2]=='True':
    import config
from streamlit.testing.v1 import AppTest
new=AppTest.from_file(str(root/'pdf_content_benchmark/app.py')).run(timeout=20)
assert not new.exception,[e.message for e in new.exception]
assert not any(n.startswith('agents.') for n in sys.modules)
assert 'knowledge_loader' not in sys.modules
old=AppTest.from_file(str(root/'model_extraction_benchmark/app.py')).run(timeout=20)
assert not old.exception,[e.message for e in old.exception]
production=AppTest.from_file(str(root/'app.py')).run(timeout=20)
assert not production.exception,[e.message for e in production.exception]
import config
assert Path(config.__file__).resolve()==root/'config.py'
'''
    env = dict(os.environ,PYTHONDONTWRITEBYTECODE="1")
    env.pop("OPENAI_API_KEY",None)
    result = subprocess.run([sys.executable,"-c",script,str(ROOT),str(cached_config)],cwd=ROOT,
        env=env,capture_output=True,text=True,timeout=60)
    assert result.returncode == 0,result.stdout+result.stderr
