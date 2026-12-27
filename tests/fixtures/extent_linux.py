"""Extensão anónima para o dono descartável do ensaio em Linux."""
from contextlib import contextmanager, ExitStack
import errno
import mmap
import os
import resource
import signal
import stat

from tests.fixtures.echo_storage import SIZE, single_delivery
from tests.fixtures.echo_limits import ObservationError, require


def limit_writes() -> None:
    # Este teto é irreversível para o processo. Só o dono descartável da
    # reserva o instala, antes de possuir trabalhadores ou de ler respostas.
    require(os.geteuid() != 0 and os.uname().machine == "x86_64")
    previous = resource.getrlimit(resource.RLIMIT_FSIZE)
    require(all(v == resource.RLIM_INFINITY or v >= SIZE for v in previous))
    signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
    resource.setrlimit(resource.RLIMIT_FSIZE, (SIZE, SIZE))
    require(resource.getrlimit(resource.RLIMIT_FSIZE) == (SIZE, SIZE))


def _verify(descriptor: int) -> tuple[int, int]:
    info = os.fstat(descriptor)
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 0)
    require(info.st_size == SIZE and info.st_blocks * 512 == SIZE)
    require(not os.get_inheritable(descriptor))
    return info.st_dev, info.st_ino


@contextmanager
def mapped():
    require(resource.getrlimit(resource.RLIMIT_FSIZE) == (SIZE, SIZE))
    with ExitStack() as cleanup:
        raw = os.open(".", os.O_TMPFILE | os.O_EXCL | os.O_RDWR | os.O_CLOEXEC, 0o600)
        try:
            os.posix_fallocate(raw, 0, SIZE)
            initial = b"\xA5" * SIZE
            require(os.pwrite(raw, initial, 0) == SIZE)
            os.fsync(raw)
            identity = _verify(raw)
            try:
                os.pwrite(raw, b"*", SIZE)
            except OSError as error:
                require(error.errno == errno.EFBIG)
            else:
                raise ObservationError("growth not refused")
            # O descritor O_PATH conserva só a referência para fstat. A vista
            # não duplica o descritor de escrita nem o entrega ao filho.
            observer = os.open(f"/proc/self/fd/{raw}", os.O_PATH | os.O_CLOEXEC)
            cleanup.callback(os.close, observer)
            require(_verify(observer) == identity)
            view = cleanup.enter_context(mmap.mmap(
                raw, SIZE, flags=mmap.MAP_SHARED, prot=mmap.PROT_WRITE | mmap.PROT_READ,
                trackfd=False,
            ))
        finally:
            os.close(raw)
        require(view[:] == initial)
        def transfer(data: bytes) -> bytes:
            view[:len(data)] = data
            view.flush()
            require(_verify(observer) == identity)
            return view[:len(data)]

        with single_delivery(transfer) as send:
            yield send
            require(_verify(observer) == identity)
