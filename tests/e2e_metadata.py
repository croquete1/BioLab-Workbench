"""Prova integral A2: processos reais, apenas metadados sintéticos próprios."""
import json
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

from scripts import demo_panel, hardware_summary
from tests.metadata_build import build_producers

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / 'tests' / 'fixtures'


def run(command, payload):
    return subprocess.run(command, input=payload, capture_output=True,
                          cwd=ROOT, timeout=15)


class MetadataEndToEndTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.producers = build_producers()
        cls.core = cls.producers['biolab-core']

    def setUp(self):
        self.assertTrue(self.core.is_file(), 'produtor compilado indisponível')
        self.pair = (FIXTURES / 'panel-comparison-v1.tsv').read_bytes().replace(b'\r\n', b'\n')
        _, self.current = self.pair.split(b'\n---\n', 1)

    def producer(self, command, payload):
        result = run([str(self.core), command, '1'], payload)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b'')
        return json.loads(result.stdout)

    def envelope(self):
        return {
            'schema_version': 1,
            'references': self.producer('describe-manifest', self.current),
            'comparison': self.producer('describe-comparison', self.pair),
            'inventory': demo_panel.fixture_inventory(),
        }

    def consume(self, data):
        return run([sys.executable, '-m', 'scripts.metadata_report'],
                   json.dumps(data).encode('utf-8'))

    def test_own_source_package_builds_offline_and_matches_checkout(self):
        from scripts import release_source, release_verify

        # Só código próprio do HEAD em teste, nunca um pacote indicado pelo
        # utilizador. A coerência do verificador não autentica código alheio.
        commit = release_source.resolve_commit('HEAD', ROOT)
        artifacts = release_source.build_release(commit, ROOT)
        archive_name = next(name for name in artifacts if name.endswith('-fonte.zip'))
        stem = archive_name.removesuffix('-fonte.zip')
        with tempfile.TemporaryDirectory(prefix='bl-src-') as directory:
            root = Path(directory)
            package = root / 'package'
            release_source.write_release(artifacts, package)
            self.assertEqual(release_verify.verify_directory(package, commit), commit)
            extracted = root / 'source'
            extracted.mkdir()
            # Extrair os bytes próprios acabados de produzir, não reler uma
            # entrada externa após verificação.
            with ZipFile(BytesIO(artifacts[archive_name])) as archive:
                archive.extractall(extracted)
            checkout = extracted / stem
            self.assertEqual((checkout / 'BIOLAB-COMMIT.txt').read_bytes(),
                             (commit + '\n').encode('ascii'))
            self.assertFalse((checkout / '.git').exists())
            self.assertFalse((checkout / 'target').exists())
            lockfile = checkout / 'Cargo.lock'
            lock_before = lockfile.read_bytes()
            target = root / 'build'
            environment = dict(os.environ, RUSTUP_AUTO_INSTALL='0',
                               CARGO_NET_OFFLINE='true')
            # Cache de dependências/toolchain preparada pelo job Rust.
            # Target separado: não reutilizar o binário do checkout.
            build = subprocess.run(
                ['cargo', '+1.100.1', 'build', '--locked', '--offline',
                 '--target-dir', str(target)],
                cwd=checkout, env=environment, capture_output=True, timeout=120)
            self.assertEqual(build.returncode, 0, build.stderr)
            binary = target / 'debug' / self.core.name
            self.assertTrue(binary.is_file())
            self.assertEqual(lockfile.read_bytes(), lock_before)
            pair = (checkout / 'tests' / 'fixtures' / 'panel-comparison-v1.tsv').read_bytes()
            self.assertEqual(pair, self.pair)
            _, current = pair.split(b'\n---\n', 1)
            products = {}
            for command, data, key in (
                    ('describe-manifest', current, 'references'),
                    ('describe-comparison', pair, 'comparison')):
                result = subprocess.run([str(binary), command, '1'], input=data,
                                        cwd=checkout, capture_output=True, timeout=15)
                reference = run([str(self.core), command, '1'], data)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(reference.returncode, 0, reference.stderr)
                self.assertEqual(result.stderr, b'')
                self.assertEqual(result.stdout, reference.stdout)
                products[key] = json.loads(result.stdout)
            envelope = {'schema_version': 1, **products,
                        'inventory': demo_panel.fixture_inventory()}
            payload = json.dumps(envelope).encode('utf-8')
            # Ignorar PYTHONPATH/PYTHONHOME e pacotes de utilizador, importar
            # os scripts da pasta extraída; sem bytecode no pacote.
            result = subprocess.run(
                [sys.executable, '-E', '-s', '-B', '-m', 'scripts.metadata_report'],
                cwd=checkout, input=payload, capture_output=True, timeout=30)
            reference = self.consume(envelope)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(reference.returncode, 0, reference.stderr)
            self.assertEqual(result.stderr, b'')
            self.assertEqual(result.stdout, reference.stdout)
            self.assertEqual(lockfile.read_bytes(), lock_before)
            self.assertFalse((checkout / '.git').exists())
            self.assertEqual({path.name: path.read_bytes() for path in package.iterdir()},
                             artifacts)
            print(f'RELEASE_SOURCE_BUILD sys={sys.platform} commit={commit} '
                  f'python={sys.version_info.major}.{sys.version_info.minor} '
                  'rust=1.100.1 offline=PASS metadata=PASS', flush=True)

    def test_real_producers_and_consumer_preserve_complete_contract(self):
        data = self.envelope()
        result = self.consume(data)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b'')
        expected = {
            'schema_version': 1,
            'references': json.loads((FIXTURES / 'a2-current-v1.json').read_text(encoding='utf-8')),
            'comparison': json.loads((FIXTURES / 'panel-comparison-v1.json').read_text(encoding='utf-8')),
            'inventory_summary': hardware_summary.summarize(data['inventory']),
            'content_verified': False,
            'review_verified': False,
            'compute_capabilities_verified': False,
        }
        self.assertEqual(json.loads(result.stdout), expected)
        self.assertEqual(result.stdout, self.consume(data).stdout)

    def test_real_exchange_summary_composes_with_a2_and_adapter(self):
        from scripts import package_verify

        packed = run([sys.executable, '-m', 'scripts.exchange_log_pack', '--demo'], b'')
        self.assertEqual(packed.returncode, 0, packed.stderr)
        summary = run([str(self.core), 'check-exchange-log', '1'], packed.stdout)
        self.assertEqual(summary.returncode, 0, summary.stderr)
        descriptor = (FIXTURES / 'adapter-descriptor-v1.tsv').read_bytes().replace(b'\r\n', b'\n')
        adapter = run([str(self.core), 'describe-adapter', '1'], descriptor)
        self.assertEqual(adapter.returncode, 0, adapter.stderr)
        envelope = json.dumps(self.envelope()).encode('utf-8')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            log_path, adapter_path = root / 'summary.json', root / 'adapter.json'
            log_path.write_bytes(summary.stdout)
            adapter_path.write_bytes(adapter.stdout)
            command = [sys.executable, '-m', 'scripts.metadata_report',
                       '--exchange-summary', str(log_path), '--adapter', str(adapter_path)]
            outputs = {}
            for fmt in ('json', 'html', 'zip'):
                result = run(command + ['--format', fmt], envelope)
                self.assertEqual(result.returncode, 0, result.stderr)
                outputs[fmt] = result.stdout
            report = json.loads(outputs['json'])
            self.assertEqual(report['exchange_summary'], json.loads(summary.stdout))
            self.assertEqual(report['adapter'], json.loads(adapter.stdout))
            self.assertIn(b'id="mensagens"', outputs['html'])
            self.assertNotIn(b'fixture\\x00', outputs['json'])
            package_verify.verify_package(outputs['zip'], 'metadata')
            with ZipFile(BytesIO(outputs['zip'])) as package:
                self.assertEqual(package.read('relatorio.json'), outputs['json'])
                self.assertEqual(package.read('relatorio.html'), outputs['html'])

    def test_custodian_demo_survives_observer_loss_without_claiming_a_missing_receipt(self):
        binary = self.producers['fixture_contract']
        with tempfile.TemporaryDirectory() as directory:
            env = dict(os.environ, TMPDIR=directory, TMP=directory, TEMP=directory)
            for arguments in (['--custody', 'extra'], ['--attempts', '--custody'], ['--custody']):
                result = subprocess.run(
                    [binary, *arguments], cwd=directory, env=env, stdin=subprocess.DEVNULL,
                    capture_output=True, timeout=30,
                )
                self.assertEqual(list(Path(directory).iterdir()), [])
                if len(arguments) != 1:
                    self.assertEqual((result.returncode, result.stdout), (1, b''))
                    continue
                self.assertEqual((result.returncode, result.stderr), (0, b''))
                lines = result.stdout.decode('utf-8').splitlines()
                self.assertEqual(lines[1:4], [
                    'Observador perdido na tentativa 3/1. Sem recibo nem segunda entrega.',
                    'Sem confirmação de saída, a fila e as áreas ficaram intactas.',
                    'Histórico confirmado. Duas áreas terminais libertadas e uma retoma.',
                ])
                self.assertEqual([line for line in lines if line[:1].isdigit()], [
                    '1 | 1 | 1 | succeeded | 9', '2 | 1 | 1001 | failed | —',
                    '3 | 2 | 2002 | succeeded | 9',
                ])
                self.assertNotIn(b'2001', result.stdout)
                self.assertNotIn(b'echo.bin', result.stdout)

    def test_delivery_reader_confronts_the_compiled_catalog_and_preserves_a_previous_report(self):
        from scripts import adapter_catalog
        from tests.test_echo_outcomes import delivery_data

        bounded = (FIXTURES / 'adapter-bounded-v1.tsv').read_bytes()
        table = self.producer('describe-adapter-catalog', bounded)
        descriptor = self.producer('describe-adapter', bounded)
        self.assertEqual(table['descriptors'], [descriptor])
        # Mensagens de teste sem declaração de execução nativa.
        data = delivery_data(descriptor, observed=False)
        payload = json.dumps(data).encode()
        inventory = FIXTURES / 'catalog-observation-2.json'
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            catalog, deliveries, output = (root / name for name in ('catalog', 'deliveries', 'report'))
            catalog.write_bytes(json.dumps(table).encode())
            deliveries.write_bytes(payload)
            command = [sys.executable, '-m', 'scripts.adapter_catalog', '--catalog', str(catalog),
                       '--inventory', str(inventory), '--inventory-kind', 'process',
                       '--format', 'json', '--deliveries']
            expected = adapter_catalog.compare_deliveries(
                table, data, json.loads(inventory.read_bytes()), inventory_kind='process')
            piped = run([*command, '-'], payload)
            self.assertEqual((piped.returncode, piped.stderr), (0, b''))
            self.assertEqual(json.loads(piped.stdout), expected)
            self.assertEqual(expected['details']['below_request'], ['memory_max_bytes'])
            self.assertEqual(expected['comparison']['process_limits']['memory_comparison']
                             ['ceiling_minus_required_bytes']['memory_max_bytes'], -(32 << 20))
            saved = [*command, str(deliveries), '--output', str(output)]
            self.assertEqual(run(saved, b'').returncode, 0)
            self.assertEqual(output.read_bytes(), piped.stdout)
            self.assertEqual(run(saved, b'').returncode, 1)
            self.assertEqual(output.read_bytes(), piped.stdout)
            self.assertEqual(deliveries.read_bytes(), payload)

    def test_delivery_reader_publishes_nothing_on_last_pair_error_or_oversized_input(self):
        from scripts.exchange_summary import MAX_DESCRIPTION_INPUT
        from tests.test_echo_outcomes import delivery_data

        bounded = (FIXTURES / 'adapter-bounded-v1.tsv').read_bytes()
        table = self.producer('describe-adapter-catalog', bounded)
        data = delivery_data(table['descriptors'][0], observed=False)
        payload = json.dumps(data).encode()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            catalog = root / 'catalog'
            catalog.write_bytes(json.dumps(table).encode())
            out = root / 'private'
            command = [sys.executable, '-m', 'scripts.adapter_catalog', '--catalog', str(catalog),
                       '--inventory', str(FIXTURES / 'catalog-observation-2.json'),
                       '--inventory-kind', 'process', '--deliveries', '-', '--output', str(out)]
            data['outcomes'][-1]['supervisor_exit'] = 0
            for invalid in (json.dumps(data).encode(), payload.ljust(MAX_DESCRIPTION_INPUT + 1),
                            payload[:-1], payload + b'{}', b'{"count":2,' + payload[1:]):
                failed = run(command, invalid)
                self.assertEqual((failed.returncode, failed.stdout), (2, b''))
                self.assertNotIn(str(root).encode(), failed.stderr)
                self.assertEqual(list(root.iterdir()), [catalog])
            other = [*command]
            other[other.index(str(catalog))] = str(FIXTURES / 'adapter-catalog-v1.json')
            self.assertEqual(run(other, payload).returncode, 2)
            self.assertEqual(list(root.iterdir()), [catalog])

    def test_recorded_simulation_shows_only_complete_pairs_and_survives_resource_comparison(self):
        from scripts import exchange_summary

        binary = self.producers['fixture_contract']
        normal = run([str(binary)], b'')
        self.assertEqual((normal.returncode, normal.stderr), (0, b''))
        self.assertIn(b'3 | 1 | 2001 | interrupted', normal.stdout)
        self.assertIn(b'3 | 2 | 2002 | succeeded | 9', normal.stdout)
        self.assertNotEqual(run([str(binary), '--attempts', 'extra'], b'').returncode, 0)
        data = run([str(binary), '--attempts'], b'')
        self.assertEqual((data.returncode, data.stderr), (0, b''))
        report = json.loads(data.stdout)
        exchange_summary.validate_attempts(report)
        self.assertEqual(report['source'], 'local_simulation')
        self.assertEqual([a['request_id'] for a in report['attempts']], [1, 1001, 2002])
        self.assertFalse(any(a['area_registered'] for a in report['attempts']))
        self.assertNotIn(b'2001', data.stdout)
        self.assertNotIn(b'echo.bin', data.stdout)
        self.assertEqual(data.stdout, run([str(binary), '--attempts'], b'').stdout)
        with tempfile.TemporaryDirectory() as directory:
            projection = Path(directory) / 'attempts.json'
            projection.write_bytes(data.stdout)
            command = [sys.executable, '-m', 'scripts.adapter_catalog', '--attempts', str(projection),
                       '--catalog', str(FIXTURES / 'adapter-catalog-v1.json'),
                       '--inventory-kind', 'process']
            for name in ('catalog-observation-1.json', 'catalog-observation-2.json'):
                result = run([*command, '--inventory', str(FIXTURES / name)], b'')
                self.assertEqual((result.returncode, result.stderr), (0, b''))
                text = result.stdout.decode()
                self.assertIn('Simulação local com estados de saída fictícios.', text)
                self.assertIn('3 | 2 | 2002 | concluída | não', text)
                piped = [*command, '--inventory', str(FIXTURES / name)]
                piped[piped.index(str(projection))] = '-'
                stream = run(piped, data.stdout)
                self.assertEqual((stream.returncode, stream.stdout, stream.stderr),
                                 (0, result.stdout, b''))
            for invalid in (b'', data.stdout[:-2], data.stdout + b' ' * exchange_summary.MAX_DESCRIPTION_INPUT):
                rejected = run(piped, invalid)
                self.assertEqual((rejected.returncode, rejected.stdout), (2, b''))

    def test_tracked_attempts_bind_a_batch_to_the_catalog_without_exporting_keys(self):
        from scripts import exchange_log_pack
        from tests.test_process_limits_summary import sample

        descriptor = (FIXTURES / 'exchange-demo-v1.tsv').read_bytes()
        frames = []
        for request_id, status in [(2001, b'ok'), (1001, b'rejected'), (2, b'ok')]:
            prefix = (f'contract\t1\nrequest_id\t{request_id}\nadapter_id\tfixture-adapter\n'
                      'adapter_version\t1.2.3\noperation\tfixture-echo\n').encode('ascii')
            request = prefix + b'payload_bytes\t7\n---\nprivate'
            response = prefix + b'status\t' + status + b'\n'
            response += (b'payload_bytes\t7\n---\nprivate' if status == b'ok'
                         else b'payload_bytes\t0\n---\n')
            frames.append((request, response))
        payload = exchange_log_pack.pack(descriptor, frames)
        platform = 'windows' if os.name == 'nt' else 'unix'
        snapshot = (f'biolab-tracked-queue\t1\t{platform}\t7\t8\t1\nbiolab-queue\t1\n'
                    '1\tprivate-a\tfixture-adapter\tsucceeded\t2\n'
                    '2\tprivate-b\tfixture-adapter\tfailed\t1\n'
                    '3\tprivate-c\tfixture-adapter\tfailed\t1\n---\n'
                    '2\t1\tattempt-1-2-3\t7\t9\t7\t10\t12\n').encode()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'private.tsv'
            path.write_bytes(snapshot)
            audit = run([str(self.core), 'check-fixture-log', '1', str(path)], payload)
            self.assertEqual((audit.returncode, audit.stderr), (0, b''))
            self.assertNotIn(b'private', audit.stdout)
            self.assertNotIn(b'attempt-1-2-3', audit.stdout)
            self.assertEqual(json.loads(audit.stdout)['source'], 'saved_log')
            self.assertEqual(list(root.iterdir()), [path])
            self.assertEqual(path.read_bytes(), snapshot)
            self.assertEqual(json.loads(audit.stdout)['exchange'],
                             self.producer('describe-exchange-log', payload))
            catalog, inventory, attempts, out = (root / n for n in ('catalog', 'inv', 'attempts', 'out'))
            catalog.write_bytes(json.dumps(self.producer('describe-adapter-catalog', descriptor)).encode())
            inventory.write_bytes(json.dumps(sample('Linux')).encode())
            attempts.write_bytes(audit.stdout)
            command = [sys.executable, '-m', 'scripts.adapter_catalog', '--catalog', str(catalog),
                       '--inventory', str(inventory), '--inventory-kind', 'process',
                       '--attempts', str(attempts)]
            text = run(command, b'')
            self.assertEqual((text.returncode, text.stderr), (0, b''))
            self.assertIn('3 | 1 | 2001 | falhou apesar do eco | não', text.stdout.decode())
            self.assertIn('2 | 1 | 1001 | falhou | sim', text.stdout.decode())
            self.assertNotIn(b'private', text.stdout)
            saved = run([*command, '--format', 'json'], b'')
            self.assertEqual((saved.returncode, saved.stderr), (0, b''))
            self.assertEqual(json.loads(saved.stdout)['attempts'], json.loads(audit.stdout)['attempts'])
            self.assertIs(json.loads(saved.stdout)['native_exit_verified'], False)
            for conflict in (['--exchange', str(attempts)], []):
                if not conflict:
                    tampered = json.loads(audit.stdout)
                    tampered['attempts'][-1]['attempt'] = 1
                    attempts.write_bytes(json.dumps(tampered).encode())
                rejected = run([*command, *conflict, '--output', str(out)], b'')
                self.assertEqual((rejected.returncode, rejected.stdout), (2, b''))
                self.assertFalse(out.exists())
            path.write_bytes(snapshot.replace(b'succeeded\t2', b'succeeded\t3'))
            stale = run([str(self.core), 'check-fixture-log', '1', str(path)], payload)
            self.assertEqual((stale.returncode, stale.stdout), (3, b''))
            self.assertNotIn(b'private', stale.stderr)

    def test_pipe_needs_complete_exchange_before_resource_publication(self):
        from scripts import exchange_log_pack

        batch = self.producer('describe-exchange-log', exchange_log_pack.demo_log())
        payload = json.dumps(batch).encode()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'catalog.json'
            path.write_text(json.dumps(self.producer('describe-adapter-catalog',
                                                      (FIXTURES / 'exchange-demo-v1.tsv').read_bytes())),
                            encoding='utf-8')
            output = root / 'comparison.json'
            args = [sys.executable, '-m', 'scripts.adapter_catalog', '--catalog', str(path),
                    '--exchange', '-', '--format', 'json', '--output', str(output),
                    '--inventory', str(FIXTURES / 'catalog-observation-1.json'),
                    '--inventory-kind', 'process']
            if sys.platform == 'linux':
                reader, writer = os.pipe()
                try:
                    os.set_blocking(reader, False)
                    os.set_blocking(writer, False)
                    self.assertEqual(os.write(writer, payload), len(payload))
                    # O escritor está aberto. Um prefixo JSON válido ainda pode crescer.
                    early = subprocess.run(args, stdin=reader, capture_output=True,
                                           cwd=ROOT, timeout=15)
                    self.assertEqual((early.returncode, early.stdout), (1, b''))
                    self.assertFalse(output.exists())
                finally:
                    os.close(reader)
                    os.close(writer)
            for data in (payload[:-1], payload + b'{}'):
                rejected = run(args, data)
                self.assertEqual((rejected.returncode, rejected.stdout), (2, b''))
                self.assertFalse(output.exists())
            success = run(args, payload)
            self.assertEqual((success.returncode, success.stdout, success.stderr), (0, b'', b''))
            saved = output.read_bytes()
            report = json.loads(saved)
            self.assertEqual(report['exchange'], batch)
            self.assertFalse(report['transport_verified'] or report['execution_authorized'])
            self.assertIn('process_limits', report['comparison'])
            self.assertEqual(run(args, payload).returncode, 1)
            self.assertEqual(output.read_bytes(), saved)
            self.assertEqual(set(root.iterdir()), {path, output})

    def test_real_exchange_contract_matches_catalog_and_process_inventory(self):
        from scripts import adapter_resources, exchange_log_pack
        from tests.test_process_limits_summary import sample

        payload = exchange_log_pack.demo_log()
        details = self.producer('describe-exchange-log', payload)
        expected = (FIXTURES / 'exchange-demo-v1.tsv').read_bytes()
        self.assertEqual(details['descriptor'], self.producer('describe-adapter', expected))
        self.assertEqual(details['summary'], self.producer('check-exchange-log', payload))
        self.assertEqual([item['request_id'] for item in details['pairs']], [1, 2, 3])
        self.assertEqual([item['status'] for item in details['pairs']], ['ok', 'ok', 'rejected'])
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            catalog, inventory, exchange = (root / name for name in ('catalog', 'inventory', 'exchange'))
            catalog.write_bytes(json.dumps(self.producer('describe-adapter-catalog', expected)).encode())
            exchange.write_bytes(json.dumps(details).encode())
            command = [sys.executable, '-m', 'scripts.adapter_catalog', '--catalog', str(catalog),
                       '--inventory', str(inventory), '--inventory-kind', 'process',
                       '--exchange', str(exchange)]
            for system in ('Windows', 'Linux'):
                data = sample(system)
                inventory.write_bytes(json.dumps(data).encode())
                result = run([*command, '--format', 'json'], b'')
                self.assertEqual((result.returncode, result.stderr), (0, b''))
                report = json.loads(result.stdout)
                self.assertEqual(report['exchange'], details)
                self.assertEqual(report['comparison'], adapter_resources.build(
                    details['descriptor'], data, inventory_kind='process'))
                self.assertIs(report['execution_authorized'], False)
                text = run(command, b'')
                self.assertEqual((text.returncode, text.stderr), (0, b''))
                self.assertIn(b'3 | fixture-echo | rejected | 7 | 0', text.stdout)
                self.assertNotIn(b'private-hostname', text.stdout)

            out = root / 'published'
            publish = [*command, '--output', str(out)]
            self.assertEqual(run(publish, b'').returncode, 0)
            self.assertEqual(out.read_bytes(), text.stdout)
            self.assertEqual(run(publish, b'').returncode, 1)
            self.assertEqual(out.read_bytes(), text.stdout)

    def test_real_exchange_contract_rejects_mixed_inputs_before_publication(self):
        from scripts import exchange_log_pack, exchange_summary

        description = self.producer('describe-exchange-log', exchange_log_pack.demo_log())
        expected = (FIXTURES / 'exchange-demo-v1.tsv').read_bytes()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inventory, catalog, exchange, out = (root / name for name in ('host', 'catalog', 'pairs', 'out'))
            inventory.write_bytes(json.dumps(demo_panel.fixture_inventory()).encode())
            command = [sys.executable, '-m', 'scripts.adapter_catalog', '--catalog', str(catalog),
                       '--exchange', str(exchange), '--inventory', str(inventory), '--output', str(out)]
            raw = json.dumps(description).encode()
            # A entrada CUDA partilha o nome, versão e digest da demonstração CPU.
            wrong = (FIXTURES / 'adapter-catalog-v1.tsv').read_bytes()
            for descriptor, data in [
                (wrong, raw), (expected, b'null'), (expected, json.dumps(description['summary']).encode()),
                (expected, raw.replace(b'"request_id": 3', b'"request_id": 1')),
                (expected, raw.replace(b'"schema_version": 1', b'"schema_version": 1, "schema_version": 1')),
                (expected, raw.replace(b'"rejected"', b'"private-status"')),
                (expected, raw.ljust(exchange_summary.MAX_DESCRIPTION_INPUT + 1)),
            ]:
                catalog.write_bytes(json.dumps(self.producer('describe-adapter-catalog', descriptor)).encode())
                exchange.write_bytes(data)
                result = run(command, b'')
                self.assertEqual((result.returncode, result.stdout), (2, b''))
                self.assertNotIn(b'private-status', result.stderr)
                self.assertFalse(out.exists())
            exchange.unlink()
            self.assertEqual(run(command, b'').returncode, 1)
            self.assertFalse(out.exists())

    def test_real_exchange_log_producer_and_validator(self):
        from scripts import exchange_log_pack as ep

        command = [sys.executable, '-m', 'scripts.exchange_log_pack']
        demo = run(command + ['--demo'], b'')
        self.assertEqual(demo.returncode, 0, demo.stderr)
        self.assertEqual(demo.stdout, ep.demo_log())
        expected = {'schema_version': 1, 'format_valid': True, 'pair_count': 3,
                    'ok': 2, 'rejected': 1,
                    'request_payload_bytes': len(b'fixture\x00\xff\n---\n') + len(b'fixture'),
                    'response_payload_bytes': len(b'fixture\x00\xff\n---\n'),
                    'transport_verified': False, 'artifact_verified': False,
                    'execution_authorized': False, 'review_verified': False}
        self.assertEqual(self.producer('check-exchange-log', demo.stdout), expected)
        descriptor = (FIXTURES / 'adapter-descriptor-v1.tsv').read_bytes()

        def frames(i, payload):
            prefix = (f'contract\t1\nrequest_id\t{i}\nadapter_id\tfixture-adapter\n'
                      'adapter_version\t1.2.3\noperation\tfixture-echo\n').encode('ascii')
            end = f'payload_bytes\t{len(payload)}\n---\n'.encode('ascii') + payload
            return prefix + end, prefix + b'status\tok\n' + end

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'descritor.tsv'
            path.write_bytes(descriptor)
            args = command + ['--descriptor', str(path)]
            payload = b'\x00\xff' * 32768
            pairs = []
            for i in range(1, ep.MAX_PAIRS + 1):
                q, r = root / f'q{i}.bin', root / f'r{i}.bin'
                left, right = frames(i, payload)
                q.write_bytes(left)
                r.write_bytes(right)
                pairs.append((q, r))
                args += ['--pair', str(q), str(r)]
            packed = run(args, b'ignored')
            self.assertEqual(packed.returncode, 0, packed.stderr)
            self.assertEqual(packed.stderr, b'')
            maximum = self.producer('check-exchange-log', packed.stdout)
            self.assertEqual(maximum, dict(expected, pair_count=32, ok=32, rejected=0,
                                          request_payload_bytes=32 * len(payload),
                                          response_payload_bytes=32 * len(payload)))
            # O produtor enquadra bytes; só Rust pode recusar uma resposta trocada.
            pairs[-1][1].write_bytes(pairs[0][1].read_bytes())
            packed = run(args, b'')
            self.assertEqual(packed.returncode, 0, packed.stderr)
            rejected = run([str(self.core), 'check-exchange-log', '1'], packed.stdout)
            self.assertEqual(rejected.returncode, 2, rejected.stderr)
            self.assertEqual(rejected.stdout, b'')
            # Uma falha tardia do produtor também não publica bytes.
            pairs[-1][1].unlink()
            failed = run(args, b'')
            self.assertEqual(failed.returncode, 1, failed.stderr)
            self.assertEqual(failed.stdout, b'')

    def test_real_adapter_descriptor_feeds_report_without_verdict(self):
        descriptor = (FIXTURES / 'adapter-descriptor-v1.tsv').read_bytes().replace(b'\r\n', b'\n')
        result = run([str(self.core), 'describe-adapter', '1'], descriptor)
        self.assertEqual(result.returncode, 0, result.stderr)
        expected = (FIXTURES / 'adapter-describe-v1.json').read_bytes().replace(b'\r\n', b'\n')
        # O produtor escreve LF no stdout; normalizar apenas a fixture do checkout.
        self.assertEqual(result.stdout.replace(b'\r\n', b'\n'), expected)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'adaptador.json'
            path.write_bytes(result.stdout)
            report = run([sys.executable, '-m', 'scripts.metadata_report', '--adapter', str(path)],
                         json.dumps(self.envelope()).encode('utf-8'))
            self.assertEqual(report.returncode, 0, report.stderr)
            self.assertEqual(json.loads(report.stdout)['adapter'], json.loads(result.stdout))
            # Uma falha do produtor não deixa ficheiro utilizável nem relatório.
            failed = run([str(self.core), 'describe-adapter', '1'],
                         descriptor.replace(b'network\tnone', b'network\thost'))
            self.assertEqual(failed.returncode, 2)
            self.assertEqual(failed.stdout, b'')
            path.write_bytes(failed.stdout)
            report = run([sys.executable, '-m', 'scripts.metadata_report', '--adapter', str(path)],
                         json.dumps(self.envelope()).encode('utf-8'))
            self.assertEqual(report.returncode, 2)
            self.assertEqual(report.stdout, b'')

    def test_catalog_process_limits_and_saved_graphics(self):
        from tests.test_nvidia_summary import observation
        from tests.test_process_limits_summary import sample
        from tests.test_telemetry_resources import fixture

        catalog = self.producer('describe-adapter-catalog', (FIXTURES / 'adapter-catalog-v1.tsv').read_bytes())
        self.assertEqual(catalog, json.loads((FIXTURES / 'adapter-catalog-v1.json').read_bytes()))
        with tempfile.TemporaryDirectory() as directory:
            def save(name, value):
                path = Path(directory) / (name + '.json')
                path.write_bytes(json.dumps(value).encode())
                return str(path)

            source = save('input', sample('Windows'))
            summary = run([sys.executable, '-m', 'scripts.hardware_summary', '--process-limits',
                           '--format', 'json'], Path(source).read_bytes())
            self.assertEqual((summary.returncode, summary.stderr), (0, b''))
            reduced = save('summary', json.loads(summary.stdout))
            graphics = ['--nvidia', save('nvidia', observation()), '--telemetry', save('telemetry', fixture())]
            command = [sys.executable, '-m', 'scripts.adapter_catalog', '--catalog', save('catalog', catalog),
                       '--format', 'json', *graphics]
            raw = run([*command, '--inventory-kind', 'process', '--inventory', source], b'')
            compact = run([*command, '--inventory-kind', 'process-summary', '--inventory', reduced], b'')
            for result in (raw, compact):
                self.assertEqual((result.returncode, result.stderr), (0, b''))
            self.assertEqual(raw.stdout, compact.stdout)
            self.assertNotIn(b'private-hostname', raw.stdout)
            matrix = json.loads(raw.stdout)
            self.assertEqual(matrix['descriptor_count'], len(catalog['descriptors']))
            for entry, item in zip(matrix['entries'], catalog['descriptors'], strict=True):
                row = run([sys.executable, '-m', 'scripts.adapter_resources', '--adapter', save('item', item),
                           '--inventory-kind', 'process-summary', '--inventory', reduced,
                           '--format', 'json', *graphics], b'')
                self.assertEqual((row.returncode, row.stderr), (0, b''))
                self.assertEqual(entry['comparison'], json.loads(row.stdout))
                self.assertEqual(entry['comparison']['telemetry_vram']['distribution'][0]['free_bytes'], 0)
                self.assertEqual(entry['comparison']['nvidia_vram']['unknown_vram_records'], 1)
            output = Path(directory) / 'failed.json'
            for bad in (source, graphics[1], graphics[3]):
                path = Path(bad)
                original = path.read_bytes()
                path.write_bytes(b'{"schema_version":1,' + original[1:])
                result = run([*command, '--inventory-kind', 'process', '--inventory', source,
                              '--output', str(output)], b'')
                self.assertEqual((result.returncode, result.stdout), (2, b''))
                self.assertFalse(output.exists())
                path.write_bytes(original)

    def test_group_limits_from_observation_and_saved_summary(self):
        from tests.test_process_limits_summary import sample

        pair = self.producer('describe-pair', self.pair)
        obj = self.producer('describe-adapter', (FIXTURES / 'adapter-descriptor-v1.tsv').read_bytes())
        payload = json.dumps(pair).encode()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            adapter = root / 'adapter.json'
            adapter.write_bytes(json.dumps(obj).encode())
            for kind, fmt, us in (('process', 'json', 50000), ('process-summary', 'zip', 100000)):
                raw = sample()
                raw['limits']['values'].update(cpu_quota_us=us, memory_max_bytes=us * 1024)
                data = json.dumps(raw).encode()
                if kind == 'process-summary':
                    summary = run([sys.executable, '-m', 'scripts.hardware_summary',
                                   '--process-limits', '--format', 'json'], data)
                    self.assertEqual((summary.returncode, summary.stderr), (0, b''))
                    data = summary.stdout
                inventory = root / (kind + '.json')
                inventory.write_bytes(data)
                target = root / ('report.' + fmt)
                request = [sys.executable, '-m', 'scripts.metadata_report', '--inventory', str(inventory),
                           '--inventory-kind', kind, '--adapter', str(adapter), '--structured-inventory',
                           '--resource-comparison', '--format', fmt, '--output', str(target)]
                result = run(request, payload)
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b'', b''))
                expected = target.read_bytes()
                self.assertNotIn(b'private-hostname', expected)
                self.assertNotEqual(run(request, payload).returncode, 0)
                self.assertEqual(target.read_bytes(), expected)
                self.assertEqual(run([sys.executable, '-m', 'scripts.a2_verify', fmt, str(target)], b'').returncode, 0)
            result = run([sys.executable, '-m', 'scripts.a2_compare',
                          '--previous', str(root / 'report.json'), '--previous-kind', 'json',
                          '--current', str(root / 'report.zip'), '--current-kind', 'zip', '--resource-changes'], b'')
            self.assertEqual((result.returncode, result.stderr), (0, b''))
            changes = json.loads(result.stdout)['sections']['process_limits']['changes']
            self.assertEqual(changes['delta']['cpu_quota_per_period'], dict(numerator=1, denominator=2))
            self.assertEqual(changes['delta']['ceilings']['memory_max_bytes'], 50000 * 1024)
            self.assertIs(changes['execution_authorized'], False)

    def test_resource_changes_from_two_real_descriptor_projections(self):
        source = (FIXTURES / 'adapter-descriptor-v1.tsv').read_bytes()
        envelope = self.envelope()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for threads, kind in ((4, 'json'), (6, 'zip')):
                descriptor = source.replace(b'cpu_threads\t4', f'cpu_threads\t{threads}'.encode())
                data = self.producer('describe-adapter', descriptor)
                self.assertEqual(data['requirements']['cpu_threads'], threads)
                path = root / f'adapter-{threads}.json'
                path.write_bytes(json.dumps(data).encode())
                if threads == 6:
                    envelope['inventory']['memory']['available_bytes'] = 1024 ** 3
                result = run([sys.executable, '-m', 'scripts.metadata_report',
                              '--adapter', str(path), '--structured-inventory',
                              '--resource-comparison', '--format', kind, '--output',
                              str(root / f'a2.{kind}')], json.dumps(envelope).encode())
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b'', b''))
            comparison = run([sys.executable, '-m', 'scripts.a2_compare',
                              '--previous', str(root / 'a2.json'), '--previous-kind', 'json',
                              '--current', str(root / 'a2.zip'), '--current-kind', 'zip',
                              '--resource-changes'], b'')
            self.assertEqual((comparison.returncode, comparison.stderr), (0, b''))
            changes = json.loads(comparison.stdout)['sections']['resource_comparison']['changes']
            self.assertEqual(changes['values']['cpu_process_logical']['required']['delta'], 2)
            self.assertEqual(changes['values']['cpu_process_logical']['observed']['delta'], 0)
            self.assertEqual(changes['values']['ram_available']['difference']['delta'], 1024 ** 3)
            self.assertFalse(changes['execution_authorized'])

    def test_real_resource_pipeline_publishes_and_verifies_without_overwriting(self):
        from scripts import a2_verify, report_audit_contract

        descriptor = (FIXTURES / 'adapter-descriptor-v1.tsv').read_bytes()
        adapter = run([str(self.core), 'describe-adapter', '1'], descriptor)
        pair = run([str(self.core), 'describe-pair', '1'], self.pair)
        for result in (adapter, pair):
            self.assertEqual((result.returncode, result.stderr), (0, b''))
        inventory = demo_panel.fixture_inventory()
        raw = json.dumps(inventory).encode('utf-8')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            description, adapter_path, inv, summary, package, result_json, audit_path = (
                root / name for name in ('pair.json', 'adapter.json', 'inventory.json',
                                         'summary.json', 'a2.zip', 'a2.json', 'audit.json'))
            description.write_bytes(pair.stdout)
            adapter_path.write_bytes(adapter.stdout)
            inv.write_bytes(raw)

            def command(module, *args):
                return run([sys.executable, '-m', 'scripts.' + module, *map(str, args)], b'')

            saved = command('hardware_summary', '--input', inv, '--format', 'json',
                            '--output', summary)
            self.assertEqual((saved.returncode, saved.stdout, saved.stderr), (0, b'', b''))
            standalone = command('adapter_resources', '--adapter', adapter_path,
                                 '--inventory', summary, '--inventory-kind', 'summary',
                                 '--format', 'json')
            self.assertEqual((standalone.returncode, standalone.stderr), (0, b''))
            args = ['--input', description, '--inventory', summary, '--inventory-kind', 'summary',
                    '--adapter', adapter_path, '--structured-inventory', '--resource-comparison']
            for fmt, destination in (('zip', package), ('json', result_json)):
                saved = command('metadata_report', *args, '--format', fmt, '--output', destination)
                self.assertEqual((saved.returncode, saved.stdout, saved.stderr), (0, b'', b''))
                before = destination.read_bytes()
                repeated = command('metadata_report', *args, '--format', fmt, '--output', destination)
                self.assertEqual((repeated.returncode, repeated.stdout), (1, b''))
                self.assertEqual(destination.read_bytes(), before)
            model = a2_verify.verified_zip_model(package.read_bytes())
            self.assertEqual(model, a2_verify.verify_json(result_json.read_bytes()))
            self.assertEqual(model['resource_comparison'], json.loads(standalone.stdout))
            self.assertEqual(model['resource_comparison']['values']['ram_available']['observed'], 0)
            self.assertEqual(model['resource_comparison']['vram']['unknown_vram_records'], 2)
            self.assertFalse(model['resource_comparison']['execution_authorized'])
            compared = command('a2_compare', '--previous', result_json, '--previous-kind', 'json',
                               '--current', package, '--current-kind', 'zip')
            self.assertEqual((compared.returncode, compared.stderr), (0, b''))
            self.assertEqual(json.loads(compared.stdout)['sections']['resource_comparison']['state'],
                             'unchanged')
            audited = command('report_audit', '--item', 'a2-json', result_json,
                              '--item', 'a2-zip', package)
            self.assertEqual((audited.returncode, audited.stderr), (0, b''))
            audit_path.write_bytes(audited.stdout)
            self.assertEqual(report_audit_contract.decode_report(audited.stdout)['counts'],
                             {'coherent': 2, 'invalid': 0, 'unreadable': 0})
            self.assertEqual(description.read_bytes(), pair.stdout)
            self.assertEqual(adapter_path.read_bytes(), adapter.stdout)
            self.assertEqual(inv.read_bytes(), raw)
            original_summary = summary.read_bytes()
            protected = command('metadata_report', *args, '--output', summary)
            self.assertEqual((protected.returncode, protected.stdout), (1, b''))
            self.assertEqual(summary.read_bytes(), original_summary)

            # Uma falha real do produtor Rust não se transforma em relatório,
            # nem substitui um resultado anterior ou publica um novo.
            failed = run([str(self.core), 'describe-adapter', '2'], descriptor)
            self.assertEqual((failed.returncode, failed.stdout), (2, b''))
            adapter_path.write_bytes(failed.stdout)
            before = package.read_bytes()
            rejected = command('metadata_report', *args, '--format', 'zip', '--output', package)
            self.assertEqual((rejected.returncode, rejected.stdout), (2, b''))
            self.assertEqual(package.read_bytes(), before)
            missing = root / 'not-created.zip'
            rejected = command('metadata_report', *args, '--format', 'zip', '--output', missing)
            self.assertEqual((rejected.returncode, rejected.stdout), (2, b''))
            self.assertFalse(missing.exists())
            self.assertEqual(list(root.glob('.biolab-output-*')), [])

    def test_real_maximum_queue_feeds_standalone_summary_and_verified_a2_package(self):
        from scripts import queue_summary

        # Descrição real Rust de uma fila máxima, sem abrir Queue nem executar tarefas.
        states = ('queued', 'running', 'succeeded', 'failed', 'cancelled', 'interrupted')
        start = queue_summary.MAX_JOB_ID - queue_summary.MAX_JOBS + 1
        lines = ['biolab-queue\t1\n']
        for i in range(queue_summary.MAX_JOBS):
            state = states[i % len(states)]
            attempts = 1000 if state in ('queued', 'interrupted') else 1
            lines.append(f'{start + i}\tq-{i:062d}\t{"a" * 64}\t{state}\t{attempts}\n')
        produced = run([str(self.core), 'describe-queue', '1'], ''.join(lines).encode('ascii'))
        self.assertEqual(produced.returncode, 0, produced.stderr)
        self.assertEqual(produced.stderr, b'')
        self.assertGreater(len(produced.stdout), 1024 * 1024)
        self.assertLessEqual(len(produced.stdout), queue_summary.MAX_QUEUE_INPUT)
        summary = run([sys.executable, '-m', 'scripts.queue_summary'], produced.stdout)
        self.assertEqual(summary.returncode, 0, summary.stderr)
        self.assertEqual(summary.stderr, b'')
        aggregate = json.loads(summary.stdout)
        self.assertEqual(aggregate['job_count'], 10_000)
        self.assertEqual(aggregate['counts'], json.loads(produced.stdout)['counts'])
        self.assertEqual(aggregate['exhausted_queued'], aggregate['counts']['queued'])
        self.assertEqual(aggregate['exhausted_interrupted'], aggregate['counts']['interrupted'])
        self.assertIs(aggregate['fifo_head_exhausted'], True)
        envelope = json.dumps(self.envelope()).encode('utf-8')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'fila.json'
            path.write_bytes(produced.stdout)
            command = [sys.executable, '-m', 'scripts.metadata_report', '--queue', str(path)]
            outputs = {}
            for fmt in ('json', 'html', 'zip'):
                result = run(command + ['--format', fmt], envelope)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stderr, b'')
                self.assertNotIn(b'q-0000000000', result.stdout)
                outputs[fmt] = result.stdout
            self.assertEqual(json.loads(outputs['json'])['queue_summary'], aggregate)
            saved = root / 'relatorio.zip'
            saved.write_bytes(outputs['zip'])
            verified = run([sys.executable, '-m', 'scripts.package_verify',
                            'metadata', str(saved)], b'')
            self.assertEqual(verified.returncode, 0, verified.stderr)
            with ZipFile(BytesIO(outputs['zip'])) as archive:
                self.assertEqual(archive.read('relatorio.json'), outputs['json'])
                self.assertEqual(archive.read('relatorio.html'), outputs['html'])
            # A saída real de describe-queue excede 1 MiB: a extensão v4
            # usa o limite próprio da fila e não o do pacote A2.
            summary_path = root / 'resumo.json'
            summary_path.write_bytes(summary.stdout)
            audit_command = [sys.executable, '-m', 'scripts.report_audit',
                             '--item', 'queue-snapshot', str(path),
                             '--item', 'queue-summary', str(summary_path),
                             '--item', 'a2-zip', str(saved)]
            audited = run(audit_command, b'')
            self.assertEqual(audited.returncode, 0, audited.stderr)
            self.assertEqual(audited.stderr, b'')
            from scripts import report_audit_contract
            report = report_audit_contract.decode_report(audited.stdout)
            self.assertEqual(report['schema_version'], 4)
            self.assertEqual(report['counts'], {'coherent': 3, 'invalid': 0, 'unreadable': 0})
            self.assertEqual([row['kind'] for row in report['items']],
                             ['queue-snapshot', 'queue-summary', 'a2-zip'])
            for private in (b'q-0000000000', b'a' * 64, b'fila.json', b'resumo.json'):
                self.assertNotIn(private, audited.stdout)
            self.assertEqual(path.read_bytes(), produced.stdout)
            # Um produtor inválido não gera entrada aproveitável.
            failed = run([str(self.core), 'describe-queue', '1'], b'biolab-queue\t1\n1\ta\tx\trunning\t0\n')
            self.assertEqual(failed.returncode, 2)
            self.assertEqual(failed.stdout, b'')
            path.write_bytes(failed.stdout)
            rejected = run(command + ['--format', 'zip'], envelope)
            self.assertEqual(rejected.returncode, 2)
            self.assertEqual(rejected.stdout, b'')
            audited = run(audit_command, b'')
            self.assertEqual(audited.returncode, 2, audited.stderr)
            self.assertEqual(audited.stderr, b'')
            report = report_audit_contract.decode_report(audited.stdout)
            self.assertEqual(report['schema_version'], 4)
            self.assertEqual([row['state'] for row in report['items']],
                             ['invalid', 'coherent', 'coherent'])
            self.assertEqual(report['counts'], {'coherent': 2, 'invalid': 1, 'unreadable': 0})

    def test_publication_review_separates_visible_counts_from_proposed_changes(self):
        prefix = (b'biolab-scratch-queue\t2\tlinux\t45\t8\t7\t10\t7\t11\n'
                  b'biolab-queue\t1\n1\tprivate\tscratch-roundtrip\t')
        before, after = prefix + b'queued\t0\n', prefix + b'running\t1\n'
        header = b'biolab-scratch-checkpoint\t1\n'
        old = b'7\t12\t%d\n' % len(before) + before
        new = b'7\t13\t%d\n' % len(after) + after
        change = {
            'kind': 'transition', 'from': 'queued', 'to': 'running', 'count': 1,
            'jobs': [{'job_id': 1, 'attempts_before': 0, 'attempts_after': 1}],
        }
        for visible, frames, phase, running in (
                (before, old + new, 'before', 0), (after, old + new, 'after', 1),
                (after, new, 'settled', 1)):
            payload = visible + b'===\n' + header + frames
            summary = self.producer('check-scratch-publication', payload)
            report = self.producer('review-scratch-publication', payload)
            self.assertEqual(report, {
                **summary, 'local_bindings_match': None, 'processes_confirmed_empty': False,
                'change': None if phase == 'settled' else change,
            })
            self.assertEqual(report['publication'], phase)
            self.assertEqual(report['counts']['running'], running)
            self.assertEqual(report['total_attempts'], running)
            self.assertNotIn('private', json.dumps(report))
            for name in ('execution_authorized', 'identity_verified', 'chronology_verified',
                         'cleanup_authorized', 'review_verified', 'recovery_verified',
                         'processes_confirmed_empty'):
                self.assertIs(report[name], False)
        for visible, frames, code in (
                (before, old + new.replace(b'7\t13\t', b'8\t13\t'), 2),
                (prefix + b'interrupted\t1\n', old + new, 3)):
            failed = run([str(self.core), 'review-scratch-publication', '1'],
                         visible + b'===\n' + header + frames)
            self.assertEqual((failed.returncode, failed.stdout), (code, b''))
            self.assertNotIn(b'private', failed.stderr)

    def test_scratch_recovery_demo_reopens_the_review_and_leaves_no_files(self):
        with tempfile.TemporaryDirectory() as directory:
            env = dict(os.environ, TMPDIR=directory, TMP=directory, TEMP=directory)
            process = subprocess.run(
                [self.producers['scratch_recovery']], cwd=directory, env=env,
                stdin=subprocess.DEVNULL, capture_output=True, timeout=15,
            )
            self.assertEqual((process.returncode, process.stderr), (0, b''))
            self.assertEqual(process.stdout.decode('utf-8').splitlines(), [
                'Reserva inicial de 196608 bytes. Duas interrupções, uma retoma e uma desistência.',
                'Tarefa | Tentativas | Estado',
                '1 | 1 | succeeded', '2 | 2 | succeeded', '3 | 1 | cancelled',
            ])
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_scratch_recovery_practice_keeps_the_operator_in_control_and_leaves_no_files(self):
        binary = self.producers['scratch_recovery']
        with tempfile.TemporaryDirectory() as directory:
            env = dict(os.environ, TMPDIR=directory, TMP=directory, TEMP=directory)
            for arguments in (['--practice'], ['--practice', 'extra']):
                result = subprocess.run(
                    [binary, *arguments], cwd=directory, env=env, input=b'INTERROMPER 2\nCANCELAR 1\n',
                    capture_output=True, timeout=15,
                )
                self.assertEqual((result.returncode, result.stdout), (1, b''))
                self.assertEqual(list(Path(directory).iterdir()), [])
            if sys.platform == 'linux':
                self.exercise_recovery_terminal(binary, Path(directory), env, scratch=True)

    def test_mixed_recovery_confirms_all_phases_before_writing_and_preserves_other_work(self):
        binary = self.producers['scratch_recovery']
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            env = dict(os.environ, TMPDIR=directory, TMP=directory, TEMP=directory)
            phrases = ('INTERROMPER 2', 'DESISTIR 1', 'CANCELAR EM ESPERA 1')
            for arguments in (['--practice-batch'], ['--practice-batch', 'extra']):
                result = subprocess.run(
                    [binary, *arguments], cwd=directory, env=env,
                    input=('\n'.join(phrases) + '\n').encode(), capture_output=True, timeout=15,
                )
                self.assertEqual((result.returncode, result.stdout), (1, b''))
                self.assertEqual(list(folder.iterdir()), [])
            if sys.platform == 'linux':
                unchanged = 'Sem gravação. Os dois ficheiros ficaram intactos.'
                confirmed = '1/1 interrompida. 2/1 e 3/0 canceladas. 4/0 continua em espera.'
                self.run_dialogue_cases(binary, folder, env, '--practice-batch', phrases,
                                        (unchanged, unchanged, unchanged, confirmed))

    def test_native_reopening_and_saved_descriptions_agree_for_every_state_pair(self):
        from scripts import queue_recovery, queue_summary

        command = [str(self.core), 'check-queue-recovery', '1']
        docs = {state: f'biolab-queue\t1\n1\tprivate-key\tprivate-adapter\t{state}\t1\n'.encode()
                for state in queue_summary.STATES}
        saved = {state: self.producer('describe-queue', data) for state, data in docs.items()}
        for old, left in docs.items():
            for new, right in docs.items():
                with self.subTest(old=old, new=new):
                    native = run(command, left + b'---\n' + right)
                    result = queue_recovery.diagnose(saved[old], saved[new])
                    self.assertNotIn(b'private-', native.stdout + native.stderr)
                    if result['outcome'] == 'consistent':
                        self.assertEqual((native.returncode, native.stderr), (0, b''))
                        summary = json.loads(native.stdout)
                        self.assertEqual(summary['outcome'], result['outcome'])
                        for field in ('job_count', 'total_attempts'):
                            self.assertEqual(summary[field], result['expected'][field])
                        for state in ('cancelled', 'failed'):
                            self.assertEqual(summary[state], result['expected']['counts'][state])
                        self.assertEqual(summary['running_to_interrupted'],
                                         result['before']['counts']['running'])
                        for guard in queue_recovery.GUARDS:
                            self.assertIs(summary[guard], False)
                    else:
                        self.assertEqual(result['outcome'], 'divergent')
                        self.assertEqual((native.returncode, native.stdout), (3, b''))
                        self.assertTrue(native.stderr)

    def test_tracked_reopening_requires_every_binding_beyond_the_job_projection(self):
        from scripts import queue_recovery, queue_summary

        platform = 'windows' if sys.platform == 'win32' else 'unix'
        tag = f'biolab-tracked-queue\t1\t{platform}\t1\t2\t'.encode()
        binding = b'1\t1\tattempt-1-2-3\t1\t3\t1\t4\t10\n'
        docs, saved = {}, {}
        for state in queue_summary.STATES:
            row = f'biolab-queue\t1\n1\tprivate-key\tprivate-adapter\t{state}\t1\n'.encode()
            has_area = state != 'queued'
            docs[state] = (tag + (b'1\n' if has_area else b'0\n') + row +
                           b'---\n' + (binding if has_area else b''))
            saved[state] = self.producer('describe-tracked-queue', docs[state])
            self.assertEqual(saved[state], self.producer('describe-queue', row))
        for previous, left in docs.items():
            for current, right in docs.items():
                with self.subTest(previous=previous, current=current):
                    pair = left + b'===\n' + right
                    result = queue_recovery.diagnose(saved[previous], saved[current])
                    check = run([str(self.core), 'check-tracked-recovery', '1'], pair)
                    diff = self.producer('describe-recovery-diff', pair)
                    ok = result['outcome'] == 'consistent'
                    self.assertEqual(check.returncode, 0 if ok else 3)
                    self.assertEqual(diff['outcome'], result['outcome'])
                    self.assertEqual(diff['total'], int(not ok))
                    self.assertFalse(diff['root_changed'])
                    self.assertNotIn(b'private-', check.stdout + check.stderr)
                    self.assertNotIn('private-', json.dumps(diff))
                    if not ok:
                        self.assertIn('state', diff['changes'][0]['fields'])

        # A projeção A2 por si só é igual. O marcador da fotografia posterior mudou.
        original = docs['interrupted']
        changed = original.replace(b'\t4\t10\n', b'\t5\t10\n')
        self.assertEqual(self.producer('describe-tracked-queue', changed), saved['interrupted'])
        pair = docs['running'] + b'===\n' + changed
        self.assertEqual(run([str(self.core), 'check-tracked-recovery', '1'], pair).returncode, 3)
        diff = self.producer('describe-recovery-diff', pair)
        self.assertEqual(diff['changes'], [{'job_id': 1, 'fields': ['marker']}])

    def test_recovery_demo_is_private_self_contained_and_removes_its_own_tree(self):
        from base64 import b64encode

        binary = self.producers['recovery_review']
        with tempfile.TemporaryDirectory() as directory:
            env = dict(os.environ, TMPDIR=directory, TMP=directory, TEMP=directory)
            for arguments in ([], ['--preview'], ['--practice'], ['--practice-hold'],
                              ['extra'], ['--preview', 'extra'], ['--practice-hold', 'extra']):
                result = subprocess.run([str(binary), *arguments], cwd=directory, env=env,
                                        input=b'', capture_output=True, timeout=15)
                self.assertEqual(list(Path(directory).iterdir()), [])
                if 'extra' in arguments or '--practice' in arguments or '--practice-hold' in arguments:
                    self.assertEqual((result.returncode, result.stdout), (1, b''))
                    continue
                self.assertEqual((result.returncode, result.stderr), (0, b''))
                html = result.stdout.decode('utf-8')
                self.assertIn('Demonstração sintética', html)
                self.assertEqual(html.count('<code>attempt-'), 5)
                self.assertEqual(html.count('Posse por verificar'), 3)
                self.assertIn('Pasta não localizada', html)
                self.assertIn('Cancelada · Tentativa 1', html)
                if arguments:
                    self.assertIn('Rever cancelamentos', html)
                    self.assertIn('Pré-visualização sem gravação', html)
                    self.assertEqual(html.count('Interrompida → Cancelada'), 2)
                    self.assertEqual(html.count('id="alteracoes"'), 1)
                else:
                    self.assertIn('Recuperação da fila', html)
                    self.assertNotIn('→', html)
                self.assertNotIn(directory, html)
                self.assertIn("default-src 'none'", html)
                self.assertEqual(html.count('<style>'), 1)
                style = html.split('<style>', 1)[1].split('</style>', 1)[0].encode()
                digest = b64encode(sha256(style).digest()).decode('ascii')
                self.assertIn(f"style-src 'sha256-{digest}'", html)
                for forbidden in ('unsafe-inline', 'unsafe-eval', 'src=', '<script', '<form',
                                  'http:', 'https:', '_biolab-owner'):
                    self.assertNotIn(forbidden, html)

            if sys.platform == 'linux':
                self.exercise_recovery_terminal(binary, Path(directory), env)

    def exercise_recovery_terminal(self, binary: Path, folder: Path, env: dict[str, str],
                                   *, scratch: bool = False) -> None:
        # Só a demonstração fechada, sem parâmetros de caminho. Não simular
        # decisões no comando que pode modificar filas do operador.
        cases = (
            ('--practice-hold', 1, ('Sem gravação.', 'Nenhum cancelamento.',
                                     '1/1 interrompida. Só 2/1 cancelada.')),
            ('--practice', 2, ('sem registar interrupções.', 'sem novos cancelamentos.',
                                'Tarefas 1 e 4 canceladas.')),
        )
        if scratch:
            cases = (('--practice', 1, ('Sem gravação.', 'Sem novos cancelamentos.',
                                       '3 | 1 | cancelled')),)
        for mode, count, outcomes in cases:
            self.run_dialogue_cases(binary, folder, env, mode, ('INTERROMPER 2', f'CANCELAR {count}'), outcomes)

    def run_dialogue_cases(self, binary: Path, folder: Path, env: dict[str, str], mode: str,
                           phrases: tuple[str, ...], outcomes: tuple[str, ...]) -> None:
        self.assertEqual(len(outcomes), len(phrases) + 1)
        for last, result in enumerate(outcomes):
            with self.subTest(mode=mode, steps=last):
                master, slave = os.openpty()
                try:
                    with subprocess.Popen([binary, mode], stdin=slave, stdout=slave,
                                          stderr=subprocess.PIPE, cwd=folder, env=env) as child:
                        self.recovery_dialogue(child, master, phrases, last, result)
                finally:
                    os.close(slave)
                    os.close(master)
                self.assertEqual(list(folder.iterdir()), [])

    def recovery_dialogue(self, child: subprocess.Popen, master: int, phrases: tuple[str, ...],
                          last: int, result: str) -> None:
        import select
        import time

        deadline = time.monotonic() + 15
        seen = bytearray()

        def receive(expected: str) -> None:
            while expected.encode() not in seen:
                self.assertLess(len(seen), 8192)
                self.assertLess(time.monotonic(), deadline)
                if select.select([master], [], [], 0.1)[0]:
                    seen.extend(os.read(master, 1024))
                elif child.poll() is not None:
                    self.fail(f'A demonstração terminou antes de {expected!r}')

        try:
            for index, phrase in enumerate(phrases):
                receive(f'«{phrase}»')
                reply = (phrase if last > index else 'q').encode() + b'\n'
                self.assertEqual(os.write(master, reply), len(reply))
                if last == index:
                    break
            receive(result)
            self.assertEqual(child.wait(timeout=3), 0)
            self.assertEqual(child.stderr.read(1024), b'')
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=3)

    def history_example(self, arguments):
        binary = self.producers['recovery_history']
        with tempfile.TemporaryDirectory() as directory:
            env = dict(os.environ, TMPDIR=directory, TMP=directory, TEMP=directory)
            result = subprocess.run([str(binary), *arguments], cwd=directory, env=env,
                                    input=b'', capture_output=True, timeout=15)
            self.assertEqual(list(Path(directory).iterdir()), [])
            self.assertNotIn(directory.encode(), result.stdout)
            return result

    def test_binding_review_finds_crossed_roles_in_the_archive_without_disclosing_the_inventory(self):
        sample = self.history_example(['--archive'])
        self.assertEqual((sample.returncode, sample.stderr), (0, b''))
        first = sample.stdout.split(b'===\t', 1)[0].split(b'\n', 2)[2]
        clean = self.producer('review-tracked-bindings', first)
        self.assertEqual((clean['outcome'], clean['job_count'], clean['binding_count']),
                         ('distinct_claims', 8, 7))
        self.assertEqual(clean['conflicts'], [])
        body, records = first.split(b'---\n')
        rows = [row.split(b'\t') for row in records.splitlines()]
        rows[1][5:7] = rows[0][3:5]
        changed = body + b'---\n' + b''.join(b'\t'.join(row) + b'\n' for row in rows)
        report = self.producer('review-tracked-bindings', changed)
        self.assertEqual((report['scope'], report['outcome'], report['repeated_objects'],
                          report['affected_attempts'], report['offset'], report['next_offset']),
                         ('tracked_binding_review', 'ambiguous_claims', 1, 2, 0, None))
        self.assertIsNone(report['storage'])
        self.assertEqual(report['conflicts'], [
            {'job_id': 1, 'attempt': 1, 'directory_group': 1, 'marker_group': None},
            {'job_id': 2, 'attempt': 1, 'directory_group': None, 'marker_group': 1},
        ])
        for name in ('areas_inspected', 'ownership_verified', 'chronology_verified',
                     'processes_confirmed_empty', 'recovery_authorized',
                     'cleanup_authorized', 'execution_authorized'):
            self.assertIs(report[name], False)
        result = run([str(self.core), 'check-tracked-history', '1'],
                     sample.stdout.replace(first, changed, 1))
        self.assertEqual((result.returncode, result.stdout), (2, b''))
        private = json.dumps(report).encode() + result.stderr
        for field in [b'alpha', b'fixture', *[row[2] for row in rows]]:
            self.assertNotIn(field, private)

    def test_chain_preserves_the_reference_and_distinguishes_the_order_of_real_decisions(self):
        fixture = self.history_example(['--archive'])
        self.assertEqual((fixture.returncode, fixture.stderr), (0, b''))
        last = fixture.stdout
        prefix = last.rsplit(b'===\t', 1)[0].replace(
            b'biolab-recovery-history\t1\t3\n', b'biolab-recovery-history\t1\t2\n', 1)
        with tempfile.TemporaryDirectory() as folder:
            reference = Path(folder) / 'referência.tsv'
            evidence = Path(folder) / 'evidência.tsv'
            reference.write_bytes(prefix)
            evidence.write_bytes(last)
            args = [str(self.core), 'review-recovery-chain', '1', '--input', str(evidence),
                    '--since', str(reference)]
            result = run(args, b'')
            self.assertEqual((result.returncode, result.stderr), (0, b''))
            data = json.loads(result.stdout)
            self.assertEqual(data['scope'], 'tracked_history_chain')
            self.assertEqual(data['outcome'], 'extended')
            self.assertEqual(data['last_snapshot'], 'compatible_reconciliation')
            self.assertEqual((data['common_steps'], data['first_difference']), (2, 3))
            self.assertEqual((data['changed_attempts'], data['next_offset']), (4, None))
            self.assertEqual([row['job_id'] for row in data['changes']], [1, 2, 5, 6])
            for row in data['changes']:
                self.assertEqual(row['attempt'], 1)
                self.assertIsNone(row['reference']['released_at'])
                self.assertEqual(row['evidence']['released_at'], 3)
            self.assertEqual(data['changes'][0]['evidence']['state'], 'queued')
            self.assertEqual(data['changes'][1]['evidence']['cancelled_at'], 2)
            for flag in ('live_queue_checked', 'areas_inspected', 'chronology_verified',
                         'ownership_verified', 'processes_confirmed_empty', 'recovery_authorized',
                         'cleanup_authorized', 'execution_authorized'):
                self.assertIs(data[flag], False)
            page = run([*args, '2'], b'')
            self.assertEqual((page.returncode, page.stderr), (0, b''))
            self.assertEqual(json.loads(page.stdout)['changes'], data['changes'][2:])
            self.assertEqual(reference.read_bytes(), prefix)
            reference.write_bytes(last)
            reordered = last.replace(b'===\tcancel\t2/1\t4/1\n', b'===\tcancel\t4/1\t2/1\n', 1)
            self.assertNotEqual(reordered, last)
            evidence.write_bytes(reordered)
            result = run(args, b'')
            self.assertEqual((result.returncode, result.stderr), (0, b''))
            changed = json.loads(result.stdout)
            self.assertEqual(changed['outcome'], 'different_decision')
            self.assertEqual(changed['last_snapshot'], 'unchanged')
            self.assertEqual((changed['common_steps'], changed['first_difference']), (1, 2))
            self.assertEqual((changed['changed_attempts'], changed['changes']), (0, []))
            self.assertEqual(reference.read_bytes(), last)
            self.assertEqual(evidence.read_bytes(), reordered)
            self.assertEqual(set(Path(folder).iterdir()), {reference, evidence})
            self.assertNotIn(str(Path(folder)), json.dumps(data, ensure_ascii=False))
            self.assertNotIn(b'attempt-', page.stdout + result.stdout)

    def test_history_comparison_matches_the_last_step_and_preserves_input_files(self):
        fixture = self.history_example(['--archive'])
        self.assertEqual((fixture.returncode, fixture.stderr), (0, b''))
        last = fixture.stdout
        prior = last.rsplit(b'===\t', 1)[0].replace(
            b'biolab-recovery-history\t1\t3\n', b'biolab-recovery-history\t1\t2\n', 1)
        demo = self.history_example(['--compare'])
        self.assertEqual((demo.returncode, demo.stderr), (0, b''))
        self.assertIn('Demonstração sintética', demo.stdout.decode())
        self.assertIn('fila lida nesta comparação', demo.stdout.decode())
        with tempfile.TemporaryDirectory() as folder:
            left, right, view = (Path(folder) / name for name in ('a.tsv', 'b.tsv', 'c.html'))
            left.write_bytes(prior)
            right.write_bytes(last)
            prefix = [str(self.core), 'compare-recovery-history', '1']
            target = ['--against', str(right)]
            report = run([*prefix, *target], prior)
            self.assertEqual((report.returncode, report.stderr), (0, b''))
            data = json.loads(report.stdout)
            self.assertEqual(data['scope'], 'tracked_history_comparison')
            self.assertEqual(data['outcome'], 'compatible_reconciliation')
            self.assertIs(data['endpoints_only'], True)
            self.assertIs(data['document_identity_changed'], True)
            for flag in ('compared_with_current', 'snapshot_verified', 'same_queue_verified',
                         'chronology_verified', 'review_verified', 'ownership_verified',
                         'processes_confirmed_empty', 'recovery_authorized',
                         'cleanup_authorized', 'execution_authorized'):
                self.assertIs(data[flag], False)
            self.assertEqual((data['before_areas'], data['after_areas'], data['total']), (7, 3, 4))
            self.assertIsNone(data['next_offset'])
            expected = [(1, 'interrupted', 'queued'), (2, 'cancelled', 'cancelled'),
                        (5, 'succeeded', 'succeeded'), (6, 'failed', 'failed')]
            for row, (job, before, after) in zip(data['changes'], expected, strict=True):
                self.assertEqual(row['job_id'], job)
                self.assertEqual(row['before'], {'attempt': 1, 'state': before})
                self.assertEqual(row['after'], {'attempt': 1, 'state': after})
                fields = ['state', 'area_missing'] if job == 1 else ['area_missing']
                self.assertEqual(row['fields'], fields)
            html = run([*prefix, *target, '--html'], prior)
            self.assertEqual((html.returncode, html.stderr), (0, b''))
            written = run([*prefix, '--input', str(left), '--output', str(view),
                           *target, '--html'], b'')
            self.assertEqual((written.returncode, written.stderr), (0, b''))
            self.assertEqual(view.read_bytes(), html.stdout)
            self.assertEqual((left.read_bytes(), right.read_bytes()), (prior, last))
            self.assertEqual(set(Path(folder).iterdir()), {left, right, view})
            self.assertIn('última fotografia do segundo', html.stdout.decode())
            for document in (html.stdout, demo.stdout):
                self.assertIn(b"default-src 'none'", document)
                self.assertEqual(document.count(b'<b>Tarefa '), 4)
                self.assertEqual(document.count('sem mudança de estado'.encode()), 3)
                for job, _, _ in expected:
                    self.assertIn(f'<b>Tarefa {job}</b>'.encode(), document)
            for private in (b'alpha', b'fixture', b'attempt-', b'storage\t', b'<script',
                            b'src=', b'<form', b'http:', b'https:', folder.encode()):
                self.assertNotIn(private, html.stdout + demo.stdout + report.stdout + written.stdout)

    def test_history_demo_preserves_private_observations_and_shows_both_kinds_of_attention(self):
        from base64 import b64encode
        import re

        result = self.history_example([])
        self.assertEqual((result.returncode, result.stderr), (0, b''))
        html = result.stdout.decode('utf-8')
        self.assertEqual(html.count('<b>Tarefa '), 7)
        self.assertEqual(html.count('class="flag"'), 2)
        self.assertEqual(html.count('type="checkbox"'), 2)
        self.assertEqual(html.count('Nome antigo presente'), 1)
        self.assertEqual(html.count('Pasta não localizada'), 1)
        self.assertIn('Demonstração sintética', html)
        self.assertIn('<b>2</b> tarefas canceladas', html)
        self.assertIn('<b>5</b> tarefas interrompidas', html)
        self.assertIn('default-src \'none\'', html)
        self.assertEqual(html.count('<style>'), 1)
        style = html.split('<style>', 1)[1].split('</style>', 1)[0].encode()
        pin = b64encode(sha256(style).digest()).decode('ascii')
        self.assertIn(f"style-src 'sha256-{pin}'", html)
        ids = re.findall(r' id="([^"]+)"', html)
        self.assertEqual(len(ids), len(set(ids)))
        for target in re.findall(r' (?:aria-controls|aria-labelledby|for|href)="([^"]+)"', html):
            self.assertIn(target.removeprefix('#'), ids)
        for private in ('alpha', 'fixture', 'attempt-', 'storage\t', 'unsafe-inline',
                        'unsafe-eval', 'src=', '<script', '<form', 'https:', 'http:'):
            self.assertNotIn(private, html)
        invalid = self.history_example(['--archive', 'extra'])
        self.assertEqual((invalid.returncode, invalid.stdout), (1, b''))

    def test_history_inspection_prioritizes_area_observations_and_counts_each_job_once(self):
        from base64 import b64encode
        import re

        result = self.history_example(['--inspect'])
        self.assertEqual((result.returncode, result.stderr), (0, b''))
        html = result.stdout.decode('utf-8')
        self.assertIn('Demonstração sintética', html)
        self.assertIn('Alterações na fila <b>4</b>', html)
        self.assertIn('Áreas pendentes <b>3</b>', html)
        self.assertIn('Tarefas na fila <b>8</b>', html)
        self.assertIn('Outros candidatos sem associação <b>1</b>', html)
        self.assertEqual(re.findall(r'<b>Tarefa (\d+)</b>', html), ['1', '3', '2', '5', '6', '4', '7'])
        self.assertEqual(html.count('class="flag"'), 2)
        sections = re.findall(r'<section id="([^"]+)"[^>]*>(.*?)</section>', html, re.DOTALL)
        self.assertEqual([name for name, _ in sections], ['conferir', 'alteradas', 'coincidentes'])
        self.assertEqual([body.count('<b>Tarefa ') for _, body in sections], [2, 3, 2])
        self.assertIn('Nome anterior sem associação', sections[0][1])
        self.assertIn('Pasta não localizada', sections[0][1])
        self.assertEqual(sections[2][1].count('Posse por verificar'), 2)
        for group, _ in sections:
            self.assertEqual(html.count(f'href="#{group}"'), 1)
        self.assertEqual(html.count('href="#inicio"'), 3)
        style = html.split('<style>', 1)[1].split('</style>', 1)[0].encode()
        pin = b64encode(sha256(style).digest()).decode('ascii')
        self.assertIn(f"style-src 'sha256-{pin}'", html)
        for private in ('alpha', 'fixture', 'attempt-', 'storage\t', 'unsafe-inline',
                        'src=', '<script', '<form', 'https:', 'http:'):
            self.assertNotIn(private, html)
        invalid = self.history_example(['--inspect', '--compare'])
        self.assertEqual((invalid.returncode, invalid.stdout), (1, b''))

    def test_history_reader_checks_the_real_archive_and_never_promotes_it_to_authority(self):
        fixture = self.history_example(['--archive'])
        self.assertEqual((fixture.returncode, fixture.stderr), (0, b''))
        self.assertIn(b'alpha\tfixture', fixture.stdout)
        summary = self.producer('check-tracked-history', fixture.stdout)
        self.assertEqual(summary['outcome'], 'consistent')
        self.assertEqual((summary['job_count'], summary['remaining_areas']), (8, 3))
        self.assertEqual((summary['running'], summary['interrupted'], summary['pending_terminal']), (0, 2, 1))
        self.assertEqual([step['remaining_areas'] for step in summary['steps']], [7, 7, 3])
        self.assertEqual(summary['steps'][-1], dict(step=3, interrupted=0, cancelled=0, requeued=1,
                                                  terminal_released=3, remaining_areas=3))
        self.assertIsNone(summary['local'])
        for key in ('snapshot_verified', 'same_queue_verified', 'chronology_verified', 'ownership_verified',
                    'processes_confirmed_empty', 'review_verified', 'recovery_authorized',
                    'cleanup_authorized', 'execution_authorized'):
            self.assertIs(summary[key], False)
        result = run([str(self.core), 'describe-recovery-history', '1', '--archive'], fixture.stdout)
        self.assertEqual((result.returncode, result.stderr), (0, b''))
        data = json.loads(result.stdout)
        self.assertEqual(data.pop('offset'), 0)
        self.assertIsNone(data.pop('next_offset'))
        rows = data.pop('attempts')
        self.assertEqual(data, summary)
        self.assertEqual([row['job_id'] for row in rows], list(range(1, 8)))
        self.assertEqual([row['released_at'] for row in rows], [3, 3, None, None, 3, 3, None])
        self.assertTrue(all(row['observation'] is None for row in rows))
        self.assertNotIn(b'alpha', result.stdout)
        self.assertNotIn(b'fixture', result.stdout)
        invalid = fixture.stdout.replace(b'alpha\tfixture', b'other\tfixture', 1)
        for command in ('review-recovery-history', 'check-tracked-history'):
            result = run([str(self.core), command, '1'], invalid)
            self.assertEqual((result.returncode, result.stdout), (3, b''))
            self.assertIn(b'passo 1', result.stderr)
            self.assertNotIn(b'other', result.stderr)

    def test_queue_recovery_and_reader_from_real_producer(self):
        before = (FIXTURES / 'queue-before-v1.tsv').read_bytes().replace(b'\r\n', b'\n')
        snapshots = (before, before.replace(b'\trunning\t', b'\tinterrupted\t'))
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            left, right = root / 'before.json', root / 'after.json'
            for path, data, name in zip((left, right), snapshots, ('before', 'reopened'), strict=True):
                result = run([str(self.core), 'describe-queue', '1'], data)
                self.assertEqual((result.returncode, result.stderr), (0, b''))
                expected = (FIXTURES / f'queue-{name}-v1.json').read_bytes().replace(b'\r\n', b'\n')
                self.assertEqual(result.stdout, expected)
                path.write_bytes(result.stdout)

            options = ['--before', str(left), '--after', str(right), '--synthetic']
            check = run([sys.executable, '-m', 'scripts.queue_recovery', *options], b'')
            self.assertEqual((check.returncode, check.stderr), (0, b''))
            report = json.loads(check.stdout)
            self.assertEqual(report['outcome'], 'consistent')
            self.assertEqual(report['expected'], report['observed'])
            self.assertIs(report['recovery_verified'], False)
            package = root / 'report.zip'
            produced = run([sys.executable, '-m', 'scripts.metadata_report', '--format', 'zip',
                            '--queue', str(right), '--previous-queue', str(left),
                            '--output', str(package)], json.dumps(self.envelope()).encode())
            self.assertEqual((produced.returncode, produced.stdout, produced.stderr), (0, b'', b''))
            view = root / 'reading.html'
            command = [sys.executable, '-m', 'scripts.a2_view', 'zip', str(package), *options]
            generated = run([*command, '--output', str(view)], b'')
            self.assertEqual((generated.returncode, generated.stdout, generated.stderr), (0, b'', b''))
            self.assertIn(b'id="reabertura"', view.read_bytes())
            self.assertNotIn(b'sample-running', view.read_bytes())
            verified = run([*command, '--verify', str(view)], b'')
            self.assertEqual((verified.returncode, verified.stderr), (0, b''))
            right.write_bytes(left.read_bytes())
            unrelated = root / 'unrelated.html'
            rejected = run([*command, '--output', str(unrelated)], b'')
            self.assertEqual((rejected.returncode, rejected.stdout), (2, b''))
            self.assertFalse(unrelated.exists())

    def test_real_queue_comparison_and_package_match_standalone_projection(self):
        from scripts import queue_summary

        # Dois produtores Rust reais, ambas descrições no limite de registos.
        start = queue_summary.MAX_JOB_ID - queue_summary.MAX_JOBS + 1
        def produce(state, attempts):
            lines = ['biolab-queue\t1\n']
            for i in range(queue_summary.MAX_JOBS):
                lines.append(f'{start + i}\tq-{i:062d}\t{"a" * 64}\t{state}\t{attempts}\n')
            return run([str(self.core), 'describe-queue', '1'], ''.join(lines).encode('ascii'))
        old = produce('queued', 0)
        new = produce('failed', 1)
        for result in (old, new):
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stderr, b'')
        envelope = json.dumps(self.envelope()).encode('utf-8')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            left, right = root / 'anterior.json', root / 'atual.json'
            left.write_bytes(old.stdout)
            right.write_bytes(new.stdout)
            standalone = run([sys.executable, '-m', 'scripts.queue_compare',
                              '--previous', str(left), '--current', str(right)], b'')
            self.assertEqual(standalone.returncode, 0, standalone.stderr)
            aggregate = json.loads(standalone.stdout)
            self.assertEqual(aggregate['matched'], queue_summary.MAX_JOBS)
            self.assertEqual(aggregate['state_pairs']['queued']['failed'], queue_summary.MAX_JOBS)
            self.assertEqual(aggregate['attempts_increased'], queue_summary.MAX_JOBS)
            self.assertEqual(aggregate['identity_conflicts'], 0)
            self.assertEqual(aggregate['previous']['counts'], json.loads(old.stdout)['counts'])
            self.assertEqual(aggregate['current']['counts'], json.loads(new.stdout)['counts'])
            command = [sys.executable, '-m', 'scripts.metadata_report',
                       '--queue', str(right), '--previous-queue', str(left)]
            outputs = {}
            for fmt in ('json', 'html', 'zip'):
                result = run(command + ['--format', fmt], envelope)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stderr, b'')
                self.assertNotIn(b'q-0000000000', result.stdout)
                outputs[fmt] = result.stdout
            report = json.loads(outputs['json'])
            self.assertEqual(report['queue_comparison'], aggregate)
            self.assertEqual(report['queue_summary'], aggregate['current'])
            saved = root / 'relatorio.zip'
            saved.write_bytes(outputs['zip'])
            verified = run([sys.executable, '-m', 'scripts.package_verify',
                            'metadata', str(saved)], b'')
            self.assertEqual(verified.returncode, 0, verified.stderr)
            with ZipFile(BytesIO(outputs['zip'])) as archive:
                self.assertEqual(archive.read('relatorio.json'), outputs['json'])
                self.assertEqual(archive.read('relatorio.html'), outputs['html'])
            # Um lado incoerente invalida o conjunto inteiro.
            left.write_bytes(b'null')
            rejected = run(command + ['--format', 'zip'], envelope)
            self.assertEqual(rejected.returncode, 2, rejected.stderr)
            self.assertEqual(rejected.stdout, b'')

    def test_native_documents_feed_standalone_verifier(self):
        from scripts import metadata_verify, exchange_log_pack

        descriptor = (FIXTURES / 'adapter-descriptor-v1.tsv').read_bytes()
        producers = (
            ('references', 'describe-manifest', self.current),
            ('comparison', 'describe-comparison', self.pair),
            ('pair', 'describe-pair', self.pair),
            ('adapter', 'describe-adapter', descriptor),
            ('exchange-summary', 'check-exchange-log', exchange_log_pack.demo_log()),
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'native.json'
            for kind, command, payload in producers:
                result = run([str(self.core), command, '1'], payload)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIsNone(metadata_verify.verify(result.stdout, kind))
                path.write_bytes(result.stdout)
                checked = run([sys.executable, '-m', 'scripts.metadata_verify',
                               kind, str(path)], b'')
                self.assertEqual(checked.returncode, 0, checked.stderr)
                self.assertEqual(checked.stderr, b'')
                self.assertNotEqual(checked.stdout, result.stdout)
                self.assertNotIn(b'fixture-', checked.stdout)
                self.assertNotIn(b'a' * 64, checked.stdout)

    def test_combined_producer_matches_existing_json_and_html(self):
        combined = self.producer('describe-pair', self.pair)
        self.assertEqual(set(combined), {'schema_version', 'references', 'comparison'})
        combined['inventory'] = demo_panel.fixture_inventory()
        separate = self.envelope()
        self.assertEqual(combined, separate)
        for output_format in ('json', 'html'):
            command = [sys.executable, '-m', 'scripts.metadata_report', '--format', output_format]
            left = run(command, json.dumps(combined).encode('utf-8'))
            right = run(command, json.dumps(separate).encode('utf-8'))
            self.assertEqual(left.returncode, 0, left.stderr)
            self.assertEqual(right.returncode, 0, right.stderr)
            self.assertEqual(left.stdout, right.stdout)
            self.assertEqual(left.stderr, b'')

    def test_pair_stdout_and_saved_inventory_feed_report_directly(self):
        result = run([str(self.core), 'describe-pair', '1'], self.pair)
        self.assertEqual(result.returncode, 0, result.stderr)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'inventário.json'
            path.write_bytes(json.dumps(demo_panel.fixture_inventory()).encode('utf-8'))
            for output_format in ('json', 'html'):
                command = [sys.executable, '-m', 'scripts.metadata_report',
                           '--format', output_format]
                expected = run(command, json.dumps(self.envelope()).encode('utf-8'))
                actual = run(command + ['--inventory', str(path)], result.stdout)
                self.assertEqual(expected.returncode, 0, expected.stderr)
                self.assertEqual(actual.returncode, 0, actual.stderr)
                self.assertEqual(actual.stdout, expected.stdout)
                self.assertEqual(actual.stderr, b'')
            invalid = run([str(self.core), 'describe-pair', '1'], b'broken')
            self.assertEqual(invalid.returncode, 2)
            rejected = run(command + ['--inventory', str(path)], invalid.stdout)
            self.assertEqual(rejected.returncode, 2)
            self.assertEqual(rejected.stdout, b'')

    def test_real_pair_produces_portable_report_package(self):
        result = run([str(self.core), 'describe-pair', '1'], self.pair)
        self.assertEqual(result.returncode, 0, result.stderr)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'inventário.json'
            path.write_bytes(json.dumps(demo_panel.fixture_inventory()).encode('utf-8'))
            command = [sys.executable, '-m', 'scripts.metadata_report', '--inventory', str(path)]
            package = run(command + ['--format', 'zip'], result.stdout)
            self.assertEqual(package.returncode, 0, package.stderr)
            self.assertEqual(package.stderr, b'')
            self.assertEqual(package.stdout, run(command + ['--format', 'zip'], result.stdout).stdout)
            # Validar a mesma CLI disponível ao operador, antes de ler o ZIP.
            saved = Path(directory) / 'relatório.zip'
            saved.write_bytes(package.stdout)
            verified = run([sys.executable, '-m', 'scripts.package_verify',
                            'metadata', str(saved)], b'')
            self.assertEqual(verified.returncode, 0, verified.stderr)
            self.assertEqual(verified.stderr, b'')
            self.assertIn(b'Checksums e membros coerentes', verified.stdout)
            self.assertEqual(saved.read_bytes(), package.stdout)
            print(f'A2_PACKAGE_VERIFY system={sys.platform} result=PASS '
                  f'bytes={len(package.stdout)}', flush=True)
            with ZipFile(BytesIO(package.stdout)) as archive:
                self.assertEqual(archive.namelist(),
                                 ['LEIA-ME.txt', 'SHA256SUMS', 'relatorio.html', 'relatorio.json'])
                self.assertIsNone(archive.testzip())
                for output_format in ('json', 'html'):
                    expected = run(command + ['--format', output_format], result.stdout)
                    self.assertEqual(expected.returncode, 0, expected.stderr)
                    self.assertEqual(archive.read('relatorio.' + output_format), expected.stdout)
                expected_hashes = [
                    f'{sha256(archive.read(name)).hexdigest()}  {name}'
                    for name in archive.namelist() if name != 'SHA256SUMS'
                ]
                self.assertEqual(archive.read('SHA256SUMS').decode('ascii').splitlines(),
                                 expected_hashes)
            print(f'A2_PACKAGE system={sys.platform} bytes={len(package.stdout)} '
                  f'sha256={sha256(package.stdout).hexdigest()}', flush=True)

    def test_real_producers_generate_the_readable_report(self):
        data = self.envelope()
        command = [sys.executable, '-m', 'scripts.metadata_report', '--format', 'html']
        result = run(command, json.dumps(data).encode('utf-8'))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b'')
        page = result.stdout.decode('utf-8')
        self.assertIn('Relatório local de metadados', page)
        self.assertIn('Referências: 3.', page)
        self.assertEqual(page.count('Ausente no manifesto'), 2)
        for entry in data['comparison']['entries']:
            self.assertIn(entry['identifier'], page)
        data['references'] = self.producer(
            'describe-manifest', b'other-fixture\t' + b'a' * 64 + b'\n')
        rejected = run(command, json.dumps(data).encode('utf-8'))
        self.assertEqual(rejected.returncode, 2)
        self.assertEqual(rejected.stdout, b'')

    def test_two_individually_valid_producer_outputs_can_be_incompatible(self):
        data = self.envelope()
        data['references'] = self.producer(
            'describe-manifest', b'other-fixture\t' + b'a' * 64 + b'\n')
        result = self.consume(data)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, b'')
        self.assertIn(b'Metadados', result.stderr)

    def test_producer_failure_does_not_yield_a_report(self):
        failed = run([str(self.core), 'describe-manifest', '1'], b'broken\n')
        self.assertEqual(failed.returncode, 2)
        self.assertEqual(failed.stdout, b'')
        self.assertTrue(failed.stderr)
        # Simular integração defeituosa que passa ausência de resposta ao consumidor.
        data = self.envelope()
        data['references'] = None
        result = self.consume(data)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, b'')

    def test_real_maximum_pair_and_summary_produce_identical_verified_package(self):
        # Exercitar o limite do produtor Rust, não fabricar a sua resposta JSON.
        # A ordem atual é inversa da ordem canónica das diferenças.
        def references(prefix, indices):
            names = [f'{prefix}-{i:060d}' for i in indices]
            return [{'identifier': name, 'sha256': sha256(name.encode('ascii')).hexdigest()}
                    for name in names]

        def manifest(entries):
            return ''.join(f"{entry['identifier']}\t{entry['sha256']}\n"
                           for entry in entries).encode('ascii')

        previous = references('old', range(256))
        current = references('new', reversed(range(256)))
        pair = run([str(self.core), 'describe-pair', '1'],
                   manifest(previous) + b'---\n' + manifest(current))
        self.assertEqual(pair.returncode, 0, pair.stderr)
        self.assertEqual(pair.stderr, b'')
        described = json.loads(pair.stdout)
        self.assertEqual(described['references']['references'], current)
        comparison = described['comparison']
        self.assertEqual([comparison[key] for key in ('added', 'removed', 'changed', 'unchanged')],
                         [256, 256, 0, 0])
        entries = [
            {'identifier': entry['identifier'], 'state': 'added',
             'previous_sha256': None, 'current_sha256': entry['sha256']}
            for entry in reversed(current)
        ] + [
            {'identifier': entry['identifier'], 'state': 'removed',
             'previous_sha256': entry['sha256'], 'current_sha256': None}
            for entry in previous
        ]
        self.assertEqual(comparison['entries'], entries)

        raw = demo_panel.fixture_inventory()
        raw['host'] = 'private-fixture-host'
        raw['graphics']['devices'][0]['name'] = 'private-fixture-device'
        summarized = run([sys.executable, '-m', 'scripts.hardware_summary', '--format', 'json'],
                         json.dumps(raw).encode('utf-8'))
        self.assertEqual(summarized.returncode, 0, summarized.stderr)
        self.assertEqual(summarized.stderr, b'')
        self.assertNotIn(b'private-fixture-', summarized.stdout)
        projection = json.loads(summarized.stdout)
        self.assertEqual(projection['memory']['available_bytes'], 0)
        self.assertIsNone(projection['graphics']['records'][1]['vram_total_bytes'])
        self.assertEqual(projection['graphics']['records'][1]['vram_status'], 'unavailable')
        legacy = json.dumps({**described, 'inventory': raw}).encode('utf-8')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            description = root / 'descrição máxima.json'
            snapshot = root / 'resumo local.json'
            description.write_bytes(pair.stdout)
            snapshot.write_bytes(summarized.stdout)
            command = [sys.executable, '-m', 'scripts.metadata_report']
            summary_command = command + ['--input', str(description), '--inventory',
                                         str(snapshot), '--inventory-kind', 'summary']
            outputs = {}
            for fmt in ('json', 'html', 'zip'):
                with self.subTest(format=fmt):
                    expected = run(command + ['--format', fmt], legacy)
                    actual = run(summary_command + ['--format', fmt], b'invalid')
                    self.assertEqual(expected.returncode, 0, expected.stderr)
                    self.assertEqual(actual.returncode, 0, actual.stderr)
                    self.assertEqual(expected.stderr, b'')
                    self.assertEqual(actual.stderr, b'')
                    self.assertEqual(actual.stdout, expected.stdout)
                    self.assertNotIn(b'private-fixture-', actual.stdout)
                    outputs[fmt] = actual.stdout
            report = json.loads(outputs['json'])
            self.assertEqual(report['references']['references'], current)
            self.assertEqual(report['comparison']['entries'], entries)
            self.assertEqual(report['inventory_summary'], hardware_summary.summarize(raw))
            for key in ('content_verified', 'review_verified', 'compute_capabilities_verified'):
                self.assertIs(report[key], False)
            saved = root / 'relatório máximo.zip'
            saved.write_bytes(outputs['zip'])
            verified = run([sys.executable, '-m', 'scripts.package_verify',
                            'metadata', str(saved)], b'')
            self.assertEqual(verified.returncode, 0, verified.stderr)
            self.assertEqual(verified.stderr, b'')
            self.assertIn(b'Checksums e membros coerentes', verified.stdout)
            self.assertEqual(saved.read_bytes(), outputs['zip'])
            with ZipFile(BytesIO(outputs['zip'])) as archive:
                self.assertEqual(archive.namelist(),
                                 ['LEIA-ME.txt', 'SHA256SUMS', 'relatorio.html', 'relatorio.json'])
                self.assertIsNone(archive.testzip())
                for fmt in ('json', 'html'):
                    self.assertEqual(archive.read('relatorio.' + fmt), outputs[fmt])
                hashes = [f'{sha256(archive.read(name)).hexdigest()}  {name}'
                          for name in archive.namelist() if name != 'SHA256SUMS']
                self.assertEqual(archive.read('SHA256SUMS').decode('ascii').splitlines(), hashes)
            # O inventário bruto nunca foi persistido; só os três documentos próprios.
            self.assertEqual(set(root.iterdir()), {description, snapshot, saved})
            print(f'A2_SUMMARY_MAX system={sys.platform} references=256 differences=512 '
                  f'bytes={len(outputs["zip"])} sha256={sha256(outputs["zip"]).hexdigest()}',
                  flush=True)

    def test_real_summary_pipeline_rejects_failed_and_incompatible_producers(self):
        good_pair = run([str(self.core), 'describe-pair', '1'], self.pair)
        self.assertEqual(good_pair.returncode, 0, good_pair.stderr)
        failed_pair = run([str(self.core), 'describe-pair', '1'], b'broken')
        self.assertEqual(failed_pair.returncode, 2)
        self.assertEqual(failed_pair.stdout, b'')
        raw = demo_panel.fixture_inventory()
        summary_command = [sys.executable, '-m', 'scripts.hardware_summary', '--format', 'json']
        good_summary = run(summary_command, json.dumps(raw).encode('utf-8'))
        self.assertEqual(good_summary.returncode, 0, good_summary.stderr)
        failed_summary = run(summary_command, b'{}')
        self.assertEqual(failed_summary.returncode, 2)
        self.assertEqual(failed_summary.stdout, b'')
        mismatch = json.loads(good_pair.stdout)
        mismatch['references'] = self.producer(
            'describe-manifest', b'other-fixture\t' + b'a' * 64 + b'\n')
        tampered = json.loads(good_summary.stdout)
        tampered['graphics']['received_records'] = True
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            description = root / 'descrição.json'
            snapshot = root / 'resumo.json'
            command = [sys.executable, '-m', 'scripts.metadata_report',
                       '--input', str(description), '--inventory', str(snapshot),
                       '--inventory-kind', 'summary']
            for name, pair, summary in (
                    ('failed-pair', failed_pair.stdout, good_summary.stdout),
                    ('failed-summary', good_pair.stdout, failed_summary.stdout),
                    ('mismatched-references', json.dumps(mismatch).encode('utf-8'),
                     good_summary.stdout),
                    ('wrong-kind', good_pair.stdout, json.dumps(raw).encode('utf-8')),
                    ('wrong-count', good_pair.stdout, json.dumps(tampered).encode('utf-8'))):
                description.write_bytes(pair)
                snapshot.write_bytes(summary)
                for fmt in ('json', 'html', 'zip'):
                    with self.subTest(case=name, format=fmt):
                        result = run(command + ['--format', fmt], b'invalid')
                        self.assertEqual(result.returncode, 2, result.stderr)
                        self.assertEqual(result.stdout, b'')
                        self.assertIn(b'Metadados', result.stderr)


if __name__ == '__main__':
    unittest.main()
