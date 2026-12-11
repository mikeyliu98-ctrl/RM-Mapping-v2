# Targeted text repair validation

Local OCR only. New API calls: 0. Existing run unchanged.

| PDF page | Status | Passed passage checks | Total passage checks |
|---|---|---:|---:|
| 1 | complete | 0 | 0 |
| 19 | partial | 2 | 3 |
| 20 | complete | 2 | 2 |
| 23 | complete | 1 | 1 |
| 34 | complete | 0 | 0 |
| 60 | partial | 2 | 3 |
| 63 | complete | 1 | 1 |

## Workflow data

```yaml
all_observed_passages_repaired: false
api_cost_usd: 0
new_api_calls: 0
pages:
- after_quality:
    damage_score: 0.0
    needs_repair: false
    reasons: []
    suspect_block_ids: []
  before_quality:
    damage_score: 0.0449
    needs_repair: true
    reasons:
    - Damaged text or OCR fragments detected.
    suspect_block_ids:
    - P00001-B00011
  checks_after: {}
  checks_before: {}
  pdf_page_number: 1
  repair_attempted: true
  status: complete
  unresolved_block_ids: []
- after_quality:
    damage_score: 0.0078
    needs_repair: true
    reasons:
    - Damaged text or OCR fragments detected.
    suspect_block_ids:
    - P00019-B00024
  before_quality:
    damage_score: 0.1551
    needs_repair: true
    reasons:
    - Damaged text or OCR fragments detected.
    suspect_block_ids:
    - P00019-B00003
    - P00019-B00005
    - P00019-B00006
    - P00019-B00008
    - P00019-B00010
    - P00019-B00015
    - P00019-B00019
    - P00019-B00023
    - P00019-B00024
  checks_after:
    animal genetic resources: true
    exportation, distribution and sale of animal: false
    stud identification: true
  checks_before:
    animal genetic resources: false
    exportation, distribution and sale of animal: false
    stud identification: false
  pdf_page_number: 19
  repair_attempted: true
  status: partial
  unresolved_block_ids:
  - P00019-B00024
- after_quality:
    damage_score: 0.0
    needs_repair: false
    reasons: []
    suspect_block_ids: []
  before_quality:
    damage_score: 0.0958
    needs_repair: true
    reasons:
    - Damaged text or OCR fragments detected.
    suspect_block_ids:
    - P00020-B00003
    - P00020-B00004
    - P00020-B00006
    - P00020-B00007
    - P00020-B00008
    - P00020-B00011
    - P00020-B00014
    - P00020-B00016
    - P00020-B00017
  checks_after:
    compel the production of any information required: true
    training needs: true
  checks_before:
    compel the production of any information required: false
    training needs: false
  pdf_page_number: 20
  repair_attempted: true
  status: complete
  unresolved_block_ids: []
- after_quality:
    damage_score: 0.0
    needs_repair: false
    reasons: []
    suspect_block_ids: []
  before_quality:
    damage_score: 0.1111
    needs_repair: true
    reasons:
    - Damaged text or OCR fragments detected.
    suspect_block_ids:
    - P00023-B00003
    - P00023-B00011
    - P00023-B00017
  checks_after:
    by notice in the gazette: true
  checks_before:
    by notice in the gazette: false
  pdf_page_number: 23
  repair_attempted: true
  status: complete
  unresolved_block_ids: []
- after_quality:
    damage_score: 0.0097
    needs_repair: false
    reasons: []
    suspect_block_ids: []
  before_quality:
    damage_score: 0.0097
    needs_repair: false
    reasons: []
    suspect_block_ids: []
  checks_after: {}
  checks_before: {}
  pdf_page_number: 34
  repair_attempted: false
  status: complete
  unresolved_block_ids: []
- after_quality:
    damage_score: 0.0
    needs_repair: true
    reasons:
    - Damaged text or OCR fragments detected.
    suspect_block_ids:
    - P00060-B00019
  before_quality:
    damage_score: 0.1088
    needs_repair: true
    reasons:
    - Damaged text or OCR fragments detected.
    - Body text jumps backwards within a column.
    suspect_block_ids:
    - P00060-B00022
    - P00060-B00026
    - P00060-B00028
    - P00060-B00031
  checks_after:
    ownership precedes sections 86 and 87: true
    registration or: false
    satisfied that the application: true
  checks_before:
    ownership precedes sections 86 and 87: false
    registration or: false
    satisfied that the application: false
  pdf_page_number: 60
  repair_attempted: true
  status: partial
  unresolved_block_ids:
  - P00060-B00019
- after_quality:
    damage_score: 0.0
    needs_repair: false
    reasons: []
    suspect_block_ids: []
  before_quality:
    damage_score: 0.0615
    needs_repair: true
    reasons:
    - Damaged text or OCR fragments detected.
    suspect_block_ids:
    - P00063-B00003
    - P00063-B00009
    - P00063-B00015
  checks_after:
    print or the label: true
  checks_before:
    print or the label: false
  pdf_page_number: 63
  repair_attempted: true
  status: complete
  unresolved_block_ids: []
seconds: 13.767792209007894
source_extraction: /Users/michaelliu/Documents/Codex/AI Agent Policy Mapping Tool/policy_mapping_workflow/v2.0/outputs/2026-11-20_10-00-19_gpt-6-luna+docling-local/stages/pdf/attempt-0001/artifacts/D001/docling-local/assembled.md
source_pdf_sha256: e98ca7c423ad4fb603657b9437ffa08eed95b864668fa2c9de8dea867cd17515
version: text-repair-regression-v1
zero_omissions_certified: false
```
