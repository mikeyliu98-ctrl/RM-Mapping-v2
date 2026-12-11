# AI Agent Policy Mapping Tool

Extracts policy actions and policy targets from government policy documents and matches them to the FAO Global Roadmap Actions, to build the policy database.

| Folder | What it is |
|---|---|
| [`policy_mapping_v2/`](policy_mapping_v2/README.md) | **The workflow, the current product.** Double-click `Launch Policy Mapping.command` (macOS) or `.cmd` (Windows). |
| [`agent_mode/`](agent_mode/README.md) | **Agent mode:** a coding agent (Claude Code, Codex, Antigravity) maps every PDF in a folder with no API calls; results go to an `output` folder inside it |
| [`plugins/`](agent_mode/README.md) | Claude Code plugin `policy-mapping` (marketplace `rm-mapping`): `/plugin marketplace add mikeyliu98-ctrl/RM-Mapping-v2`, then `/plugin install policy-mapping@rm-mapping` |
| [`archive/`](archive/README.md) | Earlier tools and versions, grouped by function and version, for reference only |
| `policy_mapping_workflow` | Compatibility link to the archived workflow folder, so paths saved in older runs still resolve. Don't delete it. |

To start: open [`policy_mapping_v2/README.md`](policy_mapping_v2/README.md).
