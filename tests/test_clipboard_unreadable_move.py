"""C1: o lance que o programa nao leu nao pode levar o resto da linha com ele.

Transcrever um livro e copiar trechos: a linha principal para conferir contra a
pagina, uma variante para colar noutro ponto, a FEN de um diagrama. Um livro de
OCR quase sempre tem um lance torto no meio -- e era ali que a copia acabava.

* `_format_line` escrevia o lance e **saia do laco** quando o tabuleiro nao o
  conseguia jogar. A linha principal do gabarito Smyslov-Rudakovsky com um
  `16. Bxf6` lido como `16. Qz9` saia com 47 dos 86 lances, calada: o que o
  usuario colava do outro lado era meia partida que parecia inteira.
* `board_at` parava no mesmo lance e devolvia a posicao de **antes** dele como
  se fosse a pedida. A FEN copiada era de outro lance, e o `[FEN]` do trecho
  exportado abria a partida numa posicao que nunca esteve no livro.

A politica agora e a do escritor de PGN (`move_tree`): o lance nao reconhecido
vai entre chaves, o tabuleiro nao anda e a linha segue. A posicao que nao se
sabe qual e volta como `None`, e a copia nao copia nada em vez de copiar uma
posicao errada.
"""

from __future__ import annotations

import io
import pathlib
import unittest
from collections import Counter

import _isolation  # noqa: F401
import chess
import chess.pgn

from pgn_live_editor.core.move_tree import MoveEntry, build_move_entries, render_game_movetext
from pgn_live_editor.core.normalizer import LiveTextNormalizer
from pgn_live_editor.core.parser import GameAST, TolerantParser
from pgn_live_editor.core.tokenizer import PGNTokenizer
from pgn_live_editor.services.clipboard_service import board_at, copy_text

CORPUS = pathlib.Path(__file__).parent / "corpus"

#: O gabarito do dono com um lance de brancas ilegivel no meio (lance 16).
GARBLED_SAN = "Qz9"


def parse(text: str, locale: str = "en") -> GameAST:
    normalized = LiveTextNormalizer(locale=locale).normalize_with_mapping(text)
    return TolerantParser(locale=locale).parse(PGNTokenizer().tokenize(normalized))


def entry_of(ast: GameAST, san: str) -> MoveEntry:
    return next(entry for entry in build_move_entries(ast) if entry.node.display_san == san)


def written_tokens(copied: str) -> Counter[str]:
    """Quantas vezes cada pedaco aparece no trecho, chaves a parte.

    Conta o que **esta** no trecho, nao em que forma: um lance ilegivel vai
    entre chaves, e o que importa aqui e que ele nao tenha sumido.
    """
    return Counter(token.strip("{}()") for token in copied.split())


def missing_moves(ast: GameAST, copied: str) -> list[str]:
    """Os lances da linha principal que o trecho copiado nao traz."""
    written = written_tokens(copied)
    absent: list[str] = []
    for san, needed in Counter(move.display_san for move in ast.moves).items():
        if written[san] < needed:
            absent.extend([san] * (needed - written[san]))
    return absent


