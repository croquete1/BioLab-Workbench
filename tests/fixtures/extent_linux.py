"""Extensão anónima para o dono descartável do ensaio em Linux."""
from contextlib import contextmanager, ExitStack
import errno
import mmap
import os
import resource
import signal
import stat

from tests.fixtures.echo_storage import INITIAL, SIZE, Extent, deliveries, extent_size
from tests.fixtures.echo_limits import ObservationError, require


def limit_writes(slots: int) -> None:
    total = extent_size(slots)
    # Este teto é irreversível para o processo. Só o dono descartável da
    # reserva o instala, antes de possuir trabalhadores ou de ler respostas.
    require(os.geteuid() != 0 and os.uname().machine == "x86_64")
    previous = resource.getrlimit(resource.RLIMIT_FSIZE)
    require(all(v == resource.RLIM_INFINITY or v >= total for v in previous))
    signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
    resource.setrlimit(resource.RLIMIT_FSIZE, (total, total))
    require(resource.getrlimit(resource.RLIMIT_FSIZE) == (total, total))


def _verify(descriptor: int, total: int) -> tuple[int, int]:
    info = os.fstat(descriptor)
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 0)
    require(info.st_size == total and info.st_blocks * 512 == total)
    require(not os.get_inheritable(descriptor))
    return info.st_dev, info.st_ino


@contextmanager
def mapped(slots: int):
    total = extent_size(slots)
    require(resource.getrlimit(resource.RLIMIT_FSIZE) == (total, total))
    require(SIZE % mmap.ALLOCATIONGRANULARITY == 0)
    with ExitStack() as cleanup:
        raw = os.open(".", os.O_TMPFILE | os.O_EXCL | os.O_RDWR | os.O_CLOEXEC, 0o600)
        try:
            os.posix_fallocate(raw, 0, total)
            require(os.pwrite(raw, INITIAL * slots, 0) == total)
            os.fsync(raw)
            identity = _verify(raw, total)
            try:
                os.pwrite(raw, b"*", total)
            except OSError as error:
                require(error.errno == errno.EFBIG)
            else:
                raise ObservationError("growth not refused")
            # O descritor O_PATH conserva só a referência para fstat. A vista
            # não duplica o descritor de escrita nem o entrega ao filho.
            observer = os.open(f"/proc/self/fd/{raw}", os.O_PATH | os.O_CLOEXEC)
            cleanup.callback(os.close, observer)
            require(_verify(observer, total) == identity)
            views = [
                cleanup.enter_context(mmap.mmap(
                    raw, SIZE, flags=mmap.MAP_SHARED, prot=mmap.PROT_WRITE | mmap.PROT_READ,
                    offset=index * SIZE, trackfd=False,
                ))
                for index in range(slots)
            ]
        finally:
            os.close(raw)
        if slots > 1:
            # Processo exclusivo para esta única reserva agregada.
            resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
            require(resource.getrlimit(resource.RLIMIT_FSIZE) == (0, 0))

        def write(index: int, data: bytes) -> None:
            view = views[index]
            view[:len(data)] = data
            view.flush()
            require(_verify(observer, total) == identity)

        def allocated() -> Extent:
            require(_verify(observer, total) == identity)
            return Extent(*identity, os.fstat(observer).st_blocks * 512)

        with deliveries(slots, lambda i: views[i][:], write) as group:
            yield group, allocated
            require(allocated().size == total)
