# Consistency audit

The deterministic package audit verifies:

- hashes for the Methodological Note v2.1, all five Rules v2.6 DOCX files and
  the authoritative Roadmap workbook;
- presence of page-coverage, matching, controlled-terminology, omission and
  enhanced zero-row controls in the five executable rule texts;
- the 129-action normalized Roadmap inventory;
- the exact 13-column Action and 20-column Target workbook contracts;
- system-log sheet contracts, chronological event IDs, payload-part hashes,
  Excel cell limits and secret redaction through automated tests;
- absence of bundled secrets, caches and standalone font files;
- Python syntax and the complete offline test suite.

Run:

    PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/audit_package.py --run-tests

This audit does not replace a live OpenAI API acceptance run with representative
documents and the deployment account’s enabled models.
