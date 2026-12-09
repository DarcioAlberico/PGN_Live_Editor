"""Regras do tokenizador que o teste de mutacao (R-704) mostrou sem teste.

Cada teste aqui vem de um mutante que a suite nao matava: a regra existia no
codigo e ninguem a segurava. O que se afirma e sempre o que o usuario ve --
onde a marca do lance comeca e termina no texto bruto, e se um candidato conta
como lance ou como prosa.
"""

import _isolation  # noqa: F401

from pgn_live_editor.core.tokenizer import PGNTokenizer


def candidate(text: str):
    """O primeiro MOVE_CANDIDATE de `text`."""
    return next(token for token in PGNTokenizer().tokenize(text) if token.type == "MOVE_CANDIDATE")


def test_the_candidate_span_stops_before_the_sentence_period():
    # `B3T.` no fim da frase: a marca no texto bruto cobre o lance, nao o ponto
    # da prosa. Sem isso, pedir "o trecho deste lance" devolvia um ponto a mais.
    raw = "1. P-K4 B3T."

    token = PGNTokenizer().tokenize(raw)[-1]

    assert token.type == "MOVE_CANDIDATE"
    assert token.value == "B3T"
    assert raw[token.start_index : token.end_index] == "B3T"


def test_prose_keeps_the_period_it_came_with():
    # O ponto so sai de quem continua lance (N-04): "good." nao e lance, e
    # volta inteiro como prosa.
    tokens = PGNTokenizer().tokenize("1. e4 good.")

    assert [(token.type, token.value) for token in tokens] == [
        ("MOVE_NUMBER", "1."),
        ("SAN_MOVE", "e4"),
        ("TEXT", "good."),
    ]


def test_the_very_first_token_still_counts_as_the_left_neighbour():
    # `1. tDc6 some prose`: o numero de lance abre o texto, e e ele que poe o
    # candidato em contexto de notacao. Um lance perdido em silencio e o pior
    # defeito possivel neste programa (D3).
    assert candidate("1. tDc6 some prose").in_notation_context is True


def test_only_the_immediate_neighbour_puts_a_candidate_in_notation_context():
    # A direita: `Nf3` cola no candidato, entao ele e lance.
    assert candidate("prose tDc6 Nf3").in_notation_context is True
    # Ja aqui a notacao esta a dois tokens de distancia, com prosa no meio: o
    # candidato fica prosa, e o painel nao enche de falso alerta.
    assert candidate("tDc6 and 1. e4").in_notation_context is False


def test_a_lone_comma_between_a_move_and_a_candidate_does_not_break_the_context():
    # `C3AR, 1. e4` do estilo espanhol: virgula e ponto e virgula soltos sao
    # pontuacao, nao prosa, e nao tiram o candidato do contexto de notacao.
    assert candidate("tDc6, 1. e4").in_notation_context is True
    assert candidate("1. e4 tDc6, e5").in_notation_context is True


def test_an_unclosed_comment_stops_at_the_end_of_the_line():
    # Digitar `{` nao engole o resto do capitulo (D7).
    tokens = PGNTokenizer().tokenize("1. e4 {comeca aqui\n2. Nf3")

    assert [(token.type, token.value) for token in tokens] == [
        ("MOVE_NUMBER", "1."),
        ("SAN_MOVE", "e4"),
        ("COMMENT", "{comeca aqui"),
        ("MOVE_NUMBER", "2."),
        ("SAN_MOVE", "Nf3"),
    ]


def test_a_promotion_without_the_equal_sign_is_one_move():
    # `74.Kf3 e1N⧲` do *100 Finais*. Sem isto o `N` era a marca de novidade
    # ($146) e sobrava `e1`, que lance legal nunca e: o lance das pretas sumia.
    tokens = PGNTokenizer().tokenize("74. Kf3 e1N 75. Kf2")

    assert [(token.type, token.value) for token in tokens] == [
        ("MOVE_NUMBER", "74."),
        ("SAN_MOVE", "Kf3"),
        ("SAN_MOVE", "e1N"),
        ("MOVE_NUMBER", "75."),
        ("SAN_MOVE", "Kf2"),
    ]


def test_a_piece_move_to_the_last_rank_keeps_the_novelty_mark():
    # A letra de peca na frente decide: `Re8` e lance de torre, e o `N` colado
    # nele e novidade teorica. So peao chega a oitava fila promovendo.
    tokens = PGNTokenizer().tokenize("25. Re8N")

    assert [(token.type, token.value) for token in tokens] == [
        ("MOVE_NUMBER", "25."),
        ("SAN_MOVE", "Re8"),
        ("NAG", "N"),
    ]
