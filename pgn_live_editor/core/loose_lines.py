"""O trecho que o livro escreve depois do `)` e que continua a variante que acabou de fechar.

    ( 5...Bxf5 6.d4 exd4 7.Nxd4 Nxd4 8.Qxd4 {A posicao assusta. Por exemplo:} 8...c6 )
    8...Nf6 9.Bc4 c6 10.Bg5 h6 {com iniciativa forte.}

O `8...Nf6` e alternativa ao `8...c6` de dentro dos parenteses, mas ficou solto na linha de fora,
que esta no lance 5. La ele nao joga, e a leitura perdia o trecho inteiro.

Entre parenteses proprios ele e uma variante ao lado da outra, e o parser ja sabe achar o lugar
de uma variante que sai de dentro da anterior (Fase 103). Nenhuma palavra sai do texto nem muda
de lugar: entram so o `(` e o `)`.

A prova e a releitura: o trecho joga inteiro, do numero que o livro imprimiu, e o bloco fica com
menos lances recusados do que tinha. Sem isso ele fica como estava.
"""

from __future__ import annotations

import re
from dataclasses import replace

from .parser import Variation
from .text_block import (
    BlockReader,
    BlockReading,
    TextBlock,
    number_value,
    plays_where_the_book_says,
    ply_of,
    rewrite_blocks,
)
from .tokenizer import Token

#: Um `)` com lance numerado depois, com comentario ou avaliacao no meio ou sem. So o texto que o
#: tem e lido.
_AFTER_VARIATION_RE = re.compile(r"\)[^()\w{]*(?:\{[^}]*\}[^()\w{]*)*\d+\s*\.")


def enclose_loose_lines(text: str, *, locale: str = "en") -> tuple[str, int]:
    """Poe entre parenteses o trecho solto que so assim joga. O texto e quantos foram."""
    return rewrite_blocks(text, _AFTER_VARIATION_RE, _enclose_loose, locale=locale)


def _enclose_loose(
    block: TextBlock, reading: BlockReading, index: int, reader: BlockReader
) -> tuple[TextBlock, BlockReading] | None:
    """O bloco com o trecho solto do numero em `index` entre parenteses; `None` se ali nao ha um."""
    if not _starts_loose(reading, index):
        return None
    return enclose_run(block, reading, index, reader, len(reading.refused))


def enclose_run(
    block: TextBlock, reading: BlockReading, index: int, reader: BlockReader, refused: int
) -> tuple[TextBlock, BlockReading] | None:
    """O bloco com o trecho do numero em `index` entre parenteses, se a releitura o provar.

    A prova pede menos lances recusados que `refused`, os do texto antes de se mexer nele.
    """
    tokens = reading.tokens
    opening = tokens[index - 1 if tokens[index - 1].type == "COMMENT" else index].start_index
    end = _end_of_run(tokens, index, len(tokens))
    while end is not None:
        candidate = _enclosed(block, opening, tokens[end].end_index)
        after = reader.read(candidate)
        line = after.variation_at(opening)
        if plays_where_the_book_says(line):
            return (candidate, after) if len(after.refused) < refused else None
        # O que joga ate o lance recusado pode ser a variante, e o resto a volta a partida.
        end = _end_of_run(tokens, index, min(end, _first_refused(tokens, line)))
    return None


def _enclosed(block: TextBlock, opening: int, closing: int) -> TextBlock:
    body = block.body
    return replace(block, body=f"{body[:opening]}( {body[opening:closing]} ){body[closing:]}")


def _first_refused(tokens: list[Token], line: Variation | None) -> int:
    """O token do primeiro lance recusado da variante; zero se nao ha um."""
    refused = next((move.san_start_index for move in line or () if not move.is_valid), 0)
    # Os tokens sao os de antes, e o `( ` que entrou empurrou os lances dois caracteres.
    return next(at for at, token in enumerate(tokens) if token.start_index >= refused - 2)


def _starts_loose(reading: BlockReading, index: int) -> bool:
    """O numero em `index` abre, depois de um `)`, um lance que foi recusado?"""
    tokens = reading.tokens
    if not reading.refuses_after(index):
        return False
    before = index - 1
    while before >= 0 and tokens[before].type == "COMMENT":
        before -= 1
    return before >= 0 and tokens[before].type == "VARIANT_CLOSE"


def _end_of_run(tokens: list[Token], start: int, stop: int) -> int | None:
    """O ultimo token do trecho que comeca em `start`, antes de `stop`; `None` sem lance.

    Ele acaba no `)` da variante em que esta, no resultado, ou no numero que anda para tras: ali
    o livro voltou a partida. Depois do ultimo lance vao com ele os comentarios e as variantes; a
    variante de um lance anterior ao trecho, nao.
    """
    opened = number_value(tokens[start])
    reached = ply_of(tokens[start])
    depth = 0
    end = start
    for index in range(start, stop):
        token = tokens[index]
        if _ends_the_run(token, opened, reached, depth):
            break
        depth += {"VARIANT_OPEN": 1, "VARIANT_CLOSE": -1}.get(token.type, 0)
        if depth == 0 and token.type == "MOVE_NUMBER":
            reached = ply_of(token)
        elif depth == 0:
            end = index
    return end if end > start else None


def _ends_the_run(token: Token, opened: int, reached: int, depth: int) -> bool:
    if token.type == "MOVE_NUMBER":
        return number_value(token) < opened if depth else ply_of(token) < reached
    return token.type == "RESULT" or (token.type == "VARIANT_CLOSE" and depth == 0)
