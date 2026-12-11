# Benchmark score

Benchmark: `Policy_Mapping_Accuracy_Benchmark_Livestock_Bill_2024_v2_2026-11-23.xlsx`. Core measures: 94.

| Run | Correct core | Wrong code | Partial | Missing | Contextual full | Exclude rows | Unseen rows |
|---|---:|---:|---:|---:|---:|---:|---:|
| 2026-11-25_10-42-04_gpt-6-luna+docling-local | 83 | 4 | 4 | 3 | 29 | 0 | 0 |
| 2026-11-25_12-02-33_gpt-6-luna | 83 | 2 | 6 | 3 | 28 | 0 | 0 |
| 2026-11-25_12-02-35_gpt-6-luna | 85 | 1 | 6 | 2 | 28 | 1 | 0 |

## Pairwise agreement on correctly mapped core measures

| Runs | Agreement |
|---|---:|
| 2026-11-25_10-42-04_gpt-6-luna+docling-local · 2026-11-25_12-02-33_gpt-6-luna | 91% |
| 2026-11-25_10-42-04_gpt-6-luna+docling-local · 2026-11-25_12-02-35_gpt-6-luna | 91% |
| 2026-11-25_12-02-33_gpt-6-luna · 2026-11-25_12-02-35_gpt-6-luna | 93% |

## Acceptance gates

- PASS — 2026-11-25_10-42-04_gpt-6-luna+docling-local: correct core ≥ 80
- PASS — 2026-11-25_10-42-04_gpt-6-luna+docling-local: no Exclude-row inclusions
- PASS — 2026-11-25_12-02-33_gpt-6-luna: correct core ≥ 80
- PASS — 2026-11-25_12-02-33_gpt-6-luna: no Exclude-row inclusions
- PASS — 2026-11-25_12-02-35_gpt-6-luna: correct core ≥ 80
- FAIL — 2026-11-25_12-02-35_gpt-6-luna: no Exclude-row inclusions
- PASS — 2026-11-25_10-42-04_gpt-6-luna+docling-local · 2026-11-25_12-02-33_gpt-6-luna: agreement ≥ 90%
- PASS — 2026-11-25_10-42-04_gpt-6-luna+docling-local · 2026-11-25_12-02-35_gpt-6-luna: agreement ≥ 90%
- PASS — 2026-11-25_12-02-33_gpt-6-luna · 2026-11-25_12-02-35_gpt-6-luna: agreement ≥ 90%

## Core measures by run

