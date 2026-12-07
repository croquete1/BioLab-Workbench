import unittest
from pathlib import Path
from scripts.check_roadmap import validate


def fixture():
    return '\n'.join(
        f'## F{phase:02} — Fase\n' + '\n'.join(
            f'- [ ] F{phase:02}.{i} Critério' for i in range(1, 4)
        ) for phase in range(13)
    )


class RoadmapTests(unittest.TestCase):
    def setUp(self):
        self.text = fixture()

    def test_repository_structure(self):
        text = (Path(__file__).resolve().parents[1] / 'docs/ROADMAP.md').read_text(encoding='utf-8')
        closed, total = validate(text)
        self.assertEqual(total, 39)
        self.assertIn(closed, range(total + 1))

    def test_initial_structure(self):
        self.assertEqual(validate(self.text), (0, 39))

    def test_duplicate_rejected(self):
        with self.assertRaises(ValueError):
            validate(self.text.replace('F00.2 Critério', 'F00.1 Critério'))

    def test_missing_rejected(self):
        with self.assertRaises(ValueError):
            validate(self.text.replace('- [ ] F00.3 ', '- F00.3 '))

    def test_wrong_phase_rejected(self):
        with self.assertRaises(ValueError):
            validate(self.text.replace('- [ ] F00.3 Critério\n## F01 — Fase', '## F01 — Fase\n- [ ] F00.3 Critério'))

    def test_closed_without_evidence_rejected(self):
        with self.assertRaises(ValueError):
            validate(self.text.replace('[ ] F00.1', '[x] F00.1'))

    def test_progress_with_synthetic_evidence(self):
        # Fake SHA tests syntax only, never actual evidence.
        evidence = 'Evidência: https://github.com/croquete1/BioLab-Workbench/commit/' + 'a' * 40
        text = self.text.replace('[ ] F00.1 Critério', '[x] F00.1 Critério ' + evidence)
        self.assertEqual(validate(text), (1, 39))

    def test_invalid_checkbox_rejected(self):
        with self.assertRaises(ValueError):
            validate(self.text + '\n- [X] F00.1 Critério')


if __name__ == '__main__':
    unittest.main()
