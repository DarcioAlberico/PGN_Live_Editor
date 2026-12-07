"""Exportacao de partida cujo PGN o leitor do python-chess nao consegue reler.

Os dois livros de finais de pecas menores de Balogh derrubavam a exportacao
com `IndexError: pop from empty list`, vindo de `chess.pgn.read_game` dentro da
conferencia de ida e volta. O gatilho minimo e uma partida cujo primeiro lance
tem tres variantes irmas que abrem com um SAN que o leitor nao consegue jogar ali:
na primeira, o leitor do python-chess 1.11 desalinha a pilha de tabuleiros da
pilha de variantes; na terceira, desempilha uma pilha vazia. Sem chegar a
quebrar, o mesmo desalinho apaga lances: em `1. d4 ( 1. a5 ) 1... d5` some o `d5`.

Eram dois defeitos, testados em separado:

- a conferencia deixava a excecao do leitor derrubar a exportacao inteira, em
  vez de reprovar a partida e dizer por que;
- o escritor de PGN (`core/move_tree.render_game_movetext`) escrevia SAN que
  nao vale onde esta: lance nao reconhecido saia como lance, e variante guardada
  depois do ultimo lance da linha saia como alternativa a ele, uma meia-jogada
  antes de onde parte. A propriedade no fim prova a regra para qualquer texto.
"""

import io
from collections import Counter

import _isolation  # noqa: F401
import chess
import chess.pgn
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from pgn_live_editor.core.parser import iter_moves
from pgn_live_editor.services.export_service import ExportGame, build_book_pgn, build_pgn, validate_roundtrip
from pgn_live_editor.services.parse_worker import ParseConfig, ParsePipeline, build_games_for_export

#: `a5` nao e lance das brancas na posicao inicial: as tres variantes ficam nao reconhecidas.
UNRECOGNIZED_SIBLINGS = "1.d4 (1.a5) (1.a5) (1.a5)"
#: O PGN que o escritor gerava para o texto acima, antes da correcao.
UNRECOGNIZED_SIBLINGS_PGN = '[Event "?"]\n\n1. d4 ( 1. a5 ) ( 1. a5 ) ( 1. a5 ) *\n'
#: Tudo legal: tres respostas das pretas a `1.e4`, guardadas como variantes que partem depois dele.
REPLIES_AFTER_LAST_MOVE = "1.e4 (1...c5) (1...e5) (1...d5)"


def analyze(text: str):
    analysis = ParsePipeline(ParseConfig.build(locale="en")).analyze_all(text)[0]
    return analysis.ast, analysis.start_fen


def book(*games: tuple) -> list[ExportGame]:
    """As partidas numeradas na ordem, como um documento as entregaria."""
    return [ExportGame(number, ast, start_fen) for number, (ast, start_fen) in enumerate(games)]


def test_reader_crash_fails_the_roundtrip_with_the_reason():
    # Pre-condicao: o leitor quebra neste PGN. Se uma versao nova do python-chess
    # parar de quebrar, este teste precisa de outro gatilho.
    with pytest.raises(IndexError):
        chess.pgn.read_game(io.StringIO(UNRECOGNIZED_SIBLINGS_PGN))
    ast, start_fen = analyze(UNRECOGNIZED_SIBLINGS)

    report = validate_roundtrip(ast, UNRECOGNIZED_SIBLINGS_PGN, start_fen)

    assert not report.ok
    assert "IndexError" in report.problems[0]
    # O motivo de fundo segue junto: o leitor quebrou, mas os lances nao reconhecidos sao a pista.
    assert report.problems[1].startswith("3 lance(s) não reconhecido(s)")


def test_book_export_names_the_game_that_failed():
    clean = analyze("1.e4 e5 2.Nf3 Nc6")

    pgn_text, report = build_book_pgn(book(clean, analyze(UNRECOGNIZED_SIBLINGS), clean))

    assert [index for index, _game_report in report.failed_games] == [1]
    assert "partida 2" in report.summary()
    assert pgn_text.count("[Event ") == 3


