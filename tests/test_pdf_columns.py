"""Colunas de texto de PDF: agrupar os blocos pela posicao e ler na ordem escolhida."""

from __future__ import annotations

import unittest

import _isolation  # noqa: F401

from pgn_live_editor.core.pdf_columns import PdfTextBlock, detect_columns, order_columns


def texts(columns: list[list[PdfTextBlock]]) -> list[list[str]]:
    return [[block.text for block in column] for column in columns]


class DetectColumnsTests(unittest.TestCase):
    def test_no_blocks_no_columns(self):
        self.assertEqual([], detect_columns([]))

    def test_two_columns_far_apart_are_each_read_top_to_bottom(self):
        blocks = [
            PdfTextBlock("R1", x=400, y=100, width=200),
            PdfTextBlock("L2", x=40, y=400, width=200),
            PdfTextBlock("L1", x=40, y=100, width=200),
            PdfTextBlock("R2", x=400, y=300, width=200),
        ]

        self.assertEqual([["L1", "L2"], ["R1", "R2"]], texts(detect_columns(blocks)))

    def test_blocks_on_the_same_line_of_one_column_are_read_left_to_right(self):
        blocks = [PdfTextBlock("b", x=45, y=10, width=30), PdfTextBlock("a", x=10, y=10, width=30)]

        self.assertEqual([["a", "b"]], texts(detect_columns(blocks)))

    def test_the_gutter_is_a_fraction_of_the_page_width(self):
        # Pagina de 250 pt: a calha de 50 pt separa com 18 % (45 pt), nao com 25 % (62,5 pt).
        blocks = [PdfTextBlock("a", x=0, y=0, width=100), PdfTextBlock("b", x=150, y=0, width=100)]

        self.assertEqual([["a"], ["b"]], texts(detect_columns(blocks)))
        self.assertEqual([["a", "b"]], texts(detect_columns(blocks, gap_ratio=0.25)))

    def test_a_block_that_starts_inside_the_gutter_joins_the_column_on_its_left(self):
        blocks = [
            PdfTextBlock("left", x=0, y=0, width=200),
            PdfTextBlock("indented", x=210, y=50, width=40),
            PdfTextBlock("right", x=500, y=0, width=100),
        ]

        self.assertEqual([["left", "indented"], ["right"]], texts(detect_columns(blocks)))


class OrderColumnsTests(unittest.TestCase):
    def test_columns_follow_the_chosen_order_and_blank_blocks_are_dropped(self):
        columns = [
            [PdfTextBlock(" L1 ", 0, 0), PdfTextBlock("   ", 0, 10), PdfTextBlock("L2", 0, 20)],
            [PdfTextBlock("R1", 300, 0)],
        ]

        self.assertEqual("R1\nL1\nL2", order_columns(columns, [1, 0]))
        self.assertEqual("L1\nL2", order_columns(columns, [0]))


if __name__ == "__main__":
    unittest.main()
