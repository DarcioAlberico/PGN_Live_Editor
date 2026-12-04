"""As tres vistas da arvore (`outline`, `pgn_tree`, `move_tree`) dizem o mesmo (R-604).

As tres andam pela mesma caminhada (`core/tree_walk.py`). O que importa para
quem usa e que elas concordem: a mesma variante com o mesmo rotulo e o mesmo
endereco em todas, porque e o endereco que faz clicar numa vista cair no mesmo
lance da outra.
"""

from __future__ import annotations

import unittest

import _isolation  # noqa: F401

from pgn_live_editor.core.move_tree import build_move_entries
from pgn_live_editor.core.normalizer import LiveTextNormalizer
from pgn_live_editor.core.outline import build_outline, flatten_outline
from pgn_live_editor.core.parser import TolerantParser, Variation
from pgn_live_editor.core.pgn_tree import build_pgn_tree, count_variations
from pgn_live_editor.core.tokenizer import PGNTokenizer

#: Irmas no mesmo lance, variante dentro de variante e duas ramificacoes na
#: mesma linha.
BOOK = "1.e4 e5 ( 1...c5 2.Nf3 ( 2.Nc3 ) d6 ) ( 1...e6 ) 2.Nf3 Nc6 3.Bb5 ( 3.Bc4 Bc5 ( 3...Nf6 ) ) a6"


def parse(text: str):
    normalized = LiveTextNormalizer(locale="en").normalize_with_mapping(text)
    return TolerantParser(locale="en").parse(PGNTokenizer().tokenize(normalized))


def tree_variations(items):
    for item in items:
        for variation in item.variations:
            yield variation
            yield from tree_variations(variation.moves)


def outline_by_first_move(ast) -> dict[str, str]:
    return {line.node_id: line.label for line in flatten_outline(build_outline(ast)) if line.label}


def tree_by_first_move(ast) -> dict[str, str]:
    return {variation.moves[0].node_id: variation.label for variation in tree_variations(build_pgn_tree(ast))}


class TheViewsAgreeTests(unittest.TestCase):
    def test_each_variation_has_the_same_label_and_address_in_both_trees(self):
        ast = parse(BOOK)

        self.assertEqual(["B", "B2", "C", "D", "D2"], sorted(outline_by_first_move(ast).values()))
        self.assertEqual(outline_by_first_move(ast), tree_by_first_move(ast))

    def test_every_address_of_the_trees_names_the_same_move_in_the_move_list(self):
        ast = parse(BOOK)
        by_node_id = {entry.node_id: entry for entry in build_move_entries(ast)}

        def moves(items):
            for item in items:
                yield item
                for variation in item.variations:
                    yield from moves(variation.moves)

        for item in moves(build_pgn_tree(ast)):
            entry = by_node_id[item.node_id]
            self.assertEqual((item.start_index, item.end_index), (entry.start_index, entry.end_index))
        for line in flatten_outline(build_outline(ast)):
            self.assertEqual(line.start_index, by_node_id[line.node_id].start_index)


class EmptyGameTests(unittest.TestCase):
    def test_the_outline_is_an_empty_main_line_at_the_start_of_the_text(self):
        root = build_outline(parse(""))

        self.assertEqual(
            (0, 0, "", "", []), (root.start_index, root.end_index, root.node_id, root.preview, root.children)
        )


class EmptyVariationTests(unittest.TestCase):
    """O analisador nao gera variante vazia a partir de texto, mas a AST a admite."""

    def setUp(self):
        self.ast = parse("1.e4 e5 ( 1...c5 ) 2.Nf3")
        owner = next(move for move in self.ast.moves if move.variations)
        owner.variations.insert(0, Variation(anchor_after=True))
        self.owner_index = self.ast.moves.index(owner)

    def test_it_takes_no_label(self):
        self.assertEqual(["B"], list(outline_by_first_move(self.ast).values()))
        self.assertEqual(1, count_variations(build_pgn_tree(self.ast)))

    def test_its_sister_keeps_the_index_it_has_in_the_ast(self):
        """O endereco e o que os gestos de variante usam para achar a variante."""
        expected = f"{self.owner_index}.1.0"

        self.assertEqual({expected: "B"}, outline_by_first_move(self.ast))
        self.assertEqual({expected: "B"}, tree_by_first_move(self.ast))
        self.assertIn(expected, {entry.node_id for entry in build_move_entries(self.ast)})


class PreviewTests(unittest.TestCase):
    """A previa mostra no maximo N lances e so marca `…` quando corta algum."""

    MAIN = "1.e4 e5 2.Nf3 Nc6 3.Bb5 a6 4.Ba4 Nf6"
    SHOWN = "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6"

    def test_a_line_that_fits_in_the_outline_preview_is_not_marked(self):
        self.assertEqual(self.SHOWN, build_outline(parse(self.MAIN)).preview)

    def test_a_line_one_move_longer_is_cut_and_marked(self):
        self.assertEqual(f"{self.SHOWN} …", build_outline(parse(f"{self.MAIN} 5.O-O")).preview)

    def test_the_collapsed_variation_of_the_tree_follows_the_same_rule(self):
        fits = "1.e4 c5 ( 1...e5 2.Nf3 Nc6 3.Bb5 a6 4.Ba4 ) 2.Nf3"
        longer = "1.e4 c5 ( 1...e5 2.Nf3 Nc6 3.Bb5 a6 4.Ba4 Nf6 ) 2.Nf3"

        self.assertEqual(
            ["B) 1... e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4"], [v.title for v in tree_variations(build_pgn_tree(parse(fits)))]
        )
        self.assertEqual(
            ["B) 1... e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 …"],
            [v.title for v in tree_variations(build_pgn_tree(parse(longer)))],
        )


