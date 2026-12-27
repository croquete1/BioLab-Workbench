"""A reserva pertence sempre ao supervisor de teste e nunca ao produtor."""
from collections.abc import Callable, Iterator
from contextlib import contextmanager, ExitStack
from pathlib import Path
import sys
import threading
import time

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tests.fixtures.echo_frame import MAX_PAYLOAD_BYTES as SIZE
from tests.fixtures.echo_limits import ObservationError, read_control, require

MAX_SLOTS = 32
Transfer = Callable[[bytes], bytes]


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


@contextmanager
def reserve(count: int) -> Iterator[tuple[Transfer, ...]]:
    require(type(count) is int and 1 <= count <= MAX_SLOTS)
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    module = Path(__file__).resolve()
    entry = Path(sys.argv[0]).resolve()
    require(entry in (module, module.with_name("echo_probe.py"), module.with_name("echo_loss.py")))
    if sys.platform == "linux":
        from tests.fixtures.extent_linux import limit_writes, mapped
        limit_writes()
    elif sys.platform == "win32":
        from tests.fixtures.extent_windows import mapped
    else:
        raise ObservationError("missing storage support")
    with ExitStack() as stack:
        yield tuple(stack.enter_context(mapped()) for _ in range(count))


def _refused(call: Callable[[], object]) -> None:
    try:
        call()
    except ObservationError:
        return
    raise ObservationError("expected refusal missing")


def _exercise() -> None:
    from concurrent.futures import ThreadPoolExecutor

    for count in (0, MAX_SLOTS + 1):
        try:
            with reserve(count):
                raise RuntimeError("invalid batch")
        except ObservationError:
            pass
    with reserve(MAX_SLOTS) as batch:
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(_refused, lambda: batch[0](b"foreign")).result(timeout=3)
        for index, checked in enumerate(batch):
            data = bytes([index]) * SIZE
            require(checked(data) == data)
            _refused(lambda: checked(data))
    with reserve(2) as (unused, excess):
        _refused(lambda: excess(bytes(SIZE + 1)))
        _refused(lambda: excess(b"short"))
    _refused(lambda: unused(b"after-close"))


def _hold() -> None:
    with reserve(MAX_SLOTS) as batch:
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
        if sys.argv[1:] == ["check"]:
            _exercise()
        elif sys.argv[1:] == ["fail"]:
            with reserve(3) as (first, second, _):
                require(first(b"valid") == b"valid")
                second(bytes(SIZE + 1))
        elif sys.argv[1:] == ["hold"]:
            _hold()
        else:
            raise SystemExit(64)
    except (OSError, ValueError, RuntimeError):
        raise SystemExit(24) from None
