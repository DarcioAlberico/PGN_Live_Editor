"""Busca estruturada no texto bruto e nas partidas reconhecidas."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import chess


@dataclass(frozen=True)
class SearchHit:
    kind: str
    query: str
    game_index: int
    start: int
    end: int
    label: str


def search_text(raw_text: str, query: str) -> list[SearchHit]:
    needle = query.strip()
    if not needle:
        return []
    hits: list[SearchHit] = []
    lower_text = raw_text.casefold()
    lower_needle = needle.casefold()
    offset = 0
    while True:
        start = lower_text.find(lower_needle, offset)
        if start < 0:
            break
        hits.append(SearchHit("texto", needle, -1, start, start + len(needle), f'Texto: "{needle}"'))
        offset = start + max(1, len(needle))
    return hits


def _mainline_moves(analysis: Any) -> list[Any]:
    return list(getattr(getattr(analysis, "ast", None), "moves", ()) or ())


def search_san_sequence(analyses: list[Any], query: str) -> list[SearchHit]:
    # `split()` sem argumento ja descarta espacos e pedacos vazios.
    normalized = query.split()
    if not normalized:
        return []
    hits: list[SearchHit] = []
    wanted = [value.casefold() for value in normalized]
    for game_index, analysis in enumerate(analyses):
        moves = _mainline_moves(analysis)
        sans = [getattr(move, "display_san", getattr(move, "san", "")) for move in moves]
        for index in range(len(sans) - len(normalized) + 1):
            if [value.casefold() for value in sans[index : index + len(normalized)]] != wanted:
                continue
            first = moves[index]
            last = moves[index + len(normalized) - 1]
            hits.append(
                SearchHit(
                    "san",
                    query,
                    game_index,
                    getattr(first, "start_index", 0),
                    getattr(last, "end_index", getattr(last, "start_index", 0)),
                    f"Partida {game_index + 1}: {' '.join(sans[index : index + len(normalized)])}",
                )
            )
    return hits


def search_fen(analyses: list[Any], query: str) -> list[SearchHit]:
    needle = query.strip().casefold()
    if not needle:
        return []
    return [
        hit for game_index, analysis in enumerate(analyses) for hit in _fen_hits(game_index, analysis, query, needle)
    ]


def _fen_hits(game_index: int, analysis: Any, query: str, needle: str) -> list[SearchHit]:
    try:
        board = chess.Board(getattr(analysis, "start_fen", chess.STARTING_FEN))
    except ValueError:
        return []
    hits: list[SearchHit] = []
    moves = _mainline_moves(analysis)
    for move in moves:
        if _same_position(board, needle):
            start = getattr(move, "start_index", 0)
            hits.append(
                SearchHit(
                    "fen",
                    query,
                    game_index,
                    start,
                    getattr(move, "end_index", start),
                    f"Partida {game_index + 1}: posição antes de {getattr(move, 'display_san', move.san)}",
                )
            )
        if not _played(board, move):
            break
    # Depois de uma linha interrompida o tabuleiro fica onde ela parou -- e e
    # essa a posicao comparada como "final".
    if moves and _same_position(board, needle):
        last = moves[-1]
        hits.append(
            SearchHit(
                "fen", query, game_index, last.start_index, last.end_index, f"Partida {game_index + 1}: posição final"
            )
        )
    return hits


def _same_position(board: chess.Board, needle: str) -> bool:
    """A busca aceita a FEN inteira ou so a parte das pecas."""
    return needle in (board.fen().casefold(), board.board_fen().casefold())


def _played(board: chess.Board, move: Any) -> bool:
    """Joga o lance no tabuleiro; falso quando a linha deixa de ser jogavel."""
    if not getattr(move, "is_valid", False):
        return False
    try:
        board.push_san(getattr(move, "display_san", move.san))
    except ValueError:
        return False
    return True
