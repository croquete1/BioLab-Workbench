"""Publicação explícita em ficheiro novo, sem truncar entradas ou resultados prévios."""
import os
from pathlib import Path
import stat
import tempfile

if __package__:
    from .cli_exit import report_error, write_complete, write_output
else:
    from cli_exit import report_error, write_complete, write_output


def _check_file(path, original, links, size=None):
    current = path.lstat()
    if (not original.st_ino or not stat.S_ISREG(current.st_mode)
            or getattr(current, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not os.path.samestat(original, current)
            or current.st_nlink != links
            or (size is not None and current.st_size != size)):
        raise OSError('Identidade, ligações ou tamanho do ficheiro não confirmados.')


def publish_new(payload, destination):
    """Publicar bytes completos por hard link exclusivo no filesystem local.

    O diretório deve ser estável e de confiança. Não é uma garantia contra
    substituição concorrente do diretório ou alterações posteriores ao ficheiro.
    Sem suporte a hard links, falhar em vez de usar uma escrita que substitua.
    fsync do ficheiro não garante persistência da entrada de diretório após
    corte de energia. Uma interrupção abrupta pode deixar o temporário próprio.
    """
    destination = Path(destination)
    if not destination.name or destination.name in ('.', '..'):
        raise ValueError('Destino inválido.')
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
            write_complete(stream, payload)
            os.fsync(stream.fileno())
        # Não usar replace/rename: poderiam sobrescrever uma entrada surgida
        # depois da verificação preliminar. A criação do link é exclusiva.
        _check_file(temporary, original, 1, len(payload))
        os.link(temporary, destination)
        _check_file(destination, original, 2, len(payload))
        linked = True
    finally:
        if temporary is not None:
            # Remover apenas o temporário criado por esta invocação. Se a
            # limpeza falhar após a publicação, reportar falha, sem apagar o
            # destino completo que já pode estar a ser usado.
            _check_file(temporary, original, 2 if linked else 1)
            temporary.unlink()
    _check_file(destination, original, 1, len(payload))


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
