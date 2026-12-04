"""A fila de espera de `move_tree.pgn_line` (R-905).

O escritor de PGN nao pode entregar variante que o leitor nao consiga jogar,
entao `pgn_line` adia as que nao saem da posicao antes do lance. A **ordem**
dessa fila decide qual delas continua a linha quando a linha acaba -- a
primeira -- e quais viram alternativa a essa. Ordenar a fila pela ancoragem,
em vez de pela ordem do texto, muda o PGN.

Nada mais segura essa ordem: o corpus inteiro sai igual com a fila trocada,
porque so um lance nao reconhecido guardando variante cheia dos dois tipos, a
`anchor_after` primeiro, mostra a diferenca.
"""

from __future__ import annotations

import unittest

import _isolation  # noqa: F401

from pgn_live_editor.core.move_tree import pgn_line
from pgn_live_editor.core.normalizer import LiveTextNormalizer
from pgn_live_editor.core.parser import GameAST, TolerantParser, Variation
from pgn_live_editor.core.tokenizer import PGNTokenizer


def parse(text: str) -> GameAST:
    normalized = LiveTextNormalizer(locale="en").normalize_with_mapping(text)
    return TolerantParser(locale="en").parse(PGNTokenizer().tokenize(normalized))


def variation(text: str, *, anchor_after: bool) -> Variation:
    return Variation(parse(text).moves, anchor_after=anchor_after)


class PgnLineQueueTests(unittest.TestCase):
    def test_the_variations_of_an_unrecognized_move_keep_the_order_of_the_text(self):
        ast = parse("1. e4 e5 2. Rxz4 Nc6 1-0")
        unrecognized = ast.moves[2]
        self.assertFalse(unrecognized.is_valid)
        # A `anchor_after` primeiro, que e o caso em que ordenar pela ancoragem
        # mudaria a saida.
        unrecognized.variations = [
            variation("1. d4 d5 *", anchor_after=True),
            variation("1. c4 c5 *", anchor_after=False),
        ]

        by_move = {move.san: alternatives for move, alternatives in pgn_line(ast.moves)}

        self.assertEqual([], by_move["Rxz4"], "lance nao reconhecido nao leva alternativa")
        self.assertEqual(["d4", "c4"], [line[0].san for line in by_move["Nc6"]])
