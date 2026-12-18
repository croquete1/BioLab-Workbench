"""Provas diferenciais da leitura limitada, sem limiares temporais."""
from io import BytesIO
import random
import unittest

from scripts.local_input import read_bounded


def baseline(stream, limit):
    """Percurso anterior do leitor; conservar as janelas e os diagnósticos."""
    if type(limit) is not int or limit < 0:
        raise ValueError('Limite de leitura inválido.')
    data = BytesIO()
    buffer = bytearray(min(16384, limit + 1))
    size = 0
    while size <= limit:
        window = memoryview(buffer)[:min(len(buffer), limit + 1 - size)]
        count = stream.readinto(window)
        if count is None:
            raise OSError('Leitura incompleta.')
        if type(count) is not int or not 0 <= count <= len(window):
            raise OSError('Contagem de leitura inválida.')
        if count == 0:
            break
        data.write(window[:count])
        size += count
        if count == len(buffer) and len(buffer) < min(65536, limit + 1 - size):
            buffer = bytearray(min(65536, limit + 1 - size))
    return data.getvalue()


class Fragmented:
    def __init__(self, data, fragments):
        self.stream = BytesIO(data)
        self.fragments = fragments
        self.windows = []

    def readinto(self, window):
        maximum = self.fragments[len(self.windows) % len(self.fragments)]
        self.windows.append(len(window))
        return self.stream.readinto(window[:maximum])


class BoundedReaderViewsTests(unittest.TestCase):
    def assert_same(self, data, limit, fragments):
        old, new = (Fragmented(data, fragments) for _ in range(2))
        expected = baseline(old, limit)
        actual = read_bounded(new, limit)
        self.assertIs(type(actual), bytes)
        self.assertEqual(actual, expected)
        self.assertEqual(actual, data[:limit + 1])
        self.assertEqual(old.windows, new.windows)
        self.assertEqual(old.stream.tell(), new.stream.tell())

    def test_limit_and_capacity_boundaries(self):
        for limit in (0, 1, 16_383, 16_384, 65_535, 65_536, 81_920, 131_072):
            for size in {0, max(0, limit - 1), limit, limit + 1, limit + 9}:
                data = (bytes(range(256)) * (size // 256 + 1))[:size]
                for fragments in ((65_536,), (997,), (16_384, 1, 65_536)):
                    with self.subTest(limit=limit, size=size, fragments=fragments):
                        self.assert_same(data, limit, fragments)

    def test_deterministic_random_fragmentation(self):
        rng = random.Random(283)
        for _ in range(100):
            limit = rng.randrange(100_000)
            data = rng.randbytes(rng.randrange(100_000))
            fragments = tuple(rng.randrange(1, 70_000) for _ in range(7))
            self.assert_same(data, limit, fragments)

    def test_full_windows_reuse_view_and_growth_replaces_it(self):
        windows = []
        source = BytesIO(b'x' * 81_921)

        class Stream:
            def readinto(self, window):
                windows.append(window)
                fragment = 997 if len(windows) <= 2 else len(window)
                return source.readinto(window[:fragment])

        self.assertEqual(read_bounded(Stream(), 81_920), b'x' * 81_921)
        self.assertIs(windows[0], windows[1])
        self.assertIs(windows[1], windows[2])
        self.assertIsNot(windows[2].obj, windows[3].obj)
        self.assertEqual([len(window) for window in windows],
                         [16_384, 16_384, 16_384, 63_543])

    def test_invalid_counts_after_growth_never_return_prefix(self):
        for invalid in (None, True, False, -1, 65_537, 1.0, '1'):
            for reader in (baseline, read_bounded):
                calls = []

                class Stream:
                    def readinto(self, window):
                        calls.append(len(window))
                        if len(calls) == 1:
                            window[:] = b'x' * len(window)
                            return len(window)
                        return invalid

                with self.subTest(invalid=invalid, reader=reader.__name__):
                    message = 'Leitura incompleta.' if invalid is None else 'Contagem de leitura inválida.'
                    with self.assertRaisesRegex(OSError, message):
                        reader(Stream(), 131_072)
                    self.assertEqual(calls, [16_384, 65_536])

    def test_eof_required_at_exact_limit_but_not_overflow(self):
        for extra in (False, True):
            for reader in (baseline, read_bounded):
                calls = []
                source = BytesIO(b'x' * (4 + int(extra)))

                class Stream:
                    def readinto(self, window):
                        calls.append(len(window))
                        return source.readinto(window)

                self.assertEqual(reader(Stream(), 4), b'x' * (4 + int(extra)))
                self.assertEqual(calls, [5] if extra else [5, 1])

    def test_transport_exception_is_preserved(self):
        error = OSError('fixture')
        for reader in (baseline, read_bounded):
            class Stream:
                def readinto(self, window):
                    raise error

            with self.assertRaises(OSError) as caught:
                reader(Stream(), 10)
            self.assertIs(caught.exception, error)
