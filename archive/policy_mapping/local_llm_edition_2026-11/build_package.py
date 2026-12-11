"""Create a shareable local policy mapping ZIP from the files the app needs."""

import argparse
from html import escape
from pathlib import Path
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from .assets import GUIDE, load_assets, vision_catalog

ROOT = Path(__file__).resolve().parent
PROJECT = ROOT.parent
PACKAGE = "FAO Local Policy Mapping"
CLEAN_PACKAGE = "FAO Local Policy Mapping - Clean"
LAUNCHER = "Launch Local Policy Mapping"
CPU_LAUNCHER = f"{LAUNCHER} (CPU).cmd"
GPU_LAUNCHER = f"{LAUNCHER} (GPU).cmd"
COMPACT_GPU_LAUNCHER = f"{LAUNCHER} (GPU 6 GB).cmd"
PERFORMANCE_REPORT = "Extraction performance.html"
ROOT_FILES = (
    "requirements.txt", "config.py", "orchestrator.py", "schemas.py", "audit_logging.py",
    "artifacts.py", "corpus_repository.py", "deterministic_validator.py", "excel_writer.py",
    "export_validator.py", "incremental_diff.py", "knowledge_loader.py", "openai_utils.py",
    "reconciliation.py", "roadmap_retriever.py", "terminology.py",
)
FOLDERS = {
    "agents": ("*.py",),
    "document_processing": ("*.py",),
    "knowledge": ("*.json", "terminology/*.json"),
    "local_LLM_policy_mapping": ("*.py", "*.json", "*.md", "*.command", "*.cmd", "*.ps1"),
    "local_pdf_extraction": ("*.py",),
    "model_extraction_benchmark": ("*.py",),
    "pdf_content_benchmark": ("*.py", "observed_capabilities.json", "claude_models.json"),
    "policy_mapping_workflow": ("*.py",),
    "policy_mapping_workflow/v2.0": ("*.py", "requirements.txt", "local-model.md"),
    "policy_mapping_workflow/v2.0/local_reference": ("*.py",),
    "policy_mapping_workflow/v2.0/reference": ("roadmap_v2_8.md", "Roadmap_Actions_with_Matching_Criteria_v2.8.xlsx"),
    "prompts/rules": ("*.txt",),
    "scripts": ("extract_docx_text.py",),
    "source_knowledge": ("*.docx", "*.xlsx"),
    "specification": ("*.txt",),
    "updated_documents": ("*.docx",),
}


def files():
    paths = {PROJECT / name for name in ROOT_FILES}
    for folder, patterns in FOLDERS.items():
        for pattern in patterns:
            matches = [path for path in (PROJECT / folder).glob(pattern) if path.is_file() and not path.is_symlink()]
            if not matches and pattern != "terminology/*.json":
                raise FileNotFoundError(f"Required package resources are missing: {folder}/{pattern}")
            paths.update(matches)
    return sorted(paths)


def write_text(bundle, name, text, *, executable=False, package=PACKAGE):
    info = ZipInfo(f"{package}/{name}")
    info.create_system = 3
    info.external_attr = (0o100755 if executable else 0o100644) << 16
    bundle.writestr(info, text, compress_type=ZIP_DEFLATED)


