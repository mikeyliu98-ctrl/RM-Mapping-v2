"""Run the approved Yelemat recovery with the real configured provider client.

Run from the project root. Credentials stay in memory and never enter reports.
The workflow itself owns immutable inputs, request receipts and cost accounting.
"""

import argparse
import json
import os
from pathlib import Path
import sys
import time
import tomllib

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from policy_mapping_workflow import controller
from policy_mapping_workflow.network import create_provider_client, failure_details
from policy_mapping_workflow.storage import atomic_json, digest, utc_now


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("run", type=Path)
    parser.add_argument("--stop-after", choices=("pdf", "import"), default="pdf")
    args = parser.parse_args()
    directory = args.run.resolve()
    manifest = controller.load_run(directory)
    controller._verify_frozen(directory, manifest)
    if manifest["settings"]["max_api_calls"] > 100:
        raise ValueError("This approved PDF test requires a frozen limit of at most 100 new model requests")
    source = Path("/Users/michaelliu/Documents/Codex/Policy mapping one agent model/Policy Documents Database/Ethiopia/Yelemat Tirufat 2022.pdf")
    expected = digest(source.read_bytes())
    if len(manifest["documents"]) != 1 or manifest["documents"][0]["pdf_sha256"] != expected:
        raise ValueError("The workflow does not match the PDF selected for this test")
    secrets_path = ROOT / ".streamlit/secrets.toml"
    configured = tomllib.loads(secrets_path.read_text()) if secrets_path.is_file() else {}
    keys = {"openai": os.environ.get("OPENAI_API_KEY") or configured.get("OPENAI_API_KEY", "")}
    if not keys["openai"].strip():
        raise ValueError("Configure the OpenAI API key before running the live test")
    report = ROOT / "policy_mapping_workflow/validation/live_yele2026_10_26" / (directory.name + ".json")
    result = {"run_directory": str(directory), "document_sha256": expected,
              "started_at": utc_now(), "stop_after": args.stop_after,
              "live_model_calls": True, "authorization": "User requested testing this PDF and troubleshooting"}
    atomic_json(report, result)
    began = time.perf_counter()
    print(json.dumps({"event": "LIVE_TEST_STARTED", "run": str(directory), "stop_after": args.stop_after}), flush=True)
    try:
        # Fail before scheduling PDF pages if the execution environment cannot
        # reach the API or the configured account cannot access this model.
        client = create_provider_client("openai", keys["openai"], {"timeout_seconds": 30})
        try:
            model = client.models.retrieve(manifest["settings"]["pdf_extraction"]["extractor"]["model"])
            result["preflight"] = {"status": "passed", "model_id": model.id,
                                   "request_type": "read-only model access check; no PDF payload"}
            print(json.dumps({"event": "MODEL_ACCESS_CONFIRMED", "model": model.id}), flush=True)
        finally:
            client.close()
        controller.record_cost_confirmation(directory, stop_after=args.stop_after)
        final = controller.execute_run(directory, keys, stop_after=args.stop_after)
        result.update(status=final["status"], stages={key: value["status"] for key, value in final["stages"].items()},
                      api_calls=final.get("api_calls"), cost=final.get("cost"), last_error=final.get("last_error", ""))
    except Exception as exc:
        message = str(exc)
        for key in keys.values():
            if key:
                message = message.replace(key, "[REDACTED]")
        diagnostics = json.dumps(failure_details(exc))
        for key in keys.values():
            if key:
                diagnostics = diagnostics.replace(key, "[REDACTED]")
        result.update(status="driver_failed", error_type=type(exc).__name__, error=message,
                      diagnostics=json.loads(diagnostics))
    finally:
        keys.clear()
        result.update(finished_at=utc_now(), elapsed_seconds=round(time.perf_counter() - began, 3))
        atomic_json(report, result)
    print(json.dumps(result), flush=True)
    return 1 if result["status"] == "driver_failed" else 0


if __name__ == "__main__":
    raise SystemExit(main())
