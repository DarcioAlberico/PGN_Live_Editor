"""A decisao de orientacao, sem modelo (S-48; R-701, portado do ChessVisionOFF).

O pipeline le o diagrama de pe e girado 180 graus e entrega as duas leituras a
`OrientationPolicy`. Cada teste monta as duas leituras a mao e confere o que sai:
a orientacao escolhida, se ela pede olho humano e o motivo que a revisao mostra.
A leitura de uma imagem de verdade girada esta em `test_chess_diagram_ocr_service.py`.
"""

from __future__ import annotations

import _isolation  # noqa: F401
import pytest

pytest.importorskip("numpy")
pytest.importorskip("cv2")

from chess_diagram_fixture import probabilities, turned  # noqa: E402

from pgn_live_editor.chess_diagram_ocr.inference import predict_with_orientation, prediction_from_probs  # noqa: E402
from pgn_live_editor.chess_diagram_ocr.orientation import (  # noqa: E402
    ConfidenceMarginRule,
    OrientationEvidence,
    OrientationPolicy,
    SingleLegalRule,
    TightMarginFallback,
)

KINGS_ONLY = "4k3/8/8/8/8/8/8/4K3"
NO_WHITE_KING = "4k3/8/8/8/8/8/8/8"
PAWNS_UPRIGHT = "4k3/pppppppp/8/8/8/8/PPPPPPPP/4K3"


def _reading(placement: str, confidence: float = 0.99):
    """Uma leitura que decodifica para `placement` com a mesma confianca em toda casa."""
    return prediction_from_probs(probabilities(placement, confidence), constrained=False)


def _evidence(upright: tuple[str, float], flipped: tuple[str, float]) -> OrientationEvidence:
    return OrientationEvidence(upright=_reading(*upright), flipped=_reading(*flipped))


def _resolve(upright: tuple[str, float], flipped: tuple[str, float]):
    return OrientationPolicy().resolve(_evidence(upright, flipped))


def test_a_clearly_more_confident_reading_wins_without_doubt():
    evidence = _evidence((KINGS_ONLY, 0.99), (turned(KINGS_ONLY), 0.30))

    chosen = OrientationPolicy().resolve(evidence)

    assert (chosen.rotation, chosen.ambiguous) == (0, False)
    assert chosen.prediction is evidence.upright
    assert chosen.alternative is evidence.flipped
    assert chosen.margin == pytest.approx(0.69)
    assert "0.690" in chosen.reason


def test_a_more_confident_upside_down_reading_turns_the_diagram():
    chosen = _resolve((KINGS_ONLY, 0.30), (turned(KINGS_ONLY), 0.99))

    assert (chosen.rotation, chosen.ambiguous, chosen.prediction.fen_board) == (180, False, turned(KINGS_ONLY))


def test_the_only_legal_reading_wins_even_against_confidence_and_asks_for_review():
    chosen = _resolve((NO_WHITE_KING, 0.99), (turned(KINGS_ONLY), 0.30))

    assert (chosen.rotation, chosen.ambiguous, chosen.reason) == (180, True, "única orientação legal")
    # O-09: a margem guarda o sinal -- a legalidade escolheu a leitura 0,69 menos confiante.
    assert chosen.margin == pytest.approx(-0.69)


def test_legality_and_confidence_agreeing_is_not_ambiguous():
    chosen = _resolve((NO_WHITE_KING, 0.30), (turned(KINGS_ONLY), 0.99))

    assert (chosen.rotation, chosen.ambiguous) == (180, False)
    assert chosen.margin == pytest.approx(0.69)


def test_pawns_decide_when_the_confidence_margin_is_noise():
    # 0,60 contra 0,61 e a margem de 0,01 medida no `1937 Kemeri`, onde seguir a confianca
    # girava o diagrama errado.
    chosen = _resolve((PAWNS_UPRIGHT, 0.60), (turned(PAWNS_UPRIGHT), 0.61))

    assert (chosen.rotation, chosen.ambiguous) == (0, False)
    assert "peões apontam a orientação" in chosen.reason


def test_with_nothing_to_go_on_the_reading_stays_upright_and_flagged():
    """A margem aqui e ruido, e seguir ruido girava o diagrama (R-601).

    0,60 contra 0,61 e a mesma margem de 0,01 do `Kemeri` do teste acima: as tres regras
    anteriores a recusaram justamente por nao ser sinal. Antes o desempate a seguia e o
    diagrama saia de cabeca para baixo; livro imprime de pe, e a duvida fica dita em
    `ambiguous`. A margem registrada sai **negativa**, que e o sinal da O-09 para quem le a
    fila: a escolhida era a menos confiante.
    """
    chosen = _resolve((KINGS_ONLY, 0.60), (turned(KINGS_ONLY), 0.61))

    assert (chosen.rotation, chosen.ambiguous) == (0, True)
    assert chosen.margin < 0
    assert "sem peões dos dois lados" in chosen.reason


def test_an_exact_tie_stays_upright_and_flagged():
    chosen = _resolve((KINGS_ONLY, 0.60), (turned(KINGS_ONLY), 0.60))

    assert (chosen.rotation, chosen.ambiguous) == (0, True)


def test_the_order_of_the_rules_is_the_decision():
    evidence = _evidence((NO_WHITE_KING, 0.99), (turned(KINGS_ONLY), 0.30))
    legality_first = OrientationPolicy((SingleLegalRule(), ConfidenceMarginRule(0.20), TightMarginFallback()))
    confidence_first = OrientationPolicy((ConfidenceMarginRule(0.20), SingleLegalRule(), TightMarginFallback()))

    assert (legality_first.resolve(evidence).rotation, confidence_first.resolve(evidence).rotation) == (180, 0)


def test_a_cascade_without_a_final_tie_break_fails_loudly():
    evidence = _evidence((KINGS_ONLY, 0.50), (KINGS_ONLY, 0.49))

    with pytest.raises(ValueError):
        OrientationPolicy((SingleLegalRule(), ConfidenceMarginRule(0.20))).resolve(evidence)


def test_an_empty_policy_is_refused():
    with pytest.raises(ValueError):
        OrientationPolicy(())


def test_an_unknown_orientation_mode_is_refused_before_reading():
    with pytest.raises(ValueError, match="mode"):
        predict_with_orientation(None, None, "cpu", mode="90")  # type: ignore[arg-type]
