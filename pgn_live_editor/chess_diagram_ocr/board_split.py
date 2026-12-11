"""Tabuleiro dividido: um 8x8 impresso com um traco grosso no meio e um fragmento de
posicao de cada lado (Fase 63).

**O defeito.** Alguns livros economizam espaco imprimindo dois (ou quatro) fragmentos de
posicao dentro de uma moldura 8x8 so, separados por um traco escuro entre as colunas d e e,
entre as fileiras 4 e 5, ou os dois. O detector entrega aquilo como um candidato unico e o
leitor devolve **uma** posicao, misturando os fragmentos: na p. 111 do *Meu Sistema* saem
dois reis pretos, e a cascata de orientacao, sem peoes coerentes para se guiar, ainda gira a
leitura 180 graus (`2R5/8/7R/8/k7/4N3/5rr1/8`, que nao e posicao nenhuma).

**A decisao do dono (2026-12-11).** Ler cada metade. Cada parte vira um diagrama a parte,
com as casas das outras partes vazias. O fragmento quase nunca tem os dois reis, entao ele
cai na fila por `MISSING_KING` -- e isso e o certo: metade de um tabuleiro nao e uma posicao.

**O sinal.** Para cada fronteira interna k/8 do recorte, numa janela de +-3% do lado em
volta dela, pergunta-se se **alguma** linha e escura (< 100 em cinza) em pelo menos 95% do
comprimento. Chamamos essa linha de *solida*. O tabuleiro esta dividido quando a fronteira
**central** e solida e nenhuma outra e.

Medido sobre os 1 522 recortes dos quatro livros de teste (21 308 fronteiras), aplicado ao
mesmo `board_rgb` que o leitor recebe: 17 eixos tem alguma fronteira solida, e a regra separa
os dois grupos sem nenhum caso no meio.

- 12 eixos com a central solida e so ela -- os 11 recortes divididos, conferidos a olho:
  *Meu Sistema* p. 27, 78, 83, 110 d1, 111 d0, 111 d1, 125, 126 d1 e 133 (verticais), p. 11
  (horizontal, tabuleiro vazio cortado) e *100 Finais* p. 24 (os dois eixos, quatro quartos).
- 5 eixos com uma fronteira **nao** central solida, e nenhum deles se divide no meio:
  *100 Finais* p. 32 e um tabuleiro **inteiro** com dois tracos de anotacao em 5/8 (delimitam
  a zona do quadrado do peao), e dividi-lo em quartos seria inventar quatro posicoes onde ha
  uma; *Meu Sistema* p. 77 e p. 112 sao divididos de verdade, mas o recorte saiu deslocado meia
  coluna e o traco deles cai em 5/8; *Meu Sistema* p. 194 e um recorte largo demais, cujo
  "traco" e a propria borda direita do tabuleiro.

E por isso que a regra exige a fronteira **central** e nao qualquer uma: a p. 32 prova que um
traco solido fora do meio tambem e anotacao de um tabuleiro inteiro. O preco e p. 77 e p. 112,
que continuam lidos como hoje -- o defeito ali e o recorte, nao a divisao.

**A casa vazia e a do proprio tabuleiro.** Apagar a outra parte pintando de branco tambem
funciona (medido: FEN identica nas 12 fronteiras), mas um bloco branco nao e o desenho de uma
casa vazia daquele livro, e e o recorte da parte que a fila de revisao mostra. Em vez disso,
a mediana pixel a pixel das 32 casas de cada cor elege o padrao da casa vazia -- a maioria das
casas de um diagrama esta vazia --, e o ladrilho usado e a casa **de verdade** mais parecida
com essa mediana, que sai nitida (a mediana borra, porque o passo da grade raramente e um
numero inteiro de pixels).
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from .config import BOARD_SIZE, CELL_SIZE

DARK_LEVEL = 100
"""Abaixo disto o pixel conta como escuro. O traco divisor e preto chapado; a hachura da
casa escura destes livros e um padrao de linhas finas, que nao enche uma coluna inteira."""

SOLID_COVERAGE = 0.95
"""Quanto do comprimento da linha precisa ser escuro para ela ser solida. Nao 1,0 porque a
ponta do traco encosta na moldura e sai antisserrilhada."""

BOUNDARY_WINDOW = 0.03
"""Metade da janela de busca em volta de cada fronteira, em fracao do lado. O traco nem sempre
cai no pixel exato de k/8: o recorte tem meio pixel de folga de cada lado."""


@dataclass(frozen=True)
class BoardPart:
    """Uma parte de um tabuleiro dividido, ja como um 8x8 inteiro.

    `board_rgb` tem o tamanho do tabuleiro todo: sao as casas das **outras** partes que vem
    vazias. Ler so o retangulo da parte daria um 4x8 que nao e um tabuleiro, e o modelo le
    casa a casa numa grade 8x8.
    """

    board_rgb: np.ndarray
    rows: tuple[int, int]
    """(primeira, ultima+1) fileira desta parte, em casas contadas do topo da imagem."""

    cols: tuple[int, int]
    """(primeira, ultima+1) coluna desta parte, em casas contadas da esquerda da imagem."""

    label: str
    """Onde a parte esta **na imagem**, nao no tabuleiro: a orientacao so e decidida depois,
    por parte, e num diagrama girado 180 graus a metade esquerda seria a das colunas e-h."""

    @property
    def warning(self) -> str:
        """O aviso que vai ao registro, para o dono saber que isto e meio tabuleiro."""
        return f"Tabuleiro dividido: esta leitura e a parte {self.label}, com as outras casas vazias."


def solid_boundaries(gray: np.ndarray, axis: int) -> set[int]:
    """Quais das 7 fronteiras internas k/8 tem uma linha solida, no eixo dado.

    `axis=0` percorre colunas (fronteira vertical), `axis=1` percorre fileiras.
    """
    dark = (gray < DARK_LEVEL).mean(axis=axis)
    size = len(dark)
    half = max(2, int(size * BOUNDARY_WINDOW))
    found = set()
    for k in range(1, 8):
        center = int(round(size * k / 8))
        if (dark[max(0, center - half) : center + half + 1] >= SOLID_COVERAGE).any():
            found.add(k)
    return found


def _empty_tiles(board: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """O desenho da casa vazia de cada paridade de cor, tirado do proprio tabuleiro."""
    tiles = []
    for parity in (0, 1):
        cells = [
            board[row * CELL_SIZE : (row + 1) * CELL_SIZE, col * CELL_SIZE : (col + 1) * CELL_SIZE]
            for row in range(8)
            for col in range(8)
            if (row + col) % 2 == parity
        ]
        median = np.median(np.stack(cells), axis=0)
        tiles.append(min(cells, key=lambda cell: float(np.abs(cell.astype(np.float64) - median).mean())))
    return tiles[0], tiles[1]


def _part(
    board: np.ndarray,
    tiles: tuple[np.ndarray, np.ndarray],
    rows: tuple[int, int],
    cols: tuple[int, int],
    label: str,
) -> BoardPart:
    image = board.copy()
    for row in range(8):
        for col in range(8):
            if rows[0] <= row < rows[1] and cols[0] <= col < cols[1]:
                continue
            image[row * CELL_SIZE : (row + 1) * CELL_SIZE, col * CELL_SIZE : (col + 1) * CELL_SIZE] = tiles[
                (row + col) % 2
            ]
    return BoardPart(board_rgb=image, rows=rows, cols=cols, label=label)


def split_divided_board(board_rgb: np.ndarray) -> list[BoardPart]:
    """As partes de um tabuleiro dividido, em ordem de leitura; vazio quando ele nao e dividido.

    A ordem e a de leitura da imagem -- de cima para baixo, da esquerda para a direita --, que
    e a mesma em que o livro imprime os fragmentos.
    """
    board = (
        cv2.resize(board_rgb, (BOARD_SIZE, BOARD_SIZE))
        if board_rgb.shape[:2] != (BOARD_SIZE, BOARD_SIZE)
        else board_rgb
    )
    gray = cv2.cvtColor(board, cv2.COLOR_RGB2GRAY) if board.ndim == 3 else board
    # `== {4}` e a regra inteira: a central solida, e nenhuma outra.
    vertical = solid_boundaries(gray, 0) == {4}
    horizontal = solid_boundaries(gray, 1) == {4}
    if not (vertical or horizontal):
        # A saida de 1 511 dos 1 522 recortes, e por isso antes de eleger a casa vazia: aquilo
        # e uma mediana sobre 32 casas, e nenhum tabuleiro inteiro precisa dela.
        return []

    tiles = _empty_tiles(board)
    if vertical and horizontal:
        return [
            _part(board, tiles, (0, 4), (0, 4), "de cima a esquerda"),
            _part(board, tiles, (0, 4), (4, 8), "de cima a direita"),
            _part(board, tiles, (4, 8), (0, 4), "de baixo a esquerda"),
            _part(board, tiles, (4, 8), (4, 8), "de baixo a direita"),
        ]
    if vertical:
        return [
            _part(board, tiles, (0, 8), (0, 4), "da esquerda"),
            _part(board, tiles, (0, 8), (4, 8), "da direita"),
        ]
    return [_part(board, tiles, (0, 4), (0, 8), "de cima"), _part(board, tiles, (4, 8), (0, 8), "de baixo")]


def part_bbox(bbox_pdf: tuple[float, float, float, float], part: BoardPart) -> tuple[float, float, float, float]:
    """A sub-caixa desta parte dentro da caixa do candidato, em pontos do PDF.

    E o que poe cada parte no lugar certo do texto da pagina: `page_order.diagram_text_offset`
    responde pela geometria, e duas partes com a caixa do tabuleiro inteiro cairiam as duas no
    mesmo ponto sem que nada dissesse qual vem antes.
    """
    x0, y0, x1, y1 = bbox_pdf
    width, height = (x1 - x0) / 8, (y1 - y0) / 8
    return (
        x0 + part.cols[0] * width,
        y0 + part.rows[0] * height,
        x0 + part.cols[1] * width,
        y0 + part.rows[1] * height,
    )
