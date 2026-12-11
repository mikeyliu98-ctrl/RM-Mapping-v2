"""Small atomic, secret-safe storage primitives for durable workflow runs."""

from datetime import datetime, timezone
from hashlib import sha256
import json
import gzip
import io
import os
from pathlib import Path
import tempfile
import time

from policy_mapping_v2.core.audit_logging import sanitize_for_audit


RECORD_MARKER = '\n\n## Workflow data\n\n```yaml\n'


def markdown_path(path):
    path = Path(path)
    if path.name.endswith('.json.gz'):
        return path.with_name(path.name.removesuffix('.json.gz') + '.md.gz')
    return path.with_suffix('.md') if path.suffix == '.json' else path


def saved_path(path):
    """Prefer a Markdown record and accept the original JSON filename on read."""
    path = Path(path)
    current = markdown_path(path)
    return current if current.is_file() or not path.is_file() else path


def saved_records(directory, pattern='*.json', *, recursive=False):
    """Enumerate records in either storage format, preferring Markdown."""
    directory = Path(directory)
    find = directory.rglob if recursive else directory.glob
    paths = {markdown_path(path): path for path in find(pattern)}
    paths.update({path: path for path in find(markdown_path(pattern).as_posix())})
    return [paths[key] for key in sorted(paths)]


def markdown_record(value, body, *, sanitize=True):
    import yaml
    data = sanitize_for_audit(value) if sanitize else value
    payload = yaml.dump(data, Dumper=getattr(yaml, 'CSafeDumper', yaml.SafeDumper),
                        allow_unicode=True, sort_keys=False, width=120)
    body = sanitize_for_audit(body) if sanitize else body
    return body.rstrip() + RECORD_MARKER + payload + '```\n'


def markdown_preview(text):
    return text.rsplit(RECORD_MARKER, 1)[0]


def atomic_record(path, value, *, body=None, sanitize=True):
    path = markdown_path(path)
    title = path.name.removesuffix('.gz').removesuffix('.md').replace('-', ' ').capitalize()
    text = markdown_record(value, body or f'# {title}', sanitize=sanitize)
    encoded = text.encode('utf-8')
    atomic_bytes(path, gzip.compress(encoded, compresslevel=3, mtime=0) if path.suffix == '.gz' else encoded)
    return path


def decode_record(path, text):
    if Path(path).name.endswith(('.md', '.md.gz')):
        import yaml
        _, marker, payload = text.rpartition(RECORD_MARKER)
        if not marker or not payload.endswith('\n```\n'):
            raise ValueError(f'Missing structured workflow data in {Path(path).name}')
        try:
            return yaml.load(payload.removesuffix('```\n'), Loader=getattr(yaml, 'CSafeLoader', yaml.SafeLoader))
        except yaml.YAMLError as exc:
            raise ValueError(f'Invalid structured workflow data in {Path(path).name}') from exc
    return json.loads(text)


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value):
    return sha256(value if isinstance(value, bytes) else canonical(value).encode()).hexdigest()


def file_digest(path):
    checksum = sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            checksum.update(chunk)
    return checksum.hexdigest()


def _replace(source, destination):
    # A Windows reader or scanner can briefly block rename/delete access.
    for delay in (0.05, 0.1, 0.2, 0.4, 0.8, 1.0):
        try:
            os.replace(source, destination)
            return
        except OSError as exc:
            if getattr(exc, "winerror", None) not in {5, 32, 33}:
                raise
            time.sleep(delay)
    os.replace(source, destination)


def atomic_json(path, value, *, sanitize=True):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = sanitize_for_audit(value) if sanitize else value
    fd, name = tempfile.mkstemp(prefix=".writing-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as raw:
            compressed = path.suffix == ".gz"
            stream = gzip.GzipFile(filename="", mode="wb", fileobj=raw, compresslevel=6, mtime=0) if compressed else raw
            handle = io.TextIOWrapper(stream, encoding="utf-8", newline="\n")
            try:
                json.dump(data, handle, ensure_ascii=False, separators=(",", ":"))
                handle.write("\n")
                handle.flush()
            finally:
                if compressed:
                    handle.close()
                else:
                    handle.detach()
            raw.flush()
            os.fsync(raw.fileno())
        _replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def read_json(path):
    path = Path(path)
    if not path.is_file():
        path = saved_path(path)
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as handle:
        return decode_record(path, handle.read())


def atomic_bytes(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".writing-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        _replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)
