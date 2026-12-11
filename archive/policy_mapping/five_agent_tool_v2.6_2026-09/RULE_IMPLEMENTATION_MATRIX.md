# Methodology v2.1 / Policy Mapping Rules v2.6 implementation matrix

| Required control | Implementation |
|---|---|
| Exactly five analytical agents | agents package exports Agents 1–5 only; no structural-review agent is invoked |
| No pre-agent structural prediction | orchestrator sends all authoritative PDF pages directly to Agents 1 and 2 |
| Authoritative paginated representation | document_processing/readers.py converts non-PDF sources with LibreOffice |
| One page equals one coverage unit | DocumentUnit represents exactly one PDF page and is never subdivided |
| Independent 100% Agent 1 and Agent 2 coverage | exact assigned/processed/failed page sets and document-level equality assertions |
| Recall-first Action and Target discovery | exact Agent 1 and Agent 2 v2.6 rule texts plus strict structured outputs |
| Atomic candidate identity and provenance | immutable candidate IDs, source IDs, page IDs, chunk IDs and ledger records |
| Controlled terminology | terminology.py supplies same-document context and approved versioned-cache records |
| Up to three full Roadmap criteria sets | roadmap_retriever.py and the normalized 129-action knowledge base |
| Strongest-action and Low safeguards | Agent 3/4 schemas, rulebooks and Agent 5 validation |
| Agent 5 precision review | mapping validation applies G1–G20 and rejects unresolved rows |
| Omission audit for every document | iterative Agent 5 omission loop with page coverage and candidate rerouting |
| Enhanced zero-row challenge | automatic extra pass after general omission closure when accepted rows remain zero |
| No direct omission-to-workbook bypass | recovered candidates re-enter matching and Agent 5 precision validation |
| Source-sensitive deduplication | byte, normalized-source and same-source candidate controls; cross-source reaffirmations retained |
| Candidate ledger | audit JSON records every active candidate plus matching and validation decisions |
| Append-only reproducibility log | audit_logging.py records immutable events, complete Agent 1–5 I/O, candidate/field histories, retries and deterministic Python activity |
| Excel-safe full payload preservation | Payload_Parts uses ordered 30,000-character canonical payload chunks with SHA-256 reconstruction checks |
| Bidirectional traceability | interaction event IDs and reconciliation rows link run → source → page → candidate → event → final workbook row in both directions |
| Secret-safe logging | recursive key/value redaction occurs before in-memory persistence or workbook serialization |
| Hard reconciliation | reconciliation.py asserts manifest, page, omission, candidate, validation and workbook identities |
| Exact two-sheet workbook | config.py, excel_writer.py and export_validator.py |
| Immutable physical artifacts | artifacts.py versions, reopens and validates the delivered XLSX |
| Selectable models for all five agents | website dropdowns, API form fields and CLI arguments; choices are audit logged |
