#!/usr/bin/env python3
"""Build the self-contained ``policy_mapping_v2`` package from the current project.

Usage:  python3 _reorg/migrate.py "<project root>"

* Reads policy_mapping_workflow/v2.0 plus the 50 parent-project files that v2.0
  actually needs (function-level reachability analysis, see _reorg/README.md).
* Writes only inside <project root>/policy_mapping_v2. Never deletes anything.
* Rewrites imports to absolute ``policy_mapping_v2.<subpackage>.<module>`` paths.
* Large data (outputs, models, runtime, venv) is moved separately at cut-over.
"""
from __future__ import annotations

import ast
import json
import re
import shutil
import sys
from collections import OrderedDict
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()
# Sources: the pre-reorganisation project, now kept under archive/.
ARCHIVE = ROOT / "archive"
OLD = ARCHIVE / "policy_mapping/workflow_v1.0_2026-10"
V2 = ARCHIVE / "policy_mapping/workflow_v2.0_code_before_reorg_2026-11-24"
FIVE_AGENT = ARCHIVE / "policy_mapping/five_agent_tool_v2.6_2026-09"
LOCATIONS = {
    "pdf_content_benchmark": ARCHIVE / "pdf_extraction/pdf_content_benchmark_v1.24",
    "local_pdf_extraction": ARCHIVE / "pdf_extraction/local_pdf_extraction_v2.0.0",
    "model_extraction_benchmark": ARCHIVE / "model_benchmarks/model_extraction_benchmark_2026-10",
    "local_LLM_policy_mapping": ARCHIVE / "policy_mapping/local_llm_edition_2026-11",
}


def source(rel: str) -> Path:
    """Where an original project-root path lives in the archive."""
    head, _, rest = rel.partition("/")
    return LOCATIONS[head] / rest if head in LOCATIONS else FIVE_AGENT / rel
NEW = ROOT / "policy_mapping_v2"
PKG = "policy_mapping_v2"

# ---------------------------------------------------------------- layout ----
# subpackage -> modules from v2.0 (or the workflow root); "old:new" renames.
LAYOUT = {
    "app": ["app:console", "progress_ui", "launch"],
    "workflow": ["controller", "bridge", "stage_models", "stage_ranges", "stage_reports", "stage_progress",
                 "visual_progress", "repeated_tests", "scheduling", "page_runner", "candidate_batches",
                 "policy_cache", "policy_resume", "screening_recovery", "response_normalization", "transport",
                 "network", "catalog", "storage", "logbook", "audit_inputs", "file_lock", "errors",
                 "retention", "closure_results"],
    "extraction": ["pdf_stage", "docling_stage", "docling_client", "importer", "text_quality", "text_recovery",
                   "table_geometry", "table_context"],
    "evidence": ["evidence_repair", "prose_evidence", "table_routing", "visual_reuse", "source_fields",
                 "source_locators", "source_metadata", "legislative_context", "legislative_coverage",
                 "legislative_discovery", "legislative_gaps", "legislative_repairs", "linked_provisions"],
    "matching": ["matching_v28", "matching_checkpoints", "reviewed_matching", "roadmap_markdown",
                 "automatic_review", "measure_reconciliation", "mapping_recovery", "exclusion_recovery",
                 "source_corrections", "validation_payload", "validation_reuse"],
    "closure": ["omission_additions", "omission_checkpoints", "omission_context", "omission_repairs"],
    "export": ["deliverables", "export_schema", "proposal_export"],
    "rules": ["profiles", "proposal_status"],
    "tools": ["repeatability", "archive_runs", "validate_text_repair"],
    "local_llm": ["local_setup"],
}
WORKFLOW_ROOT_MODULES = {"retention", "closure_results", "source_metadata", "table_context", "repeatability",
                         "archive_runs"}
DEAD_MODULES = {"content_resume", "local_pdf_stage",  # unreachable in v2.0 (non-Docling backends only)
                "windows_launch"}  # superseded by bootstrap.py + "Launch Policy Mapping.cmd"

# Parent-project files v2.0 really needs -> new module path.
VENDOR_PACKAGES = {  # old top-level name -> new dotted prefix
    "agents": f"{PKG}.core.agents", "document_processing": f"{PKG}.core.document_processing",
    "pdf_content_benchmark": f"{PKG}.pdf_content", "model_extraction_benchmark": f"{PKG}.model_catalog",
    "local_pdf_extraction": f"{PKG}.extraction.local_ocr", "local_LLM_policy_mapping": f"{PKG}.local_llm",
}
VENDOR_MODULES = ["artifacts", "audit_logging", "config", "deterministic_validator", "excel_writer",
                  "export_validator", "knowledge_loader", "openai_utils", "orchestrator", "reconciliation",
                  "roadmap_retriever", "schemas", "terminology"]
