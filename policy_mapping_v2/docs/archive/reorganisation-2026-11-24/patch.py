#!/usr/bin/env python3
"""Second pass after migrate.py: path fixes, dead-code removal, new entry points.

Every replacement asserts that its anchor text exists, so a silent no-op is impossible.
Usage:  python3 _reorg/patch.py "<project root>"
"""
from __future__ import annotations

import ast
import sys
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()
NEW = ROOT / "policy_mapping_v2"


def sub(rel, old, new, count=1):
    path = NEW / rel
    text = path.read_text(encoding="utf-8")
    found = text.count(old)
    if found != count:
        raise SystemExit(f"{rel}: expected {count} occurrence(s) of {old[:70]!r}, found {found}")
    path.write_text(text.replace(old, new), encoding="utf-8")


def remove_defs(rel, names):
    """Delete unreachable top-level functions/classes (and their leading comments)."""
    path = NEW / rel
    src = path.read_text(encoding="utf-8")
    tree = ast.parse(src)
    lines = src.splitlines(keepends=True)
    spans = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)) and node.name in names:
            start = (node.decorator_list[0].lineno if node.decorator_list else node.lineno) - 1
            while start > 0 and lines[start - 1].lstrip().startswith("#"):
                start -= 1
            spans.append((start, node.end_lineno))
    missing = set(names) - {n.name for n in tree.body if hasattr(n, "name")}
    if missing:
        raise SystemExit(f"{rel}: definitions not found {missing}")
    for start, end in sorted(spans, reverse=True):
        del lines[start:end]
    text = "".join(lines)
    while "\n\n\n\n" in text:
        text = text.replace("\n\n\n\n", "\n\n\n")
    path.write_text(text, encoding="utf-8")


def write(rel, text):
    path = NEW / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.lstrip("\n"), encoding="utf-8")


# ------------------------------------------------------------ new files ----
write("__init__.py", '''
"""FAO Global Roadmap policy mapping workflow, version 2.

Subpackages follow the eight workflow stages; see README.md for the map.
"""

__version__ = "2.0.0"
''')
write("__main__.py", '''
"""``python -m policy_mapping_v2`` opens the workflow console (port 8505)."""

from policy_mapping_v2.app.launch import main

raise SystemExit(main())
''')
write("paths.py", '''
"""Every filesystem location the workflow uses, defined once."""

from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_ROOT.parent

OUTPUTS = PACKAGE_ROOT / "outputs"          # one folder per workflow run
CACHE = PACKAGE_ROOT / "cache"              # model catalogues and pricing snapshots
RULES = PACKAGE_ROOT / "rules"              # rulebooks, methodology, Roadmap criteria
ROADMAP = RULES / "roadmap"
RULEBOOKS = RULES / "rulebooks"
METHODOLOGY = RULES / "methodology"
TERMINOLOGY = RULES / "terminology"
LOCAL_LLM = PACKAGE_ROOT / "local_llm"      # optional llama.cpp model, runtime and settings
''')
for sub_name, doc in {
    "app": "Streamlit console and launcher.",
    "workflow": "Run controller, stage orchestration, storage, logbook and provider transport.",
    "extraction": "Stages 1-2: Docling PDF extraction, text repair and the locked policy input.",
    "evidence": "Stage 5: source provenance, quote recovery and legislative evidence checks.",
    "matching": "Stage 6: Roadmap v2.8 matching, Agent 5 validation and focused recovery.",
    "closure": "Stage 7: omission search and recovery of missed measures.",
    "export": "Stage 8: workbook copies and export schema.",
    "rules": "Frozen rule profiles plus the rulebooks, methodology and Roadmap criteria they load.",
    "tools": "Offline command-line utilities (repeatability, run archiving, text-repair probe).",
    "local_llm": "Optional local llama.cpp organizer and local-provider client.",
    "core": "Five-agent analytical core (Agents 1-5, schemas, reconciliation, Excel export).",
    "pdf_content": "PDF content data model (pdf-content-v1) and provider adapters.",
    "model_catalog": "Model catalogue, pricing and run-folder helpers.",
    "tests": "Offline test suite: python -m pytest policy_mapping_v2/tests",
}.items():
    if not (NEW / sub_name / "__init__.py").exists():
        write(f"{sub_name}/__init__.py", f'"""{doc}"""\n')
    else:
        path = NEW / sub_name / "__init__.py"
        if not path.read_text().strip():
            path.write_text(f'"""{doc}"""\n')
