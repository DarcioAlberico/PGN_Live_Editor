"""A origem de cada item da fila: a pagina vem da marca no texto, e o livro fica com ela.

A cada reanalise todos os itens recebiam o livro e a pagina abertos no momento:
num livro de 412 paginas, os 6.054 itens pendentes diziam a mesma pagina.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401
from pdf_fixture import write_pdf
from PyQt6.QtWidgets import QApplication, QMessageBox
from window_driver import status_messages

from pgn_live_editor.core.header_patterns import page_mark
from pgn_live_editor.core.recognition_record import RecognitionRecord, build_recognition_records
from pgn_live_editor.core.record_origin import trace_origins
from pgn_live_editor.ui.main_window import MainWindow

_app = QApplication.instance() or QApplication([])

PAGE_1 = "{ PDF página 1 }\n1. e4 e5 2. Nf3 Nc6\n"
PAGE_2 = "{ PDF página 2 }\n3. Bb5 a6 4. Ba4 Nf6\n"
BOOK = PAGE_1 + PAGE_2


def traced(
    text: str, previous: list[RecognitionRecord] | None = None, book: str | None = "a.pdf"
) -> list[RecognitionRecord]:
    records = build_recognition_records(text)
    origins = trace_origins(records, previous or [], book)
    return [
        record.with_provenance(game=0, page=page, pdf_path=pdf_path)
        for record, (page, pdf_path) in zip(records, origins, strict=True)
    ]


def origin(records: list[RecognitionRecord], raw_text: str, occurrence: int = 0) -> tuple[int | None, str | None]:
    source = [record for record in records if record.raw_text == raw_text][occurrence].source
    return source.page, source.pdf_path


class PageOfTheMarkTests(unittest.TestCase):
    def test_each_token_gets_the_page_of_the_mark_above_it(self):
        records = traced(BOOK)

        self.assertEqual((1, "a.pdf"), origin(records, "e4"))
        self.assertEqual((1, "a.pdf"), origin(records, "Nc6"))
        self.assertEqual((2, "a.pdf"), origin(records, "Bb5"))
        self.assertEqual((2, "a.pdf"), origin(records, "Nf6"))

    def test_the_mark_belongs_to_its_own_page(self):
        self.assertEqual((2, "a.pdf"), origin(traced(BOOK), "{ PDF página 2 }"))

    def test_text_above_the_first_mark_has_no_origin(self):
        self.assertEqual((None, None), origin(traced("1. d4 d5\n" + BOOK), "d4"))

    def test_text_without_marks_has_no_origin_even_with_a_book_open(self):
        for record in traced("1. e4 e5 2. Nf3 Nc6"):
            self.assertEqual((None, None), (record.source.page, record.source.pdf_path))

    def test_the_page_is_known_even_when_no_book_is(self):
        self.assertEqual((2, None), origin(traced(BOOK, book=None), "Bb5"))

    def test_the_mark_of_a_page_whose_ocr_failed_counts(self):
        records = traced(PAGE_1 + "{ PDF página 17: o OCR falhou (sem memória) }\n3. Bb5\n")

        self.assertEqual((17, "a.pdf"), origin(records, "Bb5"))

    def test_a_brace_left_open_does_not_hide_the_next_page(self):
        """O comentario sem `}` vai ate o fim da marca seguinte e a engole."""
        records = traced(PAGE_1 + "{ comentário sem fim\n" + PAGE_2)

        self.assertEqual((1, "a.pdf"), origin(records, "Nc6"))
        self.assertEqual((2, "a.pdf"), origin(records, "Bb5"))

    def test_a_comment_that_only_mentions_a_page_is_not_a_mark(self):
        records = traced(PAGE_1 + "{ ver a página 9 } 3. Bb5 { origem: x.pdf - página 8 } a6\n")

        self.assertEqual((1, "a.pdf"), origin(records, "Bb5"))
        self.assertEqual((1, "a.pdf"), origin(records, "a6"))


class BookOfThePageTests(unittest.TestCase):
    def test_another_open_book_does_not_take_the_pages_of_the_first(self):
        records = traced(BOOK, traced(BOOK), "b.pdf")

        self.assertEqual((1, "a.pdf"), origin(records, "e4"))
        self.assertEqual((2, "a.pdf"), origin(records, "Bb5"))

    def test_a_token_corrected_with_another_book_open_stays_in_the_book_of_its_page(self):
        records = traced(BOOK.replace("Bb5", "Bc4"), traced(BOOK), "b.pdf")

        self.assertEqual((2, "a.pdf"), origin(records, "Bc4"))

    def test_pages_read_from_another_book_belong_to_the_other_book(self):
        records = traced(BOOK + "{ PDF página 7 }\n1. c4 c5\n", traced(BOOK), "b.pdf")

        self.assertEqual((2, "a.pdf"), origin(records, "Ba4"))
        self.assertEqual((7, "b.pdf"), origin(records, "c4"))

    def test_the_same_page_of_two_books_is_not_confused(self):
        """A pagina 2 do outro livro entra **antes** da pagina 2 deste: a marca igual nao basta."""
        other_page_2 = "{ PDF página 2 }\n1. c4 c5 2. g3 g6\n"
        for text in (PAGE_1 + other_page_2 + PAGE_2, BOOK + other_page_2):
            with self.subTest(text=text):
                records = traced(text, traced(BOOK), "b.pdf")

                self.assertEqual((2, "b.pdf"), origin(records, "c4"))
                self.assertEqual((2, "a.pdf"), origin(records, "Bb5"))
                self.assertEqual((1, "a.pdf"), origin(records, "e4"))

    def test_both_books_survive_the_next_analysis(self):
        mixed = BOOK + "{ PDF página 2 }\n1. c4 c5 2. g3 g6\n"
        first = traced(mixed, traced(BOOK), "b.pdf")

        records = traced(mixed, first, "c.pdf")

        self.assertEqual((2, "a.pdf"), origin(records, "Bb5"))
        self.assertEqual((2, "b.pdf"), origin(records, "c4"))

    def test_removing_the_mark_of_the_other_book_leaves_the_page_in_its_own_book(self):
        mixed = traced(BOOK + "{ PDF página 2 }\n1. c4 c5\n", traced(BOOK), "b.pdf")

        records = traced(BOOK + "1. c4 c5\n", mixed, "b.pdf")

        self.assertEqual((2, "a.pdf"), origin(records, "Bb5"))

    def test_a_page_without_a_book_takes_the_one_that_is_opened(self):
        self.assertEqual((2, "a.pdf"), origin(traced(BOOK, traced(BOOK, book=None), "a.pdf"), "Bb5"))

    def test_closing_the_book_does_not_erase_it_from_the_items(self):
        self.assertEqual((2, "a.pdf"), origin(traced(BOOK, traced(BOOK), None), "Bb5"))

    def test_a_renumbered_mark_is_another_page(self):
        records = traced(BOOK.replace("página 2", "página 3"), traced(BOOK), "b.pdf")

        self.assertEqual((3, "b.pdf"), origin(records, "Bb5"))


class BookNamedByTheMarkTests(unittest.TestCase):
    """A marca nova diz o livro (`{ PDF a.pdf - página 2 }`): o PDF aberto nao decide mais."""

    NAMED = "{ PDF a.pdf - página 1 }\n1. e4 e5\n{ PDF a.pdf - página 2 }\n3. Bb5 a6\n"

    def test_the_named_book_wins_over_the_open_one(self):
        records = traced(self.NAMED, None, "C:/livros/b.pdf")

        self.assertEqual((1, "a.pdf"), origin(records, "e4"))
        self.assertEqual((2, "a.pdf"), origin(records, "Bb5"))

    def test_the_open_book_gives_the_address_of_the_named_one(self):
        for opened in ("C:/livros/a.pdf", "C:\\livros\\A.PDF"):
            with self.subTest(opened=opened):
                self.assertEqual((2, opened), origin(traced(self.NAMED, None, opened), "Bb5"))

    def test_the_address_already_known_stays(self):
        first = traced(self.NAMED, None, "C:/livros/a.pdf")

        self.assertEqual((2, "C:/livros/a.pdf"), origin(traced(self.NAMED, first, "C:/b.pdf"), "Bb5"))
        self.assertEqual((2, "C:/livros/a.pdf"), origin(traced(self.NAMED, first, "C:/outra/a.pdf"), "Bb5"))

    def test_an_inherited_book_does_not_beat_the_name_in_the_mark(self):
        """O texto de um livro no lugar do de outro, com as mesmas paginas."""
        other = traced(self.NAMED.replace("a.pdf", "b.pdf"), None, "C:/b.pdf")

        self.assertEqual((2, "a.pdf"), origin(traced(self.NAMED, other, "C:/b.pdf"), "Bb5"))

    def test_the_mark_that_is_written_is_the_one_that_is_read(self):
        names = ("Meu Sistema.pdf", "x - página 3.pdf", "x - página 3 - página 4.pdf", "{raro} [1.e4; e5].pdf")
        for name in names:
            for note in ("", "o OCR falhou (sem memória)"):
                with self.subTest(name=name, note=note):
                    opened = f"C:/livros/{name}"
                    text = page_mark(12, opened, note) + "\n3. Bb5\n"

                    self.assertNotIn("livros", text)
                    self.assertEqual((12, opened), origin(traced(text, None, opened), "Bb5"))

    def test_the_mark_ends_in_the_page_number(self):
        """`comment_joins` e a retomada do conversor sabem que ela nao e prosa pelo algarismo do fim."""
        self.assertEqual("{ PDF a.pdf - página 7 }", page_mark(7, "C:/livros/a.pdf"))
        self.assertEqual("{ PDF página 7 }", page_mark(7))


class OriginInTheWindowTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.tmp = Path(self._temp.name)
        self.book = write_pdf(self.tmp / "livro.pdf", [["Pagina um"], ["Pagina dois"], ["Pagina tres"]])
        self.other = write_pdf(self.tmp / "outro.pdf", [["Outro um"], ["Outro dois"]])
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            self.window = MainWindow()
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.editor_panel.shutdown)
        self.pdf = self.window.pdf_panel
        self.addCleanup(self.pdf.close_pdf)

    def analyze(self, text: str) -> None:
        self.window.editor_panel.replace_all_text(text)
        self.window.editor_panel.reparse_now()

    def origin(self, raw_text: str) -> tuple[int | None, str | None]:
        return origin(self.window.project.state.recognition_records, raw_text)

    def test_the_open_page_is_not_the_origin_of_the_text(self):
        self.pdf.open_pdf(self.book, 2)

        self.analyze(BOOK)

        self.assertEqual((1, str(self.book)), self.origin("e4"))
        self.assertEqual((2, str(self.book)), self.origin("Bb5"))

    def test_without_a_pdf_the_page_is_known_and_the_book_is_not(self):
        self.analyze(BOOK)

        self.assertEqual((2, None), self.origin("Bb5"))

    def test_each_item_knows_its_game(self):
        self.analyze('[Event "Um"]\n\n1. e4 e5 1-0\n\n[Event "Dois"]\n\n1. d4 d5 0-1\n')

        games = {record.raw_text: record.game for record in self.window.project.state.recognition_records}

        self.assertEqual((0, 1), (games["e4"], games["d4"]))

    def test_the_queue_shows_the_page_when_it_is_known(self):
        self.pdf.open_pdf(self.book, 2)
        self.analyze("1. Qz9\n{ PDF página 2 }\n1. Qz8\n")

        panel = self.window.review_panel
        panel.cmb_action.setCurrentIndex(panel.cmb_action.findData("all"))  # o `Qz8` espera pelo `Qz9`
        shown = {
            panel.table.item(row, 1).text(): panel.table.item(row, 5).text() for row in range(panel.table.rowCount())
        }

        self.assertEqual(("—", "p. 2"), (shown["Qz9"], shown["Qz8"]))

    def test_choosing_an_item_opens_the_book_and_page_it_came_from(self):
        self.pdf.open_pdf(self.book)
        self.analyze("{ PDF página 2 }\n1. Qz8\n")
        self.pdf.open_pdf(self.other)
        self.analyze("{ PDF página 2 }\n1. Qz8 Qz7\n")

        self.window.review_panel.table.selectRow(0)

        self.assertEqual(self.book, self.pdf.path)
        self.assertEqual(1, self.pdf.current_page())

    def test_a_book_opened_from_its_new_folder_is_the_new_address_of_its_pages(self):
        self.pdf.open_pdf(self.book)
        self.analyze(BOOK)
        self.pdf.close_pdf()
        folder = self.tmp / "nova"
        folder.mkdir()
        moved = self.book.rename(folder / self.book.name)

        self.pdf.open_pdf(moved)
        self.analyze(BOOK + "5. O-O")

        self.assertEqual((2, str(moved)), self.origin("Bb5"))

    def test_another_book_with_the_same_name_does_not_take_the_pages(self):
        self.pdf.open_pdf(self.book)
        self.analyze(BOOK)
        folder = self.tmp / "outra"
        folder.mkdir()

        self.pdf.open_pdf(write_pdf(folder / self.book.name, [["Alheia"]]))
        self.analyze(BOOK + "5. O-O")

        self.assertEqual((2, str(self.book)), self.origin("Bb5"))

    def test_a_book_that_is_gone_is_remembered_with_no_pdf_in_the_project(self):
        self.pdf.open_pdf(self.book)
        self.analyze(BOOK)
        self.pdf.close_pdf()
        self.book.unlink()
        self.window.project.state.pdf_path = ""

        self.analyze(BOOK + "5. O-O")

        self.assertEqual((2, str(self.book)), self.origin("Bb5"))

    def test_a_book_that_is_gone_is_not_replaced_by_a_different_one(self):
        self.pdf.open_pdf(self.book)
        self.analyze(BOOK)
        self.pdf.close_pdf()
        self.book.unlink()

        self.pdf.open_pdf(self.other)
        self.analyze(BOOK + "5. O-O")

        self.assertEqual((2, str(self.book)), self.origin("Bb5"))

    def test_text_opened_beside_the_wrong_book_is_corrected_by_opening_the_right_one(self):
        self.pdf.open_pdf(self.other)
        self.analyze("{ PDF livro.pdf - página 2 }\n1. Qz8\n")
        self.assertEqual((2, "livro.pdf"), self.origin("Qz8"))

        self.pdf.open_pdf(self.book)
        self.analyze("{ PDF livro.pdf - página 2 }\n1. Qz8 Qz7\n")

        self.assertEqual((2, str(self.book)), self.origin("Qz8"))

    def test_an_item_of_a_book_never_opened_does_not_show_the_page_of_another(self):
        self.pdf.open_pdf(self.other)
        self.analyze("{ PDF livro.pdf - página 2 }\n1. Qz8\n")
        messages = status_messages(self.window)

        self.window.review_panel.table.selectRow(0)

        self.assertEqual((self.other, 0), (self.pdf.path, self.pdf.current_page()))
        self.assertTrue(any("livro.pdf" in message for message in messages), messages)

    def test_the_range_reading_names_the_book(self):
        self.pdf.open_pdf(self.book)
        self.pdf._text_ocr_available = True

        self.pdf.read_range_with_ocr(0, 1)

        text = self.window.editor_panel.document_text()
        self.assertIn("{ PDF livro.pdf - página 1 }\nPagina um", text)
        self.assertIn("{ PDF livro.pdf - página 2 }\nPagina dois", text)

    def test_the_range_reading_names_the_book_of_a_page_whose_ocr_failed(self):
        self.pdf.open_pdf(self.book)
        self.pdf._range_total = 1

        self.pdf._on_range_page_read(2, "", "sem memória")

        text = self.window.editor_panel.document_text()
        self.assertIn("{ PDF livro.pdf - página 3: o OCR falhou (sem memória) }", text)


if __name__ == "__main__":
    unittest.main()
