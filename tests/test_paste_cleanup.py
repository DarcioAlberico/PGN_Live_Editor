"""Limpeza do texto colado de PDF: cada passo desligavel e o resumo do que foi feito."""

from __future__ import annotations

import unittest

import _isolation  # noqa: F401

from pgn_live_editor.core.paste_cleanup import CleanupOptions, CleanupReport, clean_pdf_text

PAGE = "\n".join(
    [
        "Capitulo Um",
        "A abertura e muito agu-",
        "da para as pretas: 1.e4 c5 2.Nf3¹ d6",
        "12",
        "Capitulo Um",
        "texto do meio",
        "- 13 -",
        "Capitulo Um",
        "fim",
    ]
)


class SummaryTests(unittest.TestCase):
    def test_nothing_done_says_so(self):
        self.assertEqual("Nada a limpar.", CleanupReport(text="1.e4").summary())

    def test_every_step_that_did_something_is_listed_in_a_fixed_order(self):
        report = CleanupReport(
            text="",
            removed_lines=["12", "Capitulo Um"],
            joined_hyphens=1,
            joined_lines=3,
            removed_marks=4,
            mapped_symbols=5,
        )

        self.assertEqual(
            "5 símbolo(s) de livro convertido(s) | 1 palavra(s) remontada(s) | 3 quebra(s) de linha juntada(s)"
            " | 2 linha(s) removida(s) | 4 marca(s) de nota removida(s)",
            report.summary(),
        )

    def test_steps_that_did_nothing_are_left_out(self):
        self.assertEqual("2 quebra(s) de linha juntada(s)", CleanupReport(text="", joined_lines=2).summary())


class CleanPdfTextTests(unittest.TestCase):
    def test_the_counts_follow_what_each_step_changed(self):
        report = clean_pdf_text(PAGE)

        self.assertEqual("A abertura e muito aguda para as pretas: 1.e4 c5 2.Nf3 d6 texto do meio fim", report.text)
        self.assertEqual(["Capitulo Um", "12", "Capitulo Um", "- 13 -", "Capitulo Um"], report.removed_lines)
        self.assertEqual(1, report.joined_hyphens)
        self.assertEqual(1, report.removed_marks)
        self.assertEqual(2, report.joined_lines)

    def test_page_furniture_stays_when_both_of_its_steps_are_off(self):
        options = CleanupOptions(remove_page_numbers=False, remove_repeated_headers=False, join_wrapped_lines=False)

        report = clean_pdf_text("Titulo\r\n12\r\nTitulo\r\nTitulo\r\n", options)

        self.assertEqual("Titulo\n12\nTitulo\nTitulo", report.text)
        self.assertEqual([], report.removed_lines)

    def test_page_numbers_go_without_the_repeated_headers_step(self):
        options = CleanupOptions(remove_repeated_headers=False, join_wrapped_lines=False)

        report = clean_pdf_text("Titulo\n12\nTitulo\nTitulo", options)

        self.assertEqual("Titulo\nTitulo\nTitulo", report.text)
        self.assertEqual(["12"], report.removed_lines)


if __name__ == "__main__":
    unittest.main()
