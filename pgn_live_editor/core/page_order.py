"""Onde cada diagrama entra no texto da sua pagina.

No livro o diagrama vem **antes** dos lances que partem dele, e quase sempre no meio
da pagina. O texto cru de `page.get_text("text")` nao tem posicao nenhuma, entao o
reconhecimento integral escrevia a pagina inteira e so depois os blocos `[FEN ...]`
dos diagramas dela -- cada bloco abre uma partida nova, e os lances da pagina N eram
lidos a partir do diagrama da pagina N-1.

Medido nos quatro livros do `testes-livros/` (1.440 paginas, 1.525 diagramas): 19.377
lances davam `UNRECOGNIZED_MOVE` e o PGN exportado saia com 13.118 lances; com cada
diagrama no ponto dele, 15.628 e 17.672. O que sobra e de outros defeitos (lado a
jogar do diagrama, leitura dos lances), nao do lugar do diagrama na pagina.

Aqui moram as duas metades da correcao, as duas puras e sem PyMuPDF:

- `diagram_text_offset` decide, pela geometria da pagina, em que caractere do texto o
  diagrama entra. Quem tem a pagina aberta (`services/full_pdf_recognition_process.py`)
  chama isto e grava o numero no registro, em `text_offset`.
- `page_segments` fatia o texto nesses pontos, para o editor intercalar os blocos.
  Registro sem `text_offset` -- JSONL de outra versao, pagina lida por OCR, pagina sem
  texto, valor torto -- cai no fim da pagina, que e o comportamento de sempre.

O campo nao tem tipo garantido, como nenhum outro do registro (R-903): ele viaja em
JSON entre dois processos e volta do `.plez`.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..chess_diagram_ocr.provenance import divided_board_part
from ..chess_diagram_ocr.record_fields import as_bbox, as_optional_int

Record = Mapping[str, Any]

SAME_COLUMN_OVERLAP = 0.25
"""Quanto do bloco mais estreito a caixa do diagrama tem de cobrir para ser a coluna dele.

A regra de leitura e vertical, e so vale dentro de uma coluna: no `Meu Sistema` as duas
colunas da pagina ficam em `x` 36..203 e 215..389, e um paragrafo da direita nao diz nada
sobre um diagrama da esquerda. Comparar com o **mais estreito** dos dois e o que faz a
mesma conta servir para os dois formatos do acervo: um diagrama de 130 pt ao lado de um
paragrafo de 468 pt (`Hansen`, uma coluna) e uma legenda de 149 pt sob um diagrama de
140 pt (`Meu Sistema`, duas colunas) cobrem os seus 100%, e a coluna vizinha cobre 0.

O numero e o `MIN_AXIS_OVERLAP` do `chess_diagram_ocr/pdf_text.py`, que responde a esta
mesma pergunta para a legenda de um diagrama e foi medido em outro acervo. Ele vale aqui:
medido nos quatro livros, de 0,25 para baixo os 15.619/15.628 `UNRECOGNIZED_MOVE` ficam
no mesmo lugar, e de 0,25 para cima pioram -- 15.737 em 0,4 e 15.811 em 0,5. O que exige
0,25 e o paragrafo estreito e centrado sob um diagrama largo: na pagina 56 do `Stonewall`,
`This is White's most natural developing move.` cobre 48% do diagrama, e com 0,5 o
diagrama passava por cima dele e de `3...Nf6`.
"""

MARGIN_BAND = 0.07
"""Faixa do topo e do rodape onde mora cabecalho/rodape corrente. Nao opina sobre ordem.

Mesma faixa e mesmo numero do `chess_diagram_ocr/pdf_text.py`, pelo mesmo motivo de
sempre: o que mora ali nao e o corpo do texto. Aqui ele atrapalha de um jeito proprio --
**o cabecalho e o numero de pagina nao estao na ordem de leitura**. No `100 Finais` e no
`Stonewall` o numero de pagina e o *primeiro* bloco que o PDF entrega e mora no pe da
folha; no `Meu Sistema` o cabecalho e o penultimo e mora no topo. Fora da conta, o que
resta esta em ordem de leitura dentro de cada coluna, que e o que a regra assume.

