"""O "Aceitar" do lance lido de descritiva escreve descritiva, e nao o SAN (Fase 102).

`P4C` com os dois peoes podendo ir era aceito como `g5`, e o comentario em descritiva
ganhava um lance em SAN no meio. Agora ganha a escrita que so aquele lance satisfaz.
"""

from __future__ import annotations

import random
import unittest

import _isolation  # noqa: F401
import chess
from PyQt6.QtWidgets import QApplication

from pgn_live_editor.core.descriptive import (
    LANGUAGES,
    UNIQUE_READING,
    _writings,
    descriptive_candidates,
    write_descriptive,
)
from pgn_live_editor.core.issues import Candidate
from pgn_live_editor.core.move_reading import read_with_doubt
from pgn_live_editor.core.normalizer import LiveTextNormalizer
from pgn_live_editor.core.parser import TolerantParser
from pgn_live_editor.core.tokenizer import PGNTokenizer
from pgn_live_editor.services.parse_worker import iter_moves

#: `P4C` pode ser `b4` ou `g4`; so `b4` deixa o `BXP` seguinte legal.
TIED_PAWN = "1. P4R P4R 2. C3BR C3BR 3. P4C BXP"


def parse(text: str, locale: str = "pt"):
    normalized = LiveTextNormalizer(locale=locale).normalize_with_mapping(text)
    return TolerantParser(locale=locale).parse(PGNTokenizer().tokenize(normalized))


def board_after(*sans: str, fen: str = chess.STARTING_FEN) -> chess.Board:
    board = chess.Board(fen)
    for san in sans:
        board.push_san(san)
    return board


def board_after_uci(moves: str) -> chess.Board:
    """Posicoes de partidas aleatorias, com o historico: a recaptura e a ala dependem dele."""
    board = chess.Board()
    for uci in moves.split():
        board.push_uci(uci)
    return board


#: Partida aleatoria em que `PxP` le `gxf5` so por ser a recaptura do peao que acabou de andar.
RECAPTURE = "h2h3 b7b5 b1c3 f7f6 c3a4 h7h5 g2g4 f6f5"
#: Daqui saem `PxPC` (`hxg4` ou `fxg4`) e `C2D` (`Nbd7` ou `Nfd7`).
TWO_WAYS = RECAPTURE + " c2c4 b5a4 a1b1 g8f6 b2b3 h8g8 c4c5 g7g6 f2f4 d7d5 h1h2"
#: `PxP` le `dxe6` e `fxe6`: so a casa de saida separa os dois peoes.
SAME_WINGS = (
    "h2h4 g7g5 a2a4 b8a6 g2g3 f7f5 c2c4 b7b5 f2f4 g5f4 g1h3 e7e6 e2e3 d7d5 f1d3 e8f7 a4a5 a6b8 b1a3 f4e3 "
    "h3f4 h7h6 f4h5 b8d7 a1b1 d8e7 h1h3 c7c5 d3e2 h8h7 b2b4 h7g7 b1b2 f5f4 d1a4 g7g4 e2g4 d7e5 e1f1 e5f3 "
    "a3b1 f3g5 h5g7 f4g3 b4c5 f7f6 c4d5 e7c5"
)


