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
from pgn_live_editor.chess_diagram_ocr.decode import (  # noqa: E402
    CLASSIC_RULES,
    TipoDeViolacao,
    decode_constrained,
)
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
    assert result.remaining_kinds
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
    # O pior caso gastava as 5.000 expansoes: 3,4 s medidos, duas vezes por diagrama. O teto de
    # MAX_EXPANSOES o corta. O limite aqui e folgado para nao falhar numa maquina carregada.
    started = time.perf_counter()
    result = decode_constrained(_king_everywhere())

    assert time.perf_counter() - started < 2.5
    assert not result.constraints_satisfied


def test_the_expansion_ceiling_is_the_only_one_so_the_reading_does_not_depend_on_the_clock():
    """A mesma matriz le a mesma coisa, numa maquina ociosa ou carregada (R-601).

    O prazo de `time.monotonic` que decidia antes fazia a FEN depender da carga: duas corridas
    da mesma matriz saiam com numeros de casas reparadas diferentes. Aqui o teto e so de
    expansoes, e por isso duas chamadas iguais devolvem a mesma coisa.
    """
    probs = _king_everywhere()
    primeira = decode_constrained(probs, max_expansions=50)
    segunda = decode_constrained(probs, max_expansions=50)

    assert not primeira.constraints_satisfied
    assert (primeira.fen_board, primeira.changed_squares) == (segunda.fen_board, segunda.changed_squares)


# -------------------------------------------------- regras novas do decodificador (R-601)


def test_a_board_with_no_king_at_all_is_left_without_one():
    """Figura de marcas: nenhuma casa sustenta um rei, e inventar um era o defeito (R-601).

    As paginas 438, 439 e 440 do *100 Finais* imprimem oito estrelas e nenhuma peca. O
    decodificador punha rei nas duas casas menos contrariadas e a leitura saia com dois reis
    onde o livro nao tem peca nenhuma.
    """
    probs = probabilities("8/8/8/8/8/8/8/8", confidence=0.999)

    result = decode_constrained(probs)

    assert result.fen_board == "8/8/8/8/8/8/8/8"
    assert result.changed_squares == []
    assert not result.constraints_satisfied
    assert result.only_king_missing


def test_a_king_the_net_does_see_is_still_repaired_into_the_board():
    """O piso corta a invencao, nao o reparo: com indicio na casa, o rei volta."""
    probs = probabilities("4k3/8/8/8/8/8/8/8", confidence=0.999)
    _doubt(probs, "e1", Q=0.60, K=0.39)

    result = decode_constrained(probs)

    assert result.fen_board == "4k3/8/8/8/8/8/8/4K3"
    assert result.constraints_satisfied


def test_two_same_coloured_bishops_beyond_the_pawn_budget_are_a_violation():
    """A estrela impressa sai como bispo preto, e oito peoes nao pagam dois bispos claros.

    b5 e d5 sao as duas casas claras. Dois bispos cabem na **contagem** (o lado comeca com
    dois), entao a regra antiga calava; pela cor um deles promoveu, e com oito peoes no
    tabuleiro nao ha peao que o pague.
    """
    DOIS_BISPOS_CLAROS = "4k2K/pppppppp/8/1b1b4/8/8/8/8"

    com_a_regra = decode_constrained(probabilities(DOIS_BISPOS_CLAROS, confidence=0.95))
    sem_a_regra = decode_constrained(probabilities(DOIS_BISPOS_CLAROS, confidence=0.95), rules=CLASSIC_RULES)

    assert com_a_regra.changed_squares != []
    assert (sem_a_regra.changed_squares, sem_a_regra.constraints_satisfied) == ([], True)


def test_kings_that_touch_are_repaired_when_another_square_holds_a_king():
    """Nenhuma posicao legal tem os dois reis encostados, e a regra nunca estava aqui."""
    probs = probabilities("8/8/8/3kK3/8/8/8/8", confidence=0.95)
    _doubt(probs, "h1", empty=0.60, K=0.39)

    com_a_regra = decode_constrained(probs)
    sem_a_regra = decode_constrained(probs, rules=CLASSIC_RULES)

    # Que classe entra em e5 e empate entre as doze que a matriz deixou em 0,004: o que a
    # regra promete e que os reis deixam de se tocar, e nao qual peca sobra no lugar.
    assert com_a_regra.constraints_satisfied
    assert com_a_regra.fen_board.split("/")[7] == "7K"
    assert "K" not in com_a_regra.fen_board.split("/")[3]
    assert (sem_a_regra.changed_squares, sem_a_regra.constraints_satisfied) == ([], True)


def test_kings_that_touch_with_nowhere_to_go_are_declared_not_invented():
    """Sem casa que sustente um rei, a leitura sai marcada em vez de remendada ao acaso."""
    result = decode_constrained(probabilities("8/8/8/3kK3/8/8/8/8", confidence=0.95))

    assert result.changed_squares == []
    assert not result.constraints_satisfied
    assert result.remaining_kinds == (TipoDeViolacao.REIS_SE_TOCAM,)


# Hansen p. 50 (Fase 62): o bispo branco de b5 da xeque ao rei de e8, e a dama de d1, lida como
# preta com 0,68, poe o rei de e1 em xeque tambem. A partida do livro segue `10...Ke7 11.Qd6+`.
HANSEN_P50_READ = "rnb1k2r/pp3pbp/4p3/qBP2p2/8/2N2N2/PPP2PPP/R2qK2R"
HANSEN_P50_PRINTED = "rnb1k2r/pp3pbp/4p3/qBP2p2/8/2N2N2/PPP2PPP/R2QK2R"


def _hansen_p50():
    return _doubt(probabilities(HANSEN_P50_READ, confidence=0.99), "d1", q=0.68, Q=0.32)


def test_both_kings_in_check_are_repaired_by_the_cheapest_square():
    """Nenhuma vez fecha com os dois reis em xeque: a regra nao precisa do lado a jogar."""
    result = decode_constrained(_hansen_p50())

    assert result.constraints_satisfied
    assert result.fen_board == HANSEN_P50_PRINTED
    assert result.changed_squares == [(square("d1"), PIECE_TO_IDX["q"], PIECE_TO_IDX["Q"])]


def test_the_classic_rules_leave_both_kings_in_check():
    result = decode_constrained(_hansen_p50(), rules=CLASSIC_RULES)

    assert (result.fen_board, result.changed_squares) == (HANSEN_P50_READ, [])


def test_one_king_in_check_is_left_to_the_side_to_move():
    """Um rei so em xeque e a posicao de toda partida com xeque: quem decide e a vez, e ela nao esta aqui."""
    one_check = "4k3/8/8/1B6/8/8/8/4K3"

    result = decode_constrained(probabilities(one_check, confidence=0.99))

    assert (result.fen_board, result.changed_squares, result.constraints_satisfied) == (one_check, [], True)


def test_both_kings_in_check_with_no_doubt_anywhere_are_declared():
    """Sem casa em duvida, trocar quem da xeque custa caro, e a leitura pode sair marcada em vez de remendada."""
    both = "4k3/8/8/1B6/8/8/8/3qK3"

    result = decode_constrained(probabilities(both, confidence=0.999), max_changes=0)

    assert not result.constraints_satisfied
    assert result.remaining_kinds == (TipoDeViolacao.REIS_EM_XEQUE,)
