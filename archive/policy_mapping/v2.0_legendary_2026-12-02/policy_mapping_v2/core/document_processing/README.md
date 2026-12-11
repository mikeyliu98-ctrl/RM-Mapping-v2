# `core/document_processing/`

Document-isolation, parsing, chunking, and audit helpers.

| File | Lines | Purpose |
|---|---:|---|
| [`audit.py`](audit.py) | 41 | Audit-report serialization and coverage CSV generation. |
| [`chunking.py`](chunking.py) | 119 | Deterministic controlled chunking with primary-unit coverage assertions. |
| [`manifest.py`](manifest.py) | 148 | Pre-extraction corpus lock and no-drop document state machine. |
| [`payloads.py`](payloads.py) | 130 | Build model inputs containing only one document's controlled chunk. |
| [`readers.py`](readers.py) | 180 | Create one authoritative review unit per rendered PDF page. |
| [`workspace.py`](workspace.py) | 51 | Per-document sandbox workspaces. |
