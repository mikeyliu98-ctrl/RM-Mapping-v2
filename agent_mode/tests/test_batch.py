"""Offline tests for agent-mode folder batches. No model or API is called."""
import sys
from pathlib import Path

import pytest

pytest.importorskip('openpyxl')
SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))

import batch as B  # noqa: E402


def make_pdf(path, lines):
    """Write a one-page PDF with real text, without any PDF library."""
    text = ' '.join(f'({line.replace("(", "").replace(")", "")}) Tj 0 -16 Td' for line in lines)
    stream = f'BT /F1 11 Tf 50 750 Td {text} ET'.encode()
    objects = [b'<< /Type /Catalog /Pages 2 0 R >>',
               b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
               b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R '
               b'/Resources << /Font << /F1 5 0 R >> >> >>',
               b'<< /Length ' + str(len(stream)).encode() + b' >>\nstream\n' + stream + b'\nendstream',
               b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>']
    out, offsets = bytearray(b'%PDF-1.4\n'), []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out += f'{i} 0 obj\n'.encode() + obj + b'\nendobj\n'
    xref = len(out)
    out += f'xref\n0 {len(objects) + 1}\n0000000000 65535 f \n'.encode()
    out += b''.join(f'{o:010d} 00000 n \n'.encode() for o in offsets)
    out += f'trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode()
    path.write_bytes(bytes(out))


LAW = ['The Fisheries Management Act, 2025', 'Section 5. Functions of the Authority',
       '(a) license and inspect fish landing sites and fish processing establishments;',
       '(b) promote aquaculture development among smallholder farmers in rural areas;',
       '(c) establish a national fisheries data system and publish annual catch statistics.']


@pytest.fixture
def folder(tmp_path):
    make_pdf(tmp_path / 'Fisheries Act 2025.pdf', LAW)
    make_pdf(tmp_path / 'fisheries-act-2025.PDF', LAW + ['Schedule one.'])
    (tmp_path / 'notes.txt').write_text('not a pdf')
    (tmp_path / 'sub').mkdir()
    make_pdf(tmp_path / 'sub' / 'ignored.pdf', LAW)
    return tmp_path


def test_start_creates_output_and_registers_top_level_pdfs(folder, capsys):
    assert B.main(['start', str(folder)]) == 0
    out = capsys.readouterr().out
    assert (folder / 'output' / 'batch.json').is_file()
    assert '(created)' in out
    state = B.Batch(folder).state()
    assert [d['pdf'] for d in state['documents']] == ['Fisheries Act 2025.pdf', 'fisheries-act-2025.PDF']
    slugs = [d['slug'] for d in state['documents']]
    assert slugs == ['Fisheries_Act_2025', 'fisheries_act_2025_2']  # no clash on case-insensitive disks
    assert 'NEXT (init)' in out and 'Fisheries Act 2025.pdf' in out


def test_existing_output_folder_is_reused(folder):
    (folder / 'Output').mkdir()
    (folder / 'Output' / 'keep.txt').write_text('mine')
    B.main(['start', str(folder)])
    assert not (folder / 'output').exists() or (folder / 'output').samefile(folder / 'Output')
    assert (folder / 'Output' / 'batch.json').is_file()
    assert (folder / 'Output' / 'keep.txt').read_text() == 'mine'


def test_start_again_picks_up_new_pdfs_and_keeps_old_entries(folder, capsys):
    B.main(['start', str(folder)])
    first = B.Batch(folder).state()['documents'][0]
    make_pdf(folder / 'New Plan.pdf', LAW)
    B.main(['start', str(folder)])
    docs = B.Batch(folder).state()['documents']
    assert len(docs) == 3 and docs[0] == first
    assert 'newly registered: New Plan.pdf' in capsys.readouterr().out


def test_next_follows_pm_and_moves_on_when_workbook_exists(folder, capsys):
    pytest.importorskip('pdfplumber')
    import pm
    B.main(['start', str(folder)])
    batch = B.Batch(folder)
    entry = batch.state()['documents'][0]
    work = batch.work(entry)
    assert pm.main(['init', str(batch.pdf(entry)), '--work', str(work.root)]) == 0
    assert pm.main(['meta', '--work', str(work.root), '--country', 'Exampleland', '--title',
                    'The Fisheries Management Act, 2025', '--year', '2025', '--kind', 'legislation',
                    '--status', 'implemented']) == 0
    capsys.readouterr()
    B.main(['next', str(folder)])
    out = capsys.readouterr().out
    assert 'DOCUMENT 1 of 2' in out and 'NEXT (screen)' in out and 'show --batch 1' in out
    # A finished workbook marks the document done; the batch moves to the next PDF.
    batch.workbook(entry).write_bytes(b'placeholder')
    B.main(['next', str(folder)])
    out = capsys.readouterr().out
    assert 'DOCUMENT 2 of 2' in out and 'NEXT (init)' in out


def test_build_step_names_the_output_workbook(folder, monkeypatch):
    B.main(['start', str(folder)])
    batch = B.Batch(folder)
    entry = batch.state()['documents'][0]
    batch.work(entry).root.mkdir(parents=True)
    (batch.work(entry).root / 'doc.json').write_text('{}')
    monkeypatch.setattr(B.pm, 'progress', lambda work: (['status line'], 'build', 'build --out "OUTPUT.xlsx"'))
    text = B.next_step(batch)
    assert f'build --out "{batch.workbook(entry)}"' in text
    assert str(batch.output) in str(batch.workbook(entry))


def test_skip_and_complete_writes_summary(folder, capsys):
    B.main(['start', str(folder)])
    batch = B.Batch(folder)
    docs = batch.state()['documents']
    assert B.main(['skip', str(folder), '--pdf', docs[1]['pdf'], '--reason', 'duplicate copy']) == 0
    batch.workbook(docs[0]).parent.mkdir(parents=True, exist_ok=True)
    batch.workbook(docs[0]).write_bytes(b'placeholder')
    capsys.readouterr()
    B.main(['next', str(folder)])
    out = capsys.readouterr().out
    assert 'BATCH COMPLETE: 1 of 2' in out
    summary = (folder / 'output' / 'batch_summary.md').read_text()
    assert 'skipped: duplicate copy' in summary and 'Policy_Mapping_Fisheries_Act_2025.xlsx' in summary
    assert B.main(['unskip', str(folder), '--pdf', docs[1]['pdf']]) == 0
    capsys.readouterr()
    B.main(['next', str(folder)])
    assert 'DOCUMENT 2 of 2' in capsys.readouterr().out


def test_skip_needs_a_reason_and_a_known_name(folder, capsys):
    B.main(['start', str(folder)])
    assert B.main(['skip', str(folder), '--pdf', 'nope.pdf', '--reason', 'x']) == 2
    assert B.main(['skip', str(folder), '--pdf', 'Fisheries Act 2025.pdf', '--reason', '  ']) == 2


def test_empty_folder_and_missing_folder(tmp_path, capsys):
    assert B.main(['start', str(tmp_path)]) == 1
    assert 'No PDF files' in capsys.readouterr().out
    assert not (tmp_path / 'output').exists()
    assert B.main(['next', str(tmp_path / 'nowhere')]) == 2
    assert B.main(['status', str(tmp_path)]) == 2  # no batch started
