"""Regras do normalizador que o teste de mutacao (R-704) mostrou sem teste.

A metade delas e sobre o **mapa de spans**: cada caractere do texto normalizado
guarda de onde veio no texto bruto, e e esse mapa que faz clicar num lance
levar ao trecho certo da pagina. Quando ele desalinha, o programa marca a
palavra errada e nada reclama -- por isso as afirmacoes aqui sao sobre o
intervalo exato, nao sobre "mais ou menos ali".
"""

import _isolation  # noqa: F401

from pgn_live_editor.core.normalizer import LiveTextNormalizer, comment_span_end

NORMALIZER = LiveTextNormalizer()


# ----------------------------------------------------------------------
# Interface publica
# ----------------------------------------------------------------------


def test_normalize_gives_back_the_normalized_text():
    # O livro ingles numera sem ponto; o numero so vira numero de lance porque
    # o que vem depois tem cara de lance.
    assert NORMALIZER.normalize("1 P-K4") == "1. P-K4"
    assert NORMALIZER.normalize("1. e4 e5") == "1. e4 e5"


def test_comment_span_end_always_moves_past_the_start():
    # Quem percorre o texto faz `index = comment_span_end(text, index)`. Se o
    # fim nao passar do inicio, esse laco nunca termina -- entao sem `{` em
    # `start` a resposta e o proprio caractere seguinte.
    assert comment_span_end("abc", 0) == 1
    assert comment_span_end("{ola", 0) == 4
    assert comment_span_end("{ola} x", 0) == 5


# ----------------------------------------------------------------------
# Mapa de spans
# ----------------------------------------------------------------------


def test_a_degenerate_span_maps_to_itself_instead_of_exploding():
    # O tokenizador pede o span de qualquer intervalo que encontrou. Intervalo
    # vazio ou fora do texto devolve ele mesmo: uma excecao aqui derrubaria a
    # analise ao vivo no meio da digitacao.
    normalized = NORMALIZER.normalize_with_mapping("1. e4 e5")

    assert normalized.raw_span_for(3, 3) == (3, 3)
    assert normalized.raw_span_for(-1, 4) == (-1, 4)
    assert normalized.raw_span_for(0, 99) == (0, 99)


def test_the_first_character_of_a_segment_maps_through_the_base_offset():
    # Uma partida que comeca no meio do livro e normalizada com `base_offset`,
    # para que todo span da AST seja absoluto no texto bruto completo. O
    # primeiro caractere nao e excecao.
    normalized = NORMALIZER.normalize_with_mapping("1. e4 e5", base_offset=100)

    assert normalized.raw_span_for(0, 2) == (100, 102)
    assert normalized.raw_span_for(3, 5) == (103, 105)


def test_the_span_map_has_one_entry_per_normalized_character():
    # O invariante do mapa. Uma entrada a menos desloca todo lance que vem
    # depois, e a marca passa a cair na palavra errada.
    cases = (
        "1. e4 e5",
        "1/2-1/2",
        "½-½",
        "♘f3 ½-½",
        "1. P x P ½ ♘f3",
        "{comentario ½} 1. e4",
        "10.   ...   e5",
        "C(4D)5C ½",
    )
    for raw in cases:
        normalized = NORMALIZER.normalize_with_mapping(raw)
        assert len(normalized.raw_spans) == len(normalized.text), raw


def test_a_move_after_a_draw_glyph_still_points_at_itself():
    # `½` ocupa um caractere no bruto e tres (`1/2`) no normalizado. Se o mapa
    # nao crescer com ele, o lance seguinte aponta para o lugar errado.
    raw = "1/2 ½ Nf3"

    normalized = NORMALIZER.normalize_with_mapping(raw)
    start, end = normalized.raw_span_for(normalized.text.index("Nf3"), len(normalized.text))

    assert normalized.text == "1/2 1/2 Nf3"
    assert raw[start:end] == "Nf3"


def test_a_move_after_a_pdf_ligature_still_points_at_itself():
    # O PDF entrega `ﬁ` como um caractere unico, e o NFKC o abre em dois. E o
    # caso mais comum de um caractere que vira dois, e o mapa cresce com ele.
    raw = "A ﬁgura: 1. Nf3"

    normalized = NORMALIZER.normalize_with_mapping(raw)
    position = normalized.text.index("Nf3")
    start, end = normalized.raw_span_for(position, position + 3)

    assert normalized.text == "A figura: 1. Nf3"
    assert raw[start:end] == "Nf3"