if not (NEW / "local_llm/__init__.py").read_text().strip():
    write("local_llm/__init__.py", '"""Optional local llama.cpp organizer and local-provider client."""\n')
for package in ("core/agents", "core/document_processing", "extraction/local_ocr", "local_llm/local_reference"):
    assert (NEW / package / "__init__.py").exists(), package

# ------------------------------------------------- central path patches ----
sub("core/config.py", 'ROOT = Path(__file__).resolve().parent\n',
    'from policy_mapping_v2.paths import METHODOLOGY, OUTPUTS, ROADMAP, RULEBOOKS, TERMINOLOGY\n\nROOT = OUTPUTS.parent\n')
sub("core/config.py", 'ROOT / "prompts" / "rules" / ', 'RULEBOOKS / "v2.6" / ', count=9)
sub("core/config.py", 'METHODOLOGY_PATH = ROOT / "specification" / "methodological_note_v2.1.txt"',
    'METHODOLOGY_PATH = METHODOLOGY / "methodological_note_v2.1.txt"')
sub("core/config.py", 'ROADMAP_ACTIONS_PATH = ROOT / "knowledge" / "roadmap_actions.json"',
    'ROADMAP_ACTIONS_PATH = ROADMAP / "roadmap_actions_v2.6.json"')
sub("core/config.py", 'TERMINOLOGY_CACHE_DIRECTORY = ROOT / "knowledge" / "terminology"',
    'TERMINOLOGY_CACHE_DIRECTORY = TERMINOLOGY')
sub("core/config.py", 'OUTPUT_DIRECTORY = ROOT / "outputs"\nAUDIT_DIRECTORY = ROOT / "audit_logs"\nCORPUS_DIRECTORY = ROOT / "corpora"\n',
    'OUTPUT_DIRECTORY = OUTPUTS\n')
for rel in ("pdf_content/config.py", "model_catalog/config.py"):
    name = rel.split("/")[0]
    sub(rel, 'ROOT = Path(__file__).resolve().parent\n',
        f'from policy_mapping_v2.paths import CACHE as _CACHE, OUTPUTS as _OUTPUTS\n\nROOT = Path(__file__).resolve().parent\n')
    sub(rel, 'RUNS = ROOT / "outputs"\nCACHE = ROOT / "cache"\n', f'RUNS = _OUTPUTS\nCACHE = _CACHE / "{name}"\n')
sub("model_catalog/config.py", 'REFERENCES = ROOT / "references"\n', '')

# controller: locations, code provenance, removed non-Docling recovery
sub("workflow/controller.py", '''ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = ROOT.parent.parent
LOCAL_ROOT = PROJECT_ROOT / "local_LLM_policy_mapping"
LOCAL_ONLY = os.getenv("POLICY_WORKFLOW_LOCAL_ONLY") == "1"
OUTPUTS = (LOCAL_ROOT if LOCAL_ONLY else ROOT) / "outputs"
''', '''from policy_mapping_v2.paths import LOCAL_LLM as LOCAL_ROOT, OUTPUTS, PACKAGE_ROOT, PROJECT_ROOT, RULES

LOCAL_ONLY = os.getenv("POLICY_WORKFLOW_LOCAL_ONLY") == "1"
''')
tree = ast.parse((NEW / "workflow/controller.py").read_text())
fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_code_provenance")
lines = (NEW / "workflow/controller.py").read_text().splitlines(keepends=True)
lines[fn.lineno - 1:fn.end_lineno] = ['''def _code_provenance(*, local=False):
    """Hash every executable file and rule source that can change a result.

    Paths are relative to the project root, so moving the project folder does
    not change the fingerprint. ``local`` is kept for call compatibility; the
    local client is always part of the package now.
    """
    skip = {"tests", "docs", "outputs", "cache", "models", "runtime", "__pycache__"}
    paths = []
    for folder, subfolders, names in os.walk(PACKAGE_ROOT):
        subfolders[:] = sorted(d for d in subfolders if d not in skip and not d.startswith("."))
        paths += [Path(folder) / name for name in names if name.endswith(".py")]
    paths += [path for path in RULES.rglob("*") if path.is_file() and path.name != "README.md"]
    paths += [PACKAGE_ROOT / "local_llm/local-model.md"]
    files = {path.relative_to(PROJECT_ROOT).as_posix(): digest(path.read_bytes()) for path in sorted(set(paths))}
    return {"files": files, "sha256": digest(files)}
''']
(NEW / "workflow/controller.py").write_text("".join(lines))
sub("workflow/controller.py", 'directory = create_run_directory(output_root or (LOCAL_ROOT / "outputs" if local else OUTPUTS),',
    'directory = create_run_directory(output_root or OUTPUTS,')
