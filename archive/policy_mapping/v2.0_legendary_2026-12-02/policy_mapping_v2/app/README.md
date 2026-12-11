# `app/`

Streamlit console and launcher.

Opened by `python -m policy_mapping_v2`. `launch.py` starts Streamlit on port 8505 and `console.py` is the page itself.

| File | Lines | Purpose |
|---|---:|---|
| [`console.py`](console.py) | 1209 | Independent control console from PDF upload to FAO policy mapping. |
| [`launch.py`](launch.py) | 48 | Open the standalone workflow UI, reusing an already healthy instance. |
| [`progress_ui.py`](progress_ui.py) | 120 | All-stage overview and bounded page tiles, with documents kept separate. |
