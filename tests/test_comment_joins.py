"""A frase partida pela coluna estreita em comentarios colados volta a ser um comentario so.

No *Meu Sistema* a coluna e estreita, nenhuma linha bate na margem medida pela pagina mais
larga, e cada linha de prosa saia num `{...}` proprio. Os textos aqui sao inventados.
"""

from __future__ import annotations

import unittest
from collections import Counter

import _isolation  # noqa: F401

from pgn_live_editor.core.book_import import convert_book_text
from pgn_live_editor.core.comment_joins import continues_sentence, join_bodies, join_split_comments

NARROW_COLUMN = """1.e4 e5 2.Nf3 Nc6
O lance do cavalo ataca o peão e
prepara o roque; as pretas não têm
outra defesa natural.
3.Bb5 a6
"""


class JoinSplitCommentsTests(unittest.TestCase):
    def test_a_sentence_split_over_three_comments_becomes_one(self):
        text = "1.e4 {o peão} {avança para} {o centro.} e5"

        self.assertEqual(("1.e4 {o peão avança para o centro.} e5", 2), join_split_comments(text))

    def test_text_around_the_comments_is_kept(self):
        text = '[Event "A"]\n\n1.e4 {o peão} {avança.} e5 {Fim.} 2.Nf3 *\n'

        self.assertEqual(('[Event "A"]\n\n1.e4 {o peão avança.} e5 {Fim.} 2.Nf3 *\n', 1), join_split_comments(text))

    def test_comments_with_a_move_between_them_stay_apart(self):
        text = "1.e4 {o peão} e5 {avança.}"

        self.assertEqual((text, 0), join_split_comments(text))

    def test_comments_on_different_lines_stay_apart(self):
        text = "1.e4 {o peão}\n{avança.}"

        self.assertEqual((text, 0), join_split_comments(text))

    def test_a_tab_between_the_comments_is_still_the_same_move(self):
        self.assertEqual(("{o peão avança.}", 1), join_split_comments("{o peão}\t{avança.}"))

    def test_a_text_without_comments_comes_back_unchanged(self):
        self.assertEqual(("1.e4 e5 *", 0), join_split_comments("1.e4 e5 *"))

    def test_the_joined_comment_keeps_its_place_between_other_comments(self):
        text = "{Antes.} {o peão} {avança} 1.e4 {Depois.}"

        self.assertEqual(("{Antes.} {o peão avança} 1.e4 {Depois.}", 1), join_split_comments(text))


class ContinuesSentenceTests(unittest.TestCase):
    def test_lowercase_after_an_open_sentence_continues_it(self):
        self.assertTrue(continues_sentence("as pretas não têm", "outra defesa."))

    def test_a_closed_sentence_is_not_continued(self):
        for first in ("Fim.", "Fim!", "Fim?", "Assim:", "um;", 'ele disse "fim."', "(fim.)"):
            with self.subTest(first=first):
                self.assertFalse(continues_sentence(first, "depois veio"))

    def test_an_uppercase_start_is_a_new_line_of_its_own(self):
        # Indice e titulo: cada linha comeca com maiuscula.
        self.assertFalse(continues_sentence("Lamprecht 188, 224", "Landenbergue 240"))

    def test_a_pawn_move_is_not_prose(self):
        for second in ("g6", "exd5", "a8=Q", "h3,"):
            with self.subTest(second=second):
                self.assertFalse(continues_sentence("35. Kg1", second))

    def test_a_word_that_starts_like_a_square_is_prose(self):
        self.assertTrue(continues_sentence("por", "exemplo, as pretas"))
        self.assertTrue(continues_sentence("de", "a para h"))

    def test_the_figurine_glyph_is_not_a_lowercase_letter(self):
        self.assertFalse(continues_sentence("with counterplay", "ƒ6"))

    def test_accented_lowercase_starts_continue(self):
        self.assertTrue(continues_sentence("não", "é possível"))

    def test_empty_comments_never_join(self):
        self.assertFalse(continues_sentence("", "depois"))
        self.assertFalse(continues_sentence("antes", "  "))

    def test_diagram_marks_never_take_prose(self):
        self.assertFalse(continues_sentence("[#]", "depois"))

    def test_page_marks_and_diagram_comments_take_no_prose(self):
        diagram = " Diagrama OCR 0: confiança 100.0% | origem: livro.pdf - página 240 "
        for first in (" PDF página 46 ", diagram):
            with self.subTest(first=first):
                self.assertFalse(continues_sentence(first, "depois"))

    def test_prose_that_ends_naming_a_page_still_continues(self):
        self.assertTrue(continues_sentence("como se viu", "na página 12"))


