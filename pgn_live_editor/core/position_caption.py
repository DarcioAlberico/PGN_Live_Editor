"""A legenda `Posição após 28...Qc8` nomeia o lance que o diagrama **ja mostra jogado**.

Lido como lance, ele era jogado de novo na posicao do diagrama, onde nao e legal, e a partida
dali caia com ele. So a legenda, com maiuscula: na prosa corrida do *Stonewall*, `leads to a
quiet position after 23.Nxh4 Qxh4` e a linha seguindo dali.

A coluna estreita do *Meu Sistema* parte 11 das 37 legendas dele, em qualquer dos espacos
(`Posição após` / `28...Qc8`), e o lance na linha de baixo ficava longe da legenda. Por isso ela
volta a uma linha so antes de tudo (`whole_position_captions`).

Menos a que e seguida de uma alternativa ao lance dela: `Posição após / 27...Bxd5`, e embaixo
`As pretas dispunham de outros. Assim 27...Rxe6+`. O `27...Rxe6+` so e variante enquanto ha um
`27...` na linha; sem ele a alternativa virava a partida, e a partida, variante dela -- 66
recusas a mais so ali. Essa fica como a pagina a partiu, e o lance dela segue na linha.
"""

from __future__ import annotations

import re

#: `Posição após`, `Posição depois de`, `Position after`: o que vem antes do lance da legenda.
_CAPTION = r"\b(?:Position|Posi[cç][aã]o)\s+(?:after|ap[oó]s|depois\s+de)"

_PRINTED_CAPTION_RE = re.compile(_CAPTION + r"\s+(?=\d{1,3}(?:\.|…))")
_CAPTION_HEAD_RE = re.compile(_CAPTION + r":?\s*\Z")
_BLANK_LINE_RE = re.compile(r"\n\s*\n")
_MOVE_NUMBER_RE = re.compile(r"(?<![\w.])(\d{1,3})(\.\.\.|…|\.)(?=\s*[A-Za-z0-9])")


def whole_position_captions(text: str) -> str:
    """A legenda numa linha so, quando a coluna da pagina a partiu.

    Linha em branco no meio e outro paragrafo, e ali a legenda fica como esta.
    """

    def joined(caption: re.Match[str]) -> str:
        if _BLANK_LINE_RE.search(caption[0]) or _an_alternative_follows(text, caption.end()):
            return caption[0]
        return re.sub(r"\s+", " ", caption[0])

    return _PRINTED_CAPTION_RE.sub(joined, text)


def _an_alternative_follows(text: str, start: int) -> bool:
    """O numero seguinte ao do lance da legenda, que esta em `start`, e o mesmo meio-lance?"""
    plies = ((number[1], number[2] == ".") for number in _MOVE_NUMBER_RE.finditer(text, start))
    return next(plies, None) == next(plies, None)


def ends_in_a_position_caption(head: str) -> bool:
    """O lance que vem logo depois de `head` e o da legenda da posicao?"""
    return _CAPTION_HEAD_RE.search(head) is not None
