"""O painel de PDF nao mistura um documento com outro, nem a pagina com ela mesma (R-305).

U-11: `open_pdf` nao limpava o cache de OCR nem cancelava o OCR em andamento:
a pagina 2 do livro B mostrava -- e "Enviar" enviava -- o OCR do livro A.
U-12: uma troca de pagina emitia `page_changed` duas vezes (dois renders).
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401
from pdf_fixture import write_pdf
from PyQt6.QtCore import QSize
from PyQt6.QtWidgets import QApplication, QFileDialog

from pgn_live_editor.ui.pdf_panel import PdfPanel

_app = QApplication.instance() or QApplication([])


class PdfSessionTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        tmp = Path(self._temp.name)
        self.book_a = write_pdf(tmp / "a.pdf", [["1.e4 e5"], ["2.Cf3 Cc6"], ["3.Bb5 a6"]])
        self.book_b = write_pdf(tmp / "b.pdf", [["1.d4 d5"], ["2.c4 e6"]])
        self.panel = PdfPanel()
        self.addCleanup(self.panel.deleteLater)
        self.addCleanup(self.panel.shutdown)
        self.addCleanup(self.panel.close_pdf)

    def test_opening_another_pdf_forgets_the_ocr_of_the_first(self):
        self.panel.open_pdf(self.book_a)
        self.panel._ocr_cache[1] = "texto lido do livro A"
        self.panel._ocr_pending_page = 2
        self.panel._page_ocr.submit((2, []))

        self.assertEqual("", self.panel.open_pdf(self.book_b))

        self.assertEqual({}, self.panel._ocr_cache)
        self.assertIsNone(self.panel._ocr_pending_page)
        self.assertFalse(self.panel._page_ocr.busy, "o OCR do livro A nao pode chegar no livro B")

    def broken_files(self) -> list[Path]:
        """Quatro jeitos de falhar: lixo, PDF cortado no comeco, PDF sem pagina e arquivo que sumiu."""
        folder = self.book_a.parent
        junk = folder / "lixo.pdf"
        junk.write_bytes(b"isto nao e um PDF")
        cut = folder / "cortado.pdf"
        cut.write_bytes(self.book_b.read_bytes()[:40])
        return [junk, cut, write_pdf(folder / "vazio.pdf", []), folder / "sumiu.pdf"]

    def test_a_file_that_does_not_open_keeps_the_open_book_as_it_was(self):
        self.panel.open_pdf(self.book_a, 1)
        self.panel.spn_start.setValue(2)
        self.panel._ocr_cache[2] = "texto lido do livro A"
        text = self.panel.txt_page.toPlainText()
        opened: list[str] = []
        self.panel.document_opened_signal.connect(opened.append)

        for broken in self.broken_files():
            with self.subTest(broken.name):
                self.assertIn(broken.name, self.panel.open_pdf(broken))

                self.assertEqual(self.book_a, self.panel.path)
                self.assertEqual((3, 1), (self.panel.page_count, self.panel.current_page()))
                self.assertEqual((1, 2), self.panel.recognition_range())
                self.assertEqual(text, self.panel.txt_page.toPlainText())
                self.assertEqual({2: "texto lido do livro A"}, self.panel._ocr_cache)
                self.assertTrue(self.panel.btn_send.isEnabled())
                self.assertEqual([], opened)
                # O leitor continua vivo, e nao so os campos em volta dele.
                self.panel.go_to_page(2)
                self.assertIn("3.Bb5", self.panel.txt_page.toPlainText())
                self.assertFalse(self.panel.document.render(2, QSize(50, 50)).isNull())
                self.panel.go_to_page(1)

    def test_a_file_that_does_not_open_does_not_cancel_the_page_being_read(self):
        self.panel.open_pdf(self.book_a)
        self.panel._ocr_pending_page = 2

        for broken in self.broken_files():
            self.panel.open_pdf(broken)

        self.assertEqual(2, self.panel._ocr_pending_page)

    def test_a_good_book_opens_after_one_that_did_not(self):
        self.panel.open_pdf(self.book_a)
        self.panel.open_pdf(self.broken_files()[0])

        self.assertEqual("", self.panel.open_pdf(self.book_b))

        self.assertEqual((self.book_b, 2), (self.panel.path, self.panel.page_count))
        self.assertIn("1.d4", self.panel.txt_page.toPlainText())

    def test_choosing_a_file_that_does_not_open_says_why(self):
        messages: list[str] = []
        self.panel.status_message_signal.connect(messages.append)

        for broken in self.broken_files():
            with mock.patch.object(QFileDialog, "getOpenFileName", return_value=(str(broken), "")):
                self.panel.choose_pdf()
            self.assertIn(broken.name, messages[-1] if messages else "")

    def test_choosing_a_good_file_says_nothing(self):
        messages: list[str] = []
        self.panel.status_message_signal.connect(messages.append)

        with mock.patch.object(QFileDialog, "getOpenFileName", return_value=(str(self.book_a), "")):
            self.panel.choose_pdf()

        self.assertEqual((self.book_a, []), (self.panel.path, messages))

    def test_changing_page_announces_it_once(self):
        self.panel.open_pdf(self.book_a)
        announced: list[int] = []
        self.panel.page_changed_signal.connect(announced.append)

        self.panel.go_to_page(1)
        self.panel.spn_page.setValue(3)

        self.assertEqual([1, 2], announced)


if __name__ == "__main__":
    unittest.main()
