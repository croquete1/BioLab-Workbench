"""Publicação explícita em ficheiro novo, sem truncar entradas ou resultados prévios."""
from contextlib import ExitStack, contextmanager
import os
import re
import secrets
from pathlib import Path
import stat
import tempfile
import sys

if __package__:
    from .output_quota import MAX_BYTES, Reservation, reserve
    from .output_ledger import binding, configured_binding
    from .cli_exit import report_error, write_complete, write_output
else:
    from output_quota import MAX_BYTES, Reservation, reserve
    from output_ledger import binding, configured_binding
    from cli_exit import report_error, write_complete, write_output


def _check_file(path, original, links, size=None):
    current = path.lstat()
    if (not original.st_ino or not stat.S_ISREG(current.st_mode)
            or getattr(current, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not os.path.samestat(original, current)
            or current.st_nlink != links
            or (size is not None and current.st_size != size)):
        raise OSError('Identidade, ligações ou tamanho do ficheiro não confirmados.')


def _owned_content(path, original, links, payload, *, partial=False, reservation=None):
    """Só remover o objeto inicial com conteúdo próprio, mesmo após uma falha."""
    _check_file(path, original, links, None if partial else len(payload))
    flags = os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0)
    fd = os.open(path, flags | getattr(os, 'O_NONBLOCK', 0))
    try:
        info = os.fstat(fd)
        if (not os.path.samestat(info, original) or not stat.S_ISREG(info.st_mode)
                or info.st_nlink != links or not 0 <= info.st_size <= len(payload)
                or (not partial and info.st_size != len(payload))):
            raise OSError("Objeto de publicação alterado.")
        offset = 0
        while offset < info.st_size:
            chunk = os.read(fd, min(65536, info.st_size - offset))
            if not chunk or not payload.startswith(chunk, offset):
                raise OSError("Conteúdo de publicação alterado.")
            offset += len(chunk)
        if os.read(fd, 1):
            raise OSError("Fim de publicação não confirmado.")
        if reservation is not None:
            reservation.verify(fd)
        _check_file(path, original, links, offset)
    finally:
        os.close(fd)


def _reserved(path):
    if os.name != 'nt':
        return False
    if path.drive.startswith(chr(92) * 2):
        return True
    if sys.version_info >= (3, 13):
        return os.path.isreserved(path)
    return path.is_reserved() or any(":" in part for part in path.parts if part != path.anchor)


def publish_new(payload, destination):
    """Publicar bytes completos por hard link exclusivo no filesystem local.

    O diretório deve ser estável e de confiança. Não é uma garantia contra
    substituição concorrente do diretório ou alterações posteriores ao ficheiro.
    Sem suporte a hard links, falhar em vez de usar uma escrita que substitua.
    fsync do ficheiro não garante persistência da entrada de diretório após
    corte de energia. Uma interrupção abrupta pode deixar o temporário próprio.
    """
    destination = Path(destination)
    if (not destination.name or destination.name in ('.', '..')
            or _reserved(destination)):
        raise ValueError('Destino inválido.')
    destination = destination.absolute()
    domain = binding(destination)
    for ancestor in reversed(destination.parent.parents):
        _directory(ancestor)
    parent = _directory(destination.parent)
    # Não resolver o último componente (pode ser um symlink existente).
    # A publicação exclusiva abaixo também recusa symlinks pendentes.
    # Só a ausência confirmada permite preparar a publicação. lexists
    # também devolve False para certos erros de acesso e de leitura.
    try:
        destination.lstat()
    except FileNotFoundError:
        pass
    else:
        raise FileExistsError('O destino já existe.')
    if type(payload) is not bytes:
        raise ValueError("Conteúdo de publicação inválido.")
    with reserve(len(payload), destination.parent) as reservation:
        count = domain.debit(reservation.charge) if domain else 0
        _publish_reserved(payload, destination, parent, reservation, domain, count)


def _directory(path, expected=None):
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode) or not info.st_ino
            or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or (expected is not None and not os.path.samestat(info, expected))):
        raise OSError("Pasta de publicação não confirmada.")
    return info


def _publish_reserved(payload, destination, parent, reservation, domain, count,
                      *, before_link=None, writer=None):
    _directory(destination.parent, parent)
    temporary = None
    linked = False
    try:
        # O pacote de fontes conserva os nomes de preparação no diretório novo.
        if writer is not None:
            staging = destination.with_name(destination.name + '.parcial').open('xb', buffering=0)
        else:
            staging = tempfile.NamedTemporaryFile(mode='wb', prefix='.biolab-output-',
                                                  suffix='.tmp', dir=destination.parent,
                                                  delete=False)
        with staging as stream:
            original = os.fstat(stream.fileno())
            temporary = Path(stream.name)
            _directory(destination.parent, parent)
            _check_file(temporary, original, 1, 0)
            reservation.prepare(stream.fileno())
            (writer or write_complete)(stream, payload)
            reservation.verify(stream.fileno())
            os.fsync(stream.fileno())
            reservation.verify(stream.fileno())
        # Não usar replace/rename: poderiam sobrescrever uma entrada surgida
        # depois da verificação preliminar. A criação do link é exclusiva.
        _directory(destination.parent, parent)
        if reservation.measure(destination.parent, temporary.name) > reservation.previous:
            raise OSError("Resíduos sem reserva de publicação.")
        _directory(destination.parent, parent)
        _owned_content(temporary, original, 1, payload, reservation=reservation)
        _directory(destination.parent, parent)
        if domain:
            domain.confirm(count)
            if binding(destination) != domain:
                raise OSError("Perfil de publicação alterado.")
            _directory(destination.parent, parent)
            _check_file(temporary, original, 1, len(payload))
        if before_link:
            before_link(temporary)
            _directory(destination.parent, parent)
            _check_file(temporary, original, 1, len(payload))
        os.link(temporary, destination)
        _directory(destination.parent, parent)
        _check_file(destination, original, 2, len(payload))
        linked = True
    finally:
        if temporary is not None:
            # Remover apenas o temporário criado por esta invocação. Se a
            # limpeza falhar após a publicação, reportar falha, sem apagar o
            # destino completo que já pode estar a ser usado.
            _directory(destination.parent, parent)
            _owned_content(temporary, original, 2 if linked else 1, payload, partial=not linked)
            _directory(destination.parent, parent)
            temporary.unlink()
    _directory(destination.parent, parent)
    _owned_content(destination, original, 1, payload, reservation=reservation)
    return original


