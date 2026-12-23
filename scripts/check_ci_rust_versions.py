"""Conferir a seleção efetiva das toolchains fixadas no CI."""
import argparse
from pathlib import Path
import re
import subprocess
import sys
import tomllib

from .cli_exit import exit_cli, report_error, write_complete

ROOT = Path(__file__).resolve().parents[1]
VERSION = re.compile(r'(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)')


def version_tuple(value):
    if not isinstance(value, str) or not VERSION.fullmatch(value):
        raise ValueError('Versão Rust estável exata obrigatória.')
    return tuple(map(int, value.split('.')))


def check_versions(current, intermediate, minimum, *, root=ROOT, run=subprocess.run):
    versions = (current, intermediate, minimum)
    if not version_tuple(current) > version_tuple(intermediate) > version_tuple(minimum):
        raise ValueError('As três toolchains devem ser distintas e decrescentes.')
    with (root / 'Cargo.toml').open('rb') as source:
        declared = tomllib.load(source)['package']['rust-version']
    with (root / 'rust-toolchain.toml').open('rb') as source:
        channel = tomllib.load(source)['toolchain']['channel']
    if isinstance(declared, str) and re.fullmatch(r'[0-9]+\.[0-9]+', declared):
        declared += '.0'
    if version_tuple(declared) != version_tuple(minimum):
        raise ValueError('Toolchain mínima diferente de Cargo.toml.')
    if channel != current:
        raise ValueError('Toolchain principal diferente de rust-toolchain.toml.')
    # Confirmar os bytes reais, evitando que TextIOWrapper esconda uma escrita curta.
    stream = sys.stdout
    if stream is None:
        raise OSError('Saída do preflight indisponível.')
    binary = getattr(stream, 'buffer', None)
    for version in versions:
        for program in ('rustc', 'cargo'):
            result = run([program, '+' + version, '--version'], cwd=root,
                         capture_output=True, encoding='utf-8', check=True, timeout=30)
            line = result.stdout.strip()
            expected = rf'{program} {re.escape(version)}(?: \([^\r\n()]+\))?'
            if not re.fullmatch(expected, line):
                raise ValueError(f'Versão efetiva inesperada: {program} +{version}.')
            payload = line + '\n'
            if binary is None:
                write_complete(stream, payload)
            else:
                write_complete(binary, payload.encode('utf-8'))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('current')
    parser.add_argument('intermediate')
    parser.add_argument('minimum')
    args = parser.parse_args(argv)
    try:
        check_versions(args.current, args.intermediate, args.minimum)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        return report_error(f'CI Rust: {error}', 1)
    return 0


if __name__ == '__main__':
    exit_cli(main())
