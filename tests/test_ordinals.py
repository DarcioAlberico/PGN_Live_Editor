"""A fila por extenso (`a 7ª fila`, `the 7th rank`) não é lance."""

from __future__ import annotations

import unittest

import _isolation  # noqa: F401

from pgn_live_editor.core.candidates import looks_like_move
from pgn_live_editor.core.normalizer import LiveTextNormalizer
from pgn_live_editor.core.parser import TolerantParser
from pgn_live_editor.core.tokenizer import PGNTokenizer


def parse(text: str, locale: str = "en"):
    normalized = LiveTextNormalizer(locale=locale).normalize_with_mapping(text)
    return TolerantParser(locale=locale).parse(PGNTokenizer().tokenize(normalized))


class OrdinalTests(unittest.TestCase):
    def test_the_rank_in_words_is_no_move(self):
        game = parse("1. e4 e5 invadir a 7ª (2ª) ou a 8ª (1ª) linha", "pt")
        self.assertEqual([], [issue.raw_text for issue in game.issues if issue.code == "UNRECOGNIZED_MOVE"])
        self.assertEqual(2, len(game.moves))

    def test_the_forms_of_the_ordinal(self):
        for token in ("7a", "1o", "2as", "1st", "2nd", "3rd", "7th", "10th"):
            with self.subTest(token=token):
                self.assertFalse(looks_like_move(token))

    def test_a_move_that_begins_with_a_digit_is_still_a_candidate(self):
        for token in ("7a4", "0f6", "4Jf3", "8xd5"):
            with self.subTest(token=token):
                self.assertTrue(looks_like_move(token))


if __name__ == "__main__":
    unittest.main()
