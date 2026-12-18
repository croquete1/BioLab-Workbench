"""Provas da conferência marginal autónoma e do percurso em lote."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import nvidia_telemetry as telemetry, report_audit, report_audit_view
from scripts import report_audit_contract as contract

ROOT = Path(__file__).resolve().parents[1]
ROW = b'0000:01:00.0,8192,1024,7168,45,37.125'


class TelemetryComparisonVerifyTests(unittest.TestCase):
    def test_roundtrip_all_status_pairs(self):
        observations = [telemetry.parse_telemetry(ROW),
                        telemetry.parse_telemetry(b'0000:02:00.0,N/A,0,0,N/A,0'),
                        telemetry.parse_telemetry(b''),
                        *(telemetry.result(state) for state in
                          ('unavailable', 'unsupported', 'invalid'))]
        for old in observations:
            for new in observations:
                result = telemetry.compare_reports(old, new)
                self.assertEqual(telemetry.decode_comparison(
                    telemetry.encode_comparison(result)), result)

    def test_reject_inconsistent_marginals_and_flags(self):
        old = telemetry.parse_telemetry(ROW)
        new = telemetry.parse_telemetry(b'0000:02:00.0,8192,1024,7168,46,N/A')
        good = telemetry.compare_reports(old, new)
        def rows(doc):
            return doc['metrics']['temperature_celsius']['distribution']
        def summary(doc):
            return doc['metrics']['temperature_celsius']['previous']
        for mutate in (
                lambda x: x.update(schema_version=True),
                lambda x: x.update(extra=None),
                lambda x: x.update(energy_consumption_verified=True),
                lambda x: x['previous'].update(received_records=True),
                lambda x: x['current'].update(status='observed'),
                lambda x: x['previous'].update(status='unavailable'),
                lambda x: x['previous'].update(status='partial'),
                lambda x: x['metrics'].pop('power_milliwatts'),
                lambda x: rows(x).reverse(),
                lambda x: rows(x).append(dict(rows(x)[-1])),
                lambda x: rows(x)[0].update(value=-274),
                lambda x: rows(x)[0].update(previous_records=True),
                lambda x: rows(x)[0].update(previous_records=2),
                lambda x: rows(x)[0].update(previous_records=None),
                lambda x: rows(x)[0].update(previous_records=0),
                lambda x: rows(x)[0].update(state='unknown'),
                lambda x: summary(x).update(known_records=True),
                lambda x: summary(x).update(unknown_records=1),
                lambda x: summary(x).update(minimum=46),
                lambda x: summary(x).update(maximum=None),
                lambda x: x['metrics']['vram_total_bytes']['distribution'][0].update(value=1),
                lambda x: x['metrics']['power_milliwatts']['distribution'][0].update(value=-1)):
            with self.subTest(mutation=mutate):
                bad = copy.deepcopy(good)
                mutate(bad)
                with self.assertRaises(ValueError):
                    telemetry.validate_comparison(bad)
                with self.assertRaises(ValueError):
                    telemetry.encode_comparison(bad)
        for raw in (b'null', b'{"a":1,"a":2}', b'{"x":NaN}', b'\xff',
                    b' ' * (telemetry.MAX_COMPARISON + 1)):
            with self.assertRaises(ValueError):
                telemetry.decode_comparison(raw)

    def test_cli_and_audit_version_and_no_probe(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            observed = telemetry.parse_telemetry(ROW)
            comparison = telemetry.compare_reports(observed, telemetry.result('unavailable'))
            before, compared, wrong, missing = (root / name for name in
                ('private-observation', 'private-comparison', 'private-wrong', 'private-missing'))
            before.write_bytes(telemetry.encode_report(observed))
            compared.write_bytes(telemetry.encode_comparison(comparison))
            bad = copy.deepcopy(comparison)
            bad['metrics']['power_milliwatts']['previous']['minimum'] = 0
            wrong.write_text(json.dumps(bad), encoding='utf-8')
            command = [sys.executable, '-m', 'scripts.nvidia_telemetry', 'verify-comparison']
            for path, code in ((compared, 0), (before, 2), (wrong, 2), (missing, 1)):
                process = subprocess.run(command + [str(path)], cwd=ROOT, capture_output=True,
                                         timeout=30)
                self.assertEqual(process.returncode, code, process.stderr)
                self.assertNotIn(b'private-', process.stdout + process.stderr)
            items = [('nvidia-telemetry', before), ('nvidia-telemetry-comparison', compared),
                     ('nvidia-telemetry-comparison', wrong), ('nvidia-telemetry', missing)]
            with patch.object(telemetry, 'capture') as probe:
                report = report_audit.audit(items)
                probe.assert_not_called()
            self.assertEqual(report['schema_version'], 3)
            self.assertEqual(report['counts'], {'coherent': 2, 'invalid': 1, 'unreadable': 1})
            self.assertEqual(report_audit.result_code(report), 2)
            self.assertEqual(contract.decode_report(contract.encode_report(report)), report)
            for version in (1, 2):
                with self.assertRaises(ValueError):
                    contract.validate_report(dict(report, schema_version=version))
            for kind, version in (('inventory-summary', 1), ('references', 2)):
                legacy = report_audit.audit([(kind, missing)])
                self.assertEqual(legacy['schema_version'], version)
                with self.assertRaises(ValueError):
                    contract.validate_report(dict(legacy, schema_version=3))
            self.assertEqual(report_audit.audit([items[-1]])['schema_version'], 3)
            cli = [sys.executable, '-m', 'scripts.report_audit']
            cli += [arg for kind, path in items for arg in ('--item', kind, str(path))]
            for fmt in ('json', 'text', 'html'):
                process = subprocess.run(cli + ['--format', fmt], cwd=ROOT,
                                         capture_output=True, timeout=30)
                self.assertEqual(process.returncode, 2, process.stderr)
                self.assertNotIn(b'private-', process.stdout)
                self.assertNotIn(b'37125', process.stdout)
                if fmt == 'json':
                    self.assertEqual(json.loads(process.stdout), report)
                elif fmt == 'html':
                    self.assertEqual(process.stdout,
                                     report_audit_view.render_html(report, fresh=True).encode())
            saved = root / 'diagnostic.json'
            saved.write_bytes(contract.encode_report(report))
            for _, path in items:
                path.unlink(missing_ok=True)
            result = subprocess.run([sys.executable, '-m', 'scripts.report_audit_view',
                                     str(saved)], cwd=ROOT, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, report_audit_view.render_html(report).encode())
            self.assertIn(b'contrato v3', result.stdout)
