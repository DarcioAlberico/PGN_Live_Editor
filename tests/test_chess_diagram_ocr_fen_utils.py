"""Legalidade da posicao lida e numeracao das casas (R-701, portado do ChessVisionOFF).

A pergunta que `check_position` responde e a que o gate de exportacao e a fila de revisao
fazem: a leitura esta errada (fatal), ou so o lado a jogar assumido esta (xeque invertido)?
Roda sem o extra `diagram-ocr`: `fen_utils` so precisa do python-chess.
"""

from __future__ import annotations

import _isolation  # noqa: F401
import chess
import pytest
from chess_diagram_fixture import class_indices, turned

from pgn_live_editor.chess_diagram_ocr.config import PIECE_TO_IDX
from pgn_live_editor.chess_diagram_ocr.fen_utils import (
    army_excess,
    check_position,
    fen_from_class_indices,
    pawn_direction_score,
    square_name,
)

INITIAL = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR"
KINGS_ONLY = "4k3/8/8/8/8/8/8/4K3"


@pytest.mark.parametrize(
    ("placement", "problem"),
    [
        ("4k3/8/8/8/8/8/8/8", "falta o rei branco"),
        ("8/8/8/8/8/8/8/4K3", "falta o rei preto"),
        ("4k3/8/8/8/8/8/8/3KK3", "mais de um rei da mesma cor"),
        ("4k3/8/8/8/8/8/8/PPPPPKPP", "peão na primeira ou na oitava fila"),
        ("4k3/8/8/8/8/PPPPPPPP/PPPPPPPP/4K3", "peões brancos demais"),
        ("8/8/8/8/8/8/8/8", "tabuleiro vazio"),
    ],
)
def test_a_misread_position_is_fatal_whoever_moves(placement, problem):
    result = check_position(placement)

    assert (result.is_legal, result.is_fatal, result.legal_turn) == (False, True, None)
    assert problem in result.problems
    assert not result.needs_side_to_move_flip


def test_a_fen_that_does_not_parse_is_fatal_and_says_so():
    result = check_position("isto nao e uma fen")

    assert (result.is_legal, result.is_fatal) == (False, True)
    assert result.problems == ("FEN não pôde ser interpretada",)


def test_the_side_not_to_move_in_check_means_only_the_assumed_side_is_wrong():
    # Pretas em xeque pela torre de a8: com "w" e ilegal, com "b" e legal.
    result = check_position("R3k3/8/8/8/8/8/8/4K3")

    assert (result.is_legal, result.is_fatal, result.legal_turn) == (False, False, chess.BLACK)
    assert result.needs_side_to_move_flip
    assert "o lado que não joga está em xeque" in result.problems


def test_a_real_label_with_inverted_check_is_a_flip_not_a_misreading():
    result = check_position("r1bqr3/ppp2k1p/2np2p1/8/3pP3/1Q6/PPP2PPP/RNB1K2R")

    assert not result.is_fatal
    assert result.needs_side_to_move_flip


def test_the_declared_side_to_move_is_respected():
    result = check_position("R3k3/8/8/8/8/8/8/4K3 b - - 0 1")

    assert (result.is_legal, result.legal_turn) == (True, chess.BLACK)
    assert result.fen == "R3k3/8/8/8/8/8/8/4K3 b - - 0 1"


@pytest.mark.parametrize("placement", [INITIAL, KINGS_ONLY, "8/8/8/3k4/8/3K4/8/8", "r3k2r/8/8/8/8/8/8/R3K2R"])
def test_legal_positions_pass_without_problems(placement):
    result = check_position(placement)

    assert (result.is_legal, result.is_fatal, result.problems) == (True, False, ())
    assert result.fen == f"{placement} w - - 0 1"


def test_square_names_follow_the_model_reading_order():
    assert [square_name(index) for index in (0, 7, 56, 63)] == ["a8", "h8", "a1", "h1"]
    assert square_name(class_indices(KINGS_ONLY).index(PIECE_TO_IDX["K"])) == "e1"


@pytest.mark.parametrize("index", [-1, 64])
def test_a_square_outside_the_board_is_refused(index):
    with pytest.raises(ValueError):
        square_name(index)


@pytest.mark.parametrize("placement", [INITIAL, KINGS_ONLY, "8/8/3rk3/P7/8/1K6/8/R7"])
def test_class_indices_become_the_placement_field(placement):
    assert fen_from_class_indices(class_indices(placement)) == placement


def test_a_board_without_64_squares_is_refused():
    with pytest.raises(ValueError):
        fen_from_class_indices([0] * 63)


def test_pawns_say_the_initial_position_stands_upright():
    # Peoes brancos na fila 2 e pretos na 7: cinco filas a favor de "de pe".
    assert pawn_direction_score(class_indices(INITIAL)) == pytest.approx(5.0)
    assert pawn_direction_score(class_indices(turned(INITIAL))) == pytest.approx(-5.0)


@pytest.mark.parametrize("placement", ["4k3/8/8/8/8/8/PPPPPPPP/4K3", "4k3/pppppppp/8/8/8/8/8/4K3", KINGS_ONLY])
def test_pawns_say_nothing_when_one_colour_has_none(placement):
    assert pawn_direction_score(class_indices(placement)) is None


def test_the_pawn_score_needs_64_squares():
    with pytest.raises(ValueError):
        pawn_direction_score([0] * 63)


@pytest.mark.parametrize(
    ("placement", "excess"),
    [
        pytest.param(INITIAL, 0, id="exercito-inicial"),
        pytest.param(KINGS_ONLY, 0, id="so-os-reis"),
        pytest.param("4k3/8/8/8/8/8/8/3QK3", 0, id="uma-dama"),
        pytest.param("4k3/8/8/8/8/8/8/2QQK3", 1, id="duas-damas-um-homem-a-mais"),
        pytest.param("4k3/8/8/8/8/8/8/1QQQK3", 2, id="tres-damas-dois-homens-a-mais"),
        pytest.param("4k3/8/8/8/8/8/8/2BBK3", 0, id="os-dois-bispos-de-casas-diferentes"),
        # c1 e e1 sao as duas de casa escura: o segundo bispo escuro e um homem a mais.
        pytest.param("4k3/8/8/8/8/8/8/2B1B1K1", 1, id="dois-bispos-da-mesma-cor-de-casa"),
        pytest.param("4k3/8/8/8/8/8/8/1RR1KR2", 1, id="tres-torres"),
        pytest.param("4k3/8/8/8/8/PPPPPPPP/PPPPPPPP/4K3", 8, id="dezesseis-peoes"),
        # Peao na primeira fila: promocao nenhuma o explica.
        pytest.param("4k3/8/8/8/8/8/8/PP2K3", 2, id="peoes-na-primeira-fila"),
        # A figura de casas marcadas do *100 Finais*: cada estrela saiu como bispo preto.
        pytest.param("R7/6k1/P3b3/5bbb/5bbb/4bKb1/5b2/r7", 8, id="tabuleiro-de-estrelas"),
        pytest.param("lixo", 0, id="colocacao-que-nao-se-le"),
    ],
)
def test_men_beyond_the_opening_army_are_counted(placement, excess):
    assert army_excess(placement) == excess


def test_the_count_is_of_the_side_that_has_more():
    assert army_excess("1qqqk3/8/8/8/8/8/8/2QQK3") == 2
