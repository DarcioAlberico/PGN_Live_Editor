"""De que lance sai a variante, quando o numero impresso no livro nao e o do tabuleiro."""

from __future__ import annotations

import unittest

import _isolation  # noqa: F401
import chess

from pgn_live_editor.core.normalizer import LiveTextNormalizer
from pgn_live_editor.core.parser import TolerantParser, iter_moves
from pgn_live_editor.core.tokenizer import PGNTokenizer

#: Final de um diagrama lido do PDF: a FEN conta do lance 1 e o livro imprime 62.
ENDGAME = "8/8/3k4/3p1p2/3P1P2/3K2P1/7b/8 w - - 0 1"


def parse(text: str, fen: str = chess.STARTING_FEN):
    normalized = LiveTextNormalizer(locale="en").normalize_with_mapping(text)
    return TolerantParser(locale="en").parse(PGNTokenizer().tokenize(normalized), fen)


def rejected(game) -> list[str]:
    return [issue.raw_text for issue in game.issues if issue.code == "UNRECOGNIZED_MOVE"]


def owner_of_the_variation(game) -> tuple[str, bool]:
    """(o lance a que a primeira variante se prende, a variante parte de depois dele?)."""
    return next((move.san, move.variations[0].anchor_after) for move in iter_moves(game.moves) if move.variations)


class PrintedNumberFromADiagramTests(unittest.TestCase):
    def test_the_variation_replaces_the_move_the_book_numbers(self):
        game = parse("62.Ke3 Bxg3 63.Kf3 Bh2 (62...Ke6 63.Kf3 Kf6 64.Kg2) 64.Kg2 Bxf4", ENDGAME)
        self.assertEqual([], rejected(game))
        self.assertEqual(("Ke3", True), owner_of_the_variation(game))

    def test_the_variation_of_white_is_found_too(self):
        # A linha joga dos dois lados do lance 63; so o numero diz de qual.
        game = parse("62.Ke3 Ke6 63.Kf3 Ke7 (63.Kf2 Kd6 64.Kg2) 64.Kf2 Ke6", ENDGAME)
        self.assertEqual([], rejected(game))
        self.assertEqual(("Ke6", True), owner_of_the_variation(game))

    def test_a_line_from_move_one_is_still_a_citation(self):
        # A posicao inicial numera do 1: o deslocamento da partida nao vale para ela.
        text = "62.Ke3 Ke6 (1.e4 e5 2.Nf3 Nc6 3.Bb5 a6) 63.Kf3 Kd6"
        game = parse(text, ENDGAME)
        self.assertEqual([], rejected(game))
        self.assertEqual([], [move.san for move in game.moves if move.variations])

    def test_a_line_of_the_game_that_also_fits_the_initial_position_stays_a_variation(self):
        # Quase a posicao inicial (`h6` ja jogado): a linha e da partida, pelo numero 12.
        fen = "rnbqkbnr/ppppppp1/7p/8/8/7P/PPPPPPP1/RNBQKBNR w KQkq - 0 1"
        game = parse("12.Nf3 Nc6 (12.Nc3 Nf6 13.d4 d5 14.Bf4 h6) 13.e4 e5", fen)
        self.assertEqual(("Nf3", False), owner_of_the_variation(game))


if __name__ == "__main__":
    unittest.main()
