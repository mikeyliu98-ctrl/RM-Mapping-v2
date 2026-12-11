"""Read-only structural audit of the live source-to-workbook run."""
from collections import Counter
import json
from pathlib import Path
import zipfile
import xml.etree.ElementTree as ET

HERE=Path(__file__).resolve().parent
directory=Path(json.loads((HERE/'run-location.json').read_text())['directory'])
manifest=json.loads((directory/'manifest.json').read_text())
report={'directory':str(directory),'status':manifest['status'],
    'stages':{key:value['status'] for key,value in manifest['stages'].items()},
    'complete_pipeline':all(stage['status'] in {'completed','completed_with_warnings'} for stage in manifest['stages'].values()),
    'checks':{},'limitations':['Structural checks do not establish perfect policy interpretation or exhaustive semantic recall.']}
stages={}
for stage,state in manifest['stages'].items():
    if state.get('output_path') and Path(state['output_path']).is_file():
        stages[stage]=json.loads(Path(state['output_path']).read_text())
if 'pdf' in stages or 'import' in stages:
    paths=stages.get('pdf',{}).get('source_paths',[]) or [doc['content_path'] for doc in stages.get('import',{}).get('documents',[])]
    if paths:
        content=json.loads(Path(paths[0]).read_text())
        pages=content['pages']
        report['checks']['all_actual_pdf_pages_present']=sorted(page['pdf_page_number'] for page in pages)==list(range(1,107))
        report['checks']['document_hash_matches_uploaded_pdf']=content['pdf_sha256']==manifest['documents'][0]['pdf_sha256']
        report['content_page_statuses']=dict(Counter(page['status'] for page in pages))
        report['checks']['actual_page_91_retains_17_point_7']='17.7' in json.dumps(next(page for page in pages if page['pdf_page_number']==91))
        report['checks']['block_page_references_correct']=all(block['pdf_page_number']==page['pdf_page_number'] for page in pages for block in page['blocks'])
        report['checks']['no_estimated_chart_values']=all(not block['estimated_chart_values'] for page in pages for block in page['blocks'])
if 'import' in stages:
    report['checks']['imported_page_units_106']=len(stages['import']['documents'][0]['units'])==106
for stage in ('actions','targets'):
    if stage in stages:
        row=stages[stage]['documents'][0]
        report[stage]={'status':row['status'],'processed_pages':len(set(row.get('processed_page_ids',[]))),
            'total_pages':106,'error':row.get('error','')}
        report['checks'][stage+'_all_pages_screened']=report[stage]['processed_pages']==106
if 'export' in stages:
    output=stages['export']
    report['checks']['export_declares_complete']=output.get('complete_export') is True
    report['export_summary']=output.get('summary')
    report['artifacts']=output.get('artifacts')
    workbook=Path(output['artifacts']['workbook'])
    ns={'s':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
    with zipfile.ZipFile(workbook) as bundle:
        report['checks']['workbook_zip_integrity']=bundle.testzip() is None
        book=ET.fromstring(bundle.read('xl/workbook.xml'))
        report['workbook_sheets']=[sheet.attrib['name'] for sheet in book.findall('s:sheets/s:sheet',ns)]
        report['workbook_error_cells']=sum(len(ET.fromstring(bundle.read(name)).findall('.//s:c[@t="e"]',ns))
            for name in bundle.namelist() if name.startswith('xl/worksheets/sheet') and name.endswith('.xml'))
        report['checks']['no_workbook_error_cells']=report['workbook_error_cells']==0
(HERE/'latest-audit.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report,indent=2))
