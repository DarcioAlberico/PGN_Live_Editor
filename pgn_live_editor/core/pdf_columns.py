"""Deteccao e ordenacao deterministica de blocos de texto de PDF (SPEC v3 §7)."""

from __future__ import annotations

from dataclasses import dataclass

#: Fracao da largura a partir da qual um bloco deixa de ser coluna e vira faixa.
BAND_RATIO = 0.60
#: Calha minima entre duas colunas: a maior entre esta fracao da largura e o
#: piso em pontos. O piso existe porque 2 % de uma pagina estreita da menos do
#: que o recuo de um paragrafo, e todo recuo abriria coluna.
GUTTER_RATIO = 0.02
MIN_GUTTER_PT = 8.0


@dataclass(frozen=True)
class PdfTextBlock:
    text: str
    x: float
    y: float
    width: float = 0.0
    height: float = 0.0

    @property
    def right(self) -> float:
        return self.x + self.width

    @property
    def middle(self) -> float:
        """Centro vertical: e por ele que o bloco cai acima ou abaixo de uma faixa."""
        return self.y + self.height / 2.0


@dataclass
class PdfGroup:
    """Um grupo da ordem de leitura: ou uma coluna, ou uma faixa de largura total.

    So o detector sabe qual dos dois cada grupo e, porque e ele que compara a
    largura do bloco com a da pagina. Quem mostra a lista ao usuario precisa do
    fato, nao da medida: por isso ele viaja aqui, e a largura da pagina para na
    `detect_columns`.
    """

    blocks: list[PdfTextBlock]
    is_band: bool


def detect_columns(blocks: list[PdfTextBlock], *, page_width: float) -> list[PdfGroup]:
    """Agrupa os blocos da pagina em colunas, ja na ordem de leitura.

    `page_width` e a largura real da pagina (`page.rect.width`). Medir pelo
    bloco mais a direita erra justamente onde importa: numa A4 de duas colunas
    a calha tem ~20 pt, uma fracao generosa da largura adivinhada engole essa
    calha, e as duas colunas viram uma, lida em ziguezague (achado L-05).

    Bloco com `BAND_RATIO` da largura ou mais nao e coluna: e faixa (titulo,
    diagrama centrado, rodape). Faixa corta a pagina, porque coluna nenhuma
    atravessa um titulo. Entre dois cortes, blocos que se sobrepoem na
    horizontal -- ou que estao a menos de uma calha um do outro -- sao a mesma
    coluna. A ordem sai faixa a faixa: colunas da esquerda para a direita, cada
    uma de cima para baixo, depois o corte, e de novo.
    """
    band_width = page_width * BAND_RATIO
    gutter = max(MIN_GUTTER_PT, page_width * GUTTER_RATIO)
    # Ordenadas pelo centro vertical: e nessa ordem que as faixas cortam a pagina.
    bands = sorted((block for block in blocks if block.width >= band_width), key=lambda band: (band.middle, band.x))
    return _reading_order(_strips(blocks, bands, band_width), bands, gutter)


def _strips(blocks: list[PdfTextBlock], bands: list[PdfTextBlock], band_width: float) -> list[list[PdfTextBlock]]:
    """Os blocos de coluna repartidos pelas faixas: uma tira a mais que faixas.

    A tira de indice `i` esta logo acima da faixa `bands[i]`, e a ultima fica
    abaixo de todas. E essa correspondencia que `_reading_order` percorre.
    """
    cuts = [band.middle for band in bands]
    strips: list[list[PdfTextBlock]] = [[] for _ in range(len(cuts) + 1)]
    for block in blocks:
        if block.width < band_width:
            strips[sum(1 for cut in cuts if cut < block.middle)].append(block)
    return strips


def _reading_order(strips: list[list[PdfTextBlock]], bands: list[PdfTextBlock], gutter: float) -> list[PdfGroup]:
    """Cada tira virada em colunas, seguida da faixa que a fecha.

    Faixas seguidas, sem coluna entre elas, ficam no mesmo grupo: numa pagina de
    uma coluna cada paragrafo passa dos 60 % e e faixa -- ali o usuario tem uma
    faixa para ordenar, nao uma por paragrafo.
    """
    groups: list[PdfGroup] = []
    in_band_run = False
    for index, strip in enumerate(strips):
        columns = _columns(strip, gutter)
        if columns:
            groups.extend(PdfGroup(column, is_band=False) for column in columns)
            in_band_run = False
        if index < len(bands):
            if in_band_run:
                groups[-1].blocks.append(bands[index])
            else:
                groups.append(PdfGroup([bands[index]], is_band=True))
                in_band_run = True
    return groups


def _columns(blocks: list[PdfTextBlock], gutter: float) -> list[list[PdfTextBlock]]:
    """Os blocos de uma faixa vertical, agrupados por sobreposicao horizontal."""
    columns: list[list[PdfTextBlock]] = []
    right = 0.0
    for block in sorted(blocks, key=lambda item: item.x):
        if columns and block.x - right < gutter:
            columns[-1].append(block)
        else:
            columns.append([block])
        # Comecando coluna, `block.right` ja e o maior: a coluna nova abre
        # depois da calha, logo a direita de tudo que veio antes.
        right = max(right, block.right)
    return [sorted(column, key=lambda item: (item.y, item.x)) for column in columns]


def order_columns(groups: list[PdfGroup], order: list[int]) -> str:
    return "\n".join(block.text.strip() for index in order for block in groups[index].blocks if block.text.strip())
