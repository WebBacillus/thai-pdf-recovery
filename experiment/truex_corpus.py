"""Audit all families in a local corpus; isolate the effect of added reference fonts."""
import argparse
from collections import Counter
from datetime import datetime
from hashlib import sha256
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import time
from zoneinfo import ZoneInfo

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
from pypdf import PdfReader, PdfWriter
from pypdf._cmap import _parse_to_unicode
from pypdf.generic import ContentStream
from knowledge import Knowledge, KnowledgeView
from recovery import POLICY_VERSION, font_objects, inspect
from reference import ReferenceCatalog


def extract(path):
    result = subprocess.run(['pdftotext', '-layout', str(path), '-'], capture_output=True, timeout=180)
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors='replace'))
    return result.stdout.decode('utf-8')


def audit(reader):
    """Count explicit replacement mappings and actual text-show uses, including Forms."""
    rows, indexed, mappings = [], {}, {}
    for obj, metadata in font_objects(reader):
        index = metadata['subset_index']; indexed[id(obj)] = index
        width = 2 if obj.get('/Subtype') == '/Type0' else 1
        mapping, error = {}, None
        if '/ToUnicode' in obj:
            try:
                parsed, _ = _parse_to_unicode(obj)
                mapping = {f'{ord(k):0{width*2}X}': v for k, v in parsed.items()
                           if isinstance(k, str) and len(k) == 1}
            except Exception as exc:
                error = str(exc)
        mappings[index] = mapping, width
        rows.append({**metadata, 'unknown_codes': sorted(c for c, t in mapping.items() if '\ufffd' in t),
                     'has_tounicode': '/ToUnicode' in obj, 'mapping_error': error})
    uses = Counter()

    def walk(content, resources, font=None, ancestors=()):
        if content is None or resources is None:
            return
        resources = resources.get_object()
        fonts = resources.get('/Font'); fonts = fonts.get_object() if fonts else {}
        forms = resources.get('/XObject'); forms = forms.get_object() if forms else {}
        saved = []
        for operands, operator in ContentStream(content, reader).operations:
            if operator == b'q':
                saved.append(font)
            elif operator == b'Q':
                font = saved.pop() if saved else font
            elif operator == b'Tf':
                ref = fonts.get(operands[0])
                font = indexed.get(id(ref.get_object())) if ref is not None else None
            elif operator == b'Do':
                ref = forms.get(operands[0])
                if ref is not None:
                    obj = ref.get_object()
                    if obj.get('/Subtype') == '/Form':
                        if id(obj) in ancestors:
                            raise ValueError('Recursive Form in audit')
                        walk(obj, obj.get('/Resources') or resources, font, ancestors + (id(obj),))
            elif operator in (b'Tj', b'TJ', b"'", b'"') and font is not None:
                _, width = mappings[font]
                value = operands[-1]
                for segment in value if isinstance(value, list) else [value]:
                    if isinstance(segment, (int, float)):
                        continue
                    raw = segment if isinstance(segment, bytes) else segment.original_bytes
                    if len(raw) % width:
                        raise ValueError('Unsupported text code width in audit')
                    for i in range(0, len(raw), width):
                        uses[font, raw[i:i+width].hex().upper()] += 1

    for page in reader.pages:
        walk(page.get_contents(), page.get('/Resources'))
    for row in rows:
        index = row['subset_index']
        row['unknown_uses'] = sum(uses[index, c] for c in row['unknown_codes'])
        row['used_unknown_codes'] = [c for c in row['unknown_codes'] if uses[index, c]]
        row['unknown_usage'] = {c: uses[index, c] for c in row['used_unknown_codes']}
    return {'fonts': rows, 'unknown_mappings': sum(len(r['unknown_codes']) for r in rows),
            'unknown_uses': sum(r['unknown_uses'] for r in rows),
            'audit_errors': [r['mapping_error'] for r in rows if r['mapping_error']]}


