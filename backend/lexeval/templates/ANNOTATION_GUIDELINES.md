# Annotation guidelines

**Dataset.** 50–100 judgments from public sources you are permitted to reuse (e.g. Supreme Court of India / High Court websites, official portals; check each source's terms and cite them). Include >= 15 scanned documents and a mix of short (<8k chars), medium and long (>30k chars) judgments, and several courts and case types. Do **not** pick only documents where the tool works. Record how documents were sampled.

**Splits.** Keep every document unseen by prompt development. If you tune the prompt, tune on a separate dev set (10–15 docs) and report only on the test set.

**Fields (copy as written in the document).**
- `court`, `case_number` (full, e.g. "Writ Petition (Civil) No. 494 of 2012"), `judgment_date`
- `complainant` = petitioner/appellant/complainant; `accused` = respondent/accused (first-named party)
- `judges` = bench members only; `lawyers` = counsel named for parties; `sections_involved` = statutory provisions/articles *relied on in the judgment* (cap: first 10 as in the app)
- `judgment_outcome` ∈ {Convicted, Acquitted, Bail Granted, Bail Rejected, Allowed, Dismissed, Directions Issued, Unknown} (the app's label set)
- Absent field → `null` / `[]` (such cases are excluded from that field's accuracy).

**Process.** Two annotators label independently on >= 20 shared documents; compute kappa with `lexeval.agreement`; resolve disagreements by discussion; one annotator labels the rest. Report agreement in the paper.

**Retrieval relevance (grade).** 2 = same core legal issue/provision and comparable fact pattern; 1 = shares the statute or topic but different issue; 0 = not related. Two annotators on a shared subset; report weighted kappa.

**OCR references.** Type the exact text of 1–2 pages for >= 10 scanned PDFs (`refs/<id>.txt`).