class WriterTests(unittest.TestCase):
    def assertReadsOnly(self, text: str | None, board: chess.Board, san: str, locale: str) -> None:
        self.assertIsNotNone(text)
        found = descriptive_candidates(text or "", board, locale)
        self.assertEqual([san], [candidate.san for candidate in found], text)

    def test_the_pawn_gets_the_wing_of_its_file(self):
        board = board_after("e4", "e5", "Nf3", "Nf6")

        self.assertEqual("P4CD", write_descriptive("P4C", board.parse_san("b4"), board, "pt"))
        self.assertEqual("P4CR", write_descriptive("P4C", board.parse_san("g4"), board, "pt"))

    def test_the_check_and_the_evaluation_of_the_book_stay(self):
        board = board_after("e4", "e5", "Nf3", "Nf6")

        self.assertEqual("P4CD!", write_descriptive("P4C!", board.parse_san("b4"), board, "pt"))
        self.assertEqual("P4CR+", write_descriptive("P4C+", board.parse_san("g4"), board, "pt"))

    def test_the_capture_keeps_the_case_the_book_wrote(self):
        board = chess.Board("4k3/8/1p3p2/3N4/8/8/8/4K3 w - - 0 1")

        self.assertEqual("CXPC", write_descriptive("CXP", board.parse_san("Nxb6"), board, "pt"))
        self.assertEqual("CxPB", write_descriptive("CxP", board.parse_san("Nxf6"), board, "pt"))

    def test_spanish_writes_with_its_own_bishop(self):
        board = chess.Board("4k3/8/8/8/8/8/8/2B1KB2 w - - 0 1")

        self.assertEqual("A3TD", write_descriptive("A3T", board.parse_san("Ba3"), board, "es"))

    def test_english_puts_the_wing_before_the_square(self):
        board = board_after("e4", "e5", "Nf3", "Nf6")

        self.assertEqual("P-QN4", write_descriptive("P-N4", board.parse_san("b4"), board, "en"))
        self.assertEqual("P-KN4", write_descriptive("P-N4", board.parse_san("g4"), board, "en"))

    def test_the_language_of_the_token_wins_over_the_language_asked(self):
        board = chess.Board("4k3/8/8/8/8/8/8/2B1KB2 w - - 0 1")

        self.assertEqual("A3TD", write_descriptive("A3T", board.parse_san("Ba3"), board, "pt"))

    def test_rooks_on_one_rank_are_told_apart(self):
        board = chess.Board("6k1/8/8/8/8/8/7K/R6R w - - 0 1")

        for san in ("Rad1", "Rhd1"):
            with self.subTest(san=san):
                self.assertReadsOnly(write_descriptive("T1D", board.parse_san(san), board, "pt"), board, san, "pt")

    def test_a_recapture_is_not_taken_as_proof(self):
        """O `PxP` ja le `gxf5`, mas pela preferencia da recaptura; a escrita tem que bastar sozinha."""
        board = board_after_uci(RECAPTURE)

        self.assertEqual("PxPB", write_descriptive("PxP", board.parse_san("gxf5"), board, "pt"))

    def test_the_shortest_writing_wins(self):
        board = board_after_uci(TWO_WAYS)

        self.assertEqual("PTRxP", write_descriptive("PxPC", board.parse_san("hxg4"), board, "pt"))

    def test_a_piece_is_told_apart_by_its_wing(self):
        board = board_after_uci(TWO_WAYS)

        self.assertEqual("CD2D", write_descriptive("C2D", board.parse_san("Nbd7"), board, "pt"))
        self.assertEqual("QN-Q2", write_descriptive("N-Q2", board.parse_san("Nbd7"), board, "en"))

    def test_a_pawn_is_told_apart_by_the_square_it_leaves(self):
        board = board_after_uci(SAME_WINGS)

        self.assertEqual("P5DxP", write_descriptive("PxP", board.parse_san("dxe6"), board, "pt"))

    def test_rooks_on_one_file_are_told_apart_by_the_square_they_leave(self):
        board = chess.Board("4k3/8/8/8/R7/8/8/R3K3 w - - 0 1")

        written = write_descriptive("T2T", board.parse_san("R1a2"), board, "pt")

        self.assertReadsOnly(written, board, "R1a2", "pt")
        self.assertIn("-", written or "")
        self.assertEqual("R/R1-R2", write_descriptive("R-R2", board.parse_san("R1a2"), board, "en"))

    def test_two_victims_of_one_wing_are_told_apart_by_their_square(self):
        board = chess.Board("4k3/6n1/8/4B3/5n2/8/8/4K3 w - - 0 1")

        self.assertEqual("BXC4B", write_descriptive("BXC", board.parse_san("Bxf4"), board, "pt"))
        self.assertEqual("BxN/N7", write_descriptive("BxN", board.parse_san("Bxg7"), board, "en"))

    def test_a_token_that_is_not_descriptive_has_no_writing(self):
        board = board_after("e4", "e5", "Nf3", "Nc6")

        self.assertIsNone(write_descriptive("Bb5", board.parse_san("Bb5"), board, "pt"))
        self.assertIsNone(write_descriptive("P4D", board.parse_san("Bb5"), board, "pt"))

    def test_every_move_of_random_games_is_written_without_doubt(self):
        """Toda escrita volta a ser lida como o lance, e so ele; quase todo lance tem uma."""
        rng = random.Random(102)
        written = missing = 0
        for _game in range(12):
            board = chess.Board()
            for _ply in range(50):
                moves = list(board.legal_moves)
                if not moves:
                    break
                for move in moves:
                    if board.is_castling(move):
                        continue
                    san = board.san(move)
                    for code, language in LANGUAGES.items():
                        token = next(
                            form
                            for form in _writings(board, move, language, "x")
                            if san in {c.san for c in descriptive_candidates(form, board, code)}
                        )
                        text = write_descriptive(token, move, board, code)
                        if text is None:
                            missing += 1
                            continue
                        written += 1
                        found = descriptive_candidates(text, board, code)
                        self.assertEqual([san], [c.san for c in found], text)
                        self.assertGreaterEqual(found[0].confidence, UNIQUE_READING, text)
                board.push(rng.choice(moves))
        self.assertGreater(written, 10_000)
        self.assertLess(missing, written / 200, f"{missing} sem escrita de {written + missing}")


