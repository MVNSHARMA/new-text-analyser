# Extraction results (model: `openai/gpt-oss-120b`)

## Field-level accuracy / F1 (mean [95% bootstrap CI], n docs)

| Field | regex | llm_truncated | llm_chunked |
|---|---|---|---|
| case_number | 0.750 [0.500, 1.000] (n=12) | 0.917 [0.750, 1.000] (n=12) | 0.917 [0.750, 1.000] (n=12) |
| case_number_strict | 0.750 [0.500, 1.000] (n=12) | 0.917 [0.750, 1.000] (n=12) | 0.917 [0.750, 1.000] (n=12) |
| court | 0.083 [0.000, 0.250] (n=12) | 1.000 [1.000, 1.000] (n=12) | 1.000 [1.000, 1.000] (n=12) |
| complainant | 0.667 [0.417, 0.917] (n=12) | 0.667 [0.417, 0.917] (n=12) | 0.750 [0.500, 0.917] (n=12) |
| accused | 0.750 [0.500, 1.000] (n=12) | 0.583 [0.333, 0.833] (n=12) | 0.667 [0.417, 0.917] (n=12) |
| judgment_outcome | n/a | 0.500 [0.250, 0.750] (n=12) | 0.583 [0.333, 0.833] (n=12) |
| judgment_date | n/a | 1.000 [1.000, 1.000] (n=12) | 0.000 [0.000, 0.000] (n=12) |
| judges | n/a | 1.000 [1.000, 1.000] (n=12) | 0.956 [0.889, 1.000] (n=12) |
| lawyers | n/a | 0.749 [0.499, 0.996] (n=12) | 0.931 [0.894, 0.966] (n=12) |
| sections_involved | n/a | 0.437 [0.215, 0.661] (n=12) | 0.367 [0.246, 0.503] (n=12) |
| **macro mean** | 0.600 | 0.777 | 0.709 |

## Unsupported-output rate (predicted items not found in the source text; lower is better)

- regex: 0.000 (0/42 items)
- llm_truncated: 0.013 (3/228 items)
- llm_chunked: 0.010 (4/407 items)

## Macro score by document length (tests the truncation concern)

| Length | regex | llm_truncated | llm_chunked |
|---|---|---|---|
| <=8k | n/a | n/a | n/a |
| 8k-30k | 0.714 (n=7) | 0.797 (n=7) | 0.710 (n=7) |
| >30k | 0.440 (n=5) | 0.749 (n=5) | 0.707 (n=5) |

## Paired bootstrap differences in per-document macro score

- chunked - truncated: n=12, mean_diff=-0.068, ci_lo=-0.104, ci_hi=-0.027, p_approx=0.002
- truncated - regex: n=12, mean_diff=0.177, ci_lo=0.083, ci_hi=0.270, p_approx=0.000
