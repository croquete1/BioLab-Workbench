"""Publicação de lotes fixos, sem destinos ou entradas do cliente."""
import os
from pathlib import Path

from . import hardware_startup, output_ledger, output_quota, queue_startup, workspace_output
from .output_ledger import _require

FOLDER = "workspace-demo"


def plan() -> dict[str, bytes]:
    from . import workspace_package as package
    members = package.contents()
    archive = package.build_package()
    package.verify_checkout(archive)
    return {
        "caderno-exemplo.json": members["caderno-exemplo.json"],
        "dossier-exemplo.html": members["dossier-exemplo.html"],
        "diagnostico-exemplo.json": package.example_diagnostic(),
        "caderno-portatil.zip": archive,
    }


def units(files: dict[str, bytes]) -> int:
    return 1 + sum(output_quota.Reservation(len(data)).charge // output_quota.UNIT
                   for data in files.values())


def _inventory(folder: Path, files: dict[str, bytes]) -> dict[str, os.stat_result]:
    found = {}
    with os.scandir(folder) as entries:
        for entry in entries:
            _require(entry.name in files and entry.name not in found)
            # DirEntry em Windows pode omitir o índice do ficheiro.
            found[entry.name] = (folder / entry.name).lstat()
    _require(found.keys() == files.keys())
    return found


FOLDERS = {"workspace": FOLDER, "queue": queue_startup.FOLDER, "hardware": hardware_startup.FOLDER}


def _plan(name: str) -> dict[str, bytes]:
    _require(name in FOLDERS.values())
    if name == hardware_startup.FOLDER:
        return hardware_startup.plan()
    return plan() if name == FOLDER else queue_startup.plan()


def retained(root: Path, used: int, *, required: str | None,
             expected: dict[str, bytes] | None = None) -> None:
    _require(required is None or required in FOLDERS.values())
    total = 0
    for name in FOLDERS.values():
        folder = root / name
        try:
            identity = workspace_output._directory(folder)
        except FileNotFoundError:
            if required == name:
                raise
            continue
        files = _plan(name)
        if name == required and expected is not None:
            _require(files == expected)
        total += units(files)
        _require(used >= total)
        _audit(folder, identity, files)


def _audit(folder: Path, identity: os.stat_result, files: dict[str, bytes]) -> None:
    original = _inventory(folder, files)
    for name, data in files.items():
        path = folder / name
        reservation = output_quota.Reservation(len(data))
        workspace_output._owned_content(path, original[name], 1, data, reservation=reservation)
        # Excluir ficheiros vazios ou sem blocos apesar de um comprimento lógico.
        _require(0 < reservation._occupied(path, original[name]) <= reservation.charge)
    for name, current in _inventory(folder, files).items():
        prior = original[name]
        _require(os.path.samestat(prior, current) and current.st_nlink == 1
                 and current.st_size == prior.st_size and current.st_mtime_ns == prior.st_mtime_ns
                 and current.st_ctime_ns == prior.st_ctime_ns)
    workspace_output._directory(folder, identity)


def publish(domain: output_ledger.Binding | None, name: str) -> None:
    _require(domain is not None)
    installation = domain.installation
    _require(installation.physical and output_ledger.configured_binding() == domain)
    files = _plan(name)
    debit = units(files)
    output_ledger._policy().writer_limits()
    with installation.locked(domain.profile, readonly=True) as (_, _, before):
        _require(before + debit <= output_quota._CAPACITY)
    folder = installation.root / name
    with workspace_output.output_batch(folder, {key: len(data) for key, data in files.items()},
                                       rollback=True) as member:
        for filename, data in files.items():
            member(filename, data)
    # Uma alteração concorrente impede a confirmação. Nunca eliminar o lote
    # publicado nem devolver a dívida após uma observação incerta.
    domain.confirm(debit)
    with installation.locked(domain.profile, readonly=True) as (fd, header, used):
        _require(used == before + debit)
        retained(installation.root, used, required=name, expected=files)
        output_ledger._policy().writer_limits()
        _require(output_ledger.configured_binding() == domain
                 and installation.read(fd, domain.profile, header) == used)
