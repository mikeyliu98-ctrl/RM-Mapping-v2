# Paper baseline runs and benchmarks (26 Nov 2026)

Moved here from `policy_mapping_v2/outputs/` on 11 Dec 2026, when the rest of `outputs/` was deleted.
The code snapshot for these runs is `../v2.0_legendary_2026-12-02/` (tag `v2.0-legendary`), which excludes `outputs/` by design.

| Folder | Contents |
|---|---|
| `runs/` | The six paper runs on Kenya Vision 2030, all with profile `contextual_v2_8_recall_balance` (sha256 bb26e972...): 20-44-24, 21-29-26, 21-29-30, 17-52-01, 18-18-10, 18-18-11. Each holds its frozen profile, logbook, exact model requests and replies, and result workbook. |
| `benchmarks/` | Accuracy benchmarks: Kenya Vision 2030 v4 (26 Nov) and Livestock Bill 2024 v3 (25 Nov). |
| `reviews/` | Key Findings deck and the two Livestock Bill review notes (24 Nov). |
| `_validation_2026-12-03/` | general-v1 validation scratch: code archives, prompt-cache change archive, cache and replay reports. |
| `outputs_index_2026-12-02.md` | The former `outputs/README.md` index of the 15 active runs (nine of those run folders were deleted). |

To reopen a run in the console, move its folder back into `policy_mapping_v2/outputs/`.
