"""Busca estruturada no texto bruto e nas partidas reconhecidas."""

from __future__ import annotations

import re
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
    # Os offsets tem de sair do texto original: `casefold()` muda o tamanho
    # (`ß` virava `ss`, `İ` ganhava um ponto) e desloca o destaque.
    return [
        SearchHit("texto", needle, -1, match.start(), match.end(), f'Texto: "{needle}"')
        for match in re.finditer(re.escape(needle), raw_text, re.IGNORECASE)
    ]


def _mainline_moves(analysis: Any) -> list[Any]:
    return list(getattr(getattr(analysis, "ast", None), "moves", ()) or ())


def search_san_sequence(analyses: list[Any], query: str) -> list[SearchHit]:
    # `split()` sem argumento ja descarta espacos e pedacos vazios.
    wanted = query.split()
    if not wanted:
        return []
    hits: list[SearchHit] = []
    for game_index, analysis in enumerate(analyses):
        moves = _mainline_moves(analysis)
        sans = [getattr(move, "display_san", getattr(move, "san", "")) for move in moves]
        for index in range(len(sans) - len(wanted) + 1):
            # Em SAN a caixa diz a peca: `bxb5` e peao e `Bxb5` e bispo.
            if sans[index : index + len(wanted)] != wanted:
                continue
            first = moves[index]
            last = moves[index + len(wanted) - 1]
            hits.append(
                SearchHit(
                    "san",
                    query,
                    game_index,
                    getattr(first, "start_index", 0),
                    getattr(last, "end_index", getattr(last, "start_index", 0)),
                    f"Partida {game_index + 1}: {' '.join(sans[index : index + len(wanted)])}",
                )
            )
    return hits


def search_fen(analyses: list[Any], query: str) -> list[SearchHit]:
    needle = query.strip()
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
            # A linha parou aqui: as posicoes seguintes nao existem, e a atual
            # ja saiu acima como "antes de" este lance.
            return hits
    # So a linha inteira tem posicao final: a de depois do ultimo lance. Sem
    # nenhum lance a posicao inicial e a unica da partida, e sai aqui: com
    # lances ela ja saiu como "antes de" o primeiro, e sem eles nao ha "antes de".
    if _same_position(board, needle):
        if moves:
            start, end = moves[-1].start_index, moves[-1].end_index
        else:
            start = end = _body_offset(analysis)
        hits.append(SearchHit("fen", query, game_index, start, end, f"Partida {game_index + 1}: posição final"))
    return hits


def _body_offset(analysis: Any) -> int:
    """Inicio do corpo da partida, ancora de quem nao tem span de lance."""
    # Os offsets dos lances sao do documento inteiro: este leva o cursor a esta
    # partida, e nao ao inicio do documento, que seria outra.
    return int(getattr(getattr(analysis, "segment", None), "raw_offset", 0))


def _same_position(board: chess.Board, needle: str) -> bool:
    """A busca aceita a FEN inteira ou so a parte das pecas, e respeita a caixa."""
    # Em FEN a caixa e a cor: `n` e cavalo preto e `N` branco, e em `KQkq` o
    # roque maiusculo e das brancas. O lado a mover e o en passant que `fen()`
    # escreve sao minusculos, como na norma, logo a FEN padrao casa inteira.
    return needle in (board.fen(), board.board_fen())


def _played(board: chess.Board, move: Any) -> bool:
    """Joga o lance no tabuleiro; falso quando a linha deixa de ser jogavel."""
    if not getattr(move, "is_valid", False):
        return False
    try:
        board.push_san(getattr(move, "display_san", move.san))
    except ValueError:
        return False
    return True
