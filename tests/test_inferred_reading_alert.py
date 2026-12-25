"""Fase 99: a leitura tirada dos lances seguintes e aviso, nao nota."""

from __future__ import annotations

import unittest

import _isolation  # noqa: F401
import chess

from pgn_live_editor.core.issues import AUTO_CORRECTED
from pgn_live_editor.core.normalizer import LiveTextNormalizer
from pgn_live_editor.core.parser import TolerantParser
from pgn_live_editor.core.tokenizer import PGNTokenizer


def issues(text: str, start_fen: str = chess.STARTING_FEN) -> list[tuple[str, str, str]]:
    normalized = LiveTextNormalizer().normalize(text)
    ast = TolerantParser(locale="en").parse(PGNTokenizer().tokenize(normalized), start_fen=start_fen)
    return [(issue.code, issue.severity, issue.raw_text) for issue in ast.issues]


class InferredReadingAlertTests(unittest.TestCase):
    def test_the_move_read_from_the_continuation_is_a_warning(self):
        """Era nota: nao contava nas suspeitas, e o lance so ficava amarelo no editor."""
        found = issues("1. e4 e5 2. Nf3 Nc6 3. Bc4 a6 4. Bxc6 dxc6")

        self.assertEqual([(AUTO_CORRECTED, "warning", "Bc4")], found)

    def test_a_tie_broken_by_the_continuation_is_a_warning(self):
        # `PxP` pode ser exd5 ou cxd5; so cxd5 deixa `P-K5` legal dois lances depois.
        fen = "rnbqkbnr/ppp1pppp/8/3p4/2P1P3/8/PP1P1PPP/RNBQKBNR w KQkq - 0 3"

        found = issues("3. PxP QxP 4. P-K5", fen)

        self.assertIn((AUTO_CORRECTED, "warning", "PxP"), found)

    def test_a_correction_read_from_what_is_written_stays_a_note(self):
        self.assertEqual([(AUTO_CORRECTED, "info", "4Jf3")], issues("1. e4 e5 2. 4Jf3"))


if __name__ == "__main__":
    unittest.main()
