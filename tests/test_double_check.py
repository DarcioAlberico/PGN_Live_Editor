"""O xeque seguido de "brancas ganham" (`Rd8++-`) e o xeque duplo (`Rb5++`), como os livros os imprimem."""

from __future__ import annotations

import unittest

import _isolation  # noqa: F401

from pgn_live_editor.core.book_import import BookImportOptions, convert_book_text
from pgn_live_editor.core.normalizer import LiveTextNormalizer
from pgn_live_editor.core.parser import TolerantParser
from pgn_live_editor.core.tokenizer import PGNTokenizer

BEFORE = "1. e4 f5 2. exf5 g5 3. "


def parse(text: str, locale: str = "en"):
    normalized = LiveTextNormalizer(locale=locale).normalize_with_mapping(text)
    return TolerantParser(locale=locale).parse(PGNTokenizer().tokenize(normalized))


class CheckAndEvaluationTests(unittest.TestCase):
    def test_the_check_and_white_is_winning(self):
        for written in ("Qh5++-", "Qh5++–", "Qh5+ +-"):
            with self.subTest(written=written):
                game = parse(BEFORE + written)
                self.assertEqual([], [issue.raw_text for issue in game.issues])
                self.assertEqual("Qh5", game.moves[-1].display_san.rstrip("+#"))
                self.assertEqual(["+-"], game.moves[-1].nags)

    def test_the_double_check_alone_is_still_read(self):
        game = parse(BEFORE + "Qh5++")
        self.assertEqual([], game.issues)
        self.assertEqual([], game.moves[-1].nags)

    def test_the_converter_does_not_split_the_double_check(self):
        for written in ("Qh5++", "Qh5++-", "Qh5+", "Qh5#"):
            with self.subTest(written=written):
                text = f"{BEFORE}{written} Kf7"
                self.assertEqual(text, convert_book_text(text, BookImportOptions(locale="en")).text)


if __name__ == "__main__":
    unittest.main()
