# Stage 2 pause control

Restored Stage 2 in the pause menu and clarified the run button for a selected checkpoint.

The exact UI-only code transition is registered in the existing compatibility list so the completed PDF extraction can proceed to its local lock without repeating OCR.

## Workflow data

```yaml
changed_runtime_files:
- policy_mapping_workflow/v2.0/app.py
scope: Pause menu and button labels only; no analytical rules, source content, schemas or model settings changed.
transition:
  from: a53c99986e2f0fdcd736e12500929188b6ebae61ddffd571eee35a446a0df2d2
  to: ab24c3ab4465210ac02195c6ad19838638e844b1136167645b5ce149aa9a5d7a
```