class BookLabelTests(unittest.TestCase):
    """O rotulo que o livro imprimiu ganha do contado por nivel (L-09, R-803).

    O exemplo da auditoria: o livro escreve

        A1) 3.d4 cxd4
        A2) 3.Bb5+ Bd7

    e o rotulo de cada linha chega ao texto num comentario na cabeca dela.
    `A1` e a continuacao, que no sumario e a propria linha-mae; `A2` e a
    variante, e o sumario tinha de dizer `A2)` e dizia `D)` -- a terceira
    letra da contagem por nivel. Quem le `A2` na pagina nao acha `A2` na
    arvore, que e a unica coisa para que o rotulo serve.
    """

    #: Duas variantes sem rotulo do livro antes da `A2)`, para que a contagem
    #: por nivel chegue justo em `D)`, como na auditoria.
    BOOK = "1.e4 c5 ( 1...e5 ) 2.Nf3 d6 ( 2...Nc6 ) 3.d4 ( {A2)} 3.Bb5+ Bd7 ) cxd4"

    def test_the_line_the_book_called_a2_is_called_a2_in_the_outline(self):
        lines = flatten_outline(build_outline(parse(self.BOOK)))

        labeled = next(line for line in lines if line.preview.startswith("3. Bb5+"))
        self.assertEqual("A2)", labeled.title)

    def test_the_sisters_the_book_left_unlabeled_keep_the_numbering_by_level(self):
        """Numeracao por nivel quando o livro nao traz: as outras duas nao mudam."""
        labels = list(outline_by_first_move(parse(self.BOOK)).values())

        self.assertEqual(["B", "C", "A2"], labels)

    def test_a_variation_inside_a_labeled_line_numbers_from_the_book_label(self):
        """O livro chama de `A2.1)` a continuacao de `A2)`, entao a primeira variante e `A2.2)`."""
        book = "1.e4 c5 ( {A2)} 2.Nf3 d6 ( 2...Nc6 ) ) 2.Nc3"

        self.assertEqual(["A2", "A2.2"], list(outline_by_first_move(parse(book)).values()))

    def test_a_comment_that_is_not_a_book_label_is_not_taken_for_one(self):
        book = "1.e4 c5 ( {Uma ideia antiga.} 1...e5 2.Nf3 ) 2.Nf3"

        self.assertEqual(["B"], list(outline_by_first_move(parse(book)).values()))

    def test_the_other_trees_say_the_same_label(self):
        """R-604: o rotulo do livro vale nas tres vistas, ou clicar numa nao casa com a outra."""
        ast = parse(self.BOOK)

        self.assertEqual(outline_by_first_move(ast), tree_by_first_move(ast))


class AnchorTests(unittest.TestCase):
    def test_the_anchor_is_numbered_even_when_the_book_did_not_print_the_number(self):
        """`2.Nc3` fica guardada em `e5`, que o livro escreveu sem numero."""
        lines = flatten_outline(build_outline(parse("1.e4 e5 2.Nf3 ( 2.Nc3 ) Nc6")))

        self.assertEqual(["", "1... e5"], [line.anchor for line in lines])


class AlternativeToTheFirstMoveTests(unittest.TestCase):
    """`1.d4` nao tem lance anterior onde ficar: sai da mesma posicao que `1.e4`."""

    def setUp(self):
        self.ast = parse("1.e4 ( 1.d4 d5 ) e5 2.Nf3")

    def test_the_tree_hangs_it_under_the_move_it_replaces(self):
        items = build_pgn_tree(self.ast)

        self.assertEqual(["B"], [variation.label for variation in items[0].variations])
        self.assertEqual(["1. d4", "1... d5"], [move.label for move in items[0].variations[0].moves])

    def test_its_moves_are_played_from_the_start(self):
        entry = next(entry for entry in build_move_entries(self.ast) if entry.node.san == "d5")

        self.assertEqual(["d4", "d5"], [move.san for move in entry.path])


class VariationAfterTheLastMoveTests(unittest.TestCase):
    """`2...Nc6` sai da posicao depois de `2.Nf3`, o ultimo lance da linha."""

    def setUp(self):
        self.ast = parse("1.e4 e5 2.Nf3 ( 2...Nc6 3.Bb5 )")

    def test_the_tree_hangs_it_under_the_last_move(self):
        items = build_pgn_tree(self.ast)

        self.assertEqual(["B"], [variation.label for variation in items[-1].variations])
        self.assertEqual(["2... Nc6", "3. Bb5"], [move.label for move in items[-1].variations[0].moves])

    def test_its_moves_are_played_after_the_whole_main_line(self):
        entry = next(entry for entry in build_move_entries(self.ast) if entry.node.san == "Bb5")

        self.assertEqual(["e4", "e5", "Nf3", "Nc6", "Bb5"], [move.san for move in entry.path])
        self.assertEqual(1, entry.depth)


if __name__ == "__main__":
    unittest.main()