def validate_copy(original, repaired, plan):
    old, new = list(font_objects(original)), list(font_objects(repaired))
    assert len(old) == len(new)
    for a, b in zip(original.pages, repaired.pages):
        content = lambda page: page.get_contents().get_data() if page.get_contents() is not None else b''
        assert content(a) == content(b), 'Page content stream changed'
    for index, ((a, ma), (b, mb)) in enumerate(zip(old, new)):
        assert ma['style'] == mb['style']
        if '/ToUnicode' in a:
            left, _ = _parse_to_unicode(a)
            right, _ = _parse_to_unicode(b)
            expected = dict(left)
            for change in plan.changes:
                if change['subset_index'] == index:
                    code = chr(int(change['code'], 16))
                    assert '\ufffd' in left[code]
                    expected[code] = change['value']
            assert right == expected, 'Known mapping changed or an unexpected repair was written'
        da = a['/DescendantFonts'][0].get_object() if '/DescendantFonts' in a else a
        db = b['/DescendantFonts'][0].get_object() if '/DescendantFonts' in b else b
        if da.get('/FontDescriptor'):
            fa = da['/FontDescriptor'].get_object(); fb = db['/FontDescriptor'].get_object()
            for key in ('/FontFile', '/FontFile2', '/FontFile3'):
                if key in fa:
                    assert fa[key].get_object().get_data() == fb[key].get_object().get_data(), 'Embedded font changed'
    for change in plan.changes:
        mapping, _ = _parse_to_unicode(new[change['subset_index']][0])
        assert mapping[chr(int(change['code'], 16))] == change['value'], 'Written mapping differs'


