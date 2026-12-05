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


def test_separator_lines_in_a_row_open_one_game_not_an_empty_one():
    # Um separador so abre partida quando a de cima ja tem conteudo. Dois
    # seguidos nao tem nada entre si: eles so empurram o comeco do conteudo, e
    # a lista nao ganha uma partida sem lance nenhum (R-804).
    texto = "=== A ===\n=== B ===\n1. e4\n"

    segments = split_games(texto)

    assert len(segments) == 1
    assert (segments[0].start_offset, segments[0].content_offset) == (0, 20)
    assert segments[0].body == "1. e4\n"
    # O separador mais perto do conteudo e o que nomeia a partida.
    assert segments[0].headers["Event"] == "B"


def test_a_separator_without_a_title_does_not_erase_the_name_above_it():
    # Uma regua decorativa depois do titulo nao apaga o titulo.
    segments = split_games("=== A ===\n==========\n1. e4\n")

    assert segments[0].headers["Event"] == "A"


def test_a_blank_line_before_the_first_separator_does_not_open_an_empty_game():
    # Texto colado de PDF costuma comecar com linha em branco. Antes, ela abria
    # uma "Partida 1" vazia e a partida de verdade virava a numero 2 (R-804).
    texto = "\n=== Partida 1 ===\n1. e4 e5\n"

    segments = split_games(texto)

    assert len(segments) == 1
    assert segments[0].body == "1. e4 e5\n"
    # Os segmentos continuam ladrilhando o documento: a linha em branco do
    # inicio pertence ao unico segmento que existe.
    assert (segments[0].start_offset, segments[0].end_offset) == (0, len(texto))


def test_the_separator_title_names_the_game():
    # `=== Defesa Siciliana ===` e o unico nome que a partida tem enquanto nao
    # houver cabecalho. Ele entra como `Event`, que e o rotulo que a lista, o
    # titulo da exportacao e o nome do arquivo ja usam quando faltam jogadores
    # -- `White` faria do separador um nome de jogador.
    segments = split_games("=== Defesa Siciliana ===\n1. e4 c5\n")

    assert segments[0].headers["Event"] == "Defesa Siciliana"
    assert segments[0].title == "1. Defesa Siciliana"


def test_an_event_header_in_the_text_wins_over_the_separator_title():
    # O separador nomeia o que nao tem nome; ele nao reescreve o cabecalho que
    # o usuario digitou.
    segments = split_games('=== Rascunho ===\n[Event "Torneio de Moscou"]\n\n1. e4\n')

    assert segments[0].headers["Event"] == "Torneio de Moscou"


def test_a_tag_block_right_under_another_one_is_a_second_game():
    # Duas partidas, e nao uma. O padrao PGN exige nome de tag unico dentro de
    # um bloco, entao `[Event]` repetido e a partida de baixo comecando.
    # Fundidas, o dicionario de cabecalhos ficava com o `[Event]` de uma e o
    # `[FEN]` da outra, e a exportacao decidia pelas duas de uma vez: rejeitar
    # o diagrama de cima tirava do arquivo a partida de baixo, calada.
    texto = (
        '[Event "PDF Diagram OCR"]\n[Site "livro.pdf - pagina 10"]\n[FEN "8/8/8/8/8/8/8/K6k w - - 0 1"]\n'
        '\n[Event "Torneio"]\n[White "Smyslov"]\n\n1. e4 e5\n'
    )

    segments = split_games(texto)

    assert len(segments) == 2
    assert segments[0].headers == {
        "Event": "PDF Diagram OCR",
        "Site": "livro.pdf - pagina 10",
        "FEN": "8/8/8/8/8/8/8/K6k w - - 0 1",
    }
    assert segments[1].headers == {"Event": "Torneio", "White": "Smyslov"}
    assert segments[1].body == "1. e4 e5\n"
    # Os segmentos continuam ladrilhando o documento.
    assert (segments[0].start_offset, segments[1].end_offset) == (0, len(texto))


def test_two_diagram_blocks_in_a_row_are_two_games():
    # O editor escreve o comentario `{ Diagrama OCR ... }` entre dois blocos de
    # diagrama, e e ele que os separava. Apagado o comentario, os dois blocos
    # ficavam uma partida so e o primeiro `[FEN]` sumia do modelo.
    def bloco(numero: str, fen: str) -> str:
        return f'[Event "PDF Diagram OCR"]\n[FEN "{fen}"]\n[DiagramOCR "{numero}"]\n'

    segments = split_games(bloco("0", "8/8/8/8/8/8/8/K6k w - - 0 1") + bloco("1", "8/8/8/8/8/8/8/K6K w - - 0 1"))

    assert [segment.headers["DiagramOCR"] for segment in segments] == ["0", "1"]


def test_a_blank_line_inside_one_tag_block_does_not_cut_it_in_two():
    # Texto de OCR traz linha em branco no meio do bloco de tags. Ela nao parte
    # a partida: nenhum cabecalho se repete, entao o bloco e um so.
    segments = split_games('[Event "Torneio"]\n\n[White "Smyslov"]\n\n1. e4\n')

    assert len(segments) == 1
    assert segments[0].headers == {"Event": "Torneio", "White": "Smyslov"}
    assert segments[0].body == "1. e4\n"


def test_a_separator_after_a_header_block_cuts_and_keeps_the_headers():
    # Cabecalho e conteudo: o separador depois dele abre partida nova. Trata-lo
    # como separador inicial empurraria o conteudo para depois dele e apagaria
    # esses cabecalhos do modelo.
    segments = split_games('[Event "Torneio"]\n=== 2 ===\n1. e4\n')

    assert len(segments) == 2
    assert segments[0].headers["Event"] == "Torneio"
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
