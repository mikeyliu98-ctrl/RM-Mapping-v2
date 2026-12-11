"""Small atomic, secret-safe storage primitives for durable workflow runs."""

from datetime import datetime, timezone
from hashlib import sha256
import json
import gzip
import io
import os
from pathlib import Path
import base64
import re
import shutil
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
    """Prefer a Markdown record and accept the original JSON filename on read.

    A finished run may hold a verified gzip copy (``x.md.gz``) in place of a
    plain record (see ``workflow.retention.compact_finished_run``).
    """
    path = Path(path)
    current = markdown_path(path)
    if current.is_file() or path.is_file():
        return current if current.is_file() or not path.is_file() else path
    packed = current.with_name(current.name + '.gz')
    return packed if current.suffix == '.md' and packed.is_file() else current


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
            value = yaml.load(payload.removesuffix('```\n'), Loader=getattr(yaml, 'CSafeLoader', yaml.SafeLoader))
        except yaml.YAMLError as exc:
            raise ValueError(f'Invalid structured workflow data in {Path(path).name}') from exc
        return unpack_blobs(value, path)
    return json.loads(text)


# Large values that repeat across request and call records (page images, the
# rule instructions and the provider's echo of them) are stored once per run in
# ``<run>/blobs/`` and replaced in the record by a marker. Readers restore the
# exact original string, verified by its sha256, so a restored record is equal
# to the one that was sent and its recorded hashes still match.
BLOB_KEY = 'stored_blobs_v1'
BLOB_MARKER = 'stored-blob:sha256:'
BLOB_MIN_BYTES = 16384
BLOB_TEXT_KEYS = frozenset({'instructions'})
_DATA_URL = re.compile(r'data:([A-Za-z0-9.+/-]+);base64,')
_BASE64 = re.compile(r'[A-Za-z0-9+/]+={0,2}')
_EXTENSIONS = {'image/png': '.png', 'image/jpeg': '.jpg', 'image/jpg': '.jpg', 'image/webp': '.webp',
               'image/gif': '.gif', 'application/pdf': '.pdf'}


def blob_directory(record_path):
    """Blobs live beside the folder that holds the record (``requests/``, ``calls/``)."""
    return Path(record_path).parent.parent / 'blobs'


def _store_blob(directory, text, media_type=None, prefix=''):
    checksum = sha256(text.encode('utf-8')).hexdigest()
    encoded = text[len(prefix):]
    entry = None
    if media_type is not None or (len(encoded) % 4 == 0 and _BASE64.fullmatch(encoded)):
        try:
            data = base64.b64decode(encoded, validate=True)
        except ValueError:
            data = None
        # Store bytes only when re-encoding reproduces the original exactly.
        if data is not None and base64.b64encode(data).decode('ascii') == encoded:
            entry = {'file': checksum + _EXTENSIONS.get(media_type or '', '.bin'),
                     'encoding': 'base64', 'prefix': prefix}
    if entry is None:
        entry = {'file': checksum + '.txt.gz', 'encoding': 'text'}
        data = gzip.compress(text.encode('utf-8'), compresslevel=6, mtime=0)
    target = Path(directory) / entry['file']
    if not target.is_file():
        atomic_bytes(target, data)
    return checksum, entry


def pack_blobs(value, directory, *, min_bytes=BLOB_MIN_BYTES, text_keys=BLOB_TEXT_KEYS):
    """Return a copy of a record dict with large repeated strings moved to ``directory``.

    Base64 data (page images) is stored once as its decoded bytes; long strings
    under ``text_keys`` are stored once as gzip text. Shared sub-objects stay
    shared, so a request whose wire payload is its logical payload is still
    written once.
    """
    if not isinstance(value, dict) or BLOB_KEY in value:
        return value
    blobs, memo = {}, {}

    def replace(text, key):
        if len(text) < min_bytes:
            return text
        match = _DATA_URL.match(text)
        if match:
            checksum, entry = _store_blob(directory, text, match.group(1), match.group(0))
        elif key == 'data' and _BASE64.fullmatch(text):
            checksum, entry = _store_blob(directory, text)
        elif key in text_keys:
            checksum, entry = _store_blob(directory, text)
        else:
            return text
        blobs[checksum] = entry
        return BLOB_MARKER + checksum

    def walk(item, key=None):
        if isinstance(item, str):
            return replace(item, key)
        if not isinstance(item, (dict, list)):
            return item
        if id(item) in memo:
            return memo[id(item)]
        if isinstance(item, dict):
            result = memo[id(item)] = {}
            for name, child in item.items():
                result[name] = walk(child, name)
        else:
            result = memo[id(item)] = []
            result.extend(walk(child, key) for child in item)
        return result

    packed = walk(value)
    if blobs:
        packed[BLOB_KEY] = blobs
    return packed


def _blob_text(directory, checksum, entry):
    if not re.fullmatch(r'[0-9a-f]{64}', checksum) or Path(entry['file']).name != entry['file']:
        raise ValueError('Invalid stored blob reference')
    raw = (Path(directory) / entry['file']).read_bytes()
    if entry['encoding'] == 'base64':
        text = entry.get('prefix', '') + base64.b64encode(raw).decode('ascii')
    elif entry['encoding'] == 'text':
        text = gzip.decompress(raw).decode('utf-8')
    else:
        raise ValueError('Unknown stored blob encoding')
    if sha256(text.encode('utf-8')).hexdigest() != checksum:
        raise ValueError(f'Stored blob changed: {entry["file"]}')
    return text


def unpack_blobs(value, path):
    """Restore the exact record that ``pack_blobs`` replaced (identity on other records)."""
    if not isinstance(value, dict) or BLOB_KEY not in value:
        return value
    value = dict(value)
    entries = value.pop(BLOB_KEY)
    directory = blob_directory(path)
    texts = {BLOB_MARKER + checksum: _blob_text(directory, checksum, entry)
             for checksum, entry in entries.items()}
    memo = {}

    def walk(item):
        if isinstance(item, str):
            return texts.get(item, item)
        if not isinstance(item, (dict, list)):
            return item
        if id(item) in memo:
            return memo[id(item)]
        if isinstance(item, dict):
            result = memo[id(item)] = {}
            result.update((name, walk(child)) for name, child in item.items())
        else:
            result = memo[id(item)] = []
            result.extend(walk(child) for child in item)
        return result

    return walk(value)


def record_blob_files(path):
    """Blob files a saved record refers to (for copying a record to another run)."""
    path = Path(path)
    if not path.name.endswith(('.md', '.md.gz')):
        return []
    raw = path.read_bytes()
    text = (gzip.decompress(raw) if path.suffix == '.gz' else raw).decode('utf-8')
    if BLOB_KEY not in text:
        return []
    import yaml
    payload = text.rpartition(RECORD_MARKER)[2].removesuffix('```\n')
    value = yaml.load(payload, Loader=getattr(yaml, 'CSafeLoader', yaml.SafeLoader))
    if not isinstance(value, dict):
        return []
    directory = blob_directory(path)
    return [directory / entry['file'] for entry in value.get(BLOB_KEY, {}).values()]


def copy_record(source, target):
    """Copy a request or call record together with the blobs it refers to."""
    source, target = Path(source), Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    for blob in record_blob_files(source):
        destination = blob_directory(target) / blob.name
        if not destination.is_file():
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(blob, destination)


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
