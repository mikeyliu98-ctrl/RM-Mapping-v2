# `local_llm/`

Optional local llama.cpp organizer and local-provider client.

Optional. `local_setup.py` downloads and verifies the pinned GGUF model and llama.cpp runtime listed in `local-model.md`, then starts a loopback server. `models/` and `runtime/` hold the downloaded files.

| File | Lines | Purpose |
|---|---:|---|
| [`client.py`](client.py) | 183 | Loopback llama.cpp transport for the shared five-agent policy workflow. |
| [`local_setup.py`](local_setup.py) | 329 | Verify/download version-local LLM assets and start a loopback llama.cpp server. |

Data files: [`local-model.md`](local-model.md), [`storage-upgrade.json`](storage-upgrade.json)

Subfolders: [`local_reference/`](local_reference/README.md) — Small-context llama.cpp client that organises Docling prose by source ID; never edits wording or numbers.
