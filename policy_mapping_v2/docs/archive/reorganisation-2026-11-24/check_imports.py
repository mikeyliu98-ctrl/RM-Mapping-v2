"""Static import check for policy_mapping_v2 (run from the project root)."""
import ast, sys
from pathlib import Path
PKG = Path("policy_mapping_v2")
OLD = {"agents","artifacts","audit_logging","config","deterministic_validator","document_processing","excel_writer",
       "export_validator","knowledge_loader","openai_utils","orchestrator","reconciliation","roadmap_retriever","schemas",
       "terminology","pdf_content_benchmark","model_extraction_benchmark","local_pdf_extraction",
       "local_LLM_policy_mapping","policy_mapping_workflow","scripts"}
def exists(mod):
    p = Path(*mod.split("."))
    return p.with_suffix(".py").is_file() or (p / "__init__.py").is_file() or p.is_dir()
problems = []
SKIP = {".venv-macos", "outputs", "models", "runtime", "__pycache__"}
for f in sorted(PKG.rglob("*.py")):
    if SKIP & set(f.parts):
        continue
    if "docs/validation" in str(f) and f.name not in {"replay.py", "measure_local.py"}:
        continue
    tree = ast.parse(f.read_text())
    for n in ast.walk(tree):
        mods = []
        if isinstance(n, ast.Import): mods = [(a.name, None) for a in n.names]
        elif isinstance(n, ast.ImportFrom):
            if n.level: problems.append(f"{f}:{n.lineno} relative import"); continue
            mods = [(n.module, a.name) for a in n.names]
        for mod, name in mods:
            head = mod.split(".")[0]
            if head in OLD: problems.append(f"{f}:{n.lineno} old import {mod}")
            if head == "policy_mapping_v2":
                if not exists(mod): problems.append(f"{f}:{n.lineno} missing module {mod}")
                elif name and not exists(f"{mod}.{name}"):
                    p = Path(*mod.split(".")); src = p.with_suffix(".py") if p.with_suffix(".py").is_file() else p/"__init__.py"
                    if src.is_file():
                        t = ast.parse(src.read_text())
                        names = {x.name for x in t.body if isinstance(x,(ast.FunctionDef,ast.ClassDef,ast.AsyncFunctionDef))}
                        for x in ast.walk(t):
                            if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store): names.add(x.id)
                            if isinstance(x,(ast.Import,ast.ImportFrom)):
                                for a in x.names: names.add((a.asname or a.name).split(".")[0])
                        if name not in names and name != "*": problems.append(f"{f}:{n.lineno} {mod} has no {name}")
print("\n".join(problems) or "OK: all imports resolve")
