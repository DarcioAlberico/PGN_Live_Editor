"""Rejeitar e ignorar um diagrama na fila ficam ditos no bloco dele (defeito da Fase 20).

Os dois botoes gravavam `DiagramOCRReview "0"` -- o mesmo valor de um diagrama aceito.
`"1"` quer dizer "pede olho humano" (`services/diagram_ocr.py`), logo `"0"` le-se como
"conferido e em ordem": o PGN exportado dizia que a leitura rejeitada estava boa, e a
decisao sumia para quem lesse o texto. Agora o bloco diz qual foi a decisao.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401
from pdf_fixture import write_pdf
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication, QMessageBox
from window_driver import open_project, save_project_as, trigger

from pgn_live_editor.chess_diagram_ocr.provenance import DiagramProvenance
from pgn_live_editor.services.diagram_ocr import DiagramRecognition
from pgn_live_editor.services.export_service import build_book_pgn
from pgn_live_editor.services.parse_worker import build_games_for_export
from pgn_live_editor.ui.main_window import MainWindow

_app = QApplication.instance() or QApplication([])

FEN = "8/8/5N2/8/7p/8/8/5K1k w - - 0 1"


def _reading() -> DiagramRecognition:
    """A leitura pendente so pelo lado, como a da O-02: e o que a fila mostra."""
    return DiagramRecognition(
        index=1,
        provenance=DiagramProvenance.from_record({"fen": FEN, "side_source": "default", "orientation_margin": 0.9}),
        min_confidence=0.99,
        mean_confidence=0.99,
        uncertain_squares=(),
        rotation=0,
        orientation_ambiguous=False,
        is_legal=True,
        problems=(),
        bbox_pdf=(10.0, 10.0, 200.0, 200.0),
        detection_source="teste",
        source_root="",
    )


def _when_modal_opens(action):
    """Roda `action(dialogo)` e fecha o dialogo assim que o proximo modal abrir."""

    def run():
        dialog = QApplication.activeModalWidget()
        if dialog is not None:
            action(dialog)
            dialog.done(0)

    QTimer.singleShot(0, run)


def _diagram_block(text: str) -> str:
    """O bloco que a janela escreveu para o diagrama, do `[Event]` ao `[DiagramOCRReview]`."""
    start = text.index('[Event "PDF Diagram OCR"]')
    end = text.find("\n", text.index("[DiagramOCRReview", start))
    return text[start : end if end >= 0 else len(text)]


class RejectAndIgnoreTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.tmp = Path(self._temp.name)
        self.book = write_pdf(self.tmp / "livro.pdf", [["Diagrama 1"]])
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            self.window = MainWindow()
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.pdf_panel.close_pdf)
        mock.patch.object(self.window.diagram_ocr, "request", return_value=1).start()
        self.addCleanup(mock.patch.stopall)
        self.window.pdf_panel.open_pdf(self.book)
        self.editor = self.window.editor_panel
        # O PDF inteiro chega com um diagrama pendente na pagina 10.
        self.window.full_pdf_recognition.finished_signal.emit(
            [
                {
                    "page": 10,
                    "text": "Texto da página.",
                    "diagrams": [_reading().to_record(pdf_path=str(self.book), page=10)],
                }
            ]
        )

    def decide_in_queue(self, button: str) -> None:
        """Abre a fila, clica o botao da primeira linha e fecha."""

        def decide(dialog):
            # O diagrama daqui so espera pelo lado, e a fila abre nas pendencias de leitura.
            dialog.cmb_state.setCurrentIndex(dialog.cmb_state.findData("pending"))
            dialog.table.selectRow(0)
            getattr(dialog, button).click()

        _when_modal_opens(decide)
        trigger(self.window, "Fila de revisão de diagramas...")

    def stored(self) -> dict:
        (record,) = self.window.project.state.diagram_records
        return record

    def test_rejecting_says_so_in_the_block_instead_of_passing_for_reviewed(self):
        self.decide_in_queue("btn_reject")

        block = _diagram_block(self.editor.document_text())
        self.assertEqual("rejected", self.stored()["review"])
        self.assertIn('[DiagramOCRReview "rejected"]', block)
        self.assertNotIn('[DiagramOCRReview "0"]', block)

    def test_ignoring_says_so_in_the_block(self):
        self.decide_in_queue("btn_ignore")

        block = _diagram_block(self.editor.document_text())
        self.assertEqual("ignored", self.stored()["review"])
        self.assertIn('[DiagramOCRReview "ignored"]', block)
        self.assertNotIn('[DiagramOCRReview "0"]', block)

    def test_the_decision_reaches_the_exported_book_pgn(self):
        """A rejeicao fica no texto e tira a partida do arquivo (quarentena, Fase 27)."""
        self.decide_in_queue("btn_reject")

        pgn, report = build_book_pgn(build_games_for_export(self.editor.analyze_whole_book()))
        self.assertNotIn(FEN, pgn)
        self.assertEqual(["livro.pdf - página 10/d.1"], [left_out.label for left_out in report.quarantined])

    def test_the_ignored_diagram_keeps_its_fen_in_the_exported_book_pgn(self):
        """Ignorar e decisao da pessoa sobre a fila, nao sobre a posicao: o FEN lido segue indo."""
        self.decide_in_queue("btn_ignore")

        pgn, report = build_book_pgn(build_games_for_export(self.editor.analyze_whole_book()))
        self.assertIn('[DiagramOCRReview "ignored"]', pgn)
        self.assertIn(FEN, pgn)
        self.assertEqual([], report.quarantined)

    def test_the_decision_survives_save_and_reopen(self):
        self.decide_in_queue("btn_reject")
        path = self.tmp / "trabalho.plez"
        save_project_as(self.window, path)

        open_project(self.window, path)

        self.assertEqual("rejected", self.stored()["review"])
        self.assertIn('[DiagramOCRReview "rejected"]', _diagram_block(self.editor.document_text()))

    def test_accepting_still_writes_the_reviewed_mark(self):
        """O valor binario continua para quem so precisa saber se pede olho humano."""
        self.decide_in_queue("btn_accept")

        self.assertIn('[DiagramOCRReview "0"]', _diagram_block(self.editor.document_text()))


if __name__ == "__main__":
    unittest.main()
