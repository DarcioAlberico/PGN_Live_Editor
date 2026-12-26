"""O lance citado no meio da frase, de que o lance seguinte precisa (`core/buried_moves.py`)."""

from __future__ import annotations

import unittest

import _isolation  # noqa: F401
import chess
from test_diagram_lead import analyze

from pgn_live_editor.core.book_import import BookImportOptions, convert_book_text
from pgn_live_editor.core.buried_moves import free_buried_moves
from pgn_live_editor.core.parser import iter_moves

OPEN = "1. e4 e5 2. Nf3 Nc6"


def moves_of(text: str):
    return [move for game in analyze(text) for move in iter_moves(game.ast.moves)]


class BuriedMoveTests(unittest.TestCase):
    def assert_becomes(self, expected: str, text: str) -> None:
        self.assertEqual((expected, 1), free_buried_moves(text))

    def assert_stays(self, text: str) -> None:
        self.assertEqual((text, 0), free_buried_moves(text))

    def test_the_missing_move_leaves_the_comment(self):
        self.assert_becomes(
            f"{OPEN} {{With}} 3. Bb5 {{Black can play}} 3... a6 4. Ba4 Nf6",
            f"{OPEN} {{With 3. Bb5 Black can play}} 3... a6 4. Ba4 Nf6",
        )

    def test_every_move_is_read_after_it(self):
        text = f"{OPEN} {{With 3. Bb5 Black can play}} 3... a6 4. Ba4 Nf6"

        self.assertLess(sum(move.is_valid for move in moves_of(text)), 8)
        self.assertEqual([True] * 8, [move.is_valid for move in moves_of(free_buried_moves(text)[0])])

    def test_no_empty_comment_is_left(self):
        self.assert_becomes(f"{OPEN} 3. Bb5 3... a6 4. Ba4 Nf6", f"{OPEN} {{3. Bb5}} 3... a6 4. Ba4 Nf6")

    def test_the_mark_of_the_move_goes_with_it(self):
        self.assert_becomes(
            f"{OPEN} {{After}} 3. Bb5! {{comes}} 3... a6 4. Ba4 Nf6",
            f"{OPEN} {{After 3. Bb5! comes}} 3... a6 4. Ba4 Nf6",
        )

    def test_two_moves_in_a_row_leave_together(self):
        self.assert_becomes(
            f"{OPEN} {{After}} 3. Bb5 a6 {{the simplest is}} 4. Ba4 Nf6",
            f"{OPEN} {{After 3. Bb5 a6 the simplest is}} 4. Ba4 Nf6",
        )

    def test_the_alternative_to_the_move_played_becomes_a_variation(self):
        self.assert_becomes(
            f"{OPEN} ( {{If}} 2... f5 {{then}} 3. exf5 e4 4. Nd4 )",
            f"{OPEN} {{If 2... f5 then}} 3. exf5 e4 4. Nd4",
        )

    def test_that_variation_leaves_from_before_the_move_played(self):
        text, _count = free_buried_moves(f"{OPEN} {{If 2... f5 then}} 3. exf5 e4 4. Nd4")
        board = chess.Board()
        for san in ("e4", "e5", "Nf3"):
            board.push_san(san)

        cited = next(move for move in moves_of(text) if move.san == "f5")

        self.assertEqual(board.fen(), cited.parent_board().fen())

    def test_the_game_goes_on_after_the_variation(self):
        """O numero volta ao 3: dali em diante e a partida, e nao a variante."""
        self.assert_becomes(
            f"{OPEN} 3. Bb5 ( {{If}} 3. d4 {{then}} 3... exd4 4. Nxd4 Nxd4 ) 3... a6 4. Ba4 Nf6",
            f"{OPEN} 3. Bb5 {{If 3. d4 then}} 3... exd4 4. Nxd4 Nxd4 3... a6 4. Ba4 Nf6",
        )

    def test_the_comment_before_the_last_one_is_searched_too(self):
        self.assert_becomes(
            f"{OPEN} {{With}} 3. Bb5 {{it is sharp.}} {{Black plays}} 3... a6 4. Ba4 Nf6",
            f"{OPEN} {{With 3. Bb5 it is sharp.}} {{Black plays}} 3... a6 4. Ba4 Nf6",
        )

    def test_a_comment_before_another_move_is_not_searched(self):
        self.assert_stays("1. e4 {With 2. Nc3 it is calm.} e5 {Now} 2... Nf6 3. f4 d5")

    def test_the_first_move_of_a_variation_is_found_too(self):
        self.assert_becomes(
            f"{OPEN} 3. Bb5 a6 ( {{After}} 3... f5 {{White plays}} 4. exf5 e4 )",
            f"{OPEN} 3. Bb5 a6 ( {{After 3... f5 White plays}} 4. exf5 e4 )",
        )

    def test_two_passages_in_the_same_game(self):
        text = f"{OPEN} {{With 3. Bb5 comes}} 3... a6 {{and 4. Ba4 is met by}} 4... Nf6 5. O-O Be7"

        freed, count = free_buried_moves(text)

        self.assertEqual(2, count)
        self.assertEqual([True] * 10, [move.is_valid for move in moves_of(freed)])

    def test_a_citation_that_does_not_lead_to_the_refused_move_stays(self):
        self.assert_stays(f"{OPEN} {{Compare 5. Bb5 there.}} 3... a6 4. Ba4 Nf6")

    def test_a_citation_that_does_not_play_stays(self):
        self.assert_stays(f"{OPEN} {{With 3. Bb6 Black can play}} 3... a6 4. Ba4 Nf6")

    def test_a_citation_after_which_the_refused_move_still_does_not_play_stays(self):
        self.assert_stays(f"{OPEN} {{With 3. Bb5 Black can play}} 3... a4 4. Ba4 Nf6")

    def test_what_follows_the_move_that_does_not_play_is_not_enough(self):
        """Com o `3. Bb5` a variante de baixo jogaria, mas o `3... a4` continua sem jogar."""
        self.assert_stays(f"{OPEN} {{With 3. Bb5 comes}} 3... a4 ( 3... a6 4. Bxc6 dxc6 )")

    def test_a_number_alone_is_not_a_citation(self):
        self.assert_stays("{Position 1.} 1. e4 e5 2. Nf3 Qh8")

    def test_a_move_cited_without_a_number_stays(self):
        self.assert_stays(f"{OPEN} {{With O-O instead of 2. Nc3}} 3... a6 4. Ba4 Nf6")

    def test_the_refusal_may_come_a_little_later(self):
        """O `3. Nc3` joga com e sem o `2... f5`; so o `fxe4` mostra a falta dele."""
        self.assert_becomes(
            f"{OPEN} ( {{If}} 2... f5 {{then}} 3. Nc3 fxe4 4. Nxe4 d5 )",
            f"{OPEN} {{If 2... f5 then}} 3. Nc3 fxe4 4. Nxe4 d5",
        )

    def test_the_nearest_citation_is_the_one_that_leaves(self):
        self.assert_becomes(
            f"{OPEN} {{Not 3. Bc4 but}} 3. Bb5 {{and now}} 3... a6 4. O-O Nf6",
            f"{OPEN} {{Not 3. Bc4 but 3. Bb5 and now}} 3... a6 4. O-O Nf6",
        )

    def test_the_longest_variation_does_not_hide_the_game(self):
        """Solto, o trecho tambem somaria lances; entre parenteses, a partida nao perde os dela."""
        self.assert_becomes(
            "1. e4 e5 2. Nf3 ( {After} 2... Nc6 {comes} 3. Bb5 a6 4. Ba4 Nf6 ) 2... d6 3. d4",
            "1. e4 e5 2. Nf3 {After 2... Nc6 comes} 3. Bb5 a6 4. Ba4 Nf6 2... d6 3. d4",
        )

    def test_the_game_is_not_hidden_to_lower_the_refusals(self):
        """Solto na linha, o `2... Nc6` faria da partida (`2... d6`) uma citacao, sem recusa."""
        self.assert_becomes(
            "1. e4 e5 2. Nf3 ( {After} 2... Nc6 {White has} 3. Bc4 Bc5 ) 2... d6 3. d4 exd4 4. Nxd4 Nf6",
            "1. e4 e5 2. Nf3 {After 2... Nc6 White has} 3. Bc4 Bc5 2... d6 3. d4 exd4 4. Nxd4 Nf6",
        )

    def test_a_comment_in_a_line_that_plays_is_not_touched(self):
        self.assert_stays(f"{OPEN} {{Not 2... d6 because of 3. d4.}} 3. Bb5 a6 4. Ba4 Nf6")

    def test_the_other_games_of_the_text_stay_as_they_were(self):
        good = f'[Event "One"]\n\n{OPEN} 3. Bb5 {{Not 3. Bc4.}} 3... a6 *\n\n'
        bad = f'[Event "Two"]\n\n{OPEN} {{With 3. Bb5 comes}} 3... a6 4. Ba4 Nf6 *\n'

        freed, count = free_buried_moves(good + bad)

        self.assertEqual(1, count)
        self.assertEqual(good + bad.replace("{With 3. Bb5 comes}", "{With} 3. Bb5 {comes}"), freed)

    def test_the_book_conversion_does_it(self):
        text = "1.e4 e5 2.Nf3 Nc6\nWhite did not like that after 3.Bb5 Black can simply reply\n3...a6 4.Ba4 Nf6 5.0-0 Be7\n"

        report = convert_book_text(text, BookImportOptions())

        self.assertEqual(1, report.stats["buried_moves"])
        self.assertTrue(all(move.is_valid for move in moves_of(report.text)))
        self.assertEqual(10, len(moves_of(report.text)))


if __name__ == "__main__":
    unittest.main()
