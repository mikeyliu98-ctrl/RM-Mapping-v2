# FAO Global Roadmap AI Agent Policy Mapping Tool

Production-oriented Python and Streamlit implementation of the Methodological
and Evaluation Note v2.1, the five Policy Mapping Rules v2.6 modules, and the
supplied 129-action Roadmap matching-criteria workbook.

The website follows the visual language of the earlier v1.0 tool while replacing
its analytical workflow with the page-based five-agent architecture.

## What the package guarantees

1. Every uploaded source is locked into an immutable manifest before analysis.
2. Every supported non-PDF input is converted to an authoritative paginated PDF.
3. One PDF page is one immutable coverage unit; pages are never subdivided.
4. Agent 1 and Agent 2 independently process 100% of the page inventory.
5. Agent 3 and Agent 4 compare each candidate with up to three full Roadmap
   criteria sets rather than relying on keyword similarity.
6. Agent 5 performs adversarial precision validation and a separate omission
   audit for every document.
7. Zero-row documents receive an additional enhanced exclusion challenge.
8. Missed candidates return through the same matching and validation pipeline;
   Agent 5 cannot insert rows directly into the workbook.
9. Candidate, page, model, terminology, validation, omission and reconciliation
   provenance is retained in an append-only system-log workbook; the audit JSON
   remains the compact analytical summary.
10. The final Excel file contains exactly **Policy Actions** and **Policy Targets**
    and is reopened and physically validated before delivery.

## Five agents

| Agent | Responsibility | Default |
|---|---|---|
| 1 | Recall-first qualitative Action extraction | gpt-5.6-terra, medium |
| 2 | Recall-first quantitative Target extraction | gpt-5.6-terra, medium |
| 3 | Precision-first Action-to-Roadmap matching | gpt-5.6-terra, medium |
| 4 | Precision-first Target-to-Roadmap matching | gpt-5.6-terra, medium |
| 5 | Adversarial validation, omission audit and zero-row challenge | gpt-5.6-sol, high |

The Streamlit sidebar lets the user choose a separate OpenAI model and reasoning
effort for every agent. Model IDs are run-scoped, validated, passed to the agent
constructors, and preserved in the audit report. A custom account-enabled
Responses API model ID can be entered instead of a suggested model.

## Install

Python 3.12 and LibreOffice Writer are recommended. LibreOffice is required for
non-PDF inputs because Methodology v2.1 requires a paginated PDF representation.

    python3.12 -m venv .venv
    source .venv/bin/activate
    python -m pip install -r requirements.txt
    export OPENAI_API_KEY="your-key"

## Run the website

For the separate checkpointed workflow **after PDF content extraction**, run
`.venv/bin/python -m policy_mapping_workflow.launch`. It opens port 8504 automatically
and supports one-click execution, separate stage controls and a durable full logbook.
See [the controlled workflow guide](policy_mapping_workflow/README.md).

    .venv/bin/python -m streamlit run app.py

Open http://localhost:8501, select a model for each agent, enter the country,
upload policy documents and choose **Run policy mapping**.

## Run from the CLI

    .venv/bin/python cli.py \
      --country Brazil \
      --agent-1-model gpt-5.6-terra \
      --agent-2-model gpt-5.6-terra \
      --agent-3-model gpt-5.6-sol \
      --agent-4-model gpt-5.6-sol \
      --agent-5-model gpt-5.6-sol \
      policies/*.pdf

All agent model and reasoning options are optional. A complete run exits 0; a
deliberately labelled partial run exits 2.

## FastAPI

    .venv/bin/uvicorn api:app --host 0.0.0.0 --port 8000

POST /map accepts multipart policy files plus optional agent_1_model through
agent_5_model fields and matching agent_N_reasoning fields. Supply the API key
through X-OpenAI-API-Key or OPENAI_API_KEY.

## Outputs

Each run creates an immutable versioned delivery:

    Policy_Mapping_<Country>_vNNN_YYYY-MM-DD.xlsx
    Policy_Mapping_<Country>_vNNN_YYYY-MM-DD_audit.json
    Policy_Mapping_<Country>_vNNN_YYYY-MM-DD_coverage.csv
    policy_mapping_system_log_<run_id>.xlsx
    Policy_Mapping_<Country>_vNNN_YYYY-MM-DD_delivery.zip

Unresolved sources or failed hard assertions produce _PARTIAL artifacts rather
than an apparently complete workbook.

The separate system-log workbook is an append-only operational audit trail. It
contains chronological events, every Agent 1–5 request attempt and response,
candidate and field histories, page coverage, Agent 5 audits, terminology calls,
errors/retries, reconciliation links, and reconstructable payload parts. The
normal policy-mapping workbook remains limited to its exact two analytical
sheets.

## Controlled terminology

Agents receive same-document terminology context. Approved versioned AGROVOC or
FAOTERM JSON snapshots can be placed in **knowledge/terminology/**. Controlled
records are semantic support only; the policy source remains authoritative and
the audit preserves terminology provenance. When material ambiguity remains,
the candidate is routed as unresolved instead of being guessed.

## Repository map

    agents/                 five active agent implementations
    document_processing/    manifest, PDF preparation, page batching and payloads
    prompts/rules/           body-order extractions of the five v2.6 rulebooks
    specification/           extracted Methodological Note v2.1 (not an agent prompt)
    source_knowledge/        authoritative DOCX/XLSX inputs
    knowledge/               normalized Roadmap criteria and terminology cache
    orchestrator.py          deterministic five-agent state machine
    audit_logging.py         append-only event store and system-log workbook
    schemas.py               strict Pydantic handoff and audit contracts
    app.py                   Streamlit website
    api.py                   FastAPI endpoint
    cli.py                   batch interface
    tests/                   offline control, schema, export and integration tests

See `SYSTEM_AUDIT_LOG_ARCHITECTURE.md` for sheet schemas, payload
reconstruction, redaction rules and a complete candidate-tracing example.

## Verify

    PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -q
    PYTHONDONTWRITEBYTECODE=1 .venv/bin/python scripts/audit_package.py --run-tests

The tests are offline and do not spend API credits. A live acceptance run with
representative policy documents and the deployment account remains necessary.

## Data handling

Each source is copied into a document-specific temporary sandbox and removed at
the end of the run unless debug retention is explicitly enabled. Policy content
is sent to the selected OpenAI models. Process only public material or documents
authorized for external model processing.
