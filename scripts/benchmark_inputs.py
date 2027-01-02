"""Entregar a cada medição apenas as entradas sintéticas desse caso."""
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from . import workspace_output
from .local_input import read_regular_file

_prepared = ContextVar("prepared", default=None)


@contextmanager
def prepared(folders: tuple[Path, ...]):
    if _prepared.get() is not None or not folders:
        raise ValueError("Plano de medição inválido.")
    pending = iter(folders)
    token = _prepared.set(pending)
    try:
        yield
        if next(pending, None) is not None:
            raise ValueError("Medições em falta.")
    finally:
        _prepared.reset(token)


@contextmanager
def temporary_inputs(files: dict[str, bytes]):
    pending = _prepared.get()
    if pending is None:
        with workspace_output.temporary_inputs(files) as folder:
            yield folder
        return
    folder = next(pending, None)
    if folder is None:
        raise ValueError("Medição inesperada.")
    for name, data in files.items():
        if read_regular_file(folder / name, len(data)) != data:
            raise ValueError("Entrada de medição divergente.")
    yield folder
