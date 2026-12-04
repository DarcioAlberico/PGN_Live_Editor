"""A arvore de linhas de uma partida, percorrida num lugar so.

As tres vistas da partida -- `outline` (uma linha de jogo por item),
`pgn_tree` (um lance por item) e `move_tree` (a lista plana com que o
tabuleiro e o editor navegam) -- andam pela mesma arvore: a linha principal e,
em cada lance, as variantes guardadas nele. O que as tres tem de dizer igual
mora aqui: o endereco de cada lance (`node_id`), o rotulo de cada variante, a
ordem das irmas e o lance de que cada variante e alternativa. Se cada vista
tivesse o seu percurso, bastaria uma divergir para que clicar numa e clicar
na outra caissem em lances diferentes.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from .parser import MoveNode
from .text_ops import move_number_for

#: Alfabeto do primeiro nivel. Passando de `Z`, segue `AA`, `AB`...
_LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"

#: O rotulo que o livro imprime, quando o texto o trouxe: um comentario que e
#: so ele, na cabeca da linha -- `( {A2)} 10.Nxc6 bxc6 )`. A forma e a mesma
#: que `book_import.LABEL_RE` le na pagina (`A`, `A1`, `B1.2`), com o `)` que
#: o livro escreve exigido: sem ele, um `{A}` de prosa viraria rotulo.
_BOOK_LABEL_RE = re.compile(r"([A-Z]\d*(?:\.\d+)*)\)")


def book_label(moves: Sequence[MoveNode]) -> str:
    """O rotulo que o livro deu a esta linha, ou `""` quando o texto nao o traz.

    O contado por nivel localiza a linha na arvore, nada mais: ele conta as
    variantes do PGN, e o livro conta as alternativas que **ele** rotulou no
    ponto de ramificacao. Os dois divergem assim que o livro tem uma variante
    entre colchetes ou duas ramificacoes na mesma linha, e ai quem le `A2` na
    pagina procura `A2` na arvore e acha `D)` (L-09). Quando o livro trouxe o
    rotulo, ele ganha.
    """
    for comment in moves[0].comments_before if moves else ():
        match = _BOOK_LABEL_RE.fullmatch(comment.strip())
        if match:
            return match.group(1)
    return ""


def _letter(index: int) -> str:
    """0 -> A, 25 -> Z, 26 -> AA ... como as colunas de uma planilha, sem teto (L-09)."""
    letters = ""
    index += 1
    while index:
        index, remainder = divmod(index - 1, len(_LETTERS))
        letters = _LETTERS[remainder] + letters
    return letters


def child_label(parent: str, index: int) -> str:
    """`""`->`A`, `A`->`A1`, `A1`->`A1.1`, `A1.1`->`A1.1.1`."""
    if not parent:
        return _letter(index)
    if parent.isalpha():
        return f"{parent}{index + 1}"
    return f"{parent}.{index + 1}"


def move_label(move: MoveNode, force_number: bool) -> str:
    """`12... Be6`.

    O numero impresso vem sempre; o deduzido do tabuleiro, so com
    `force_number` -- quem chama sabe se o lance esta sozinho (uma linha da
    arvore, a ancora, o primeiro da previa) ou no meio de uma corrida, onde
    repetir `1. e4 1... c5 2. Nf3` gasta o dobro do espaco para dizer o mesmo.
    """
    number = move.number or (move_number_for(move) if force_number else None)
    return " ".join(part for part in (number, move.display_san) if part)


@dataclass
class Line:
    """Uma linha de jogo: a principal (`Line(ast.moves)`) ou uma variante."""

    moves: Sequence[MoveNode]
    #: Indices de lance e de variante alternados ate esta linha; `()` na principal.
    path: tuple[int, ...] = ()
    #: `A`, `B1`, `B1.2`...; vazio na principal.
    label: str = ""
    #: O lance da linha-mae em que a variante esta guardada.
    anchor: MoveNode | None = None
    #: Indice, na linha-mae, do lance de que a variante e alternativa. E o
    #: `anchor` quando ela parte da posicao antes dele; o lance seguinte quando
    #: parte da posicao depois (`Variation.anchor_after`): `7.Qd2 ( 7.Be2 )`
    #: fica guardada em `6...e6`, mas e alternativa a `7.Qd2`. Depois do ultimo
    #: lance da linha-mae, vale o comprimento dela.
    replaces: int = 0

    @property
    def depth(self) -> int:
        return len(self.path) // 2

    def node_id(self, move_index: int) -> str:
        """`0.3.1.2`: o endereco do lance, o mesmo nas tres vistas."""
        return ".".join(str(part) for part in (*self.path, move_index))

    def preview(self, limit: int) -> str:
        """Os primeiros `limit` lances, numerados so onde o leitor precisa."""
        shown = " ".join([move_label(move, force_number=index == 0) for index, move in enumerate(self.moves[:limit])])
        return f"{shown} …" if len(self.moves) > limit else shown

    def branches(self) -> list[Line]:
        """As variantes que saem desta linha, na ordem em que estao guardadas.

        O livro chama **esta** linha de `A)` no ponto de ramificacao, entao a
        primeira variante e `B)`, a segunda `C)` -- deslocadas de um, de
        proposito. E o contador corre pela linha inteira, nao por lance: duas
        ramificacoes na mesma linha nao podem gerar dois `B)`, ou o rotulo
        deixa de localizar, que e a unica coisa que ele serve para fazer.
        Variante vazia nao vira linha nem gasta rotulo, mas o indice dela
        continua contando no endereco das irmas.

        O rotulo do livro, quando o texto o traz, ganha do contado aqui -- mas
        so para a propria linha: a contagem das irmas segue pela posicao, para
        que a irma sem rotulo do livro continue tendo o que sempre teve.
        """
        branches: list[Line] = []
        for move_index, move in enumerate(self.moves):
            for variation_index, variation in enumerate(move.variations):
                if not variation:
                    continue
                branches.append(
                    Line(
                        moves=variation,
                        path=(*self.path, move_index, variation_index),
                        label=book_label(variation) or child_label(self.label, len(branches) + 1),
                        anchor=move,
                        replaces=move_index + 1 if variation.anchor_after else move_index,
                    )
                )
        return branches
