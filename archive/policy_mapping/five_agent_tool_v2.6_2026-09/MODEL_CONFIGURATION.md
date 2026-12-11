# Run-scoped model configuration

The website, CLI and API accept a separate OpenAI Responses API model for each
of the five agents. Defaults balance cost and quality:

| Agent | Default model | Reasoning |
|---|---|---|
| Agent 1 — Action extraction | gpt-5.6-terra | medium |
| Agent 2 — Target extraction | gpt-5.6-terra | medium |
| Agent 3 — Action matching | gpt-5.6-terra | medium |
| Agent 4 — Target matching | gpt-5.6-terra | medium |
| Agent 5 — Adversarial validation and omission | gpt-5.6-sol | high |

AgentModelConfiguration in config.py validates the model IDs and reasoning
values. Every agent constructor receives its run-specific choice; the immutable
selection is recorded in PipelineAuditReport.model_configuration.

The website offers current suggested IDs plus a custom-model option so
deployments are not blocked when account availability or the model catalog
changes.