class JoinBodiesTests(unittest.TestCase):
    def test_the_halves_are_joined_by_one_space(self):
        self.assertEqual(" o peão avança ", join_bodies(" o peão  ", "  avança ", Counter()))

    def test_a_word_the_book_uses_whole_loses_the_hyphen(self):
        vocabulary = Counter({"possibilidades": 3, "pos": 1})

        self.assertEqual("as possibilidades", join_bodies("as pos-", "sibilidades", vocabulary))

    def test_a_pronoun_keeps_the_hyphen(self):
        self.assertEqual(
            "constituindo-se assim", join_bodies("constituindo-", "se assim", Counter({"constituindo": 1}))
        )

    def test_a_left_half_that_the_book_uses_alone_keeps_the_hyphen(self):
        vocabulary = Counter({"casa": 5, "chave": 2})

        self.assertEqual("a casa-chave", join_bodies("a casa-", "chave", vocabulary))

    def test_a_left_half_seen_only_here_is_not_a_word(self):
        self.assertEqual("criticamos", join_bodies("criti-", "camos", Counter({"criti": 1, "camos": 1})))

    def test_a_dash_after_a_space_is_not_a_broken_word(self):
        self.assertEqual("Réti - Yates", join_bodies("Réti -", "Yates", Counter()))

    def test_a_tail_without_a_word_is_joined_by_a_space(self):
        self.assertEqual("ataque- (revolucionário)", join_bodies("ataque-", "(revolucionário)", Counter()))

    def test_the_vocabulary_comes_from_the_whole_text(self):
        text = "{as pos-} {sibilidades} {Muitas possibilidades.} {mover-} {se}"

        self.assertEqual(("{as possibilidades} {Muitas possibilidades.} {mover-se}", 2), join_split_comments(text))

    def test_the_whole_word_is_looked_up_without_case(self):
        # `Casa` sozinha no livro manteria o hifen; `Casablanca` inteira o tira.
        text = "{Casa-} {blanca vive} {Casablanca.} {Casa Casa.}"

        self.assertEqual(("{Casablanca vive} {Casablanca.} {Casa Casa.}", 1), join_split_comments(text))

    def test_the_vocabulary_counts_words_without_case(self):
        text = "{casa-} {blanca vive} {CASABLANCA.} {casa casa.}"

        self.assertEqual(("{casablanca vive} {CASABLANCA.} {casa casa.}", 1), join_split_comments(text))

    def test_case_does_not_matter_for_the_vocabulary(self):
        text = "{Nimzo-} {vitsch jogou} {NIMZOVITSCH.}"

        self.assertEqual(("{Nimzovitsch jogou} {NIMZOVITSCH.}", 1), join_split_comments(text))


class ConverterTests(unittest.TestCase):
    def test_the_narrow_column_prose_comes_out_in_one_comment(self):
        report = convert_book_text(NARROW_COLUMN)

        self.assertIn(
            "{O lance do cavalo ataca o peão e prepara o roque; as pretas não têm outra defesa natural.}",
            report.text,
        )
        self.assertEqual(2, report.stats["joined_comments"])
        self.assertIn("2 comentário(s) partido(s) pela coluna juntado(s) ao anterior", report.summary())

    def test_the_moves_are_untouched(self):
        report = convert_book_text(NARROW_COLUMN)

        self.assertTrue(report.text.startswith("1.e4 e5 2.Nf3 Nc6 {"))
        self.assertTrue(report.text.endswith("} 3.Bb5 a6"))


if __name__ == "__main__":
    unittest.main()
