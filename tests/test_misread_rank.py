"""A fila lida como letra: `RfS` por `Rf5`, `Rel` por `Re1`.

Sem digito nenhum, o lance virava palavra de prosa e sumia num comentario, sem
alerta, no editor e na conversao do livro.
"""

from __future__ import annotations

import unittest

import _isolation  # noqa: F401
import chess

from pgn_live_editor.core.book_import import BookImportOptions, convert_book_text
from pgn_live_editor.core.candidates import CandidateResolver, looks_like_move
from pgn_live_editor.core.issues import AUTO_CORRECTED, UNRECOGNIZED_MOVE
from pgn_live_editor.core.normalizer import LiveTextNormalizer
from pgn_live_editor.core.parser import TolerantParser
from pgn_live_editor.core.tokenizer import PGNTokenizer

RUY = "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 5. O-O Be7"


def parse(text: str, locale: str = "en"):
    normalized = LiveTextNormalizer(locale=locale).normalize_with_mapping(text)
    return TolerantParser(locale=locale).parse(PGNTokenizer().tokenize(normalized))


def line(game) -> list[str]:
    return [move.display_san for move in game.moves]


class EditorTests(unittest.TestCase):
    def test_the_letter_s_is_read_as_the_fifth_rank(self):
        game = parse("1. e4 eS 2. Nf3 Nc6 3. BbS a6")
        self.assertEqual(["e4", "e5", "Nf3", "Nc6", "Bb5", "a6"], line(game))
        self.assertEqual(["eS", "BbS"], [i.raw_text for i in game.issues if i.code == AUTO_CORRECTED])

    def test_the_letter_l_after_the_number_is_the_first_rank(self):
        game = parse(f"{RUY} 6. Rel b5 7. Bb3")
        self.assertEqual(["Re1", "b5", "Bb3"], line(game)[-3:])

    def test_the_letter_l_between_two_moves_is_the_first_rank(self):
        game = parse("1. d4 e5 2. Nc3 exd4 3. a3 dxc3 4. h3 cxb2 5. h4 bxa1=Q 6. Nf3 Qbl 7. g3")
        self.assertEqual(["Qb1", "g3"], line(game)[-2:])

    def test_the_move_in_portuguese(self):
        game = parse("1. e4 e5 2. Cf3 Cc6 3. BbS a6 4. Ba4 Cf6 5. O-O Be7 6. Tel b5", "pt")
        self.assertEqual("Re1", line(game)[-2])

    def test_a_reading_that_is_not_legal_gets_an_alert(self):
        game = parse("1. e4 e5 2. RfS Nc6")
        self.assertEqual("RfS", next(i.raw_text for i in game.issues if i.code == UNRECOGNIZED_MOVE))

    def test_a_word_that_is_no_legal_move_stays_prose(self):
        game = parse("1. Tal e4 e5 2. Nf3 Nc6", "pt")
        self.assertEqual([], [i.raw_text for i in game.issues if i.raw_text == "Tal"])
        self.assertEqual("e4", line(game)[0])

    def test_a_word_in_the_middle_of_the_sentence_stays_prose(self):
        # Re1 seria legal aqui: quem segura e a prosa que vem depois.
        game = parse(f"{RUY} 6. d3 h6 Rel is a word here")
        self.assertEqual("h6", line(game)[-1])


class ShapeTests(unittest.TestCase):
    def test_the_shapes_no_word_has(self):
        for token in ("eS", "RfS", "QfS+", "BgS!?", "gxfS", "RedI", "Rxel", "Rel+", "gxfl=Q", "NfgS"):
            with self.subTest(token=token):
                self.assertTrue(looks_like_move(token))

    def test_the_words_of_the_page(self):
        for token in ("Tal", "Del", "Rei", "al", "el", "Bel", "as", "Das", "CS", "US", "eI"):
            with self.subTest(token=token):
                self.assertFalse(looks_like_move(token))

    def test_each_letter_stands_for_its_rank(self):
        board = chess.Board("4k3/8/8/8/8/8/3R4/6K1 w - - 0 1")
        for token, san in (("RdS", "Rd5"), ("Rdl", "Rd1"), ("RdI", "Rd1")):
            with self.subTest(token=token):
                self.assertEqual(san, CandidateResolver("en").resolve(token, board, fuzzy=False)[0].san)

    def test_the_resolver_says_what_it_read(self):
        (best, *_rest) = CandidateResolver("en").resolve("BbS", chess.Board("4k3/8/8/8/8/8/8/4KB2 w - - 0 1"))
        self.assertEqual(("Bb5+", "ocr"), (best.san, best.source))


class ConverterTests(unittest.TestCase):
    def convert(self, text: str, locale: str = "en") -> str:
        return convert_book_text(text, BookImportOptions(locale=locale)).text

    def test_the_numbered_move_stays_in_the_line(self):
        text = "1.e4 e5 2.Nf3 Nc6 3.BbS a6 4.Ba4 Nf6 5.O-O Be7 6.Rel b5 7.Bb3 d6"
        self.assertEqual(text, self.convert(text))

    def test_the_loose_move_stays_in_the_line(self):
        for text in ("1. e4 eS 2. Nf3 Nc6 3. BbS a6", "6. Rel b5", "24.Re3 Rel 25.h3", "24.Re3 Rel"):
            with self.subTest(text=text):
                self.assertEqual(text, self.convert(text))

    def test_the_word_that_opens_the_paragraph_stays_in_the_comment(self):
        self.assertEqual("{Tal} 12.Cf3 b5", self.convert("Tal 12.Cf3 b5", "pt"))

    def test_the_word_after_the_move_stays_in_the_comment(self):
        self.assertEqual("12.Cf3 {Tal lance perde.} 12...b5", self.convert("12.Cf3 Tal lance perde. 12...b5", "pt"))
        self.assertEqual("12.Cf3 {Del texto} 12...b5", self.convert("12.Cf3 Del texto 12...b5", "es"))


if __name__ == "__main__":
    unittest.main()
