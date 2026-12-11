# `extraction/local_ocr/`

RapidOCR engine and layout helpers used by Docling text repair (from the archived local PDF extraction tool).

| File | Lines | Purpose |
|---|---:|---|
| [`chart_geometry.py`](chart_geometry.py) | 81 | Associate explicitly printed bar values with labels using measured source geometry. |
| [`ocr.py`](ocr.py) | 55 | Spatial RapidOCR, with locally provisioned model files and no implicit downloads. |
| [`preparation.py`](preparation.py) | 315 | Measured PDF/OCR evidence. Full-page scans are recognized exactly once. |
| [`storage.py`](storage.py) | 38 | Atomic, portable persistence and source fingerprints. |
