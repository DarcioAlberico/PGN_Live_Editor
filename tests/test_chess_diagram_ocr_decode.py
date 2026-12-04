"""Decodificacao sujeita as regras do xadrez (S-11; R-701, portado do ChessVisionOFF).

O argmax por casa pode sair com dois reis brancos ou peao na oitava fila. O decodificador
devolve a leitura legal de maior probabilidade -- e, quando nao ha uma perto do argmax,
admite a falha em vez de inventar uma posicao. As matrizes aqui sao a saida do modelo
escrita a mao (`probabilities`), entao nenhum teste precisa do modelo.
"""

from __future__ import annotations

import time

import _isolation  # noqa: F401
import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("cv2")  # `inference`, de onde vem a leitura que o gate confere

from chess_diagram_fixture import probabilities, square  # noqa: E402

from pgn_live_editor.chess_diagram_ocr.config import ACCEPT_MIN_CONFIDENCE, PIECE_CLASSES, PIECE_TO_IDX  # noqa: E402
from pgn_live_editor.chess_diagram_ocr.decode import decode_constrained  # noqa: E402
from pgn_live_editor.chess_diagram_ocr.fen_utils import check_position  # noqa: E402
from pgn_live_editor.chess_diagram_ocr.inference import prediction_from_probs  # noqa: E402

LEGAL = "r1bqk2r/pppp1ppp/2n2n2/2b1p3/2B1P3/2N2N2/PPPP1PPP/R1BQK2R"
KINGS_ONLY = "4k3/8/8/8/8/8/8/4K3"

# Caso medido no `1937 Kemeri.pdf`: em fonte figurina alema o K vira Q, e a leitura sai
# sem rei branco. O reparo certo e a7 voltar a ser rei.
KEMERI_NO_WHITE_KING = "8/Q3N3/1P1r4/8/5kr1/8/6P1/8"
KEMERI_FIXED = "8/K3N3/1P1r4/8/5kr1/8/6P1/8"


def _doubt(probs, name: str, **classes: float):
    """Troca a distribuicao de uma casa: `_doubt(p, "a7", Q=0.55, K=0.45)`."""
    probs[square(name)] = 0.0
    for symbol, value in classes.items():
        probs[square(name), PIECE_TO_IDX[symbol]] = value
    return probs


def _kemeri(confidence: float = 0.99):
    return _doubt(probabilities(KEMERI_NO_WHITE_KING, confidence), "a7", Q=0.55, K=0.45)


@pytest.mark.parametrize("placement", [LEGAL, KINGS_ONLY])
def test_a_legal_reading_passes_untouched(placement):
    result = decode_constrained(probabilities(placement))

    assert (result.fen_board, result.changed_squares, result.constraints_satisfied) == (placement, [], True)


def test_the_measured_missing_king_is_repaired_from_the_second_reading():
    result = decode_constrained(_kemeri())

    assert result.constraints_satisfied
    assert result.fen_board == KEMERI_FIXED
    assert result.changed_squares == [(square("a7"), PIECE_TO_IDX["Q"], PIECE_TO_IDX["K"])]
    assert not check_position(result.fen_board).is_fatal


def test_the_square_the_model_contradicts_least_becomes_the_king():
    probs = probabilities(KEMERI_NO_WHITE_KING)
    probs[square("a7"), PIECE_TO_IDX["K"]] = 0.30
    probs[square("e7"), PIECE_TO_IDX["K"]] = 0.05

    result = decode_constrained(probs)

    assert [changed for changed, _, _ in result.changed_squares] == [square("a7")]


def test_a_missing_black_king_is_repaired_too():
    probs = _doubt(probabilities("8/8/8/3R4/8/3K4/nQ2p2b/8"), "b1", empty=0.60, k=0.40)

    result = decode_constrained(probs)

    assert result.constraints_satisfied
    assert result.class_indices[square("b1")] == PIECE_TO_IDX["k"]


def test_an_extra_king_falls_back_to_its_second_reading():
    probs = _doubt(probabilities("4k3/8/8/8/8/8/8/1K2K3"), "b1", K=0.52, Q=0.48)

    assert decode_constrained(probs).fen_board == "4k3/8/8/8/8/8/8/1Q2K3"


def test_a_pawn_on_the_back_rank_is_reclassified():
    probs = _doubt(probabilities("4k3/8/8/8/8/8/8/P3K3"), "a1", P=0.55, R=0.45)

    assert decode_constrained(probs).fen_board == "4k3/8/8/8/8/8/8/R3K3"


def test_nine_pawns_lose_the_least_confident_one():
    probs = _doubt(probabilities("4k3/8/8/8/8/PPPPPPPP/P7/4K3"), "a2", P=0.51, empty=0.49)

    assert decode_constrained(probs).fen_board == "4k3/8/8/8/8/PPPPPPPP/8/4K3"


