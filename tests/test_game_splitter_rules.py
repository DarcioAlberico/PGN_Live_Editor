"""Regras do divisor de partidas que o teste de mutacao (R-704) mostrou sem teste.

O editor mantem um texto bruto e uma lista de segmentos; o tabuleiro, o preview
e o painel seguem o segmento que contem o cursor. Os testes aqui afirmam o que
o usuario ve: qual partida esta sob o cursor, e que titulo aparece na lista.
"""

import _isolation  # noqa: F401

from pgn_live_editor.core.game_splitter import (
    build_segment_title,
    find_segment_at,
    index_at,
    split_games,
)

TRES_PARTIDAS = "1. e4 e5\n\n=== 2 ===\n1. d4 d5\n\n=== 3 ===\n1. c4 c5\n"


# ----------------------------------------------------------------------
# Que partida esta sob o cursor
# ----------------------------------------------------------------------


def test_the_segments_tile_the_whole_document():
    # Todo caractere pertence a exatamente um segmento. E isso que permite
    # descobrir a partida sob o cursor com uma unica comparacao de posicao.
    segments = split_games(TRES_PARTIDAS)

    assert [(segment.start_offset, segment.end_offset) for segment in segments] == [(0, 10), (10, 30), (30, 49)]
    assert segments[-1].end_offset == len(TRES_PARTIDAS)


def test_the_cursor_on_the_first_character_of_a_game_shows_that_game():
    # O limite pertence a partida que comeca ali, nao a que acabou. Sem isso o
    # tabuleiro saltava para a ultima partida do livro quando o cursor caia
    # exatamente no separador.
    segments = split_games(TRES_PARTIDAS)

    for expected, segment in enumerate(segments):
        assert index_at(segments, segment.start_offset) == expected
        assert find_segment_at(segments, segment.start_offset) is segments[expected]


def test_a_position_before_the_document_lands_on_the_first_game():
    # Fora dos limites, o mais proximo: sem cursor ainda, a posicao chega
    # negativa e a primeira partida e a resposta certa.
    segments = split_games(TRES_PARTIDAS)

    assert find_segment_at(segments, -1) is segments[0]
    assert index_at(segments, -1) == 0


def test_a_position_past_the_document_lands_on_the_last_game():
    segments = split_games(TRES_PARTIDAS)

    assert index_at(segments, len(TRES_PARTIDAS) + 50) == len(segments) - 1


def test_without_any_segment_the_index_is_still_zero():
    # O editor pergunta o indice antes de haver texto. Zero e o unico indice
    # que ele sabe usar; `None` apagaria o painel.
    assert index_at([], 0) == 0
    assert find_segment_at([], 0) is None


def test_two_separator_lines_in_a_row_open_two_games():
    # Um separador no inicio do proprio segmento so empurra o conteudo para
    # depois dele. O segundo separador ja nao esta no inicio: ele abre uma
    # partida nova, e a de cima fica vazia -- o usuario pediu o corte.
    segments = split_games("=== A ===\n=== B ===\n1. e4\n")

    assert len(segments) == 2
    assert (segments[0].start_offset, segments[0].content_offset) == (0, 10)
    assert segments[0].body == ""
    assert segments[1].body == "1. e4\n"


def test_the_separator_line_stays_out_of_the_body():
    # Deixa-la no corpo faria o tokenizador ler `===` como tres simbolos de
    # avaliacao.
    segments = split_games(TRES_PARTIDAS)

    for segment in segments:
        assert "===" not in segment.body
        assert TRES_PARTIDAS[segment.raw_offset : segment.raw_offset + len(segment.body)] == segment.body


# ----------------------------------------------------------------------
# Titulo na lista de partidas
# ----------------------------------------------------------------------


def test_a_game_with_only_one_player_still_gets_a_players_title():
    # Cabecalho de OCR costuma trazer so um dos lados. O `?` diz que falta um
    # nome; cair no titulo automatico esconderia o nome que existe.
    assert build_segment_title(0, {"White": "Smyslov"}, "") == "1. Smyslov - ?"
    assert build_segment_title(0, {"Black": "Rudakovsky"}, "") == "1. ? - Rudakovsky"


def test_the_full_title_carries_site_and_year():
    headers = {"White": "Smyslov", "Black": "Rudakovsky", "Site": "Moscou", "Date": "1945.??.??"}

    assert build_segment_title(12, headers, "") == "13. Smyslov - Rudakovsky, Moscou 1945"


def test_a_placeholder_player_is_not_a_name():
    assert build_segment_title(0, {"White": "?", "Black": "??"}, "") == "Partida 1"


def test_the_first_body_line_is_cut_at_46_characters():
    # Sem cabecalho, a primeira linha util do corpo serve de titulo. Ela cabe
    # na lista: 46 caracteres passam inteiros, 47 saem com reticencias.
    assert build_segment_title(0, {}, "a" * 46) == "1. " + "a" * 46
    assert build_segment_title(0, {}, "b" * 47) == "1. " + "b" * 46 + "..."


def test_without_header_or_body_the_title_is_just_the_number():
    assert build_segment_title(0, {}, "   \n\n") == "Partida 1"
