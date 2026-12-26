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

import re
from dataclasses import dataclass, replace

from .diagram_text import DIAGRAM_TAG, ParseFlags, parse_flags
from .fen_tools import start_fen_of
from .game_splitter import GameSegment, split_games
from .issues import UNRECOGNIZED_MOVE
from .normalizer import LiveTextNormalizer
from .parser import MOVE_TOKEN_TYPES, GameAST, MoveNode, TolerantParser, Variation, iter_moves
from .tokenizer import PGNTokenizer, Token

#: Um lance so joga em qualquer lugar por acaso; dois, com o numero certo, ja dizem de onde sao.
_MIN_PLIES = 2

#: Quantos blocos acima a variante ainda pode ser. Medido no *Stonewall*: 40 voltam um bloco, 7
#: voltam dois, 2 tres e 2 quatro; sem limite, mais 4 iam parar 22 a 99 diagramas atras, por
#: coincidencia (`( 1.f4 e5 )` joga em toda partida que comeca do lance 1).
_MAX_BLOCKS_UP = 4


@dataclass(frozen=True)
class _Block:
    """Uma partida do texto: os lances dela, e o que o cabecalho diz da posicao inicial."""

    head: str
    body: str
    start_fen: str
    flags: ParseFlags
    continues: bool
    """Aberta por um diagrama, sem separador: a de cima pode ser a mesma partida do livro."""

    @classmethod
    def of(cls, text: str, segment: GameSegment) -> _Block:
        return cls(
            text[segment.start_offset : segment.raw_offset],
            text[segment.raw_offset : segment.end_offset],
            start_fen_of(segment.headers),
            parse_flags(segment.headers),
            DIAGRAM_TAG in segment.headers and segment.content_offset == segment.start_offset,
        )


def return_variations_to_their_game(text: str, *, locale: str = "en") -> tuple[str, int]:
    """Devolve ao bloco de cima a variante que so joga la. O texto e quantas voltaram."""
    if f'[{DIAGRAM_TAG} "' not in text:
        return text, 0
    reader = _Reader(locale)
    blocks: list[_Block] = []
    returned = 0
    for segment in split_games(text):
        block = _Block.of(text, segment)
        if block.continues and blocks and "(" in block.body:
            block, moved = _give_back(blocks, block, reader)
            returned += moved
        blocks.append(block)
    return "".join(block.head + block.body for block in blocks), returned


def _give_back(blocks: list[_Block], block: _Block, reader: _Reader) -> tuple[_Block, int]:
    """`block` sem as variantes que voltaram, cada uma ja no fim do bloco de `blocks` que a joga."""
    body = block.body
    kept: list[str] = []
    cursor = moved = 0
    for start, end in reader.refused_variations(block):
        if not _return(blocks, body[start:end], reader):
            continue
        kept.append(body[cursor:start].rstrip(" "))
        cursor = end
        moved += 1
    return replace(block, body="".join((*kept, body[cursor:]))), moved


def _return(blocks: list[_Block], variation: str, reader: _Reader) -> bool:
    """Poe a variante no bloco mais perto que a joga, sem passar do comeco da partida do livro."""
    for index in range(len(blocks) - 1, max(-1, len(blocks) - 1 - _MAX_BLOCKS_UP), -1):
        candidate = _with_variation(blocks[index], variation)
        if reader.plays_at_the_end(candidate, variation):
            blocks[index] = candidate
            return True
        if not blocks[index].continues:
            break
    return False


def _with_variation(block: _Block, variation: str) -> _Block:
    body = block.body.rstrip()
    return replace(block, body=f"{body} {variation}{block.body[len(body) :]}")


class _Reader:
    """Le um bloco como o editor o leria."""

    def __init__(self, locale: str) -> None:
        self._normalizer = LiveTextNormalizer(locale=locale)
        self._tokenizer = PGNTokenizer()
        self._parser = TolerantParser(locale=locale)

    def _read(self, block: _Block) -> tuple[list[Token], GameAST]:
        tokens = self._tokenizer.tokenize(self._normalizer.normalize_with_mapping(block.body))
        return tokens, self._parser.parse(tokens, start_fen=block.start_fen, **block.flags)

    def refused_variations(self, block: _Block) -> list[tuple[int, int]]:
        """Onde estao, no corpo, as variantes de fora cujo primeiro lance foi recusado."""
        tokens, game = self._read(block)
        refused = {issue.raw_start for issue in game.issues if issue.code == UNRECOGNIZED_MOVE}
        return [
            (group[0].start_index, group[-1].end_index)
            for group in _outer_variations(tokens)
            if _first_move(group) in refused
        ]

    def plays_at_the_end(self, block: _Block, variation: str) -> bool:
        """No fim deste bloco a variante joga inteira, a partir do numero que o livro lhe deu?"""
        start = block.body.rindex(variation)
        _tokens, game = self._read(block)
        line = _variation_at(game, start)
        if line is None or len(line) < _MIN_PLIES:
            return False
        return all(move.is_valid for move in line) and _number_fits(line[0])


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


def _number_fits(move: MoveNode) -> bool:
    """O livro numera este lance, com o numero e a vez da posicao de onde ele sai?"""
    printed = re.match(r"\d+", move.number or "")
    return printed is not None and (int(printed[0]), "..." in (move.number or "")) == move.parent_move_identity()


def _variation_at(game: GameAST, start: int) -> Variation | None:
    variations = (variation for move in iter_moves(game.moves) for variation in move.variations)
    return next((variation for variation in variations if variation.span[0] == start), None)
