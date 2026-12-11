# Benchmark-gap improvements — 23 November 2026

The [mapping safeguards replay](mapping-safeguards-replay.md) covers the follow-up
audit of `2026-11-24_11-28-54_gpt-6-luna`. To reproduce it with the command
below, use `--mapping-safeguards` and that run directory. It verifies the saved
lettered citation correction, cross-page source evidence and the bounded
comparison queue against the original PDF and frozen Roadmap criteria.

The [24 November replay](gap-audit-replay-2026-11-24.md) covers the follow-up
fixes for missing stakeholder seats, verified legislative context, Roadmap
comparisons and source repairs. To reproduce it with the command below, add
`--gap-audit`, select the saved run `2026-11-24_08-08-27_gpt-6-luna`, and choose
a report path outside that run.

These changes address failures found while comparing the saved Livestock Bill
outputs with the reviewed benchmark. They change the v2 workflow's preparation,
routing and controlled recovery. The 129 authoritative Roadmap criteria, the
original PDF, historical workflows and benchmark workbook are preserved.

## Implemented behavior

1. **Route by intervention as well as sector.** Strong participation/rights,
   data and resource-management cues can open relevant additional domains.
   At most two additional Other domains are opened. Each comes with its entire
   specific family; a passing specific Action takes priority over Other.
   The version 6 schema requires all supplied Other alternatives to be assessed
   when no specific survives. Earlier response schemas remain readable.
2. **Supply source-bound governing context.** Original operative clause numbers,
   cross-page introductions, institution headings, applicable objects/principles
   and definitions are supplied with explicit roles and page/hash references.
   Related sibling functions are not automatically the candidate's outcome.
   A memorandum or definition cross-reference cannot override the original
   numbered provision. Failed refreshes do not keep stale candidate contexts.
   Native text is cached under the verified PDF hash, up to four documents.
3. **Recover questionable exclusions selectively.** Source-verified instrument
   errors, verified locator conflicts, materially expanded evidence/options and
   uncompleted matching conflicts can receive one focused Agent 5 review.
   Ordinary agreed exclusions and unchanged completed majority decisions are
   not reopened. Bad source evidence, duplicates and transport failures are
   not converted into analytical inclusion votes.
4. **Keep corrections separate from source evidence.** A supported instrument
   correction changes the exported classification, preserving the Stage 5
   candidate, quote, locator and visual proof. Passing options require complete
   and consistent component assessments against canonical supplied criteria.
5. **Bound costs and preserve progress.** At most 12 focused reviews per document,
   four at once, under existing provider retry and whole-run spending limits.
   Dispatch is checkpointed before requests. Completed reviews require original
   provider receipts for reuse. A failure retains the previous decision and lets
   other candidates finish. No manual review is requested. Stage 7 continues to
   discover additions rather than revalidate the existing Stage 6 ledger.

## Verification

| Check | Result |
| --- | --- |
| Full v2 workflow suite | 352 passed |
| Final recovery/arbitration/export regression subset | 59 passed, including the additional majority-decision regression |
| Legacy workflow and shared production regression checks | 62 passed |
| Original model benchmark, PDF benchmark and workflow interface imports | Passed; no job started |
| Saved Livestock Bill replay | 333 candidates, zero API requests |
| End-to-end classification repair | Correct label retained in Stage 6, Stage 7 and the final Excel workbook; source candidate unchanged |
| Source/identity/criteria failures | Invalid recovery refused; unrelated candidates continue |
| Interrupted, failed or tampered review reuse | Original exclusion retained; no automatic duplicate request |
| Version-only context changes | Do not trigger another analytical request |

The full suite and final subset overlap; do not add their counts. Test documents
and provider responses used for end-to-end tests are synthetic. SDK/network
responses are replaced locally; real controller, source gates, request receipts,
schema parsing, reconciliation and Excel export code execute.

The saved-input replay is [offline-replay.md](offline-replay.md). It verifies that
Marketing Board representation can receive 9O, the genotyping laboratory is
correctly bound to §52(d) across PDF pages 45–46, the criteria remain unchanged,
and the recovery limit is enforced. Median options per candidate: 16; p95: 30;
maximum: 42. This is input preparation and selection, not a new model judgment.

**Actual paid API requests: 0. Actual API cost: $0.** No new model accuracy,
semantic coverage or repeatability percentage is claimed. The reviewed
benchmark is a comparison reference, not an instruction to force a row count.

## Use and reproduce

Create a new workflow using the latest rules. Reuse the saved PDF extraction
when testing the policy stages. Older frozen results remain historical results.

From the project folder, the saved-input replay can be repeated with:

```sh
POLICY_WORKFLOW_VERSION=v2.0 policy_mapping_workflow/v2.0/.venv-macos/bin/python \
  policy_mapping_workflow/v2.0/validation/benchmark-gap-recovery/replay.py \
  --run policy_mapping_workflow/v2.0/outputs/2026-11-23_10-49-08_gpt-6-luna \
  --report policy_mapping_workflow/v2.0/validation/benchmark-gap-recovery/offline-replay.md
```

This command writes only the replay report. It does not execute any model call
or change the saved workflow.
