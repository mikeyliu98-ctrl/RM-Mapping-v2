# Source-region repair regression

The exact failed page-60 response is rejected. The prior source-reviewed repair passes all ten checked passages. No API calls were made.

The target and context PNG files show exactly what future repair requests receive.

## Workflow data

```yaml
all_ten_passage_checks:
  '19':
    animal genetic resources: true
    exportation, distribution and sale of animal: true
    stud identification: true
  '20':
    compel the production of any information required: true
    training needs: true
  '23':
    by notice in the gazette: true
  '60':
    ownership precedes sections 86 and 87: true
    registration or: true
    satisfied that the application: true
  '63':
    print or the label: true
api_calls: 0
correct_reference_checks:
  ownership precedes sections 86 and 87: true
  registration or: true
  satisfied that the application: true
known_bad_response_rejected: true
region_images:
- bbox:
    x0: 25.499999999999996
    x1: 316.33784179687495
    y0: 280.33136689238984
    y1: 295.790808655883
  block_id: P00060-B00019
  context_clip:
  - 18.5
  - 245.7253875732422
  - 323.33782958984375
  - 324.2130432128906
  neighboring_lines:
    after:
      bbox:
        x0: 26.533784179687498
        x1: 99.24324462890624
        y0: 307.1277423812601
        y1: 321.2130343296788
      block_id: P00060-B00021
      text: subsection (1).
    before:
      bbox:
        x0: 26.533784179687498
        x1: 296.006748046875
        y0: 248.7253938096431
        y1: 263.1542158877188
      block_id: P00060-B00017
      text: issue a certificate of registration to the applicant.
  target_clip:
  - 24.5
  - 279.33135986328125
  - 317.33782958984375
  - 296.7908020019531
  text: ion tton n on on esonn tosrn
rejected_region_ids:
- P00060-B00019
restoration:
- after: regulations, impose conditions on the registration or
  before: 85. (1) Every livestock breeder shall identify and
  block_id: P00060-B00019
  pdf_page_number: 60
  reference_block_sha256: 5fce9034f64666f9ad19fb70cad7889e08b09883add52b709793cba82b17bb37
  source_bbox:
    x0: 25.499999999999996
    x1: 316.33784179687495
    y0: 280.33136689238984
    y1: 295.790808655883
```