def test_unrecognized_moves_are_written_as_comments():
    ast, start_fen = analyze(UNRECOGNIZED_SIBLINGS)

    pgn_text, report = build_pgn(ast, start_fen)

    assert pgn_text.endswith("\n1. d4 ( {1. a5} ) ( {1. a5} ) ( {1. a5} ) *")
    assert report.reader_errors == []
    assert report.actual_nodes == report.expected_nodes == 1
    # A partida segue reprovada, mas so pelo que o livro tem de errado.
    assert report.problems == ["3 lance(s) não reconhecido(s) ficaram de fora: a5, a5, a5"]


def test_the_move_after_an_unrecognized_variation_is_kept():
    # Antes o leitor lia `1. d4 ( 1. a5 ) 1... d5` sem excecao e sem o `d5`.
    ast, start_fen = analyze("1.d4 (1.a5) 1...d5")

    pgn_text, report = build_pgn(ast, start_fen)

    assert pgn_text.endswith("\n1. d4 ( {1. a5} ) 1... d5 *")
    assert report.reader_errors == []
    assert report.actual_mainline == report.expected_mainline == ["d2d4", "d7d5"]


def test_replies_stored_after_the_last_move_continue_the_line():
    ast, start_fen = analyze(REPLIES_AFTER_LAST_MOVE)

    pgn_text, report = build_pgn(ast, start_fen)

    assert pgn_text.endswith("\n1. e4 1... c5 ( 1... e5 ) ( 1... d5 ) *")
    assert report.ok, report.summary()


# ---------------------------------------------------------------------------
# Propriedade: qualquer texto analisado vira PGN que o python-chess rele inteiro
# ---------------------------------------------------------------------------

#: Lances que ora valem, ora nao, conforme a posicao; `Qxh8` e `Kd5` quase nunca.
SANS = "e4 e5 d4 d5 Nf3 Nc6 c5 Nf6 Bb5 a6 Bc4 Nc3 O-O exd5 a5 Qxh8 Kd5".split()
NUMBERS = ["", "", "", "1.", "1...", "2.", "2...", "3.", "3..."]
MARKS = ["", "", "", "!", "?!", "$1", "+-"]
PROSE = ["{a note}", "a quiet idea"]

played = st.tuples(st.sampled_from(NUMBERS), st.sampled_from(SANS), st.sampled_from(MARKS)).map(
    lambda parts: " ".join(part for part in parts if part)
)
item = played | st.sampled_from(PROSE)
book_text = st.recursive(
    st.lists(item, min_size=1, max_size=6).map(" ".join),
    lambda inner: st.lists(item | inner.map(lambda text: f"( {text} )"), min_size=1, max_size=8).map(" ".join),
    max_leaves=40,
)


def analysed_moves(ast) -> Counter:
    """(posicao antes, lance) de cada lance reconhecido, como o parser o validou."""
    pairs: Counter = Counter()
    for move in iter_moves(ast.moves):
        if move.is_valid:
            played_move = chess.Board(move.parent_fen).parse_san(move.display_san)
            pairs[(move.parent_fen, played_move.uci())] += 1
    return pairs


def read_back_moves(game: chess.pgn.Game) -> Counter:
    """(posicao antes, lance) de cada no que o python-chess releu."""
    pairs: Counter = Counter()
    stack = [(child, game.board()) for child in game.variations]
    while stack:
        node, board = stack.pop()
        pairs[(board.fen(), node.move.uci())] += 1
        board.push(node.move)
        stack.extend((child, board.copy(stack=False)) for child in node.variations)
    return pairs


@settings(max_examples=300, deadline=None, derandomize=True)
@given(text=book_text)
def test_every_recognized_move_is_read_back_where_it_was_played(text):
    for exported in build_games_for_export(ParsePipeline(ParseConfig.build(locale="en")).analyze_all(text)):
        ast = exported.ast
        pgn_text, report = build_pgn(ast, exported.start_fen)

        game = chess.pgn.read_game(io.StringIO(pgn_text))

        assert game is not None
        assert game.errors == []
        # Nenhum lance reconhecido some, e cada um volta na posicao em que o parser o validou.
        assert read_back_moves(game) == analysed_moves(ast)
        assert report.actual_mainline == report.expected_mainline
