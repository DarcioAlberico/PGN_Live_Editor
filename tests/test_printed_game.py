"""A partida em parágrafos só de lances, e o comentário entre eles (`core/printed_game.py`)."""

from __future__ import annotations

import re
import unittest

import _isolation  # noqa: F401
from test_diagram_lead import analyze

from pgn_live_editor.core.book_import import BookImportOptions, convert_book_text
from pgn_live_editor.core.printed_game import printed_game, reads_better
from pgn_live_editor.core.text_block import BlockReader

OPENING = "1. e4 e5 2. Nf3 Nc6 3. Bb5"
#: Quatro parágrafos de partida; o comentário de `NOTE` entra depois do segundo.
BEFORE = [OPENING, "3... a6 4. Ba4 Nf6"]
AFTER = ["5. O-O Be7 6. Re1", "6... b5 7. Bb3 d6"]
MAIN = "e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6 O-O Be7 Re1 b5 Bb3 d6".split()


def page(*notes: str, before: list[str] = BEFORE, after: list[str] = AFTER) -> list[str]:
    return [*before, *notes, *after]


def game_of(paragraphs: list[str]) -> str:
    text = printed_game(paragraphs, BlockReader("pt"))
    assert text is not None
    return text


def main_line(text: str) -> list[str]:
    [game] = analyze(text)
    return [move.san for move in game.ast.moves]


class MissingMoveTests(unittest.TestCase):
    """O livro perdeu um lance: o que vem depois do buraco continua sendo a partida."""

    PAGE = [
        OPENING,
        "3... a6 4. Ba4 Nf6",
        "5. O-O Be7 6. Re1",
        "Melhor que 6. d3.",
        "7. Bb3 d6",
        "8. c3 O-O",
        "9. h3 Nb8",
    ]

    def test_the_moves_after_the_hole_stay_in_the_line(self):
        text = game_of(self.PAGE)
        self.assertTrue(text.endswith("6. Re1 {Melhor que 6. d3.} 7. Bb3 d6 8. c3 O-O 9. h3 Nb8"), text)

    def test_the_missing_move_put_back_makes_the_whole_game_play(self):
        text = game_of(self.PAGE).replace("7. Bb3", "6... b5 7. Bb3")
        self.assertEqual([*MAIN, *"c3 O-O h3 Nb8".split()], main_line(text))

    def test_a_whole_number_may_be_missing_but_not_more(self):
        head = [OPENING, "3... a6 4. Ba4 Nf6", "5. O-O Be7"]
        self.assertTrue(game_of([*head, "7. Bb3 d6", "8. c3 O-O"]).endswith("7. Bb3 d6 8. c3 O-O"))
        self.assertIsNone(printed_game([*head, "7... d6", "8. c3 O-O"], BlockReader("pt")))

    def test_the_move_printed_further_down_is_not_missing(self):
        text = game_of([OPENING, "3... a6 4. Ba4 Nf6", "5. O-O Be7", "6... d6 7. Bb3", *AFTER[:0], "6. Re1", AFTER[1]])
        self.assertEqual(MAIN, main_line(text))