def test_more_promoted_pieces_than_missing_pawns_is_repaired():
    """8 peoes brancos e 3 damas exigiriam 2 promocoes, e nao sobra peao para elas."""
    probs = probabilities("4k3/8/8/8/QQQ5/8/PPPPPPPP/4K3")
    for name in ("a4", "b4"):
        _doubt(probs, name, Q=0.52, empty=0.48)

    result = decode_constrained(probs)

    assert result.constraints_satisfied
    assert result.fen_board == "4k3/8/8/8/2Q5/8/PPPPPPPP/4K3"


def test_a_promotion_paid_for_by_a_missing_pawn_is_left_alone():
    result = decode_constrained(probabilities("4k3/8/8/8/1Q6/8/PPPPPPP1/3QK3"))

    assert (result.constraints_satisfied, result.changed_squares) == (True, [])


def test_an_unrecoverable_reading_is_admitted_not_invented():
    """16 peoes brancos precisam de 8 trocas; com teto de 2 nao ha posicao legal perto."""
    result = decode_constrained(probabilities("4k3/8/8/8/8/8/PPPPPPPP/PPPPPPPP"), max_changes=2)

    assert not result.constraints_satisfied
    assert result.remaining_problems
    assert result.changed_square_count <= 2


def test_the_change_ceiling_decides_between_repairing_and_admitting():
    """Tres peoes na primeira fila que o modelo quase leu como casa vazia: tres trocas."""
    probs = probabilities("4k3/8/8/8/8/8/8/PPP1K3")
    for name in ("a1", "b1", "c1"):
        _doubt(probs, name, P=0.55, empty=0.45)

    assert decode_constrained(probs, max_changes=3).fen_board == "4k3/8/8/8/8/8/8/4K3"
    capped = decode_constrained(probs, max_changes=2)
    assert not capped.constraints_satisfied
    assert capped.changed_square_count <= 2


def test_an_empty_square_is_always_a_possible_repair():
    """Ruido da moldura lido como peao: o modelo nao da probabilidade a casa vazia, e ela e o conserto."""
    probs = probabilities("P3k3/8/8/8/7K/8/8/8")
    probs[square("a8")] = 1e-4
    probs[square("a8"), PIECE_TO_IDX["P"]] = 0.90
    probs[square("a8"), PIECE_TO_IDX["p"]] = 0.09

    result = decode_constrained(probs, alternatives_per_square=1)

    assert result.constraints_satisfied
    assert result.fen_board == "4k3/8/8/8/7K/8/8/8"


def test_a_repair_never_scores_above_the_argmax():
    probs = _kemeri()

    assert decode_constrained(probs).log_prob < float(np.log(probs.max(axis=1)).sum())


@pytest.mark.parametrize(
    "placement",
    [KEMERI_NO_WHITE_KING, "8/8/8/3R4/8/3K4/nQ2p2b/1K6", "4k3/8/8/8/8/8/8/P3K3", "1r1k4/3b2R1/p1n1pN2/P2pP3/8/8/8/8"],
)
def test_a_satisfied_repair_is_never_fatally_illegal(placement):
    result = decode_constrained(probabilities(placement, confidence=0.95))

    if result.constraints_satisfied:
        assert not check_position(result.fen_board).is_fatal


def test_a_matrix_of_the_wrong_shape_is_refused():
    with pytest.raises(ValueError):
        decode_constrained(np.full((64, 5), 0.2))


# --------------------------------------------------------------------- gate (S-132)


def test_a_repaired_diagram_never_passes_the_export_gate():
    """A casa reparada traz a confianca da segunda opcao, que nao passa de 0,5."""
    prediction = prediction_from_probs(_kemeri(confidence=0.97), constrained=True)

    assert prediction.fen_board == KEMERI_FIXED
    assert prediction.min_confidence <= 0.5 < ACCEPT_MIN_CONFIDENCE
    assert prediction.uncertain_square_names[0] == "a7"


def test_the_same_reading_without_repair_passes_the_gate():
    prediction = prediction_from_probs(probabilities(LEGAL, confidence=0.97), constrained=True)

    assert prediction.fen_board == LEGAL
    assert prediction.min_confidence >= ACCEPT_MIN_CONFIDENCE
    assert prediction.position.is_legal


# ---------------------------------------------------------- teto da busca (S-358)


def _king_everywhere():
    """Rei branco como argmax nas 64 casas: o pior caso da busca."""
    probs = np.full((64, len(PIECE_CLASSES)), 0.02)
    probs[:, PIECE_TO_IDX["K"]] = 0.30
    probs[:, PIECE_TO_IDX["empty"]] = 0.28
    return probs / probs.sum(axis=1, keepdims=True)


def test_the_worst_case_gives_up_within_the_time_budget():
    # Sem o prazo de 0,5 s a busca gastava as 5.000 expansoes: 3,4 s medidos, duas vezes por
    # diagrama. O limite aqui e folgado para nao falhar numa maquina carregada.
    started = time.perf_counter()
    result = decode_constrained(_king_everywhere())

    assert time.perf_counter() - started < 2.5
    assert not result.constraints_satisfied


def test_the_expansion_ceiling_holds_without_a_clock():
    result = decode_constrained(_king_everywhere(), max_expansions=50, max_seconds=0)

    assert not result.constraints_satisfied
