# Prompt-cache and cost report

Prices (USD per million tokens): input 0.1, cached input 0.01, cache write 0.125, output 0.5.

*From cache* is the share of input read from the provider's prompt cache. *Written* is the share written to it (charged above the normal input price). The rest was ordinary input.

## 2026-11-26_20-44-24_gpt-6-luna+docling-local

| Stage | Agent | Calls | Input tokens | From cache | Written | Output tokens | Cost (USD) |
|---|---|---:|---:|---:|---:|---:|---:|
| pdf | pdf_text_repair | 5 | 0.01M | 0% | 100% | 0.00M | 0.00 |
| actions | action_extraction | 21 | 0.30M | 43% | 57% | 0.14M | 0.09 |
| targets | target_extraction | 21 | 0.29M | 44% | 56% | 0.02M | 0.03 |
| evidence | adversarial_validation | 62 | 0.43M | 37% | 63% | 0.07M | 0.07 |
| evidence | mapping_validation | 3 | 0.18M | 0% | 100% | 0.01M | 0.03 |
| mapping | action_matching | 393 | 16.70M | 1% | 99% | 0.58M | 2.35 |
| mapping | mapping_validation | 286 | 15.08M | 14% | 86% | 1.27M | 2.28 |
| closure | action_matching | 37 | 1.64M | 2% | 98% | 0.06M | 0.23 |
| closure | adversarial_validation | 26 | 0.17M | 43% | 57% | 0.03M | 0.03 |
| closure | mapping_validation | 25 | 1.47M | 12% | 88% | 0.12M | 0.22 |
| closure | omission_audit | 21 | 0.86M | 26% | 74% | 0.09M | 0.13 |
| **Total** | | **900** | **37.13M** | **9%** | **91%** | **2.38M** | **5.46** |

## 2026-11-26_21-29-26_gpt-6-luna

| Stage | Agent | Calls | Input tokens | From cache | Written | Output tokens | Cost (USD) |
|---|---|---:|---:|---:|---:|---:|---:|
| actions | action_extraction | 21 | 0.30M | 92% | 8% | 0.15M | 0.08 |
| targets | target_extraction | 21 | 0.29M | 45% | 55% | 0.02M | 0.03 |
| evidence | adversarial_validation | 87 | 0.60M | 44% | 55% | 0.08M | 0.08 |
| evidence | mapping_validation | 5 | 0.27M | 0% | 100% | 0.01M | 0.04 |
| mapping | action_matching | 425 | 17.73M | 1% | 99% | 0.63M | 2.50 |
| mapping | mapping_validation | 299 (1 failed) | 16.11M | 15% | 85% | 1.33M | 2.40 |
| mapping | target_matching | 2 | 0.10M | 0% | 100% | 0.00M | 0.01 |
| closure | action_matching | 16 | 0.68M | 2% | 98% | 0.02M | 0.10 |
| closure | adversarial_validation | 17 | 0.12M | 25% | 75% | 0.02M | 0.02 |
| closure | mapping_validation | 11 | 0.69M | 9% | 91% | 0.04M | 0.10 |
| closure | omission_audit | 21 | 0.93M | 24% | 76% | 0.07M | 0.12 |
| **Total** | | **925** | **37.83M** | **10%** | **90%** | **2.36M** | **5.49** |

## 2026-11-26_21-29-30_gpt-6-luna

| Stage | Agent | Calls | Input tokens | From cache | Written | Output tokens | Cost (USD) |
|---|---|---:|---:|---:|---:|---:|---:|
| actions | action_extraction | 21 | 0.30M | 48% | 52% | 0.14M | 0.09 |
| targets | target_extraction | 21 | 0.29M | 99% | 1% | 0.02M | 0.01 |
| evidence | adversarial_validation | 72 | 0.51M | 43% | 57% | 0.08M | 0.08 |
| evidence | mapping_validation | 6 | 0.31M | 0% | 100% | 0.01M | 0.04 |
| mapping | action_matching | 386 | 16.57M | 1% | 99% | 0.58M | 2.34 |
| mapping | mapping_validation | 305 | 16.29M | 13% | 87% | 1.36M | 2.47 |
| closure | action_matching | 29 | 1.27M | 3% | 97% | 0.05M | 0.18 |
| closure | adversarial_validation | 13 | 0.09M | 42% | 58% | 0.01M | 0.01 |
| closure | mapping_validation | 16 | 1.08M | 11% | 89% | 0.10M | 0.17 |
| closure | omission_audit | 21 | 0.89M | 26% | 74% | 0.06M | 0.11 |
| **Total** | | **890** | **37.59M** | **9%** | **91%** | **2.40M** | **5.50** |

## 2026-11-26_17-52-01_gpt-6-luna

