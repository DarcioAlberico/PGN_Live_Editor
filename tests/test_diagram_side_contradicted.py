"""O diagrama cuja vez lida o lance seguinte contraria volta para a fila de revisao.

O leitor de diagrama le de quem e a vez na legenda, na prosa ao lado, ou da legalidade da
posicao (`chess_diagram_ocr.semantics`). Quando ele erra, o livro diz logo embaixo: o lance
que vem depois do diagrama e do outro lado -- numerado das pretas sobre uma FEN de brancas,
ou legal so com a vez trocada. Nos quatro livros de teste isso acontece em 33 dos 268
diagramas cuja vez nao foi chutada, e nada acontecia: o bloco ficava no texto com a vez
errada e o registro, sem outro motivo de revisao, saia aceito.

Agora ele volta para a fila com esse motivo. **A posicao nao muda**: a contradicao diz que
uma das duas leituras errou -- a do tabuleiro ou a do lance --, e nao qual. Decisao de pessoa
continua de pe, e e por isso que o aceite humano depois da contradicao fica.
"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401
import chess

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox  # noqa: E402
from window_driver import convert_book, trigger  # noqa: E402

from pgn_live_editor.chess_diagram_ocr.provenance import ReviewReason  # noqa: E402
from pgn_live_editor.core.book_import import BookImportOptions, convert_book_text  # noqa: E402
from pgn_live_editor.core.diagram_merge import apply_diagram_verdicts, merge_confirmed_diagrams  # noqa: E402
from pgn_live_editor.core.diagram_review import (  # noqa: E402
    pending_records,
    record_review_reasons,
    set_review_state,
)
from pgn_live_editor.core.diagram_text import diagram_block  # noqa: E402
from pgn_live_editor.services.project_service import Project, load_project, save_project  # noqa: E402
from pgn_live_editor.ui.main_window import MainWindow  # noqa: E402

_app = QApplication.instance() or QApplication([])

#: A posicao depois de `1.e4 e5 2.Nf3 Nc6`, com as brancas na vez. O livro que imprime
#: `3...a6` embaixo dela esta dizendo que jogam as pretas.
WHITE_TO_MOVE = "r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 3 3"

#: Lido da legenda (`caption-move`), confiante, orientacao folgada, nada reparado: sem o lance
#: seguinte a politica da R-505 nao tem motivo nenhum e o registro sai **aceito**.
READ = {
    "pdf_path": "C:/livros/exemplo.pdf",
    "page": 12,
    "diagram": 1,
    "fen": WHITE_TO_MOVE,
    "placement": WHITE_TO_MOVE.split()[0],
    "side_to_move": "w",
    "side_source": "caption-move",
    "min_confidence": 0.97,
    "orientation_margin": 0.8,
    "castling_source": "text",
    "is_legal": True,
    "review": "accepted",
    "problems": [],
}

#: Lances de abertura de outra partida: nenhuma das posicoes deles e a do diagrama, entao o
#: bloco nao junta e continua abrindo a partida que o segue (`diagram_merge`).
BEFORE = "1.d4 d5 2.c4 e6 3.Nc3 Nf6"


def page_text(record: dict, after: str) -> str:
    """A pagina como o reconhecimento integral a escreve: os lances, o bloco e o que vem depois."""
    return f"{{ PDF página 12 }}\n{BEFORE}\n{diagram_block(record)}{after}\n"


def convert(record: dict, after: str, records: list[dict] | None = None):
    """Converte a pagina e leva o resultado aos registros, como o controlador faz."""
    report = convert_book_text(page_text(record, after), BookImportOptions(locale="en"))
    return apply_diagram_verdicts(
        report.text, records if records is not None else [dict(record)], report.diagram_verdicts
    )


def verdict_of(record: dict, after: str):
    """O veredito do unico bloco de diagrama desta pagina."""
    result = merge_confirmed_diagrams(convert_book_text(page_text(record, after), BookImportOptions(locale="en")).text)
    return result.verdicts[0]


class EvidenceTests(unittest.TestCase):
    """O que faz do lance seguinte um lance do outro lado, e o que nao faz.

    A condicao de fundo e o outro lado poder joga-lo. Sobre ela, dois desempates: o numero
    impresso o da ao outro lado, ou a vez como foi lida nao o joga.
    """

    def test_the_printed_number_says_black_over_a_white_position(self):
        """`3...` embaixo de uma FEN de brancas, com um lance que as duas cores jogam."""
        self.assertTrue(verdict_of(READ, "3...Nd4 4.Nxd4").side_contradicted)

    def test_a_move_only_the_other_side_can_play(self):
        """Sem numero impresso: `Qh4` nao e lance das brancas nesta posicao, e e das pretas."""
        self.assertTrue(verdict_of(READ, "Qh4 4.Nc3").side_contradicted)

    def test_the_printed_number_agreeing_with_the_reading_is_no_contradiction(self):
        self.assertFalse(verdict_of(READ, "3.Bb5 a6 4.Ba4").side_contradicted)

    def test_a_move_neither_side_can_play_is_nobodys_move(self):
        """O livro que repete embaixo do diagrama os lances que levaram a ele, numerados do 1.

        `Nd5` nao e lance de nenhuma das duas cores nesta posicao, e o numero das pretas
        sozinho mandava o diagrama de volta a fila: dois dos quatro casos conferidos a mao nos
        livros do dono eram deste tipo, com a vez lida certa.
        """
        self.assertFalse(verdict_of(READ, "3...Nd5 4.Nxd5").side_contradicted)

    def test_a_move_legal_as_read_is_no_contradiction(self):
        self.assertFalse(verdict_of(READ, "Bb5 a6").side_contradicted)

    def test_a_page_with_no_move_after_the_diagram_is_no_contradiction(self):
        self.assertFalse(verdict_of(READ, "Veja a posição acima.").side_contradicted)

    def test_a_guessed_side_is_left_to_the_parser(self):
        """`default` e o unico lado que o parser troca sozinho, e avisa (Fase 44)."""
        self.assertFalse(verdict_of({**READ, "side_source": "default"}, "3...Nd4").side_contradicted)

    def test_a_side_read_from_the_question_is_contradicted_like_any_other_reading(self):
        """A pergunta do livro é leitura de página: o lance seguinte a desmente como a qualquer uma."""
        self.assertTrue(verdict_of({**READ, "side_source": "question"}, "3...Nd4").side_contradicted)

    def test_a_side_the_person_decided_is_not_contradicted(self):
        """Revisada a mao, a FEN e decisao da pessoa: nao ha leitura a desmentir."""
        self.assertFalse(verdict_of({**READ, "side_source": "manual"}, "3...Nd4").side_contradicted)

    def test_the_position_that_does_not_form_with_the_turn_flipped(self):
        """As pretas em xeque com as brancas na vez: a vez lida e a unica legal, e esta certa."""
        checked = "4k3/8/8/8/8/8/4R3/4K3 w - - 0 1"
        record = {**READ, "fen": checked, "placement": checked.split()[0]}

        self.assertFalse(verdict_of(record, "Re8#").side_contradicted)


class RecordTests(unittest.TestCase):
    """O que a contradicao faz ao registro do projeto, e o que ela nao faz."""

    def test_the_diagram_goes_back_to_the_review_queue(self):
        records = [dict(READ)]

        acceptance = convert(READ, "3...Nd4 4.Nxd4", records)

        self.assertEqual("pending", records[0]["review"])
        self.assertEqual(records, pending_records(records))
        self.assertEqual((records[0],), acceptance.contradicted)

    def test_the_queue_says_why(self):
        records = [dict(READ)]

        convert(READ, "3...Nd4 4.Nxd4", records)

        self.assertEqual([ReviewReason.SIDE_CONTRADICTED], record_review_reasons(records[0]))

    def test_the_position_does_not_change(self):
        records = [dict(READ)]

        convert(READ, "3...Nd4 4.Nxd4", records)

        self.assertEqual(WHITE_TO_MOVE, records[0]["fen"])
        self.assertEqual("w", records[0]["side_to_move"])
        self.assertEqual("caption-move", records[0]["side_source"])

    def test_the_block_in_the_text_asks_for_review_again(self):
        """O texto convertido traz o bloco como a leitura o escreveu, que era "aceito"."""
        records = [dict(READ)]

        acceptance = convert(READ, "3...Nd4 4.Nxd4", records)

        self.assertIn('[DiagramOCRReview "1"]', acceptance.text)
        self.assertIn("revisão necessária", acceptance.text)

    def test_a_diagram_the_moves_agree_with_stays_accepted(self):
        records = [dict(READ)]

        acceptance = convert(READ, "3.Bb5 a6 4.Ba4", records)

        self.assertEqual("accepted", records[0]["review"])
        self.assertEqual((), acceptance.contradicted)
        self.assertNotIn("side_contradicted", records[0])


class HumanDecisionTests(unittest.TestCase):
    """Decisao de pessoa nao e sobreposta, nem na primeira conversao nem na reconversao."""

    def test_an_accept_after_the_contradiction_survives_a_reconversion(self):
        """Converter, desfazer e converter nas outras opcoes e o uso normal do dialogo."""
        records = [dict(READ)]
        convert(READ, "3...Nd4 4.Nxd4", records)
        set_review_state(records, ("C:/livros/exemplo.pdf", 12, 1), "accepted")

        acceptance = convert(READ, "3...Nd4 4.Nxd4", records)

        self.assertEqual("accepted", records[0]["review"])
        self.assertEqual((), acceptance.contradicted)

    def test_a_rejected_diagram_stays_rejected(self):
        records = [{**READ, "review": "rejected"}]

        acceptance = convert(READ, "3...Nd4 4.Nxd4", records)

        self.assertEqual("rejected", records[0]["review"])
        self.assertEqual((), acceptance.contradicted)

    def test_an_ignored_diagram_stays_ignored(self):
        records = [{**READ, "review": "ignored"}]

        convert(READ, "3...Nd4 4.Nxd4", records)

        self.assertEqual("ignored", records[0]["review"])


class MergedDiagramTests(unittest.TestCase):
    """O diagrama que a propria partida alcanca nao e julgado por esta regra."""

    def test_the_merged_diagram_is_never_contradicted(self):
        """A vez dele passa a vir dos lances, e nao ha mais leitura a contradizer (Fase 44)."""
        board = chess.Board()
        for move in ("d4", "d5", "c4", "e6", "Nc3", "Nf6"):
            board.push_san(move)
        reached = {
            **READ,
            "fen": board.fen(),
            "placement": board.board_fen(),
            "side_to_move": "w",
            "review": "pending",
        }
        records = [dict(reached)]

        acceptance = convert(reached, "7.Bg5 Be7", records)

        self.assertEqual((records[0],), acceptance.accepted)
        self.assertEqual((), acceptance.contradicted)
        self.assertEqual("moves", records[0]["side_source"])


class ProjectTests(unittest.TestCase):
    def test_the_reason_survives_saving_and_reopening_the_project(self):
        """Sem isso a fila reabria dizendo "nenhum" motivo ao lado de um diagrama pendente."""
        records = [dict(READ)]
        convert(READ, "3...Nd4 4.Nxd4", records)
        project = Project(raw_text="x")
        project.state.diagram_records = records

        with tempfile.TemporaryDirectory() as folder:
            reopened = load_project(save_project(project, Path(folder) / "t.plez"))

        self.assertEqual([ReviewReason.SIDE_CONTRADICTED], record_review_reasons(reopened.state.diagram_records[0]))


class WindowTests(unittest.TestCase):
    """O caminho real: Estrutura > Converter texto de livro..., com os registros no projeto."""

    def setUp(self):
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            self.window = MainWindow()
        self.addCleanup(self.window.deleteLater)
        self.window.project.state.diagram_records = [dict(READ)]
        self.window.editor_panel.load_document_text(page_text(READ, "3...Nd4 4.Nxd4"))

    @property
    def records(self) -> list[dict]:
        return self.window.project.state.diagram_records

    def test_converting_the_book_puts_the_diagram_in_the_review_queue(self):
        convert_book(self.window)

        self.assertEqual(self.records, pending_records(self.records))
        self.assertEqual(WHITE_TO_MOVE, self.records[0]["fen"])

    def test_the_status_bar_says_why_they_came_back(self):
        convert_book(self.window)

        self.assertIn(
            "1 voltaram à revisão: o lance seguinte contraria o lado lido",
            self.window.statusBar().currentMessage(),
        )

    def test_exporting_warns_about_the_diagram_that_came_back(self):
        """A contagem de pendentes da exportacao e a mesma fila (`confirm_diagram_export`)."""
        convert_book(self.window)

        with (
            mock.patch.object(QMessageBox, "warning", return_value=QMessageBox.StandardButton.Cancel) as warned,
            mock.patch.object(QFileDialog, "getSaveFileName", return_value=("", "")),
        ):
            trigger(self.window, "Exportar o livro num arquivo...")

        self.assertIn("1 posição(ões) de diagrama ainda pendente(s)", warned.call_args.args[2])


if __name__ == "__main__":
    unittest.main()
