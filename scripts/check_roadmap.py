"""Validate the documented phase/criterion structure without dependencies."""
from pathlib import Path
import re


def validate(text):
    phases = re.findall(r'^## (F\d{2}) — ', text, re.M)
    criteria = re.findall(r'^- \[([ x])\] (F\d{2}\.\d+) ', text, re.M)
    expected_phases = [f'F{i:02}' for i in range(13)]
    expected_ids = [f'{phase}.{i}' for phase in expected_phases for i in range(1, 4)]
    if phases != expected_phases or [item[1] for item in criteria] != expected_ids:
        raise ValueError('Fases ou critérios em falta, duplicados ou fora de ordem.')
    return sum(state == 'x' for state, _ in criteria), len(criteria)


if __name__ == '__main__':
    roadmap = Path(__file__).resolve().parents[1] / 'docs' / 'ROADMAP.md'
    closed, total = validate(roadmap.read_text(encoding='utf-8'))
    print(f'Estrutura válida: {closed}/{total} critérios assinalados.')
