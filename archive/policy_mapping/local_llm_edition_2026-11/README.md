# Local LLM policy mapping

This edition runs the FAO Global Roadmap v2.0 workflow on your computer. It shares the API edition’s five-agent rules 2.7, methodology 2.2 and Roadmap Matching Criteria 2.8, including all 129 criteria. Docling extracts the PDFs locally, and llama.cpp runs all five agents, the table reader and the independent image reviews. Evidence checks, omission closure, reconciliation, partial export, and the **Policy Actions** and **Policy Targets** sheets use the shared workflow.

## Clean browser-managed package

Extract **FAO-Local-Policy-Mapping-Clean.zip** and open the launcher at the top of the new folder. First launch may prepare Python and libraries. The browser opens at `http://127.0.0.1:8507/` before fetching model weights. Choose Qwen3-VL 2B or 4B under **Models and hardware**, then click **Prepare and start model**. The browser shows download progress and the active model settings. Open **Policy workflow** when the model is ready.

Automatic mode reads CPU cores, RAM, graphics adapters and available GPU memory. It selects a context and cache configuration and shows the verified offload count. Docling runs on the CPU. If the GPU runtime fails, the browser reports why it selected CPU inference. Close and reopen the launcher before changing the active model. Use a separate workflow to compare the 2B and 4B results.

Models and runs live under `App/local_LLM_policy_mapping/`. The `Support/` folder contains the timing viewer and publisher links for manual downloads. Use `python3 -m local_LLM_policy_mapping.build_package --clean --output FAO-Local-Policy-Mapping-Clean.zip` from the source project to rebuild this edition.

## Legacy portable package

1. Send **FAO-Local-Policy-Mapping.zip** from this folder’s `dist/` directory. Extract the entire ZIP into a writable folder. You can rename the folder or put it in another location.
2. On **64-bit Windows**, double-click **Launch Local Policy Mapping.cmd**. On **macOS**, double-click **Launch Local Policy Mapping.command**. Open the launcher from the extracted folder.
3. Wait for setup to finish and the browser to open. If it does not open automatically, go to [the local console](http://127.0.0.1:8506/). Keep the terminal open while working.

The launcher resolves all package paths from its own location. It automatically prepares Python, its libraries, the appropriate llama.cpp runtime, and the Docling and Qwen model files when they are missing. First setup needs internet and several gigabytes of disk space. The prepared package opens offline on the same computer from the same location. There are no cloud credentials or provider charges. [Portable Python source](https://github.com/astral-sh/python-build-standalone/releases/tag/20261026), [llama.cpp runtime](https://github.com/ggml-org/llama.cpp/releases/tag/b12004), [Qwen vision model and projector](https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct-GGUF/tree/bdc4688)

On Windows, the launcher reuses a working package interpreter when one is already present. On a fresh setup it looks for x64 CPython 3.12 through active environments, PATH, Windows Python registrations, and the `py` launcher. If it finds a compatible installation, it uses that Python to create the tool's local environment. Setup installs the tool's libraries into that environment. Portable Python is the fallback when discovery finds no compatible interpreter.

On x64 Windows, the normal launcher checks for an NVIDIA GPU and prepares the pinned Vulkan runtime when one is detected. This adds a one-time 36 MiB download. The launcher reports how many model layers fit on the GPU. If automatic GPU startup fails, it tries eight GPU layers with the same context size before falling back to CPU. **Launch Local Policy Mapping (GPU).cmd** requires GPU offload for policy inference and shows the error if setup or startup fails. Docling PDF extraction uses the CPU. **Launch Local Policy Mapping (CPU).cmd** selects CPU mode. Close the previous launcher before switching modes. For an in-progress CPU run, use the CPU launcher to keep the run's frozen model configuration. Start a new run to compare GPU timings.

**Launch Local Policy Mapping (GPU 6 GB).cmd** is an optional benchmark preset for new runs. It uses a 24,576-token context and an 8-bit KV cache to free GPU memory for more model layers. The smaller context can limit large requests, and changing cache precision can change model outputs. Use the standard GPU launcher when you need the 65,536-token context. Compare both timings and extraction results on the same pages before choosing a preset for a full document.

If a setup download fails, open **Download setup files.html** in the extracted package. Use the publisher link or get the exact file from an approved mirror or a working installation. Save it at the listed path and reopen the same launcher. Setup checks the file against its SHA-256 and reuses verified files. On Windows, the Docling downloader verifies certificates against the Windows trust store. Docling setup errors are saved in `local_LLM_policy_mapping/runtime/docling-setup-error.log`. [Windows certificate verification in Truststore](https://truststore.readthedocs.io/en/latest/)

After the browser opens, upload PDFs, enter their country and create a workflow. Choose **Run all remaining stages** or run individual checkpoints. Workbooks, audit logs and delivery ZIPs are saved under `local_LLM_policy_mapping/outputs/` inside the extracted folder. Use the delivery ZIP to share a completed run. The original shareable package contains code and reference files. It excludes policy uploads, saved runs, virtual environments and credentials.

Close the app before moving a prepared folder. The launcher finds the moved model files and prepares a Python environment at the new path if needed. To avoid downloading the large model files again, you can copy a prepared `local_LLM_policy_mapping/models/` directory into another extracted copy before launching. Python libraries and runtime binaries are specific to each operating system.

## Inspect extraction speed

Open **Workflow view → Logbook** for the workflow event history. After export, **Files** offers the full Excel logbook. To inspect model speed, open **Extraction performance.html** in Edge or Chrome and select the run’s `calls` folder under `local_LLM_policy_mapping/outputs/`. The report uses existing receipts, including those from a run in progress. Select the folder again to refresh. The timing CSV includes request duration, token counts, available llama.cpp timings, and retry attempts. It excludes policy text, prompts, and model responses.

For deeper runtime diagnostics, the launcher-managed server writes `local_LLM_policy_mapping/runtime/llama-server.log`.

## Open from this project

The launch buttons in this folder also work from the complete source project. From the project root on macOS:

```sh
bash "local_LLM_policy_mapping/Launch Local Policy Mapping.command"
```

The launcher can reuse this project’s existing v2.0 Python environment and verified llama.cpp runtime. The `--setup-only` flag prepares resources and exits. The `--model` and `--mmproj` flags select another compatible GGUF pair. With `--app-only`, use an independently managed, loopback-bound llama.cpp server and enter its address and model alias in **Advanced model settings**. [llama.cpp multimodal setup](https://github.com/ggml-org/llama.cpp/blob/master/docs/multimodal.md)

The managed server uses port 8081, a single inference slot and a 65,536-token context. Docling uses the CPU to leave GPU memory available for the vision model. The workflow retains the full prompts, source evidence and criteria. If a request exceeds the context or output limit, the normal recovery and partial-export checks apply. Model decisions can differ between the local and API editions.

## Rebuild the shareable ZIP

From the project root, run:

```sh
python3 -m local_LLM_policy_mapping.build_package
```

The builder includes the files required by the local workflow. The default ZIP is intended for first-time setup on the recipient’s computer. Only share the supplied rules and criteria where you have permission to distribute them.
