"""O lance que o livro cita no meio da frase, e de que o lance seguinte precisa.

    22.Qxd4 {is less dangerous in view of 22...Rxe2} 23.c5 Qe6!

O conversor poe a frase inteira entre chaves, com o `22...Rxe2` dentro. A linha fica sem ele: o
`23.c5` sai da posicao errada e e recusado, com tudo o que vem depois.

Aqui o lance sai do comentario, que se parte em dois a volta dele, e a linha fica completa.
Quando a frase fala de outra linha (`15...Nxc2+ {No caso de 15...Rxg5 segue} 16.Qxf4`), o
trecho ganha tambem parenteses proprios, como o trecho solto de `loose_lines`. Nenhuma palavra sai
do texto nem muda de lugar.

O numero e o primeiro filtro: contados os lances citados, a vez seguinte tem de ser a do lance que
vem depois do comentario. A prova e a releitura: os citados e esse lance jogam, e o bloco fica com
menos lances recusados e mais lances jogados. Sem isso o comentario fica como estava.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import replace

from .loose_lines import enclose_run
from .parser import MOVE_TOKEN_TYPES
from .text_block import BlockReader, BlockReading, TextBlock, ply_of, rewrite_blocks
from .tokenizer import Token

#: Um comentario com numero de lance dentro, e outro numero de lance depois dele, com outros comentarios
#: no meio ou sem.
_CITED_RE = re.compile(r"\d\s*\.[^{}]*\}[^(){}\w]*(?:\{[^{}]*\}[^(){}\w]*)*\d+\s*\.")
_CITED_TYPES = MOVE_TOKEN_TYPES | {"MOVE_NUMBER", "NAG"}


def free_buried_moves(text: str, *, locale: str = "en") -> tuple[str, int]:
    """Tira do comentario o lance de que o seguinte precisa. O texto e quantos trechos foram."""
    return rewrite_blocks(text, _CITED_RE, _free_before, locale=locale)


def _free_before(
    block: TextBlock, reading: BlockReading, index: int, reader: BlockReader
) -> tuple[TextBlock, BlockReading] | None:
    """O bloco com o lance que faltava antes do numero em `index`, se a releitura o provar."""
    for comment, start, end, cited in _citations_before(block, reading, index, reader):
        inline, at = _without_braces(block, comment, start, end)
        after = reader.read(inline)
        number = next(i for i, token in enumerate(after.tokens) if token.start_index >= at)
        # A linha que ja tem esse lance le o trecho como citacao, sem recusa: so os parenteses o jogam.
        found = [(inline, after), enclose_run(inline, after, number, reader, len(reading.refused))]
        proved = [
            pair for pair in found if pair and _improves(pair[1], reading) and _plays_from(pair[1], at, cited + 1)
        ]
        if proved:
            return min(proved, key=lambda pair: (len(pair[1].refused), -pair[1].played))
    return None


def _citations_before(
    block: TextBlock, reading: BlockReading, index: int, reader: BlockReader
) -> Iterator[tuple[Token, int, int, int]]:
    """O comentario, e onde nele comecam e acabam os lances que levam ao numero em `index`; e quantos sao.

    O comentario mais perto primeiro; dentro dele, a citacao mais perto, e dela a mais comprida.
    """
    if not _may_miss_a_move(reading, index):
        return
    wanted = ply_of(reading.tokens[index])
    for comment in _comments_before(reading.tokens, index):
        offset = comment.start_index + 1
        for run in reversed(_runs(reader.tokens_of(block.body[offset : comment.end_index - 1]))):
            for first, token in enumerate(run):
                cited = _moves(run[first:])
                if token.type == "MOVE_NUMBER" and ply_of(token) + cited == wanted:
                    yield comment, offset + token.start_index, offset + run[-1].end_index, cited


def _improves(after: BlockReading, before: BlockReading) -> bool:
    """Menos recusas e mais lances jogados: so uma das duas pode vir de um trecho que virou citacao."""
    return len(after.refused) < len(before.refused) and after.played > before.played


def _comments_before(tokens: list[Token], index: int) -> Iterator[Token]:
    """Os comentarios entre o lance de antes e o numero em `index`, do ultimo para o primeiro."""
    for token in reversed(tokens[:index]):
        if token.type == "COMMENT":
            yield token
        elif token.type != "NAG":
            return


def _may_miss_a_move(reading: BlockReading, index: int) -> bool:
    """O token em `index` e um numero, e ha lance recusado dali em diante?

    O recusado nem sempre e o primeiro: `2.Kg7` joga com e sem o `1...Kd4` que falta, e so o
    `2...Ke5` seguinte mostra a falta.
    """
    token = reading.tokens[index]
    return token.type == "MOVE_NUMBER" and max(reading.refused, default=-1) > token.start_index


def _runs(tokens: list[Token]) -> list[list[Token]]:
    """Os lances que a frase cita seguidos, sem palavra no meio: `1...Bb5? 2.Bb4+!`."""
    runs: list[list[Token]] = [[]]
    for token in tokens:
        if token.type in _CITED_TYPES:
            runs[-1].append(token)
        elif runs[-1]:
            runs.append([])
    return [run for run in runs if run]


def _without_braces(block: TextBlock, comment: Token, start: int, end: int) -> tuple[TextBlock, int]:
    """O bloco com o trecho fora do comentario, e onde o trecho ficou."""
    body = block.body
    before = _comment(body[comment.start_index + 1 : start])
    after = _comment(body[end : comment.end_index - 1])
    head = body[: comment.start_index] + (f"{before} " if before else "")
    tail = (f" {after}" if after else "") + body[comment.end_index :]
    return replace(block, body=head + body[start:end] + tail), len(head)


def _comment(words: str) -> str:
    return f"{{{words.strip()}}}" if words.strip() else ""


def _plays_from(reading: BlockReading, start: int, count: int) -> bool:
    """Os `count` lances escritos a partir de `start` jogam?"""
    printed = [t.start_index for t in reading.tokens if t.start_index >= start and t.type in MOVE_TOKEN_TYPES]
    played = {move.san_start_index for move in reading.moves if move.is_valid}
    return played.issuperset(printed[:count])


def _moves(tokens: list[Token]) -> int:
    return sum(token.type in MOVE_TOKEN_TYPES for token in tokens)
