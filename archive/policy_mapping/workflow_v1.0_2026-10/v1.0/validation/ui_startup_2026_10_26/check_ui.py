"""Exercise real history/catalog loading and country edits without API calls."""
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
import pandas  # Warm dependency imports before measuring interactive reruns.
import streamlit as st
from streamlit.testing.v1 import AppTest
from policy_mapping_workflow import controller, catalog

for name in ('OPENAI_API_KEY', 'ANTHROPIC_API_KEY', 'CLAUDE_API_KEY'):
    os.environ.pop(name, None)
st.secrets = {}
def receipts_forbidden(*_):
    raise AssertionError('Starting or editing an upload must not read saved API receipts')
controller._calls = receipts_forbidden
reads = []
load = catalog.load_catalog
def counted_load(provider):
    reads.append(provider)
    return load(provider)
catalog.load_catalog = counted_load

start = time.perf_counter()
history = controller.list_runs()
history_seconds = time.perf_counter() - start
app = AppTest.from_file(str(ROOT / 'policy_mapping_workflow/app.py'))
start = time.perf_counter()
app.run(timeout=45)
startup_seconds = time.perf_counter() - start
assert not app.exception, [item.message for item in app.exception]
country = next(item for item in app.text_input if item.label == 'Country for this workflow')
start = time.perf_counter()
country.input('Ethiopia').run(timeout=45)
country_seconds = time.perf_counter() - start
assert not app.exception, [item.message for item in app.exception]
assert reads == ['openai'], reads
assert next(item for item in app.text_input if item.label == 'Country for this workflow').value == 'Ethiopia'
assert len(app.get('file_uploader')) == 1
assert any(item.label == 'Create controlled workflow' for item in app.button)
report = {'saved_workflows': len(history), 'history_seconds': round(history_seconds, 4),
          'startup_after_dependency_imports_seconds': round(startup_seconds, 4),
          'country_rerun_seconds': round(country_seconds, 4), 'catalog_reads': reads,
          'upload_controls_visible': True, 'historical_receipt_reads': 0, 'model_api_calls': 0}
Path(__file__).with_name('verification.json').write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps(report), flush=True)
