"""A politica de revisao de diagramas, regra a regra (R-505, SPEC v3 6.4).

Cada linha da tabela da SPEC vira um caso: uma leitura limpa com um so defeito sai com
exatamente o motivo daquela linha. Roda sem o extra `diagram-ocr`: a politica so precisa
do python-chess.
"""

from __future__ import annotations

import _isolation  # noqa: F401
import pytest

from pgn_live_editor.chess_diagram_ocr.config import (
    ACCEPT_MIN_CONFIDENCE,
    MAX_ARMY_EXCESS,
    MAX_UNREADABLE_SQUARES,
    ORIENTATION_MIN_MARGIN,
    UNREADABLE_SQUARE_CONFIDENCE,
)
from pgn_live_editor.chess_diagram_ocr.provenance import DiagramProvenance, ReviewReason, review_reasons

# As duas vezes sao legais e nada ataca nenhum rei.
QUIET = "8/8/5N2/8/7p/8/8/5K1k w - - 0 1"


def _unreadable(count: int) -> dict[str, float]:
    """`count` casas lidas abaixo do limiar de ilegivel, e o resto da leitura confiante."""
    names = [f"{file_}{rank}" for rank in range(1, 9) for file_ in "abcdefgh"]
    return {name: (UNREADABLE_SQUARE_CONFIDENCE - 0.01 if index < count else 0.999) for index, name in enumerate(names)}


def _provenance(**fields) -> DiagramProvenance:
    record = {
        "fen": QUIET,
        "side_source": "caption-move",
        "side_conflicting": False,
        "castling": "-",
        "castling_source": "none",
        "repaired_squares": [],
        "orientation_margin": 0.9,
        **fields,
    }
    return DiagramProvenance.from_record(record)


def _reasons(confidence: float = 0.999, orientation_ambiguous: bool = False, **fields) -> list[ReviewReason]:
    return review_reasons(_provenance(**fields), confidence=confidence, orientation_ambiguous=orientation_ambiguous)


def test_a_clean_reading_has_nothing_to_review():
    assert _reasons() == []


@pytest.mark.parametrize(
    ("defect", "reason"),
    [
        pytest.param({"confidence": ACCEPT_MIN_CONFIDENCE - 0.01}, ReviewReason.LOW_CONFIDENCE, id="confianca"),
        # Pretas em xeque pela torre de e1 com a vez das brancas: ilegal so por quem joga.
        pytest.param({"fen": "4k3/8/8/8/8/8/8/4R1K1 w - - 0 1"}, ReviewReason.ILLEGAL, id="ilegal"),
        pytest.param({"fen": "8/8/8/8/8/8/4P3/4K3 w - - 0 1"}, ReviewReason.MISSING_KING, id="sem-rei"),
        pytest.param({"fen": "4k3/4R3/8/8/8/8/4r3/4K3 w - - 0 1"}, ReviewReason.IMPOSSIBLE, id="dois-reis-em-xeque"),
        pytest.param(
            {"orientation_ambiguous": True},
            ReviewReason.AMBIGUOUS_ORIENTATION,
            id="cascata-em-duvida",
        ),
        pytest.param(
            {"orientation_ambiguous": True, "orientation_margin": None},
            ReviewReason.AMBIGUOUS_ORIENTATION,
            id="registro-antigo-ambiguo",
        ),
        pytest.param({"side_source": "default"}, ReviewReason.SIDE_UNKNOWN, id="lado-padrao"),
        pytest.param(
            {"side_source": "legality", "side_conflicting": True}, ReviewReason.SIDE_UNKNOWN, id="lado-conflitante"
        ),
        pytest.param({"castling": "K", "castling_source": "inferred"}, ReviewReason.CASTLING_INFERRED, id="roque"),
        pytest.param({"repaired_squares": ["f6"]}, ReviewReason.REPAIRED, id="reparo"),
        pytest.param(
            {"fen": "8/8/8/8/8/8/8/1QQQK1k1 w - - 0 1"},
            ReviewReason.INVALID_READING,
            id="exercito-longe-do-inicial",
        ),
        pytest.param(
            {"square_confidence": _unreadable(MAX_UNREADABLE_SQUARES + 1)},
            ReviewReason.INVALID_READING,
            id="casas-ilegiveis-demais",
        ),
    ],
)
def test_each_rule_of_the_spec_table_gives_its_reason(defect, reason):
    assert _reasons(**defect) == [reason]


@pytest.mark.parametrize(
    "source", ["text", "symbol", "question", "text-page-scope", "caption-move", "legality", "manual"]
)
def test_a_declared_or_proven_side_is_not_a_guess(source):
    assert _reasons(side_source=source) == []


def test_an_impossible_reading_is_reported_as_such_and_not_as_an_unknown_side():
    """O-08: a fonte "impossible" vem com a posicao que a justifica; o motivo e a leitura."""
    assert _reasons(side_source="impossible", fen="4k3/4R3/8/8/8/8/4r3/4K3 w - - 0 1") == [ReviewReason.IMPOSSIBLE]


def test_the_thresholds_themselves_still_pass():
    assert _reasons(confidence=ACCEPT_MIN_CONFIDENCE, orientation_margin=ORIENTATION_MIN_MARGIN) == []


