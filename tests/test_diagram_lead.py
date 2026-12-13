"""O lance impresso logo acima do diagrama abre a partida do diagrama (`core/diagram_lead.py`).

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


if __name__ == "__main__":
    unittest.main()
