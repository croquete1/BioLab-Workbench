"""Equivalencia da deteccao de enderecos em texto editorial sintetico."""
import itertools
import random
import re
import unittest

from scripts.check_roadmap import contains_address, require_plain_field

# Oraculo historico: mesma gramatica antes da separacao do dominio e parte local.
PREVIOUS = re.compile(
    r'(?:\b(?:https?|ftp)://\S+|\bwww\.[\w.-]+|\bmailto:\S+'
    r'|(?<![\w.+-])[\w.+-][\w.!#%&+/?=^-]*@[\w-]+(?:\.[\w-]+)+)',
    re.IGNORECASE,
)


class RoadmapAddressSearchTests(unittest.TestCase):
    def assert_equivalent(self, value):
        self.assertEqual(contains_address(value), bool(PREVIOUS.search(value)), repr(value))

    def test_short_prefixes_exhaustively(self):
        # Enumerar fronteiras da parte local; inclui varias arrobas e pontuacao.
        for length in range(6):
            for run in itertools.product('a0!#.+-@ :', repeat=length):
                prefix = ''.join(run)
                self.assert_equivalent(prefix)
                self.assert_equivalent(prefix + '@a.b')

    def test_unicode_and_mixed_domains_differential(self):
        rng = random.Random(277)
        alphabet = 'ab09A!#%&+/?=^-._@;:\u0130\u0131\u00e9\u0301\u203f\u200d\U0001f600 '
        suffixes = ('@example.invalid', ' @a.b', ' https://x.invalid',
                    ' ma\u0130lto:a@b.c', '@-.-', 'x@abc.', '@\u00e9._', '@x..y')
        for index in range(12_000):
            value = ''.join(rng.choices(alphabet, k=rng.randrange(80)))
            if index % 4 == 0:
                value += rng.choice(suffixes)
            self.assert_equivalent(value)

    def test_long_punctuation_without_address_is_plain_text(self):
        # A referencia historica era quadratica nesta prosa valida. Nao impor
        # limites de tempo dependentes da maquina nem reduzir o limite aceite.
        value = 'a!' * 4_000 + 'sem endereco'
        self.assert_equivalent(value)
        require_plain_field(value, 'Campo sintetico')
        self.assert_equivalent(value + ' @dominio.invalido')
        self.assert_equivalent(value + '@dominio.invalido')
        with self.assertRaisesRegex(ValueError, 'cont\u00e9m um endere\u00e7o'):
            require_plain_field(value + '@dominio.invalido', 'Campo sintetico')

    def test_web_address_case_and_boundaries_preserved(self):
        for value in ('HTTPS://x.invalid', 'ftp://x', 'WWW.x.invalid',
                      'ma\u0131lto:user', 'prefixhttps://x.invalid',
                      'x@abc.', '!@a.b', 'x!@a.b', 'x@a.b@c.d',
                      'x\u0301@a.b', '\U0001f600@a.b', 'x@\u00e9._'):
            with self.subTest(value=value):
                self.assert_equivalent(value)
