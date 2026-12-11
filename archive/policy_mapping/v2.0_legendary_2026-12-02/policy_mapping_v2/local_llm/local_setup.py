"""Verify/download version-local LLM assets and start a loopback llama.cpp server.

Only pinned HTTPS model/runtime artifacts from the bundled manifest are fetched.
Downloads are resumable and checksum verified before use on macOS and Windows.
"""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import socket
import stat
import subprocess
import sys
import tarfile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, ProxyHandler
import uuid
import zipfile

from policy_mapping_v2.workflow.storage import atomic_record, read_json

ROOT = Path(__file__).resolve().parent
CHUNK = 1024 * 1024
OPENER = build_opener(ProxyHandler({}))  # Loopback probes must bypass proxy settings.


def sha256(path):
    result = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for block in iter(lambda: handle.read(CHUNK), b''):
            result.update(block)
    return result.hexdigest()


def valid_file(path, spec):
    path = Path(path)
    return path.is_file() and not path.is_symlink() and path.stat().st_size == spec['size'] and sha256(path) == spec['sha256']


def platform_key(system=None, machine=None):
    system = system or sys.platform
    machine = (machine or platform.machine()).lower()
    architecture = {'amd64':'x86_64', 'x64':'x86_64', 'aarch64':'arm64'}.get(machine,machine)
    key = f'{system}-{architecture}'
    if key not in {'darwin-arm64','darwin-x86_64','win32-arm64','win32-x86_64'}:
        raise ValueError(f'Automatic llama.cpp setup supports macOS/Windows arm64 or x64; found {key}')
    return key


def load_config(root=ROOT):
    data = read_json(Path(root) / 'local-model.json')
    if data.get('version') != 1:
        raise ValueError('Unsupported local-model.md version')
    for spec in [data['model'], *data['runtime']['platforms'].values()]:
        if (Path(spec['filename']).name != spec['filename'] or '\\' in spec['filename'] or
                not spec['filename'] or type(spec['size']) is not int or spec['size'] <= 0 or
                len(spec['sha256']) != 64 or any(c not in '0123456789abcdef' for c in spec['sha256'])):
            raise ValueError('Model/runtime manifest has an invalid filename, size or SHA-256')
        url = urlsplit(spec['url'])
        allowed = (url.hostname == 'huggingface.co' and '/resolve/' in url.path) or (
            url.hostname == 'github.com' and url.path.startswith('/ggml-org/llama.cpp/releases/download/'))
        if url.scheme != 'https' or not allowed or url.username or url.password:
            raise ValueError('Model/runtime downloads must use the configured official HTTPS sources')
    server=data['server']
    if server['host'] != '127.0.0.1' or type(server['port']) is not int or not 1024 <= server['port'] <= 65535:
        raise ValueError('Managed server must use 127.0.0.1 and a valid unprivileged port')
    if type(server['context_tokens']) is not int or not 1024 <= server['context_tokens'] <= 262144:
        raise ValueError('Invalid managed model context size')
    if not 5 <= server['startup_timeout_seconds'] <= 600 or not data['model']['alias'].strip():
        raise ValueError('Invalid managed model alias or startup timeout')
    return data


def fetch(request):
    # HTTPS downloads use normal OS/proxy trust configuration, including redirects
    # to the official hosts' artifact CDNs. Certificate verification stays enabled.
    from urllib.request import urlopen
    return urlopen(request, timeout=60)


