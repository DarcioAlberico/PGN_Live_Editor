"""Escolher um item na fila de revisao leva ao trecho e a pagina do livro.

`ReviewController.focus_record` era a funcao com a pior nota do CRAP na
interface (complexidade 10, 6% de cobertura): nenhum teste escolhia uma linha
da fila. Aqui cada teste faz o gesto da pessoa -- seleciona a linha na tabela --
e confere o que ela ve: o trecho marcado no editor, o PDF e a pagina.
"""

from __future__ import annotations

import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401
from pdf_fixture import write_pdf
from PyQt6.QtWidgets import QApplication, QMessageBox
from window_driver import status_messages

from pgn_live_editor.core.recognition_record import RecognitionRecord, RecordSource
from pgn_live_editor.ui.main_window import MainWindow

_app = QApplication.instance() or QApplication([])

TEXT = "1. e4 e5 2. Nf3 Nc6"


def record(raw_text: str = "Nf3", *, page: int | None = None, pdf_path: Path | None = None) -> RecognitionRecord:
    start = TEXT.index(raw_text)
    return RecognitionRecord(
        source_id=f"id-{raw_text}",
        raw_text=raw_text,
        normalized_text=raw_text,
        interpretation="move",
        confidence="high",
        source=RecordSource(
            start, start + len(raw_text), page=page, pdf_path=str(pdf_path) if pdf_path is not None else None
        ),
    )


class ReviewFocusTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.tmp = Path(self._temp.name)
        self.book = write_pdf(self.tmp / "livro.pdf", [["Pagina um"], ["Pagina dois"], ["Pagina tres"]])
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            self.window = MainWindow()
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.editor_panel.shutdown)
        self.pdf = self.window.pdf_panel
        self.addCleanup(self.pdf.close_pdf)
        self.window.editor_panel.load_document_text(TEXT)

    def choose(self, *records: RecognitionRecord, row: int = 0) -> None:
        """Poe os registros na fila e seleciona a linha, como o clique faz."""
        self.window.review_panel.set_records(list(records))
        self.window.review_panel.table.selectRow(row)

    def selected_text(self) -> str:
        return self.window.editor_panel.text_edit.textCursor().selectedText()

    def test_the_chosen_token_is_selected_in_the_editor(self):
        self.choose(record("e5"), record("Nc6"), row=1)

        self.assertEqual("Nc6", self.selected_text())

    def test_a_record_without_a_place_in_the_text_keeps_the_selection(self):
        self.window.editor_panel.focus_span(3, 5)
        lost = record()

        for start, end in ((-1, -1), (-1, 4), (7, 7)):
            with self.subTest(start=start, end=end):
                # Um id por caso: a fila guarda a selecao pelo id, e o mesmo id nao avisaria de novo.
                self.choose(replace(lost, source_id=f"perdido-{start}-{end}", source=RecordSource(start, end)))

                self.assertEqual("e4", self.selected_text())

    def test_a_record_without_a_page_leaves_the_pdf_alone(self):
        self.choose(record(pdf_path=self.book))

        self.assertFalse(self.pdf.has_document())
        self.assertTrue(self.pdf.isHidden())

    def test_a_closed_book_opens_at_the_page_of_the_record(self):
        self.choose(record(page=2, pdf_path=self.book))

        self.assertEqual(self.book, self.pdf.path)
        self.assertEqual(1, self.pdf.current_page())
        self.assertIn("Pagina dois", self.pdf.txt_page.toPlainText())
        self.assertFalse(self.pdf.isHidden())
        self.assertEqual("Nf3", self.selected_text())

    def test_a_record_that_names_no_book_uses_the_book_of_the_project(self):
        self.window.project.state.pdf_path = str(self.book)

        self.choose(record(page=3))

        self.assertEqual(self.book, self.pdf.path)
        self.assertEqual(2, self.pdf.current_page())

    def test_an_open_book_turns_to_the_page_and_comes_back_into_view(self):
        self.pdf.open_pdf(self.book)
        self.pdf.setVisible(False)

        self.choose(record(page=2, pdf_path=self.book))

        self.assertEqual(1, self.pdf.current_page())
        self.assertIn("Pagina dois", self.pdf.txt_page.toPlainText())
        self.assertFalse(self.pdf.isHidden())

    def test_an_open_book_is_not_opened_again(self):
        """Reabrir jogaria fora o que o OCR ja leu das paginas dele."""
        self.pdf.open_pdf(self.book)
        opened: list[str] = []
        self.pdf.document_opened_signal.connect(opened.append)

        self.choose(record(page=2, pdf_path=self.book))

        self.assertEqual([], opened)

    def test_page_zero_goes_to_the_first_page(self):
        self.pdf.open_pdf(self.book, 2)

        self.choose(record(page=0, pdf_path=self.book))

        self.assertEqual(0, self.pdf.current_page())

    def test_a_book_that_is_gone_is_reported_and_the_token_is_still_selected(self):
        messages = status_messages(self.window)

        self.choose(record(page=2, pdf_path=self.tmp / "sumiu.pdf"))

        self.assertTrue(any("sumiu.pdf" in message for message in messages), messages)
        self.assertFalse(self.pdf.has_document())
        self.assertTrue(self.pdf.isHidden())
        self.assertEqual("Nf3", self.selected_text())

    def test_a_page_without_any_book_says_nothing_and_shows_no_panel(self):
        messages = status_messages(self.window)

        self.choose(record(page=2))

        self.assertEqual([], messages)
        self.assertTrue(self.pdf.isHidden())
        self.assertEqual("Nf3", self.selected_text())


if __name__ == "__main__":
    unittest.main()
