# Source trace audit of the three v4 runs (25 November 2026)

Runs: 10:42, 12:02:33, 12:02:35 (same Stage 2 extraction, recall balance v4). Source: The Livestock Bill 2024
PDF uploaded by the user, SHA-256 e98ca7c4…, byte-identical to the PDF the runs used.

Method: every exported policy action's evidence quote was searched on its cited PDF page(s) in two
independent texts: the PDF text layer (pdftotext) and a fresh Tesseract OCR of the 300 dpi page images
(not the workflow's own extraction). Matching ignored spacing and punctuation. Quotes scoring below
0.93 were checked by eye on the page image (pp. 19, 20, 21, 24, 59, 60, 62, 64).

| Run | Rows | Exact | Scan noise only | Confirmed on page image | Not traceable | Quote with scan characters | Wrong clause | "Proposal only" descriptions |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 10:42 | 235 | 188 | 31 | 16 | 0 | 2 | 1 | 13 |
| 12:02:33 | 236 | 187 | 32 | 17 | 0 | 2 | 0 | 20 |
| 12:02:35 | 245 | 193 | 36 | 16 | 0 | 1 | 1 | 72 |

All 716 rows trace to text printed on the page they cite. No row cites the wrong page.

Findings:
- Wrong clause citations: 10:42 row 60 "§15(3)" is printed §18(3) (p. 25); 12:02:35 row 51 "§13(3)" is §14(3)(a) (p. 21).
- Quotes carrying scan characters not printed in the Bill: 10:42 row 51 ("nvTstockinputf", "office^", p. 21),
  10:42 row 69 ("■"), 12:02:33 row 144 ("ünless"), 12:02:33 row 194 and 12:02:35 row 204 ("beyOnd").
  Many other quotes keep the scan's split words ("l ivestock"); the words are right, the spacing is not.
- No description contains a number absent from its quote and page; descriptions that differ from their quote
  are rewordings or name the actor from the clause's opening words.
- "Proposal only…" status text at the start of descriptions: 13, 20 and 72 rows (v4 regression).
- Rows from the Schedules (pp. 70-72): 24, 28, 27; from the explanatory memorandum (pp. 80-83): 7, 5, 3.

Row-by-row results: `Source_trace_audit_3_runs_2026-11-25.xlsx` (delivered in chat).
