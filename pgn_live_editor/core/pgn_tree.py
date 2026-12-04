"""A partida como arvore de **lances**, para o painel ao lado do editor.

Ha tres vistas da mesma estrutura, e cada uma responde a uma pergunta
diferente. Vale dizer qual e qual, porque a diferenca entre elas nao e de
enfeite:

- `move_tree.render_game_html` -- **como a partida sai.** Texto corrido, do
  jeito que vai para o arquivo.
- `outline` -- **quantas linhas existem e onde cada uma comeca.** Uma linha
  de jogo inteira por item, recolhivel. Serve para achar `B1.2` no livro.
- este modulo -- **onde cada lance esta.** Um item por lance, com as
  variantes penduradas no lance de que sao alternativa. E a vista que mostra
  variante dentro de variante sem precisar ler nada.

O rotulo das variantes e o `node_id` de cada lance vem de `tree_walk`, os
mesmos das outras vistas: e o que faz clicar aqui, clicar no preview e mover o
cursor no editor caírem todos no mesmo lance, com o mesmo nome.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field

from .parser import GameAST, MoveNode
from .tree_walk import Line, move_label

#: Quantos lances aparecem na previa de uma variante recolhida.
PREVIEW_MOVES = 6


@dataclass
class MoveItem:
    """Um lance da arvore, com as variantes que saem dele."""

    label: str
    san: str
    depth: int
    node_id: str
    start_index: int
    end_index: int
    #: `valid` | `fixed` | `review` | `error` -- a mesma classificacao do
    #: realce do editor, para que as duas contem a mesma historia.
    kind: str
    nags: str = ""
    #: Separados, e nao um texto so: o painel oferece colar comentario antes e
    #: depois do lance, e a dica de tela precisa poder dizer de que lado esta o
    #: que ja existe.
    comments_before: tuple[str, ...] = ()
    comments_after: tuple[str, ...] = ()
    variations: list[VariationItem] = field(default_factory=list)

    @property
    def title(self) -> str:
        return f"{self.label} {self.nags}".strip()

    @property
    def comment(self) -> str:
        """Tudo que o lance carrega, na ordem em que esta no texto."""
        return " ".join(part for part in (*self.comments_before, *self.comments_after) if part).strip()

    @property
    def comment_detail(self) -> str:
        """O mesmo, dizendo de que lado de cada lance cada trecho esta."""
        sides = (("Antes do lance", self.comments_before), ("Depois do lance", self.comments_after))
        return "\n".join(f"{name}: {' '.join(parts)}" for name, parts in sides if any(parts))


@dataclass
class VariationItem:
    """Uma variante inteira, pendurada no lance de que e alternativa."""

    label: str
    depth: int
    preview: str
    move_count: int
    start_index: int
    end_index: int
    moves: list[MoveItem] = field(default_factory=list)

    @property
    def title(self) -> str:
        return f"{self.label}) {self.preview}"

    @property
    def leading_comment(self) -> str:
        """A prosa com que a variante abre, se ela abrir com prosa.

        E o unico comentario que a linha recolhida pode mostrar sem mentir: o
        resto esta nos lances, que aparecem quando ela abre.
        """
        return " ".join(self.moves[0].comments_before) if self.moves else ""


def _kind_of(move: MoveNode) -> str:
    if not move.is_valid:
        return "error"
    if move.needs_review:
        return "review"
    if move.corrected_san:
        return "fixed"
    return "valid"


def build_pgn_tree(ast: GameAST) -> list[MoveItem]:
    """Os lances da linha principal, cada um com as suas variantes."""
    return _items_of(Line(ast.moves))


def _items_of(line: Line) -> list[MoveItem]:
    items = [
        MoveItem(
            # Numero em **todo** lance, e nao so no primeiro da linha: aqui
            # cada lance e uma linha da arvore, e `Nc6` sozinho numa linha
            # nao diz onde esta. Na previa de uma variante recolhida, que e
            # uma corrida horizontal, ele so atrapalharia -- ali vale a
            # regra oposta.
            label=move_label(move, force_number=True),
            san=move.display_san,
            depth=line.depth,
            node_id=line.node_id(move_index),
            start_index=move.start_index,
            end_index=move.end_index,
            kind=_kind_of(move),
            nags="".join(move.nags),
            comments_before=tuple(comment for comment in move.comments_before if comment),
            comments_after=tuple(comment for comment in move.comments_after if comment),
        )
        for move_index, move in enumerate(line.moves)
    ]
    for branch in line.branches():
        # A variante aparece sob o lance de que e alternativa, e nao sob o
        # lance em que a AST a guarda: quem procura a alternativa a `7.Qd2`
        # olha debaixo de `7.Qd2`. Depois do ultimo lance nao ha seguinte, e
        # o dono e o proprio ultimo.
        owner = items[min(branch.replaces, len(items) - 1)]
        owner.variations.append(
            VariationItem(
                label=branch.label,
                depth=branch.depth,
                preview=branch.preview(PREVIEW_MOVES),
                move_count=len(branch.moves),
                start_index=branch.moves[0].start_index,
                end_index=branch.moves[-1].end_index,
                moves=_items_of(branch),
            )
        )
    return items


def _every_move(items: Sequence[MoveItem]) -> Iterator[MoveItem]:
    """Cada lance da arvore, seguido das variantes que saem dele."""
    for item in items:
        yield item
        for variation in item.variations:
            yield from _every_move(variation.moves)


def find_move_at(items: Sequence[MoveItem], position: int) -> MoveItem | None:
    """O lance que contem `position`, o mais fundo deles.

    O mais fundo, e nao o primeiro: o span de um lance da linha principal
    nao envolve o das variantes dele, mas um erro de span num texto meio
    editado pode faze-lo -- e nesse caso a resposta util e a variante.
    """
    best: MoveItem | None = None
    for item in _every_move(items):
        if item.start_index <= position <= item.end_index and (best is None or item.depth > best.depth):
            best = item
    return best


def count_moves(items: Sequence[MoveItem]) -> int:
    """Lances da arvore inteira, variantes incluidas."""
    return sum(1 for _item in _every_move(items))


def count_variations(items: Sequence[MoveItem]) -> int:
    return sum(len(item.variations) for item in _every_move(items))
