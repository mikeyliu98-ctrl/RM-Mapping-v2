"""Write a deterministic SHA-256 manifest for the distributable source tree."""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "PACKAGE_MANIFEST.sha256"
EXCLUDED_PARTS = {".git", ".pytest_cache", ".venv", "__pycache__", "outputs"}
EXCLUDED_NAMES = {".DS_Store", ".env", "secrets.toml", OUTPUT.name}


def included_files() -> list[Path]:
    return sorted(
        path
        for path in ROOT.rglob("*")
        if path.is_file()
        and not EXCLUDED_PARTS.intersection(path.relative_to(ROOT).parts)
        and path.name not in EXCLUDED_NAMES
    )


def main() -> None:
    lines = []
    for path in included_files():
        digest = sha256(path.read_bytes()).hexdigest()
        relative = path.relative_to(ROOT).as_posix()
        lines.append(f"{digest}  ./{relative}")
    OUTPUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {len(lines)} entries to {OUTPUT}")


if __name__ == "__main__":
    main()
