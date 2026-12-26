"""PDF recovery and Markdown, using a fixed SQLite evidence revision."""
import argparse
import io
import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from pypdf import PdfReader, PdfWriter
from knowledge import Knowledge
from recovery import POLICY_VERSION, font_objects, inspect, read_mapping
from reference import ReferenceCatalog

ROOT = Path(__file__).resolve().parent
EXIT_CODES = {'accepted': 0, 'partial': 3, 'rejected': 2, 'failed': 1}


def discover(source):
    source = Path(source).resolve()
    paths = sorted(p for p in source.rglob('*') if p.is_file() and p.suffix.lower() == '.pdf') if source.is_dir() else [source]
    if not paths or any(not p.is_file() or p.suffix.lower() != '.pdf' for p in paths):
        raise ValueError('Provide a PDF or a directory containing PDFs')
    return paths


def run(source, view, output, panel_layout=None):
    source, output = Path(source).resolve(), Path(output).resolve()
    if output.exists():
        raise ValueError(f'Output already exists: {output}')
    data = source.read_bytes(); digest = sha256(data).hexdigest()
    report = {'status': 'failed', 'source': str(source), 'source_sha256': digest,
              'knowledge_revision': view.revision, 'policy_version': POLICY_VERSION,
              'fonts': [], 'mapping_changes': [], 'issues': [], 'repaired_entries': 0,
              'repaired_pdf': None, 'markdown': None}
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='.thai-pdf-', dir=output.parent) as temporary:
        stage = Path(temporary)
        try:
            if panel_layout is not None and panel_layout.get('source_sha256') != digest:
                raise ValueError('Panel layout source hash does not match input PDF')
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted or not reader.pages or not list(font_objects(reader)):
                report.update(status='rejected', issues=[{'reason': 'Encrypted, empty, or no text font resources'}])
            else:
                plan = inspect(reader, view)
                report.update(fonts=plan.fonts, issues=plan.issues)
                plan.apply()
                target = stage / 'repaired.pdf'
                writer = PdfWriter(clone_from=reader)
                try:
                    inferred = json.loads((reader.metadata or {}).get('/ThaiPipelineInferred', '[]'))
                except (ValueError, TypeError):
                    inferred = []
                inferred.extend([c['style'], c['code'], c['value']] for c in plan.changes
                                if c['method'] != 'exact normalized outline')
                writer.add_metadata({'/ThaiPipelineInferred': json.dumps(inferred),
                                     '/ThaiPipelineSourceSha256': (reader.metadata or {}).get('/ThaiPipelineSourceSha256', digest)})
                writer.write(target)
                # Cloning can renumber objects: use traversal order as the stable subset identity.
                objects = list(font_objects(PdfReader(target)))
                original_objects = list(font_objects(reader))
                if len(objects) != len(original_objects):
                    raise ValueError('Written PDF font traversal changed')
                for (old, old_item), (new, new_item) in zip(original_objects, objects):
                    if old_item['style'] != new_item['style']:
                        raise ValueError('Written PDF font order changed')
                    for key in ('/ToUnicode',):
                        if (key in old) != (key in new) or (key in old and
                                old[key].get_object().get_data() != new[key].get_object().get_data()):
                            raise ValueError('Written PDF changed a mapping unexpectedly')
                for change in plan.changes:
                    obj = objects[change['subset_index']][0]
                    mapping = read_mapping(obj['/ToUnicode'].get_object().get_data().decode('latin1'))
                    if mapping[change['code']] != change['value']:
                        raise ValueError('Written PDF mapping verification failed')
                from convert import convert_document
                try:
                    document = convert_document(target)
                except ValueError as exc:
                    if 'PDF has no extracted text' in str(exc):
                        report.update(status='rejected', issues=report['issues'] + [{'reason': str(exc)}])
                        document = None
                    else:
                        raise
                if document is not None:
                    from panel_order import export_document
                    markdown, quality = export_document(document, panel_layout)
                    report['markdown_quality'] = quality
                    report['issues'].extend(quality.get('review_issues', []))
                    if quality['missing_text_items']:
                        report['issues'].append({'reason': 'Extracted body text missing from Markdown',
                                                 'text_refs': quality['missing_text_items']})
                    if quality['reading_order'] == 'unverified':
                        report['issues'].append({'reason': 'Picture child reading order needs review or a panel layout'})
                    replacement_count = markdown.count('\ufffd')
                    if replacement_count:
                        report['issues'].append({'reason': 'Replacement characters remain in Markdown',
                                                 'count': replacement_count})
                    from clean_markdown import clean
                    (stage / 'document.raw.md').write_text(markdown, encoding='utf-8')
                    markdown, cleaning = clean(markdown)
                    report['cleaning'] = cleaning
                    (stage / 'document.md').write_text(markdown, encoding='utf-8')
                    report.update(status='partial' if report['issues'] else 'accepted',
                                  mapping_changes=plan.changes, repaired_entries=len(plan.changes),
                                  pages=len(document.pages), markdown_replacement_count=replacement_count,
                                  approximate=any(c.get('approximate') for c in plan.changes),
                                  repaired_pdf=str(output / 'repaired.pdf'), markdown=str(output / 'document.md'),
                                  repaired_pdf_sha256=sha256(target.read_bytes()).hexdigest(),
                                  markdown_sha256=sha256(markdown.encode()).hexdigest())
            if sha256(source.read_bytes()).hexdigest() != digest:
                raise ValueError('Source changed during processing')
        except Exception as exc:
            report.update(status='failed', error=f'{type(exc).__name__}: {exc}',
                          mapping_changes=[], repaired_entries=0, repaired_pdf=None, markdown=None)
            for key in ('pages', 'markdown_replacement_count', 'approximate', 'repaired_pdf_sha256', 'markdown_sha256'):
                report.pop(key, None)
        if report['status'] not in {'accepted', 'partial'}:
            for p in stage.iterdir():
                p.unlink()
        (stage / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
        if output.exists():
            raise ValueError('Output appeared during processing')
        stage.rename(output)
    return report


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('source', nargs='?', type=Path)
    cli.add_argument('--references', type=Path, help='Reference fonts (default: data/fonts central symlink)')
    cli.add_argument('--knowledge', type=Path, default=ROOT / 'data/knowledge.sqlite')
    cli.add_argument('--knowledge-revision', type=int)
    cli.add_argument('--output', type=Path)
    cli.add_argument('--ingest-only', action='store_true')
    cli.add_argument('--status', action='store_true')
    cli.add_argument('--panel-layout', type=Path, help='Reviewed panel regions for a single PDF')
    args = cli.parse_args()
    knowledge = None
    try:
        if not args.status and args.source is None:
            cli.error('source is required')
        if not args.status and not args.ingest_only and args.output is None:
            cli.error('--output is required')
        if args.knowledge_revision is not None and (args.references or args.ingest_only):
            cli.error('Replay cannot ingest references or PDFs')
        paths = [] if args.status else discover(args.source)
        if args.output and args.output.exists():
            raise ValueError('Use a fresh output directory')
        if args.panel_layout and (args.status or args.ingest_only or args.source.is_dir()):
            cli.error('--panel-layout requires a single PDF conversion')
        panel_layout = json.loads(args.panel_layout.read_text()) if args.panel_layout else None
        knowledge = Knowledge(args.knowledge)
        if args.status:
            print(json.dumps(knowledge.status(), ensure_ascii=False, indent=2)); return 0
        if args.knowledge_revision is None:
            references = args.references
            if references is None and (ROOT / 'data/fonts').is_dir():
                references = ROOT / 'data/fonts'
            if references is not None:
                print(f'Loading reference fonts: {references.resolve()}', flush=True)
                catalog = ReferenceCatalog(references, skip_hashes=knowledge.reference_hashes(), strict=False)
                knowledge.register_references(catalog)
                for error in catalog.errors:
                    print(f"Skipped font: {error['source']} ({error['error']})", flush=True)
            # Deliberately finish every ingest before any repair.
            for path in paths:
                print(f'Collecting: {path.name}', flush=True)
                knowledge.ingest(path)
        view = knowledge.view(args.knowledge_revision)
        if args.ingest_only:
            print(json.dumps(knowledge.status(), ensure_ascii=False, indent=2)); return 0
        reports = []
        if args.source.is_dir():
            args.output.mkdir(parents=True)
        for path in paths:
            dest = (args.output / f'{path.stem}-{sha256(path.read_bytes()).hexdigest()[:12]}'
                    if args.source.is_dir() else args.output)
            print(f'Recovering: {path.name}', flush=True)
            report = run(path, view, dest, panel_layout)
            knowledge.record_run(dest, report)
            reports.append(report)
            print(f"{report['status'].upper()}: {dest}", flush=True)
        if args.source.is_dir():
            summary = {'knowledge_revision': view.revision, 'policy_version': POLICY_VERSION,
                       'cases': [{k: r.get(k) for k in ('source', 'status', 'repaired_entries', 'approximate', 'markdown', 'issues')}
                                 for r in reports]}
            (args.output / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n')
        for status in ('failed', 'rejected', 'partial'):
            if any(r['status'] == status for r in reports):
                return EXIT_CODES[status]
        return 0
    except Exception as exc:
        cli.exit(2, f'{type(exc).__name__}: {exc}\n')
    finally:
        if knowledge is not None:
            knowledge.close()


if __name__ == '__main__':
    raise SystemExit(main())