Medido com a mesma regra e esta faixa desligada: 16.827 `UNRECOGNIZED_MOVE` nos quatro
livros contra 15.628 com ela, e nos dois livros cujo numero de pagina vem primeiro quase
todo diagrama muda de lugar (346 de 346 no `100 Finais`, 803 de 813 no `Stonewall`). A
pagina 50 do `100 Finais` e o caso tipico: sem a faixa, o diagrama ia para antes do
`4.Nd5??` que cria a posicao dele.
"""


@dataclass(frozen=True)
class TextBlock:
    """Um bloco de texto da pagina: onde ele esta, e quantos caracteres do texto ele vale.

    `bbox` vem no mesmo sistema de coordenadas do `bbox_pdf` do diagrama -- o da pagina
    **girada**, que e o de `page.rect` (S-129). `length` e o tamanho do trecho que o bloco
    contribui ao texto da pagina, na ordem em que `get_text("text")` os emite: e o que
    transforma "antes deste bloco" num indice de caractere.
    """

    bbox: tuple[float, float, float, float]
    length: int


@dataclass(frozen=True)
class PageText:
    """O texto de uma pagina como geometria: os blocos que o formam, e a folha em que estao.

    `length` e o tamanho do texto da pagina (`page.get_text("text")`), e os blocos tem de
    dar conta dele inteiro -- um indice so quer dizer algo se os blocos **sao** o texto.
    Quem monta isto e `services/full_pdf_recognition_process.py`; nao somando, nao ha
    posicao nenhuma, e e melhor um diagrama no fim da pagina do que um no meio de uma palavra.

    `box` e `page.rect`, de onde sai a faixa de margem.
    """

    blocks: tuple[TextBlock, ...]
    box: tuple[float, float, float, float]
    length: int


def _edges(bbox: object) -> tuple[float, float, float, float] | None:
    """A caixa pelo leitor comum da R-903, com os lados em ordem; None se nao ha caixa."""
    sides = as_bbox(bbox)
    if sides is None:
        return None
    x0, y0, x1, y1 = sides
    return min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)


def _same_column(block: tuple[float, float, float, float], diagram: tuple[float, float, float, float]) -> bool:
    """O bloco esta na coluna do diagrama, pela sobreposicao horizontal das duas caixas."""
    overlap = min(block[2], diagram[2]) - max(block[0], diagram[0])
    narrower = min(block[2] - block[0], diagram[2] - diagram[0])
    return narrower > 0.0 and overlap > narrower * SAME_COLUMN_OVERLAP


def _in_margin(block: tuple[float, float, float, float], box: tuple[float, float, float, float]) -> bool:
    """O bloco cabe inteiro na faixa de cabecalho/rodape corrente da folha."""
    height = box[3] - box[1]
    return height > 0.0 and (block[3] <= box[1] + height * MARGIN_BAND or block[1] >= box[3] - height * MARGIN_BAND)


def _body_edges(block: TextBlock, box: tuple[float, float, float, float]) -> tuple[float, float, float, float] | None:
    """A caixa do bloco quando ele esta na ordem de leitura; None quando nao esta.

    Fora da ordem estao o cabecalho corrente e o numero de pagina (`MARGIN_BAND`) e o
    bloco de caixa ilegivel. O que resta e corpo de texto, e e sobre ele que as duas
    regras de `diagram_text_offset` opinam -- a da coluna e a reserva por altura.
    """
    edges = _edges(block.bbox)
    return None if edges is None or _in_margin(edges, box) else edges


def _first_below(
    page: PageText,
    diagram: tuple[float, float, float, float],
    box: tuple[float, float, float, float],
    *,
    column_only: bool,
) -> tuple[int | None, bool]:
    """(Onde o diagrama entra, houve bloco que opinou?), pelos blocos que `column_only` escolhe.

    O ponto e o do **primeiro** bloco que comeca abaixo do topo do diagrama, na ordem em
    que o PDF os entrega; None quando nenhum deles comeca abaixo dele. `column_only`
    restringe a pergunta a coluna do diagrama (a regra de leitura); sem ele, responde a
    folha inteira so pela altura (a reserva).
    """
    found, offset, opined = None, 0, False
    for block in page.blocks:
        edges = _body_edges(block, box)
        if edges is not None and (not column_only or _same_column(edges, diagram)):
            opined = True
            if found is None and edges[1] >= diagram[1]:
                found = offset
        offset += block.length
    return found, opined


def diagram_text_offset(page: PageText, bbox: Sequence[float]) -> int | None:
    """O caractere do texto da pagina em que este diagrama entra; None quando nao da para saber.

    A regra de leitura e uma: o diagrama entra antes do **primeiro bloco que, na ordem em que
    o PDF os entrega, esta na coluna dele e comeca abaixo do topo dele**. Essa ordem e a de
    leitura para o corpo do texto -- coluna a coluna, de cima para baixo --, e por isso o
    diagrama no topo da coluna da direita vai depois da coluna da esquerda inteira, e nao
    para o inicio da pagina (pagina 28 do `Meu Sistema`).

    Quem esta fora dessa ordem e o cabecalho corrente e o numero de pagina, e e por isso que
    eles saem da conta (`MARGIN_BAND`): o numero de pagina mora no pe da folha e no `100
    Finais` e o **primeiro** bloco da lista, entao contado como texto ele estaria abaixo de
    todo diagrama e levaria cada um deles para antes do texto todo.

    Nenhum bloco abaixo e o fim da pagina.

    **Reserva por altura**: quando nenhum bloco esta na coluna do diagrama, vale so a
    altura -- o diagrama entra antes do primeiro bloco de corpo que comeca abaixo do topo
    dele, em qualquer coluna. Sem bloco na coluna nao ha coluna de que falar, e a altura e
    a unica informacao que a folha ainda da; o fim da pagina, que era a resposta aqui, nao
    e informacao nenhuma. Medido: dos 1.525 diagramas dos quatro livros, 15 ficavam sem
    posicao e 12 ganham uma por esta regra (os outros tres nao tem bloco de corpo nenhum:
    duas paginas so com o numero impresso e uma sem camada de texto). Oito dos doze sao
    a pagina de exercicio do `100 Finais`, onde o diagrama e largo e centrado e a legenda
    (`2.02 Brancas jogam.`) e estreita e encostada na margem esquerda: a reserva poe o
    diagrama **antes** da legenda, que e onde a pagina impressa o tem.

    None quando nenhum bloco de corpo existe (pagina sem camada de texto, pagina com so o
    numero impresso, caixa ilegivel, blocos que nao somam o texto): ai nao ha informacao
    nenhuma, e o campo nao e gravado -- o diagrama fica onde sempre ficou, no fim da pagina.
    """
    diagram = _edges(bbox)
    box = _edges(page.box)
    if diagram is None or box is None or sum(block.length for block in page.blocks) != page.length:
        return None
    # Com coluna conhecida e nenhum bloco dela abaixo, o diagrama esta embaixo do texto da
    # coluna: fim da pagina. A reserva nao entra ai -- ela e para quando a coluna se calou.
    in_column, has_column = _first_below(page, diagram, box, column_only=True)
    if has_column:
        return page.length if in_column is None else in_column
    by_height, has_body = _first_below(page, diagram, box, column_only=False)
    if not has_body:
        return None
    return page.length if by_height is None else by_height


def page_segments[R: Record](text: str, records: Sequence[R]) -> list[tuple[str, list[R]]]:
    """O texto da pagina fatiado nos pontos dos diagramas: (trecho, diagramas que vem depois).

    A ordem final e trecho, diagramas, trecho, diagramas... Trecho vazio e pedido do
    chamador para nao escrever nada ali -- um diagrama no topo da pagina abre a lista com
    um trecho vazio.

    Diagrama sem `text_offset` legivel, ou com um fora do texto, vai para o fim da pagina,
    na ordem em que chegou: e exatamente o que o reconhecimento integral sempre fez, e e o
    que um JSONL gravado antes deste campo continua tendo.

    O registro volta como entrou, sem copia nem conversao: quem chama guarda os dicionarios
    que recebeu do subprocesso, e e deles que o projeto fica.
    """
    placed: list[tuple[int | None, int, R]] = []
    for index, record in enumerate(records):
        offset = as_optional_int(record.get("text_offset"))
        placed.append((offset if offset is not None and 0 <= offset <= len(text) else None, index, record))
    # Ordem estavel: os sem lugar no fim, e empate mantem a ordem de deteccao na pagina.
    placed.sort(key=lambda item: (item[0] is None, item[0] or 0, item[1]))

    segments: list[tuple[str, list[R]]] = []
    cursor = 0
    for offset, _index, record in placed:
        stop = len(text) if offset is None else offset
        if segments and stop <= cursor:
            segments[-1][1].append(record)
            continue
        segments.append((text[cursor:stop].strip(), [record]))
        cursor = stop
    segments.append((text[cursor:].strip(), []))
    _give_each_body_its_part(segments)
    return segments


def _give_each_body_its_part[R: Record](segments: list[tuple[str, list[R]]]) -> None:
    """Cada grupo de diagramas olha o trecho que vem depois dele (`_named_part_last`)."""
    for here, after in zip(segments, segments[1:], strict=False):
        _named_part_last(here[1], after[0])


#: O primeiro lance numerado do trecho: ate ele o texto ainda esta dizendo de que diagrama fala.
_FIRST_MOVE_RE = re.compile(r"\d+\.\s*(?:\.\.\s*)?[KQRBNO]?[a-h]?[1-8]?x?[a-h][1-8]|\d+\.\s*O-O")
#: "a esquerda", "a direita" -- com crase ou sem, maiuscula ou nao: a parte que o texto nomeia.
_NAMED_SIDE_RE = re.compile(r"\b[àÀaA]\s+(esquerda|direita)\b")


def _named_part_last[R: Record](records: list[R], body: str) -> None:
    """Poe por ultimo a parte do tabuleiro dividido de que o trecho seguinte fala (Fase 63).

    O livro imprime **uma** legenda e **um** trecho de lances para as duas metades, e o trecho
    vira o corpo do ultimo diagrama escrito antes dele. Sem esta regra, era sempre a metade da
    direita. Decisao do dono (2026-12-11), "ler a legenda": vale a **ultima** metade nomeada
    ("a esquerda", "a direita") antes do primeiro lance numerado. A ultima, e nao a primeira:
    na p. 111 do *Meu Sistema* o texto diz "A direita segue Rh1... A esquerda nao e tao
    imediato... 1.Rxa5", e os lances sao da esquerda. Nos quatro livros de teste ha cinco
    tabuleiros divididos com lances (p. 78, 83, 110, 111 e 126), e a regra acerta os cinco;
    antes dela a p. 78 e a p. 111 davam os lances a metade errada.

    Sem nome, ou com um nome que nao aponta uma parte so (os quatro quartos tem duas "a
    esquerda"), a ordem fica como estava.
    """
    if len(records) < 2:
        return
    move = _FIRST_MOVE_RE.search(body)
    named = _NAMED_SIDE_RE.findall(body[: move.start()] if move else body)
    if not named:
        return
    side = named[-1].casefold()
    parts = [
        record for record in records if (divided_board_part(record.get("detection_warnings")) or "").endswith(side)
    ]
    if len(parts) != 1:
        return
    records.remove(parts[0])
    records.append(parts[0])
