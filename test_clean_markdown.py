import unittest
from clean_markdown import clean

class CleaningTests(unittest.TestCase):
    def test_preserves_steps_tables_and_hard_breaks(self):
        raw='## Panel 01\r\n\r\n<!-- image -->\r\n\r\n1. first  \r\ncontinued\r\n2. next\r\n\r\n| key | value |\r\n| --- | --- |\r\n| A | 5V |\r\n'
        result,report=clean(raw)
        self.assertIn('1. first  \ncontinued\n2. next',result)
        self.assertIn('| A | 5V |',result)
        self.assertNotIn('<!-- image -->',result)
        self.assertEqual(report['removed_image_placeholders'],1)
        self.assertEqual(clean(result)[0],result)
        self.assertNotIn('\n\n\n',result)
    def test_placeholder_only_is_rejected(self):
        with self.assertRaises(ValueError):clean('<!-- image -->\n\n<!-- image -->')

if __name__=='__main__':unittest.main()
