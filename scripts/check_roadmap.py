"""Validate roadmap structure and closure evidence syntax without dependencies."""
from pathlib import Path
import re

PHASE = re.compile(r'^## (F\d{2}) — .+$')
CRITERION = re.compile(r'^- \[([ x])\] (F\d{2}\.\d+) (.+)$')
EVIDENCE = re.compile(r'\bEvidência: https://github\.com/croquete1/BioLab-Workbench/commit/[0-9a-f]{40}(?:\s|$)')


def validate(text):
    expected_phases = [f'F{i:02}' for i in range(13)]
    phases, criteria = [], []
    phase = None
    for line in text.splitlines():
        if line.startswith('## '):
            match = PHASE.fullmatch(line)
            phase = match[1] if match else None
            if phase:
                phases.append(phase)
        match = CRITERION.fullmatch(line)
        if not match:
            if re.match(r'^- \[.*?\]\s+F\d', line):
                raise ValueError('Critério mal formatado.')
            continue
        state, identifier, description = match.groups()
        if identifier.split('.')[0] != phase:
            raise ValueError('Critério fora da sua fase.')
        if state == 'x' and not EVIDENCE.search(description):
            raise ValueError('Critério fechado sem referência de evidência.')
        criteria.append((state, identifier))
    expected_ids = [f'{phase}.{i}' for phase in expected_phases for i in range(1, 4)]
    if phases != expected_phases or [item[1] for item in criteria] != expected_ids:
        raise ValueError('Fases ou critérios em falta, duplicados ou fora de ordem.')
    return sum(state == 'x' for state, _ in criteria), len(criteria)


if __name__ == '__main__':
    roadmap = Path(__file__).resolve().parents[1] / 'docs' / 'ROADMAP.md'
    closed, total = validate(roadmap.read_text(encoding='utf-8'))
    print(f'Estrutura válida: {closed}/{total} critérios assinalados. Evidência: apenas formato, não verificação remota.')
