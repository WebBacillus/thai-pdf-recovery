"""The robot leaflet fits panels but exposes within-panel failures."""
import json
from pathlib import Path
import unittest
from docling_core.types.doc import DoclingDocument
from panel_order import export_document

ROOT = Path(__file__).parent

class RobotPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = DoclingDocument.model_validate_json(
            (ROOT / 'tests/fixtures/smart-robot-cleaner-th.docling.json').read_text())
        cls.layout = json.loads((ROOT / 'layouts/smart-robot-cleaner-th.json').read_text())

    def test_all_extracted_items_assigned_once_in_printed_order(self):
        md, quality = export_document(self.doc, self.layout)
        self.assertEqual(quality['assigned_text_items'], 431)
        self.assertEqual(quality['missing_text_items'], [])
        self.assertNotIn('\ufffd', md)
        panels = quality['panels']
        self.assertEqual([p['panel_id'] for p in panels], ['Cover', 'Contents'] + [f'{i:02}' for i in range(1, 28)])
        refs = [ref for panel in panels for ref in panel['text_refs']]
        self.assertEqual(len(refs), len(set(refs)))
        self.assertEqual(set(refs), {t.self_ref for t in self.doc.texts})

    def test_known_limits_are_retained_in_quality_report(self):
        md, quality = export_document(self.doc, self.layout)
        self.assertEqual(len(quality['review_issues']), 3)
        # Passing extraction coverage must not imply PDF completeness.
        self.assertNotIn('2600 mAh', md)
        self.assertIn('เน้นจุดทำความสะอาด ทำความสะอาดมุม', md)

if __name__ == '__main__':
    unittest.main()
