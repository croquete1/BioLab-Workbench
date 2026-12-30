"""Compilar e confirmar os produtores próprios usados pela bateria de metadados."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from scripts.hardware_summary import reject_constant, unique_object

ROOT = Path(__file__).resolve().parents[1]
CORE = 'biolab-core'
GUARDED = 'guarded_echo'
EXAMPLES = ('fixture_contract', 'recovery_history', 'recovery_review', 'scratch_recovery')
SUFFIX = '.exe' if sys.platform == 'win32' else ''
MAX_REPORT_BYTES = 1024 * 1024


class BuildFailure(RuntimeError):
    """Classificar a recusa sem publicar argumentos, caminhos ou saídas do Cargo."""

    def __init__(self, result):
        self.code = result.returncode
        reports = (result.stderr or b'', result.stdout or b'')
        self.category = next((name for token, name in (
            (b'os error 32)', 'sharing'), (b'os error 5)', 'access'),
            (b'LNK1104', 'link-input'), (b'LNK1181', 'link-input'),
            (b'no matching package', 'offline-cache'), (b'link.exe', 'linker'),
        ) if any(token in data for data in reports)), 'build')
        super().__init__(f'falha na compilação offline dos produtores ({self.code})')


def target_directory() -> Path:
    value = os.environ.get('CARGO_TARGET_DIR', 'target')
    if not value or value.startswith(('\\\\', '//')):
        raise ValueError('destino de compilação local inválido')
    path = Path(value)
    if path.anchor and not path.is_absolute():
        raise ValueError('destino de compilação ambíguo')
    return (ROOT / path).resolve()


@contextmanager
def integration_target():
    """Só no controlador autónomo, antes de abrir processos ou iniciar cenários."""
    parent = target_directory()
    parent.mkdir(parents=True, exist_ok=True)
    previous = os.environ.get('CARGO_TARGET_DIR')
    with tempfile.TemporaryDirectory(prefix='f02-', dir=parent) as private:
        # Também o controlador descartável tem de rever os mesmos dois alvos.
        os.environ['CARGO_TARGET_DIR'] = private
        try:
            yield
        finally:
            if previous is None:
                del os.environ['CARGO_TARGET_DIR']
            else:
                os.environ['CARGO_TARGET_DIR'] = previous


def expected_files(target: Path, *, integrated=False, release=False) -> dict[str, Path]:
    output = target / ('release' if release else 'debug')
    names = (GUARDED,) if integrated else EXAMPLES
    return {
        CORE: output / (CORE + SUFFIX),
        **{name: output / 'examples' / (name + SUFFIX) for name in names},
    }


def verify_artifacts(payload: bytes, target: Path, *, integrated=False, release=False) -> dict[str, Path]:
    """O relatório confirma nomes e caminhos fixos. Nunca fornece comandos."""
    if len(payload) > MAX_REPORT_BYTES or not payload.endswith(b'\n'):
        raise ValueError('relatório de compilação incompleto ou demasiado extenso')
    expected = expected_files(target, integrated=integrated, release=release)
    seen = set()
    finished = False
    for line in payload.splitlines():
        event = json.loads(line.decode('utf-8'), object_pairs_hook=unique_object,
                           parse_constant=reject_constant)
        if finished or not isinstance(event, dict):
            raise ValueError('sequência de compilação inválida')
        reason = event.get('reason')
        if reason == 'build-finished':
            if event.get('success') is not True:
                raise ValueError('compilação sem confirmação de sucesso')
            finished = True
            continue
        if reason != 'compiler-artifact' or event.get('executable') is None:
            continue
        item = event.get('target')
        profile = event.get('profile')
        name = item.get('name') if isinstance(item, dict) else None
        if not isinstance(name, str) or name not in expected or name in seen:
            raise ValueError('produtor desconhecido ou repetido')
        source = ROOT / ('src/main.rs' if name == CORE else f'examples/{name}.rs')
        if (event.get('manifest_path') != str(ROOT / 'Cargo.toml')
                or item.get('kind') != ['bin' if name == CORE else 'example']
                or item.get('src_path') != str(source)
                or not isinstance(profile, dict) or profile.get('test') is not False
                or event.get('executable') != str(expected[name])):
            raise ValueError('o artefacto diverge do produtor esperado')
        seen.add(name)
    if not finished or seen != expected.keys():
        raise ValueError('faltam produtores ou confirmação final do Cargo')
    for path in expected.values():
        if not path.is_file() or path.is_symlink() or path.resolve(strict=True) != path:
            raise ValueError('executável local ausente ou indireto')
    return expected


def build_producers(*, integrated=False, release=False) -> dict[str, Path]:
    target = target_directory()
    command = [
        'cargo', *([] if integrated else ['+1.100.1']), 'build', '--locked', '--offline', '--message-format=json',
        '--target-dir', str(target), '--bin', CORE,
    ]
    if release:
        command.append('--release')
    for name in ((GUARDED,) if integrated else EXAMPLES):
        command.extend(('--example', name))
    result = subprocess.run(
        command, cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True, timeout=120,
        env=dict(os.environ, RUSTUP_AUTO_INSTALL='0', CARGO_NET_OFFLINE='true'),
    )
    if result.returncode:
        raise BuildFailure(result)
    return verify_artifacts(result.stdout, target, integrated=integrated, release=release)
