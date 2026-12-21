"""O roque que a posicao do diagrama lido de PDF permite, e o aviso de que ele foi deduzido.

Todo diagrama lido saia com roque `-`, e por isso o `O-O` que o livro joga logo depois dele
era ilegal: nos quatro livros de teste, 270 roques em 1 525 diagramas. Rei e torre nas casas
de origem passam a dar o direito, como ja faziam no diagrama de fonte da Fase 42
(`core/font_diagram.deduced_castling`), e o bloco diz no `[DiagramOCRCastling]` que o direito
saiu dali -- e isso que faz o parser avisar em vez de deduzir calado.

E a resposta do projeto ao achado O-04 da auditoria, que apontava o roque deduzido so pela
posicao: ele entra no FEN e vai para revisao, em vez de ficar fora dele esperando confirmacao.

A deducao erra quando o rei ou a torre andou e voltou antes da pagina. Medido nos diagramas
que a propria partida do livro confirma, erra em 2 de 93.

Posicoes e linhas inventadas aqui: nada de texto de livro no repositorio.
"""

from __future__ import annotations

import unittest

import _isolation  # noqa: F401
import chess

from pgn_live_editor.chess_diagram_ocr.provenance import record_fen
from pgn_live_editor.core.diagram_review import apply_manual_fen
from pgn_live_editor.core.diagram_text import (
    castling_was_deduced,
    diagram_comment,
    diagram_header_block,
    sync_reviewed_blocks,
)
from pgn_live_editor.core.issues import DIAGRAM_CASTLING_DEDUCED, UNRECOGNIZED_MOVE
from pgn_live_editor.core.parser import TolerantParser
from pgn_live_editor.core.text_ops import apply_edits
from pgn_live_editor.core.tokenizer import PGNTokenizer
from pgn_live_editor.services.parse_worker import ParseConfig, ParsePipeline

#: Os dois reis e as quatro torres nas casas de origem: a leitura deduz `KQkq`.
PLACEMENT = "r3k2r/ppp2ppp/2n5/8/8/2N5/PPP2PPP/R3K2R"
DEDUCED_FEN = f"{PLACEMENT} w KQkq - 0 10"

#: Como a mesma leitura saia antes desta fase, e como um bloco de projeto antigo ainda esta.
OLD_FEN = f"{PLACEMENT} w - - 0 10"

#: A pagina continua do diagrama com os dois roques.
CONTINUES = "10.O-O Nd4 11.Rab1 O-O-O *"

#: O registro que o reconhecimento integral grava para esse diagrama.
DEDUCED = {
    "pdf_path": "C:/livros/inventado.pdf",
    "page": 42,
    "diagram": 0,
    "fen": DEDUCED_FEN,
    "side_to_move": "w",
    "side_source": "caption-move",
    "castling": "KQkq",
    "castling_source": "inferred",
    "min_confidence": 0.99,
    "review": "pending",
    "problems": [],
}

#: Um diagrama em que nenhum roque cabe: nada a deduzir e nada a avisar.
NO_CASTLING = {
    **DEDUCED,
    "diagram": 1,
    "fen": "4k3/8/8/8/8/8/8/4K2R w - - 0 10",
    "castling": "-",
    "castling_source": "none",
}


def parse(body: str, fen: str = DEDUCED_FEN, *, deduced: bool = True):
    tokens = PGNTokenizer().tokenize(body)
    return TolerantParser(locale="en").parse(tokens, start_fen=fen, start_castling_deduced=deduced)


def codes(ast) -> list[str]:
    return [issue.code for issue in ast.issues]


def block_text(record) -> str:
    return diagram_comment(record, problems=False) + "\n" + diagram_header_block(record) + "\n"


