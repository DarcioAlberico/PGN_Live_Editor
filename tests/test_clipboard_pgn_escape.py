"""R-806: o que sai pela area de transferencia tem de voltar inteiro.

O trecho copiado quase nunca para no editor de texto de quem copiou: ele e
colado de volta no proprio programa, ou num arquivo `.pgn` que outro programa
le. Dois caracteres sao o bastante para o trecho voltar diferente do que saiu:

* `"` e `\\` num valor de tag. O padrao PGN exige os dois escapados, e e assim
  que o leitor **deste** programa (`extract_pgn_headers`) le. Sem o escape, a
  linha deixa de ser cabecalho para ele: o bloco acaba ali e os cabecalhos
  seguintes viram prosa da partida.
* `}` num comentario. O PGN nao tem escape para ele; ele simplesmente **fecha**
  o comentario, e o `python-chess` engole o resto sem acusar erro nenhum.
"""

from __future__ import annotations

import io
import os
import unittest

import _isolation  # noqa: F401
import chess
import chess.pgn

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pgn_live_editor.core.move_tree import build_move_entries  # noqa: E402
from pgn_live_editor.core.normalizer import LiveTextNormalizer  # noqa: E402
from pgn_live_editor.core.parser import GameAST, TolerantParser  # noqa: E402
from pgn_live_editor.core.pgn_headers import extract_pgn_headers  # noqa: E402
from pgn_live_editor.core.tokenizer import PGNTokenizer  # noqa: E402
from pgn_live_editor.services.clipboard_service import copy_text  # noqa: E402


def parse_text(text: str, start_fen: str = chess.STARTING_FEN) -> GameAST:
    normalized = LiveTextNormalizer(locale="pt").normalize_with_mapping(text)
    tokens = PGNTokenizer().tokenize(normalized)
    return TolerantParser(locale="pt").parse(tokens, start_fen=start_fen)


class CopiedTagsTests(unittest.TestCase):
    """Apelido entre aspas e caminho com barra invertida sao nomes de livro comuns."""

    def setUp(self):
        self.ast = parse_text("1. e4 e5 2. Nf3 Nc6\n")
        self.entry = build_move_entries(self.ast)[0]
        # Os valores chegam aqui **ja sem escape**: `extract_pgn_headers` desfaz
        # o escape ao ler o documento, e a copia recebe `dict(ast.headers)`.
        self.headers = {
            "Event": "Torneio \\ Moscou",
            "White": 'Smyslov "o Mago"',
            "Black": "Botvinnik",
        }

    def copied(self) -> str:
        return copy_text("game_from_here", self.ast, self.entry, chess.STARTING_FEN, self.headers)

    def test_our_own_reader_gets_every_tag_back(self):
        headers, body, _consumed = extract_pgn_headers(self.copied())

        self.assertEqual('Smyslov "o Mago"', headers.get("White"))
        self.assertEqual("Torneio \\ Moscou", headers.get("Event"))
        # Sem o escape o bloco morria no `White`: `Black`, `Result`, `SetUp` e
        # `FEN` ficavam fora e apareciam no corpo da partida.
        self.assertEqual("Botvinnik", headers.get("Black"))
        self.assertEqual("*", headers.get("Result"))
        self.assertIn("FEN", headers)
        self.assertNotIn("[Black", body)

    def test_python_chess_rereads_the_whole_game(self):
        game = chess.pgn.read_game(io.StringIO(self.copied()))

        assert game is not None
        self.assertEqual([], game.errors)
        self.assertEqual(["e2e4", "e7e5", "g1f3", "b8c6"], [move.uci() for move in game.mainline_moves()])
        # Nenhuma linha de cabecalho se perde no caminho.
        for tag in ("Event", "Site", "Date", "Round", "White", "Black", "Result", "SetUp", "FEN"):
            self.assertIn(tag, game.headers)


class CopiedCommentsTests(unittest.TestCase):
    """`}` fecha o comentario; o que vem depois dele e perda silenciosa."""

    def setUp(self):
        self.ast = parse_text("1. e4 e5 2. Nf3 Nc6\n")
        self.entries = build_move_entries(self.ast)
        self.ast.moves[0].comments_after = ["ataque } duplo"]

    def test_text_after_the_brace_is_not_lost(self):
        copied = copy_text("game_from_here", self.ast, self.entries[0], chess.STARTING_FEN, {})
        game = chess.pgn.read_game(io.StringIO(copied))

        assert game is not None
        self.assertEqual([], game.errors)
        self.assertEqual(["e2e4", "e7e5", "g1f3", "b8c6"], [move.uci() for move in game.mainline_moves()])
        # A chave vira parentese, como o parser e o importador de livro ja fazem.
        self.assertEqual("ataque ) duplo", game.variations[0].comment)

    def test_a_fragment_pasted_into_another_game_does_not_break_it(self):
        """O trecho copiado quase sempre vai para dentro de outra partida."""
        fragment = copy_text("from_here", self.ast, self.entries[0], chess.STARTING_FEN, {})
        destino = f'[Event "Destino"]\n[Result "*"]\n\n{fragment} *\n'

        game = chess.pgn.read_game(io.StringIO(destino))

        assert game is not None
        self.assertEqual([], game.errors)
        self.assertEqual(["e2e4", "e7e5", "g1f3", "b8c6"], [move.uci() for move in game.mainline_moves()])
        self.assertIn("duplo", game.variations[0].comment)


if __name__ == "__main__":
    unittest.main()
