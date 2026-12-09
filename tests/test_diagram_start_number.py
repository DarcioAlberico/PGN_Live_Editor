"""A partida que parte de um diagrama de PDF comeca no numero de lance que o livro imprime.

O numero da FEN de um diagrama nao e o do livro: sai de `1`, ou da legenda do proprio diagrama
quando ela traz um lance daquela vez (`chess_diagram_ocr.semantics.infer_side_to_move`). O
livro imprime o numero de verdade no primeiro lance depois do diagrama.

Parada no lance 1 enquanto o livro esta no 13, a partida lia as citacoes seguintes do livro
("compare com 6.Rd1") como continuacao, e os lances delas entravam na partida -- e no livro,
onde nao sao legais, caiam como lance nao reconhecido. A Fase 44 ja levava o numero impresso
junto quando trocava a vez, mas so quando a vez tinha sido adivinhada.

Posicoes e frases inventadas aqui: nada de texto de livro no repositorio.
"""

from __future__ import annotations

import unittest

import _isolation  # noqa: F401
import chess

from pgn_live_editor.core.diagram_text import diagram_comment, diagram_header_block, fen_came_from_diagram
from pgn_live_editor.core.issues import CITATION_COLLECTED, MOVE_NUMBER_MISMATCH
from pgn_live_editor.core.parser import TolerantParser
from pgn_live_editor.core.tokenizer import PGNTokenizer
from pgn_live_editor.services.parse_worker import ParseConfig, ParsePipeline

#: Rei e cavalo pretos, rei e torre brancas. `Nd4` so as pretas jogam; `Rd3`, so as brancas.
PLACEMENT = "4k3/8/4n3/8/8/8/3R4/4K3"

#: A vez saiu lida do PDF (legenda, texto ou legalidade), e o numero nao: `1` e o que a FEN de
#: um diagrama traz quando a legenda nao da lance nenhum.
BLACK_AT_ONE = f"{PLACEMENT} b - - 0 1"
WHITE_AT_ONE = f"{PLACEMENT} w - - 0 1"

#: A pagina continua do diagrama, numerada como o livro numera.
CONTINUES = "12...Nd4 13.Rd3 Nf5 14.Rf3 *"

#: O registro que o reconhecimento integral grava para esse diagrama: vez lida na legenda.
READ = {
    "pdf_path": "C:/livros/inventado.pdf",
    "page": 42,
    "diagram": 0,
    "fen": BLACK_AT_ONE,
    "side_to_move": "b",
    "side_source": "caption-move",
    "min_confidence": 0.99,
    "review": "pending",
    "problems": [],
}


def parse(body: str, fen: str = BLACK_AT_ONE, *, from_diagram: bool = True):
    tokens = PGNTokenizer().tokenize(body)
    return TolerantParser(locale="en").parse(tokens, start_fen=fen, start_fen_from_diagram=from_diagram)


def codes(ast) -> list[str]:
    return [issue.code for issue in ast.issues]


class HeaderTagTests(unittest.TestCase):
    def test_the_diagram_tag_authorizes_renumbering(self):
        self.assertTrue(fen_came_from_diagram({"FEN": BLACK_AT_ONE, "DiagramOCR": "0"}))

    def test_a_fen_without_the_tag_does_not(self):
        """`[FEN]` posto a mao numa partida qualquer: o numero dele e o que a pessoa escreveu."""
        self.assertFalse(fen_came_from_diagram({"FEN": BLACK_AT_ONE, "SetUp": "1"}))


