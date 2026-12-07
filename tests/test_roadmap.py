import unittest
from pathlib import Path
from scripts.check_roadmap import validate


class RoadmapTests(unittest.TestCase):
    def setUp(self):
        self.text = (Path(__file__).resolve().parents[1] / 'docs/ROADMAP.md').read_text(encoding='utf-8')

    def test_initial_structure(self):
        self.assertEqual(validate(self.text), (0, 39))

    def test_duplicate_rejected(self):
        with self.assertRaises(ValueError):
            validate(self.text.replace('F00.2 Roadmap', 'F00.1 Roadmap'))

    def test_missing_rejected(self):
        with self.assertRaises(ValueError):
            validate(self.text.replace('- [ ] F00.3 ', '- F00.3 '))


if __name__ == '__main__':
    unittest.main()
