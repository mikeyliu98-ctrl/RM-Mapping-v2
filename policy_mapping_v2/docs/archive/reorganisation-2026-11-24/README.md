# Reorganisation of 24 November 2026

**Goal:** make workflow v2.0 a single, self-contained product, and archive every older tool by function and version.

## What changed

- **One package.** `policy_mapping_workflow/v2.0` became [`policy_mapping_v2/`](../../README.md), with one subfolder per workflow stage. Previously its modules sat in a single flat folder.
- **No outside dependencies.** v2.0 used to import 93 files from five other tools in the parent folder: the original five-agent tool, the PDF content benchmark, the local PDF extraction tool, the local LLM edition and the model benchmark. A function-level reachability analysis showed that only **50** of those files are actually used. Those 50 were copied into `core/`, `pdf_content/`, `model_catalog/`, `extraction/local_ocr/` and `local_llm/`. Nothing is imported from the archive anymore.
- **One place for rules.** The rulebooks, methodology notes and Roadmap criteria moved into [`rules/`](../../rules/README.md). Every folder location is defined once, in `paths.py`.
- **Dead code removed:**
  - The cloud and local-Qwen PDF extraction paths and the recovery button that went with them. v2.0 accepts only the Docling backend, so these could not run.
  - The superseded Windows launcher module.
  - About 560 lines of benchmark-only functions in the copied modules.
- **Launch and setup simplified.** There is one launcher per platform and one single-version `bootstrap.py` with its own `requirements.txt`. Unused packages were removed from the requirements: FastAPI, uvicorn, odfpy and striprtf.
- **Code fingerprint.** It now covers exactly the package code and rule files, with paths relative to the project root, so moving the project folder no longer changes it.
- **Documentation.** Every code folder has a `README.md` generated from module docstrings. `outputs/README.md` indexes every run.
- **Nothing analytical changed.** Prompts, rules, criteria, schemas and decision logic are byte-for-byte the originals apart from import paths. All 67 v2.0 run folders (243,712 files) were moved without being rewritten.

## Proof

| Test run | Result |
|---|---|
| [Before, old layout](test-logs/1-before-reorganisation.log) | 521 passed |
| [New package, old environment, originals still present](test-logs/2-new-package-old-environment.log) | 520 passed |
| [After cut-over: environment moved, originals archived](test-logs/3-after-cutover-originals-archived.log) | 520 passed |
| [Final: after import pruning and documentation](test-logs/4-final-after-docs-and-cleanup.log) | 520 passed |

The one test dropped was the `v1.0` case of the old version-switching bootstrap, which no longer exists.
Tests were updated only where they asserted old file paths or the old bootstrap interface.

## Compatibility

- Saved runs store absolute paths such as `…/policy_mapping_workflow/v2.0/outputs/<run>`. In the project folder, `policy_mapping_workflow` is now a link to `archive/policy_mapping/workflow_v1.0_2026-10/`, and that folder's `v2.0` is a link back to `policy_mapping_v2/`. Every old path therefore resolves.
- A run created before the reorganisation is frozen to its own code fingerprint, which was already true after any code update. Use **Prepare policy continuation** to continue it with the current code.

## Scripts in this folder

| Script | Purpose |
|---|---|
| `migrate.py` | Builds the package from the archived sources and rewrites imports. It is re-runnable and never deletes anything. |
| `patch.py` | Path fixes, dead-code removal, new entry points and test updates. Every edit checks that its anchor text exists. |
| `prune_imports.py` | Removes imports left unused by the pruning, but keeps any name another module imports from that file |
| `check_imports.py` | Static check that every import resolves inside the package |
| `write_docs.py`, `index_outputs.py` | Regenerate the folder READMEs and the run index |
| [`module-map.md`](module-map.md) | Every old import path next to its new one |

The scripts expect the original layout as it was on 24 November 2026. They are kept as a record of the reorganisation, not for routine use.

## Deleted with approval

About 10.8 GB was removed: older outputs of the archived tools (one per tool and version was kept), old Python environments, scratch folders and duplicate packages. All v2.0 outputs were kept. See [`archive/README.md`](../../../archive/README.md).
