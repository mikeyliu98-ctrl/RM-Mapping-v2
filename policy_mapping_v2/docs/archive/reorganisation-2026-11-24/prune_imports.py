"""Remove imports that pruning left unused, unless another module re-imports the name from that file."""
import ast, re, sys
from pathlib import Path
PKG = Path(sys.argv[1]).resolve() / "policy_mapping_v2"
TARGETS = {
 "pdf_content/adapters.py": ['contextmanager', 'Event', 'Thread', 'atomic_json', 'digest', 'error_message', 'utc_now'],
 "pdf_content/execution.py": ['ProcessPoolExecutor', 'ThreadPoolExecutor', 'ExitStack', 'multiprocessing'],
 "pdf_content/schema_gate.py": ['contextmanager', 'Condition', 'digest', 'error_message'],
 "pdf_content/layout.py": ['deepcopy'],
 "pdf_content/storage.py": ['Path', 'platform', 'version', 'atomic_json', 'create_run_directory', 'digest', 'error_message', 'utc_now'],
 "pdf_content/schemas.py": ['SCHEMA_VERSION'],
 "core/config.py": ['Path'],
 "extraction/pdf_stage.py": ['ThreadPoolExecutor', 'as_completed', 're', 'threading', 'sanitize_for_audit', 'saved_path', 'saved_records', 'read_json'],
}
corpus = "\n".join(p.read_text() for p in PKG.rglob("*.py") if not {".venv-macos", "outputs", "docs"} & set(p.relative_to(PKG).parts))
kept = {}
for rel, names in TARGETS.items():
    module = "policy_mapping_v2." + rel[:-3].replace("/", ".")
    reexported = {n for n in names if re.search(rf"from {re.escape(module)} import [^\n]*\b{n}\b|{re.escape(module)}\.{n}\b", corpus)
                  or re.search(rf"from {re.escape(module)} import \([^)]*\b{n}\b", corpus)}
    remove = set(names) - reexported
    kept[rel] = sorted(reexported)
    path = PKG / rel
    src = path.read_text(); tree = ast.parse(src); lines = src.splitlines(keepends=True)
    for node in sorted((n for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))), key=lambda n: -n.lineno):
        aliases = [a for a in node.names if (a.asname or a.name).split(".")[0] not in remove]
        if len(aliases) == len(node.names):
            continue
        indent = re.match(r"\s*", lines[node.lineno - 1]).group(0)
        if not aliases:
            new = ""
        elif isinstance(node, ast.ImportFrom):
            names_txt = ", ".join(a.name + (f" as {a.asname}" if a.asname else "") for a in aliases)
            new = f"{indent}from {'.' * node.level}{node.module or ''} import {names_txt}\n"
        else:
            new = f"{indent}import " + ", ".join(a.name + (f" as {a.asname}" if a.asname else "") for a in aliases) + "\n"
        lines[node.lineno - 1:node.end_lineno] = [new] if new else []
    path.write_text("".join(lines))
print("kept as re-exports:", {k: v for k, v in kept.items() if v})
