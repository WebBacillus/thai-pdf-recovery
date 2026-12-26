"""Evidence, transfer, masked offset, and publication regression tests."""
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject

from knowledge import Knowledge, KnowledgeView
from pipeline import run
from recovery import (_offsets, approximate_labels, font_objects, inspect, read_mapping,
                      transfer_labels)
from reference import ReferenceCatalog

ROOT = Path(__file__).resolve().parent


class PipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        experiment = ROOT / 'experiment'
        manifest = json.loads((experiment / 'manifest.json').read_text(encoding='utf-8'))
        if any(not (experiment / item['path']).is_file() for item in manifest['files']):
            raise unittest.SkipTest('Requires the local PDFs and font listed in experiment/manifest.json')
        cls.temp = tempfile.TemporaryDirectory()
        cls.home = Path(cls.temp.name)
        cls.knowledge = Knowledge(cls.home / 'knowledge.sqlite')
        cls.catalog = ReferenceCatalog(ROOT / 'experiment/fonts')
        cls.knowledge.register_references(cls.catalog)
        cls.paths = sorted((ROOT / 'experiment/pdfs').glob('*.pdf'))
        for path in cls.paths:
            cls.knowledge.ingest(path)
        cls.view = cls.knowledge.view()

    @classmethod
    def tearDownClass(cls):
        cls.knowledge.close(); cls.temp.cleanup()

    def source(self, name):
        return ROOT / 'experiment/pdfs' / (name + '.pdf')

    def test_real_vacuum_23_changes(self):
        reader = PdfReader(self.source('handheld-vacuum-cleaner'))
        plan = inspect(reader, self.view)
        self.assertEqual(plan.issues, [])
        self.assertEqual(len(plan.changes), 23)
        transfers = [c for c in plan.changes if c['method'] == 'verified Regular transfer']
        self.assertEqual(len(transfers), 16)
        # The new library uses only reference-confirmed labels as source answers.
        self.assertEqual({c['matching_known_codes'] for c in transfers}, {71, 17})
        plan.apply()
        written = io.BytesIO(); PdfWriter(clone_from=reader).write(written)
        reopened = inspect(PdfReader(io.BytesIO(written.getvalue())), self.view)
        self.assertEqual(reopened.issues, [])
        self.assertEqual(reopened.changes, [])

    def test_corpus_audit_distinguishes_unused_unknown_mapping(self):
        from experiment.truex_corpus import audit
        reader = PdfReader(self.source('controlled-broken'))
        before = audit(reader)
        self.assertEqual(before['unknown_mappings'], 1)
        self.assertEqual(before['unknown_uses'], 5)
        obj = next(o for o, m in font_objects(reader) if m['style'] == 'aktivgroteskthai-regular')
        import re
        raw = obj['/ToUnicode'].get_object().get_data().decode('latin1')
        raw = re.sub(r'(\d+) beginbfchar', lambda m: f'{int(m[1])+1} beginbfchar', raw)
        raw = raw.replace('endbfchar', '<FFFE> <FFFD>\nendbfchar')
        stream = DecodedStreamObject(); stream.set_data(raw.encode('latin1'))
        obj[NameObject('/ToUnicode')] = stream
        after = audit(reader)
        self.assertEqual(after['unknown_mappings'], 2)
        self.assertEqual(after['unknown_uses'], 5)

    def test_masked_offset_62_known_glyphs(self):
        books = self.view.compatible_regular_groups()
        self.assertEqual(len(books), 1)
        count = 0
        for profile in self.view.profiles:
            if profile['style'] not in {'aktivgroteskthai-semibold', 'aktivgroteskthai-italic'} or profile['error']:
                continue
            _, diagnostic = approximate_labels(profile['entries'], self.view, books[0])
            self.assertNotIn('reason', diagnostic)
            count += diagnostic['known_glyphs_checked']
        self.assertEqual(count, 62)
        cooker = inspect(PdfReader(self.source('smart-multi-function-cooker')), self.view)
        self.assertEqual(cooker.issues, [])
        self.assertEqual(sum(c.get('approximate', False) for c in cooker.changes), 11)

    def test_ingestion_idempotent_and_revision_frozen(self):
        before = self.knowledge.status()
        for path in self.paths:
            self.knowledge.ingest(path)
        self.knowledge.register_references(self.catalog)
        self.assertEqual(before, self.knowledge.status())
        self.assertEqual(self.knowledge.view(0).profiles, [])
        self.assertEqual(self.knowledge.view(0).refs, [])

    def test_reference_cache_skips_indexing_and_records_invalid_font(self):
        directory = self.home / 'reference-import'
        directory.mkdir()
        (directory / 'valid.ttf').write_bytes((ROOT / 'experiment/fonts/AktivGroteskThai-Regular.ttf').read_bytes())
        (directory / 'invalid.ttf').write_bytes(b'not a font')
        catalog = ReferenceCatalog(directory, strict=False)
        self.assertEqual(len(catalog.manifest), 1)
        self.assertEqual(len(catalog.errors), 1)
        k = Knowledge(self.home / 'reference-cache.sqlite')
        try:
            k.register_references(catalog)
            self.assertEqual(k.status()['invalid_reference_files'], 1)
            before = k.revision
            with patch('reference.outline', side_effect=AssertionError('Cached font reindexed')):
                cached = ReferenceCatalog(directory, skip_hashes=k.reference_hashes(), strict=False)
            self.assertEqual(cached.manifest, [])
            self.assertEqual(cached.errors, [])
            k.register_references(cached)
            self.assertEqual(k.revision, before)
        finally:
            k.close()

    def test_insertion_order_does_not_change_codebooks(self):
        other = Knowledge(self.home / 'reverse.sqlite')
        try:
            other.register_references(self.catalog)
            for path in reversed(self.paths):
                other.ingest(path)
            def values(view):
                return [{c: l['value'] for c, l in b['labels'].items()}
                        for b in view.compatible_regular_groups()]
            self.assertEqual(values(other.view()), values(self.view))
        finally:
            other.close()

    def test_small_library_can_learn_from_later_document(self):
        k = Knowledge(self.home / 'growing.sqlite')
        try:
            k.register_references(self.catalog)
            source = self.source('handheld-vacuum-cleaner')
            k.ingest(source); old = k.view()
            self.assertTrue(inspect(PdfReader(source), old).issues)
            for path in self.paths:
                k.ingest(path)
            self.assertEqual(inspect(PdfReader(source), k.view()).issues, [])
            self.assertTrue(inspect(PdfReader(source), old).issues)
        finally:
            k.close()

    def test_known_target_conflict_stops_its_font(self):
        reader = PdfReader(self.source('handheld-vacuum-cleaner'))
        obj = next(obj for obj, item in font_objects(reader) if item['style'] == 'aktivgroteskthai-light')
        raw = obj['/ToUnicode'].get_object().get_data().decode('latin1')
        import re
        changed = re.sub(r'<([0-9A-Fa-f]{4})>\s*<0[Ee]01>', r'<\1> <0E02>', raw)
        self.assertNotEqual(raw, changed)
        stream = DecodedStreamObject(); stream.set_data(changed.encode('latin1'))
        obj[NameObject('/ToUnicode')] = stream
        plan = inspect(reader, self.view)
        self.assertTrue(plan.issues)
        self.assertFalse(any(c['style'] == 'aktivgroteskthai-light' for c in plan.changes))
        plan.apply()
        self.assertEqual(obj['/ToUnicode'].get_object().get_data(), changed.encode('latin1'))

    def test_anchors_and_build_shape_guard(self):
        book = self.view.compatible_regular_groups()[0]
        small = dict((c, l['value']) for c, l in list(book['labels'].items())[:9])
        self.assertIsNone(transfer_labels(small, book))
        profile = next(p for p in self.view.profiles if p['style'] == 'aktivgroteskthai-regular' and not p['error'])
        duplicate = {**profile, 'id': 'different-build', 'entries': {c: dict(e) for c, e in profile['entries'].items()}}
        code = next(c for c, e in duplicate['entries'].items() if e['shape'])
        duplicate['entries'][code]['shape'] = 'different-shape'
        view = KnowledgeView(self.view.revision, self.view.refs, [profile, duplicate])
        self.assertEqual(len(view.compatible_regular_groups()), 2)

    def test_accepted_approximate_and_partial_publication(self):
        from docling_core.types.doc import DoclingDocument
        document = DoclingDocument(name='publication-test')
        document.add_text(label='text', text='ภาษาไทย')
        document.add_page(page_no=1, size={'width': 100, 'height': 100})
        with patch('convert.convert_document', return_value=document):
            report = run(self.source('smart-multi-function-cooker'), self.view, self.home / 'approximate')
            self.assertEqual(report['status'], 'accepted')
            self.assertTrue(report['approximate'])
            partial = run(self.source('smart-camera-5-pro-ai-dual-lens'), self.view, self.home / 'partial')
            self.assertEqual(partial['status'], 'partial')
            self.assertEqual({p.name for p in (self.home / 'partial').iterdir()}, {'repaired.pdf', 'document.raw.md', 'document.md', 'report.json'})
            with self.assertRaises(ValueError):
                run(self.source('smart-camera-5-pro-ai-dual-lens'), self.view, self.home / 'partial')

    def test_picture_children_require_reading_order_review(self):
        from docling_core.types.doc import DoclingDocument
        document = DoclingDocument.model_validate_json(
            (ROOT / 'tests/fixtures/smart-plug.docling.json').read_text())
        with patch('convert.convert_document', return_value=document):
            report = run(self.source('controlled-readable'), self.view, self.home / 'picture-order')
        self.assertEqual(report['status'], 'partial')
        self.assertEqual(report['markdown_quality']['missing_text_items'], [])
        self.assertTrue(any('reading order' in issue['reason'] for issue in report['issues']))

    def test_reviewed_robot_limits_prevent_accepted_status(self):
        from docling_core.types.doc import DoclingDocument
        from hashlib import sha256
        source = self.source('controlled-readable')
        document = DoclingDocument.model_validate_json(
            (ROOT / 'tests/fixtures/smart-robot-cleaner-th.docling.json').read_text())
        layout = json.loads((ROOT / 'layouts/smart-robot-cleaner-th.json').read_text())
        layout['source_sha256'] = sha256(source.read_bytes()).hexdigest()
        with patch('convert.convert_document', return_value=document):
            report = run(source, self.view, self.home / 'robot-limits', layout)
        self.assertEqual(report['status'], 'partial')
        self.assertEqual(report['markdown_quality']['assigned_text_items'], 431)
        self.assertTrue(any('specification values' in issue['reason'] for issue in report['issues']))

    def test_empty_export_does_not_publish_manual(self):
        from docling_core.types.doc import DoclingDocument
        document = DoclingDocument(name='empty')
        with patch('convert.convert_document', return_value=document):
            output = self.home / 'empty-export'
            report = run(self.source('controlled-readable'), self.view, output)
        self.assertEqual(report['status'], 'failed')
        self.assertEqual({p.name for p in output.iterdir()}, {'report.json'})

    def test_failed_conversion_publishes_report_only(self):
        with patch('convert.convert_document', side_effect=RuntimeError('renderer failed')):
            output = self.home / 'failed'
            report = run(self.source('controlled-broken'), self.view, output)
        self.assertEqual(report['status'], 'failed')
        self.assertEqual({p.name for p in output.iterdir()}, {'report.json'})

    def test_inferred_outputs_do_not_train_offsets(self):
        k = Knowledge(self.home / 'feedback.sqlite')
        try:
            k.register_references(self.catalog)
            for path in self.paths:
                k.ingest(path)
            before = _offsets(k.view(), k.view().compatible_regular_groups()[0])
            reader = PdfReader(self.source('smart-multi-function-cooker'))
            plan = inspect(reader, k.view()); plan.apply()
            # All target labels in this simulated derived input are marked inferred.
            markers = []
            for obj, item in font_objects(reader):
                if item['style'] in {'aktivgroteskthai-semibold', 'aktivgroteskthai-italic'} and '/ToUnicode' in obj:
                    for code, text in read_mapping(obj['/ToUnicode'].get_object().get_data().decode('latin1')).items():
                        markers.append([item['style'], code, text])
            output = self.home / 'derived.pdf'
            writer = PdfWriter(clone_from=reader)
            from hashlib import sha256
            writer.add_metadata({'/ThaiPipelineInferred': json.dumps(markers),
                                 '/ThaiPipelineSourceSha256': sha256(self.source('smart-multi-function-cooker').read_bytes()).hexdigest()})
            writer.write(output); digest = k.ingest(output)
            for profile in k.view().profiles:
                if profile['document_sha'] == digest and profile['style'] in {'aktivgroteskthai-semibold', 'aktivgroteskthai-italic'}:
                    self.assertTrue(all(e['inferred'] for e in profile['entries'].values()))
            self.assertEqual(before, _offsets(k.view(), k.view().compatible_regular_groups()[0]))
        finally:
            k.close()


if __name__ == '__main__':
    unittest.main()
