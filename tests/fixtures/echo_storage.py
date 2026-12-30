"""A reserva pertence sempre ao supervisor de teste e nunca ao produtor."""
from collections.abc import Callable, Iterator
from contextlib import contextmanager, ExitStack, nullcontext
import os
from pathlib import Path
import sys
import threading
import time
from typing import NamedTuple

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tests.fixtures.echo_frame import MAX_PAYLOAD_BYTES as SIZE
from tests.fixtures.echo_limits import ObservationError, read_control, require

MAX_SLOTS = 32
CAPACITY = MAX_SLOTS * SIZE
INITIAL = b"\xA5" * SIZE
Transfer = Callable[[bytes], bytes]


class Extent(NamedTuple):
    volume: int
    index: int
    size: int


Meter = Callable[[], Extent]


@contextmanager
def single_delivery(transfer: Transfer) -> Iterator[Transfer]:
    # A vista nativa só é válida neste intervalo e no thread do dono.
    owner = threading.current_thread()
    active = True

    def send(data: bytes) -> bytes:
        nonlocal active
        require(active and threading.current_thread() is owner)
        active = False
        require(type(data) is bytes and len(data) <= SIZE)
        result = transfer(data)
        require(type(result) is bytes and result == data)
        return result

    try:
        yield send
    finally:
        active = False


def extent_size(slots: int) -> int:
    require(type(slots) is int and slots in (1, MAX_SLOTS))
    return slots * SIZE


@contextmanager
def deliveries(slots: int, read: Callable[[int], bytes],
               write: Callable[[int, bytes], None]) -> Iterator[tuple[Transfer, ...]]:
    """Selar cada entrega e rever todas as vistas antes de libertar o lote."""
    extent_size(slots)
    original = [INITIAL] * slots

    def current(index: int) -> Transfer:
        def transfer(data: bytes) -> bytes:
            require(read(index) == INITIAL)
            write(index, data)
            original[index] = data + INITIAL[len(data):]
            result = read(index)
            require(result == original[index])
            return result[:len(data)]
        return transfer

    with ExitStack() as stack:
        require(all(read(i) == INITIAL for i in range(slots)))
        yield tuple(stack.enter_context(single_delivery(current(i))) for i in range(slots))
        # Verificar também uma vista já entregue após todas as escritas nas
        # restantes. Um alias entre vistas pode escapar à releitura imediata.
        require(all(read(i) == data for i, data in enumerate(original)))


@contextmanager
def _measured(objects: int, slots: int) -> Iterator[tuple[tuple[Transfer, ...], tuple[Meter, ...]]]:
    total = extent_size(slots)
    require(type(objects) is int and 1 <= objects <= MAX_SLOTS and objects * total <= CAPACITY)
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    module = Path(__file__).resolve()
    entry = Path(sys.argv[0]).resolve()
    require(entry in (module, module.with_name("echo_probe.py"), module.with_name("echo_loss.py")))
    if slots != 1:
        require(entry == module)
    if sys.platform == "linux":
        from tests.fixtures.extent_linux import limit_writes, mapped
        limit_writes(slots)
    elif sys.platform == "win32":
        from tests.fixtures.extent_windows import mapped
    else:
        raise ObservationError("missing storage support")
    with ExitStack() as stack:
        blocks = [stack.enter_context(mapped(slots)) for _ in range(objects)]
        meters = tuple(meter for _, meter in blocks)
        initial = tuple(meter() for meter in meters)
        require(len(set(initial)) == objects and len({row.volume for row in initial}) == 1)
        require(all(row.index and row.size == total for row in initial))
        yield tuple(send for group, _ in blocks for send in group), meters
        require(tuple(meter() for meter in meters) == initial)


@contextmanager
def _reserve(objects: int, slots: int) -> Iterator[tuple[Transfer, ...]]:
    with _measured(objects, slots) as (group, _):
        yield group


def reserve(count: int):
    return _reserve(count, 1)


@contextmanager
def _exclusive_delivery() -> Iterator[None]:
    # O mesmo bloqueio que a fila Rust. A pasta fica fixa durante toda
    # a reserva e as vistas são libertadas antes de devolver o bloqueio.
    require(Path.cwd().name == "delivery")
    if sys.platform == "linux":
        import fcntl
        handle = os.open(".", os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW)
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            require(not os.get_inheritable(handle) and not os.listdir("."))
            yield
        finally:
            os.close(handle)
    elif sys.platform == "win32":
        from tests.fixtures.extent_windows import exclusive_delivery
        with exclusive_delivery():
            yield
    else:
        raise ObservationError("missing storage support")


@contextmanager
def guarded_extent(shared: bool) -> Iterator[tuple[Transfer, Meter]]:
    with _exclusive_delivery() if shared else nullcontext():
        with _measured(1, 1) as ((transfer,), (meter,)):
            yield transfer, meter


@contextmanager
def shared_delivery() -> Iterator[tuple[Transfer, ...]]:
    with guarded_extent(True) as (transfer, _):
        yield (transfer,)


def _batch(grouped: bool):
    return _reserve(1, MAX_SLOTS) if grouped else reserve(MAX_SLOTS)


def _refused(call: Callable[[], object]) -> None:
    try:
        call()
    except ObservationError:
        return
    raise ObservationError("expected refusal missing")


def _exercise(grouped: bool) -> None:
    from concurrent.futures import ThreadPoolExecutor

    for count, slots in ((0, 1), (MAX_SLOTS + 1, 1), (2, MAX_SLOTS), (1, 31), (True, 1)):
        try:
            with _reserve(count, slots):
                raise RuntimeError("invalid batch")
        except ObservationError:
            pass
    with _batch(grouped) as batch:
        require(len(batch) == MAX_SLOTS)
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(_refused, lambda: batch[0](b"foreign")).result(timeout=3)
        for index in reversed(range(MAX_SLOTS)):
            checked = batch[index]
            data = bytes([index]) * SIZE
            require(checked(data) == data)
            _refused(lambda: checked(data))
    _refused(lambda: batch[-1](b"after-close"))
    if grouped:
        return
    with reserve(2) as (unused, excess):
        _refused(lambda: excess(bytes(SIZE + 1)))
        _refused(lambda: excess(b"short"))
    _refused(lambda: unused(b"after-close"))


def _hold(grouped: bool) -> None:
    with _batch(grouped) as batch:
        data = bytes(range(256)) * 256
        require(batch[0](data) == data)
        sys.stdout.buffer.write(b"R")
        sys.stdout.buffer.flush()
        deadline = time.monotonic() + 15
        while read_control(1) is None:
            require(time.monotonic() < deadline)
            time.sleep(0.01)
        raise ObservationError("termination expected")


if __name__ == "__main__":
    try:
        request = sys.argv[1:]
        if request in (["check"], ["batch-check"]):
            _exercise(request == ["batch-check"])
        elif request in (["fail"], ["batch-fail"]):
            with (_batch(True) if request == ["batch-fail"] else reserve(3)) as group:
                require(group[0](b"valid") == b"valid")
                group[-1](bytes(SIZE + 1))
        elif request in (["hold"], ["batch-hold"]):
            _hold(request == ["batch-hold"])
        else:
            raise SystemExit(64)
    except (OSError, ValueError, RuntimeError):
        raise SystemExit(24) from None
