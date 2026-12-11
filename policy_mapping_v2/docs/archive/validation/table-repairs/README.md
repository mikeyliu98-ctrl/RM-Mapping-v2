# Table extraction and continuation-context correction

The real nutrition-strategy PDF was rerun locally after the adapter fix. All nine
pages are available for screening, with no failed/unreadable page placeholders.
Pages 4 and 7 validate successfully after overlapping fragments were reconciled
against measured cells in the original PDF. No source text/numbers were generated
or dropped to force the table schema to pass. Where geometry cannot confirm a
repair, the adapter retains text and the original image as an explicit fallback.

Continuation context is bound to the original source: crop tables on PDF pages
4, 5 and the top of 6 use the header on page 3; livestock continuations on 7 and 8
use the header on page 6. The table changes within page 6 remain distinct.
Reader and independent-audit requests include the corresponding original header
image, and receipt validation binds both the pixels and the context association.

All 69 automated tests passed. They include the saved real Docling table failures,
malformed/ambiguous table fallbacks, page/context ownership, image tampering,
header-association tampering, quota accounting, diagnostic export counts, and
one-click/pause-resume workflows with scripted provider clients. Native Windows
execution remains untested. No paid policy-provider calls were made for this fix.

The new local run has only extraction/import completed. It has not been promoted
to a validated mapping. Pages 1 and 9 retain inherited cover/back-cover warnings;
their original evidence remains available. Normal evidence, matching, omission
and final completeness gates remain in force. The original failed run is intact.

Corrected run: `2026-10-30_14-40-47_gpt-6-luna+docling-local`.

See `native-verification.json` for page statuses, source SHA-256, context links and
zero new cloud API calls. `tests.xml` records the automated test results.
