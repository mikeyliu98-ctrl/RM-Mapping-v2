"""Command-line entry point for local or server-side batch runs."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from artifacts import create_export_artifacts
from corpus_repository import CountryCorpusRepository
from incremental_diff import apply_incremental_counts
from config import AgentModelConfiguration, DEFAULT_AGENT_MODELS, MAX_UPLOAD_MB, OUTPUT_DIRECTORY
from orchestrator import FiveAgentPolicyMappingPipeline


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the v2.6 five-agent policy mapper.")
    parser.add_argument("--country", required=True)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIRECTORY)
    parser.add_argument(
        "--fresh-corpus",
        action="store_true",
        help="Create a new immutable country-corpus generation instead of updating the active one.",
    )
    for number in range(1, 6):
        parser.add_argument(
            f"--agent-{number}-model",
            default=getattr(DEFAULT_AGENT_MODELS, f"agent_{number}_model"),
        )
        parser.add_argument(
            f"--agent-{number}-reasoning",
            default=getattr(DEFAULT_AGENT_MODELS, f"agent_{number}_reasoning"),
        )
    parser.add_argument("files", nargs="+", type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise SystemExit("OPENAI_API_KEY is required.")
    missing = [str(path) for path in args.files if not path.is_file()]
    if missing:
        raise SystemExit("Missing files: " + ", ".join(missing))
    oversized = [
        str(path)
        for path in args.files
        if path.stat().st_size > MAX_UPLOAD_MB * 1024 * 1024
    ]
    if oversized:
        raise SystemExit(
            f"Files exceed the {MAX_UPLOAD_MB} MB per-file limit: "
            + ", ".join(oversized)
        )

    def progress(message: str, fraction: float) -> None:
        print(f"[{fraction:6.1%}] {message}", flush=True)

    registration = CountryCorpusRepository(output_directory=args.output_dir).register(
        country=args.country,
        new_paths=args.files,
        fresh_corpus=args.fresh_corpus,
    )
    model_configuration = AgentModelConfiguration(
        **{
            f"agent_{number}_{field}": getattr(args, f"agent_{number}_{field}")
            for number in range(1, 6)
            for field in ("model", "reasoning")
        }
    )
    result = FiveAgentPolicyMappingPipeline(
        api_key=api_key,
        model_configuration=model_configuration,
    ).process_documents(
        policy_files=registration.corpus_paths,
        country=args.country,
        progress=progress,
    )
    apply_incremental_counts(result, registration.previous_workbook)
    artifacts = create_export_artifacts(result, output_directory=args.output_dir)
    print(args.output_dir / artifacts.workbook_filename)
    print(args.output_dir / artifacts.system_log_filename)
    print(args.output_dir / artifacts.package_filename)
    return 0 if result.audit_report.complete_export else 2


if __name__ == "__main__":
    raise SystemExit(main())
