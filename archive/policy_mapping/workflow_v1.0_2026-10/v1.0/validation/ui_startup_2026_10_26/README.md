# Startup and country-field responsiveness

The screenshot stopped after the header/sidebar because `saved_workflows()` called `list_runs()`, which opened every saved workflow, recalculated costs from all raw API receipts, and could recover historical worker state before rendering upload controls. A native file-handle inspection confirmed the live server was reading a historical `10-22-01` call receipt during page startup. Country entry triggered the same full-page path again. Cloud-offloaded Python runtime files also caused separate cold-import delays.

`list_runs()` is now a read-only picker inventory. It reads compact saved fields from locally available manifests, skips macOS cloud-placeholder data, and never loads/reconciles runs, receipts, or logbooks. Opening a selected workflow still performs detailed state/cost loading. Upload/current-workflow controls render first. Each provider catalog loads once per browser session, while explicit refresh keeps its existing behavior.

The idle stuck web server was restarted on its original port 8504; no model worker was interrupted. Native download requests were accepted for the 1,973 offloaded Python code/cache files (26.78 MB) in this project's environment. No cloud-sync preference was changed and no model API call was made.

`check_ui.py` uses the real app, real 16-workflow inventory and real cached model catalog, with credentials cleared and historical receipt loading forbidden. It verifies the uploader/create controls remain visible after entering Ethiopia. `verification.json` records about 0.015 seconds for history, 0.20 seconds for the initial script after dependency imports, and 0.046 seconds for the country rerun. These are local Streamlit script timings, excluding browser/network overhead and cold dependency imports.

Regression checks cover metadata-only/read-only history, cloud placeholders, damaged history, one catalog read across a country edit, and existing UI/controller controls. An initial real-creation test hit its 20-second cold-file timeout; it passed after dependency restoration. `tests.xml` records the final targeted regression results.
