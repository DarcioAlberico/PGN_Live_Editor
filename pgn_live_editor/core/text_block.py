"""Uma partida do texto convertido, lida como o editor a leria, para a conversao se conferir.

O conversor escreve o texto por regras; quem sabe se o lance joga e o parser. `diagram_return`,
`buried_moves` e `loose_lines` mudam o texto e so ficam com a mudanca que a releitura prova.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol

from .diagram_text import DIAGRAM_TAG, ParseFlags, parse_flags
from .fen_tools import start_fen_of
from .game_splitter import GameSegment, split_games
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

    @property
    def moves(self) -> Iterable[MoveNode]:
        """Todos os lances, os das variantes inclusive."""
        return iter_moves(self.game.moves)

    @property
    def played(self) -> int:
        """Quantos lances jogam. O que o parser guarda como citacao nao e recusado, mas some daqui."""
        return sum(move.is_valid for move in self.moves)

    def refuses_after(self, index: int) -> bool:
        """O token em `index` e um numero, e o lance que ele numera foi recusado?"""
        if self.tokens[index].type != "MOVE_NUMBER" or index + 1 >= len(self.tokens):
            return False
        return self.tokens[index + 1].start_index in self.refused

    def variation_at(self, start: int) -> Variation | None:
        """A variante cujo `(` esta em `start`; `None` se ela nao entrou na arvore."""
        variations = (variation for move in self.moves for variation in move.variations)
        return next((variation for variation in variations if variation.span[0] == start), None)


class BlockReader:
    """Um parser so para todas as leituras: `parse` zera o estado dele."""

    def __init__(self, locale: str) -> None:
        self._normalizer = LiveTextNormalizer(locale=locale)
        self._tokenizer = PGNTokenizer()
        self._parser = TolerantParser(locale=locale)

    def tokens_of(self, text: str) -> list[Token]:
        return self._tokenizer.tokenize(self._normalizer.normalize_with_mapping(text))

    def read(self, block: TextBlock) -> BlockReading:
        tokens = self.tokens_of(block.body)
        return BlockReading(tokens, self._parser.parse(tokens, start_fen=block.start_fen, **block.flags))


class RewriteStep(Protocol):
    """Uma mudanca no bloco por causa do token em `index`; `None` se a releitura nao a prova."""

    def __call__(
        self, block: TextBlock, reading: BlockReading, index: int, reader: BlockReader, /
    ) -> tuple[TextBlock, BlockReading] | None: ...


def rewrite_blocks(text: str, worth: re.Pattern[str], step: RewriteStep, *, locale: str) -> tuple[str, int]:
    """O texto com `step` dado em cada token de cada partida, e quantas mudancas ele fez.

    So se le a partida em que `worth` aparece: a leitura e a parte cara.
    """
    if worth.search(text) is None:
        return text, 0
    reader = BlockReader(locale)
    done = [_rewritten(TextBlock.of(text, segment), worth, step, reader) for segment in split_games(text)]
    return "".join(block.head + block.body for block, _changes in done), sum(changes for _block, changes in done)


def _rewritten(
    block: TextBlock, worth: re.Pattern[str], step: RewriteStep, reader: BlockReader
) -> tuple[TextBlock, int]:
    """O bloco com as mudancas de `step`, da esquerda para a direita."""
    if worth.search(block.body) is None:
        return block, 0
    reading = reader.read(block)
    index = changes = 0
    while index < len(reading.tokens):
        found = step(block, reading, index, reader)
        if found is not None:
            # O texto que entrou comeca antes deste token, e a leitura segue de dentro dele.
            block, reading = found
            changes += 1
        index += 1
    return block, changes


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