sub("workflow/controller.py", '''def create_pdf_run(documents, country, settings=None, output_root=None, *, recovery_parent=None):''',
    '''def create_pdf_run(documents, country, settings=None, output_root=None):''')
sub("workflow/controller.py", 'pdf_documents=documents, recovery_parent=recovery_parent)', 'pdf_documents=documents)')
sub("workflow/controller.py", 'def _create_run(source_paths, country, settings, output_root, pdf_documents=None, recovery_parent=None,\n',
    'def _create_run(source_paths, country, settings, output_root, pdf_documents=None,\n')
sub("workflow/controller.py", '''    recovery = None
    if recovery_parent:
        from policy_mapping_v2.content_resume import freeze_recovery
        recovery = freeze_recovery(recovery_parent, directory / "inputs/pdf-recovery", imported["documents"])
        atomic_record(directory / "inputs/pdf-recovery.md", recovery)
''', '')
remove_defs("workflow/controller.py", {"create_recovery_run"})
sub("workflow/controller.py", '"pdf_recovery": recovery,', '"pdf_recovery": None,  # non-Docling recovery removed; key kept for schema stability\n             ')

# console: imports, removed benchmark catalogue and non-Docling recovery button
sub("app/console.py", '''PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path[:] = [str(PROJECT_ROOT)] + [p for p in sys.path if p != str(PROJECT_ROOT)]
cached = getattr(sys.modules.get("config"), "__file__", None)
if cached and Path(cached).resolve() in {
    (PROJECT_ROOT / "model_extraction_benchmark/config.py").resolve(),
    (PROJECT_ROOT / "pdf_content_benchmark/config.py").resolve(),
}:
    sys.modules.pop("config", None)
''', '''PROJECT_ROOT = Path(__file__).resolve().parents[2]  # Streamlit runs this file as a script.
sys.path[:] = [str(PROJECT_ROOT)] + [p for p in sys.path if p != str(PROJECT_ROOT)]
''')
sub("app/console.py", '''def saved_stage_one_catalog(workflow_outputs, benchmark_outputs):
    return importer.discover_sources(Path(benchmark_outputs), workflow_paths=importer.stage_one_paths(workflow_outputs))''',
    '''def saved_stage_one_catalog(workflow_outputs):
    return importer.discover_sources(None, workflow_paths=importer.stage_one_paths(workflow_outputs))''')
sub("app/console.py", '''                outputs = controller.LOCAL_ROOT / 'outputs' if LOCAL_ONLY else OUTPUTS
                sources = saved_stage_one_catalog(str(outputs), str(PROJECT_ROOT / 'pdf_content_benchmark/outputs'))''',
    '''                sources = saved_stage_one_catalog(str(OUTPUTS))''')
sub("app/console.py", '''    elif run.get("input_kind") == "uploaded_pdfs" and stopped and run["settings"]["pdf_extraction"].get("backend") != "docling":
        st.caption("Recover with the current code while retaining saved PDF preparation and successful page responses. Only missing pages need new extraction requests.")
        if st.button("Prepare recovery with updated code", key=f"policy_recover_{directory.name}"):
            try:
                with st.spinner("Freezing saved PDF inputs and page responses locally"):
                    recovered = controller.create_recovery_run(directory)
                st.session_state["policy_current_run"] = str(recovered)
                st.query_params["run"] = Path(recovered).name
                st.rerun()
            except Exception as exc:
                st.error(f"Recovery preparation failed: {exc}")
''', '')
sub("extraction/importer.py", '''    root = Path(root)
    patterns = ''', '''    patterns = ''')