class PrintedNumberTests(unittest.TestCase):
    def test_the_printed_number_becomes_the_start_number(self):
        ast = parse(CONTINUES)

        self.assertEqual(f"{PLACEMENT} b - - 0 12", ast.start_fen)
        self.assertEqual(["Nd4", "Rd3", "Nf5", "Rf3"], [move.display_san for move in ast.moves])
        self.assertEqual([], codes(ast))

    def test_a_number_printed_for_the_other_side_is_not_adopted(self):
        """`13.` e lance das brancas, e quem joga e as pretas: vez e numero sao sinais diferentes."""
        ast = parse("13.Rd3 Kd8 *")

        self.assertIsNone(ast.start_fen)

    def test_the_white_side_takes_a_white_number(self):
        ast = parse("13.Rd3 Kd8 14.Rf3 *", fen=WHITE_AT_ONE)

        self.assertEqual(f"{PLACEMENT} w - - 0 13", ast.start_fen)

    def test_a_book_that_prints_no_number_leaves_the_fen_alone(self):
        ast = parse("{Quem joga agora?} Nd4 Rd3 *")

        self.assertIsNone(ast.start_fen)

    def test_a_number_that_the_fen_already_has_changes_nothing(self):
        """Legenda com lance desta vez: o reconhecimento ja pos o numero do livro na FEN."""
        ast = parse(CONTINUES, fen=f"{PLACEMENT} b - - 0 12")

        self.assertIsNone(ast.start_fen)

    def test_the_printed_number_wins_over_the_number_of_the_caption(self):
        """A legenda numera o lance que ela cita; o livro numera o primeiro lance da partida."""
        ast = parse(CONTINUES, fen=f"{PLACEMENT} b - - 0 9")

        self.assertEqual(f"{PLACEMENT} b - - 0 12", ast.start_fen)

    def test_a_fen_put_by_hand_keeps_its_number(self):
        ast = parse(CONTINUES, from_diagram=False)

        self.assertIsNone(ast.start_fen)

    def test_the_standard_starting_position_keeps_move_one(self):
        """Diagrama lido como tabuleiro intocado: o lance 1 dele e de verdade.

        Acontece em pagina de sumario, onde o numero impresso ao lado e numero de linha.
        """
        ast = parse("7.d3 e6 *", fen=chess.STARTING_FEN)

        self.assertIsNone(ast.start_fen)

    def test_a_number_after_the_first_move_is_not_the_start_number(self):
        """So o numero impresso **antes** do primeiro lance diz de onde a partida parte."""
        ast = parse("Nd4 13.Rd3 *")

        self.assertIsNone(ast.start_fen)


class QuotedLineTests(unittest.TestCase):
    """O que a numeracao certa compra: a citacao do livro continua sendo citacao."""

    BODY = "12...Nd4 Rd3 Nf5 {Compare} 6.Rd1 Nd4 Rd2 Nf5 *"

    def test_a_line_the_book_quotes_stays_a_comment(self):
        ast = parse(self.BODY)

        self.assertEqual(["Nd4", "Rd3", "Nf5"], [move.display_san for move in ast.moves])
        self.assertEqual([CITATION_COLLECTED], codes(ast))
        self.assertIn("Compare 6. Rd1 Nd4 Rd2 Nf5", ast.moves[-1].comments_after)

    def test_at_move_one_the_same_line_is_read_as_the_game(self):
        """O defeito desta fase, com a partida parada no lance 1: `6.` vem **depois** de `2.`."""
        ast = parse(self.BODY, from_diagram=False)

        self.assertEqual(["Nd4", "Rd3", "Nf5", "Rd1", "Nd4", "Rd2", "Nf5"], [m.display_san for m in ast.moves])
        self.assertEqual([MOVE_NUMBER_MISMATCH], codes(ast))


class ThroughThePipelineTests(unittest.TestCase):
    """O cabecalho do bloco e o parser ligados como o livro os liga (`ParsePipeline`)."""

    def analyse(self, text: str):
        analyses = ParsePipeline(ParseConfig.build(locale="en")).analyze_all(text)
        return next(analysis for analysis in analyses if "FEN" in analysis.segment.headers)

    def test_the_exported_fen_carries_the_number_of_the_book(self):
        text = (
            "{ PDF página 42 }\nTexto inventado da página.\n"
            + diagram_comment(READ, problems=False)
            + "\n"
            + diagram_header_block(READ)
            + f"\n\n{CONTINUES}\n"
        )

        analysis = self.analyse(text)

        self.assertEqual(f"{PLACEMENT} b - - 0 12", analysis.start_fen)
        self.assertEqual(f"{PLACEMENT} b - - 0 12", dict(analysis.ast.headers)["FEN"])
        self.assertEqual(4, analysis.move_count)

    def test_a_fen_written_by_hand_is_exported_as_the_person_wrote_it(self):
        text = f'[Event "Inventado"]\n[FEN "{BLACK_AT_ONE}"]\n[SetUp "1"]\n\n{CONTINUES}\n'

        analysis = self.analyse(text)

        self.assertEqual(BLACK_AT_ONE, analysis.start_fen)
        self.assertEqual(BLACK_AT_ONE, dict(analysis.ast.headers)["FEN"])


if __name__ == "__main__":
    unittest.main()