def test_every_reason_that_applies_is_listed_in_the_table_order():
    reasons = _reasons(
        confidence=0.3,
        # Tres damas brancas (dois homens alem do exercito inicial) e nenhum rei preto.
        fen="QQQ5/8/8/8/8/8/4P3/4K3 w - - 0 1",
        orientation_ambiguous=True,
        side_source="default",
        castling="K",
        castling_source="inferred",
        repaired_squares=["e8"],
    )

    assert reasons == [
        ReviewReason.INVALID_READING,
        ReviewReason.LOW_CONFIDENCE,
        ReviewReason.MISSING_KING,
        ReviewReason.AMBIGUOUS_ORIENTATION,
        ReviewReason.SIDE_UNKNOWN,
        ReviewReason.CASTLING_INFERRED,
        ReviewReason.REPAIRED,
    ]


def test_an_empty_board_is_not_a_position_to_correct():
    """64 casas vazias nao e diagrama nenhum, e o convite tem de dizer isso (R-601).

    Livro nenhum imprime um diagrama sem peca: a figura que sai assim e a grade que o autor
    desenha para falar de casas -- no *Meu Sistema* a p. 11 e um tabuleiro vazio cortado ao meio
    por um traco, e o programa agora a le certo. Nos 1 522 diagramas relidos, 7 saem vazias, 1
    sai com uma peca e 2 com duas; as 7 sao figura, nenhuma e posicao.

    A medida so passou a existir com o classificador novo: o antigo lia a estrela impressa como
    bispo preto e o decodificador punha dois reis onde nao havia nenhum, entao nada chegava aqui
    vazio. `MISSING_KING` vem junto e esta certo, mas sozinho convida a acrescentar os reis, e
    nao ha rei a acrescentar -- por isso `INVALID_READING` vem antes dele na lista.
    """
    reasons = _reasons(fen="8/8/8/8/8/8/8/8 w - - 0 1")

    assert reasons[:2] == [ReviewReason.INVALID_READING, ReviewReason.MISSING_KING]
    # Com uma peca so ja ha o que corrigir casa a casa, e a regra nao se mete.
    assert ReviewReason.INVALID_READING not in _reasons(fen="8/8/8/8/8/8/8/7K w - - 0 1")


def test_an_orientation_nobody_chose_is_not_ambiguous():
    """Margem `None`: orientacao imposta ou registro antigo -- nao ha escolha a julgar."""
    assert _reasons(orientation_margin=None) == []


def test_the_cascade_verdict_decides_the_orientation_and_not_the_confidence_margin():
    """A margem deixou de ser sinal, e quem sabe se houve duvida e quem desempatou (R-601).

    Era o contrario: `margem < ORIENTATION_MIN_MARGIN` marcava, e o veredito da cascata so valia
    sem margem gravada. O classificador novo tirou o chao disso -- ele le o tabuleiro girado com
    quase a mesma confianca do de pe, e a margem vai de -0,0003 em diante sem vao nenhum nos
    1 522 diagramas medidos. Com o limiar de margem, 10 leituras certas (colocacao e rotacao
    identicas, confianca 1,0000, peoes dos dois lados) saiam de "aceita"; pelo veredito nenhuma
    sai, e nenhuma errada escapa.

    As duas metades da promessa, cada uma num sentido:
    """
    # Margem minuscula, cascata segura: nao e duvida -- foi a legalidade, ou os peoes, que
    # decidiram, e a margem nao foi a prova de nada.
    assert _reasons(orientation_ambiguous=False, orientation_margin=0.0001) == []
    # Margem folgada, cascata em duvida: e duvida, com margem de qualquer tamanho. A cascata diz
    # `ambiguous` quando uma regra escolhe **contra** a confianca, e ali a margem nao acusa.
    assert _reasons(orientation_ambiguous=True, orientation_margin=ORIENTATION_MIN_MARGIN + 0.05) == [
        ReviewReason.AMBIGUOUS_ORIENTATION
    ]


def test_after_a_manual_review_only_the_position_itself_can_hold_the_diagram():
    doubtful = {
        "confidence": 0.2,
        "orientation_ambiguous": True,
        "orientation_margin": -0.5,
        "castling": "K",
        "castling_source": "inferred",
        "repaired_squares": ["f6"],
    }

    assert _reasons(side_source="manual", **doubtful) == []
    assert _reasons(side_source="manual", fen="4k3/8/8/8/8/8/8/4R1K1 w - - 0 1", **doubtful) == [ReviewReason.ILLEGAL]


def test_every_reason_has_a_short_label_for_the_queue():
    labels = [reason.label for reason in ReviewReason]

    assert all(0 < len(label) <= 25 for label in labels)
    assert len(set(labels)) == len(labels)


def test_a_reading_that_is_not_a_position_says_so_before_anything_else():
    """A figura de "valor das casas" do *100 Finais*: 63 peoes brancos e um rei."""
    reasons = _reasons(
        confidence=0.27,
        fen="PPPPPPPP/PPPPPPPP/PPPPPPPP/PPPPPPPP/PPPKPPPP/PPPPPPPP/PPPPPPPP/PPPPPPPP w - - 0 1",
    )

    assert reasons[0] is ReviewReason.INVALID_READING


def test_the_thresholds_of_the_new_rule_themselves_still_pass():
    assert _reasons(square_confidence=_unreadable(MAX_UNREADABLE_SQUARES)) == []
    # Uma dama promovida e comum num livro de finais, e nao condena a leitura.
    assert MAX_ARMY_EXCESS == 1
    assert _reasons(fen="8/8/8/8/8/8/8/2QQK1k1 w - - 0 1") == []


def test_a_position_the_person_typed_is_never_called_an_invalid_reading():
    """Revisada a mao, a leitura nao existe mais: so a legalidade do FEN dela julga."""
    marked = {"fen": "8/8/8/8/8/8/8/1QQQK1k1 w - - 0 1", "square_confidence": _unreadable(64)}

    assert _reasons(side_source="manual", **marked) == []