sub("extraction/importer.py", '''    paths = {p.resolve() for pattern in patterns for p in root.glob(pattern) if p.is_file()}''',
    '''    root = Path(root) if root else None
    paths = {p.resolve() for pattern in patterns for p in root.glob(pattern) if p.is_file()} if root else set()''')
sub("extraction/importer.py", '''    for path in {p for pattern in patterns for p in root.glob(pattern.replace('.json', '.md')) if p.is_file()}:''',
    '''    markdown = {p for pattern in patterns for p in root.glob(pattern.replace('.json', '.md')) if p.is_file()} if root else set()
    for path in markdown:''')

# model catalogue fallbacks now live in the package cache
sub("workflow/catalog.py", '''ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = ROOT.parent.parent
CACHE = ROOT / "cache"
''', '''from policy_mapping_v2.paths import CACHE
''')
sub("workflow/catalog.py", 'fallback = PROJECT_ROOT / "pdf_content_benchmark/cache/claude-catalog.json"',
    'fallback = CACHE / "pdf_content/claude-catalog.json"')
sub("workflow/catalog.py", 'fallback = PROJECT_ROOT / "pdf_content_benchmark/cache/catalog.json"',
    'fallback = CACHE / "pdf_content/catalog.json"')

# launcher
sub("app/launch.py", 'ROOT = Path(__file__).resolve().parents[2]\n',
    'from policy_mapping_v2.paths import PACKAGE_ROOT, PROJECT_ROOT as ROOT\n\n')
# Streamlit reads .streamlit/ (theme, secrets) from its working directory: the package folder.
sub("app/launch.py", "    return subprocess.call(command, cwd=ROOT, env=environment)",
    "    environment['PYTHONPATH'] = os.pathsep.join(filter(None, [str(ROOT), environment.get('PYTHONPATH')]))\n"
    "    return subprocess.call(command, cwd=PACKAGE_ROOT, env=environment)")
sub("app/launch.py", 'str(Path(__file__).with_name("app.py"))', 'str(Path(__file__).with_name("console.py"))')
sub("app/launch.py", '    environment["POLICY_WORKFLOW_VERSION"] = "v2.0"\n', '')

# profiles: rule sources under policy_mapping_v2/rules, keys relative to the package
sub("rules/profiles.py", 'ROOT = Path(__file__).resolve().parents[2]\n',
    'ROOT = Path(__file__).resolve().parents[1]  # policy_mapping_v2/\n')
sub("rules/profiles.py", 'reference = root / "policy_mapping_workflow/v2.0/reference"', 'reference = root / "rules/roadmap"')
sub("rules/profiles.py", '''                path = root / 'policy_mapping_workflow/v2.0' / name''',
    '''                path = root / _MODULE_PATHS[name]''')
sub("rules/profiles.py", '''_RULE_NAMES = {''', '''# Executable rule supplements hashed into the latest profile.
_MODULE_PATHS = {
    'automatic_review.py': 'matching/automatic_review.py', 'measure_reconciliation.py': 'matching/measure_reconciliation.py',
    'matching_v28.py': 'matching/matching_v28.py', 'matching_checkpoints.py': 'matching/matching_checkpoints.py',
    'legislative_context.py': 'evidence/legislative_context.py', 'legislative_discovery.py': 'evidence/legislative_discovery.py',
    'legislative_repairs.py': 'evidence/legislative_repairs.py', 'linked_provisions.py': 'evidence/linked_provisions.py',
    'omission_additions.py': 'closure/omission_additions.py', 'exclusion_recovery.py': 'matching/exclusion_recovery.py',
    'mapping_recovery.py': 'matching/mapping_recovery.py', 'source_corrections.py': 'matching/source_corrections.py',
    'export_schema.py': 'export/export_schema.py', 'omission_repairs.py': 'closure/omission_repairs.py',
}
_RULE_NAMES = {''')
sub("rules/profiles.py", 'path = root / "prompts" / "rules" / f"{stem}_v{rules}.txt"',
    'path = root / "rules/rulebooks" / f"v{rules}" / f"{stem}_v{rules}.txt"')
