"""Archive explicitly selected inactive runs, verifying every byte before cleanup."""

import argparse
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import zipfile

from policy_mapping_v2.workflow.file_lock import acquire_run_lock

CHUNK = 1024 * 1024


def _copy_and_hash(source, destination=None):
    checksum = sha256()
    for chunk in iter(lambda: source.read(CHUNK), b""):
        checksum.update(chunk)
        if destination is not None:
            destination.write(chunk)
    return checksum.hexdigest()


def archive_runs(output_root, archive_path, run_ids):
    root = Path(output_root).resolve()
    archive_path = Path(archive_path).resolve()
    selected = set(run_ids)
    if not selected or any(Path(name).name != name or name in {".", ".."} for name in selected):
        raise ValueError("Specify run folder names from the output directory")
    if archive_path.exists() or root in archive_path.parents:
        raise ValueError("Choose a new archive outside the active output directory")

    runs = [root / name for name in sorted(selected)]
    with ExitStack() as locks:
        for run in runs:
            if not run.is_dir() or run.is_symlink() or not (run / "manifest.json").is_file():
                raise ValueError(f"Not a saved workflow folder: {run.name}")
            locks.enter_context(acquire_run_lock(run))
            manifest = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
            if manifest.get("status") in {"running", "ready"}:
                raise ValueError(f"Run is running or ready to start: {run.name}")

        # An active descendant needs its parent's original paths for recovery.
        for path in root.glob("*/configuration.json"):
            if path.parent.name in selected:
                continue
            config = json.loads(path.read_text(encoding="utf-8"))
            for key in ("policy_recovery", "pdf_recovery"):
                parent = (config.get(key) or {}).get("parent_run")
                if parent and Path(parent).resolve() in runs:
                    raise ValueError(f"{path.parent.name} still depends on {Path(parent).name}")

        archive_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".archiving-", dir=archive_path.parent) as staging:
            temporary = Path(staging) / archive_path.name
            inventory = {}
            original_bytes = 0
            with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1) as archive:
                for run in runs:
                    print(f"Compressing {run.name}", flush=True)
                    for file in sorted(run.rglob("*")):
                        if file.is_symlink():
                            raise ValueError(f"Cannot archive a symbolic link: {file}")
                        if not file.is_file() or file == run / ".run.lock":
                            continue
                        name = file.relative_to(root).as_posix()
                        stat = file.stat()
                        info = zipfile.ZipInfo.from_file(file, name)
                        info.compress_type = zipfile.ZIP_DEFLATED
                        with file.open("rb") as source, archive.open(info, "w", force_zip64=True) as target:
                            checksum = _copy_and_hash(source, target)
                        inventory[name] = {"sha256": checksum, "size": stat.st_size, "mtime_ns": stat.st_mtime_ns}
                        original_bytes += stat.st_size
                archive.writestr("archive-inventory.json", json.dumps(inventory, sort_keys=True))
            print(f"Verifying {len(inventory):,} archived files", flush=True)
            with zipfile.ZipFile(temporary) as archive:
                for name, record in inventory.items():
                    with archive.open(name) as source:
                        if _copy_and_hash(source) != record["sha256"]:
                            raise ValueError(f"Archive verification failed: {name}")
                    stat = (root / name).stat()
                    if (stat.st_size, stat.st_mtime_ns) != (record["size"], record["mtime_ns"]):
                        raise ValueError(f"Source changed while archiving: {name}")
            temporary.rename(archive_path)

        # Remove only verified archived files. Unlisted files are left in place
        # if another process adds anything during the operation.
        for name in inventory:
            (root / name).unlink()
    for run in runs:
        (run / ".run.lock").unlink(missing_ok=True)
        for directory in sorted((p for p in run.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
            if not any(directory.iterdir()):
                directory.rmdir()
        if not any(run.iterdir()):
            run.rmdir()
    return {"archive": str(archive_path), "runs": sorted(selected), "verified_files": len(inventory),
            "original_bytes": original_bytes, "archive_bytes": archive_path.stat().st_size}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output_root", type=Path)
    parser.add_argument("archive", type=Path)
    parser.add_argument("runs", nargs="+")
    args = parser.parse_args()
    print(json.dumps(archive_runs(args.output_root, args.archive, args.runs), indent=2), flush=True)