def download_guide(prefix=""):
    import yaml
    runtime_config = PROJECT / 'policy_mapping_workflow/v2.0/local-model.md'
    document = runtime_config.read_text(encoding='utf-8')
    payload = document.split('\n```yaml\n', 1)[1].removesuffix('```\n')
    runtime = yaml.safe_load(payload)['runtime']['platforms']
    python = load_assets("python-runtime.json")["platforms"]
    docling = [("Docling and OCR", spec, "models/docling/" + spec["path"])
               for spec in load_assets("docling-assets.json")]
    vision = [(f"Qwen3-VL {name}", spec, "models/" + spec["filename"])
              for name, specs in vision_catalog().items() for spec in specs]
    tools = [(f"{label} · {platform}", spec, "runtime/downloads/" + spec["filename"])
             for label, platforms in (("llama.cpp", runtime), ("Portable Python", python))
             for platform, spec in platforms.items()]
    vulkan = load_assets("windows-gpu.json")["runtime"]
    tools.append(("llama.cpp · Windows NVIDIA GPU", vulkan, "runtime/downloads/" + vulkan["filename"]))
    rows = []
    for label, spec, location in [*docling, *vision, *tools]:
        destination = prefix + "local_LLM_policy_mapping/" + location
        filename = Path(location).name
        links = f'<a href="{escape(spec["url"])}">{escape(filename)}</a>'
        if "mirror" in spec:
            links += f'<br><a href="{escape(spec["mirror"])}">ModelScope mirror</a>'
        rows.append(f'<tr><td>{escape(label)}<br>{links}</td>'
                    f'<td><code>{escape(destination)}</code><details><summary>SHA-256</summary>'
                    f'<code>{escape(spec["sha256"])}</code></details></td></tr>')
    return """<!doctype html>
<html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Download setup files</title>
<style>
body{font:16px system-ui,sans-serif;max-width:70rem;margin:2rem auto;padding:0 1rem;line-height:1.55}
table{border-collapse:collapse;width:100%}th,td{text-align:left;vertical-align:top;padding:.65rem;
border-bottom:1px solid #ccc}code{overflow-wrap:anywhere}summary{cursor:pointer}
</style>
<h1>Download setup files</h1>
<ol>
<li>Find the file named in the setup error. Download it in your browser, or get the exact file
from an approved mirror or a colleague's working installation.</li>
<li>Save it at the listed path inside the folder that contains the launcher. Create any missing
subfolders and keep the exact filename. Save runtime archives as ZIP or TAR.GZ files.</li>
<li>Run the same launcher again. It verifies the file and continues setup.</li>
</ol>
<p>Python libraries are installed separately through pip. The links below cover the model files
and the portable runtime archives.</p>
<table><thead><tr><th>File and publisher download</th><th>Where to save it</th></tr></thead>
<tbody>""" + "\n".join(rows) + "</tbody></table></html>\n"


def clean_launchers(bundle, report):
    from functools import partial

    write = partial(write_text, bundle, package=CLEAN_PACKAGE)
    write(f"{LAUNCHER}.cmd", '@echo off\r\n'
          f'call "%~dp0App\\local_LLM_policy_mapping\\{LAUNCHER}.cmd" --browser-setup\r\n'
          'exit /b %errorlevel%\r\n')
    write(f"{LAUNCHER}.command", '#!/bin/bash\nset -eu\n'
          'root="$(cd "$(dirname "$0")" && pwd -P)"\n'
          f'exec /bin/bash "$root/App/local_LLM_policy_mapping/{LAUNCHER}.command" --browser-setup\n', executable=True)
    write(f"Support/{GUIDE}", download_guide("App/"))
    write(f"Support/{PERFORMANCE_REPORT}", report.read_text(encoding="utf-8"))
    write("START HERE.txt", "FAO Global Roadmap Local Policy Mapping\r\n\r\n"
          "Extract the complete ZIP to a new writable folder. Close any earlier Policy Mapping launcher.\r\n"
          f"On Windows, double-click {LAUNCHER}.cmd. On macOS, open {LAUNCHER}.command.\r\n"
          "First launch may prepare Python and its libraries. Keep the launcher open.\r\n"
          "Open http://127.0.0.1:8507/ if your browser does not open automatically.\r\n\r\n"
          "In Models and hardware, choose Qwen3-VL 2B or 4B and click Prepare and start model.\r\n"
          "This downloads the selected model, its projector, Docling assets and runtime as needed.\r\n"
          "Automatic mode checks GPU memory and system RAM to choose a context and inference device.\r\n"
          "Check the offloaded layer count, then open Policy workflow in the sidebar.\r\n"
          "Close and reopen the launcher to use another model. Docling PDF extraction uses the CPU.\r\n\r\n"
          "App/local_LLM_policy_mapping/models stores the downloaded models.\r\n"
          "App/local_LLM_policy_mapping/outputs stores runs and workbooks.\r\n"
          "Open Support/Extraction performance.html and select a run's calls folder for timing CSV.\r\n"
          "See Support/Download setup files.html if your network blocks a download.\r\n"
          "Policy documents are processed locally. Share the original ZIP for a clean install.\r\n")
    write("Support/NOTICE.md", "# Notice\n\n"
          "This package includes supplied FAO Global Roadmap methodology, rules and matching criteria. "
          "Share those materials where authorized. The package does not grant trademark, publication, "
          "data processing or redistribution rights.\n")


