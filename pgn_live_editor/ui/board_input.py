"""Lance pelo tabuleiro: clicar a peca da vez, depois o destino (ou soltar nele).

A regra e a mesma no tabuleiro principal (`ChessPanel`) e no construtor de
variantes (`VariantBuilderPanel`): so o botao esquerdo joga, a casa selecionada
clicada de novo desiste, outra peca da vez troca a selecao. `press` e `release`
dizem o que o gesto pede; o que fazer com a resposta (texto de status,
promocao, para onde vai o lance) fica com cada painel.
"""

from __future__ import annotations

from dataclasses import dataclass

import chess
from PyQt6.QtCore import Qt


@dataclass(frozen=True)
class Select:
    """A peca da vez nesta casa passa a ser a selecionada."""

    square: chess.Square


@dataclass(frozen=True)
class Deselect:
    """Clique de novo na casa selecionada: desiste da selecao."""


@dataclass(frozen=True)
class Play:
    """Os lances legais da selecao ate o destino; mais de um so na promocao."""

    moves: tuple[chess.Move, ...]


@dataclass(frozen=True)
class Illegal:
    """Destino que a peca selecionada nao alcanca."""


BoardAction = Select | Deselect | Play | Illegal | None


def movable_piece(board: chess.Board, square: chess.Square) -> chess.Piece | None:
    """A peca em `square`, se for de quem tem a vez."""
    piece = board.piece_at(square)
    return piece if piece is not None and piece.color == board.turn else None


def legal_targets(board: chess.Board, square: chess.Square) -> list[chess.Square]:
    return [move.to_square for move in board.legal_moves if move.from_square == square]


def _moves_between(board: chess.Board, origin: chess.Square, target: chess.Square) -> tuple[chess.Move, ...]:
    return tuple(move for move in board.legal_moves if move.from_square == origin and move.to_square == target)


def press(board: chess.Board, selected: chess.Square | None, square: chess.Square, button: int) -> BoardAction:
    """O que pede um clique em `square`, com `selected` ja escolhida ou nao."""
    if Qt.MouseButton(button) != Qt.MouseButton.LeftButton:
        return None
    own_piece = movable_piece(board, square) is not None
    if selected is None:
        return Select(square) if own_piece else None
    if square == selected:
        return Deselect()
    moves = _moves_between(board, selected, square)
    if moves:
        return Play(moves)
    return Select(square) if own_piece else Illegal()


def release(board: chess.Board, selected: chess.Square | None, square: chess.Square, button: int) -> Play | None:
    """Soltar o botao num destino que nao e a casa selecionada joga o lance, se houver."""
    if Qt.MouseButton(button) != Qt.MouseButton.LeftButton or selected is None or square == selected:
        return None
    moves = _moves_between(board, selected, square)
    return Play(moves) if moves else None
