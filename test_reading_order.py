"""Replay the actual Smart Plug export failure without rerunning layout models."""
import json
from pathlib import Path
import unittest
from docling_core.types.doc import DoclingDocument

ROOT = Path(__file__).parent

class ReadingOrderTests(unittest.TestCase):
    def test_smart_plug_export_and_google_steps(self):
        from convert import export_document
        doc = DoclingDocument.model_validate_json((ROOT / 'tests/fixtures/smart-plug.docling.json').read_text())
        layout = json.loads((ROOT / 'layouts/smart-plug.json').read_text())
        markdown, quality = export_document(doc, layout)
        self.assertEqual(quality['missing_text_items'], [])
        self.assertEqual(quality['assigned_text_items'], 113)
        google = markdown.split('วิธีเชื่อมต่อ Smart Device กับ Google Home')[1].split('การแก้ไขปัญหาและคำถามที่พบบ่อย')[0]
        markers = ["1. คลิก", "2. คลิก", "3. เปิดแอป", "4. คลิก", "5. กรอก", "6. เพิ่ม", "7. ตอนนี้"]
        positions = [google.index(m) for m in markers]
        self.assertEqual(positions, sorted(positions))
        self.assertLess(markdown.index('1. ดาวน์โหลดแอป'), markdown.index('การกำหนดค่าโหมด EZ'))
        self.assertEqual(markdown.count('## Panel '), 14)
        refs = [ref for panel in quality['panels'] for ref in panel['text_refs']]
        self.assertEqual(len(refs), len(set(refs)))
        self.assertEqual(set(refs), {text.self_ref for text in doc.texts})
        for title, end in [('การกำหนดค่าโหมด EZ', 'การกำหนดค่าโหมด AP'),
                           ('การกำหนดค่าโหมด AP', 'วิธีเชื่อมต่อ Smart Device')]:
            section = markdown.split(title, 1)[1].split(end, 1)[0]
            import re
            steps = re.findall(r'^([1-6])\. ', section, re.M)
            self.assertEqual(steps, list('123456'))

class PanelGuardTests(unittest.TestCase):
    def setUp(self):
        self.document = DoclingDocument.model_validate_json((ROOT / 'tests/fixtures/smart-plug.docling.json').read_text())
        self.layout = json.loads((ROOT / 'layouts/smart-plug.json').read_text())

    def test_default_recovers_text_but_flags_reading_order(self):
        from convert import export_document
        markdown, quality = export_document(self.document)
        self.assertEqual(quality['missing_text_items'], [])
        self.assertEqual(quality['reading_order'], 'unverified')
        self.assertLess(markdown.index('7. ตอนนี้'), markdown.index('3. เปิดแอป'))

    def test_rejects_text_crossing_boundary(self):
        from convert import export_document
        self.layout['panels'][0]['bbox'][2] = 300
        with self.assertRaisesRegex(ValueError, 'outside or crossing'):
            export_document(self.document, self.layout)

    def test_rejects_wrong_page_size(self):
        from convert import export_document
        self.layout['page_sizes']['1'][0] = 1000
        with self.assertRaisesRegex(ValueError, 'page sizes'):
            export_document(self.document, self.layout)

    def test_same_line_fragments_read_left_to_right(self):
        from convert import export_document
        markdown, _ = export_document(self.document, self.layout)
        self.assertIn('รีเซ็ตเป็นค่าจากโรงงาน: หลังจากเสียบปลั๊กอัจฉริยะเข้ากับเต้ารับ', markdown)

    def test_rejects_wrong_source_before_conversion(self):
        from convert import convert
        with self.assertRaisesRegex(ValueError, 'source hash'):
            convert(ROOT / 'tests/fixtures/smart-plug.docling.json', self.layout)

    def test_placeholder_only_export_is_rejected(self):
        from panel_order import export_document
        from unittest.mock import patch
        document = DoclingDocument(name='empty')
        with patch.object(DoclingDocument, 'export_to_markdown', return_value='<!-- image -->'):
            with self.assertRaisesRegex(ValueError, 'no readable content'):
                export_document(document)

    def test_coverage_reports_missing_body_text(self):
        from panel_order import coverage
        quality = coverage(self.document, '<!-- image -->')
        self.assertEqual(len(quality['missing_text_items']), 113)

if __name__ == '__main__':
    unittest.main()