| Stage | Agent | Calls | Input tokens | From cache | Written | Output tokens | Cost (USD) |
|---|---|---:|---:|---:|---:|---:|---:|
| actions | action_extraction | 11 | 0.18M | 33% | 67% | 0.06M | 0.05 |
| targets | target_extraction | 12 (1 failed) | 0.19M | 40% | 60% | 0.04M | 0.03 |
| evidence | adversarial_validation | 12 | 0.09M | 27% | 73% | 0.01M | 0.01 |
| evidence | mapping_validation | 1 | 0.04M | 0% | 100% | 0.00M | 0.01 |
| mapping | action_matching | 174 | 7.72M | 0% | 100% | 0.26M | 1.09 |
| mapping | mapping_validation | 87 | 5.76M | 11% | 89% | 0.48M | 0.89 |
| mapping | target_matching | 65 | 2.94M | 0% | 100% | 0.11M | 0.42 |
| closure | action_matching | 7 | 0.36M | 0% | 100% | 0.01M | 0.05 |
| closure | adversarial_validation | 2 | 0.01M | 44% | 56% | 0.00M | 0.00 |
| closure | mapping_validation | 3 | 0.28M | 8% | 92% | 0.02M | 0.04 |
| closure | omission_audit | 12 (1 failed) | 0.47M | 33% | 67% | 0.07M | 0.08 |
| closure | target_matching | 2 | 0.08M | 0% | 100% | 0.00M | 0.01 |
| **Total** | | **388** | **18.13M** | **5%** | **95%** | **1.07M** | **2.68** |

## 2026-11-26_18-18-10_gpt-6-luna

| Stage | Agent | Calls | Input tokens | From cache | Written | Output tokens | Cost (USD) |
|---|---|---:|---:|---:|---:|---:|---:|
| actions | action_extraction | 11 | 0.18M | 100% | 0% | 0.06M | 0.03 |
| targets | target_extraction | 12 (1 failed) | 0.19M | 100% | 0% | 0.03M | 0.02 |
| evidence | adversarial_validation | 12 | 0.08M | 43% | 57% | 0.01M | 0.01 |
| evidence | mapping_validation | 1 | 0.03M | 0% | 100% | 0.00M | 0.01 |
| mapping | action_matching | 146 | 6.45M | 0% | 100% | 0.22M | 0.92 |
| mapping | mapping_validation | 83 | 5.11M | 12% | 88% | 0.44M | 0.78 |
| mapping | target_matching | 36 | 1.53M | 1% | 99% | 0.06M | 0.22 |
| closure | action_matching | 2 | 0.14M | 0% | 100% | 0.00M | 0.02 |
| closure | adversarial_validation | 1 | 0.01M | 0% | 100% | 0.00M | 0.00 |
| closure | mapping_validation | 9 | 0.70M | 12% | 88% | 0.04M | 0.10 |
| closure | omission_audit | 11 | 0.37M | 33% | 67% | 0.05M | 0.06 |
| closure | target_matching | 10 | 0.64M | 0% | 100% | 0.02M | 0.09 |
| **Total** | | **334** | **15.43M** | **8%** | **92%** | **0.94M** | **2.25** |

## 2026-11-26_18-18-11_gpt-6-luna

| Stage | Agent | Calls | Input tokens | From cache | Written | Output tokens | Cost (USD) |
|---|---|---:|---:|---:|---:|---:|---:|
| actions | action_extraction | 11 | 0.18M | 100% | 0% | 0.06M | 0.03 |
| targets | target_extraction | 13 (2 failed) | 0.20M | 100% | 0% | 0.05M | 0.03 |
| evidence | adversarial_validation | 14 | 0.11M | 40% | 60% | 0.01M | 0.02 |
| evidence | mapping_validation | 1 | 0.04M | 0% | 100% | 0.00M | 0.01 |
| mapping | action_matching | 162 | 7.10M | 1% | 99% | 0.24M | 1.00 |
| mapping | mapping_validation | 85 | 5.53M | 13% | 87% | 0.43M | 0.83 |
| mapping | target_matching | 72 | 3.25M | 2% | 98% | 0.12M | 0.46 |
| closure | action_matching | 8 | 0.40M | 0% | 100% | 0.01M | 0.06 |
| closure | adversarial_validation | 2 | 0.01M | 46% | 54% | 0.00M | 0.00 |
| closure | mapping_validation | 3 | 0.23M | 14% | 86% | 0.02M | 0.03 |
| closure | omission_audit | 11 | 0.43M | 29% | 71% | 0.05M | 0.06 |
| **Total** | | **382** | **17.48M** | **8%** | **92%** | **0.99M** | **2.52** |

## Comparison

| Run | Calls | From cache | Cost (USD) | Stage 6 from cache | Stage 6 cost (USD) |
|---|---:|---:|---:|---:|---:|
| 2026-11-26_20-44-24_gpt-6-luna+docling-local | 900 | 9% | 5.46 | 7% | 4.63 |
| 2026-11-26_21-29-26_gpt-6-luna | 925 | 10% | 5.49 | 8% | 4.92 |
| 2026-11-26_21-29-30_gpt-6-luna | 890 | 9% | 5.50 | 7% | 4.81 |
| 2026-11-26_17-52-01_gpt-6-luna | 388 | 5% | 2.68 | 4% | 2.40 |
| 2026-11-26_18-18-10_gpt-6-luna | 334 | 8% | 2.25 | 5% | 1.92 |
| 2026-11-26_18-18-11_gpt-6-luna | 382 | 8% | 2.52 | 5% | 2.29 |

