"""Lado a jogar e roque a partir da posicao e do texto (R-701, portado do ChessVisionOFF).

A cascata e texto -> lance da legenda -> legalidade -> impossivel -> padrao brancas, sempre com a fonte
registrada. O lance da legenda tem testes proprios em `test_side_to_move_caption.py`.
Roda sem o extra `diagram-ocr`: `semantics` so precisa do python-chess.
"""

from __future__ import annotations

from types import SimpleNamespace

import _isolation  # noqa: F401
import chess
import pytest

from pgn_live_editor.chess_diagram_ocr.semantics import (
    board_placement,
    compose_fen,
    infer_castling_rights,
    infer_side_to_move,
)

# Pretas em xeque pela torre de e1: com "w" a posicao e ilegal, com "b" e legal.
BLACK_IN_CHECK = "4k3/8/8/8/8/8/8/4R1K1"
# Ninguem em xeque: as duas vezes sao legais e a posicao nao tem o que dizer.
QUIET = "4k3/8/8/8/8/8/8/4K3"
# Rei e torres nas casas iniciais dos dois lados.
CASTLING_READY = "r3k2r/8/8/8/8/8/8/R3K2R"
# Impossivel dos dois jeitos: os dois reis em xeque ao mesmo tempo.
BOTH_IN_CHECK = "4k3/4R3/8/8/8/8/4r3/4K3"


def _declared(color: chess.Color, evidence: str = "", origin: str = "text"):
    """O que `pdf_text` entrega quando a legenda declara o lado."""
    return SimpleNamespace(
        side_to_move=color, side_to_move_evidence=evidence, side_to_move_origin=origin, caption_move=None
    )


def test_the_caption_decides_when_it_declares():
    side = infer_side_to_move(QUIET, _declared(chess.BLACK, "pretas jogam"))

    assert (side.color, side.source, side.conflicting, side.is_assumed) == (chess.BLACK, "text", False, False)
    assert "pretas jogam" in side.reason


def test_a_page_header_declaration_is_recorded_as_such():
    side = infer_side_to_move(QUIET, _declared(chess.WHITE, "las blancas juegan", origin="text-page-scope"))

    assert (side.color, side.source) == (chess.WHITE, "text-page-scope")


def test_an_exercise_prompt_symbol_is_recorded_as_such():
    """R-506: `■ 1...?` na legenda declara a vez, e a fonte diz que foi o simbolo e nao uma frase."""
    side = infer_side_to_move(QUIET, _declared(chess.BLACK, "■ 1...?", origin="symbol"))

    assert (side.color, side.source, side.is_assumed) == (chess.BLACK, "symbol", False)
    assert "■ 1...?" in side.reason


def test_a_question_that_names_the_side_is_recorded_as_its_own_source():
    """Fase 45: a pergunta impressa decide a vez, e o registro diz que foi ela.

    `question` saía gravada como `text`, e a fila e a tag `[DiagramOCRSide]` diziam
    "declarado no texto do PDF" de um livro que nunca declarou nada -- ele perguntou.
    """
    side = infer_side_to_move(QUIET, _declared(chess.BLACK, "how should black best continue?", origin="question"))

    assert (side.color, side.source, side.is_assumed) == (chess.BLACK, "question", False)
    assert side.source_label == "da pergunta do livro"
    assert "how should black best continue?" in side.reason


def test_legality_decides_when_the_text_is_silent():
    side = infer_side_to_move(BLACK_IN_CHECK)

    assert (side.color, side.source, side.label) == (chess.BLACK, "legality", "pretas")


def test_white_is_assumed_and_marked_as_assumed_when_nothing_answers():
    side = infer_side_to_move(QUIET)

    assert (side.color, side.source, side.is_assumed, side.label) == (chess.WHITE, "default", True, "brancas")
    assert "assumido" in side.source_label


def test_legality_beats_a_caption_that_would_make_the_position_illegal_and_flags_it():
    side = infer_side_to_move(BLACK_IN_CHECK, _declared(chess.WHITE, "white to move"))

    assert (side.color, side.source, side.conflicting) == (chess.BLACK, "legality", True)


def test_a_caption_that_agrees_with_legality_is_not_a_conflict():
    side = infer_side_to_move(BLACK_IN_CHECK, _declared(chess.BLACK))

    assert (side.source, side.conflicting) == ("text", False)


def test_both_kings_in_check_is_an_impossible_reading_and_not_a_guess():
    """O-08: nenhuma vez e legal -- o problema e a leitura, e a fonte diz isso."""
    side = infer_side_to_move(BOTH_IN_CHECK)

    assert (side.source, side.is_assumed) == ("impossible", False)
    assert "impossível" in side.source_label


def test_a_missing_king_says_nothing_about_the_turn_and_stays_the_default():
    # Sem rei preto nenhuma vez e legal, mas por uma regra que nao depende de quem joga.
    assert infer_side_to_move("8/8/8/8/8/8/8/4K3").source == "default"


def test_full_fen_and_placement_give_the_same_answer():
    assert infer_side_to_move(f"{BLACK_IN_CHECK} w - - 0 1") == infer_side_to_move(BLACK_IN_CHECK)


@pytest.mark.parametrize(
    ("placement", "rights"),
    [
        (CASTLING_READY, "KQkq"),
        ("4k2r/8/8/8/8/8/8/R3K3", "Qk"),
        ("r6r/4k3/8/8/8/8/4K3/R6R", "-"),
        ("isto nao e uma fen", "-"),
    ],
)
def test_castling_rights_are_only_what_the_pieces_allow(placement, rights):
    assert infer_castling_rights(placement) == rights


def test_the_fen_carries_the_decided_side_and_only_the_castling_it_was_given():
    """`compose_fen` nao infere roque: quem monta o FEN do diagrama e `RecognizedDiagram`.

    A deducao mora em `infer_castling_rights` e o serviço a passa por `castling`; aqui, sem
    argumento, sai `-`. Separado assim porque o mesmo montador serve a vez decidida a mao na
    galeria, que vem com o roque que a pessoa escolheu.
    """
    side = infer_side_to_move(CASTLING_READY)

    assert compose_fen(CASTLING_READY, side) == f"{CASTLING_READY} w - - 0 1"


def test_the_fen_accepts_a_colour_and_explicit_castling():
    assert compose_fen(QUIET, chess.BLACK) == f"{QUIET} b - - 0 1"
    assert compose_fen(CASTLING_READY, chess.WHITE, castling="Kk") == f"{CASTLING_READY} w Kk - 0 1"


@pytest.mark.parametrize(("fullmove", "expected"), [(23, "23"), (0, "1"), (-4, "1")])
def test_the_move_number_never_goes_below_one(fullmove, expected):
    assert compose_fen(QUIET, chess.WHITE, fullmove=fullmove).split()[-1] == expected


def test_a_position_that_was_illegal_with_white_comes_out_legal():
    board = chess.Board(compose_fen(BLACK_IN_CHECK, infer_side_to_move(BLACK_IN_CHECK)))

    assert board.is_valid()


def test_board_placement_keeps_only_the_pieces():
    assert board_placement(f"{QUIET} b KQkq e3 0 1") == QUIET