class MainLineTests(unittest.TestCase):
    def assert_reads_the_game(self, paragraphs: list[str]) -> None:
        self.assertEqual(MAIN, main_line(game_of(paragraphs)))

    def test_the_paragraphs_of_moves_are_the_game(self):
        note = "A alternativa era 4... d6 5. c3 Bd7, com jogo sólido."
        self.assertEqual(
            f"{OPENING} 3... a6 4. Ba4 Nf6 {{A alternativa era}} ( 4... d6 5. c3 Bd7 ) {{, com jogo sólido.}} "
            "5. O-O Be7 6. Re1 6... b5 7. Bb3 d6",
            game_of(page(note)),
        )

    def test_a_cited_move_with_the_next_number_does_not_move_the_game(self):
        self.assert_reads_the_game(page("Agora 5. d3 seria calmo, e depois de 5. d3 d6 6. c3 a luta recomeça."))

    def test_the_paragraph_may_omit_the_number_that_continues_the_line(self):
        self.assert_reads_the_game([OPENING, "a6 4. Ba4 Nf6", *AFTER])

    def test_an_extra_digit_in_a_number_does_not_stop_the_game(self):
        self.assert_reads_the_game([OPENING, "3... a6 4. Ba4 Nf6", "15. O-O Be7 6. Re1", AFTER[1]])

    def test_the_number_that_lost_or_won_a_digit_is_corrected_with_a_note(self):
        long = "5. O-O Be7 6. Re1 b5 7. Bb3 d6 8. c3 O-O 9. h3 Nb8 10. d4 Nbd7"
        for printed, right, tail in (
            ("15. O-O Be7 6. Re1", "5. O-O Be7 6. Re1", AFTER[1:]),
            ("1. Nbd2 Bb7 12. Bc2", "11. Nbd2 Bb7 12. Bc2", []),
        ):
            with self.subTest(printed):
                notes: list[str] = []
                before = [*BEFORE] if tail else [*BEFORE, long]
                text = printed_game([*before, printed, *tail], BlockReader("pt"), notes)
                self.assertIn(right, text or "")
                self.assertEqual(1, len(notes))
                self.assertIn(f"{printed.split()[0]} foi lido como {right.split()[0]}", notes[0])

    def test_the_dots_of_black_left_out_are_not_a_wrong_number(self):
        notes: list[str] = []
        text = printed_game([*BEFORE, AFTER[0], "6. b5 7. Bb3 d6"], BlockReader("pt"), notes)
        self.assertTrue((text or "").endswith("6. b5 7. Bb3 d6"), text)
        self.assertEqual([], notes)

    def test_the_right_numbers_are_left_alone(self):
        notes: list[str] = []
        printed_game(page(), BlockReader("pt"), notes)
        self.assertEqual([], notes)

    def test_the_report_tells_the_corrected_number(self):
        long = "8. c3 O-O 9. h3 Nb8 10. d4 Nbd7"
        paragraphs = [*page(), long, "1. Nbd2 Bb7 12. Bc2 Re8", "13. Nf1 Bf8"]
        report = convert_book_text("\n\n".join(paragraphs), BookImportOptions(locale="pt"))
        self.assertIn("11. Nbd2 Bb7 12. Bc2 Re8 13. Nf1 Bf8", report.text)
        self.assertIn("O número 1. foi lido como 11., pela contagem dos lances da partida.", report.notes)

    def test_a_move_that_lost_its_number_is_still_the_game(self):
        self.assert_reads_the_game([OPENING, "a6!", "4. Ba4 Nf6", *AFTER])

    def test_a_loose_move_is_a_comment_when_the_page_does_not_resume_after_it(self):
        self.assertIn("{a6}", game_of(page("a6")))
        self.assertTrue(game_of([*page(), "a5"]).endswith("{a5}"))

    def test_the_en_passant_mark_does_not_stop_the_game(self):
        text = game_of(["1. e4 h6 2. e5 d5", "3. exd6 e.p. Qxd6", "4. d4 Nf6", "5. Nf3 Bf5"])
        self.assertEqual("e4 h6 e5 d5 exd6 Qxd6 d4 Nf6 Nf3 Bf5".split(), main_line(text))

    def test_the_mark_only_counts_after_a_move(self):
        self.assertEqual(MAIN, main_line(game_of([*page(), "e.p. 8. c3 O-O"])))

    def test_the_move_named_in_a_sentence_is_not_the_one_that_lost_its_number(self):
        paragraphs = [OPENING, "O lance a6 é o mais usado.", "4. Ba4 Nf6", *AFTER, "8. c3 O-O"]
        self.assertIn("3. Bb5 {O lance a6 é o mais usado.} 4. Ba4 Nf6", game_of(paragraphs))

    def test_the_game_goes_on_before_the_prose_of_its_paragraph(self):
        text = game_of([*page(), "8. c3 O-O, e as brancas estão melhor."])
        self.assertEqual([*MAIN, "c3", "O-O"], main_line(text))
        self.assertTrue(text.endswith("8. c3 O-O {e as brancas estão melhor.}"), text)

    def test_the_move_that_opens_a_comment_is_a_citation_when_the_game_plays_it_later(self):
        self.assert_reads_the_game(page("5. d3 é a alternativa mais calma."))

    def test_the_sentence_before_the_last_moves_makes_them_a_citation(self):
        text = game_of([*page(), "Depois viria 8. c3 O-O, com igualdade."])
        self.assertEqual(MAIN, main_line(text))

    def test_the_result_ends_the_game_outside_the_comment(self):
        self.assertTrue(game_of([*page(), "1-0"]).endswith("d6 1-0"))

    def test_the_result_after_the_last_move_stays_with_it(self):
        self.assertTrue(game_of([*page(), "8. c3 O-O 1-0"]).endswith("8. c3 O-O 1-0"))

    def test_the_result_does_not_hide_the_line_that_omits_its_number(self):
        text = game_of([*page(), "8. c3", "O-O 9. h3 1-0"])
        self.assertEqual([*MAIN, "c3", "O-O", "h3"], main_line(text))
        self.assertTrue(text.endswith("9. h3 1-0"), text)

    def test_the_comment_that_came_ready_keeps_its_braces(self):
        ready = "{ PDF página 90 }"
        self.assertIn(f"Nf6 {ready} 5. O-O", game_of(page(ready)))

    def test_fewer_than_four_paragraphs_do_not_show_the_layout(self):
        self.assertIsNone(printed_game([*BEFORE, "Comentário.", AFTER[0]], BlockReader("pt")))

    def test_a_page_that_starts_in_the_middle_is_not_a_game(self):
        self.assertIsNone(printed_game(["12. a3 a5", "13. h3 h6", "14. b3 b6", "15. g3 g6"], BlockReader("pt")))


