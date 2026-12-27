"""O diagrama em fonte de xadrez atravessa a conversão do livro (`core/pasted_diagrams.py`)."""

from __future__ import annotations

import unittest

import _isolation  # noqa: F401
import chess
from test_font_diagram import codes, font_diagram, parse

from pgn_live_editor.core.book_import import BookImportOptions, convert_book_text
from pgn_live_editor.core.issues import DIAGRAM_MISMATCH
from pgn_live_editor.core.pasted_diagrams import put_diagrams_back, set_diagrams_aside

PROSE = "As pretas ainda não decidiram onde vai ficar o bispo."
LINE = "e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6 O-O Be7 Re1 b5 Bb3 d6".split()


def block_after(*sans: str) -> str:
    board = chess.Board()
    for san in sans:
        board.push_san(san)
    return font_diagram(board)


def convert(text: str, **options):
    return convert_book_text(text, BookImportOptions(locale="pt", **options))


def one_line(text: str) -> str:
    return " ".join(text.split())


class ConfirmedDiagramTests(unittest.TestCase):
    def test_the_position_of_the_move_above_becomes_the_mark(self):
        report = convert(f"1. e4 e5 2. Nf3 Nc6\n\n{block_after(*LINE[:4])}\n\n3. Bb5 a6\n\n{PROSE}")
        self.assertEqual(f"1. e4 e5 2. Nf3 Nc6 {{[#]}} 3. Bb5 a6 {{{PROSE}}}", one_line(report.text))
        self.assertEqual((1, 0), (report.stats["pasted_diagrams"], report.stats["kept_diagrams"]))

    def test_the_mark_stays_after_the_comment_of_its_move(self):
        report = convert(f"1. e4 e5 2. Nf3 Nc6\n\n{PROSE}\n\n{block_after(*LINE[:4])}\n\n3. Bb5 a6")
        self.assertEqual(f"1. e4 e5 2. Nf3 Nc6 {{{PROSE}}} {{[#]}} 3. Bb5 a6", one_line(report.text))

    def test_the_diagram_below_its_move_goes_back_to_it(self):
        report = convert(f"1. e4 e5 2. Nf3! Nc6 3. Bb5\n\n{block_after(*LINE[:3])}\n\n3... a6 4. Ba4")
        self.assertEqual("1. e4 e5 2. Nf3! {[#]} Nc6 3. Bb5 3... a6 4. Ba4", one_line(report.text))

    def test_the_diagram_above_its_move_goes_forward_to_it(self):
        report = convert(f"1. e4 e5 2. Nf3\n\n{block_after(*LINE[:5])}\n\n2... Nc6 3. Bb5 a6")
        self.assertEqual("1. e4 e5 2. Nf3 2... Nc6 3. Bb5 {[#]} a6", one_line(report.text))

    def test_the_mark_leaves_the_variation_it_was_printed_after(self):
        text = f"1. e4 e5 2. Nf3 Nc6 (2... d6 3. d4)\n\n{block_after(*LINE[:4])}\n\n3. Bb5 a6"
        self.assertEqual("1. e4 e5 2. Nf3 Nc6 {[#]} ( 2... d6 3. d4 ) 3. Bb5 a6", one_line(convert(text).text))

    def test_the_nearest_of_two_equal_positions_is_the_one(self):
        moves = "Nf3 Nf6 Ng1 Ng8 Nf3 Nf6".split()
        text = f"1. Nf3 Nf6 2. Ng1 Ng8 3. Nf3 Nf6\n\n{block_after(*moves)}\n\n4. d4 d5"
        self.assertEqual("1. Nf3 Nf6 2. Ng1 Ng8 3. Nf3 Nf6 {[#]} 4. d4 d5", one_line(convert(text).text))

    def test_the_nearest_may_be_the_first_of_the_two(self):
        text = f"1. Nf3 Nf6\n\n{block_after('Nf3', 'Nf6')}\n\n2. Ng1 Ng8 3. Nf3 Nf6 4. d4 d5"
        self.assertEqual("1. Nf3 Nf6 {[#]} 2. Ng1 Ng8 3. Nf3 Nf6 4. d4 d5", one_line(convert(text).text))

    def test_two_diagrams_find_each_its_move(self):
        text = f"1. e4 e5\n\n{block_after(*LINE[:2])}\n\n2. Nf3 Nc6\n\n{block_after(*LINE[:4])}\n\n3. Bb5"
        self.assertEqual("1. e4 e5 {[#]} 2. Nf3 Nc6 {[#]} 3. Bb5", one_line(convert(text).text))

    def test_a_position_far_from_the_diagram_does_not_confirm_it(self):
        line = "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 5. O-O Be7 6. Re1 b5 7. Bb3 d6"
        report = convert(f"{line}\n\n{block_after(*LINE[:2])}\n\n8. c3 O-O")
        self.assertEqual(1, report.stats["kept_diagrams"])
        self.assertNotIn("[#]", report.text)

    def test_each_game_is_compared_with_its_own_moves(self):
        first = f'[White "A"]\n\n1. e4 e5\n\n{block_after("e4", "e5")}\n\n2. Nf3'
        second = f'[White "B"]\n\n1. d4 d5\n\n{block_after("d4", "d5")}\n\n2. c4'
        report = convert(f"{first}\n\n{second}")
        self.assertEqual((2, 0), (report.stats["pasted_diagrams"], report.stats["kept_diagrams"]))
        self.assertIn("1. d4 d5 {[#]} 2. c4", one_line(report.text))
        self.assertIn('[White "B"]', report.text)

    def test_the_diagram_is_kept_when_labels_are_not_read(self):
        text = f"1. e4 e5\n\n{block_after('e4', 'e5')}\n\n2. Nf3"
        self.assertIn("e5 {[#]} 2. Nf3", one_line(convert(text, labels_to_variations=False).text))


