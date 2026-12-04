"""O resultado do OCR de diagramas vai para onde foi pedido (R-306).

U-14: o resultado era inserido no cursor e no PDF do momento em que
**chegava**: trocar de PDF com o OCR em andamento punha os diagramas do livro
A no texto do livro B, gravados como sendo do B. E um duplo clique num
diagrama durante a leitura do botao substituia o pedido -- o lote sumia.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401
from pdf_fixture import write_pdf
from PyQt6.QtWidgets import QApplication, QMessageBox
from window_driver import status_messages, trigger

from pgn_live_editor.chess_diagram_ocr.provenance import DiagramProvenance
from pgn_live_editor.services.diagram_ocr import DiagramRecognition
from pgn_live_editor.ui.main_window import MainWindow

_app = QApplication.instance() or QApplication([])

START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR"


def diagram(index: int = 1, bbox=(10.0, 10.0, 200.0, 200.0)) -> DiagramRecognition:
    return DiagramRecognition(
        index=index,
        provenance=DiagramProvenance.from_record({"fen": f"{START} w KQkq - 0 1"}),
        min_confidence=0.99,
        mean_confidence=0.99,
        uncertain_squares=(),
        rotation=0,
        orientation_ambiguous=False,
        is_legal=True,
        problems=(),
        bbox_pdf=bbox,
        detection_source="teste",
        source_root="",
    )


class DiagramDestinationTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        tmp = Path(self._temp.name)
        self.book_a = write_pdf(tmp / "a.pdf", [["Diagrama 1"], ["Diagrama 2"]])
        self.book_b = write_pdf(tmp / "b.pdf", [["Outro livro"]])
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            self.window = MainWindow()
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.pdf_panel.close_pdf)
        self.requests = mock.patch.object(self.window.diagram_ocr, "request", return_value=1).start()
        self.addCleanup(mock.patch.stopall)
        self.window.pdf_panel.open_pdf(self.book_a)
        self.window.editor_panel.load_document_text("1. e4 e5")

    def arrive(self, *results: DiagramRecognition, page: int = 0, answer=QMessageBox.StandardButton.No):
        with mock.patch.object(QMessageBox, "question", return_value=answer) as asked:
            self.window.diagram_ocr.finished_signal.emit((page, list(results)))
        return asked

    def test_switching_pdf_while_reading_inserts_nothing_without_asking(self):
        trigger(self.window, "Ler todos os diagramas da página")
        self.window.pdf_panel.open_pdf(self.book_b)

        asked = self.arrive(diagram())

        self.assertTrue(asked.called)
        self.assertEqual("1. e4 e5", self.window.editor_panel.document_text())
        self.assertEqual([], self.window.project.state.diagram_records)

    def test_confirmed_results_are_recorded_as_from_the_pdf_that_was_read(self):
        trigger(self.window, "Ler todos os diagramas da página")
        self.window.pdf_panel.open_pdf(self.book_b)

        self.arrive(diagram(), answer=QMessageBox.StandardButton.Yes)

        self.assertIn("FEN", self.window.editor_panel.document_text())
        recorded = self.window.project.state.diagram_records
        self.assertEqual(["a.pdf"], [Path(str(record["pdf_path"])).name for record in recorded])

    def test_the_same_pdf_inserts_where_the_cursor_was_when_asked(self):
        editor = self.window.editor_panel
        cursor = editor.text_edit.textCursor()
        cursor.setPosition(len("1. e4 e5"))
        editor.text_edit.setTextCursor(cursor)
        trigger(self.window, "Ler todos os diagramas da página")
        # Enquanto o OCR roda, o usuario vai ao comeco e digita.
        cursor.setPosition(0)
        editor.text_edit.setTextCursor(cursor)
        cursor.insertText("{nota} ")

        asked = self.arrive(diagram())

        self.assertFalse(asked.called)
        text = self.window.editor_panel.document_text()
        self.assertTrue(text.startswith("{nota} 1. e4 e5"), text[:40])
        self.assertIn("FEN", text)

    def test_a_click_during_the_button_reading_keeps_the_batch(self):
        trigger(self.window, "Ler todos os diagramas da página")
        self.requests.reset_mock()
        with mock.patch.object(type(self.window.diagram_ocr), "busy", new_callable=mock.PropertyMock) as busy:
            busy.return_value = True
            self.window.pdf_panel.diagram_clicked_signal.emit(0, 50.0, 50.0)

        self.assertFalse(self.requests.called, "o clique nao pode substituir a leitura em andamento")
        messages = status_messages(self.window)
        with mock.patch.object(self.window.chess_panel, "show_fen_position") as opened:
            self.arrive(diagram(1), diagram(2, bbox=(300.0, 300.0, 400.0, 400.0)))

        self.assertIn("2 diagrama(s) convertido(s) em FEN.", messages, "o lote inteiro entrou no texto")
        self.assertEqual(2, len(self.window.project.state.diagram_records))
        self.assertEqual(1, opened.call_count, "so o diagrama clicado abre no tabuleiro")


if __name__ == "__main__":
    unittest.main()
