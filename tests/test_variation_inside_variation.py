"""A variante que o livro escreve ao lado de outra, mas que sai de dentro dela."""

from __future__ import annotations

import unittest

import _isolation  # noqa: F401
import chess

from pgn_live_editor.core.move_tree import pgn_line
from pgn_live_editor.core.normalizer import LiveTextNormalizer
from pgn_live_editor.core.parser import TolerantParser, iter_moves
from pgn_live_editor.core.text_ops import apply_edits, promote_variation, reanchor_variation
from pgn_live_editor.core.tokenizer import PGNTokenizer

MAIN = "1.e4 e5 2.Nf3 Nc6 3.Bb5 a6"
FIRST = "(3...Nf6 4.O-O Nxe4 5.d4 Nd6)"


#: Final de um diagrama lido do PDF: a FEN conta do lance 1 e o livro imprime 62.
ENDGAME = "8/8/3k4/3p1p2/3P1P2/3K2P1/7b/8 w - - 0 1"


def parse(text: str, fen: str = chess.STARTING_FEN):
    normalized = LiveTextNormalizer(locale="en").normalize_with_mapping(text)
    return TolerantParser(locale="en").parse(PGNTokenizer().tokenize(normalized), fen)


def rejected(game) -> list[str]:
    return [issue.raw_text for issue in game.issues if issue.code == "UNRECOGNIZED_MOVE"]


def owners(game) -> list[tuple[str, bool, str]]:
    """(lance dono, sai de depois dele?, primeiro lance) de cada variante."""
    return [
        (move.san, variation.anchor_after, variation[0].san)
        for move in iter_moves(game.moves)
        for variation in move.variations
    ]


def owner_of(game, first_san: str):
    return next(
        (move, index)
        for move in iter_moves(game.moves)
        for index, variation in enumerate(move.variations)
        if variation[0].san == first_san
    )


