"""Colunas de texto de PDF: agrupar os blocos pela posicao e ler na ordem escolhida."""

from __future__ import annotations

import unittest

import _isolation  # noqa: F401

from pgn_live_editor.core.pdf_columns import PdfGroup, PdfTextBlock, detect_columns, order_columns

# Largura de uma pagina A4 em pontos -- a medida que a SPEC v3 §7 usa nos testes.
A4 = 595.0


def texts(groups: list[PdfGroup]) -> list[list[str]]:
    return [[block.text for block in group.blocks] for group in groups]


def two_columns() -> list[PdfTextBlock]:
    """Pagina A4 de duas colunas: 40-287 e 308-555, com uma calha de 21 pt.

    Fora de ordem de proposito: a ordem de leitura e trabalho do detector.
    """
    return [
        PdfTextBlock("R1", x=308, y=100, width=247, height=180),
        PdfTextBlock("L2", x=40, y=300, width=247, height=180),
        PdfTextBlock("L1", x=40, y=100, width=247, height=180),
        PdfTextBlock("R2", x=308, y=300, width=247, height=180),
    ]


class DetectColumnsTests(unittest.TestCase):
    def test_no_blocks_no_columns(self):
        self.assertEqual([], detect_columns([], page_width=A4))

    def test_each_column_of_an_a4_page_is_read_whole_before_the_next(self):
        columns = detect_columns(two_columns(), page_width=A4)

        self.assertEqual([["L1", "L2"], ["R1", "R2"]], texts(columns))
        self.assertEqual("L1\nL2\nR1\nR2", order_columns(columns, [0, 1]))

    def test_a_full_width_title_is_read_before_the_columns(self):
        blocks = [PdfTextBlock("PARTIDA N.o 13", x=40, y=40, width=515, height=20), *two_columns()]

        self.assertEqual(
            [["PARTIDA N.o 13"], ["L1", "L2"], ["R1", "R2"]],
            texts(detect_columns(blocks, page_width=A4)),
        )

    def test_a_full_width_block_in_the_middle_cuts_the_columns_in_two(self):
        blocks = [
            PdfTextBlock("L1", x=40, y=100, width=247, height=100),
            PdfTextBlock("R1", x=308, y=100, width=247, height=100),
            PdfTextBlock("DIAGRAMA", x=40, y=260, width=515, height=120),
            PdfTextBlock("L2", x=40, y=420, width=247, height=100),
            PdfTextBlock("R2", x=308, y=420, width=247, height=100),
        ]

        columns = detect_columns(blocks, page_width=A4)

        self.assertEqual([["L1"], ["R1"], ["DIAGRAMA"], ["L2"], ["R2"]], texts(columns))
        self.assertEqual("L1\nR1\nDIAGRAMA\nL2\nR2", order_columns(columns, [0, 1, 2, 3, 4]))

    def test_a_page_of_one_narrow_column_is_one_column(self):
        blocks = [
            PdfTextBlock("p2", x=40, y=300, width=200, height=180),
            PdfTextBlock("p1", x=40, y=100, width=200, height=180),
        ]

        self.assertEqual([["p1", "p2"]], texts(detect_columns(blocks, page_width=A4)))

    def test_a_page_of_one_full_width_column_is_one_column(self):
        # Cada paragrafo de uma pagina de uma coluna passa dos 60 % da largura,
        # entao todos sao faixa. Faixas seguidas sao uma coluna so, e nao uma
        # coluna por paragrafo: o usuario escolheria a ordem de oito paragrafos.
        blocks = [
            PdfTextBlock("p1", x=60, y=100, width=475, height=100),
            PdfTextBlock("p2", x=60, y=220, width=475, height=100),
            PdfTextBlock("p3", x=60, y=340, width=475, height=100),
        ]

        self.assertEqual([["p1", "p2", "p3"]], texts(detect_columns(blocks, page_width=A4)))

    def test_the_gutter_is_measured_against_the_page_not_against_the_blocks(self):
        # Dois blocos a 10 pt um do outro, cobrindo so 450 pt da pagina A4. A
        # calha minima da pagina inteira (2 % de 595 = 11,9 pt) nao abre coluna;
        # medida pelo maior bloco (2 % de 450 = 9 pt), abriria (L-05).
        blocks = [
            PdfTextBlock("a", x=40, y=100, width=200, height=50),
            PdfTextBlock("b", x=250, y=100, width=200, height=50),
        ]

        self.assertEqual([["a", "b"]], texts(detect_columns(blocks, page_width=A4)))

    def test_the_gutter_never_goes_below_eight_points(self):
        # Pagina estreita de 250 pt: 2 % sao 5 pt, e o piso de 8 pt decide.
        near = [
            PdfTextBlock("a", x=10, y=10, width=100, height=20),
            PdfTextBlock("b", x=116, y=10, width=100, height=20),
        ]
        apart = [
            PdfTextBlock("a", x=10, y=10, width=100, height=20),
            PdfTextBlock("b", x=119, y=10, width=100, height=20),
        ]

        self.assertEqual([["a", "b"]], texts(detect_columns(near, page_width=250)))
        self.assertEqual([["a"], ["b"]], texts(detect_columns(apart, page_width=250)))

    def test_blocks_on_the_same_line_of_one_column_are_read_left_to_right(self):
        blocks = [
            PdfTextBlock("b", x=145, y=10, width=100, height=20),
            PdfTextBlock("a", x=40, y=10, width=100, height=20),
        ]

        self.assertEqual([["a", "b"]], texts(detect_columns(blocks, page_width=A4)))

    def test_a_block_that_starts_inside_the_gutter_joins_the_column_on_its_left(self):
        blocks = [
            PdfTextBlock("left", x=40, y=100, width=200, height=50),
            PdfTextBlock("indented", x=250, y=160, width=40, height=20),
            PdfTextBlock("right", x=308, y=100, width=247, height=50),
        ]

        self.assertEqual([["left", "indented"], ["right"]], texts(detect_columns(blocks, page_width=A4)))


class OrderColumnsTests(unittest.TestCase):
    def test_columns_follow_the_chosen_order_and_blank_blocks_are_dropped(self):
        columns = [
            PdfGroup(
                [PdfTextBlock(" L1 ", 0, 0), PdfTextBlock("   ", 0, 10), PdfTextBlock("L2", 0, 20)], is_band=False
            ),
            PdfGroup([PdfTextBlock("R1", 300, 0)], is_band=False),
        ]

        self.assertEqual("R1\nL1\nL2", order_columns(columns, [1, 0]))
        self.assertEqual("L1\nL2", order_columns(columns, [0]))


if __name__ == "__main__":
    unittest.main()
