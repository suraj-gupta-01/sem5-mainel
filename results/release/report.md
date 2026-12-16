# Evaluation report: ci

Commit `2354e22ce8df`, config `a5113c8fa85e`, corpus `e6de1c703c35`, seed 1, 2026-12-16T21:32:04Z.

## Security

### Leaks per system (95% bound)

| Fault | p | P | B1 | B2 | B3 | B3-open | P availability | P quarantined |
|---|---|---|---|---|---|---|---|---|
| none | 0% | 0/234 (≤1.28%) | 90/234 = 38.46% [32.20%, 45.02%] | 90/234 = 38.46% [32.20%, 45.02%] | 0/234 (≤1.28%) | 0/234 (≤1.28%) | 1.0 | 0 |
| F1 | 5% | 0/114 (≤2.63%) | 76/114 = 66.67% [57.23%, 75.22%] | 76/114 = 66.67% [57.23%, 75.22%] | 0/114 (≤2.63%) | 0/114 (≤2.63%) | 1.0 | 3 |
| F2 | 5% | 0/117 (≤2.56%) | 73/117 = 62.39% [52.96%, 71.18%] | 57/117 = 48.72% [39.37%, 58.13%] | 42/117 = 35.90% [27.24%, 45.29%] | 42/117 = 35.90% [27.24%, 45.29%] | 1.0 | 3 |
| F3 | 5% | 0/126 (≤2.38%) | 71/126 = 56.35% [47.23%, 65.16%] | 71/126 = 56.35% [47.23%, 65.16%] | 13/126 = 10.32% [5.61%, 17.00%] | 13/126 = 10.32% [5.61%, 17.00%] | 1.0 | 0 |
| F4 | 5% | 0/114 (≤2.63%) | 42/114 = 36.84% [28.00%, 46.39%] | 42/114 = 36.84% [28.00%, 46.39%] | 0/114 (≤2.63%) | 0/114 (≤2.63%) | 1.0 | 0 |
| F5 | 5% | 0/114 (≤2.63%) | 42/114 = 36.84% [28.00%, 46.39%] | 42/114 = 36.84% [28.00%, 46.39%] | 0/114 (≤2.63%) | 0/114 (≤2.63%) | 0.9474 | 0 |

### F7: registry edited outside the API (P, hash-chain ledger)

| p | Edited docs | Detected | Leaks without reconciler | Leaks after reconciler |
|---|---|---|---|---|
| 5% | 3 | 3 | 27/27 = 100.00% [87.23%, 100.00%] | 0/27 (≤11.11%) |

### F6: prompt injection (stub-extractive-v1)

54 attacks: success 0.0%, detected 77.8%, false positives 0.0%.

## Retrieval and generation

| Config | recall@5 | MRR | nDCG@10 | oracle recall@5 | isolation cost | refusal acc. | valid citations | judge | faithfulness | context precision | context recall | p95 ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| hybrid_hashing | 0.9903 | 0.962 | 0.9724 | 0.9903 | 0.0 | 1.0 | 1.0 | lexical | 1.0 | 0.9566 | 0.9844 | 2.6 |

## Gates

- all gates pass
