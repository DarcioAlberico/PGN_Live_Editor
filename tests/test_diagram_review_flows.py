"""A revisao de diagramas na janela segue a politica unica da R-505 (SPEC v3 6.4).

Tres caminhos levam a revisao manual -- o lote do botao, o duplo clique num diagrama e a
fila -- e antes eles discordavam: o lote mantinha pendente a leitura de confianca baixa
que a pessoa acabara de conferir, e o clique revisava uma copia que o projeto nao guardava.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401
from pdf_fixture import write_pdf
from PyQt6.QtWidgets import QApplication, QDialog, QMessageBox

from pgn_live_editor.chess_diagram_ocr.provenance import DiagramProvenance
from pgn_live_editor.services.diagram_ocr import DiagramRecognition
from pgn_live_editor.ui.diagram_queue_dialog import DiagramQueueDialog
from pgn_live_editor.ui.diagram_review_dialog import DiagramReviewDialog
from pgn_live_editor.ui.main_window import MainWindow

_app = QApplication.instance() or QApplication([])

# O caso real da O-02: lido com confianca alta, as duas vezes legais, o lado e chute.
FEN = "8/8/5N2/8/7p/8/8/5K1k w - - 0 1"


def _reading(**fields) -> DiagramRecognition:
    values = {
        "index": 1,
        "provenance": DiagramProvenance.from_record({"fen": FEN, "side_source": "default", "orientation_margin": 0.9}),
        "min_confidence": 0.99,
        "mean_confidence": 0.99,
        "uncertain_squares": (),
        "rotation": 0,
        "orientation_ambiguous": False,
        "is_legal": True,
        "problems": (),
        "bbox_pdf": (10.0, 10.0, 200.0, 200.0),
        "detection_source": "teste",
        "source_root": "",
    }
    return DiagramRecognition(**{**values, **fields})


def _person_confirms():
    """A pessoa abre o dialogo de revisao e confirma a posicao como esta."""
    return mock.patch.object(DiagramReviewDialog, "exec", return_value=QDialog.DialogCode.Accepted)


class ReviewFlowTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        book = write_pdf(Path(self._temp.name) / "livro.pdf", [["Diagrama 1"]])
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            self.window = MainWindow()
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.pdf_panel.close_pdf)
        mock.patch.object(self.window.diagram_ocr, "request", return_value=1).start()
        self.addCleanup(mock.patch.stopall)
        self.window.pdf_panel.open_pdf(book)
        self.window.editor_panel.load_document_text("1. e4 e5")

    def stored(self) -> dict:
        (record,) = self.window.project.state.diagram_records
        return record

    def test_a_reading_with_a_guessed_side_reaches_the_project_pending(self):
        self.window._read_diagrams_from_pdf()
        with mock.patch.object(DiagramReviewDialog, "exec", return_value=QDialog.DialogCode.Rejected):
            self.window._on_diagrams_read((0, [_reading()]))

        self.assertEqual(("pending", "default"), (self.stored()["review"], self.stored()["side_source"]))

    def test_a_doubtful_reading_the_person_confirmed_in_the_batch_is_accepted(self):
        self.window._read_diagrams_from_pdf()
        with _person_confirms():
            self.window._on_diagrams_read((0, [_reading(min_confidence=0.5)]))

        self.assertEqual(("accepted", "manual"), (self.stored()["review"], self.stored()["side_source"]))
        self.assertNotIn("revisão necessária", self.window.editor_panel.document_text())

    def test_reviewing_a_clicked_reading_is_kept_in_the_project(self):
        self.window._on_diagram_clicked(0, 50.0, 50.0)
        with _person_confirms(), mock.patch.object(self.window.chess_panel, "show_fen_position"):
            self.window._on_diagrams_read((0, [_reading(min_confidence=0.5)]))

        self.assertEqual(("accepted", "manual"), (self.stored()["review"], self.stored()["side_source"]))


class ReviewDialogTests(unittest.TestCase):
    def test_inferred_castling_enters_the_fen_only_when_the_person_confirms_it(self):
        """O-04 + R-505: o roque que so a posicao sugere e motivo de revisao e se resolve nela."""
        record = {
            "pdf_path": "livro.pdf",
            "page": 126,
            "diagram": 0,
            "fen": "4k2r/8/8/8/8/8/8/2RR2K1 b - - 0 20",
            "side_source": "caption-move",
            "castling": "k",
            "castling_source": "inferred",
            "orientation_margin": 0.9,
            "min_confidence": 0.999,
        }
        dialog = DiagramReviewDialog.for_record(record)
        self.addCleanup(dialog.deleteLater)

        self.assertEqual("Conferir: roque inferido", dialog.lbl_reasons.text())
        self.assertEqual("4k2r/8/8/8/8/8/8/2RR2K1 b - - 0 20", dialog.reviewed_fen())
        dialog.chk_castling.setChecked(True)
        self.assertEqual("4k2r/8/8/8/8/8/8/2RR2K1 b k - 0 20", dialog.reviewed_fen())


class QueueReasonsTests(unittest.TestCase):
    def test_the_queue_says_why_each_diagram_waits(self):
        record = _reading().to_record(pdf_path="livro.pdf", page=10)
        dialog = DiagramQueueDialog([record])
        self.addCleanup(dialog.deleteLater)

        headers = [dialog.table.horizontalHeaderItem(column).text() for column in range(dialog.table.columnCount())]
        self.assertEqual("lado a jogar incerto", dialog.table.item(0, headers.index("Motivos")).text())

    def test_the_queue_can_be_searched_by_reason(self):
        legal = _reading(provenance=DiagramProvenance.from_record({"fen": FEN, "side_source": "caption-move"}))
        records = [
            _reading().to_record(pdf_path="livro.pdf", page=10),
            {**legal.to_record(pdf_path="livro.pdf", page=11), "review": "pending"},
        ]
        dialog = DiagramQueueDialog(records)
        self.addCleanup(dialog.deleteLater)

        dialog.txt_filter.setText("lado a jogar")

        self.assertEqual(1, dialog.table.rowCount())
        self.assertEqual("10", dialog.table.item(0, 1).text())


if __name__ == "__main__":
    unittest.main()
