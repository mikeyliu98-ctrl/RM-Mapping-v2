"""Run the deterministic pre-delivery audit for Methodology v2.1 / Rules v2.6."""

from __future__ import annotations

import argparse
import ast
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

EXPECTED_SOURCE_HASHES = {
    "FAO_Global_Roadmap_AI_Agent_Policy_Mapping_Tool_Methodological_Note_v2.1.docx":
        "8a87642c1c021a908316f1c0b4fa65b3dfa2a6f1091465198e3e327a44495940",
    "policy_mapping_rules_v2.6_agent_1_action_extraction_HUMAN_READABLE.docx":
        "60f27e5775e7557c690c4e8a59e3d18251bf16a6b6e41c6c4d790d879690262a",
    "policy_mapping_rules_v2.6_agent_2_target_extraction_HUMAN_READABLE.docx":
        "e999e7bd6c32c52e60b69733928a015d0e72d2c82911ceb851a4822b4f169c36",
    "policy_mapping_rules_v2.6_agent_3_action_matching_HUMAN_READABLE.docx":
        "03a54ad7effb7e92a37d0f3c5e4977e4f1f9495c16fc139d3f1542a1c09cd5bb",
    "policy_mapping_rules_v2.6_agent_4_target_matching_HUMAN_READABLE.docx":
        "8ad389786b81cc3e8588247b4daca554dd3699adc6e28b7e69d0d67c3cb94077",
    "policy_mapping_rules_v2.6_agent_5_adversarial_validation_HUMAN_READABLE.docx":
        "33bc8287b64ac3928cef5f7f9d86645ade07d37f1e2f88ffcf6e4f12b90e74f4",
    "Roadmap_Actions_with_Matching_Criteria.xlsx":
        "acd9ba9c4a27c56dcb755cd01764e755c80797543f6ef73277e70cbc2d18e083",
}


def file_hash(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def check(name: str, passed: bool, detail: str) -> dict:
    return {"name": name, "passed": bool(passed), "detail": detail}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-tests", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    from config import ACTION_COLUMNS, PROMPT_PATHS, TARGET_COLUMNS
    from audit_logging import SYSTEM_LOG_SHEETS
    from knowledge_loader import load_roadmap_actions
    from scripts.build_package_manifest import included_files

    results: list[dict] = []
    source_dir = ROOT / "source_knowledge"
    actual_hashes = {
        name: file_hash(source_dir / name)
        for name in EXPECTED_SOURCE_HASHES
        if (source_dir / name).is_file()
    }
    results.append(
        check(
            "authoritative source hashes",
            actual_hashes == EXPECTED_SOURCE_HASHES,
            json.dumps(actual_hashes, sort_keys=True),
        )
    )

    required_prompt_controls = {
        "action_extraction": ["Mandatory 100% page-coverage gate", "controlled terminology"],
        "target_extraction": ["Mandatory 100% page-coverage gate", "Projection safeguard"],
        "action_matching": ["Full-description rule", "Low is not a fallback"],
        "target_matching": ["Secondary Roadmap linkage", "Full-description rule"],
        "adversarial_validation": [
            "Mandatory omission audit for every document",
            "Enhanced zero-row challenge",
        ],
    }
    missing_prompt_controls: list[str] = []
    for name, markers in required_prompt_controls.items():
        text = PROMPT_PATHS[name].read_text(encoding="utf-8")
        for marker in markers:
            if marker.casefold() not in text.casefold():
                missing_prompt_controls.append(f"{name}: {marker}")
    results.append(
        check(
            "five executable rule modules include mandatory controls",
            not missing_prompt_controls,
            f"missing={missing_prompt_controls}",
        )
    )

    roadmap_actions = load_roadmap_actions()
    results.append(
        check(
            "normalized Roadmap inventory has 129 actions",
            len(roadmap_actions) == 129,
            f"count={len(roadmap_actions)}",
        )
    )
    results.append(
        check(
            "exact workbook column counts",
            len(ACTION_COLUMNS) == 13 and len(TARGET_COLUMNS) == 20,
            f"actions={len(ACTION_COLUMNS)}, targets={len(TARGET_COLUMNS)}",
        )
    )
    expected_system_log_sheets = [
        "Run_Summary",
        "Event_Log",
        "Agent_IO",
        "Candidate_History",
        "Field_Changes",
        "Page_Coverage",
        "Agent5_Audit",
        "Terminology_Log",
        "Errors_Retries",
        "Reconciliation",
        "Payload_Parts",
    ]
    results.append(
        check(
            "separate system-log workbook sheet contract",
            SYSTEM_LOG_SHEETS == expected_system_log_sheets
            and not {"Policy Actions", "Policy Targets"}.intersection(SYSTEM_LOG_SHEETS),
            json.dumps(SYSTEM_LOG_SHEETS),
        )
    )

    project_files = [
        path
        for path in ROOT.rglob("*")
        if path.is_file() and ".venv" not in path.parts
    ]
    delivery_files = included_files()
    forbidden_fonts = [
        str(path.relative_to(ROOT))
        for path in delivery_files
        if path.suffix.casefold() in {".ttf", ".otf", ".woff", ".woff2"}
    ]
    results.append(check("no font files distributed", not forbidden_fonts, str(forbidden_fonts)))
    forbidden_runtime = [
        str(path.relative_to(ROOT))
        for path in delivery_files
        if (
            "__pycache__" in path.parts
            or ".pytest_cache" in path.parts
            or path.name in {"secrets.toml", ".env"}
        )
    ]
    results.append(
        check(
            "no caches or secrets in delivery tree",
            not forbidden_runtime,
            str(forbidden_runtime),
        )
    )

    syntax_errors = []
    for path in project_files:
        if path.suffix != ".py":
            continue
        try:
            ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except SyntaxError as exc:
            syntax_errors.append(f"{path.relative_to(ROOT)}: {exc}")
    results.append(check("all Python files parse", not syntax_errors, str(syntax_errors)))

    test_summary = "not requested"
    if args.run_tests:
        completed = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
            env={**__import__("os").environ, "PYTHONDONTWRITEBYTECODE": "1"},
        )
        test_summary = (completed.stdout + completed.stderr).strip()
        results.append(
            check("offline test suite", completed.returncode == 0, test_summary)
        )

    report = {
        "package": ROOT.name,
        "methodology_version": "2.1",
        "rules_version": "2.6",
        "passed": all(item["passed"] for item in results),
        "checks": results,
        "test_summary": test_summary,
    }
    rendered = json.dumps(report, indent=2, ensure_ascii=False)
    print(rendered)
    if args.output:
        args.output.write_text(rendered + "\n", encoding="utf-8")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