def build(destination, *, clean=False):
    destination = Path(destination).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    report = ROOT / PERFORMANCE_REPORT
    if not report.is_file():
        report = PROJECT / PERFORMANCE_REPORT
    if not report.is_file():
        report = PROJECT.parent / "Support" / PERFORMANCE_REPORT
    with tempfile.NamedTemporaryFile(dir=destination.parent, suffix=".zip", delete=False) as handle:
        staging = Path(handle.name)
    try:
        with ZipFile(staging, "w", compression=ZIP_DEFLATED, compresslevel=6) as bundle:
            prefix = f"{CLEAN_PACKAGE}/App/" if clean else f"{PACKAGE}/"
            for path in files():
                bundle.write(path, prefix + path.relative_to(PROJECT).as_posix())
            if clean:
                clean_launchers(bundle, report)
            else:
                legacy_launchers(bundle, report)
        staging.chmod(0o644)
        staging.replace(destination)
        return destination
    finally:
        staging.unlink(missing_ok=True)


def legacy_launchers(bundle, report):
    write_text(bundle, GUIDE, download_guide())
    write_text(bundle, PERFORMANCE_REPORT, report.read_text(encoding="utf-8"))
    write_text(bundle, f"{LAUNCHER}.cmd", '@echo off\r\n'
        f'call "%~dp0local_LLM_policy_mapping\\{LAUNCHER}.cmd" %*\r\n'
        'exit /b %errorlevel%\r\n')
    for launcher, mode in ((CPU_LAUNCHER, "cpu"), (GPU_LAUNCHER, "gpu")):
        write_text(bundle, launcher, '@echo off\r\n'
            f'call "%~dp0{LAUNCHER}.cmd" --{mode} %*\r\n'
            'exit /b %errorlevel%\r\n')
    write_text(bundle, COMPACT_GPU_LAUNCHER, '@echo off\r\n'
        'setlocal\r\n'
        'set "LLAMA_ARG_CACHE_TYPE_K=q8_0"\r\n'
        'set "LLAMA_ARG_CACHE_TYPE_V=q8_0"\r\n'
        'set "LLAMA_ARG_FLASH_ATTN=on"\r\n'
        f'call "%~dp0{LAUNCHER}.cmd" --gpu --context 24576 %*\r\n'
        'exit /b %errorlevel%\r\n')
    write_text(bundle, f"{LAUNCHER}.command", '#!/bin/bash\nset -eu\n'
        'root="$(cd "$(dirname "$0")" && pwd -P)"\n'
        f'exec /bin/bash "$root/local_LLM_policy_mapping/{LAUNCHER}.command" "$@"\n', executable=True)
    write_text(bundle, "START HERE.txt", "FAO Global Roadmap Local Policy Mapping\r\n\r\n"
        "1. Extract the entire ZIP into a writable folder.\r\n"
        f"2. On Windows, double-click {LAUNCHER}.cmd.\r\n"
        f"   On macOS, double-click {LAUNCHER}.command.\r\n"
        "3. Wait for first-time setup. The browser opens at http://127.0.0.1:8506/.\r\n\r\n"
        "First setup needs internet to download public software and model weights.\r\n"
        f"If a download fails, open {GUIDE} and supply that file.\r\n"
        f"On Windows with an NVIDIA GPU, the normal launcher tries GPU acceleration. Use {CPU_LAUNCHER} to select CPU mode.\r\n"
        f"Use {GPU_LAUNCHER} to require GPU acceleration for the policy model. Docling PDF extraction uses the CPU.\r\n"
        f"For a new benchmark on a 6 GB NVIDIA GPU, try {COMPACT_GPU_LAUNCHER} (24,576-token context, Q8 cache).\r\n"
        "PDF processing and inference run locally. No API account is required.\r\n"
        f"Open {PERFORMANCE_REPORT} to inspect Agent 1 and 2 request timings.\r\n"
        "Keep the terminal open while working. See local_LLM_policy_mapping/README.md for details.\r\n")
    write_text(bundle, "NOTICE.md", "# Notice\n\n"
        "This package contains the supplied FAO Global Roadmap methodology, policy mapping rules, "
        "and matching criteria. Use and share those materials where authorized. The package does "
        "not grant trademark, publication, data processing, or redistribution rights.\n\n"
        "Uploaded documents are processed locally. First launch may download publicly available "
        "software and model weights before any documents are processed.\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--clean", action="store_true", help="Build the browser-managed clean edition.")
    args = parser.parse_args()
    filename = "FAO-Local-Policy-Mapping-Clean.zip" if args.clean else "FAO-Local-Policy-Mapping.zip"
    print(build(args.output or ROOT / "dist" / filename, clean=args.clean))


if __name__ == "__main__":
    main()
