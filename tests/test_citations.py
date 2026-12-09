"""Citacao de lances de outra linha: vira comentario, e so ela (N-02 / R-204).

Um numero de lance menor que o atual ("Compare 1. d4 d5 ...") abre uma citacao.
Antes ela ia ate o proximo `)` ou o resultado -- e engolia, em silencio, os
lances de verdade que viessem depois.

O numero reimpresso com os lances que a linha ja tem e a excecao: o livro esta
retomando a propria partida, e o que vem depois dele e partida.
"""

from __future__ import annotations

import unittest

import _isolation  # noqa: F401

from pgn_live_editor.core.issues import (
    CITATION_COLLECTED,
    GAME_RESUMED,
    UNBALANCED_PAREN,
    UNCLOSED_VARIATION,
)
from pgn_live_editor.core.move_tree import render_game_movetext
from pgn_live_editor.core.normalizer import LiveTextNormalizer
from pgn_live_editor.core.parser import TolerantParser
from pgn_live_editor.core.tokenizer import PGNTokenizer


def parse(text: str):
    normalized = LiveTextNormalizer(locale="en").normalize_with_mapping(text)
    return TolerantParser(locale="en").parse(PGNTokenizer().tokenize(normalized))


class CitationTests(unittest.TestCase):
    def test_the_citation_ends_where_the_game_resumes(self):
        ast = parse("1. e4 e5 2. Nf3 Nc6 Compare 1. d4 d5 in another game. 3. Bb5 a6 4. Ba4 Nf6 1-0")

        self.assertEqual(["e4", "e5", "Nf3", "Nc6", "Bb5", "a6", "Ba4", "Nf6"], [m.san for m in ast.moves])
        self.assertEqual(["Compare 1. d4 d5 in another game."], ast.moves[3].comments_after)

    def test_the_collected_citation_is_shown_for_review(self):
        text = "1. e4 e5 2. Nf3 Nc6 Compare 1. d4 d5 in another game. 3. Bb5"

        ast = parse(text)

        (issue,) = [i for i in ast.issues if i.code == CITATION_COLLECTED]
        self.assertEqual("info", issue.severity)
        self.assertEqual("1. d4 d5 in another game.", text[issue.raw_start : issue.raw_end])

    def test_a_number_of_the_cited_line_that_is_not_legal_here_stays_in_the_citation(self):
        # `3. Nf6` e da linha citada (pretas jogando com numero de brancas):
        # ilegal na partida, entao nao e a partida voltando.
        ast = parse("1. e4 e5 2. Nf3 Nc6 as in 1. d4 Nf6 2. c4 e6 3. Nf6 later 3. Bb5 a6")

        self.assertEqual(["e4", "e5", "Nf3", "Nc6", "Bb5", "a6"], [m.san for m in ast.moves])

    def test_the_citation_still_stops_at_a_closing_parenthesis(self):
        ast = parse("1. e4 e5 2. Nf3 (2. Bc4 Bc5 cf. 1. d4 d5) Nc6 3. Bb5")

        self.assertEqual(["e4", "e5", "Nf3", "Nc6", "Bb5"], [m.san for m in ast.moves])

    def test_a_parenthesis_inside_the_citation_goes_in_whole(self):
        # Antes a citacao engolia o `(` e terminava no `)`: o `)` chegava ao
        # leitor sem variante aberta e virava UNBALANCED_PAREN.
        ast = parse("1. e4 e5 2. Nf3 Nc6 cf. 1. d4 d5 (2. c4 e6) in another game. 3. Bb5 a6")

        self.assertEqual([], [i.code for i in ast.issues if i.code == UNBALANCED_PAREN])
        self.assertEqual(["e4", "e5", "Nf3", "Nc6", "Bb5", "a6"], [m.san for m in ast.moves])
        self.assertEqual(
            ["cf. 1. d4 d5 ( 2. c4 e6 ) in another game."],
            ast.moves[3].comments_after,
        )

    def test_a_nested_parenthesis_inside_the_citation_goes_in_whole(self):
        ast = parse("1. e4 e5 2. Nf3 Nc6 cf. 1. d4 d5 (2. c4 (2... Nf6) e6) later. 3. Bb5 a6")

        movetext = render_game_movetext(ast)

        self.assertEqual([], [i.code for i in ast.issues if i.code == UNBALANCED_PAREN])
        self.assertEqual(["e4", "e5", "Nf3", "Nc6", "Bb5", "a6"], [m.san for m in ast.moves])
        self.assertEqual(movetext.count("("), movetext.count(")"), movetext)

    def test_a_parenthesis_that_never_closes_ends_the_citation_before_it(self):
        # Levar o par inteiro nao pode virar "levar o resto do texto": sem o
        # `)`, a citacao para no `(`, que fica como a variante aberta que e.
        ast = parse("1. e4 e5 2. Nf3 Nc6 cf. 1. d4 d5 (2. c4 e6")

        movetext = render_game_movetext(ast)

        self.assertIn("{cf. 1. d4 d5}", movetext)
        self.assertNotIn("d5 (", movetext)
        self.assertIn(UNCLOSED_VARIATION, [i.code for i in ast.issues])

    def test_the_reprinted_number_and_move_resume_the_game(self):
        # O livro reimprime o numero e o lance que acabou de jogar para o leitor
        # achar o lugar depois do comentario ("18.Bg2 and Black can resign"):
        # o que vem depois e a partida, nao linha citada.
        ast = parse("1. e4 e5 2. Nf3 Nc6 3. Bb5 White is winning after 3. Bb5 a6 4. Ba4 Nf6 1-0")

        self.assertEqual(["e4", "e5", "Nf3", "Nc6", "Bb5", "a6", "Ba4", "Nf6"], [m.san for m in ast.moves])
        self.assertEqual([GAME_RESUMED], [i.code for i in ast.issues if i.code == GAME_RESUMED])
        # O texto reimpresso fica: ele costuma ser uma frase do livro.
        self.assertEqual(["White is winning after 3. Bb5"], ast.moves[4].comments_after)

    def test_the_nag_of_the_reprinted_move_is_not_counted_twice(self):
        ast = parse("1. e4 e5 2. Nf3 Nc6 3. Bb5! and now 3. Bb5! a6 4. Ba4 1-0")

        self.assertEqual(["!"], ast.moves[4].nags)

    def test_the_reprint_may_repeat_more_than_one_move_of_the_line(self):
        # O livro volta dois meios-lances atras e reimprime os dois antes de seguir.
        ast = parse("1. e4 e5 2. Nf3 Nc6 3. Bb5 White stands better after 2... Nc6 3. Bb5 a6 4. Ba4 1-0")

        self.assertEqual(["e4", "e5", "Nf3", "Nc6", "Bb5", "a6", "Ba4"], [m.san for m in ast.moves])

    def test_a_reprint_that_branches_before_the_last_move_is_still_a_citation(self):
        # `3. Bb5 Nf6` repete o lance 3 e **troca** a resposta: e alternativa a
        # partir dali, nao a partida voltando (era o defeito que a citacao pega).
        ast = parse("1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 better was 3. Bb5 Nf6 4. O-O Nxe4 1-0")

        self.assertEqual(["e4", "e5", "Nf3", "Nc6", "Bb5", "a6", "Ba4"], [m.san for m in ast.moves])
        self.assertEqual(1, len([i for i in ast.issues if i.code == CITATION_COLLECTED]))

    def test_a_reprint_whose_continuation_is_not_legal_here_is_still_a_citation(self):
        # Repete a linha ate o fim, mas `e5` nao e legal nesta posicao: o trecho
        # fala de outro tabuleiro.
        ast = parse("1. e4 e5 2. Nf3 Nc6 3. Bb5 compare 3. Bb5 e5 d4 1-0")

        self.assertEqual(["e4", "e5", "Nf3", "Nc6", "Bb5"], [m.san for m in ast.moves])
        self.assertEqual(1, len([i for i in ast.issues if i.code == CITATION_COLLECTED]))

    def test_braces_inside_the_citation_do_not_break_the_comment(self):
        ast = parse("1. e4 e5 2. Nf3 Nc6 cf 1. d4 x}y 3. Bb5")

        movetext = render_game_movetext(ast)

        self.assertEqual(movetext.count("{"), movetext.count("}"), movetext)
        self.assertIn("Bb5", movetext)


if __name__ == "__main__":
    unittest.main()