def download(spec, path, *, open_url=None):
    """Download into a .part file, with Range resume and final size/SHA verification."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if valid_file(path,spec):
        print(f'Verified {path.name}',flush=True)
        return path
    part = path.with_name(path.name+'.part')
    if part.is_symlink() or path.is_symlink():
        raise ValueError(f'Refusing a symlink at download destination: {path}')
    if part.exists() and part.stat().st_size > spec['size']:
        part.unlink()
    if valid_file(part,spec):
        part.replace(path)
        return path
    existing = part.stat().st_size if part.exists() else 0
    if existing == spec['size']:
        part.unlink()
        existing=0
    required = spec['size']-existing + 64*1024*1024
    if shutil.disk_usage(path.parent).free < required:
        raise OSError(f'Not enough disk space for {path.name}: need at least {required/1024**3:.2f} GB free')
    print(f'Downloading {path.name} ({spec["size"]/1024**3:.2f} GB); interrupted downloads resume next launch.',flush=True)
    opener = open_url or fetch
    headers = {'User-Agent':'policy-mapping-workflow/2.0'}
    if existing:
        headers['Range']=f'bytes={existing}-'
    with opener(Request(spec['url'],headers=headers)) as response:
        status=getattr(response,'status',200)
        if status == 206:
            expected=f'bytes {existing}-'
            if not response.headers.get('Content-Range','').startswith(expected):
                raise ValueError('Download server returned a mismatched byte range')
            mode='ab'
        elif status == 200:
            mode='wb'
            existing=0
            if shutil.disk_usage(path.parent).free < spec['size']+64*1024*1024:
                raise OSError('Download server does not support resume and a fresh download needs more disk space')
        else:
            raise ValueError(f'Unexpected download HTTP status {status}')
        done=existing
        last=int(done*10/spec['size'])
        with part.open(mode) as handle:
            while True:
                block=response.read(CHUNK)
                if not block:
                    break
                done+=len(block)
                if done > spec['size']:
                    raise ValueError('Download is larger than its pinned size')
                handle.write(block)
                step=int(done*10/spec['size'])
                if step>last:
                    print(f'{path.name}: {min(100,step*10)}%',flush=True)
                    last=step
    if not valid_file(part,spec):
        if part.stat().st_size == spec['size']:
            part.unlink()  # A complete corrupt download cannot be resumed.
        raise ValueError(f'Incomplete or invalid download for {path.name}; expected size and SHA-256 did not match. Launch again to retry.')
    part.replace(path)
    return path


def installed_runtime(folder, archive_sha):
    folder=Path(folder)
    try:
        receipt = read_json(folder / 'installed.json')
        if receipt['archive_sha256'] != archive_sha or not receipt['files']:
            return None
        for name,target in receipt.get('links',{}).items():
            link=folder/name
            if not link.is_symlink() or os.readlink(link)!=target or not link.resolve().is_relative_to(folder.resolve()):
                return None
        for name,spec in receipt['files'].items():
            path=(folder/name).resolve()
            if not path.is_relative_to(folder.resolve()) or not valid_file(path,spec):
                return None
        executable=(folder/receipt['executable']).resolve()
        if not executable.is_relative_to(folder.resolve()) or not executable.is_file():
            return None
        if sys.platform!='win32' and not os.access(executable,os.X_OK):
            return None
        return executable
    except (OSError,ValueError,KeyError,TypeError):
        return None


def extract_runtime(archive, folder, archive_sha):
    """Reject archive traversal and escaping links before executing any runtime."""
    folder=Path(folder)
    temporary=folder.with_name(folder.name+'.extract-'+uuid.uuid4().hex)
    temporary.mkdir(parents=True)
    try:
        if str(archive).endswith('.zip'):
            with zipfile.ZipFile(archive) as bundle:
                for entry in bundle.infolist():
                    path=(temporary/entry.filename).resolve()
                    if (not path.is_relative_to(temporary.resolve()) or '\\' in entry.filename or
                            stat.S_ISLNK(entry.external_attr >> 16)):
                        raise ValueError('Unsafe path/link in runtime ZIP')
                bundle.extractall(temporary)
        else:
            with tarfile.open(archive,'r:gz') as bundle:
                bundle.extractall(temporary,filter='data')
        names=('llama-server.exe',) if sys.platform=='win32' else ('llama-server',)
        candidates=[p for p in temporary.rglob('*') if p.name in names and p.is_file()]
        if len(candidates)!=1:
            raise ValueError('Runtime archive must contain exactly one llama-server executable')
        executable=candidates[0]
        if sys.platform!='win32':
            executable.chmod(executable.stat().st_mode | stat.S_IXUSR)
        files={str(p.relative_to(temporary)):{'size':p.stat().st_size,'sha256':sha256(p)}
            for p in temporary.rglob('*') if p.is_file() and not p.is_symlink()}
        receipt={'archive_sha256':archive_sha,'executable':str(executable.relative_to(temporary)),'files':files,
            'links':{str(p.relative_to(temporary)):os.readlink(p) for p in temporary.rglob('*') if p.is_symlink()}}
        atomic_record(temporary / 'installed.md', receipt)
        if folder.exists():
            shutil.rmtree(folder)
        temporary.replace(folder)
        return folder/receipt['executable']
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)


@contextmanager
def setup_lock(root):
    from policy_mapping_v2.workflow.file_lock import acquire_run_lock
    directory=Path(root)/'runtime/setup-lock'
    directory.mkdir(parents=True,exist_ok=True)
    start=time.monotonic()
    while True:
        try:
            handle=acquire_run_lock(directory)
            break
        except RuntimeError:
            if time.monotonic()-start>900:
                raise TimeoutError('Another launcher is still preparing local models; retry after it finishes')
            print('Waiting for the other launcher to finish local model setup...',flush=True)
            time.sleep(5)
    try:
        yield
    finally:
        handle.close()


def ensure_assets(root=ROOT):
    root=Path(root)
    config=load_config(root)
    key=platform_key()
    try:
        spec=config['runtime']['platforms'][key]
    except KeyError:
        raise ValueError(f'No pinned llama.cpp runtime is configured for {key}') from None
    model=download(config['model'],root/'models/llm'/config['model']['filename'])
    folder=root/'runtime'/f'llama-{config["runtime"]["release"]}-{key}'
    executable=installed_runtime(folder,spec['sha256'])
    if executable is None:
        archive=download(spec,root/'runtime/downloads'/spec['filename'])
        executable=extract_runtime(archive,folder,spec['sha256'])
    else:
        print(f'Verified llama.cpp runtime for {key}',flush=True)
    return config,model,executable


def server_json(base,path):
    with OPENER.open(base+path,timeout=2) as response:
        return json.load(response)


def server_matches(config):
    base=f'http://127.0.0.1:{config["server"]["port"]}'
    try:
        health=server_json(base,'/health')
        models=server_json(base,'/v1/models').get('data',[])
        props=server_json(base,'/props')
        context=(props.get('default_generation_settings') or {}).get('n_ctx',0)
        path_matches = '_expected_model_path' not in config or (
            props.get('model_path') and Path(props['model_path']).resolve()==Path(config['_expected_model_path']))
        return bool(path_matches and health.get('status')=='ok' and [m['id'] for m in models]==[config['model']['alias']] and context>=config['server']['context_tokens'])
    except (OSError,ValueError,KeyError,TypeError):
        return False


def start_server(config,model,executable,root=ROOT):
    config={**config,'_expected_model_path':str(Path(model).resolve())}
    port=config['server']['port']
    if server_matches(config):
        print(f'Local LLM is ready at http://127.0.0.1:{port}',flush=True)
        return None
    with socket.socket() as probe:
        if probe.connect_ex(('127.0.0.1',port))==0:
            raise RuntimeError(f'Port {port} is occupied by a different or unready server. Stop it or change local-model.md before launching. No existing process was stopped.')
    command=[str(executable),'-m',str(model),'--alias',config['model']['alias'],
        '--host','127.0.0.1','--port',str(port),'--ctx-size',str(config['server']['context_tokens']),
        '--parallel','1','--jinja','--n-gpu-layers','99' if sys.platform=='darwin' else '0']
    log=Path(root)/'runtime/local-llm-server.log'
    kwargs={'cwd':str(executable.parent),'stdin':subprocess.DEVNULL}
    if sys.platform=='win32':
        kwargs['creationflags']=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
    else:
        kwargs['start_new_session']=True
    print(f'Starting {config["model"]["name"]} on 127.0.0.1:{port}...',flush=True)
    with log.open('ab') as handle:
        process=subprocess.Popen(command,stdout=handle,stderr=subprocess.STDOUT,**kwargs)
    deadline=time.monotonic()+config['server']['startup_timeout_seconds']
    while time.monotonic()<deadline:
        if process.poll() is not None:
            raise RuntimeError(f'Local llama.cpp server exited with status {process.returncode}; see {log}')
        if server_matches(config):
            atomic_record(Path(root) / 'runtime/local-server.md', {'pid': process.pid, 'model': str(model),
                'alias': config['model']['alias'], 'port': port, 'executable': str(executable)})
            print(f'Local LLM ready. Server log: {log}',flush=True)
            return process
        time.sleep(1)
    process.terminate()
    process.wait(timeout=10)
    raise TimeoutError(f'Local LLM did not become ready before the startup timeout; see {log}')


def ensure_local_ready(root=ROOT,*,start=True):
    with setup_lock(root):
        config,model,executable=ensure_assets(root)
        if start:
            start_server(config,model,executable,root)
        return config


def main(argv=None):
    parser=argparse.ArgumentParser(description='Verify/download v2 local LLM assets and optionally start its server.')
    parser.add_argument('--download-only',action='store_true')
    args=parser.parse_args(argv)
    try:
        ensure_local_ready(start=not args.download_only)
        return 0
    except (OSError,ValueError,RuntimeError,tarfile.TarError,zipfile.BadZipFile) as exc:
        print(f'Local model setup failed: {exc}',file=sys.stderr)
        print('Retry the launcher to resume downloads, or use --skip-local-llm for Docling-only startup.',file=sys.stderr)
        return 1

if __name__=='__main__':
    raise SystemExit(main())