| Reference | Measure | 2026-11-25_10-42-04_gpt-6-luna+docling-local | 2026-11-25_12-02-33_gpt-6-luna | 2026-11-25_12-02-35_gpt-6-luna |
|---|---|---|---|---|
| S1-A06a | Maintain and update a livestock research and policy data repository | Correct | Correct | Correct |
| S1-A06b | Collect, process, manage and disseminate national livestock statistics through surveys and | Correct | Correct | Correct |
| S1-A29 | Maintain a national database of livestock value-chain actors and service providers | Correct | Correct | Correct |
| B09 | Establish and deploy livestock identification and traceability | Correct | Correct | Correct |
| B10 | Provide livestock market intelligence through national data collection and analysis platfo | Correct | Correct | Correct |
| B13 | Publish important Marketing Board sector information | Correct | Correct | Correct |
| B22 | Maintain a tsetse and trypanosomiasis knowledge and communication database | Correct | Correct | Correct |
| B42 | Collect, store, analyse and disseminate leather and leather-goods data | Wrong code | Correct | Correct |
| B52 | Allow any person to request Marketing Board information subject to stated conditions | Correct | Correct | Correct |
| S3-04 | Identify and register breeding animals using county recording codes and protected identifi | Correct | Correct | Correct |
| S3-32 | Collect, collate, submit, plan and manage county livestock data and statistics | Correct | Correct | Correct |
| S1-A05 | Implement breeding and conservation programmes for locally adapted livestock breeds | Correct | Correct | Correct |
| S1-A25 | Undertake livestock performance recording and genetic evaluation | Correct | Correct | Correct |
| S1-A26a | Regulatory Authority oversees sustainable use and conservation of animal genetic resources | Wrong code | Wrong code | Correct |
| S1-A26b | Regulatory Authority monitors imported and local animal genetic resources for breed improv | Wrong code | Wrong code | Wrong code |
| B28 | Conserve animal genetic resources jointly with counties and other institutions | Correct | Correct | Correct |
| B29 | Establish and manage an animal genetic-resource gene bank | Correct | Correct | Correct |
| B30 | Produce and distribute livestock germplasm | Correct | Correct | Correct |
| B31 | Operate a reference laboratory for genotyping and semen, embryo and germplasm testing | Correct | Correct | Correct |
| B32 | Research, develop, adopt and promote livestock reproductive technologies | Correct | Correct | Correct |
| B33 | Develop and implement animal breeding programmes with breed societies, farmers and breedin | Correct | Correct | Correct |
| B34 | Characterise and inventory animal genetic resources and monitor trends and associated risk | Correct | Correct | Correct |
| B35 | Establish and manage satellite centres for livestock breeds jointly with counties and inst | Correct | Correct | Correct |
| S3-08 | Enable regulations for improved breeding, pedigree/performance testing, breeding-value est | Partial | Partial | Partial |
| B07 | Support quarantine, disease-control procedures, disease prevention and disease-free zones | Correct | Correct | Correct |
| B15 | Produce, manufacture, market and distribute safe, effective and affordable veterinary vacc | Correct | Correct | Correct |
| B18 | Maintain a national strategic veterinary-vaccine reserve | Correct | Correct | Correct |
| B25 | Provide tsetse-eradication advisory and technical services to farmers, community groups an | Correct | Correct | Correct |
| S3-29a | Provide county veterinary services | Correct | Correct | Correct |
| S3-29b | Control county livestock disease and movement | Correct | Correct | Correct |
| S1-A02 | Establish strategic livestock feed reserves | Correct | Correct | Correct |
| S1-A03 | Facilitate access to livestock and livestock-product markets | Correct | Correct | Correct |
| S1-A04 | Build capacity of farmer associations, value-chain actors and livestock cooperatives | Correct | Correct | Correct |
| S1-A11 | Establish mechanisms to stabilize livestock and livestock-product prices | Correct | Correct | Correct |
| S1-A12a | Prepare for, manage and mitigate livestock disasters nationally | Correct | Correct | Correct |
| S1-A12b | Implement county livestock disaster and emergency measures with national collaboration | Correct | Correct | Correct |
| S1-A17 | Link small-scale livestock farmers to buyers, storage, processors, associations and SMEs | Correct | Correct | Correct |
| S1-A19 | Provide livestock extension services and establish their delivery standards and county cap | Correct | Correct | Correct |
| S1-A20 | Enforce livestock input/product standards jointly through county cooperation and inspectio | Correct | Correct | Correct |
| S1-A21 | Construct county livestock markets and value-addition infrastructure | Correct | Correct | Correct |
| S1-A22 | Set and monitor standards for livestock structures and infrastructure | Correct | Correct | Correct |
| S1-A28 | Regulate production, processing, sale and importation of hive products | Correct | Correct | Correct |
| S1-A33 | Designate testing laboratories and issue analysis certificates for compliance testing | Partial | Partial | Partial |
| B06 | Establish livestock husbandry/export quality standards, certification and meat-testing req | Correct | Correct | Missing |
| B08 | Promote Kenyan meat trade and branding, trade-fair participation and access to new markets | Correct | Correct | Correct |
| B12h | Support investment in livestock export-processing, port and cold-storage infrastructure | Correct | Correct | Correct |
| B12i | Support county partnerships, public-private partnerships and direct infrastructure investm | Correct | Missing | Correct |
| B21a | Enforce tsetse and trypanosomiasis eradication standards | Correct | Correct | Correct |
| B21b | Advise government on national tsetse and trypanosomiasis eradication policies and strategi | Wrong code | Correct | Correct |
| B21c | Coordinate and plan tsetse and trypanosomiasis eradication programmes with counties | Correct | Correct | Correct |
| B21d | Promote collaboration among tsetse and trypanosomiasis eradication stakeholders | Correct | Correct | Correct |
| B21e | Source and mobilise resources for tsetse and trypanosomiasis eradication | Correct | Correct | Correct |
| B21f | Coordinate research and science/technology use for tsetse and trypanosomiasis eradication | Correct | Correct | Correct |
| B21g | Plan and manage system-wide tsetse and trypanosomiasis eradication resources | Correct | Correct | Correct |
| B21h | Use public-private partnerships for sustainable tsetse and trypanosomiasis eradication | Correct | Correct | Correct |
| B38 | Establish and develop leather industrial parks | Correct | Correct | Correct |
| B39 | Support small and medium enterprises in the leather industry | Correct | Correct | Correct |
| B40 | Promote new leather-industry technologies through incubation | Correct | Correct | Correct |
| B41 | Regulate actors manufacturing leather goods | Correct | Correct | Correct |
| B43 | Promote and coordinate leather and leather-product marketing | Correct | Correct | Correct |
| B44 | Build capacity for production of leather products | Correct | Correct | Correct |
| B45 | Provide inputs to leather-product manufacturers | Correct | Correct | Correct |
| S3-01 | Establish and operate livestock training institutions and quality-assured animal-science e | Correct | Partial | Partial |
| S3-02 | Enable county livestock farmer training centres under nationally agreed standards | Correct | Correct | Correct |
| S3-03 | Register and license commercial livestock breeders, requiring identity, pedigree and perfo | Partial | Partial | Partial |
| S3-09 | Restrict feed import, manufacture, mixing and sale to approved animal feed meeting prescri | Correct | Correct | Correct |
| S3-10 | License animal feed manufacturers and regulate licensed feed manufacture | Correct | Correct | Correct |
| S3-11 | Require feed-container information and approval before label alteration | Partial | Partial | Partial |
| S3-12a | Control harmful or excessive substances in animal feed | Correct | Correct | Correct |
| S3-12b | Prescribe sterilisation of animal-carcass-derived materials used in animal feed | Correct | Correct | Correct |
| S3-19 | Enable handling of complaints about quality of livestock products and inputs | Correct | Correct | Correct |
| S3-31 | Regulate county livestock trade through licensing | Correct | Correct | Correct |
| S1-A13 | Protect consumers and support safety measures for food of animal origin | Correct | Correct | Correct |
| S3-28 | Develop and maintain county abattoirs and deliver food-safety services there | Correct | Correct | Correct |
| S1-A07a | Develop national strategies for conservation and sustainable use of rangelands | Correct | Correct | Correct |
| S1-A07b | Implement county standards on pasture, water management and natural-resource conservation | Correct | Correct | Correct |
| S1-A08 | Establish mechanisms to access, harvest and store water for livestock | Correct | Correct | Correct |
| B23 | Rehabilitate previously tsetse-infested areas through sustainable land-use planning and ma | Correct | Correct | Correct |
| S1-A35 | Operate a representative livestock research Board that advises government policy and prior | Correct | Partial | Correct |
| S1-A23a | Apply gender, regional, sector-diversity and disability safeguards when appointing the Liv | Correct | Correct | Correct |
| S1-A23b | Apply gender/regional balance and disability inclusion when appointing the livestock Resea | Correct | Correct | Correct |
| S1-A23c | Provide farmer and professional stakeholder representation on the Livestock Inputs and Pro | Missing | Missing | Missing |
| B27 | Include livestock farmers, breeding experts and insemination practitioners in genetic-reso | Correct | Correct | Correct |
| S3-18 | Enable national–county coordination mechanisms for livestock-sector governance | Correct | Correct | Correct |
| S3-34 | Ensure public participation in local livestock programme governance | Correct | Correct | Correct |
| B05-E | Apply gender equity, regional balance and disability equal-opportunity safeguards when nom | Correct | Correct | Correct |
| B05-R | Reserve Marketing Board representation for county livestock authorities, marketers/traders | Correct | Correct | Partial |
| B14-E | Apply gender, regional, ethnic and disability safeguards to specified Veterinary Vaccines  | Missing | Correct | Correct |
| B14-R | Reserve Veterinary Vaccines Institute Board seats for county livestock authorities, vaccin | Correct | Correct | Correct |
| B20-E | Apply gender, regional and disability safeguards to Tsetse Council appointments | Correct | Correct | Correct |
| B20-R | Reserve Tsetse Council representation for tsetse-affected counties, private control organi | Correct | Missing | Correct |
| S3-05-IP | Protect livestock breeders' ownership of intellectual property arising from breeding activ | Correct | Correct | Correct |
| S3-05-REC | Recognize livestock breeders as breed creators and custodians of animal genetic resources | Correct | Correct | Correct |
| RESEARCH-REP | Provide livestock-farmer, university and private-sector representation on the Research Org | Missing | Correct | Correct |


