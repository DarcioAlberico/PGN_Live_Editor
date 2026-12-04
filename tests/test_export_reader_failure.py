"""Exportacao de partida cujo PGN o leitor do python-chess nao consegue reler.

Os dois livros de finais de pecas menores de Balogh derrubavam a exportacao
com `IndexError: pop from empty list`, vindo de `chess.pgn.read_game` dentro da
conferencia de ida e volta. O gatilho minimo e uma partida cujo primeiro lance
tem tres variantes irmas que abrem com um SAN que o leitor nao consegue jogar ali:
na primeira, o leitor do python-chess 1.11 desalinha a pilha de tabuleiros da
pilha de variantes; na terceira, desempilha uma pilha vazia.

Sao dois defeitos, testados em separado:

- a conferencia deixava a excecao do leitor derrubar a exportacao inteira, em
  vez de reprovar a partida e dizer por que;
- o escritor de PGN (`core/move_tree.render_game_movetext`) escreve esses SANs:
  lance nao reconhecido sai como lance, e variante guardada depois do ultimo
  lance da linha sai como alternativa a ele, uma meia-jogada antes de onde parte.
"""

import io

import _isolation  # noqa: F401
import chess.pgn
import pytest

from pgn_live_editor.services.export_service import build_book_pgn, build_pgn, validate_roundtrip
from pgn_live_editor.services.parse_worker import ParseConfig, ParsePipeline

#: `a5` nao e lance das brancas na posicao inicial: as tres variantes ficam nao reconhecidas.
UNRECOGNIZED_SIBLINGS = "1.d4 (1.a5) (1.a5) (1.a5)"
#: O PGN que o escritor gera hoje para o texto acima.
UNRECOGNIZED_SIBLINGS_PGN = '[Event "?"]\n\n1. d4 ( 1. a5 ) ( 1. a5 ) ( 1. a5 ) *\n'
#: Tudo legal: tres respostas das pretas a `1.e4`, guardadas como variantes que partem depois dele.
REPLIES_AFTER_LAST_MOVE = "1.e4 (1...c5) (1...e5) (1...d5)"


def analyze(text: str):
    analysis = ParsePipeline(ParseConfig.build(locale="en")).analyze_all(text)[0]
    return analysis.ast, analysis.start_fen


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

    pgn_text, report = build_book_pgn([clean, analyze(UNRECOGNIZED_SIBLINGS), clean])

    assert [index for index, _game_report in report.failed_games] == [1]
    assert "partida 2" in report.summary()
    assert pgn_text.count("[Event ") == 3


@pytest.mark.xfail(
    strict=True,
    reason=(
        "core/move_tree.render_game_movetext escreve lance nao reconhecido (is_valid False) como SAN; "
        "deve sair como comentario, e as variantes guardadas nele esperam o proximo lance valido"
    ),
)
def test_unrecognized_moves_do_not_reach_the_reader_as_san():
    ast, start_fen = analyze(UNRECOGNIZED_SIBLINGS)

    _pgn_text, report = build_pgn(ast, start_fen)

    assert report.reader_errors == []
    assert report.actual_nodes == report.expected_nodes == 1


@pytest.mark.xfail(
    strict=True,
    reason=(
        "core/move_tree.render_game_movetext escreve a variante com anchor_after guardada no ultimo lance "
        "da linha como alternativa a ele; a primeira tem de continuar a linha e as outras virar alternativas "
        "dela, com export_service._mainline_uci seguindo a mesma regra"
    ),
)
def test_replies_stored_after_the_last_move_round_trip():
    ast, start_fen = analyze(REPLIES_AFTER_LAST_MOVE)

    _pgn_text, report = build_pgn(ast, start_fen)

    assert report.ok, report.summary()