class RecordFenTests(unittest.TestCase):
    """O registro gravado antes desta fase guarda o direito em `castling` e um `-` no `fen`."""

    def test_an_old_record_gets_the_deduced_castling_back_into_its_fen(self):
        older = {**DEDUCED, "fen": OLD_FEN}

        self.assertEqual(DEDUCED_FEN, record_fen(older))

    def test_a_reading_that_already_carries_the_right_is_left_alone(self):
        self.assertEqual(DEDUCED_FEN, record_fen(DEDUCED))

    def test_a_position_with_no_right_to_deduce_is_left_alone(self):
        self.assertEqual(NO_CASTLING["fen"], record_fen(NO_CASTLING))

    def test_a_fen_the_person_confirmed_is_never_touched(self):
        """`apply_manual_fen` troca o FEN e deixa `castling_source` descrevendo a leitura."""
        reviewed = {**DEDUCED, "fen": OLD_FEN}
        apply_manual_fen(reviewed, OLD_FEN)

        self.assertEqual(OLD_FEN, record_fen(reviewed))

    def test_a_torn_fen_comes_back_as_it_is_without_raising(self):
        """R-903: o registro viaja em JSON e um campo torto nao pode levar a entrega embora.

        Volta o campo como esta, pelo mesmo `str()` que o bloco de cabecalho sempre usou: nao
        ha roque a devolver a um FEN que nao tem campo de roque.
        """
        for fen in (None, "", "sem campos", 17, "8/8/8/8/8/8/8/8 w - -"):
            with self.subTest(fen=fen):
                self.assertEqual(str(fen), record_fen({**DEDUCED, "fen": fen}))

    def test_a_record_with_no_fen_at_all_comes_back_empty(self):
        self.assertEqual("", record_fen({"castling": "KQkq", "castling_source": "inferred"}))

    def test_the_repaired_fen_is_a_legal_position(self):
        """O direito saiu da propria colocacao de pecas, entao devolve-lo nao a torna ilegal."""
        board = chess.Board(record_fen({**DEDUCED, "fen": OLD_FEN}))

        self.assertTrue(board.is_valid())


class HeaderTagTests(unittest.TestCase):
    def test_the_block_says_the_castling_was_deduced(self):
        self.assertIn('[DiagramOCRCastling "1"]', diagram_header_block(DEDUCED))

    def test_a_diagram_with_no_castling_to_deduce_says_so(self):
        self.assertIn('[DiagramOCRCastling "0"]', diagram_header_block(NO_CASTLING))

    def test_a_reviewed_diagram_says_the_castling_is_no_longer_deduced(self):
        """A FEN passou a ser a da pessoa; o `castling` do registro descreve a leitura antiga."""
        reviewed = dict(DEDUCED)
        apply_manual_fen(reviewed, f"{PLACEMENT} b KQkq - 0 10")

        self.assertEqual("inferred", reviewed["castling_source"])
        self.assertIn('[DiagramOCRCastling "0"]', diagram_header_block(reviewed))

    def test_a_record_without_the_fields_says_the_castling_was_not_deduced(self):
        """Projeto gravado antes da R-504: sem origem de roque nao ha deducao a declarar."""
        older = {key: value for key, value in DEDUCED.items() if key not in ("castling", "castling_source")}

        self.assertIn('[DiagramOCRCastling "0"]', diagram_header_block(older))

    def test_only_the_flag_authorizes_warning(self):
        self.assertTrue(castling_was_deduced({"DiagramOCRCastling": "1"}))
        for value in ("0", "inferred", "KQkq", ""):
            with self.subTest(value=value):
                self.assertFalse(castling_was_deduced({"DiagramOCRCastling": value}))

    def test_a_header_without_the_tag_does_not_authorize_warning(self):
        """Bloco de uma versao anterior, ou `[FEN]` posto a mao pela pessoa."""
        self.assertFalse(castling_was_deduced({"FEN": DEDUCED_FEN, "SetUp": "1"}))


class ReviewFollowsTheTagTests(unittest.TestCase):
    """A revisao a mao tem de apagar o `1` do texto, senao o parser avisa por cima dela."""

    def test_reviewing_by_hand_rewrites_the_tag(self):
        reviewed = dict(DEDUCED)
        apply_manual_fen(reviewed, f"{PLACEMENT} b KQkq - 0 10")
        text = block_text(DEDUCED)

        result = apply_edits(text, sync_reviewed_blocks(text, [(DEDUCED, reviewed)]).edits)

        self.assertIn('[DiagramOCRCastling "0"]', result)
        self.assertNotIn('[DiagramOCRCastling "1"]', result)

    def test_a_block_written_without_the_tag_still_follows_the_review(self):
        """Texto de um projeto antigo: a revisao continua chegando ao FEN."""
        reviewed = dict(DEDUCED)
        apply_manual_fen(reviewed, f"{PLACEMENT} b KQkq - 0 10")
        older = block_text(DEDUCED).replace('[DiagramOCRCastling "1"]\n', "")

        sync = sync_reviewed_blocks(older, [(DEDUCED, reviewed)])

        self.assertEqual([], sync.left_alone)
        self.assertIn(f'[FEN "{reviewed["fen"]}"]', apply_edits(older, sync.edits))

    def test_a_tag_changed_by_hand_leaves_the_whole_block_alone(self):
        reviewed = dict(DEDUCED)
        apply_manual_fen(reviewed, f"{PLACEMENT} b KQkq - 0 10")
        changed = block_text(DEDUCED).replace('[DiagramOCRCastling "1"]', '[DiagramOCRCastling "eu conferi"]')

        sync = sync_reviewed_blocks(changed, [(DEDUCED, reviewed)])

        self.assertEqual(([], [reviewed]), (sync.edits, sync.left_alone))


