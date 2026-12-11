"""Offline raw-PDF integration proof; never constructs a real API client."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def main():
    from policy_mapping_workflow.tests.test_pdf_stage import generate_pdf_demo
    destination = Path(__file__).resolve().parent / "pdf_upload_2026_10_23" / "offline-demo"
    proof = generate_pdf_demo(destination)
    print({"verification": str(destination / "verification.json"),
           "real_api_calls": proof["real_api_calls"], "simulated_api_calls": proof["api_calls_simulated"],
           "workbook": proof["artifacts"]["workbook"], "workflow_delivery": proof["workflow_delivery"]})


if __name__ == "__main__":
    main()
