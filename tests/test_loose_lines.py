"""O trecho solto depois do `)` que continua a variante que fechou (`core/loose_lines.py`)."""

from __future__ import annotations

import unittest

import _isolation  # noqa: F401
import chess
from test_diagram_lead import analyze

from pgn_live_editor.core.book_import import BookImportOptions, convert_book_text
from pgn_live_editor.core.loose_lines import enclose_loose_lines
from pgn_live_editor.core.parser import iter_moves

#: A linha principal para no lance 3; a variante vai do 3 ao 5.
OPEN = "1. e4 e5 2. Nf3 Nc6 3. Bc4 ( 3. Bb5 a6 4. Ba4 Nf6 5. O-O Be7 )"


def readings(text: str) -> tuple[int, int]:
    """Quantos lances a leitura achou, e quantos deles jogam."""
    moves = [move for game in analyze(text) for move in iter_moves(game.ast.moves)]
    return len(moves), sum(move.is_valid for move in moves)


class LooseLineTests(unittest.TestCase):
    def assert_becomes(self, expected: str, text: str) -> None:
        self.assertEqual((expected, 1), enclose_loose_lines(text))

    def assert_stays(self, text: str) -> None:
        self.assertEqual((text, 0), enclose_loose_lines(text))

    def test_the_alternative_to_the_last_move_becomes_a_variation(self):
        self.assert_becomes(f"{OPEN} ( 5... Nxe4 6. d4 b5 )", f"{OPEN} 5... Nxe4 6. d4 b5")

    def test_the_continuation_of_the_last_move_becomes_one_too(self):
        self.assert_becomes(f"{OPEN} ( 6. Re1 b5 7. Bb3 )", f"{OPEN} 6. Re1 b5 7. Bb3")

    def test_the_number_printed_for_both_sides_does_not_end_it(self):
        self.assert_becomes(f"{OPEN} ( 6. Re1 6... b5 7. Bb3 )", f"{OPEN} 6. Re1 6... b5 7. Bb3")

    def test_every_move_is_read_after_it(self):
        """O dano se mede na leitura: soltos no lance 3, eles eram recusados."""
        text = f"{OPEN} 5... Nxe4 6. d4 b5"

        self.assertEqual((14, 14), readings(enclose_loose_lines(text)[0]))
        self.assertLess(readings(text)[1], 14)

    def test_it_leaves_from_inside_the_variation_that_closed(self):
        text, _count = enclose_loose_lines(f"{OPEN} 5... Nxe4 6. d4 b5")
        board = chess.Board()
        for move in ("e4", "e5", "Nf3", "Nc6", "Bb5", "a6", "Ba4", "Nf6", "O-O"):
            board.push_san(move)

        taken = next(move for move in iter_moves(analyze(text)[0].ast.moves) if move.san == "Nxe4")

        self.assertEqual(board.fen(), taken.parent_board().fen())

    def test_the_prose_that_introduces_it_goes_along(self):
        self.assert_becomes(
            f"{OPEN} {{One idea.}} ( {{After}} 5... Nxe4 6. d4 {{it is sharp.}} )",
            f"{OPEN} {{One idea.}} {{After}} 5... Nxe4 6. d4 {{it is sharp.}}",
        )

    def test_its_own_variations_go_along(self):
        self.assert_becomes(
            f"{OPEN} ( 5... Nxe4 6. d4 b5 ( 6... exd4 7. Re1 ) )",
            f"{OPEN} 5... Nxe4 6. d4 b5 ( 6... exd4 7. Re1 )",
        )

    def test_the_variation_of_an_earlier_move_of_its_own_goes_along(self):
        self.assert_becomes(
            f"{OPEN} ( 5... Nxe4 6. Re1 Nd6 7. Nxe5 ( 6. d4 b5 ) )",
            f"{OPEN} 5... Nxe4 6. Re1 Nd6 7. Nxe5 ( 6. d4 b5 )",
        )

    def test_the_number_that_goes_back_ends_it(self):
        """O trecho chegou ao lance 6; o `5...` seguinte ja e a linha de fora retomada."""
        self.assert_becomes(
            f"{OPEN} ( 5... Nxe4 6. d4 b5 ) 5... d6 6. Re1 b5", f"{OPEN} 5... Nxe4 6. d4 b5 5... d6 6. Re1 b5"
        )

    def test_a_variation_of_an_earlier_move_stays_outside(self):
        self.assert_becomes(
            f"{OPEN} ( 5... Nxe4 6. d4 b5 ) ( 3. d4 exd4 )", f"{OPEN} 5... Nxe4 6. d4 b5 ( 3. d4 exd4 )"
        )

    def test_a_variation_of_an_earlier_move_opened_by_prose_stays_outside(self):
        self.assert_becomes(
            f"{OPEN} ( 5... Nxe4 6. d4 b5 ) ( {{Or}} 3. d4 exd4 )",
            f"{OPEN} 5... Nxe4 6. d4 b5 ( {{Or}} 3. d4 exd4 )",
        )

    def test_the_game_goes_on_after_it(self):
        """O numero menor e a volta a partida: `3...Bc5` nao e do trecho."""
        text, count = enclose_loose_lines(f"{OPEN} 5... Nxe4 6. d4 b5 3... Bc5 4. O-O")

        self.assertEqual(1, count)
        self.assertIn("( 5... Nxe4 6. d4 b5 ) 3... Bc5 4. O-O", text)
        self.assertEqual(["e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5", "O-O"], [m.san for m in analyze(text)[0].ast.moves])

    def test_the_result_stays_outside(self):
        self.assert_becomes(f"{OPEN} ( 5... Nxe4 6. d4 b5 ) 1-0", f"{OPEN} 5... Nxe4 6. d4 b5 1-0")

    def test_only_what_plays_goes_in(self):
        text, count = enclose_loose_lines(f"{OPEN} 5... Nxe4 6. d4 b5 7. Qh8 Be7")

        self.assertEqual(1, count)
        self.assertIn("( 5... Nxe4 6. d4 b5 ) 7. Qh8", text)

    def test_inside_another_variation(self):
        text = "1. d4 ( 1. e4 e5 2. Nf3 ( 2. Bc4 Nf6 3. d3 d6 ) 3... Nxe4 4. dxe4 Bc5 ) 1... d5"

        self.assert_becomes(
            "1. d4 ( 1. e4 e5 2. Nf3 ( 2. Bc4 Nf6 3. d3 d6 ) ( 3... Nxe4 4. dxe4 Bc5 ) ) 1... d5",
            text,
        )

    def test_the_game_that_already_plays_is_left_alone(self):
        self.assert_stays(f"{OPEN} 3... Bc5 4. O-O Nf6")

    def test_one_move_alone_proves_nothing(self):
        self.assert_stays(f"{OPEN} 5... Nxe4")

    def test_a_line_that_plays_nowhere_stays(self):
        self.assert_stays(f"{OPEN} 5... Qh1 6. d4 b5")

    def test_the_printed_number_must_fit(self):
        self.assert_stays(f"{OPEN} 9... Nxe4 10. d4 b5")

    def test_only_after_a_variation(self):
        """Depois de um lance da propria linha a regra nao vale: a medicao nao a pagou."""
        self.assert_stays("1. e4 ( 1. d4 d5 2. c4 ) 1... e5 2. Nf3 Nc6 3. Bb5 a6 4. Bxc6 dxc6 4. Ba4 Nf6 5. O-O")

    def test_it_must_leave_fewer_refusals_than_before(self):
        """Fechado o trecho, o resto passaria a ser recusado no lugar dele: nao ha ganho."""
        self.assert_stays(f"{OPEN} 6. Re1 b5 4. Qe2 c3")

    def test_two_loose_lines(self):
        text, count = enclose_loose_lines(f"{OPEN} 5... Nxe4 6. d4 b5 ( 3. d4 exd4 4. Nxd4 ) 4. c3 Nf6 5. cxd4")

        self.assertEqual(2, count)
        self.assertIn("( 3. d4 exd4 4. Nxd4 ) ( 4. c3 Nf6 5. cxd4 )", text)

    def test_each_game_on_its_own(self):
        other = '\n\n[Event "Outra"]\n\n1. d4 d5\n'

        self.assert_becomes(f"{OPEN} ( 5... Nxe4 6. d4 ){other}", f"{OPEN} 5... Nxe4 6. d4{other}")

    def test_the_converter_does_it_and_says_so(self):
        report = convert_book_text(f"{OPEN} 5... Nxe4 6. d4 b5\n", BookImportOptions(locale="en"))

        self.assertIn("( 5... Nxe4 6. d4 b5 )", report.text)
        self.assertIn("1 trecho(s) soltos", report.summary())


if __name__ == "__main__":
    unittest.main()
