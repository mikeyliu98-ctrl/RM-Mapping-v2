# Making Luna reliable at whole-PDF transcription

Luna is a viable primary transcription model for this document. The saved run demonstrates capacity, not perfect fidelity. The pipeline now gives it better common inputs and exposes unresolved work. It cannot honestly promise perfect extraction from arbitrary PDFs.

## Evidence behind the changes

The two saved 44-page experiments used the same PDF and identical shared inputs. In the earlier run Luna processed all 44 pages without a schema failure. In the later run both Luna configurations failed on actual PDF page 40. This variation matters: schema success in one run did not guarantee another. The detailed source investigation is retained in the later run's `analysis/root_cause_analysis.md`.

Luna low took about 13.5 minutes in the later run; Luna xhigh took about 44.4 minutes, with no improvement in valid-page coverage. Both had 43 valid pages. Low's page 40 had overlapping cells; xhigh exhausted its 16,000-token budget, including 8,875 reasoning tokens. These are observed settings/results for this PDF, not a universal model ranking.

Several mistakes were encouraged by preparation. The page-40 hint incorrectly described 19 rows and six columns, including a blank first row and phantom subdivisions; the visible table has 18 rows and four columns. Native text on asymmetric two-column pages was interleaved by a midpoint heuristic. Embedded crops were retained on disk but never supplied as image inputs. OCR failed on 26 pages because its language data was missing. These problems cannot be fixed by increasing reasoning effort alone.

Other failures need fidelity checks. Low dropped “millions of” on page 7. Xhigh omitted one repeated “Breeding ewes” label on page 30. Image-only honey-jar labels were omitted in one output. Schema validation and block counts did not detect these issues. Assistant spot checks are not a human-reviewed gold reference.

## Implemented in benchmark 1.1

- Common detail crops are transmitted, including large-table halves and large-figure quadrants. The crop plan is derived before any model runs, with explicit limits, source boxes, references and hashes.
- English OCR data is pinned and bundled within this folder. Readiness is visible before a run; each actual OCR outcome is logged. Other languages use an explicit language-data folder.
- Native line positions determine the columns. Source line roles, columns and bands support both the prompt and independent order checks.
- Clearly uncertain detected table grids are withheld from the request. Source images and table regions remain; full detector output stays in diagnostics. Candidate grids are never treated as verified truth.
- Prompt v2 emphasizes verbatim qualifiers, repeated source labels, single transcription of overlapping image views, visible table topology and explicit unresolved structure. Known geometry is attached locally from source-region IDs; models return null boxes. The JSON schema remains `pdf-content-v1`.
- The default output budget is 32,000, including reasoning. Model settings remain explicit. There are no hidden changes to reasoning or unsupported settings.
- Source checks catch missing native/OCR word occurrences and column-order disagreements independently of block divisions. They produce a prioritized review queue and do not claim that native/OCR agreement proves fidelity.
- Complete blocks survive a malformed or truncated response. Invalid table wording can be retained as unstructured text with a source image. Unfinished cells are not invented. The page remains partial, the raw call remains failed, and a recovery trace preserves the distinction.

The Streamlit inspection and Excel workbook expose source checks and recovery separately from model page status and reviewed-reference scores. Existing saved experiments, the policy benchmark and the five-agent production pipeline are preserved.

## What offline verification establishes

`outputs/improvement-verification/preparation-check.json` records the complete real-document preparation. OCR no longer raises errors on this PDF; a page with no recognized text remains an explicit empty-result fallback. Synthetic scan tests also check exact recognized wording, missing-language fallback and actual image transmission.

`outputs/improvement-verification/saved-response-checks.json` replays the new checks on immutable old responses. It catches low's missing “millions of”, xhigh's missing repeated label, and the page-7 column-order problem. Recovery retains six complete blocks from each low page-40 attempt, including the invalid table's wording as unstructured text. Four complete early blocks survive xhigh's truncated page-40 JSON. None of these recovered pages is marked complete or treated as a schema success.

This is pipeline verification. It does **not** establish how much a new Luna response improves with the new inputs. Extra close-ups increase input size and may affect runtime/cost. English OCR can misrecognize photographs or non-English text, and the new layout detector can still be wrong. Reviewed reference evaluation is needed to settle fidelity, page attribution and table structure.

## Next experiment and acceptance criteria

Start a fresh full-document run with the account's exact Luna model ID, explicit low reasoning, hybrid input, English OCR, shared detail crops and the 32,000-token budget. Retain a Sol comparison under exactly the same preparation if comparing models. Refresh verified pricing; unavailable exact-model rates must remain unavailable. Do not compare old and new costs as if their inputs were identical.

Have a human correct reference pages 2, 7, 8, 12, 16, 24, 30, 40, 41 and 44 against the PDF first. These cover image text, asymmetric columns, merged tables, repeated labels, the failing agenda, logos and photographic content. Then review the remaining pages and a separate held-out PDF with scans and unfamiliar tables. An output from Sol is a draft, not automatically a gold reference.

Assess exact wording/numbers, missing and unsupported content, reading order, row/column spans, actual PDF-page attribution and printed labels. Repeat the full Luna run to measure variability. Require every readable item to be accounted for, each uncertain region to retain its source image, and no unresolved page to be certified complete. Block count is not an acceptance criterion.

For operational use, Luna can handle the common case while flagged regions remain reviewable. A later, explicitly separate repair workflow could ask Luna again about only flagged regions and preserve the original response, repair prompt, evidence and decision. That workflow should have its own quality/cost results; feeding model-dependent corrective inputs into the raw benchmark would compromise the shared-input comparison. Human verification remains necessary for a claim of complete fidelity.
