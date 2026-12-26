"""Uma partida do texto convertido, lida como o editor a leria, para a conversao se conferir.

O conversor escreve o texto por regras; quem sabe se o lance joga e o parser. `diagram_return` e
`loose_lines` mudam o texto e so ficam com a mudanca que a releitura prova.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .diagram_text import DIAGRAM_TAG, ParseFlags, parse_flags
from .fen_tools import start_fen_of
from .game_splitter import GameSegment
from .issues import UNRECOGNIZED_MOVE
from .normalizer import LiveTextNormalizer
from .parser import GameAST, MoveNode, TolerantParser, Variation, iter_moves
from .tokenizer import PGNTokenizer, Token

#: Um lance so joga em qualquer lugar por acaso; dois, com o numero certo, ja dizem de onde sao.
_MIN_PLIES = 2


@dataclass(frozen=True)
class TextBlock:
    """Uma partida do texto: os lances dela, e o que o cabecalho diz da posicao inicial."""

    head: str
    body: str
    start_fen: str
    flags: ParseFlags
    continues: bool
    """Aberta por um diagrama, sem separador: a de cima pode ser a mesma partida do livro."""

    @classmethod
    def of(cls, text: str, segment: GameSegment) -> TextBlock:
        return cls(
            text[segment.start_offset : segment.raw_offset],
            text[segment.raw_offset : segment.end_offset],
            start_fen_of(segment.headers),
            parse_flags(segment.headers),
            DIAGRAM_TAG in segment.headers and segment.content_offset == segment.start_offset,
        )


@dataclass(frozen=True)
class BlockReading:
    """O que o parser leu num bloco. As posicoes sao as do corpo dele."""

    tokens: list[Token]
    game: GameAST

    @property
    def refused(self) -> set[int]:
        """Onde comeca cada lance recusado."""
        return {issue.raw_start for issue in self.game.issues if issue.code == UNRECOGNIZED_MOVE}

    def variation_at(self, start: int) -> Variation | None:
        """A variante cujo `(` esta em `start`; `None` se ela nao entrou na arvore."""
        variations = (variation for move in iter_moves(self.game.moves) for variation in move.variations)
        return next((variation for variation in variations if variation.span[0] == start), None)


class BlockReader:
    """Um parser so para todas as leituras: `parse` zera o estado dele."""

    def __init__(self, locale: str) -> None:
        self._normalizer = LiveTextNormalizer(locale=locale)
        self._tokenizer = PGNTokenizer()
        self._parser = TolerantParser(locale=locale)

    def read(self, block: TextBlock) -> BlockReading:
        tokens = self._tokenizer.tokenize(self._normalizer.normalize_with_mapping(block.body))
        return BlockReading(tokens, self._parser.parse(tokens, start_fen=block.start_fen, **block.flags))


def plays_where_the_book_says(line: Variation | None) -> bool:
    """A variante joga inteira, a partir do numero e da vez que o livro lhe deu?"""
    if line is None or len(line) < _MIN_PLIES:
        return False
    return all(move.is_valid for move in line) and _number_fits(line[0])


def _number_fits(move: MoveNode) -> bool:
    """O livro numera este lance, com o numero e a vez da posicao de onde ele sai?"""
    printed = re.match(r"\d+", move.number or "")
    return printed is not None and (int(printed[0]), "..." in (move.number or "")) == move.parent_move_identity()


def number_value(number: Token) -> int:
    """O `22` do numero de lance `22...`."""
    return int("".join(char for char in number.value if char.isdigit()))


def ply_of(number: Token) -> int:
    """O meio-lance que o numero anuncia: `22.` vem um antes de `22...`."""
    return 2 * number_value(number) + ("..." in number.value)