sub("rules/profiles.py", 'original = root / "source_knowledge" / f"policy_mapping_rules_v{rules}_{stem}_HUMAN_READABLE.docx"',
    'original = root / "rules/rulebooks" / f"v{rules}" / f"policy_mapping_rules_v{rules}_{stem}_HUMAN_READABLE.docx"')
sub("rules/profiles.py", 'methodology_path = root / "specification" / f"methodological_note_v{methodology_version}.txt"',
    'methodology_path = root / "rules/methodology" / f"methodological_note_v{methodology_version}.txt"')
sub("rules/profiles.py", '''        original = root / "source_knowledge" / (''', '''        original = root / "rules/methodology" / (''')
sub("rules/profiles.py", 'path = root / "updated_documents" / f"policy_mapping_rules_v{rules}_{stem}_HUMAN_READABLE.docx"',
    'path = root / "rules/rulebooks" / f"v{rules}" / f"policy_mapping_rules_v{rules}_{stem}_HUMAN_READABLE.docx"')
sub("rules/profiles.py", '''        methodology_path = root / "updated_documents" / (''', '''        methodology_path = root / "rules/methodology" / (''')
sub("rules/profiles.py", 'roadmap_path = root / "knowledge" / "roadmap_actions.json"',
    'roadmap_path = root / "rules/roadmap/roadmap_actions_v2.6.json"')
sub("rules/profiles.py", 'workbook = root / "source_knowledge" / "Roadmap_Actions_with_Matching_Criteria.xlsx"',
    'workbook = root / "rules/roadmap/Roadmap_Actions_with_Matching_Criteria_v2.6.xlsx"')

# Docling adapter fingerprint: relative to the package, organizer moved to local_llm/
sub("extraction/docling_stage.py", '''    code_hash = digest({str(p):file_digest(p) for p in [Path(__file__), Path(__file__).with_name('text_quality.py'),
        Path(repair_ocr.__file__), Path(repair_layout.__file__), Path(__file__).with_name('docling_client.py'),
        Path(__file__).with_name('table_geometry.py'), *Path(__file__).with_name('local_reference').glob('*.py')]})''',
    '''    from policy_mapping_v2.local_llm import local_reference
    from policy_mapping_v2.paths import PACKAGE_ROOT
    adapter_files = [Path(__file__), Path(__file__).with_name('text_quality.py'), Path(repair_ocr.__file__),
                     Path(repair_layout.__file__), Path(__file__).with_name('docling_client.py'),
                     Path(__file__).with_name('table_geometry.py'), *Path(local_reference.__file__).parent.glob('*.py')]
    code_hash = digest({p.resolve().relative_to(PACKAGE_ROOT).as_posix(): file_digest(p) for p in adapter_files})''')

sub("matching/matching_v28.py", "__base__=__import__('schemas').RoadmapOptionAssessment,",
    "__base__=RoadmapOptionAssessment,")

# Docstrings that described the code's former life as separate benchmarks
sub("model_catalog/__init__.py", '"""Isolated, extraction-only benchmark. Production modules never import this package."""',
    '"""Model catalogue, pricing estimates and run-folder helpers used by the workflow.\n\n'
    'Originally part of the model extraction benchmark (archived); only the parts the\nworkflow uses are kept."""')
sub("pdf_content/__init__.py", '"""Whole-PDF transcription benchmark, isolated from policy extraction."""',
    '"""pdf-content-v1 data model and provider adapters shared by extraction and transport.\n\n'
    'Originally the PDF content benchmark (archived); only the parts the workflow\nuses are kept. The constants below version the content schema."""')
sub("extraction/local_ocr/__init__.py", '"""Local PDF transcription only; no policy extraction or Roadmap interpretation."""',
    '"""RapidOCR engine and layout helpers used by Docling text repair (from the archived local PDF extraction tool)."""')
sub("local_llm/local_reference/__init__.py", '"""Local PDF transcription only; no policy extraction or Roadmap interpretation."""',
    '"""Small-context llama.cpp client that organises Docling prose by source ID; never edits wording or numbers."""')
sub("workflow/errors.py", 'class WorkflowStopped(BaseException):', '"""Control-flow signals for stopping, budget limits and stage failures."""\n\n\nclass WorkflowStopped(BaseException):')

