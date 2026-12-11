"""Populate a relocatable Docling model directory before opening the offline app."""

from importlib import import_module, invalidate_caches
from importlib.metadata import version
import json
from pathlib import Path
import shutil
import subprocess
import sys
import traceback

from local_LLM_policy_mapping.assets import download_asset, load_assets


def model_files(directory):
    return {str(path.relative_to(directory).as_posix()): path.stat().st_size
            for path in directory.rglob("*") if path.is_file() and ".cache" not in path.parts
            and path.name != ".prepared.json"}


def ready(directory, versions):
    try:
        receipt = json.loads((directory / ".prepared.json").read_text(encoding="utf-8"))
        return receipt["versions"] == versions and bool(receipt["files"]) and receipt["files"] == model_files(directory)
    except (OSError, ValueError, KeyError):
        return False


def use_windows_trust():
    try:
        truststore = import_module("truststore")
    except ModuleNotFoundError as error:
        if error.name != "truststore":
            raise
        print("Preparing Windows certificate trust for model downloads...", flush=True)
        subprocess.run([sys.executable, "-m", "pip", "install", "--only-binary=:all:",
                        "truststore>=0.10.4,<1"], check=True)
        invalidate_caches()
        truststore = import_module("truststore")
    # This is a dedicated setup process. Configure TLS before importing HTTP clients.
    truststore.inject_into_ssl()


def restore_hub_file(spec, destination):
    if "repo" not in spec:
        return False

    from huggingface_hub import hf_hub_download
    from huggingface_hub.errors import LocalEntryNotFoundError
    from policy_mapping_workflow.local_setup import valid_file

    try:
        cached = Path(hf_hub_download(
            spec["repo"], spec["filename"], revision=spec["revision"], token=False, local_files_only=True,
        )).resolve()
    except LocalEntryNotFoundError:
        return False
    if not valid_file(cached, spec):
        return False

    destination.parent.mkdir(parents=True, exist_ok=True)
    staging = destination.with_name(destination.name + ".cache-copy")
    try:
        shutil.copyfile(cached, staging)
        staging.replace(destination)
    finally:
        staging.unlink(missing_ok=True)
    return True


def main(directory):
    from policy_mapping_workflow.local_setup import valid_file

    directory = Path(directory)
    versions = {name: version(name) for name in ("docling", "rapidocr")}
    missing = []
    for spec in load_assets("docling-assets.json"):
        destination = directory / spec["path"]
        if not valid_file(destination, spec) and not restore_hub_file(spec, destination):
            missing.append((spec, destination))

    if missing:
        if sys.platform == "win32":
            use_windows_trust()
        print("Preparing local Docling layout, table and OCR models...", flush=True)
        for spec, destination in missing:
            download_asset(spec, destination)

    if not ready(directory, versions):
        from policy_mapping_workflow.storage import atomic_json

        atomic_json(directory / ".prepared.json", {"versions": versions, "files": model_files(directory)})


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    except Exception as error:
        log = Path(__file__).resolve().parent / "runtime" / "docling-setup-error.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(traceback.format_exc(), encoding="utf-8")
        print(f"Docling model setup failed. {error}", file=sys.stderr)
        print(f"Details saved to {log}", file=sys.stderr)
        sys.exit(1)
