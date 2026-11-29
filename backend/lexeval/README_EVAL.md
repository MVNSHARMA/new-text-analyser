# lexeval - evaluation tools for LexAnalyze

Run everything from `backend/` (`python -m lexeval.<tool>`). **Start with `docs/EVALUATION_GUIDE.md`.**
These tools contain no results; every number must come from running them on your own labelled data.

| Tool | Purpose | Needs API key |
|---|---|---|
| `parse_exports` | parse LexAnalyze export PDFs back into structured predictions (old-system outputs) | no |
| `make_review_sheet` | CSV for a person to verify fields against the original judgments; builds `gold.json` | no |
| `score_predictions` | score any predictions file against gold, compare two systems (paired bootstrap), by source length | no |
| `run_extraction` | run `regex`, `llm_truncated`, `llm_chunked`, `llm_semantic` with ONE fixed model; unsupported-output rate; by length | yes |
| `rag_eval` | retrieval of the evidence chunk (bm25/dense/hybrid, semantic vs fixed chunks); with `--llm`: answered/refusal/grounded/citation precision | only with `--llm` |
| `retrieval` | similar-case retrieval on a real corpus with pooled relevance judgments | no |
| `ocr_eval` | CER/WER of the OCR vs typed reference pages | no |
| `agreement` | Cohen's kappa between two annotators | no |
| `check_models` | confirms the model ids in your env exist on your Groq key | yes |

Self-test (no network): `python -m unittest lexeval.tests.test_lexeval lexeval.tests.test_new_tools`.
Notes: `regex` supports only 4 fields, so compare systems on the same fields; tune on a dev split only; "unsupported-output rate" is a proxy
(OCR noise can make a correct item look unsupported).