# ------------------------------------------------ prune unreachable code ----
remove_defs("pdf_content/adapters.py", {"ContentResponsesAdapter"})
remove_defs("pdf_content/execution.py", {"BatchResources"})
remove_defs("pdf_content/schema_gate.py", {"SchemaCompatibilityGate", "_Lease"})
remove_defs("pdf_content/providers.py", {"transport_snapshot", "canonical_output_text", "verify_transport",
                                          "verify_saved_audit_call"})
remove_defs("pdf_content/layout.py", {"derived_layout", "reading_order"})
remove_defs("pdf_content/storage.py", {"code_snapshot"})
remove_defs("pdf_content/schemas.py", {"schema_snapshot"})
remove_defs("model_catalog/storage.py", {"code_snapshot"})
remove_defs("model_catalog/config.py", {"PDFConfiguration"})
remove_defs("extraction/local_ocr/storage.py", {"code_snapshot"})
# ------------------------------------------------- tests: new layout ----
sub("tests/test_launch_and_console.py", """    assert command[4].endswith('v2.0/app.py')
    assert kwargs['env']['POLICY_WORKFLOW_VERSION']=='v2.0'
""", """    assert command[4].endswith('app/console.py')
""")
sub("tests/test_launch_and_console.py", "AppTest.from_file(str(Path(__file__).parents[1]/'app.py'))",
    "AppTest.from_file(str(Path(__file__).parents[1]/'app/console.py'))")
sub("tests/test_launch_and_console.py", """def test_shared_bootstrap_creates_version_environment_and_only_marks_success(tmp_path,monkeypatch,platform):
    path=Path(__file__).parents[2]/'bootstrap.py'
    spec=importlib.util.spec_from_file_location('workflow_bootstrap_test',path)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    root=tmp_path/'project/policy_mapping_workflow'
    (root/'v2.0').mkdir(parents=True)
    (root/'v2.0/requirements.txt').write_text('docling==2.145.0\\n')
    (root.parent/'requirements.txt').write_text('streamlit\\n')
""", """def test_bootstrap_creates_environment_once_and_only_marks_success(tmp_path,monkeypatch,platform):
    path=Path(__file__).parents[1]/'bootstrap.py'
    spec=importlib.util.spec_from_file_location('workflow_bootstrap_test',path)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    root=tmp_path/'project/policy_mapping_v2'
    root.mkdir(parents=True)
    (root/'requirements.txt').write_text('docling==2.145.0\\nstreamlit\\n')
""")
sub("tests/test_launch_and_console.py", """    python,env=module.ensure_environment('v2.0')
    assert 'v2.0' in str(python)
    assert env['POLICY_WORKFLOW_VERSION']=='v2.0'
""", """    python,env=module.ensure_environment()
    assert str(python).startswith(str(root))
    assert env['PYTHONPATH']==str(root.parent)
""")
sub("tests/test_launch_and_console.py", "    module.ensure_environment('v2.0')\n", "    module.ensure_environment()\n")
sub("tests/test_local_setup.py", "@pytest.mark.parametrize('version,skip,expected',[('v2.0',False,True),('v2.0',True,False),('v1.0',False,False)])",
    "@pytest.mark.parametrize('skip,expected',[(False,True),(True,False)])")
sub("tests/test_local_setup.py", "def test_setup_only_prepares_assets_for_v2_without_starting_server(monkeypatch,version,skip,expected):",
    "def test_setup_only_prepares_assets_without_starting_server(monkeypatch,skip,expected):")
sub("tests/test_local_setup.py", "    path=Path(__file__).parents[2]/'bootstrap.py'", "    path=Path(__file__).parents[1]/'bootstrap.py'")
sub("tests/test_local_setup.py", "    args=['--version',version,'--setup-only']+", "    args=['--setup-only']+")
sub("tests/test_docling_stage.py", "path.endswith('v2.0/docling_stage.py')", "path.endswith('extraction/docling_stage.py')")
sub("tests/test_matching_v28.py", "'profile/sources/policy_mapping_workflow/v2.0/reference/", "'profile/sources/rules/roadmap/", count=2)
print("patches applied")