class AnchorInsideTheClosedVariationTests(unittest.TestCase):
    def test_the_second_replaces_a_move_of_the_first(self):
        game = parse(f"{MAIN} {FIRST} (5.Re1 Nd6 6.Nxe5) 4.Ba4 Nf6")
        self.assertEqual([], rejected(game))
        self.assertIn(("Nxe4", True, "Re1"), owners(game))
        self.assertEqual("Nf6", game.moves[-1].san)

    def test_a_third_also_finds_the_first(self):
        game = parse(f"{MAIN} {FIRST} (5.Re1 Nd6 6.Nxe5) (4...Be7 5.Re1 d6) 4.Ba4 Nf6")
        self.assertEqual([], rejected(game))
        self.assertIn(("O-O", True, "Be7"), owners(game))

    def test_a_variation_of_the_second_line_is_searched_too(self):
        game = parse(f"{MAIN} (3...Nf6 4.O-O (4.d3 Bc5 5.c3 O-O) 4...Nxe4) (5.Bg5 h6 6.Bxf6) 4.Ba4 Nf6")
        self.assertEqual([], rejected(game))
        self.assertIn(("Bc5", True, "Bg5"), owners(game))

    def test_the_outer_line_wins_when_it_plays_everything(self):
        game = parse(f"{MAIN} {FIRST} (3...d6 4.O-O) 4.Ba4 Nf6")
        self.assertIn(("Bb5", True, "d6"), owners(game))

    def test_a_move_of_the_outer_line_ends_the_search(self):
        # Depois de `4.Ba4` a primeira variante ja passou: `5.Re1` nao e mais dela.
        game = parse(f"{MAIN} {FIRST} 4.Ba4 Nf6 (5.Re1 Nd6 6.Nxe5)")
        self.assertNotIn(("Nxe4", True, "Re1"), owners(game))

    def test_the_search_does_not_leak_into_the_next_variation(self):
        game = parse(f"{MAIN} {FIRST} (3...d6 (5.Re1 Nd6 6.Nxe5) 4.O-O) 4.Ba4 Nf6")
        self.assertNotIn(("Nxe4", True, "Re1"), owners(game))

    def test_one_move_with_the_wrong_number_is_a_coincidence(self):
        # `Re1` joga depois de `4.O-O Nxe4`, mas o livro imprime 9.
        game = parse(f"{MAIN} {FIRST} (9.Re1) 4.Ba4 Nf6")
        self.assertIn(("a6", True, "Re1"), owners(game))

    def test_the_right_number_inside_beats_a_wrong_one_outside(self):
        # `Bxc6 dxc6 6.h3` tambem joga depois de `3...a6`, mas ali seria o lance 4.
        game = parse(f"{MAIN} (3...Nf6 4.O-O Bc5) (5.Bxc6 dxc6 6.h3) 4.Ba4 Nf6")
        self.assertIn(("Bc5", True, "Bxc6"), owners(game))

    def test_the_right_number_is_the_one_the_book_counts_from_the_diagram(self):
        game = parse("62.Ke3 Ke6 (62...Ke7 63.Kf3 Kd6) (64.Kf2 Ke7) 63.Kf3 Kd6", ENDGAME)
        self.assertIn(("Kd6", True, "Kf2"), owners(game))

    def test_numbers_that_drifted_do_not_pull_the_variation_inside(self):
        # Daqui em diante o livro numera um a mais: o 5 da segunda e o lance 4 da linha de fora.
        game = parse(f"{MAIN} (4...Nf6 5.O-O Bc5) (5.Bxc6 dxc6 6.h3) 5.Ba4 Nf6")
        self.assertIn(("a6", True, "Bxc6"), owners(game))

    def test_between_two_wrong_numbers_the_outer_line_wins(self):
        # O 8 esta mais perto do 5 (dentro) que do 4 (fora), e errado nos dois.
        game = parse(f"{MAIN} (3...Nf6 4.O-O Bc5) (8.Bxc6 dxc6 9.h3) 4.Ba4 Nf6")
        self.assertIn(("a6", True, "Bxc6"), owners(game))

    def test_the_prose_between_the_two_opens_the_second(self):
        game = parse(f"{MAIN} {FIRST} {{better is}} (5.Re1 Nd6 6.Nxe5) 4.Ba4 Nf6")
        owner, index = owner_of(game, "Re1")
        self.assertEqual(["better is"], owner.variations[index][0].comments_before)

    def test_the_line_goes_to_pgn_inside_the_first(self):
        game = parse(f"{MAIN} {FIRST} (5.Re1 Nd6 6.Nxe5) 4.Ba4 Nf6")
        owner, _index = owner_of(game, "Nf6")
        first = owner.variations[0]
        alternatives = {move.san: [line[0].san for line in lines] for move, lines in pgn_line(first)}
        self.assertEqual(["Re1"], alternatives["d4"])


class EditingTheSecondVariationTests(unittest.TestCase):
    TEXT = f"{MAIN} {FIRST} (5.Re1 Nd6 6.Nxe5) 4.Ba4 Nf6"

    def test_promoting_it_refuses_instead_of_breaking_the_parentheses(self):
        game = parse(self.TEXT)
        owner, index = owner_of(game, "Re1")
        result = promote_variation(self.TEXT, game, owner, index)
        self.assertEqual([], result.edits)
        self.assertIn("fora", result.message)

    def test_a_variation_written_inside_is_still_promoted(self):
        text = f"{MAIN} (3...Nf6 4.O-O Nxe4 5.d4 (5.Re1 Nd6) 5...Nd6) 4.Ba4 Nf6"
        game = parse(text)
        promoted = apply_edits(text, promote_variation(text, game, *owner_of(game, "Re1")).edits)
        self.assertIn("Nxe4 5.Re1 Nd6 (5.d4 5...Nd6))", promoted)
        self.assertEqual([], rejected(parse(promoted)))

    def test_it_can_be_moved_inside_by_reanchoring_to_the_same_move(self):
        game = parse(self.TEXT)
        owner, index = owner_of(game, "Re1")
        moved = apply_edits(self.TEXT, reanchor_variation(self.TEXT, owner, index, owner).edits)
        self.assertIn("Nxe4 (5. Re1 Nd6 6.Nxe5) 5.d4 Nd6)", moved)
        self.assertEqual([], rejected(parse(moved)))


if __name__ == "__main__":
    unittest.main()
