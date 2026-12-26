"""A variante impressa depois do diagrama que e alternativa a um lance de antes dele.

O diagrama que os lances nao confirmam (`diagram_merge`) corta a partida em duas. No livro, a
linha que leva a ele acaba logo abaixo, e a variante seguinte volta a um lance de cima:

    17...a5! 18.Qb2 ( 18.b5!? cxb5 19.cxd5 b4 20.axb4 axb4 21.Na4 )
    [Event "PDF Diagram OCR"]
    ...
    [FEN "... a posicao depois do 21o lance ..."]
    21...Bxe5 22.dxe5 Nxd5 ( 18...axb4 19.axb4 Qe7 )

O 18 das brancas esta no bloco de cima. No de baixo nenhuma posicao joga `18...axb4`, e a
variante inteira era recusada, embora o livro a tenha escrito certa.

A prova de que ela e do bloco de cima e a leitura: posta no fim dele, a linha dela joga inteira,
a partir do lance que o numero impresso diz. Sem isso ela fica onde estava.
"""

from __future__ import annotations

from dataclasses import replace

from .diagram_text import DIAGRAM_TAG
from .game_splitter import split_games
from .parser import MOVE_TOKEN_TYPES
from .text_block import BlockReader, TextBlock, plays_where_the_book_says
from .tokenizer import Token

#: Quantos blocos acima a variante ainda pode ser. Medido no *Stonewall*: 40 voltam um bloco, 7
#: voltam dois, 2 tres e 2 quatro; sem limite, mais 4 iam parar 22 a 99 diagramas atras, por
#: coincidencia (`( 1.f4 e5 )` joga em toda partida que comeca do lance 1).
_MAX_BLOCKS_UP = 4


def return_variations_to_their_game(text: str, *, locale: str = "en") -> tuple[str, int]:
    """Devolve ao bloco de cima a variante que so joga la. O texto e quantas voltaram."""
    if f'[{DIAGRAM_TAG} "' not in text:
        return text, 0
    reader = BlockReader(locale)
    blocks: list[TextBlock] = []
    returned = 0
    for segment in split_games(text):
        block = TextBlock.of(text, segment)
        if block.continues and blocks and "(" in block.body:
            block, moved = _give_back(blocks, block, reader)
            returned += moved
        blocks.append(block)
    return "".join(block.head + block.body for block in blocks), returned


def _give_back(blocks: list[TextBlock], block: TextBlock, reader: BlockReader) -> tuple[TextBlock, int]:
    """`block` sem as variantes que voltaram, cada uma ja no fim do bloco de `blocks` que a joga."""
    body = block.body
    kept: list[str] = []
    cursor = moved = 0
    for start, end in _refused_variations(block, reader):
        if not _return(blocks, body[start:end], reader):
            continue
        kept.append(body[cursor:start].rstrip(" "))
        cursor = end
        moved += 1
    return replace(block, body="".join((*kept, body[cursor:]))), moved


def _return(blocks: list[TextBlock], variation: str, reader: BlockReader) -> bool:
    """Poe a variante no bloco mais perto que a joga, sem passar do comeco da partida do livro."""
    for index in range(len(blocks) - 1, max(-1, len(blocks) - 1 - _MAX_BLOCKS_UP), -1):
        candidate = _with_variation(blocks[index], variation)
        start = candidate.body.rindex(variation)
        if plays_where_the_book_says(reader.read(candidate).variation_at(start)):
            blocks[index] = candidate
            return True
        if not blocks[index].continues:
            break
    return False


def _with_variation(block: TextBlock, variation: str) -> TextBlock:
    body = block.body.rstrip()
    return replace(block, body=f"{body} {variation}{block.body[len(body) :]}")


def _refused_variations(block: TextBlock, reader: BlockReader) -> list[tuple[int, int]]:
    """Onde estao, no corpo, as variantes de fora cujo primeiro lance foi recusado."""
    reading = reader.read(block)
    refused = reading.refused
    return [
        (group[0].start_index, group[-1].end_index)
        for group in _outer_variations(reading.tokens)
        if _first_move(group) in refused
    ]


def _outer_variations(tokens: list[Token]) -> list[list[Token]]:
    """Os tokens de cada `( ... )` que nao esta dentro de outro, parenteses inclusive."""
    groups: list[list[Token]] = []
    depth = opened = 0
    for index, token in enumerate(tokens):
        if token.type == "VARIANT_OPEN":
            opened = index if depth == 0 else opened
            depth += 1
        elif token.type == "VARIANT_CLOSE" and depth:
            depth -= 1
            if depth == 0:
                groups.append(tokens[opened : index + 1])
    return groups


def _first_move(group: list[Token]) -> int | None:
    """Onde comeca o primeiro lance da variante; `None` se ela e so prosa."""
    return next((token.start_index for token in group if token.type in MOVE_TOKEN_TYPES), None)
