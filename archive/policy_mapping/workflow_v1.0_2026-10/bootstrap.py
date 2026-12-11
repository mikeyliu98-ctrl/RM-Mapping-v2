"""Cross-platform first-use setup for the versioned workflow launch buttons."""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
PROJECT = ROOT.parent


def ensure_environment(version, *, refresh=False):
    folder = ROOT/version
    environment = folder/('.venv-windows' if sys.platform == 'win32' else '.venv-macos')
    python = environment/('Scripts/python.exe' if sys.platform == 'win32' else 'bin/python')
    requirements = folder/'requirements.txt'
    inputs = [requirements, PROJECT/'requirements.txt']
    if version == 'v1.0':
        inputs.append(PROJECT/'local_pdf_extraction/requirements.txt')
    expected = hashlib.sha256(b''.join(path.read_bytes() for path in inputs)).hexdigest()
    marker = environment/'.workflow-dependencies.sha256'
    env = {**os.environ, 'POLICY_WORKFLOW_VERSION':version, 'PYTHONPATH':str(PROJECT)}
    def run(command):
        subprocess.run([str(part) for part in command],cwd=PROJECT,env=env,check=True)
    if not python.is_file():
        print(f'Creating {version} environment: {environment}',flush=True)
        run([sys.executable,'-m','venv',environment])
    install = refresh or not marker.is_file() or marker.read_text().strip()!=expected
    probe = 'import policy_mapping_workflow.app'
    if version == 'v2.0':
        probe += '; import docling.document_converter, rapidocr, onnxruntime'
    if not install:
        install = subprocess.run([str(python),'-c',probe],cwd=PROJECT,env=env,capture_output=True).returncode!=0
    if install:
        marker.unlink(missing_ok=True)
        print('Installing dependencies. First setup needs internet and may take several minutes.',flush=True)
        run([python,'-m','pip','install','-r',requirements])
        run([python,'-c',probe])
        marker.write_text(expected+'\n',encoding='utf-8')
    return python,env


def main(argv=None):
    parser=argparse.ArgumentParser(description='Set up and launch a policy workflow version.')
    parser.add_argument('--version',choices=['v1.0','v2.0'],default='v1.0')
    parser.add_argument('--setup-only',action='store_true')
    parser.add_argument('--refresh-dependencies',action='store_true')
    parser.add_argument('--skip-local-llm',action='store_true',help='Skip automatic model/runtime setup and start with Docling-only defaults.')
    args=parser.parse_args(argv)
    if sys.version_info < (3,12):
        print('Install Python 3.12 (recommended), then launch again.',file=sys.stderr)
        return 1
    try:
        python,env=ensure_environment(args.version,refresh=args.refresh_dependencies)
        if args.skip_local_llm:
            env['POLICY_WORKFLOW_SKIP_LOCAL_LLM']='1'
        if args.setup_only:
            if args.version=='v2.0' and env.get('POLICY_WORKFLOW_SKIP_LOCAL_LLM') != '1':
                subprocess.run([str(python),'-m','policy_mapping_workflow.local_setup','--download-only'],
                    cwd=PROJECT,env=env,check=True)
            print(f'Setup complete: {python}')
            return 0
        print(f'Opening {args.version}. Keep this terminal open; Ctrl+C stops the server.',flush=True)
        return subprocess.call([str(python),'-m','policy_mapping_workflow.launch'],cwd=PROJECT,env=env)
    except subprocess.CalledProcessError as exc:
        print('Setup failed. Read the error above, correct it, and launch again.',file=sys.stderr)
        return exc.returncode or 1
    except OSError as exc:
        print(f'Could not launch: {exc}',file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130

if __name__=='__main__':
    raise SystemExit(main())