VENDOR_FILES = """agents/__init__.py agents/action_extraction_agent.py agents/action_matching_agent.py agents/base.py
agents/result_validation_agent.py agents/target_extraction_agent.py agents/target_matching_agent.py artifacts.py
audit_logging.py config.py deterministic_validator.py document_processing/__init__.py document_processing/audit.py
document_processing/chunking.py document_processing/manifest.py document_processing/payloads.py
document_processing/readers.py document_processing/workspace.py excel_writer.py export_validator.py
knowledge_loader.py local_LLM_policy_mapping/client.py local_pdf_extraction/__init__.py
local_pdf_extraction/chart_geometry.py local_pdf_extraction/ocr.py local_pdf_extraction/preparation.py
local_pdf_extraction/storage.py model_extraction_benchmark/__init__.py model_extraction_benchmark/catalog.py
model_extraction_benchmark/config.py model_extraction_benchmark/storage.py openai_utils.py orchestrator.py
pdf_content_benchmark/__init__.py pdf_content_benchmark/adapters.py pdf_content_benchmark/catalog.py
pdf_content_benchmark/claude_catalog.py pdf_content_benchmark/config.py pdf_content_benchmark/execution.py
pdf_content_benchmark/layout.py pdf_content_benchmark/providers.py pdf_content_benchmark/schema_gate.py
pdf_content_benchmark/schemas.py pdf_content_benchmark/storage.py reconciliation.py roadmap_retriever.py
schemas.py scripts/extract_docx_text.py terminology.py""".split()

MAP: dict[str, str] = {"policy_mapping_workflow": PKG,
                       "policy_mapping_workflow.local_reference": f"{PKG}.local_llm.local_reference",
                       "policy_mapping_workflow.tests": f"{PKG}.tests",
                       "scripts.extract_docx_text": f"{PKG}.core.extract_docx_text"}
NEW_PATH: dict[str, str] = {}  # old module name (v2) -> new relative file path, for path patches
for sub, names in LAYOUT.items():
    for entry in names:
        old, _, new = entry.partition(":")
        new = new or old
        MAP[f"policy_mapping_workflow.{old}"] = f"{PKG}.{sub}.{new}"
        NEW_PATH[old] = f"{sub}/{new}.py"
for name in ("client", "exports", "storage"):
    MAP[f"policy_mapping_workflow.local_reference.{name}"] = f"{PKG}.local_llm.local_reference.{name}"
for test in sorted((V2 / "tests").glob("*.py")):
    MAP[f"policy_mapping_workflow.tests.{test.stem}"] = f"{PKG}.tests.{test.stem}"
for name in VENDOR_MODULES:
    MAP[name] = f"{PKG}.core.{name}"
MAP.update(VENDOR_PACKAGES)


def mapname(dotted: str | None) -> str | None:
    """Longest-prefix translation of an old dotted module name."""
    if not dotted:
        return None
    parts = dotted.split(".")
    for k in range(len(parts), 0, -1):
        prefix = ".".join(parts[:k])
        if prefix in MAP:
            return ".".join([MAP[prefix], *parts[k:]])
    return None


# ------------------------------------------------------- import rewriting ----
def _offsets(src: str):
    starts, pos = [0], 0
    for line in src.splitlines(keepends=True):
        pos += len(line)
        starts.append(pos)
    return lambda lineno, col: starts[lineno - 1] + col


def _from_statement(module: str, names: list[str], indent: str) -> str:
    line = f"from {module} import {', '.join(names)}"
    if len(indent) + len(line) <= 110:
        return line
    inner = indent + "    "
    return f"from {module} import (\n" + "".join(f"{inner}{n},\n" for n in names) + f"{indent})"