@contextmanager
def output_batch(folder, limits, *, rollback, writer=None):
    with _batch(folder, limits, rollback=rollback, writer=writer) as (publish_member, _):
        yield publish_member


@contextmanager
def temporary_inputs(files: dict[str, bytes]):
    """Entradas sintéticas privadas. Nunca seguir TMP numa instalação protegida."""
    if type(files) is not dict or files.keys() not in (
            {"previous", "current"}, {"previous.json", "current.json"},
            {"input", "previous", "current"}, {"d", "q", "r"}):
        raise ValueError("Conjunto de entradas inválido.")
    if any(type(data) is not bytes for data in files.values()):
        raise ValueError("Entrada inválida.")
    domain = configured_binding()
    root = domain.installation.root if domain else Path(tempfile.gettempdir()).resolve(strict=True)
    folder = root / ("benchmark-" + secrets.token_hex(16))
    limits = {name: len(data) for name, data in files.items()}
    with _batch(folder, limits, rollback=True, disposable=True) as (publish_member, check):
        for name, data in files.items():
            publish_member(name, data)
        check()
        yield folder


@contextmanager
def _batch(folder, limits, *, rollback, writer=None, disposable=False):
    """Reservar a pasta e todos os membros antes do primeiro efeito."""
    limits = dict(limits)
    folder = Path(folder).absolute()
    if (not folder.name or ".." in folder.parts or _reserved(folder)
            or not 1 <= len(limits) <= 4 or any(type(n) is not str for n in limits)
            or len({n.lower() for n in limits}) != len(limits)
            or any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,254}", n)
                   or _reserved(Path(n)) or n.endswith(".") for n in limits)):
        raise ValueError("Lote inválido.")
    if any(type(size) is not int or not 0 <= size <= MAX_BYTES for size in limits.values()):
        raise OSError("Dimensão fora da quota de publicação.")
    domain = binding(folder)
    for ancestor in reversed(folder.parent.parents):
        _directory(ancestor)
    parent = _directory(folder.parent)
    try:
        folder.lstat()
    except FileNotFoundError:
        pass
    else:
        raise FileExistsError("Pasta existente.")
    with ExitStack() as stack:
        directory = stack.enter_context(reserve(0, folder.parent))
        charge = directory.charge
        for limit in limits.values():
            charge += stack.enter_context(reserve(limit)).charge
        count = domain.debit(charge) if domain else 0
        _directory(folder.parent, parent)
        folder.mkdir(mode=0o700)
        identity = _directory(folder)
        created = {}
        active = True

        def check(temporary=None):
            _directory(folder.parent, parent)
            _directory(folder, identity)
            if domain:
                domain.confirm(count)
                if binding(folder) != domain:
                    raise OSError("Perfil alterado.")
            if directory.measure(folder.parent) > directory.previous:
                raise OSError("Ocupação alterada.")
            expected = {path.name for path in created}
            if temporary is not None:
                expected.add(temporary.name)
            with os.scandir(folder) as entries:
                for entry in entries:
                    if entry.name not in expected:
                        raise OSError("Entrada inesperada no lote.")
                    expected.remove(entry.name)
            if expected:
                raise OSError("Lote incompleto.")
            _directory(folder, identity)
            for path, (original, data) in created.items():
                _owned_content(path, original, 1, data, reservation=Reservation(len(data)))

        def publish_member(name, data):
            path = folder / name
            if (not active or name not in limits or path in created or type(data) is not bytes
                    or len(data) > limits[name]):
                raise ValueError("Membro fora do plano.")
            check()
            original = _publish_reserved(data, path, identity, Reservation(len(data)),
                                         None, 0, before_link=check, writer=writer)
            created[path] = (original, data)
            return original

        def cleanup():
            complete = True
            for path, (original, data) in reversed(created.items()):
                try:
                    _directory(folder.parent, parent)
                    _directory(folder, identity)
                    _owned_content(path, original, 1, data)
                    _directory(folder, identity)
                    path.unlink()
                except OSError:
                    complete = False
            try:
                _directory(folder.parent, parent)
                _directory(folder, identity)
                folder.rmdir()
                _directory(folder.parent, parent)
            except OSError:
                return False
            try:
                folder.lstat()
            except FileNotFoundError:
                return complete
            except OSError:
                return False
            return False

        try:
            yield publish_member, check
            check()
        except BaseException:
            if rollback:
                cleanup()
            raise
        else:
            if disposable and not cleanup():
                raise OSError("Limpeza das entradas não confirmada.")
        finally:
            active = False


def publish(payload, destination=None):
    """Manter stdout compatível; quando selecionado, escrever só no destino."""
    if destination is None:
        return write_output(payload)
    try:
        publish_new(payload, destination)
    except FileExistsError:
        return report_error('Destino existente; nenhum ficheiro substituído.', 1)
    except (OSError, ValueError):
        return report_error('Falha de publicação ou limpeza; verificar o destino e temporário.', 1)
    return 0
