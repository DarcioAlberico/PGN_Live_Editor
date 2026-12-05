"""A ordem da alternancia de `re` (`core/patterns.py`), que `descriptive` e `nag_table` usam.

A regra morava duas vezes, em comentario, e nenhum teste a segurava: quem
"simplificasse" `alternation` para escapar antes de ordenar nao veria falha
nenhuma aqui, e o `+/=` de livro voltaria a ser lido como `+=` seguido de `/=`.
"""

from __future__ import annotations

import re
import unittest
from unittest import mock

import _isolation  # noqa: F401

from pgn_live_editor.core import nag_table
from pgn_live_editor.core.descriptive import ENGLISH, PORTUGUESE
from pgn_live_editor.core.nag_table import BOOK_SYMBOL_PATTERN
from pgn_live_editor.core.patterns import alternation


class AlternationTests(unittest.TestCase):
    def test_the_longest_literal_comes_first(self):
        self.assertEqual("TD|T|D", alternation(["T", "TD", "D"]))

    def test_the_literals_are_escaped(self):
        self.assertEqual(r"\+\-", alternation(["+-"]))

    def test_the_order_is_by_the_literal_not_by_the_escaped_form(self):
        # `+/=` tem tres caracteres e `+=` dois, mas escapados sao `\+/=` (quatro)
        # e `\+=` (tres): ordenar depois de escapar mantem a ordem aqui por sorte.
        # `=/∞` (tres caracteres, tres escapados) contra `\+=` (dois, tres) e o
        # caso que separa as duas leituras.
        self.assertEqual(["=/∞", r"\+="], alternation(["+=", "=/∞"]).split("|"))

    def test_a_longer_alternative_wins_the_match(self):
        pattern = re.compile(alternation(["+", "+-"]))

        self.assertEqual("+-", pattern.match("+-").group(0))

    def test_ties_keep_the_order_they_came_in(self):
        self.assertEqual("CD|TD", alternation(["CD", "TD"]))


class RealPatternTests(unittest.TestCase):
    """Os dois usuarios do modulo, pelo que o padrao deles tem de casar."""

    def test_the_queens_rook_file_beats_the_rook_file(self):
        pattern = re.compile(PORTUGUESE.file_pattern)

        self.assertEqual("TD", pattern.match("TD").group(0))

    def test_the_english_kings_knight_file_beats_the_king_file(self):
        pattern = re.compile(ENGLISH.file_pattern)

        self.assertEqual("KN", pattern.match("KN").group(0))

    def test_the_book_advantage_symbol_beats_the_slightly_better_one(self):
        pattern = re.compile(BOOK_SYMBOL_PATTERN)

        self.assertEqual("+/=", pattern.match("+/=").group(0))

    def test_the_nag_pattern_orders_the_glyphs_it_is_given(self):
        """`symbolic_nag_pattern` ordena, em vez de herdar a ordem de `SYMBOLIC_GLYPHS`.

        Hoje nenhum glifo simbolico e prefixo de outro, entao a ordem da tabela
        nao erra e o defeito nao aparece em texto de livro nenhum. O `+` que o
        proprio `nag_table` cita no comentario e o caso que separa as duas
        leituras: com ele na tabela, quem monta a alternancia na ordem recebida
        le "22.a3+-" como "melhor e" e deixa o `-` para tras.
        """
        with mock.patch.object(nag_table, "SYMBOLIC_GLYPHS", ("+", "+-")):
            pattern = re.compile(nag_table.symbolic_nag_pattern())

        self.assertEqual("+-", pattern.search("22.a3+- e as brancas ganham").group(0))


if __name__ == "__main__":
    unittest.main()
