# prompt-cache-v1 (8 Dec 2026): cheaper Stage 6 requests, and the paper baseline restored

Profile: `contextual_v2_8_cache_v1` (pilot, chosen in the console under *Models and reasoning → Rule profile*).
The default stays `contextual_v2_8_general_v1`. No paid run has been made with this profile yet.

## Why

The model provider stores the start of each request for a while. When a later request starts with
exactly the same text, that part is billed as *cached input*: USD 0.01 instead of 0.125 per million
tokens for GPT-6 Luna (writing a new start costs 0.125, more than ordinary input at 0.10).

In the six working-paper runs almost nothing was reused. `tools/cache_report.py` on those runs:

| Run | Calls | Read from cache | Cost (USD) | Stage 6 cost (USD) |
|---|---:|---:|---:|---:|
| Law R1 (20-44-24) | 900 | 9% | 5.46 | 4.63 |
| Law R2 (21-29-26) | 925 | 10% | 5.49 | 4.92 |
| Law R3 (21-29-30) | 890 | 9% | 5.50 | 4.81 |
| Plan R1 (17-52-01) | 388 | 5% | 2.68 | 2.40 |
| Plan R2 (18-18-10) | 334 | 8% | 2.25 | 1.92 |
| Plan R3 (18-18-11) | 382 | 8% | 2.52 | 2.29 |

Stage 6 (matching and validation) is 85–90% of every run's cost. Each matching request started
differently because (1) its response format listed the candidate's own Roadmap options, and
(2) the criteria block depended on each candidate's options (Law R3: 350 different option sets in
415 matching calls). The general-v1 reordering (3 Dec) helps only calls whose option sets are
identical: about 15% of matching input.

## What the pilot profile changes

Only how Stage 6 requests are packaged. The rules, criteria, candidates and evidence each agent sees
are the same as in general-v1.

1. **One response format for every matching call.** It no longer lists option numbers. Python checks,
   as before, that every assigned option was assessed exactly once and that nothing else was added;
   if not, the request is repeated once with the error, as before.
2. **Shared start per Roadmap domain.** The first message holds the fixed task text and the criteria of
   the candidate's own domain (which every candidate of that domain receives anyway). The candidate's
   other options follow in a second message, in a fixed order, then the candidate itself.
3. **Warm-up.** In Stage 6, the first request with a given start is sent alone. Requests with the same
   start wait for it (at most 2 minutes), so they can read the cache instead of all writing it at once.
4. **Cache key.** OpenAI requests carry a `prompt_cache_key`, so requests with the same start go to the
   same cache. (Claude requests already mark their shared start since general-v1.)

Agent 5 validation keeps the general-v1 order (shared criteria first) and also uses the warm-up.

Expected effect, estimated from the Law R3 requests if caching works as well as it can: about 84% of
matching input and 66% of validation input could be read from cache, against 1% and 13% in the paper
runs. That would lower Stage 6 from about USD 4.8 to about USD 1.5 per law run. Real savings will be
lower (cache expiry, requests that overflow the cache); the pilot run will show the true figure.

## What to watch in the pilot

- Cost and cache share per stage: `tools/cache_report.py` (below).
- Incomplete matching reviews (`DOMAIN_REVIEW_INCOMPLETE` in the logbook). The single response format
  no longer forces one field per option, so the model may omit an option more often; each omission
  costs one repeated request.
- The provider must accept `prompt_cache_key`. If the first Stage 6 request fails with an
  "unsupported parameter" error, tell the maintainer; the key can be switched off in the profile.
- Results: compare the pilot's workbook with general-v1 runs of the same document. The content sent
  is the same but its order changed, so decisions can shift a little. Re-run the benchmark gates
  (85% run-to-run agreement) before adopting the profile.

## Cost report

```sh
policy_mapping_v2/.venv-macos/bin/python -m policy_mapping_v2.tools.cache_report \
    policy_mapping_v2/outputs/<paper run> policy_mapping_v2/outputs/<pilot run> --out cache-report.md
```

It lists calls, input tokens, the share read from and written to the cache, output tokens and cost
for each stage and agent, and compares the runs.

## Fixes to general-v1 in the same change (paper baseline restored)

The review of 3 Dec (`docs/reviews/general-v1-validation-2026-12-03.md`) found that general-v1 changed
the working-paper profile `contextual_v2_8_recall_balance`. These changes now apply only to the
general profiles:

- the plan-cue wording patterns (`operates`, `maintains`, `has been given`, …) and page-header filter;
- the description clean-up before export;
- the 14th Policy Actions column (`second_Roadmap_Action_linkage`). Older profiles export 13 columns
  again, and the workbook check accepts both layouts, so the paper workbooks pass it again;
- the validation-request order;
- two changes the review had missed: the action matching schema of every profile had gained a
  `second_Roadmap_Action_linkage` field, and the matching task text of every profile had gained a
  sentence about it.

Checked against the paper code (commit 14418b7): the older profiles' instructions, criteria, data
schemas, matching requests, plan cues, Bill list cues, validation requests and exported workbook are
identical. Their profile fingerprints still differ, because general-v1 code lives in files those
fingerprints cover; to reproduce a paper run exactly, use commit 14418b7.

Numeric zero-target re-check (general-v1): it is now purely additive. The first pass keeps the page
complete; a failed re-check is logged (`NUMERIC_ZERO_TARGET_RETRY_FAILED`) and never turns the page
into an error.

## Files

- New: `workflow/prompt_cache.py`, `export/secondary_rows.py`, `tools/cache_report.py`,
  `tests/test_prompt_cache_v1.py` (15 tests).
- Changed: `rules/profiles.py`, `matching/matching_v28.py`, `matching/matching_checkpoints.py`,
  `matching/validation_payload.py`, `matching/mapping_recovery.py`, `workflow/transport.py`,
  `workflow/bridge.py`, `workflow/page_runner.py`, `evidence/plan_coverage.py`, `core/schemas.py`,
  `core/config.py`, `core/excel_writer.py`, `core/export_validator.py`, `core/deterministic_validator.py`,
  `core/orchestrator.py`, `export/proposal_export.py`, `app/console.py` (rule-profile selector),
  two general-v1 tests updated to the gated behaviour.
- Not changed: the general-v1 policy rulings and the Kenya-derived examples in `matching/general_rules.py`
  remain open (see the 3 Dec review).