class GabaritoWithOneUnreadableMoveTests(unittest.TestCase):
    """O arquivo que o dono confere, com um lance trocado como o OCR o troca."""

    @classmethod
    def setUpClass(cls):
        clean = (CORPUS / "smyslov_rudakovsky_1945.expected.pgn").read_text(encoding="utf-8")
        cls.clean_ast = parse(clean)
        cls.garbled_ast = parse(clean.replace("16. Bxf6", f"16. {GARBLED_SAN}"))

    def test_the_mainline_copy_does_not_stop_at_the_unreadable_move(self):
        copied = copy_text("mainline", self.garbled_ast, None)

        self.assertIn(f"{{16. {GARBLED_SAN}}}", copied)
        # Antes: a copia acabava em `16. Qz9`, com 47 dos 95 pedacos da linha.
        self.assertEqual([], missing_moves(self.garbled_ast, copied))
        self.assertIn(self.garbled_ast.moves[-1].display_san, copied)

    def test_the_mainline_copy_says_what_the_pgn_export_says(self):
        """Uma politica so para lance ilegivel: a do escritor de PGN."""
        copied = copy_text("mainline", self.garbled_ast, None)
        exported = render_game_movetext(self.garbled_ast, canonical_nags=True)

        self.assertEqual([], missing_moves(self.garbled_ast, exported), "o gabarito desta regra mudou")
        self.assertIn(f"{{16. {GARBLED_SAN}}}", exported)
        self.assertEqual([], missing_moves(self.garbled_ast, copied))

    def test_a_fragment_from_a_move_after_the_unreadable_one_is_whole(self):
        entry = entry_of(self.garbled_ast, "Qc5+")

        copied = copy_text("no_comments", self.garbled_ast, entry)

        # O trecho abre no lance pedido e com numero, como todo trecho abre.
        self.assertTrue(copied.split()[0].endswith("..."), copied[:40])
        self.assertEqual("Qc5+", copied.split()[1])
        # Antes, o trecho morria em `{22. f6}`, o primeiro ilegivel depois daqui.
        self.assertIn(self.garbled_ast.moves[-1].display_san, copied)

    def test_a_copied_fragment_still_reads_back_without_errors(self):
        """O SAN impossivel fica dentro das chaves: quem le o trecho nao se perde."""
        fragment = copy_text("mainline", self.garbled_ast, None)
        destination = f'[Event "Destino"]\n[Result "*"]\n\n{fragment} *\n'

        game = chess.pgn.read_game(io.StringIO(destination))

        assert game is not None
        self.assertEqual([], game.errors)
        self.assertGreater(len(list(game.mainline_moves())), 20)

    def test_a_clean_game_is_copied_exactly_as_before(self):
        copied = copy_text("mainline", self.clean_ast, None)

        self.assertNotIn("{", copied)
        self.assertTrue(copied.startswith("1. e4 c5 2. Nf3 e6 3. d4 cxd4"), copied[:60])


class UnknownPositionTests(unittest.TestCase):
    """Depois de um lance ilegivel nao ha posicao: ninguem sabe o que o livro jogou."""

    def setUp(self):
        # `3. Qz9` nao e lance nenhum; o que vem depois dele o parser tambem nao
        # consegue jogar, que e o que um lance perdido faz com a linha inteira.
        self.ast = parse(f"1. e4 e5 2. Nf3 Nc6 3. {GARBLED_SAN} Bc5 4. O-O Nf6\n")
        self.after_e4 = entry_of(self.ast, "e4")
        self.unreadable = entry_of(self.ast, GARBLED_SAN)
        self.after_unreadable = entry_of(self.ast, "Bc5")

    def test_a_position_the_board_can_reach_still_comes_back(self):
        board = board_at(self.after_e4, chess.STARTING_FEN)

        assert board is not None
        self.assertEqual(chess.Board().fen().replace("w", "b", 1).split()[1], board.fen().split()[1])
        self.assertEqual(copy_text("fen", self.ast, self.after_e4), board.fen())

    def test_the_position_after_an_unreadable_move_is_not_invented(self):
        self.assertIsNone(board_at(self.unreadable, chess.STARTING_FEN))
        self.assertIsNone(board_at(self.after_unreadable, chess.STARTING_FEN))

    def test_copying_the_fen_past_an_unreadable_move_copies_nothing(self):
        """Antes vinha a FEN de **antes** do lance torto, sem dizer que era outra."""
        before_the_hole = board_at(self.unreadable, chess.STARTING_FEN, before_move=True)

        assert before_the_hole is not None
        self.assertEqual("", copy_text("fen", self.ast, self.unreadable))
        self.assertEqual("", copy_text("fen", self.ast, self.after_unreadable))

    def test_a_game_fragment_is_not_exported_from_a_position_nobody_knows(self):
        copied = copy_text("game_from_here", self.ast, self.after_unreadable)

        self.assertEqual("", copied)

    def test_a_game_fragment_from_the_unreadable_move_starts_before_it(self):
        """A posicao **antes** do lance torto se sabe: o trecho sai de la."""
        copied = copy_text("game_from_here", self.ast, self.unreadable)

        self.assertIn('[SetUp "1"]', copied)
        self.assertIn(f"{{3. {GARBLED_SAN}}}", copied)
        headers = chess.pgn.read_game(io.StringIO(copied))
        assert headers is not None
        self.assertEqual([], headers.errors)


if __name__ == "__main__":
    unittest.main()
