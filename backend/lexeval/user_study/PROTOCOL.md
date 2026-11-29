# User study protocol (draft – needs your institution's ethics/consent approval before running)

**Question.** Does the tool's plain-English output improve comprehension of Indian court judgments for non-lawyers, compared with reading the judgment alone?

**Design.** Within-subjects, counterbalanced. Each participant reads two *different* judgments (A, B; similar length/difficulty):
one in the **raw** condition (original text only), one in the **tool** condition (tool's summary + plain-English explanation + original available).
Half the participants see raw→A, tool→B; half raw→B, tool→A (order also alternated).

**Participants.** Target >= 20 (law students and general-public volunteers; record year/background). Compute nothing about "significance" until data exist.

**Materials (you must create).**
1. Two judgments, 3–6 pages each.
2. 5 multiple-choice comprehension questions per judgment (facts, section involved, outcome, relief, who appealed). Answer key written from the *original judgment* and checked by a law student/lawyer.
3. Fixed time limit (e.g., 15 min); record completion time.
4. SUS questionnaire (10 items, 1–5), answered after the tool condition. Add 2 free-text questions: "What was confusing?" "Did anything look wrong?"

**Faithfulness check (essential).** A qualified legal reviewer compares each tool-generated summary against the judgment and marks factual errors. Report the error rate; a summary that is easy to read but wrong is a negative result, not a positive one.

**Data files.** `results.csv` (participant,condition,score,time_s) and `sus.csv` (participant,q1..q10). Analyse with `python -m lexeval.user_study.analyze`.

**Ethics.** Informed consent, anonymised IDs, voluntary participation, no personal data in judgments beyond public court records. State approval/exemption in the paper.

**Threats to report.** Small sample, student participants, learning effects, question quality, LLM non-determinism, judgments chosen by authors.
