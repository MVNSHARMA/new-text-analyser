# Extraction results (model: `openai/gpt-oss-120b`)

## Field-level accuracy / F1 (mean [95% bootstrap CI], n docs)

| Field | regex | llm_truncated | llm_chunked | llm_chunked_v2 |
|---|---|---|---|---|
| case_number | 0.750 [0.500, 1.000] (n=12) | 0.917 [0.750, 1.000] (n=12) | 0.917 [0.750, 1.000] (n=12) | 0.917 [0.750, 1.000] (n=12) |
| case_number_strict | 0.750 [0.500, 1.000] (n=12) | 0.917 [0.750, 1.000] (n=12) | 0.917 [0.750, 1.000] (n=12) | 0.917 [0.750, 1.000] (n=12) |
| court | 0.083 [0.000, 0.250] (n=12) | 1.000 [1.000, 1.000] (n=12) | 1.000 [1.000, 1.000] (n=12) | 1.000 [1.000, 1.000] (n=12) |
| complainant | 0.667 [0.417, 0.917] (n=12) | 0.667 [0.417, 0.917] (n=12) | 0.667 [0.417, 0.917] (n=12) | 0.667 [0.417, 0.917] (n=12) |
| accused | 0.750 [0.500, 1.000] (n=12) | 0.583 [0.333, 0.833] (n=12) | 0.667 [0.417, 0.917] (n=12) | 0.667 [0.417, 0.917] (n=12) |
| judgment_outcome | n/a | 0.500 [0.250, 0.750] (n=12) | 0.667 [0.417, 0.917] (n=12) | 0.750 [0.500, 1.000] (n=12) |
| judgment_date | n/a | 1.000 [1.000, 1.000] (n=12) | 0.083 [0.000, 0.250] (n=12) | 1.000 [1.000, 1.000] (n=12) |
| judges | n/a | 1.000 [1.000, 1.000] (n=12) | 0.931 [0.857, 1.000] (n=12) | 0.931 [0.857, 1.000] (n=12) |
| lawyers | n/a | 0.749 [0.499, 0.996] (n=12) | 0.935 [0.892, 0.971] (n=12) | 0.935 [0.892, 0.971] (n=12) |
| sections_involved | n/a | 0.437 [0.215, 0.661] (n=12) | 0.419 [0.272, 0.569] (n=12) | 0.416 [0.268, 0.567] (n=12) |
| **macro mean** | 0.600 | 0.777 | 0.720 | 0.820 |

## Unsupported-output rate (predicted items not found in the source text; lower is better)

- regex: 0.000 (0/42 items)
- llm_truncated: 0.013 (3/228 items)
- llm_chunked: 0.007 (3/401 items)
- llm_chunked_v2: 0.007 (3/402 items)

## Macro score by document length (tests the truncation concern)

| Length | regex | llm_truncated | llm_chunked | llm_chunked_v2 |
|---|---|---|---|---|
| <=8k | n/a | n/a | n/a | n/a |
| 8k-30k | 0.714 (n=7) | 0.797 (n=7) | 0.712 (n=7) | 0.812 (n=7) |
| >30k | 0.440 (n=5) | 0.749 (n=5) | 0.732 (n=5) | 0.831 (n=5) |

## Paired bootstrap differences in per-document macro score

- chunked - truncated: n=12, mean_diff=-0.057, ci_lo=-0.102, ci_hi=-0.012, p_approx=0.012
- chunked_v2 - truncated: n=12, mean_diff=0.043, ci_lo=0.008, ci_hi=0.082, p_approx=0.011
- chunked_v2 - chunked: n=12, mean_diff=0.100, ci_lo=0.075, ci_hi=0.125, p_approx=0.000
- truncated - regex: n=12, mean_diff=0.177, ci_lo=0.083, ci_hi=0.270, p_approx=0.000
