# Policy mapping workflow v1.0

This is the previous eight-stage application, relocated into `v1.0`. Its policy agents, prompts, extraction backends, evidence gates and exports retain their existing behavior. Path discovery and launch scripts have been adapted for the new folder location. The [original detailed README](WORKFLOW_DETAILS.md) is retained for historical workflow notes; use the setup paths below after migration. See the [master guide](../README.md) for v1.0/v2.0 differences.

## macOS

1. Install Python **3.12** from [python.org](https://www.python.org/downloads/).
2. Keep the complete parent project, including the shared rulebooks, `knowledge`, `agents`, `local_pdf_extraction` and `pdf_content_benchmark` folders.
3. Double-click **Launch Policy Workflow.command** in this folder. It creates `v1.0/.venv-macos`, installs the project and local-extraction requirements, and opens **http://localhost:8504/**.
4. Keep its terminal open. Ctrl+C stops a server started there.

If Finder blocks the file, run it from Terminal:

```sh
cd "/path/to/AI Agent Policy Mapping Tool/policy_mapping_workflow/v1.0"
bash "Launch Policy Workflow.command"
```

## Windows

Install **64-bit Python 3.12**, enabling **Add Python to PATH**. Copy the complete parent project to the Windows computer. Double-click **Launch Policy Workflow.cmd** here. First launch creates `v1.0\.venv-windows`, installs dependencies and opens **http://localhost:8504/**. PowerShell and VS Code can run it directly:

```powershell
cd "C:\path\to\AI Agent Policy Mapping Tool\policy_mapping_workflow\v1.0"
& ".\Launch Policy Workflow.cmd"
```

The top-level project's older VS Code task still selects v1.0 through the compatibility launcher. Select `v1.0\.venv-windows\Scripts\python.exe` as the interpreter when using this new launcher.

## Setup without launching / dependency refresh

From this version folder, on either platform (use `py -3.12` instead of `python3` on Windows):

```sh
python3 ../bootstrap.py --version v1.0 --setup-only
python3 ../bootstrap.py --version v1.0 --refresh-dependencies
```

An already configured parent-project Python environment can still launch v1.0 from the project root:

```sh
.venv/bin/python -m policy_mapping_workflow.launch
```

## Use

Upload PDFs or select saved extractions; enter the country and configure the policy agents. Choose the previous cloud content engine or **Local Qwen + RapidOCR**. The local option requires a running llama.cpp server, a loaded compatible model and installed OCR models; see the [shared local extractor guide](../../local_pdf_extraction/README.md). No local language model is downloaded or started by the workflow launcher.

Create a workflow, then run all remaining stages or individual stages. Cloud extraction and later policy analysis need their selected API credentials and the existing cost confirmation. Local extraction alone needs no cloud credentials. Settings and rules are frozen per run. Outputs, original validation history and caches are now under this version folder.

Use [WORKFLOW_DETAILS.md](WORKFLOW_DETAILS.md) for the detailed stages, evidence handling, partial deliveries, controls and historical limitations. Its older unversioned relative setup paths are superseded by this README.
