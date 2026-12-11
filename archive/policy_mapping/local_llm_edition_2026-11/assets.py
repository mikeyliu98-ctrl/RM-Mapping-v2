"""Pinned setup assets and instructions for supplying them manually."""

from http.client import HTTPException
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
GUIDE = "Download setup files.html"


def load_assets(filename):
    return json.loads((ROOT / filename).read_text(encoding="utf-8"))


def vision_catalog():
    return {"2B": load_assets("light-vision-assets.json"), "4B": load_assets("vision-assets.json")}


def download_asset(spec, destination):
    from policy_mapping_workflow.local_setup import download

    try:
        return download(spec, destination)
    except (HTTPException, OSError, ValueError) as error:
        mirror = f"Mirror: {spec['mirror']}\n" if "mirror" in spec else ""
        raise RuntimeError(
            f"Could not prepare {destination.name}. {error}\n"
            f"Download URL: {spec['url']}\n"
            f"{mirror}"
            f"Save the exact file to: {destination}\n"
            f"Expected SHA-256: {spec['sha256']}\n"
            f"Use {GUIDE} in the portable package for manual setup."
        ) from error