def metrics(rows, key):
    data = [r[key] for r in rows if key in r]
    return {'files': len(data), 'unknown_mappings': sum(r['unknown_mappings'] for r in data),
            'unknown_uses': sum(r['unknown_uses'] for r in data),
            'files_using_unknown': sum(r['unknown_uses'] > 0 for r in data)}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('corpus', type=Path)
    cli.add_argument('--output', type=Path)
    cli.add_argument('--skip-markdown', action='store_true')
    args = cli.parse_args()
    root = args.corpus.resolve()
    paths = sorted(p for p in root.rglob('*') if p.is_file() and p.suffix.lower() == '.pdf')
    if not paths:
        cli.error('Corpus has no PDFs')
    output = (args.output or PROJECT / 'experiment/results' / ('truex-' + datetime.now(
        ZoneInfo('Asia/Bangkok')).strftime('%Y%m%d-%H%M%S'))).resolve()
    if output.exists() or output.is_relative_to(root):
        cli.error('Choose a fresh output directory outside the corpus')
    output.mkdir(parents=True)
    target_db = output / 'knowledge.sqlite'
    with sqlite3.connect(f'file:{PROJECT / "data/knowledge.sqlite"}?mode=ro', uri=True) as source_db:
        with sqlite3.connect(target_db) as target:
            source_db.backup(target)
    knowledge = Knowledge(target_db)
    catalog = ReferenceCatalog(PROJECT / 'data/fonts', skip_hashes=knowledge.reference_hashes(), strict=False)
    knowledge.register_references(catalog)
    # Collect the entire corpus before either recovery strategy sees it.
    for number, path in enumerate(paths, 1):
        print(f'[collect {number}/{len(paths)}] {path.name}', flush=True)
        knowledge.ingest(path)
    view = knowledge.view()
    baseline = KnowledgeView(view.revision, [r for r in view.refs if r['style'] == 'aktivgroteskthai-regular'], view.profiles)
    rows = []
    for number, path in enumerate(paths, 1):
        print(f'[audit {number}/{len(paths)}] {path.name}', flush=True)
        raw = path.read_bytes(); digest = sha256(raw).hexdigest()
        case = output / 'cases' / digest[:16]; case.mkdir(parents=True, exist_ok=True)
        row = {'source': str(path), 'relative_path': str(path.relative_to(root)), 'sha256': digest, 'case': str(case)}
        try:
            original = PdfReader(io.BytesIO(raw)); row['before'] = audit(original)
            text = extract(path); (case / 'before.txt').write_text(text)
            row['extracted_fffd_before'] = text.count('\ufffd')
            old = PdfReader(io.BytesIO(raw)); old_plan = inspect(old, baseline); old_plan.apply()
            row['regular_only'] = audit(old)
            reader = PdfReader(io.BytesIO(raw)); plan = inspect(reader, view); plan.apply()
            row.update(changes=plan.changes, issues=plan.issues)
            if plan.changes:
                repaired = case / 'repaired.pdf'
                writer = PdfWriter(clone_from=reader)
                writer.add_metadata({'/ThaiPipelineSourceSha256': digest, '/ThaiPipelineInferred': json.dumps(
                    [[c['style'], c['code'], c['value']] for c in plan.changes if c['method'] != 'exact normalized outline'])})
                writer.write(repaired)
                validate_copy(original, PdfReader(repaired), plan)
                row['pdf_integrity_verified'] = True
            else:
                repaired = path
            row['repaired_pdf'] = str(repaired)
            row['current'] = audit(PdfReader(repaired))
            after_text = extract(repaired); (case / 'after.txt').write_text(after_text)
            row['extracted_fffd_after'] = after_text.count('\ufffd')
            row['source_preserved'] = sha256(path.read_bytes()).hexdigest() == digest
            assert row['source_preserved']
        except Exception as exc:
            row['error'] = f'{type(exc).__name__}: {exc}'
        rows.append(row)
        (case / 'audit.json').write_text(json.dumps(row, ensure_ascii=False, indent=2) + '\n')
        (output / 'audit.json').write_text(json.dumps(rows, ensure_ascii=False, indent=2) + '\n')
    summary = {'source_directory': str(root), 'knowledge_revision': view.revision, 'policy_version': POLICY_VERSION,
               'references': len(view.refs), 'baseline_references': len(baseline.refs),
               'before': metrics(rows, 'before'), 'regular_only': metrics(rows, 'regular_only'),
               'current_fonts': metrics(rows, 'current'), 'errors': [r for r in rows if 'error' in r],
               'extracted_fffd_before': sum(r.get('extracted_fffd_before', 0) for r in rows),
               'extracted_fffd_after': sum(r.get('extracted_fffd_after', 0) for r in rows)}
    by_family = {}
    for label in ('before', 'regular_only', 'current'):
        for row in rows:
            for font in row.get(label, {}).get('fonts', []):
                family = font['style'].rsplit('-', 1)[0]
                values = by_family.setdefault(family, {k: {'unknown_mappings': 0, 'unknown_uses': 0} for k in ('before', 'regular_only', 'current')})
                values[label]['unknown_mappings'] += len(font['unknown_codes'])
                values[label]['unknown_uses'] += font['unknown_uses']
    summary['by_family'] = {f: v for f, v in by_family.items() if v['before']['unknown_mappings']}
    summary['remaining'] = [{'file': r['relative_path'], 'fonts': [f for f in r.get('current', {}).get('fonts', []) if f['unknown_uses']],
                             'issues': r.get('issues', [])} for r in rows if r.get('current', {}).get('unknown_uses')]
    (output / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({k: summary[k] for k in ('before', 'regular_only', 'current_fonts', 'extracted_fffd_before', 'extracted_fffd_after')}, indent=2), flush=True)
    # Isolate native Docling parsing: a bad PDF cannot kill the corpus audit.
    if not args.skip_markdown:
        selected = [r for r in rows if 'error' not in r and r.get('extracted_fffd_before', 0) > 0]
        for number, row in enumerate(selected, 1):
            print(f'[markdown {number}/{len(selected)}] {row["relative_path"]}', flush=True)
            case = Path(row['case']); started = time.monotonic()
            with (case / 'markdown.log').open('w') as log:
                try:
                    result = subprocess.run([sys.executable, str(PROJECT / 'convert.py'), row['repaired_pdf'],
                                             str(case / 'document.md')], stdout=log, stderr=log, timeout=600)
                    row['markdown_status'] = 'parsed' if result.returncode == 0 else f'failed ({result.returncode})'
                except subprocess.TimeoutExpired:
                    row['markdown_status'] = 'timeout'
            row['markdown_seconds'] = round(time.monotonic() - started, 2)
            if (case / 'document.md').is_file():
                row['markdown_fffd'] = (case / 'document.md').read_text().count('\ufffd')
            (case / 'audit.json').write_text(json.dumps(row, ensure_ascii=False, indent=2) + '\n')
            (output / 'audit.json').write_text(json.dumps(rows, ensure_ascii=False, indent=2) + '\n')
        summary['markdown_statuses'] = dict(Counter(r['markdown_status'] for r in selected))
        summary['markdown_fffd'] = sum(r.get('markdown_fffd', 0) for r in selected)
        (output / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n')
    knowledge.close()
    print(f'Results: {output}', flush=True)
    return 1 if summary['errors'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
