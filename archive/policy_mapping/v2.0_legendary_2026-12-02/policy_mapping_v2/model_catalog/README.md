# `model_catalog/`

Model catalogue, pricing estimates and run-folder helpers used by the workflow.

Model catalogue, pricing estimates and the run-folder naming used by the controller.

| File | Lines | Purpose |
|---|---:|---|
| [`catalog.py`](catalog.py) | 296 | Account model discovery and conservative parsing of official OpenAI documentation. |
| [`config.py`](config.py) | 35 | Run-scoped benchmark configuration; no mutation of production configuration. |
| [`storage.py`](storage.py) | 60 | Atomic local persistence and reconstructable code provenance. |
