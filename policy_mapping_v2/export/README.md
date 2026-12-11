# `export/`

Stage 8: workbook copies and export schema.

Stage 8 helpers. The workbook itself is written by `core/excel_writer.py` and checked by `core/export_validator.py`.

| File | Lines | Purpose |
|---|---:|---|
| [`deliverables.py`](deliverables.py) | 93 | Verified, discoverable workbook copies; immutable attempt artifacts stay put. |
| [`description_cleanup.py`](description_cleanup.py) | 120 | Strip leaked status notices and editorial prefixes from exported descriptions. |
| [`export_schema.py`](export_schema.py) | 16 | Output schema for the controlled workflow's classification status. |
| [`proposal_export.py`](proposal_export.py) | 163 | Create a supplemental workbook from already saved, status-only exclusions. |
| [`secondary_rows.py`](secondary_rows.py) | 21 | Policy Action rows with the general-v1 second Roadmap linkage. |
