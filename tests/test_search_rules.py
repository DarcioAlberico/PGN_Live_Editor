"""Regras da busca (R-802): caixa do SAN, offsets no original, posicao unica."""

from types import SimpleNamespace

import _isolation  # noqa: F401
import chess

from pgn_live_editor.core.search import search_fen, search_san_sequence, search_text

AFTER_E4 = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1"
AFTER_E4_E5_PIECES = "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR"


def _move(san, start, *, valid=True):
    return SimpleNamespace(san=san, display_san=san, start_index=start, end_index=start + len(san), is_valid=valid)


def _game(*moves, start_fen=chess.STARTING_FEN):
    return SimpleNamespace(start_fen=start_fen, ast=SimpleNamespace(moves=list(moves)))


def test_pawn_capture_query_does_not_find_the_bishop_move():
    # Em SAN a caixa diz a peca: `bxb5` e peao, `Bxb5` e bispo.
    games = [_game(_move("Bxb5", 0))]
    assert search_san_sequence(games, "bxb5") == []
    assert [hit.label for hit in search_san_sequence(games, "Bxb5")] == ["Partida 1: Bxb5"]


def test_sequence_with_wrong_case_in_any_move_does_not_match():
    games = [_game(_move("e4", 0), _move("Nf3", 3))]
    assert search_san_sequence(games, "e4 nf3") == []
    assert search_san_sequence(games, "E4 Nf3") == []


def test_text_hit_span_cuts_the_query_out_of_the_original_text():
    # `casefold()` muda o tamanho do texto (`ss` por `ß`, ponto depois do
    # `İ`): offset medido nele cai no lugar errado no texto original.
    for raw, query in (("Die Straße ist breit", "ist"), ("İstanbul tem ponte", "stanbul")):
        hits = search_text(raw, query)
        assert [raw[hit.start : hit.end] for hit in hits] == [query]


def test_interrupted_walk_does_not_repeat_the_position_as_final():
    broken = _game(_move("e4", 0), _move("Zz9", 3, valid=False))
    assert [hit.label for hit in search_fen([broken], AFTER_E4)] == ["Partida 1: posição antes de Zz9"]
    # A linha inteira continua tendo posicao final: a de depois do ultimo lance.
    whole = _game(_move("e4", 0), _move("e5", 3))
    assert [hit.label for hit in search_fen([whole], AFTER_E4_E5_PIECES)] == ["Partida 1: posição final"]
