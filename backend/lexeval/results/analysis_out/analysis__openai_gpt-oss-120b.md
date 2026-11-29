# Analysis of stored predictions (model `openai/gpt-oss-120b`, 48 documents)

## 1. Per-field results (mean [95% bootstrap CI]; lists: document-level F1)

| Field | S1 regex | S2 truncated | S3 chunked | S3' chunked + date rule |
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
| macro mean (toolkit, ten rows) | 0.592 | 0.755 | 0.674 | 0.761 |
| mean of the nine annotated fields (each once) | n/a | 0.737 | 0.647 | 0.744 |

Unsupported-output rate: S1 regex 0.000 (0/165); S2 truncated 0.042 (33/795); S3 chunked 0.025 (41/1638); S3' chunked + date rule 0.025 (41/1638)

Unsupported items by field (flagged / checked), and a rate that leaves out two known false-alarm classes found after the test run (court names that are not literally in the text, and provision numbers with a letter or sub-clause such as 498A or 371F(n)); this adjustment is exploratory:

| System | case_number | court | complainant | accused | judges | lawyers | sections_involved | flagged | adjusted flagged | rate (adjusted) |
|---|---|---|---|---|---|---|---|---|---|---|
| S1 regex | 0/42 | 0/47 | 0/38 | 0/38 | 0/0 | 0/0 | 0/0 | 0/165 | 0 | 0.000 |
| S2 truncated | 0/48 | 18/48 | 2/48 | 4/48 | 0/100 | 0/333 | 9/170 | 33/795 | 8 | 0.010 |
| S3 chunked | 0/48 | 17/48 | 3/48 | 2/48 | 0/123 | 3/975 | 16/348 | 41/1638 | 15 | 0.009 |
| S3' chunked + date rule | 0/48 | 17/48 | 3/48 | 2/48 | 0/123 | 3/975 | 16/348 | 41/1638 | 15 | 0.009 |

## 2. Four-field common mean (case number, court, complainant, accused)

| System | Mean [95% CI] |
|---|---|
| S1 regex | 0.536 [0.474, 0.599] |
| S2 truncated | 0.760 [0.693, 0.823] |
| S3 chunked | 0.734 [0.672, 0.802] |
| S3' chunked + date rule | 0.734 [0.672, 0.802] |

Paired differences (mean over documents, 95% bootstrap CI):

- S2 truncated minus S1 regex: +0.224 [+0.141, +0.307]
- S3 chunked minus S1 regex: +0.198 [+0.109, +0.286]
- S3' chunked + date rule minus S1 regex: +0.198 [+0.109, +0.286]
- S3 chunked minus S2 truncated: -0.026 [-0.078, +0.021]
- S3' chunked + date rule minus S2 truncated: -0.026 [-0.078, +0.021]
- S3' chunked + date rule minus S3 chunked: +0.000 [+0.000, +0.000]

Nine annotated fields (each once; LLM systems only), mean [95% CI]: S2 truncated 0.739 [0.709, 0.772]; S3 chunked 0.648 [0.614, 0.685]; S3' chunked + date rule 0.746 [0.712, 0.781]
- nine-field mean, S3 chunked minus S2 truncated: -0.091 [-0.125, -0.058]
- nine-field mean, S3' chunked + date rule minus S2 truncated: +0.007 [-0.026, +0.040]
- nine-field mean, S3' chunked + date rule minus S3 chunked: +0.098 [+0.087, +0.108]

## 3. Per-field paired differences, S3' minus S2 (exploratory: ten fields, no multiplicity correction)

| Field | Difference [95% CI] |
|---|---|
| case_number | -0.021 [-0.062, +0.000] |
| case_number_strict | +0.000 [+0.000, +0.000] |
| court | -0.042 [-0.104, +0.000] |
| complainant | -0.021 [-0.125, +0.083] |
| accused | -0.021 [-0.104, +0.062] |
| judgment_outcome | +0.000 [-0.083, +0.083] |
| judgment_date | +0.000 [+0.000, +0.000] |
| judges | -0.074 [-0.110, -0.040] |
| lawyers | +0.303 [+0.182, +0.428] |
| sections_involved | -0.060 [-0.157, +0.038] |

## 4. By document length (characters of cleaned text)

| Stratum | n | S1 regex: four-field / macro(10) | S2 truncated: four-field / macro(10) | S3 chunked: four-field / macro(10) | S3' chunked + date rule: four-field / macro(10) |
|---|---|---|---|---|---|
| <=8k | 2 | 0.500 / 0.500 | 0.500 / 0.667 | 0.375 / 0.596 | 0.375 / 0.596 |
| 8k-30k | 23 | 0.522 / 0.583 | 0.696 / 0.764 | 0.696 / 0.678 | 0.696 / 0.762 |
| >30k | 23 | 0.554 / 0.609 | 0.848 / 0.757 | 0.804 / 0.679 | 0.804 / 0.779 |

