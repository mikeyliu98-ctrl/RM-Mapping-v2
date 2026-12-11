"""Versioned CLI compatible with Windows PowerShell and an existing Python environment."""
import argparse
import json
from pathlib import Path
import sys

from . import VERSION


def main(argv=None):
    parser = argparse.ArgumentParser(description='Local PDF content extraction only: native text + spatial OCR + Qwen structure')
    parser.add_argument('--version', action='version', version='local-pdf-extraction '+VERSION)
    commands = parser.add_subparsers(dest='command', required=True)
    preflight = commands.add_parser('preflight', help='Check the local model server, package version and OCR models')
    samples = commands.add_parser('samples', help='Create matching native/scanned synthetic PDFs and references')
    samples.add_argument('--out', default='local_pdf_extraction/samples')
    for name in ('extract', 'ocr'):
        command = commands.add_parser(name, help='Run content extraction' if name == 'extract' else 'Run OCR and source assembly without LLM inference')
        command.add_argument('--pdf', required=True)
        command.add_argument('--out', required=True)
        command.add_argument('--max-pages', type=int)
        command.add_argument('--start-page', type=int, default=1)
        command.add_argument('--dpi', type=int, default=200)
        command.add_argument('--preparation-workers', type=int, choices=[1, 2], default=2)
        command.add_argument('--no-ocr', action='store_true')
        command.add_argument('--structure-all', action='store_true')
        command.add_argument('--retry-incomplete', action='store_true', help='Retry uncertain pages while preserving their earlier outputs')
        command.add_argument('--ocr-engine', choices=['rapidocr'], default='rapidocr')
    for command in (preflight, commands.choices['extract'], commands.choices['ocr']):
        command.add_argument('--server', default='http://127.0.0.1:8080')
        command.add_argument('--model', default='auto')
        command.add_argument('--context-tokens', type=int, default=2048)
        command.add_argument('--max-output-tokens', type=int, default=512)
        command.add_argument('--timeout', type=float, default=600)
        command.add_argument('--thinking', action='store_true', help='Enable model thinking; consumes the same generation budget')
        for kind in ('det', 'cls', 'rec'):
            command.add_argument('--'+kind+'-model')
    compare = commands.add_parser('compare', help='Compare same-PDF extractions; differing pipelines are explicitly labelled')
    compare.add_argument('--first', required=True)
    compare.add_argument('--second', required=True)
    compare.add_argument('--out', required=True)
    compare.add_argument('--reference', action='store_true')
    args = parser.parse_args(argv)
    if args.command == 'samples':
        from .samples import create_samples
        print(json.dumps({'pdfs': [str(path.resolve()) for path in create_samples(args.out)]}, indent=2))
        return 0
    from .client import LocalClient, LocalSettings
    from .ocr import RapidEngine
    from .pipeline import ExtractionSettings, extract
    if args.command == 'compare':
        from .comparison import compare as compare_documents
        result = compare_documents(args.first, args.second, args.out, reference=args.reference)
        print(json.dumps({'output': str(Path(args.out).resolve()), 'kind': result['comparison_kind'],
            'pages': len(result['pages'])}, indent=2))
        return 0
    local = LocalSettings(server=args.server, model=args.model, context_tokens=args.context_tokens,
        max_output_tokens=args.max_output_tokens, timeout=args.timeout, enable_thinking=args.thinking)
    paths = {kind.title(): getattr(args, kind+'_model') for kind in ('det', 'cls', 'rec') if getattr(args, kind+'_model')}
    if args.command == 'preflight':
        result = {'package_version': VERSION, 'loaded_package': str(Path(__file__).resolve().parent)}
        from .storage import now
        client = LocalClient(local, Path('local_pdf_extraction/diagnostics')/now().replace(':','-'))
        try:
            result['server'] = client.preflight()
        except Exception as exc:
            result['server_error'] = str(exc)
        finally:
            client.close()
        try:
            engine = RapidEngine(paths)
            engine.load()
            result['ocr_models'] = engine.snapshot
        except Exception as exc:
            result['ocr_error'] = str(exc)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1 if result.get('server_error') or result.get('ocr_error') else 0
    def progress(event):
        print(f"PDF {event['pdf_page_number']}/{event['total_pdf_pages']} · {event['phase']} · {event['message']}", flush=True)
    document, manifest = extract(args.pdf, args.out, local=local,
        settings=ExtractionSettings(dpi=args.dpi, ocr=not args.no_ocr,
            preparation_workers=args.preparation_workers, structure_all=args.structure_all,
            mode='ocr' if args.command == 'ocr' else 'extract'),
        max_pages=args.max_pages, start_page=args.start_page, model_paths=paths, progress=progress,
        retry_incomplete=args.retry_incomplete)
    print(json.dumps({'output': str(Path(args.out).resolve()), 'status': manifest['status'],
        'selected_pages': manifest['selected_pages'], 'document_pages': len(document['pages']),
        'provider_api_cost_usd': 0, 'local_generation_calls': manifest.get('local_generation_calls', 0)}, indent=2))
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (ValueError, FileNotFoundError) as error:
        print('Error: '+str(error), file=sys.stderr)
        raise SystemExit(2)
