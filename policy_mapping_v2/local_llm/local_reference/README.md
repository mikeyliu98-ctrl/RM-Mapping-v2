# `local_llm/local_reference/`

Small-context llama.cpp client that organises Docling prose by source ID; never edits wording or numbers.

| File | Lines | Purpose |
|---|---:|---|
| [`client.py`](client.py) | 214 | Small-context llama.cpp client. Never contacts a cloud provider or follows redirects. |
| [`exports.py`](exports.py) | 127 | Faithful readable views and structured cell exports; JSON remains authoritative. |
| [`storage.py`](storage.py) | 43 | Atomic, portable persistence and source fingerprints. |
