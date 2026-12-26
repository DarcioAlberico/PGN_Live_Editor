"""O lance impresso logo acima do diagrama abre a partida do diagrama (`core/diagram_lead.py`).

E a partida que recomeca do lance 1 logo depois do diagrama abre partida propria.

A forma e a do *Playing the Stonewall Dutch* -- a linha de lances sozinha, e o diagrama logo
embaixo com a posicao de antes dela --, mas a partida e as frases sao inventadas: o texto dos
livros nao entra no repositorio.
"""

from __future__ import annotations

import unittest

import _isolation  # noqa: F401
import chess

from pgn_live_editor.core.book_import import BookImportOptions, convert_book_text
from pgn_live_editor.core.game_splitter import split_games
from pgn_live_editor.services.parse_worker import ParseConfig, ParsePipeline

#: Italiana depois de 4.Nc3, com as pretas para jogar: o cavalo de g8 ainda nao saiu.
FEN = "r1bqk1nr/pppp1ppp/2n5/2b1p3/2B1P3/2N2N2/PPPP1PPP/R1BQK2R w - - 0 1"


def block(fen: str = FEN, side: str = "default") -> str:
    return "\n".join(
        [
            '[Event "PDF Diagram OCR"]',
            '[Site "Inventado.pdf - página 9"]',
            '[Date "????.??.??"]',
            '[Round "?"]',
            '[White "?"]',
            '[Black "?"]',
            '[Result "*"]',
            '[SetUp "1"]',
            f'[FEN "{fen}"]',
            '[DiagramOCR "1"]',
            f'[DiagramOCRSide "{side}"]',
            '[DiagramOCRCastling "0"]',
            '[DiagramOCRConfidence "1.0000"]',
            '[DiagramOCRReview "1"]',
            "{ Diagrama OCR 1: confiança 100.0% lado a jogar incerto | origem: página 9 }",
        ]
    )


#: A partida de cima termina no fundo de uma variante, longe da posicao do diagrama.
ABOVE = "1.e4 e5 2.Nf3 Nc6 3.Bc4 Bc5 4.c3 Nf6 5.d4 exd4 6.cxd4 Bb4+ The sharp line.\n"
BELOW = "\nThe knight comes out.\n5.d3 d6 6.h3 h6\n"


def page(lead: str, **kwargs: str) -> str:
    return ABOVE + lead + "\n" + block(**kwargs) + BELOW


def analyze(text: str):
    pipeline = ParsePipeline(ParseConfig.build(locale="en"))
    return [pipeline.analyze_segment(text, segment) for segment in split_games(text)]


class LeadMoveOpensTheDiagramTests(unittest.TestCase):
    def test_the_move_above_the_diagram_goes_to_the_diagram_game(self):
        report = convert_book_text(page("4...Nf6!"), BookImportOptions(locale="en"))

        above, diagram = split_games(report.text)

        self.assertNotIn("4...Nf6", above.body)
        self.assertIn("4...Nf6", diagram.body)
        self.assertEqual(1, report.stats["diagram_leads"])

    def test_the_diagram_game_reads_whole_from_black_to_move(self):
        """O dano se mede no parser: com o lance acima, a vez sai certa e nenhum lance cai."""
        text = convert_book_text(page("4...Nf6!"), BookImportOptions(locale="en")).text

        diagram = analyze(text)[-1]

        self.assertEqual(chess.BLACK, chess.Board(diagram.start_fen).turn)
        self.assertEqual(5, diagram.move_count)
        self.assertTrue(all(move.is_valid for move in diagram.ast.moves))

    def test_a_line_of_several_moves_goes_whole(self):
        report = convert_book_text(page("4...Nf6 5.d3 d6"), BookImportOptions(locale="en"))

        diagram = split_games(report.text)[-1]

        self.assertIn("4...Nf6 5.d3 d6", diagram.body)

    def test_a_move_the_diagram_cannot_play_stays_above(self):
        """O cavalo ja esta em f6 no diagrama: a linha e da partida de cima."""
        played = "r1bqk2r/pppp1ppp/2n2n2/2b1p3/2B1P3/2N2N2/PPPP1PPP/R1BQK2R w - - 0 1"

        report = convert_book_text(page("4...Nf6!", fen=played), BookImportOptions(locale="en"))

        self.assertEqual(0, report.stats["diagram_leads"])
        self.assertNotIn("4...Nf6", split_games(report.text)[-1].body)

    def test_a_side_the_page_said_is_not_overruled_by_the_move(self):
        """A vez lida da pagina e das brancas: o lance das pretas acima nao a troca."""
        report = convert_book_text(page("4...Nf6!", side="text"), BookImportOptions(locale="en"))

        self.assertEqual(0, report.stats["diagram_leads"])

    def test_prose_above_the_diagram_stays_above(self):
        report = convert_book_text(page("Now 4...Nf6 is natural."), BookImportOptions(locale="en"))

        self.assertEqual(0, report.stats["diagram_leads"])


#: Os lances que levam a posicao de `FEN`, desde o comeco.
OPENING = "1.e4 e5 2.Nf3 Nc6 3.Bc4 Bc5 4.Nc3"


def restart(after: str, **kwargs: str):
    return convert_book_text(block(**kwargs) + "\n" + after, BookImportOptions(locale="en"))