## Reviewer notes (25 November 2026, Claude): repeatability of recall balance v4

Three runs on identical inputs: the 10:42 run and two simultaneous stage-range repeats (series
`repeated_tests/bacedcd947a6`, Stages 3-8, same Stage 2 content 7e308c5a8be1, same v4 profile).
The two repeats took 44-45 minutes together (peak 61 requests in flight); 838 and 796 calls.
234 new descriptions adjudicated (rows 1100-1333 of adjudications.md).

- Correct core: 83, 83, 85 (mean 83.7). Pairwise agreement 91%, 91%, 93%: the agreement gate passes for the first time.
- Exclude gate fails in 12:02:35: it extracted First Schedule Part I item 2 ("domesticate and implement
  international protocols", S3-39 Exclude) and Agent 5 approved it under 1J.
- Wrong in all three runs (systematic): S1-A26b (1A moved to 0L/1J), S1-A23c (Authority board seats), and
  partial bundles S3-08, S1-A33, S3-03, S3-11.
- Varying between runs: B42, S1-A26a, B21b (code choice); B06, B12i, B20-R, B14-E, RESEARCH-REP (Agent 5
  rejections for INCOMPLETE_EVIDENCE, often "automatic source repair unresolved"); S3-01, S1-A35, B05-R (splits).
  Agent 3 matched but Agent 5 rejected only for INCOMPLETE_EVIDENCE: 21, 16 and 13 rows.
- "Proposal only" prefix in exported descriptions: 13, 20 and 72 rows (v4 regression; varies strongly by run).
- Rows matching no benchmark measure: 30, 30, 24.
- The stopped sequential series `repeated_tests/77a32ef29814` still records status "running" although its
  only run is stopped; the record is stale.