class CitationTests(unittest.TestCase):
    def test_a_line_that_does_not_play_stays_in_the_comment(self):
        note = "Falha 4... d6 5. Qh8 Bd7, claro."
        self.assertIn(f"{{{note}}}", game_of(page(note)))

    def test_every_line_that_does_not_play_stays_there(self):
        note = "Falha 4... d6 5. Qh8 Bd7, e falha 4... Be7 5. Qa8 d6."
        self.assertIn(f"{{{note}}}", game_of(page(note)))

    def test_the_line_that_only_played_inside_another_goes_back_with_it(self):
        note = "Falha 4... d6 5. Qh8 Bd7, e também 5. d4 Bg4 nesse caso."
        self.assertIn(f"{{{note}}}", game_of(page(note)))

    def test_two_lines_side_by_side_are_two_variations(self):
        self.assertIn(
            "{Vale} ( 4... d6 5. c3 ) ( 4... Be7 5. O-O ) 5. O-O Be7",
            game_of(page("Vale 4... d6 5. c3, 4... Be7 5. O-O.")),
        )

    def test_the_number_without_a_move_stays_in_the_sentence(self):
        self.assertIn("( 4... d6 5. c3 Bd7 ) {6. e segue.}", game_of(page("Vale 4... d6 5. c3 Bd7 6. e segue.")))

    def test_one_move_alone_stays_in_the_comment(self):
        note = "Também se joga 4... d6 nesta posição."
        self.assertIn(f"{{{note}}}", game_of(page(note)))

    def test_only_the_line_that_plays_leaves_the_comment(self):
        note = "Falha 4... d6 5. Qh8 Bd7, mas serve 4... Be7 5. O-O d6 aqui."
        self.assertIn(
            "{Falha 4... d6 5. Qh8 Bd7, mas serve} ( 4... Be7 5. O-O d6 ) {aqui.}",
            game_of(page(note)),
        )

    def test_the_sentence_in_the_middle_of_a_line_stays_inside_the_variation(self):
        self.assertIn(
            "( 4... d6 5. c3 {e agora} 5... Bd7 6. d4 )",
            game_of(page("Vale 4... d6 5. c3 e agora 5... Bd7 6. d4.")),
        )

    def test_the_descriptive_line_of_the_comment_becomes_a_variation(self):
        self.assertIn("( 4. ... P3D; 5. P3B, B2D )", game_of(page("Vale 4. ... P3D; 5. P3B, B2D com calma.")))

    def test_the_line_from_the_next_move_of_the_game_is_its_variation(self):
        self.assertIn("( 5. d3 d6 6. c3 )", game_of(page("Se 5. d3 d6 6. c3, a luta é lenta.")))

    def test_braces_of_the_page_do_not_close_the_comment(self):
        self.assertIn("{Veja (isto) aqui.}", game_of(page("Veja {isto} aqui.")))


