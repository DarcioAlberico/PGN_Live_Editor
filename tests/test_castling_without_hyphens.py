"""O roque que o tradutor automatico escreve sem os tracos: `OO`, `OOO`, `OO-O`."""

from __future__ import annotations

import unittest

import _isolation  # noqa: F401
import chess

from pgn_live_editor.core.normalizer import LiveTextNormalizer
from pgn_live_editor.core.parser import TolerantParser, iter_moves
from pgn_live_editor.core.tokenizer import PGNTokenizer

BOTH_SIDES = "r3k2r/pppqpppp/2n5/8/8/2N5/PPPQPPPP/R3K2R w KQkq - 0 1"
#: O rei preto na coluna d: o roque grande das brancas da xeque.
LONG_WITH_CHECK = "3k4/8/8/8/8/8/8/R3K3 w Q - 0 1"


def parse(text: str, fen: str = chess.STARTING_FEN, locale: str = "en"):
    normalized = LiveTextNormalizer(locale=locale).normalize_with_mapping(text)
    return TolerantParser(locale=locale).parse(PGNTokenizer().tokenize(normalized), fen)


def played(game) -> list[str]:
    return [move.san for move in iter_moves(game.moves)]


def rejected(game) -> list[str]:
    return [issue.raw_text for issue in game.issues if issue.code == "UNRECOGNIZED_MOVE"]


class CastlingWithoutHyphensTest(unittest.TestCase):
    def test_short_castling_is_played_and_the_game_goes_on(self) -> None:
        for number in ("4.OO", "4. OO"):
            game = parse(f"1.e4 e5 2.Nf3 Nc6 3.Bb5 Nf6 {number} Nxe4 5.d4 Nd6")
            self.assertEqual(played(game)[6:], ["O-O", "Nxe4", "d4", "Nd6"])
            self.assertEqual(rejected(game), [])

    def test_long_castling_is_not_read_as_the_short_one(self) -> None:
        for long in ("OOO", "OO-O", "O-OO"):
            with self.subTest(long):
                game = parse(f"1.{long} OO 2.Kb1", BOTH_SIDES)
                self.assertEqual(played(game), ["O-O-O", "O-O", "Kb1"])

    def test_signs_glued_to_the_castling_are_kept(self) -> None:
        self.assertEqual(played(parse("1.OOO+", LONG_WITH_CHECK)), ["O-O-O+"])
        self.assertEqual(played(parse("1.OO! OOO?!", BOTH_SIDES)), ["O-O", "O-O-O"])
        self.assertEqual(played(parse("1.e4 (1.OO) 1...OO", BOTH_SIDES)), ["e4", "O-O", "O-O"])

    def test_portuguese_book_reads_it_too(self) -> None:
        game = parse("1.OO OOO 2.Rh1", BOTH_SIDES, locale="pt")
        self.assertEqual(played(game)[:2], ["O-O", "O-O-O"])

    def test_the_marked_move_covers_what_the_book_wrote(self) -> None:
        text = "1.OO OOO 2.Kh1"
        castling, long, king = iter_moves(parse(text, BOTH_SIDES).moves)
        spans = [text[move.san_start_index : move.san_end_index] for move in (castling, long, king)]
        self.assertEqual(spans, ["OO", "OOO", "Kh1"])

    def test_other_letters_o_stay_as_they_are(self) -> None:
        normalizer = LiveTextNormalizer()
        for text in ("{OO e OOO}", "COOP", "ZOO", "OOOO", "oo", "Oo", "OO7", "X-OO", "OO-X", "O"):
            with self.subTest(text):
                self.assertEqual(normalizer.normalize(text), text)


if __name__ == "__main__":
    unittest.main()
