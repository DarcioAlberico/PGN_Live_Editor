(
    """O diagrama em fonte de xadrez colado no texto atravessa a conversao do livro inteiro.

    15. Bxg7 Kxg7

    !"""
    """""#
    $t+ +t+ +%
    ...
    /(((((((()
    Analisar no Lichess

Para o conversor cada linha do desenho era prosa: o bloco saia em nove comentarios (`{$t+ +t+ +%}`), e
a posicao, que o parser le do bloco inteiro (`font_diagram`), se perdia. Aqui o bloco sai do texto
antes da conversao, com uma marca no lugar, e volta depois dela, quando os lances estao legiveis:

- a posicao e uma da linha principal: vira `{[#]}` no lance que leva a ela, a forma que todo programa
  de xadrez le como "mostrar o tabuleiro aqui";
- nao e: o bloco volta inteiro, e o parser avisa quais casas diferem. O engano e da leitura dos lances
  ou do livro, e em qualquer dos dois a posicao impressa e a pista.
"""
)

from __future__ import annotations

import re
from dataclasses import dataclass

from .diagram_merge import MERGE_LOOKBACK_PLIES, board_after
from .fen_tools import DIAGRAM_MARK
from .font_diagram import find_font_diagrams
from .game_splitter import split_games
from .parser import DIAGRAM_LOOKAHEAD_PLIES
from .text_block import BlockReader, TextBlock
from .text_ops import nag_end_of

#: Comentario de colchete protegido: nenhum passo da conversao o abre nem o junta a frase vizinha.
_STAND_IN_RE = re.compile(r"\s*\{\[#\] diagrama colado (\d+)\}\s*")
_ONLY_COMMENTS_RE = re.compile(r"(?:\s|\{[^{}]*\})*")


@dataclass(frozen=True)
class PastedDiagram:
    """O bloco como a pagina o trouxe, e a posicao que ele mostra."""

    block: str
    placement: str


@dataclass(frozen=True)
class PutBack:
    """O texto com os diagramas de volta: quantos viraram marca, e quantos ficaram inteiros."""

    text: str
    confirmed: int
    kept: int


@dataclass(frozen=True)
class _Reached:
    """Um lance da linha principal: onde ele acaba no texto, e a posicao depois dele."""

    end: int
    placement: str


def set_diagrams_aside(text: str) -> tuple[str, list[PastedDiagram]]:
    """O texto com uma marca, em paragrafo proprio, no lugar de cada diagrama."""
    pieces: list[str] = []
    aside: list[PastedDiagram] = []
    copied = 0
    for diagram in find_font_diagrams(text):
        pieces += [text[copied : diagram.start], f"\n\n\n{{[#] diagrama colado {len(aside)}}}\n\n\n"]
        aside.append(PastedDiagram(text[diagram.start : diagram.end].strip(), diagram.placement))
        copied = diagram.end
    pieces.append(text[copied:])
    return "".join(pieces), aside


def put_diagrams_back(text: str, aside: list[PastedDiagram], *, locale: str) -> PutBack:
    """Cada diagrama de volta: `{[#]}` se a partida o confirma, o bloco inteiro se nao."""
    if not aside:
        return PutBack(text, 0, 0)
    reader = BlockReader(locale)
    pieces: list[str] = []
    confirmed = 0
    for segment in split_games(text):
        block = TextBlock.of(text, segment)
        body, marks = _with_diagrams(block, aside, reader)
        pieces.append(block.head + body)
        confirmed += marks
    return PutBack("".join(pieces), confirmed, len(aside) - confirmed)


def _with_diagrams(block: TextBlock, aside: list[PastedDiagram], reader: BlockReader) -> tuple[str, int]:
    """O corpo da partida com os diagramas dela de volta, e quantos viraram marca."""
    stand_ins = list(_STAND_IN_RE.finditer(block.body))
    if not stand_ins:
        return block.body, 0
    line = _main_line(block, reader)
    #: Onde trocar, e pelo que. A marca que muda de lugar deixa so um espaco onde estava.
    edits: list[tuple[int, int, str]] = []
    confirmed = 0
    for found in stand_ins:
        diagram = aside[int(found[1])]
        move = _move_that_leads_to(diagram.placement, line, found.start())
        if move is None:
            edits.append((found.start(), found.end(), f"\n\n{diagram.block}\n\n"))
            continue
        confirmed += 1
        if _belongs_to(move, block.body, found.start()):
            edits.append((found.start(), found.end(), f" {DIAGRAM_MARK} "))
        else:
            edits += [(found.start(), found.end(), " "), (move.end, move.end, f" {DIAGRAM_MARK}")]
    body = block.body
    for start, end, new in sorted(edits, reverse=True):
        body = body[:start] + new + body[end:]
    return body, confirmed


def _main_line(block: TextBlock, reader: BlockReader) -> list[_Reached]:
    line: list[_Reached] = []
    for move in reader.read(block).game.moves:
        board = board_after(move)
        if board is not None:
            line.append(_Reached(nag_end_of(block.body, move), board.board_fen()))
    return line


def _move_that_leads_to(placement: str, line: list[_Reached], at: int) -> _Reached | None:
    """O lance mais perto de `at` que leva a posicao do diagrama.

    A pagina poe o diagrama ao lado do lance dele, e o texto copiado o traz alguns lances antes ou
    depois: a janela e a mesma que o parser e a juncao do diagrama de PDF usam.
    """
    played = sum(move.end <= at for move in line)
    window = line[max(0, played - MERGE_LOOKBACK_PLIES) : played + DIAGRAM_LOOKAHEAD_PLIES]
    same = [move for move in window if move.placement == placement]
    return min(same, key=lambda move: abs(at - move.end), default=None)


def _belongs_to(move: _Reached, body: str, at: int) -> bool:
    """Entre o lance e a marca so ha comentario: ela ja e dele, e fica na ordem da pagina."""
    return _ONLY_COMMENTS_RE.fullmatch(body, move.end, at) is not None
