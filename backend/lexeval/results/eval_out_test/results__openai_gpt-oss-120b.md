# Extraction results (model: `openai/gpt-oss-120b`)

## Field-level accuracy / F1 (mean [95% bootstrap CI], n docs)

| Field | regex | llm_truncated | llm_chunked | llm_chunked_v2 |
|---|---|---|---|---|
| case_number | 0.812 [0.688, 0.917] (n=48) | 1.000 [1.000, 1.000] (n=48) | 0.979 [0.938, 1.000] (n=48) | 0.979 [0.938, 1.000] (n=48) |
| case_number_strict | 0.812 [0.688, 0.917] (n=48) | 0.917 [0.833, 0.979] (n=48) | 0.917 [0.833, 0.979] (n=48) | 0.917 [0.833, 0.979] (n=48) |
| court | 0.000 [0.000, 0.000] (n=48) | 1.000 [1.000, 1.000] (n=48) | 0.958 [0.896, 1.000] (n=48) | 0.958 [0.896, 1.000] (n=48) |
| complainant | 0.562 [0.438, 0.708] (n=48) | 0.521 [0.375, 0.646] (n=48) | 0.500 [0.354, 0.646] (n=48) | 0.500 [0.354, 0.646] (n=48) |
| accused | 0.771 [0.646, 0.875] (n=48) | 0.521 [0.375, 0.667] (n=48) | 0.500 [0.354, 0.646] (n=48) | 0.500 [0.354, 0.646] (n=48) |
| judgment_outcome | n/a | 0.479 [0.333, 0.625] (n=48) | 0.479 [0.333, 0.625] (n=48) | 0.479 [0.333, 0.625] (n=48) |
| judgment_date | n/a | 1.000 [1.000, 1.000] (n=48) | 0.125 [0.042, 0.229] (n=48) | 1.000 [1.000, 1.000] (n=48) |
| judges | n/a | 0.996 [0.987, 1.000] (n=48) | 0.921 [0.885, 0.957] (n=48) | 0.921 [0.885, 0.957] (n=48) |
| lawyers | n/a | 0.644 [0.509, 0.766] (n=48) | 0.947 [0.932, 0.962] (n=48) | 0.947 [0.932, 0.962] (n=48) |
| sections_involved | n/a | 0.470 [0.380, 0.560] (n=45) | 0.410 [0.331, 0.489] (n=45) | 0.410 [0.331, 0.489] (n=45) |
| **macro mean** | 0.592 | 0.755 | 0.674 | 0.761 |

## Unsupported-output rate (predicted items not found in the source text; lower is better)

- regex: 0.000 (0/165 items)
- llm_truncated: 0.042 (33/795 items)
- llm_chunked: 0.025 (41/1638 items)
- llm_chunked_v2: 0.025 (41/1638 items)

## Macro score by document length (tests the truncation concern)

| Length | regex | llm_truncated | llm_chunked | llm_chunked_v2 |
|---|---|---|---|---|
| <=8k | 0.500 (n=2) | 0.667 (n=2) | 0.596 (n=2) | 0.596 (n=2) |
| 8k-30k | 0.583 (n=23) | 0.764 (n=23) | 0.678 (n=23) | 0.762 (n=23) |
| >30k | 0.609 (n=23) | 0.757 (n=23) | 0.679 (n=23) | 0.779 (n=23) |

## Paired bootstrap differences in per-document macro score

- chunked - truncated: n=48, mean_diff=-0.082, ci_lo=-0.112, ci_hi=-0.052, p_approx=0.000
- chunked_v2 - truncated: n=48, mean_diff=0.006, ci_lo=-0.023, ci_hi=0.036, p_approx=0.671
- chunked_v2 - chunked: n=48, mean_diff=0.088, ci_lo=0.078, ci_hi=0.097, p_approx=0.000
- truncated - regex: n=48, mean_diff=0.165, ci_lo=0.102, ci_hi=0.232, p_approx=0.000
