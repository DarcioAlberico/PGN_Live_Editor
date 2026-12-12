"""O detector de tabuleiro dividido e o recorte de cada parte (Fase 63).

Sem modelo: o que se testa aqui e a geometria -- quantas partes um recorte tem, que casas
sobram em cada uma e onde cada parte cai na pagina. A leitura das partes de ponta a ponta
esta em `test_chess_diagram_ocr_service.py`.
"""

from __future__ import annotations

import _isolation  # noqa: F401
import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("cv2")
pytest.importorskip("pymupdf")

from chess_diagram_fixture import board_rgb, divided_board_rgb  # noqa: E402

from pgn_live_editor.chess_diagram_ocr.board_split import (  # noqa: E402
    BoardPart,
    part_bbox,
    split_divided_board,
)

ESQUERDA = "1k6/8/8/8/8/8/8/1K6"
DIREITA = "6r1/8/8/8/8/8/8/6R1"
QUATRO = ["n7/8/8/8/8/8/8/8", "7n/8/8/8/8/8/8/8", "8/8/8/8/8/8/8/N7", "8/8/8/8/8/8/8/7N"]


def tinta(parte: BoardPart) -> set[tuple[int, int]]:
    """Que casas da parte tem desenho de peca.

    Olha so o miolo de cada casa: a metade do traco divisor que cai dentro da casa vizinha
    fica na borda dela, e e tinta que nao e peca -- a parte guarda a marca de onde foi cortada.
    """
    imagem = parte.board_rgb
    passo = imagem.shape[0] // 8
    escuro = imagem.min(axis=2) < 100
    folga = passo // 10
    return {
        (linha, coluna)
        for linha in range(8)
        for coluna in range(8)
        if escuro[
            linha * passo + folga : (linha + 1) * passo - folga,
            coluna * passo + folga : (coluna + 1) * passo - folga,
        ].mean()
        > 0.02
    }


def test_um_tabuleiro_comum_nao_se_divide():
    assert split_divided_board(board_rgb("rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR", size=320)) == []


def test_o_traco_no_meio_das_colunas_da_duas_partes_de_quatro_colunas():
    partes = split_divided_board(divided_board_rgb([ESQUERDA, DIREITA], axis="vertical", size=320))

    assert [(p.rows, p.cols) for p in partes] == [((0, 8), (0, 4)), ((0, 8), (4, 8))]
    assert [p.label for p in partes] == ["da esquerda", "da direita"]
    # Cada parte fica so com as pecas do lado dela; a outra metade saiu vazia.
    assert tinta(partes[0]) == {(0, 1), (7, 1)}
    assert tinta(partes[1]) == {(0, 6), (7, 6)}


def test_o_traco_no_meio_das_fileiras_da_duas_faixas_de_quatro_fileiras():
    partes = split_divided_board(divided_board_rgb([ESQUERDA, DIREITA], axis="horizontal", size=320))

    assert [(p.rows, p.cols) for p in partes] == [((0, 4), (0, 8)), ((4, 8), (0, 8))]
    assert [p.label for p in partes] == ["de cima", "de baixo"]
    assert tinta(partes[0]) == {(0, 1)}
    assert tinta(partes[1]) == {(7, 6)}


def test_os_dois_tracos_dao_quatro_quartos():
    partes = split_divided_board(divided_board_rgb(QUATRO, axis="ambos", size=320))

    assert [(p.rows, p.cols) for p in partes] == [
        ((0, 4), (0, 4)),
        ((0, 4), (4, 8)),
        ((4, 8), (0, 4)),
        ((4, 8), (4, 8)),
    ]
    assert [tinta(p) for p in partes] == [{(0, 0)}, {(0, 7)}, {(7, 0)}, {(7, 7)}]


def test_um_traco_fora_do_meio_com_um_lado_vazio_nao_divide_nada():
    """A p. 194 do *Meu Sistema* mostra so a ala da dama e o centro; depois do traco, nada.

    Dividir ali criaria um diagrama sem peca nenhuma. O mesmo traco no meio divide: e o que
    impede este teste de passar so porque o traco nao foi desenhado, que e como um teste de
    "nao faz nada" morre sem avisar.
    """
    fora_do_meio, no_meio = board_rgb(ESQUERDA, size=320), board_rgb(ESQUERDA, size=320)
    fora_do_meio[:, 198:202] = 0
    no_meio[:, 158:162] = 0

    assert len(split_divided_board(no_meio)) == 2
    assert split_divided_board(fora_do_meio) == []


def test_um_traco_fora_do_meio_com_peca_dos_dois_lados_divide_ali():
    """*Meu Sistema* p. 77 e p. 112: cinco colunas de um lado do traco e tres do outro (Fase 67)."""
    imagem = board_rgb("1k4r1/8/8/8/8/8/8/1K4R1", size=320)
    imagem[:, 198:202] = 0

    partes = split_divided_board(imagem)

    assert [(p.rows, p.cols) for p in partes] == [((0, 8), (0, 5)), ((0, 8), (5, 8))]
    assert [p.label for p in partes] == ["da esquerda", "da direita"]
    assert tinta(partes[0]) == {(0, 1), (7, 1)}
    assert tinta(partes[1]) == {(0, 6), (7, 6)}


def test_um_traco_fora_do_meio_nas_fileiras_divide_em_faixas_desiguais():
    imagem = board_rgb("1k6/8/8/8/8/8/1K6/8", size=320)
    imagem[198:202, :] = 0

    partes = split_divided_board(imagem)

    assert [(p.rows, p.cols) for p in partes] == [((0, 5), (0, 8)), ((5, 8), (0, 8))]
    assert [tinta(p) for p in partes] == [{(0, 1)}, {(6, 1)}]


def test_tracos_fora_do_meio_nos_dois_eixos_sao_anotacao():
    """A p. 32 do *100 Finais*: um tabuleiro inteiro com dois tracos em 5/8, a zona do quadrado
    do peao. Dividi-lo inventaria quatro posicoes onde o livro imprime uma -- e ha peca nos
    quatro lados, entao e a guarda do outro eixo, e nao a do lado vazio, que segura."""
    imagem = board_rgb("1k4r1/8/8/8/8/8/1K4R1/8", size=320)
    imagem[:, 198:202] = 0
    imagem[198:202, :] = 0

    assert split_divided_board(imagem) == []


def test_a_caixa_da_parte_e_a_sub_caixa_dela_na_caixa_do_candidato():
    """Sem isto as partes cairiam no mesmo ponto do texto da pagina, sem ordem entre elas."""
    partes = split_divided_board(divided_board_rgb([ESQUERDA, DIREITA], axis="vertical", size=320))

    assert part_bbox((100.0, 200.0, 300.0, 400.0), partes[0]) == (100.0, 200.0, 200.0, 400.0)
    assert part_bbox((100.0, 200.0, 300.0, 400.0), partes[1]) == (200.0, 200.0, 300.0, 400.0)