def rewrite(src: str, context: str) -> str:
    """Rewrite imports and patch-target strings. ``context`` is the file's old package."""
    tree = ast.parse(src)
    at = _offsets(src)
    edits = []
    lines = src.splitlines()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.level:
                base = context.split(".") if context else []
                base = base[:len(base) - (node.level - 1)] if node.level > 1 else base
                module = ".".join(base + ([node.module] if node.module else []))
            else:
                module = node.module
            groups: "OrderedDict[str, list[str]]" = OrderedDict()
            changed = bool(node.level)
            for alias in node.names:
                full = f"{module}.{alias.name}"
                if alias.name != "*" and full in MAP:
                    parent, last = MAP[full].rsplit(".", 1)
                    shown = alias.asname or (alias.name if last != alias.name else None)
                    groups.setdefault(parent, []).append(last + (f" as {shown}" if shown else ""))
                    changed = True
                elif mapname(module):
                    groups.setdefault(mapname(module), []).append(
                        alias.name + (f" as {alias.asname}" if alias.asname else ""))
                    changed = True
                else:
                    groups.setdefault(module, []).append(alias.name + (f" as {alias.asname}" if alias.asname else ""))
            if not changed:
                continue
            indent = re.match(r"\s*", lines[node.lineno - 1]).group(0)
            text = "\n{}".format(indent).join(_from_statement(m, n, indent) for m, n in groups.items()) \
                if lines[node.lineno - 1].strip().startswith("from") else \
                "; ".join(f"from {m} import {', '.join(n)}" for m, n in groups.items())
            edits.append((at(node.lineno, node.col_offset), at(node.end_lineno, node.end_col_offset), text))
        elif isinstance(node, ast.Import):
            parts, changed = [], False
            for alias in node.names:
                new = mapname(alias.name)
                if new is None:
                    parts.append(f"import {alias.name}" + (f" as {alias.asname}" if alias.asname else ""))
                    continue
                changed = True
                if alias.asname:
                    parts.append(f"import {new} as {alias.asname}")
                elif "." not in alias.name:
                    parent, last = new.rsplit(".", 1)
                    parts.append(f"from {parent} import {last}" + (f" as {alias.name}" if last != alias.name else ""))
                else:
                    root = alias.name.split(".")[0]
                    parent, last = mapname(root).rsplit(".", 1)
                    parts.append(f"import {new}; from {parent} import {last} as {root}")
            if changed:
                edits.append((at(node.lineno, node.col_offset), at(node.end_lineno, node.end_col_offset),
                              "; ".join(parts)))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            value = node.value
            if not re.fullmatch(r"[A-Za-z_][\w]*(\.[A-Za-z_]\w*)+|policy_mapping_workflow", value):
                continue
            head = value.split(".")[0]
            if head != "policy_mapping_workflow" and head not in VENDOR_MODULES and head not in VENDOR_PACKAGES:
                continue
            # Only module paths (patch targets, ``-m`` arguments), never e.g. "config.json".
            parts = value.split(".")
            if not any(".".join(parts[:k]) in MAP and (k == len(parts) or not parts[k].islower() or True)
                       for k in range(len(parts), 0, -1)):
                continue
            if head in VENDOR_MODULES and parts[-1] in {"json", "md", "py", "txt", "xlsx"}:
                continue
            new = mapname(value)
            if new and new != value:
                start, end = at(node.lineno, node.col_offset), at(node.end_lineno, node.end_col_offset)
                quote = src[start]
                if quote in "\"'" and src[start:end].count(quote) == 2:
                    edits.append((start, end, f"{quote}{new}{quote}"))
    for start, end, text in sorted(edits, reverse=True):
        src = src[:start] + text + src[end:]
    return src


# ---------------------------------------------------------------- writing ----
WRITTEN: list[str] = []


def write(rel: str, text: str | bytes) -> None:
    path = NEW / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(text, bytes):
        path.write_bytes(text)
    else:
        path.write_text(text, encoding="utf-8")
    WRITTEN.append(rel)


def copy(src: Path, rel: str) -> None:
    dest = NEW / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        shutil.copytree(src, dest, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".DS_Store"))
    else:
        shutil.copy2(src, dest)
    WRITTEN.append(rel)


def strip_dead_function(src: str, name: str) -> str:
    tree = ast.parse(src)
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            lines = src.splitlines(keepends=True)
            start = node.lineno - 1
            while start > 0 and lines[start - 1].lstrip().startswith("#"):
                start -= 1
            del lines[start:node.end_lineno]
            return "".join(lines)
    raise SystemExit(f"function {name} not found")