Lawyers F1 by stratum (S2 / S3'): 8k-30k 0.949 / 0.973; >30k 0.307 / 0.917; <=8k 1.000 / 1.000

## 5. Pre-specified secondary analyses (reported next to, never instead of, the primary scores)

**(i) Party fields also accept the other party of the gold annotation; (iii) bracketed text removed from predicted names**

| System | Field | Primary | (i) swapped | (iii) no brackets | (i)+(iii) |
|---|---|---|---|---|---|
| S1 regex | complainant | 0.562 | 0.562 | 0.562 | 0.562 |
| S1 regex | accused | 0.771 | 0.792 | 0.771 | 0.792 |
| S2 truncated | complainant | 0.521 | 0.625 | 0.646 | 0.750 |
| S2 truncated | accused | 0.521 | 0.771 | 0.583 | 0.833 |
| S3 chunked | complainant | 0.500 | 0.604 | 0.646 | 0.750 |
| S3 chunked | accused | 0.500 | 0.729 | 0.542 | 0.771 |
| S3' chunked + date rule | complainant | 0.500 | 0.604 | 0.646 | 0.750 |
| S3' chunked + date rule | accused | 0.500 | 0.729 | 0.542 | 0.771 |

**(ii) Outcome with Allowed and Directions Issued merged**

| System | Primary accuracy | Merged accuracy | Merged accuracy [95% CI] |
|---|---|---|---|
| S2 truncated | 0.479 | 0.771 | [0.667, 0.896] |
| S3 chunked | 0.479 | 0.750 | [0.625, 0.875] |
| S3' chunked + date rule | 0.479 | 0.750 | [0.625, 0.875] |

## 6. Exploratory (post hoc, after the test run): outcome and date

Gold outcome counts: {'allowed': 26, 'dismissed': 11, 'directions issued': 7, 'acquitted': 2, 'bail granted': 2}. Always predicting the majority label ("allowed") would score 26/48 = 0.542.

Outcome confusion, S2 truncated (gold -> predicted: count): allowed -> directions issued: 14; dismissed -> dismissed: 11; allowed -> dismissed: 6; directions issued -> directions issued: 5; allowed -> allowed: 3; acquitted -> acquitted: 2; bail granted -> bail granted: 2; allowed -> discharged: 1; allowed -> acquitted: 1; directions issued -> dismissed: 1; allowed -> bail rejected: 1; directions issued -> bail rejected: 1

Outcome confusion, S3 chunked (gold -> predicted: count): allowed -> directions issued: 12; dismissed -> dismissed: 11; allowed -> dismissed: 6; allowed -> allowed: 4; directions issued -> directions issued: 4; allowed -> acquitted: 2; acquitted -> acquitted: 2; bail granted -> bail granted: 2; directions issued -> dismissed: 1; allowed -> convicted: 1; allowed -> bail rejected: 1; directions issued -> bail rejected: 1; directions issued -> allowed: 1

Outcome confusion, S3' chunked + date rule (gold -> predicted: count): allowed -> directions issued: 12; dismissed -> dismissed: 11; allowed -> dismissed: 6; allowed -> allowed: 4; directions issued -> directions issued: 4; allowed -> acquitted: 2; acquitted -> acquitted: 2; bail granted -> bail granted: 2; directions issued -> dismissed: 1; allowed -> convicted: 1; allowed -> bail rejected: 1; directions issued -> bail rejected: 1; directions issued -> allowed: 1

With Allowed and Directions Issued merged, always predicting "allowed" would score 33/48 = 0.688.

Counsel list ("Appearances for Parties") begins after character 6,000 in 14 of 48 documents (offsets 6,132 to 18,494, median 8,749). Lawyers F1, S2: 0.000 on those documents and 0.909 on the others; S3': 0.914 and 0.961.

Documents with at least one extra or missing judge, S2 truncated: 1 of 48.
Documents with at least one extra or missing judge, S3' chunked + date rule: 15 of 48.

| System | Date correct | Complete but wrong | Incomplete or unparseable |
|---|---|---|---|
| S2 truncated | 48 | 0 | 0 |
| S3 chunked | 6 | 13 | 29 |
| S3' chunked + date rule | 48 | 0 | 0 |

## 7. Cost

- S2 truncated: 48 model calls for 48 documents (1.00 per document); summed latency of calls made in the final sessions 15.3 min (answers read from the cache count as 0).
- S3 chunked: 390 model calls for 48 documents (8.12 per document); summed latency of calls made in the final sessions 82.2 min (answers read from the cache count as 0).
- Usage log: 437 calls, 755,796 prompt tokens + 203,802 completion tokens = 959,598 tokens (2,196 per call).
