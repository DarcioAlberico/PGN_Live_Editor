"""Comentarios do parser: nada some, nada muda de dono, e prosa longa e linear (R-203)."""

from __future__ import annotations

import time
import unittest

import _isolation  # noqa: F401

from pgn_live_editor.core.normalizer import LiveTextNormalizer
from pgn_live_editor.core.parser import TolerantParser
from pgn_live_editor.core.tokenizer import PGNTokenizer


def parse(text: str):
    normalized = LiveTextNormalizer(locale="en").normalize_with_mapping(text)
    return TolerantParser(locale="en").parse(PGNTokenizer().tokenize(normalized))


class CommentOwnershipTests(unittest.TestCase):
    def test_n03_a_comment_before_two_variations_is_not_deleted(self):
        # A prosa entre as variantes se colava ao `{A}` numa lista e nao na
        # outra; a transferencia para a segunda variante apagava o `{A}`.
        ast = parse("1. e4 e5 {A} (2. Nf3) text (1... c5) 2. Nf3")

        e5 = ast.moves[1]
        self.assertIn("A", e5.comments_after)
        everything = " ".join(
            [
                *e5.comments_after,
                *(c for v in ast.moves[0].variations + e5.variations for m in v for c in m.comments_before),
            ]
        )
        self.assertIn("text", everything)

    def test_a_comment_stays_with_its_move_when_the_variation_branches_further_back(self):
        # `{o fianchetto}` comenta `3... b6`. A variante `(1... d5 ...)` e
        # alternativa ao lance 1 das pretas, cinco meio-lances atras: ela nao
        # reabre o lance que o livro discute, e portanto o comentario nao a
        # apresenta. Antes, todo comentario depois do ultimo lance ia para a
        # variante sempre que ela nao continuava a linha, e este chegava ao PGN
        # pendurado em `1. d4`.
        ast = parse("1. d4 Nf6 2. c4 e6 3. Nf3 b6 {o fianchetto} (1... d5 2. c4 e6)")

        b6 = ast.moves[5]
        self.assertEqual("b6", b6.san)
        self.assertEqual(["o fianchetto"], b6.comments_after)
        self.assertEqual([], ast.moves[0].variations[0][0].comments_before)

    def test_prose_after_a_variation_does_not_glue_to_the_comment_before_it(self):
        ast = parse("1. e4 e5 {antes} (1... c5) depois 2. Nf3")

        self.assertNotIn("antes depois", " ".join(ast.moves[1].comments_after))

    def test_prose_words_are_joined_with_single_spaces(self):
        ast = parse("1. e4 e5 a strong   central   move 2. Nf3")

        self.assertEqual(["a strong central move"], ast.moves[1].comments_after)


class LongProseTests(unittest.TestCase):
    def test_n16_long_prose_is_linear_in_the_parser(self):
        # So o parser: normalizar e tokenizar tem custo proprio (Fase 18). Com a
        # juncao string a string, 200 mil palavras levavam 80 s aqui. Linear, 4x
        # mais prosa custa ~4x; quadratico, ~16x. O limite de 8x fica no meio.
        def parse_seconds(words: int) -> float:
            text = "1. e4 e5 " + "pressure " * words + "2. Nf3"
            tokens = PGNTokenizer().tokenize(LiveTextNormalizer(locale="en").normalize_with_mapping(text))
            best = float("inf")
            for _ in range(3):
                started = time.perf_counter()
                ast = TolerantParser(locale="en").parse(tokens)
                best = min(best, time.perf_counter() - started)
            self.assertEqual(["e4", "e5", "Nf3"], [m.san for m in ast.moves])
            return best

        short, long = parse_seconds(10_000), parse_seconds(40_000)

        self.assertLess(
            long / short, 8, f"{short * 1000:.0f} ms para 10 mil palavras, {long * 1000:.0f} ms para 40 mil"
        )


if __name__ == "__main__":
    unittest.main()