def test_a_backtick_becomes_a_straight_apostrophe():
    # Texto puro ASCII sai como entrou, por desempenho. A crase e a excecao: e
    # ASCII e precisa virar apostrofo, senao o tokenizador a leva para o PGN.
    assert NORMALIZER.normalize("Kasparov`s ideia") == "Kasparov's ideia"
    assert NORMALIZER.normalize("1. e4 {a `ideia`} e5") == "1. e4 {a 'ideia'} e5"


def test_a_capture_the_ocr_spaced_out_keeps_every_character_pointing_back():
    # `P xP` do OCR vira `PxP`, tres caracteres onde havia quatro. O mapa
    # encolhe junto: o `x` normalizado cobre o ` x` do bruto, e a marca do
    # lance inteiro cobre o `P xP` como o livro o escreveu.
    raw = "P xP"

    normalized = NORMALIZER.normalize_with_mapping(raw)

    assert normalized.text == "PxP"
    assert normalized.raw_spans == [(0, 1), (1, 3), (3, 4)]
    assert normalized.raw_span_for(0, 3) == (0, 4)


# ----------------------------------------------------------------------
# Passadas de normalizacao
# ----------------------------------------------------------------------


def test_a_caption_word_at_the_very_start_of_the_text_still_blocks_a_move_number():
    # `diagrama 23` e legenda, nao lance 23 (N-01). A janela que procura a
    # palavra comeca no caractere 0: uma linha de livro que abre com a legenda
    # e o caso mais comum, nao o mais raro.
    assert NORMALIZER.normalize("diagrama 23 P-K4") == "diagrama 23 P-K4"
    assert NORMALIZER.normalize("Diagrama 23 P-K4") == "Diagrama 23 P-K4"
    # Sem a legenda, o mesmo numero e numero de lance.
    assert NORMALIZER.normalize("23 P-K4") == "23. P-K4"


def test_the_dot_that_ends_a_sentence_does_not_hand_the_word_to_the_next_number():
    # "para a teoria desse final. 2 P-K4" e a pagina do *100 Finais*: o ponto
    # esta entre a palavra e o numero, entao fechou a frase e o numero e o do
    # lance que comeca a proxima. Sao 92 numeros assim nos quatro livros da
    # auditoria. A palavra que o numero rotula vem encostada nele, sem ponto.
    assert NORMALIZER.normalize("a teoria desse final. 2 P-K4") == "a teoria desse final. 2. P-K4"
    assert NORMALIZER.normalize("a teoria desse final 2 P-K4") == "a teoria desse final 2 P-K4"
    assert NORMALIZER.normalize("with a complicated game. 2 P-K4") == "with a complicated game. 2. P-K4"
    assert NORMALIZER.normalize("em tres lances. 2 P-K4") == "em tres lances. 2. P-K4"


def test_an_abbreviation_keeps_the_dot_that_is_part_of_the_word():
    # `p. 7`, `fig. 3`, `nº 5`: ali o ponto e da abreviatura, nao da frase, e
    # nenhuma delas e palavra que termina frase.
    assert NORMALIZER.normalize("veja a pág. 23 P-K4") == "veja a pág. 23 P-K4"
    assert NORMALIZER.normalize("veja a p. 23 P-K4") == "veja a p. 23 P-K4"
    assert NORMALIZER.normalize("veja num. 23 P-K4") == "veja num. 23 P-K4"


def test_the_descriptive_origin_only_takes_a_dash_before_a_destination_square():
    # `N(Q2)-B3` e lance para casa; `N(Q2)xP` e captura, e ali o traco sobraria.
    assert NORMALIZER.normalize("N(Q2)-B3") == "N/Q2-B3"
    assert NORMALIZER.normalize("N(Q2)xP") == "N/Q2xP"
    assert NORMALIZER.normalize("C(4D)5C") == "C/4D-5C"


def test_every_piece_glyph_becomes_its_english_letter():
    # A tabela inteira de figurinas, das brancas e das pretas. O peao
    # desaparece: em SAN o lance de peao nao leva letra.
    assert NORMALIZER.normalize("♔♕♖♗♘♙♚♛♜♝♞♟") == "KQRBNKQRBN"


def test_a_detached_check_sign_is_glued_back_to_the_move():
    # O OCR separa o sinal do lance (`Q-R5 +`), e sozinho ele ia para o PGN
    # como comentario `{+}`.
    assert NORMALIZER.normalize("1. Q-R5 +") == "1. Q-R5+"
    assert NORMALIZER.normalize("1. e4 ++") == "1. e4++"
    # Prosa termina em minuscula, e `brancas + pretas` fica como esta.
    assert NORMALIZER.normalize("brancas + pretas") == "brancas + pretas"
