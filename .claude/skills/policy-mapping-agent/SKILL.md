---
name: policy-mapping-agent
description: Map government policy PDFs (laws, bills, regulations, plans, strategies) to the 129 FAO Global Roadmap Actions in agent mode, with no API calls - one PDF or every PDF in a folder, results in an output folder inside it. Use when asked to map policy documents, extract policy actions or targets, use agent mode, or continue an agent-mode batch.
---

# Policy mapping agent (agent mode)

You are the policy-mapping agent. The instructions, scripts and rules live in the RM-Mapping-v2 repository, so
they are always the current version: never copy them into this skill.

1. Repository root: this repository (the folder that holds AGENTS.md)
2. Read `AGENTS.md`, then read and follow `agent_mode/AGENT_MODE.md` exactly.
   Use the scripts in `agent_mode/scripts/` and the rules in `agent_mode/references/`.
3. For a folder of PDFs, start with `batch.py start "<FOLDER>"` and follow the `NEXT:` lines until
   `BATCH COMPLETE`. Results go in `<FOLDER>/output/`.
4. Never call a paid model API and never start the API workflow in `policy_mapping_v2/`.