class ConversionTests(unittest.TestCase):
    NOTE = "A alternativa era 4... d6 5. c3 Bd7 6. d4 Nge7, e as pretas têm uma posição sólida."
    TEXT = "\n\n".join([*page(NOTE), "Também havia 7... O-O 8. c3 d5.", "8. c3 O-O"])

    def convert(self, text: str, **options: bool):
        return convert_book_text(text, BookImportOptions(locale="pt", **options))

    def test_the_conversion_keeps_the_game_apart_from_the_comment(self):
        report = self.convert(self.TEXT)
        self.assertEqual([*MAIN, "c3", "O-O"], main_line(report.text))
        self.assertEqual(1, report.stats["printed_games"])
        self.assertIn("1 partida(s) lida(s) pelos parágrafos só de lances", report.summary())

    def test_no_word_of_the_page_is_lost(self):
        letters = re.compile(r"[\W_]")
        self.assertEqual(letters.sub("", self.TEXT), letters.sub("", self.convert(self.TEXT).text))

    def test_each_game_of_the_page_is_read_on_its_own(self):
        report = self.convert(f"{self.TEXT}\n\n=== Outra ===\n\n{self.TEXT}")
        self.assertEqual(2, report.stats["printed_games"])
        self.assertIn("=== Outra ===", report.text)
        self.assertEqual(2, len(analyze(report.text)))

    def test_the_options_of_the_dialog_turn_it_off(self):
        for option in ("prose_to_comments", "regressions_to_variations", "labels_to_variations"):
            with self.subTest(option):
                self.assertEqual(0, self.convert(self.TEXT, **{option: False}).stats["printed_games"])

    def test_the_page_with_labels_keeps_its_own_tree(self):
        labelled = f"{self.TEXT}\n\nA) 9. d4 Bg4\n\nB) 9. h3 Na5"
        self.assertEqual(0, self.convert(labelled).stats["printed_games"])


class ReadsBetterTests(unittest.TestCase):
    def test_the_longer_main_line_wins(self):
        reader = BlockReader("en")
        game = " ".join(BEFORE)
        self.assertTrue(reads_better(f"{game} 5. O-O", game, reader))
        self.assertFalse(reads_better(game, game, reader))

    def test_the_refusals_it_brings_count_against_it(self):
        reader = BlockReader("en")
        game = " ".join(BEFORE)
        self.assertTrue(reads_better(f"{game} 5. O-O Be7 6. Qh8", game, reader))
        self.assertFalse(reads_better(f"{game} 5. O-O 5... Qa1 6. Qh8", game, reader))

    def test_a_few_moves_play_anywhere_by_chance(self):
        reader = BlockReader("en")
        self.assertFalse(reads_better("1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4", "1. e4", reader))
        self.assertTrue(reads_better("1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6", "1. e4", reader))


if __name__ == "__main__":
    unittest.main()