def main() -> None:
    # 1. v2.0 modules (and the workflow-root helpers they import)
    for sub, names in LAYOUT.items():
        for entry in names:
            old, _, new = entry.partition(":")
            original = (OLD if old in WORKFLOW_ROOT_MODULES else V2) / f"{old}.py"
            write(f"{sub}/{new or old}.py", rewrite(original.read_text(encoding="utf-8"), "policy_mapping_workflow"))
    for ref in sorted((V2 / "local_reference").glob("*.py")):
        write(f"local_llm/local_reference/{ref.name}",
              rewrite(ref.read_text(encoding="utf-8"), "policy_mapping_workflow.local_reference"))
    # 2. vendored parent-project files
    for rel in VENDOR_FILES:
        old_module = rel[:-3].replace("/", ".").removesuffix(".__init__")
        new_module = mapname(old_module)
        new_rel = new_module.removeprefix(PKG + ".").replace(".", "/") + (
            "/__init__.py" if rel.endswith("__init__.py") else ".py")
        context = old_module if rel.endswith("__init__.py") else old_module.rpartition(".")[0]
        write(new_rel, rewrite(source(rel).read_text(encoding="utf-8"), context))
    # 3. tests
    embedded = re.compile(r"policy_mapping_workflow\.(\w+)")
    for test in sorted((V2 / "tests").glob("*.py")):
        text = rewrite(test.read_text(encoding="utf-8"), "policy_mapping_workflow.tests")
        # Streamlit test scripts are built as strings: rewrite module paths embedded in them.
        text = embedded.sub(lambda m: mapname(m.group(0)) or m.group(0), text)
        write(f"tests/{test.name}", text)
    copy(V2 / "tests/fixtures", "tests/fixtures")
    # 4. data
    rules = {
        V2 / "reference/roadmap_v2_8.md": "rules/roadmap/roadmap_v2_8.md",
        V2 / "reference/Roadmap_Actions_with_Matching_Criteria_v2.8.xlsx":
            "rules/roadmap/Roadmap_Actions_with_Matching_Criteria_v2.8.xlsx",
        source("knowledge/roadmap_actions.json"): "rules/roadmap/roadmap_actions_v2.6.json",
        source("source_knowledge/Roadmap_Actions_with_Matching_Criteria.xlsx"):
            "rules/roadmap/Roadmap_Actions_with_Matching_Criteria_v2.6.xlsx",
        source("specification/methodological_note_v2.1.txt"): "rules/methodology/methodological_note_v2.1.txt",
        source("knowledge/terminology/README.md"): "rules/terminology/README.md",
    }
    for path in sorted(source("prompts/rules").glob("*.txt")):
        rules[path] = f"rules/rulebooks/v2.6/{path.name}"
    for path in sorted(source("source_knowledge").glob("*.docx")):
        target = "methodology" if "Methodological" in path.name else "rulebooks/v2.6"
        rules[path] = f"rules/{target}/{path.name}"
    for path in sorted(source("updated_documents").glob("*.docx")):
        target = "methodology" if "Methodological" in path.name else "rulebooks/v2.7"
        rules[path] = f"rules/{target}/{path.name}"
    for src, rel in rules.items():
        copy(src, rel)
    copy(V2 / "cache", "cache")
    copy(source("pdf_content_benchmark/cache"), "cache/pdf_content")
    copy(source("model_extraction_benchmark/cache"), "cache/model_catalog")
    for name in ("observed_capabilities.json", "claude_models.json"):
        copy(source(f"pdf_content_benchmark/{name}"), f"pdf_content/{name}")
    copy(V2 / "local-model.md", "local_llm/local-model.md")
    copy(source("local_LLM_policy_mapping/storage-upgrade.json"), "local_llm/storage-upgrade.json")
    copy(V2 / "validation", "docs/validation")
    for tool in ("benchmark-gap-recovery/replay.py", "workflow-streamlining/measure_local.py"):
        path = NEW / "docs/validation" / tool
        path.write_text(rewrite(path.read_text(encoding="utf-8"), "policy_mapping_workflow"), encoding="utf-8")
    # 5. dead code removed from the copies
    stage = (NEW / "extraction/pdf_stage.py").read_text(encoding="utf-8")
    (NEW / "extraction/pdf_stage.py").write_text(strip_dead_function(stage, "_legacy_cloud_stage"), encoding="utf-8")
    # The resulting module map is documented in docs/reorganisation-2026-11-24/module-map.md
    print(f"wrote {len(WRITTEN)} entries into {NEW}")


if __name__ == "__main__":
    main()
