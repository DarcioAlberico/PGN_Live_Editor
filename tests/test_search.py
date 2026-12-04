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


def test_blank_queries_find_nothing():
    games = [_game(_move("e4", 0))]
    assert search_text("1. e4 e5", "   ") == []
    assert search_san_sequence(games, " \t ") == []
    assert search_fen(games, "  ") == []


def test_san_sequence_ignores_extra_spaces():
    games = [_game(_move("e4", 3), _move("e5", 6), _move("Nf3", 10))]
    hits = search_san_sequence(games, "  e5   Nf3 ")
    assert [(hit.start, hit.end, hit.label) for hit in hits] == [(6, 13, "Partida 1: e5 Nf3")]


def test_fen_hit_points_to_the_move_played_from_the_position():
    games = [_game(_move("e4", 3), _move("e5", 6), _move("Nf3", 10))]
    hits = search_fen(games, AFTER_E4)
    assert [(hit.game_index, hit.start, hit.end, hit.label) for hit in hits] == [
        (0, 6, 8, "Partida 1: posição antes de e5")
    ]


def test_piece_placement_alone_finds_the_final_position():
    games = [_game(_move("e4", 3), _move("e5", 6))]
    hits = search_fen(games, AFTER_E4_E5_PIECES)
    assert [(hit.start, hit.end, hit.label) for hit in hits] == [(6, 8, "Partida 1: posição final")]


def test_game_with_unreadable_start_position_is_skipped():
    games = [_game(_move("e4", 0), start_fen="isto nao e fen"), _game(_move("e4", 0), _move("e5", 3))]
    assert [hit.game_index for hit in search_fen(games, AFTER_E4)] == [1]


def test_walk_stops_at_an_invalid_or_illegal_move():
    # Depois de um lance invalido (ou ilegal apesar de marcado valido) as
    # posicoes seguintes nao existem: a busca para onde a linha parou, e a
    # posicao em que parou sai uma vez so.
    unreadable = _game(_move("e4", 0), _move("Zz9", 3, valid=False), _move("Nf3", 7))
    illegal = _game(_move("e4", 0), _move("Ke3", 3), _move("Nf3", 7))
    for game in (unreadable, illegal):
        labels = [hit.label for hit in search_fen([game], AFTER_E4)]
        assert labels == ["Partida 1: posição antes de " + game.ast.moves[1].san]
