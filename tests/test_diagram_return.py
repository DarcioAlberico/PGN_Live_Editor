"""A variante de baixo do diagrama que e alternativa a um lance de antes dele (`diagram_return`)."""

from __future__ import annotations

import unittest

import _isolation  # noqa: F401
import chess
from test_diagram_lead import analyze

from pgn_live_editor.core.book_import import BookImportOptions, convert_book_text
from pgn_live_editor.core.diagram_return import return_variations_to_their_game
from pgn_live_editor.core.game_splitter import split_games
from pgn_live_editor.core.parser import iter_moves


def fen_after(*moves: str) -> str:
    board = chess.Board()
    for move in moves:
        board.push_san(move)
    return board.fen()


#: A posicao depois de uma linha que o texto de cima nao joga: por isso o diagrama nao junta.
LINE = ("e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5", "c3", "Nf6", "d4", "exd4")
FEN = fen_after(*LINE)

GAME = "1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. b4 Bxb4"


def diagram(body: str, fen: str = FEN) -> str:
    headers = (
        '[Event "PDF Diagram OCR"]\n[Site "livro.pdf - página 7"]\n[SetUp "1"]\n'
        f'[FEN "{fen}"]\n[DiagramOCR "1"]\n[DiagramOCRSide "default"]\n'
    )
    return f"{headers}\n{{ Diagrama OCR 1: confiança 99.0% }}\n{body}\n"


def bodies(text: str) -> list[str]:
    return [segment.body for segment in split_games(text)]


