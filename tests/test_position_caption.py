"""A legenda da posicao numa linha so (`core/position_caption.py`)."""

from __future__ import annotations

import unittest

import _isolation  # noqa: F401

from pgn_live_editor.core.position_caption import ends_in_a_position_caption, whole_position_captions


class WholeCaptionTests(unittest.TestCase):
    def test_the_caption_the_column_split_becomes_one_line(self):
        for page in ("Posição após\n28...Qc8\n29.b6", "Posição \napós 28...Qc8\n29.b6"):
            with self.subTest(page=page):
                self.assertEqual("Posição após 28...Qc8\n29.b6", whole_position_captions(page))
        self.assertEqual("Posição depois de 3.c3\nx", whole_position_captions("Posição depois\nde\n3.c3\nx"))
        self.assertEqual("Position after 3.c3\nx", whole_position_captions("Position after\n3.c3\nx"))

    def test_a_caption_with_no_other_move_below_is_joined_too(self):
        self.assertEqual("Posição após 28…Qc8", whole_position_captions("Posição após\n28…Qc8"))

    def test_a_blank_line_keeps_the_caption_apart(self):
        page = "Posição após\n\n4.Ba4 Nf6"

        self.assertEqual(page, whole_position_captions(page))

    def test_a_caption_followed_by_an_alternative_to_its_move_stays_as_printed(self):
        """O `27...Rxe6+` de baixo e variante do `27...` da legenda, e precisa dele na linha."""
        page = "Posição após\n27...Bxd5\nMelhor era 27...Rxe6+ 28.dxe6"

        self.assertEqual(page, whole_position_captions(page))

    def test_the_same_number_for_the_other_side_is_not_an_alternative(self):
        self.assertEqual(
            "Posição após 27.Bxd5\n27...Rxe6+", whole_position_captions("Posição após\n27.Bxd5\n27...Rxe6+")
        )

    def test_the_running_prose_is_left_alone(self):
        for page in ("a posição após\n4.Ba4 e 4...Nf6", "Posição após\no lance 22 das brancas"):
            with self.subTest(page=page):
                self.assertEqual(page, whole_position_captions(page))


class CaptionHeadTests(unittest.TestCase):
    def test_the_words_before_the_move_of_a_caption(self):
        for head in ("Diagrama 2 – Posição após ", "Posição depois de", "Position after: "):
            with self.subTest(head=head):
                self.assertTrue(ends_in_a_position_caption(head))

    def test_other_words_are_not_a_caption(self):
        for head in ("", "a quiet position after ", "Posição após 4.e5 ", "Depois de "):
            with self.subTest(head=head):
                self.assertFalse(ends_in_a_position_caption(head))


if __name__ == "__main__":
    unittest.main()