class GameRestartedAfterTheDiagramTests(unittest.TestCase):
    """A partida que recomeca do lance 1 logo depois do diagrama (`restart_games_after_diagrams`)."""

    def test_the_moves_from_the_start_open_a_game_of_their_own(self):
        report = restart(f"The diagram arises after the moves:\n{OPENING}\nBlack to play.\n")

        diagram, game = split_games(report.text)

        self.assertIn("arises", diagram.body)
        self.assertNotIn("1.e4", diagram.body)
        self.assertIn("1.e4 e5", game.body)
        self.assertEqual(1, report.stats["diagram_restarts"])

    def test_the_new_game_reads_whole_from_the_initial_position(self):
        """O dano se mede no parser: lidos a partir do diagrama, nenhum lance era legal."""
        text = restart(f"The diagram arises after the moves:\n{OPENING}\n").text

        game = analyze(text)[-1]

        self.assertEqual(chess.STARTING_FEN, game.start_fen)
        self.assertEqual(7, game.move_count)
        self.assertTrue(all(move.is_valid for move in game.ast.moves))

    def test_the_game_starts_in_the_middle_of_the_line(self):
        report = restart(f"It arises after {OPENING} and Black plays.\n")

        diagram, game = split_games(report.text)

        self.assertIn("It arises after", diagram.body)
        self.assertIn("1.e4 e5", game.body)

    def test_a_first_move_the_diagram_plays_stays_in_the_diagram_game(self):
        """`1.d3` sai da posicao inicial, mas tambem do diagrama: a partida e a dele."""
        report = restart("1.d3 d6 2.h3 h6\n")

        self.assertEqual(0, report.stats["diagram_restarts"])

    def test_only_the_first_move_of_white_restarts(self):
        self.assertEqual(0, restart("4...Nf6 5.d3 d6\n").stats["diagram_restarts"])
        self.assertEqual(0, restart("1...e5 2.Nf3 Nc6\n").stats["diagram_restarts"])
        self.assertEqual(0, restart("2.Nf3 Nc6 3.Bc4\n").stats["diagram_restarts"])

    def test_two_moves_must_come_from_the_initial_position(self):
        self.assertEqual(0, restart("1.e4 Ke7 2.Nf3\n").stats["diagram_restarts"])
        self.assertEqual(0, restart("1.e4\nWhite opens.\n").stats["diagram_restarts"])

    def test_an_index_entry_keeps_its_label(self):
        """`A) 1.e4 e5 12` e linha de indice: partida-la tirava o rotulo da linha."""
        self.assertEqual(0, restart("A) 1.e4 e5 12\n").stats["diagram_restarts"])

    def test_the_index_between_the_diagram_and_the_game_is_skipped(self):
        """O sumario do capitulo vem antes do `1.e4`, e o primeiro numero dele nao e `1.`."""
        report = restart(f"A) 8.a4 Game 16 120\nB2) 9.Nbd2 b6 134\n\n{OPENING}\n")

        diagram, game = split_games(report.text)

        self.assertEqual(1, report.stats["diagram_restarts"])
        self.assertIn("9.Nbd2 b6 134", diagram.body)
        self.assertTrue(all(move.is_valid for move in analyze(report.text)[-1].ast.moves))
        self.assertIn("1.e4 e5", game.body)

    def test_after_the_index_a_cited_line_does_not_restart(self):
        """`the main lines involving 1.e4 e5` depois do sumario e frase, e nao a linha do capitulo."""
        text = "A) 8.a4 Game 16 120\nWe looked at the lines involving 1.e4 e5 2.Nf3 Nc6. However, there are\nothers.\n"

        self.assertEqual(0, restart(text).stats["diagram_restarts"])

    def test_the_move_of_the_position_caption_is_skipped(self):
        """`Posição após 15.Nh4` nomeia o lance do diagrama; a partida de baixo comeca do `1.e4`."""
        for caption in ("Posição após 15.Nh4", "Posição após\n15.Nh4", "Posição depois de 15.Nh4"):
            with self.subTest(caption=caption):
                report = restart(f"Diagrama 151 – {caption}\nVeja a partida:\n{OPENING}\n")

                self.assertEqual(1, report.stats["diagram_restarts"])
                self.assertIn("15.Nh4}", split_games(report.text)[0].body)
                self.assertEqual(7, analyze(report.text)[-1].move_count)

    def test_a_labelled_line_that_is_not_an_index_entry_still_counts(self):
        """`A) 5.d3 d6` sem numero de pagina e a linha a jogar, e a partida e a do diagrama."""
        self.assertEqual(0, restart(f"A) 5.d3 d6\n{OPENING}\n").stats["diagram_restarts"])

    def test_the_reply_can_be_on_the_line_below(self):
        """A coluna estreita acaba no `1.e4`, e a resposta vem na linha de baixo."""
        report = restart("It arises after 1.e4\ne5 2.Nf3 Nc6 3.Bc4 Bc5\n")

        self.assertEqual(1, report.stats["diagram_restarts"])
        self.assertEqual(6, analyze(report.text)[-1].move_count)

    def test_a_comment_line_is_not_read_for_moves(self):
        """O `100.0%` do comentario tem cara de numero de lance; a linha de baixo e a que conta."""
        report = restart(f"{{ confiança 100.0% }}\n{OPENING}\n")

        self.assertEqual(1, report.stats["diagram_restarts"])

    def test_the_search_stops_at_the_next_game(self):
        self.assertEqual(0, restart(f"See below.\n=== Game 2 ===\n{OPENING}\n").stats["diagram_restarts"])
        self.assertEqual(0, restart(f'See below.\n[Event "Game 2"]\n\n{OPENING}\n').stats["diagram_restarts"])


if __name__ == "__main__":
    unittest.main()
