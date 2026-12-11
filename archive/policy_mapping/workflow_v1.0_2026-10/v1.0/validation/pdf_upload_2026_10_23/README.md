# Integrated PDF upload workflow validation

Validated on 23 October 2026. The Roadmap console now starts from raw PDF uploads or saved content extraction and runs all stages through one durable controller. The standalone PDF application, model benchmark and production pipeline retain their behavior.

## Verification

- **125 workflow tests passed**: the full workflow suite plus the two final resume/integrity cases. This includes upload defaults, local creation, cost-dialog authorization, source hashing, native extraction, model-call logging, Claude Messages, request/spending guards, partial batches, all-failed diagnostic export, separate page inventories, stage dependencies, pause/resume and stale-output invalidation.
- **1,678 existing application tests passed**: production 88, model benchmark 79, PDF content benchmark 1,511. Total distinct checks: **1,803**.
- Both running local applications returned HTTP 200 and `ok`: PDF content extraction on 8503 and Roadmap workflow on 8504.
- A fresh console AppTest opened the new-upload URL with no exceptions, the PDF uploader visible, upload mode selected and credential fields masked/empty. API keys were removed from the test environment and Streamlit secrets replaced with an empty mapping.

The tests made **zero real model requests** and incurred **zero actual API charges**. Scripted response tests verify software behavior and provenance, not live model accuracy or production throughput at 200 documents.

## Reviewable output

[Offline verification JSON](offline-demo/verification.json) links to a complete run, original synthetic PDFs, extracted JSON/Markdown, analytical workbook, full logbook, raw requests/responses and delivery ZIP. Two PDFs pass through the real local content engine and Python assembly, then the real policy agents/controller/matching/precision/closure/reconciliation/export with a scripted SDK. The final workbook contains one Action and one Target; reconciliation passes. There are ten simulated policy API calls and no content API calls because both synthetic PDFs have reliable plain text. A separate test forces the content model route and checks its physical requests and reported usage in the shared logbook/cost summary.

Regenerate the output without network or paid requests:

```sh
.venv/bin/python policy_mapping_workflow/validation/validate_pdf_upload.py
```

The deterministic fixture constrains Roadmap retrieval to the complete authoritative 0A record. Simulated token usage and estimated fixture costs are labelled in verification JSON and are not actual charges.

## Controls exercised

Creation validates/freezes uploads without rendering, OCR or paid calls. PDF processing uses the existing efficient extraction engine with native-text priority and selective audits. Preparation, model and audit pools are shared across documents. The UI cost popup must be confirmed before a PDF-stage launch; the consent references the frozen configuration in the durable journal. A stage can pause after extraction, then import its hash-verified outputs and continue to analysis. Failed siblings preserve actual-page inventories and cannot be reported as documents with no policy content. Successfully completed siblings are reused after a failure; an explicit rerun of the successful PDF stage repeats extraction and invalidates downstream checkpoints.
