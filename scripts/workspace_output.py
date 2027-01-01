"""Publicação explícita em ficheiro novo, sem truncar entradas ou resultados prévios."""
import os
from pathlib import Path
import stat
import tempfile
import sys

if __package__:
    from .output_quota import reserve
    from .output_ledger import binding
    from .cli_exit import report_error, write_complete, write_output
else:
    from output_quota import reserve
    from output_ledger import binding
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


def _publish_reserved(payload, destination, parent, reservation, domain, count):
    _directory(destination.parent, parent)
    temporary = None
    linked = False
    try:
        # Nome imprevisível criado exclusivamente na mesma pasta; nenhuma
        # escrita no destino final antes de validar e sincronizar os bytes.
        with tempfile.NamedTemporaryFile(mode='wb', prefix='.biolab-output-',
                                         suffix='.tmp', dir=destination.parent,
                                         delete=False) as stream:
            original = os.fstat(stream.fileno())
            temporary = Path(stream.name)
            _directory(destination.parent, parent)
            _check_file(temporary, original, 1, 0)
            reservation.prepare(stream.fileno())
            write_complete(stream, payload)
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
