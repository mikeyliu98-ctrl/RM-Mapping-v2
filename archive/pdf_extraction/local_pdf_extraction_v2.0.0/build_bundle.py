"""Create a small Windows-friendly source bundle; no model weights or private data."""
import argparse
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from . import VERSION
from .storage import digest, write_json


def build(destination):
    root = Path(__file__).resolve().parents[1]
    package = root/'local_pdf_extraction'
    destination = Path(destination)
    destination.mkdir(parents=True,exist_ok=True)
    archive = destination/f'local-pdf-extraction-{VERSION}-windows.zip'
    files = [*package.glob('*.py'), package/'README.md', package/'requirements.txt',
        package/'Launch Local PDF.cmd', *package.glob('tests/*.py'),
        *package.glob('validation/2026_10_28/samples/*'),
        package/'validation/2026_10_28/verification.json']
    files += [root/'pdf_content_benchmark'/name for name in ('__init__.py','schemas.py','layout.py')]
    entries = {str(path.relative_to(root)):path.read_bytes() for path in files if path.is_file()}
    checksums = {name:digest(data) for name,data in entries.items()}
    write_json(destination/'bundle-manifest.json', {'version':VERSION,'files':checksums})
    with ZipFile(archive,'w',ZIP_DEFLATED) as bundle:
        for name,data in sorted(entries.items()):
            bundle.writestr(name,data)
        bundle.writestr('START_HERE.txt',
            f'Local PDF extraction {VERSION}\nExtract into a NEW folder.\n'
            'Open that folder in VS Code; run:\n'
            '& ".\\local_pdf_extraction\\Launch Local PDF.cmd"\n'
            'For explicit dependency setup append --setup.\n'
            'Keep your existing llama.cpp server running at 127.0.0.1:8080.\n'
            'Read local_pdf_extraction/README.md for CLI checks and limitations.\n'
            'This bundle contains the content extractor, not the full policy app.\n')
        bundle.writestr('bundle-manifest.json',(destination/'bundle-manifest.json').read_bytes())
    (destination/(archive.name+'.sha256')).write_text(digest(archive.read_bytes())+'  '+archive.name+'\n',encoding='utf-8')
    return archive


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',default='local_pdf_extraction/dist')
    print(build(parser.parse_args().out).resolve())
