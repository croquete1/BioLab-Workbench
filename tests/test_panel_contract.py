"""Regressões de coerência para metadados fictícios, sem execução científica."""
import unittest

from scripts import demo_panel
from scripts.panel_contract import validate_comparison, validate_references


class PanelContractTests(unittest.TestCase):
    def test_existing_fixtures_and_reference_order(self):
        references = demo_panel.fixture_references()
        references['references'].reverse()
        validate_references(references)
        validate_comparison(demo_panel.fixture_comparison())

    def test_headers_are_strict(self):
        for factory, validate in [
            (demo_panel.fixture_references, validate_references),
            (demo_panel.fixture_comparison, validate_comparison),
        ]:
            for field, value in [
                ('schema_version', True), ('schema_version', 2),
                ('format_valid', 1), ('content_verified', True),
                ('review_verified', None), ('unexpected', 1),
            ]:
                with self.subTest(factory=factory.__name__, field=field, value=value):
                    report = factory()
                    report[field] = value
                    with self.assertRaises(ValueError):
                        validate(report)

    def test_reference_fields_identity_digest_and_counts(self):
        for field, value in [
            ('identifier', ''), ('identifier', '-a'), ('identifier', 'a-'),
            ('identifier', 'a' * 65), ('identifier', 'A'), ('identifier', 'fixture-2'),
            ('sha256', '0' * 64), ('sha256', 'A' * 64), ('sha256', None),
        ]:
            with self.subTest(field=field, value=value):
                report = demo_panel.fixture_references()
                report['references'][0][field] = value
                with self.assertRaises(ValueError):
                    validate_references(report)
        for value in (True, 1, 257, -1):
            report = demo_panel.fixture_references()
            report['reference_count'] = value
            with self.assertRaises(ValueError):
                validate_references(report)
        for entries in ([], None, [{}], [None]):
            report = demo_panel.fixture_references()
            report['references'] = entries
            with self.assertRaises(ValueError):
                validate_references(report)

    def test_reference_limit(self):
        report = demo_panel.fixture_references()
        report['references'] = [
            {'identifier': f'fixture-{i}', 'sha256': 'a' * 64} for i in range(256)
        ]
        report['reference_count'] = 256
        validate_references(report)
        report['references'].append({'identifier': 'extra', 'sha256': 'a' * 64})
        report['reference_count'] = 257
        with self.assertRaises(ValueError):
            validate_references(report)

    def test_comparison_state_digest_and_order(self):
        for index, field, value in [
            (0, 'state', 'removed'), (0, 'current_sha256', None),
            (0, 'previous_sha256', 'a' * 64),
            (1, 'current_sha256', 'a' * 64),
            (1, 'current_sha256', '0' * 64),
            (2, 'previous_sha256', None),
            (3, 'current_sha256', 'b' * 64),
            (3, 'identifier', 'fixture-removed'),
        ]:
            with self.subTest(index=index, field=field):
                report = demo_panel.fixture_comparison()
                report['entries'][index][field] = value
                with self.assertRaises(ValueError):
                    validate_comparison(report)
        report = demo_panel.fixture_comparison()
        report['entries'].reverse()
        with self.assertRaises(ValueError):
            validate_comparison(report)

    def test_comparison_count_types_and_per_side_limits(self):
        for value in (True, -1, 0, 257):
            report = demo_panel.fixture_comparison()
            report['added'] = value
            with self.assertRaises(ValueError):
                validate_comparison(report)
        report = demo_panel.fixture_comparison()
        report.update(added=256, removed=256, changed=0, unchanged=0)
        report['entries'] = [
            {'identifier': f'added-{i:03}', 'state': 'added',
             'previous_sha256': None, 'current_sha256': 'a' * 64}
            for i in range(256)
        ] + [
            {'identifier': f'removed-{i:03}', 'state': 'removed',
             'previous_sha256': 'b' * 64, 'current_sha256': None}
            for i in range(256)
        ]
        validate_comparison(report)
        # 512 entradas não garantem que cada lado esteja dentro do limite.
        report['entries'][0].update(state='changed', previous_sha256='b' * 64)
        report.update(added=255, changed=1)
        with self.assertRaises(ValueError):
            validate_comparison(report)
        report = demo_panel.fixture_comparison()
        report['entries'] = [report['entries'][0]]
        report.update(added=1, removed=0, changed=0, unchanged=0)
        with self.assertRaises(ValueError):
            validate_comparison(report)


if __name__ == '__main__':
    unittest.main()