class ParserTests(unittest.TestCase):
    def issue_of(self, ast, raw: str):
        return next(issue for issue in ast.issues if issue.raw_text == raw)

    def test_the_reading_from_the_continuation_is_written_with_its_wing(self):
        issue = self.issue_of(parse(TIED_PAWN), "P4C")

        self.assertEqual([("b4", "P4CD"), ("g4", "P4CR")], [(c.san, c.replacement) for c in issue.candidates])

    def test_english_too(self):
        issue = self.issue_of(parse("1. P-K4 P-K4 2. N-KB3 N-KB3 3. P-N4 BxP", "en"), "P-N4")

        self.assertEqual(["P-QN4", "P-KN4"], [c.replacement for c in issue.candidates])

    def test_the_move_the_token_already_says_keeps_the_book_text(self):
        issue = self.issue_of(parse(TIED_PAWN), "C3BR")

        self.assertEqual([("Nf3", "C3BR")], [(c.san, c.replacement) for c in issue.candidates])

    def test_only_the_first_reading_can_keep_the_book_text(self):
        """A segunda leitura, ainda que de confianca alta, nao e o que o token diz: ganha escrita."""
        parser = TolerantParser(locale="pt")
        parser.validator.board = board_after("e4", "e5", "Nf3", "Nf6")
        token = PGNTokenizer().tokenize("P4C")[0]
        tied = [Candidate("b4", 0.93, "descritiva+continuação", ""), Candidate("g4", 0.96, "descritiva", "")]

        written = parser._written_in_descriptive(token, tied)

        self.assertEqual(["P4CD", "P4CR"], [candidate.replacement for candidate in written])

    def test_the_written_move_is_read_without_doubt(self):
        ast = parse(TIED_PAWN.replace("P4C", "P4CD"))

        self.assertEqual(["b4"], [m.display_san for m in iter_moves(ast.moves) if m.san == "P4CD"])
        self.assertFalse(any(read_with_doubt(move) for move in iter_moves(ast.moves)))


class WindowTests(unittest.TestCase):
    def setUp(self):
        from pgn_live_editor.ui.main_window import MainWindow

        self.app = QApplication.instance() or QApplication([])
        self.window = MainWindow()
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.editor_panel.shutdown)
        self.editor = self.window.editor_panel
        self.editor.load_document_text(TIED_PAWN)

    def accept(self, raw: str) -> None:
        issue = next(i for i in self.editor.current_ast.issues if i.raw_text == raw)
        self.window.issues_panel.accept_requested_signal.emit(issue)

    def test_accepting_writes_the_descriptive_move(self):
        self.accept("P4C")

        self.assertEqual(TIED_PAWN.replace("P4C", "P4CD"), self.editor.document_text())
        self.assertIn("'P4CD'", self.window.statusBar().currentMessage())

    def test_accepting_what_the_token_already_says_keeps_the_text(self):
        self.accept("C3BR")

        self.assertEqual(TIED_PAWN, self.editor.document_text())
        self.assertIn("já diz 'Nf3'", self.window.statusBar().currentMessage())


if __name__ == "__main__":
    unittest.main()
