"""O fim do reconhecimento do PDF inteiro pergunta antes de mexer no texto (U-04 / R-106).

Antes ele trocava o documento inteiro por `setPlainText` -- sem perguntar e
apagando o Ctrl+Z -- mesmo com o usuario editando enquanto o reconhecimento
corria.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401
from pdf_fixture import write_pdf
from PyQt6.QtWidgets import QApplication, QMessageBox
from window_driver import answering, open_project, status_messages, trigger

from pgn_live_editor.services.project_service import Project, save_project
from pgn_live_editor.ui.main_window import MainWindow

PAGES = [
    {
        "page": 3,
        "text": "1. e4 e5 2. Nf3 Nc6",
        "diagrams": [
            {
                "diagram": 0,
                "page": 3,
                "fen": "8/8/8/8/8/8/8/K6k w - - 0 1",
                "review": "pending",
                "min_confidence": 0.5,
                "source_id": "abc",
            }
        ],
    }
]


DESTINATION = "Reconhecimento do PDF concluído"
CHOICES = {
    "replace": "Substituir o texto (Ctrl+Z desfaz)",
    "new": "Abrir num projeto novo",
    "cancel": "Descartar o resultado",
}


class FullPdfResultTests(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            self.window = MainWindow()
        self.addCleanup(self.window.deleteLater)
        self.window.editor_panel.load_document_text("1. d4 {o que eu estava editando}")

    def deliver(self, *choices: str) -> list[str]:
        """O resultado chega; cada pergunta de destino e respondida com a escolha da vez."""
        with answering(DESTINATION, *(CHOICES[choice] for choice in choices)) as asked:
            self.window.full_pdf_recognition.finished_signal.emit(PAGES)
        return asked

    def test_it_asks_when_there_is_text_in_the_editor(self):
        asked = self.deliver("cancel")

        self.assertEqual(1, len(asked))

    def test_cancelling_keeps_the_text_and_the_project(self):
        self.deliver("cancel")

        self.assertEqual("1. d4 {o que eu estava editando}", self.window.editor_panel.document_text())
        self.assertEqual([], self.window.project.state.diagram_records)

    def test_replacing_can_be_undone(self):
        self.deliver("replace")
        self.assertIn("1. e4 e5 2. Nf3 Nc6", self.window.editor_panel.document_text())
        self.assertEqual(1, len(self.window.project.state.diagram_records))

        self.window.editor_panel.text_edit.undo()

        self.assertEqual("1. d4 {o que eu estava editando}", self.window.editor_panel.document_text())

    def test_a_new_project_gets_the_result_and_its_diagrams(self):
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Discard):
            self.deliver("new")

        self.assertIn("1. e4 e5 2. Nf3 Nc6", self.window.editor_panel.document_text())
        self.assertEqual(1, len(self.window.project.state.diagram_records))
        self.assertEqual("", self.window.project.state.pdf_path)
        self.assertTrue(self.window.is_dirty(), "o resultado ainda nao foi salvo")

    def test_giving_up_on_saving_asks_for_the_destination_again(self):
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Cancel):
            asked = self.deliver("new", "cancel")

        self.assertEqual(2, len(asked))
        self.assertEqual("1. d4 {o que eu estava editando}", self.window.editor_panel.document_text())

    def test_the_result_belongs_to_the_pdf_that_was_read(self):
        book_a, _book_b = self.recognize_a_then_open_b()

        self.deliver("replace")

        self.assertEqual(str(book_a), self.window.project.state.pdf_path)
        self.assertEqual(book_a, self.window.pdf_panel.path)
        self.assertTrue(self.window.editor_panel.document_text().startswith("{ PDF a.pdf - página 3 }"))

    def test_the_book_read_that_no_longer_opens_is_reported_with_the_result(self):
        """O texto e do livro A: o B aberto ao lado diria outra coisa, e o aviso nao pode sumir no resumo."""
        for choice in ("replace", "new"):
            with self.subTest(choice):
                book_a, _book_b = self.recognize_a_then_open_b()
                book_a.write_bytes(b"isto nao e um PDF")

                with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Discard):
                    self.deliver(choice)

                self.assertFalse(self.window.pdf_panel.has_document())
                self.assertEqual(str(book_a), self.window.project.state.pdf_path)
                shown = self.window.statusBar().currentMessage()
                self.assertIn("Não foi possível abrir a.pdf", shown)
                self.assertIn("1 diagrama", shown)

    def origins(self) -> set[tuple[int | None, str | None]]:
        self.window.editor_panel.reparse_now()
        records = self.window.project.state.recognition_records
        return {(record.source.page, record.source.pdf_path) for record in records}

    def recognize_a_then_open_b(self) -> tuple[Path, Path]:
        tmp = Path(tempfile.mkdtemp())
        book_a = write_pdf(tmp / "a.pdf", [["1.e4 e5"]])
        book_b = write_pdf(tmp / "b.pdf", [["1.d4 d5"]])
        self.window.pdf_panel.open_pdf(book_a)
        with mock.patch.object(self.window.full_pdf_recognition, "request"):
            trigger(self.window, "Reconhecer PDF inteiro")
        self.window.pdf_panel.open_pdf(book_b)
        return book_a, book_b

    def test_the_text_that_replaces_another_book_does_not_keep_the_book_of_the_old_text(self):
        """As marcas dos dois livros sao iguais (`PDF página 3`): so a entrega sabe que o livro mudou."""
        book_a, book_b = self.recognize_a_then_open_b()
        self.window.editor_panel.replace_all_text("{ PDF página 3 }\n1. e4 e5 2. Nf3 Nc6 3. Bb5")
        self.assertEqual({(3, str(book_b))}, self.origins())

        self.deliver("replace")

        self.assertEqual({(3, str(book_a))}, self.origins())

    def test_the_undone_text_goes_back_to_its_own_book(self):
        """Ctrl+Z depois de substituir: o texto volta, e o livro dele tambem."""
        book_a, book_b = self.recognize_a_then_open_b()
        self.window.editor_panel.replace_all_text("{ PDF b.pdf - página 3 }\n1. e4 e5 2. Nf3 Nc6 3. Bb5")
        self.assertEqual({(3, str(book_b))}, self.origins())
        self.deliver("replace")
        self.assertEqual({(3, str(book_a))}, self.origins())

        self.window.editor_panel.text_edit.undo()

        self.assertEqual({(3, str(book_b))}, self.origins())

    def test_the_new_project_knows_the_book_from_the_first_analysis(self):
        """Sem isso a pagina ficava sem livro ate a analise seguinte, e levava o que estivesse aberto."""
        book_a, book_b = self.recognize_a_then_open_b()
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Discard):
            self.deliver("new")
        self.assertEqual(book_a, self.window.pdf_panel.path)

        self.window.pdf_panel.open_pdf(book_b)

        self.assertEqual({(3, str(book_a))}, self.origins())

    def test_an_empty_editor_takes_the_result_without_asking(self):
        self.window.editor_panel.load_document_text("")
        self.window.project.raw_text = ""

        asked = self.deliver("cancel")

        self.assertEqual([], asked)
        self.assertIn("1. e4 e5 2. Nf3 Nc6", self.window.editor_panel.document_text())


class PdfChangedWarningTests(unittest.TestCase):
    def test_reopening_a_project_whose_pdf_changed_warns(self):
        self.app = QApplication.instance() or QApplication([])
        window = MainWindow()
        self.addCleanup(window.deleteLater)
        self.addCleanup(window.pdf_panel.close_pdf)
        folder = Path(tempfile.mkdtemp())
        book = write_pdf(folder / "livro.pdf", [["1.e4 e5"]])
        project = Project(raw_text="1.e4 e5")
        project.state.pdf_path = str(book)
        project.state.pdf_sha256 = "0" * 64  # o hash de outra versao do arquivo
        path = save_project(project, folder / "livro.plez")
        messages = status_messages(window)

        open_project(window, path)

        self.assertTrue(any("alterado" in message for message in messages), messages)
        self.assertIn("alterado", window.statusBar().currentMessage(), "o aviso fica na tela")


if __name__ == "__main__":
    unittest.main()
