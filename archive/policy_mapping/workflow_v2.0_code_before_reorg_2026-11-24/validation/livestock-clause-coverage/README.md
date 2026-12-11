# Livestock Bill clause coverage replay

The replay used the original 83-page Livestock Bill PDF and the two saved Stage 3 drafts from November 16, 2026. The older draft had 343 actions and the newer draft had 292. Both had zero targets. The test used the production request and evidence-checking code with an offline provider fixture. It replayed the saved quote recovery responses on pages 19 and 20, scripted the independent image confirmations, and injected the page 20 connection failure. The original runs were kept intact.

| Actual PDF page | Finding | Test outcome |
| --- | --- | --- |
| 19 | The draft added approval of breeding animals. The source lists approval of stud identification and registration of breeding animals. | The corrected action passed source verification and was retained. |
| 20 | The original-page audit lost its connection after Stage 5 had processed other pages. | The replay preserved other verified actions and recorded page 20 as unresolved. |
| 22 | Section 15(3) was already captured as providing relevant information. The older draft's quote extended to the next page. | Both drafts recognized as covered, with zero follow-up requests to this page. |
| 45, 81 | The explanatory memorandum repeats the animal genetic resources gene bank measure in section 52(b). | Kept the numbered provision on page 45 and logged the page 81 duplicate. |
| 59 | Section 83(3) requires a breeder to file returns on animal identity, pedigree and performance. The newer draft missed it. | The older draft was recognized as covered. The newer draft triggered one focused transcription and one independent confirmation before the action passed Stage 5. |

The automated tests also check that a draft lacking exact clause confirmation is dropped and that a memorandum action with distinct wording is retained. The screening and omission rules ask the model to keep paired verbs together for the same actor, object and purpose. The effect of that instruction on live extraction remains unmeasured.

The coverage scan uses recognizable anchors in the original PDF text layer of introduced Bills. A fully image-only page or an illegible native anchor may still require the normal page review. This replay did not re-run Roadmap matching or measure final-workbook repeatability.