class UnconfirmedDiagramTests(unittest.TestCase):
    #: O livro mostra o peão em h4, que a partida não joga.
    WRONG = block_after("e4", "e5", "Nf3", "Nc6", "h4")

    def test_the_block_comes_back_whole_and_the_editor_warns(self):
        report = convert(f"1. e4 e5 2. Nf3 Nc6\n\n{self.WRONG}\n\n3. Bb5 a6")
        self.assertIn(f"\n\n{self.WRONG.strip()}\n\n", report.text)
        self.assertEqual((0, 1), (report.stats["pasted_diagrams"], report.stats["kept_diagrams"]))
        self.assertIn(DIAGRAM_MISMATCH, codes(parse(report.text)))

    def test_no_line_of_the_drawing_becomes_a_comment(self):
        self.assertNotIn("{$", convert(f"1. e4 e5 2. Nf3 Nc6\n\n{self.WRONG}\n\n3. Bb5 a6").text)

    def test_converting_twice_changes_nothing(self):
        once = convert(f"1. e4 e5 2. Nf3 Nc6\n\n{self.WRONG}\n\n3. Bb5 a6").text
        self.assertEqual(one_line(once), one_line(convert(once).text))

    def test_the_printed_game_keeps_it_between_its_paragraphs(self):
        lines = ["1. e4 e5 2. Nf3 Nc6 3. Bb5", "3... a6 4. Ba4 Nf6", "5. O-O Be7 6. Re1", "6... b5 7. Bb3 d6"]
        cited = "Também se joga 3... Nf6 4. O-O Nxe4 5. d4, com jogo aberto. Mais tarde, 9. h3 e 10. d4."
        report = convert("\n\n".join([lines[0], cited, lines[1], self.WRONG, *lines[2:]]))
        self.assertEqual(1, report.stats["printed_games"])
        self.assertIn(f"4. Ba4 Nf6\n\n{self.WRONG.strip()}\n\n5. O-O", report.text)


class SetAsideTests(unittest.TestCase):
    def test_a_text_without_diagrams_is_untouched(self):
        self.assertEqual(("1. e4 {$1} e5", []), set_diagrams_aside("1. e4 {$1} e5"))
        self.assertEqual("1. e4   e5", put_diagrams_back("1. e4   e5", [], locale="pt").text)

    def test_the_stand_in_is_a_paragraph_even_in_double_spacing(self):
        text, aside = set_diagrams_aside(f"1. e4 e5\n{block_after('e4', 'e5')}\n2. Nf3")
        self.assertEqual("1. e4 e5\n\n\n\n{[#] diagrama colado 0}\n\n\n\n2. Nf3", text)
        self.assertEqual(1, len(aside))


if __name__ == "__main__":
    unittest.main()