class DeducedCastlingWarningTests(unittest.TestCase):
    def test_the_castling_the_book_plays_is_legal_and_warned(self):
        """O achado O-04 por inteiro: o direito que so a posicao permite entra no FEN e avisa."""
        ast = parse(CONTINUES)

        self.assertEqual(["O-O", "Nd4", "Rab1", "O-O-O"], [move.display_san for move in ast.moves])
        self.assertEqual([DIAGRAM_CASTLING_DEDUCED], codes(ast))

    def test_the_warning_spells_the_letters_and_what_they_mean(self):
        issue = parse(CONTINUES).issues[0]

        self.assertEqual("warning", issue.severity)
        self.assertIn("(KQkq)", issue.message)
        self.assertIn("brancas do lado do rei", issue.message)
        self.assertIn("pretas do lado da dama", issue.message)

    def test_the_warning_points_to_where_the_game_starts(self):
        """O bloco nao esta no movetext: o primeiro lance e o lugar mais perto dele."""
        issue = parse(CONTINUES).issues[0]

        self.assertEqual("10.", CONTINUES[issue.raw_start : issue.raw_end])

    def test_a_position_with_no_deduced_right_is_not_warned(self):
        """Nada a deduzir, nada a avisar -- a mesma regra do diagrama de fonte."""
        ast = parse("10.Rh4 Kd8 *", fen="4k3/8/8/8/8/8/8/4K2R w - - 0 10")

        self.assertEqual([], codes(ast))

    def test_a_castling_that_was_read_or_written_is_not_warned(self):
        """`[FEN]` posto a mao, ou bloco revisado: o direito nao e deducao desta leitura."""
        ast = parse(CONTINUES, deduced=False)

        self.assertEqual(["O-O", "Nd4", "Rab1", "O-O-O"], [move.display_san for move in ast.moves])
        self.assertEqual([], codes(ast))


class OldBlocksStayAsTheyAreTests(unittest.TestCase):
    """Bloco gravado antes desta fase: o `-` dele continua valendo, e calado."""

    def test_the_castling_stays_denied_and_nothing_is_warned(self):
        ast = parse(CONTINUES, fen=OLD_FEN, deduced=False)

        self.assertNotIn(DIAGRAM_CASTLING_DEDUCED, codes(ast))
        self.assertEqual(UNRECOGNIZED_MOVE, codes(ast)[0])

    def test_reading_the_pdf_page_again_is_what_gives_the_right(self):
        """O caminho de sair do `-`: a leitura de hoje grava o direito e a tag no bloco novo."""
        self.assertIn('[FEN "r3k2r/ppp2ppp/2n5/8/8/2N5/PPP2PPP/R3K2R w KQkq - 0 10"]', diagram_header_block(DEDUCED))


class ThroughThePipelineTests(unittest.TestCase):
    """O cabecalho do bloco e o parser ligados como o livro os liga (`ParsePipeline`)."""

    def analyse(self, record):
        text = "{ PDF página 42 }\nTexto inventado da página.\n" + block_text(record) + f"\n{CONTINUES}\n"
        analyses = ParsePipeline(ParseConfig.build(locale="en")).analyze_all(text)
        return next(analysis for analysis in analyses if "DiagramOCR" in analysis.segment.headers)

    def test_the_exported_fen_carries_the_deduced_castling(self):
        analysis = self.analyse(DEDUCED)

        self.assertEqual(DEDUCED_FEN, analysis.start_fen)
        self.assertEqual(DEDUCED_FEN, dict(analysis.ast.headers)["FEN"])
        self.assertEqual(4, analysis.move_count)
        self.assertEqual([DIAGRAM_CASTLING_DEDUCED], codes(analysis.ast))

    def test_a_reviewed_block_keeps_the_castling_the_person_decided_without_warning(self):
        reviewed = dict(DEDUCED)
        apply_manual_fen(reviewed, f"{PLACEMENT} w KQkq - 0 10")
        analysis = self.analyse(reviewed)

        self.assertEqual(chess.Board(str(reviewed["fen"])).fen(), analysis.start_fen)
        self.assertEqual(4, analysis.move_count)
        self.assertNotIn(DIAGRAM_CASTLING_DEDUCED, codes(analysis.ast))


if __name__ == "__main__":
    unittest.main()