class VariationReturnedToTheGameAboveTests(unittest.TestCase):
    def returned(self, below: str, above: str = GAME) -> list[str]:
        text, count = return_variations_to_their_game(f"{above}\n\n{diagram(below)}")
        self.assertEqual(1, count)
        return bodies(text)

    def assert_stays(self, below: str, above: str = GAME) -> None:
        text = f"{above}\n\n{diagram(below)}"
        self.assertEqual((text, 0), return_variations_to_their_game(text))

    def test_the_alternative_to_an_earlier_move_goes_back(self):
        above, below = self.returned("6. cxd4 Bb4+ ( 3... Nf6 4. d3 Be7 ) 7. Nc3")

        self.assertIn("4. b4 Bxb4 ( 3... Nf6 4. d3 Be7 )", above)
        self.assertNotIn("3... Nf6", below)
        self.assertIn("6. cxd4 Bb4+ 7. Nc3", below)

    def test_every_move_is_read_after_the_return(self):
        """O dano se mede na leitura: penduradas no diagrama, as tres jogadas eram recusadas."""
        before = f"{GAME}\n\n{diagram('6. cxd4 Bb4+ ( 3... Nf6 4. d3 Be7 ) 7. Nc3')}"
        after, _count = return_variations_to_their_game(before)

        def readings(text: str) -> tuple[int, int]:
            moves = [move for game in analyze(text) for move in iter_moves(game.ast.moves)]
            return len(moves), sum(move.is_valid for move in moves)

        self.assertEqual((14, 14), readings(after))
        self.assertLess(readings(before)[1], 14)

    def test_it_leaves_from_the_move_it_replaces(self):
        text, _count = return_variations_to_their_game(f"{GAME}\n\n{diagram('6. cxd4 ( 3... Nf6 4. d3 )')}")

        moves = analyze(text)[0].ast.moves
        (line,) = [variation for move in moves for variation in move.variations]

        self.assertEqual(["Nf6", "d3"], [move.san for move in line])
        self.assertEqual(fen_after(*LINE[:5]), line[0].parent_board().fen())

    def test_the_converter_gives_it_back_and_says_so(self):
        text = f"{GAME}\n\n{diagram('6. cxd4 Bb4+ ( 3... Nf6 4. d3 Be7 ) 7. Nc3')}"

        report = convert_book_text(text, BookImportOptions(locale="en"))

        self.assertIn("3... Nf6", bodies(report.text)[0])
        self.assertIn("1 variante(s) de baixo do diagrama", report.summary())

    def test_the_comments_go_along(self):
        above, below = self.returned("6. cxd4 ( {Or first} 3... Nf6 4. d3 {quietly.} ) {The text.}")

        self.assertIn("( {Or first} 3... Nf6 4. d3 {quietly.} )", above)
        self.assertIn("6. cxd4 {The text.}", below)

    def test_two_variations_keep_their_order(self):
        text, count = return_variations_to_their_game(
            f"{GAME}\n\n{diagram('6. cxd4 ( 3... Nf6 4. d3 ) ( 4. d3 Nf6 )')}"
        )

        self.assertEqual(2, count)
        self.assertIn("Bxb4 ( 3... Nf6 4. d3 ) ( 4. d3 Nf6 )", bodies(text)[0])

    def test_a_variation_the_diagram_plays_stays(self):
        self.assert_stays("6. cxd4 Bb4+ ( 6... Bb6 7. O-O ) 7. Nc3")

    def test_a_variation_both_games_play_stays_where_the_book_put_it(self):
        above = "1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. c3 Nf6 5. d3 d6 6. h3 h6"

        self.assert_stays("6. cxd4 ( 6. O-O a6 ) 6... Bb4+", above=above)

    def test_a_variation_before_the_first_move_goes_back_too(self):
        """Sem lance antes dela no diagrama, ela era ignorada inteira."""
        above, below = self.returned("( 3... Nf6 4. d3 ) 6. cxd4 Bb4+")

        self.assertIn("4. b4 Bxb4 ( 3... Nf6 4. d3 )", above)
        self.assertIn("6. cxd4 Bb4+", below)

    def test_a_titled_diagram_is_another_game(self):
        text = f"{GAME}\n\n=== Capítulo 2 ===\n{diagram('6. cxd4 ( 3... Nf6 4. d3 )')}"

        self.assertEqual((text, 0), return_variations_to_their_game(text))

    def test_one_move_alone_proves_nothing(self):
        self.assert_stays("6. cxd4 ( 3... Nf6 ) 6... Bb4+")

    def test_the_whole_line_must_play_above(self):
        self.assert_stays("6. cxd4 ( 3... Nf6 4. Qh8 ) 6... Bb4+")

    def test_the_printed_number_must_be_the_one_of_the_position(self):
        """`8...Nf6 9.d3` joga no lance 3 da partida de cima, mas o livro diz que e o 8."""
        self.assert_stays("6. cxd4 ( 8... Nf6 9. d3 ) 6... Bb4+")

    def test_the_printed_side_must_be_the_one_to_move(self):
        self.assert_stays("6. cxd4 ( 3. Nf6 4. d3 ) 6... Bb4+")

    def test_a_line_without_a_number_stays(self):
        self.assert_stays("6. cxd4 ( Nf6 4. d3 ) 6... Bb4+")

    def test_a_new_game_is_never_crossed(self):
        """O bloco de cima do diagrama e outra partida: a variante nao passa por cima dela."""
        other = '[Event "Outra"]\n\n1. d4 d5\n'
        text = f"{GAME}\n\n{other}\n{diagram('6. cxd4 ( 3... Nf6 4. d3 )')}"

        self.assertEqual((text, 0), return_variations_to_their_game(text))

    def test_an_ordinary_game_gives_nothing_back(self):
        text = f'{GAME}\n\n[Event "Outra"]\n[FEN "{FEN}"]\n\n6. cxd4 ( 3... Nf6 4. d3 )\n\n{diagram("6. cxd4")}'

        self.assertEqual((text, 0), return_variations_to_their_game(text))

    def test_it_climbs_over_the_diagram_in_between(self):
        text, count = return_variations_to_their_game(
            f"{GAME}\n\n{diagram('6. cxd4 Bb4+')}\n{diagram('6. cxd4 ( 3... Nf6 4. d3 )')}"
        )

        self.assertEqual(1, count)
        self.assertIn("( 3... Nf6 4. d3 )", bodies(text)[0])

    def test_it_does_not_climb_far(self):
        between = "\n".join(diagram("6. cxd4 Bb4+") for _ in range(4))
        text = f"{GAME}\n\n{between}\n{diagram('6. cxd4 ( 3... Nf6 4. d3 )')}"

        self.assertEqual((text, 0), return_variations_to_their_game(text))

    def test_text_without_a_diagram_is_left_alone(self):
        text = f"{GAME} ( 3... Nf6 4. Qh8 )\n"

        self.assertEqual((text, 0), return_variations_to_their_game(text))


if __name__ == "__main__":
    unittest.main()
