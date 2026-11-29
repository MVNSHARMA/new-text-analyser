# How to evaluate LexAnalyze with your own documents

This guide assumes you have a **small set of real judgments** (tens, not thousands). It tells you what you can honestly
measure, step by step, and what you cannot claim.

## 0. What your 32 export PDFs are (and are not)

`lexanalyse_documents.zip` contains `doc_N_LexAnalyze.pdf`: the **reports the old pipeline produced** for 32 source
documents (each export header names the source file, its page count and whether OCR was used). They are **model outputs**,
not ground truth, and they are not the judgments themselves. Use them as the *old system's predictions*. To evaluate anything
you also need the **original judgment PDFs** (`doc_1.pdf` ... as named in the export headers).

Of the 32 sources, none used OCR and they range from 1 to 33 pages, so you can compare short and long documents, but you cannot
say anything about scanned documents without adding some.

## 1. Set up

```bash
cd backend
pip install -r requirements.txt            # add: pip install -r requirements-rag.txt   for real semantic embeddings + FAISS
cp .env.example .env                       # set GROQ_API_KEY and GROQ_MODEL
python verify_setup.py --pdf path/to/one_original_judgment.pdf     # every line should be PASS (SKIP = not verified)
python -m lexeval.check_models             # confirms GROQ_MODEL exists on your key
mkdir -p eval_data/docs                    # put the ORIGINAL judgments here as doc_1.pdf, doc_2.pdf, ...
```

## 2. Build verified ground truth (the slow, important part)

```bash
python -m lexeval.parse_exports  /path/to/exports  eval_data/old_predictions.json     # old system outputs, parsed
python -m lexeval.make_review_sheet sheet eval_data/old_predictions.json eval_data/review_sheet.csv
```

Open `review_sheet.csv` in Excel. For each row, open the **original** judgment and fill `verified_value`:
copy the tool value if it is right, type the correct value if not, `ABSENT` if the document does not contain it; lists use ` | `;
`judgment_outcome` is one of Convicted, Acquitted, Bail Granted, Bail Rejected, Allowed, Dismissed, Directions Issued, Unknown.
Expect 10-15 minutes per document. **Do not accept tool values without checking**: that makes the evaluation circular.
Have a second person independently label at least 8-10 documents and compute agreement (`python -m lexeval.agreement a.csv b.csv --key doc_id,field --col verified_value`).

```bash
python -m lexeval.make_review_sheet gold eval_data/review_sheet.csv eval_data/gold.json
```

Split your documents **before** looking at results: about a quarter as a *development* set (you may fix prompts and thresholds on
these) and the rest as the *test* set (score once, report these). Keep the split list.

## 3. Score the OLD system (free, no API calls)

```bash
python -m lexeval.score_predictions --pred eval_data/old_predictions.json --gold eval_data/gold.json --per-doc
```

You get per-field accuracy/F1 with 95% bootstrap intervals, a macro mean, and results by source length (<=2, 3-8, >8 pages).
Only documents you actually verified are scored.

## 4. Run the NEW system and compare (needs the Groq key; one fixed model, recorded)

```bash
python -m lexeval.run_extraction --docs eval_data/docs --gold eval_data/gold.json \
       --model $GROQ_MODEL --systems regex,llm_truncated,llm_semantic --out eval_out
python -m lexeval.score_predictions --pred eval_data/old_predictions.json --compare eval_out/predictions/llm_semantic__<model>.json \
       --gold eval_data/gold.json --names old,new
```

`llm_truncated` re-creates the old head+tail behaviour with the same model, which is the clean comparison for "does reading the whole
document help"; the parsed exports differ from it by model, prompt and date, so treat old-vs-new as a *system* comparison, not an ablation.
`run_extraction` also reports the unsupported-output rate (extracted names/numbers not found in the document text) and results by length.

## 5. Evaluate document Q&A (the RAG layer)

Write `eval_data/qa_gold.json` (template: `lexeval/templates/qa_gold_template.json`): per document 3-5 **answerable** questions with the
**exact sentence from the judgment** that answers each (copy-paste; `evidence`), plus 1-2 **unanswerable** questions.
Write questions the way a user would, not by reusing the evidence wording (otherwise you only test keyword matching).

```bash
python -m lexeval.rag_eval --docs eval_data/docs --qa eval_data/qa_gold.json --chunkers semantic,fixed1000   # retrieval only, free
python -m lexeval.rag_eval --docs eval_data/docs --qa eval_data/qa_gold.json --llm                          # + answers (Groq calls)
```

Retrieval: how often the evidence chunk is in the top 1/3/5 for BM25, dense and hybrid, and whether semantic chunking beats plain
1000-character windows. With the `--llm` flag: answered rate, correct refusals, `grounded` rate, citation precision. Read `rows` in
`rag_results.json` and rate a sample of answers by hand (correct / partly / wrong, and whether the citation supports it) - the automatic
numbers are proxies. **Install `requirements-rag.txt` first**, otherwise "dense" is only lexical.

## 6. Similar-case search

The 21-case corpus is hand-written, so results say little about real case law. To evaluate properly: collect >= 100 real judgments as `.txt`,
pool candidates with `python -m lexeval.retrieval pool ...`, have two people grade them, then `python -m lexeval.retrieval eval ...`.

## 7. What you can and cannot claim with ~30 documents

* Report per-field results **with confidence intervals** and the per-document table; intervals will be wide (expect +/- 5-15 points).
* Say "on N documents from <courts, years>", state the model id and run date, and that labels were produced by <who>, agreement <kappa>.
* You can claim a difference only if the paired comparison's interval excludes 0; "numerically higher" is not a result.
* You cannot claim performance on scanned documents, other courts/languages, or "legal correctness"; the grounding check is lexical.
* Never score on documents you tuned on, and never fill a number you did not compute. Keep `eval_out/` and `eval_data/` so every figure can be regenerated.
