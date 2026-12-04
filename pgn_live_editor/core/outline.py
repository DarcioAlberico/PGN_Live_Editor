"""Arvore indentada de variantes, com os rotulos que o livro usa.

O preview de PGN e uma parede de texto corrido. Numa partida com cinco
niveis de variante -- que e o normal num livro de repertorio -- achar "a
sub-variante depois de 13.Nd5" ali dentro custa mais do que ler a pagina
impressa, que era o que se queria evitar.

Este modulo produz a outra vista: uma **linha por linha de jogo**, indentada
pela profundidade, rotulada com a mesma convencao da Thinkers/Quality/
Everyman -- `A)`, `B)`, `C1)`, `B1.2)`. O rotulo e o ponto: o usuario le
`B1.2` no livro, procura `B1.2` na arvore e cai no texto bruto exato.

A correspondencia com o livro e literal. Num ponto de ramificacao com N
alternativas, o livro chama a **continuacao** de `A)` e as variantes de
`B)`, `C)`... -- e e assim que sao rotuladas aqui, e nao com a variante 0
virando `A)`. Sem isso, todo rotulo sairia deslocado de um em relacao a
pagina impressa, que e pior do que nao ter rotulo nenhum.

E quando o texto traz o rotulo que o livro imprimiu -- um comentario que e so
ele na cabeca da linha, `( {A2)} 10.Nxc6 bxc6 )` -- e esse que vale, nao o
contado por nivel. A contagem por nivel conta as variantes do PGN e o livro
conta as alternativas que ele rotulou, entao os dois divergem (`A2)` saia
como `D)`, L-09); quem le `A2` na pagina tem de achar `A2` aqui. Quem decide
e `tree_walk.book_label`, para que as tres vistas digam o mesmo rotulo.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .parser import GameAST
from .tree_walk import Line, move_label

#: Quantos lances aparecem na previa de cada linha.
PREVIEW_MOVES = 8


@dataclass
class OutlineLine:
    """Uma linha de jogo inteira: da ramificacao ate onde ela morre."""

    label: str
    depth: int
    #: O lance de onde esta linha se desprende (`8. Be3`), ou vazio na principal.
    anchor: str
    preview: str
    move_count: int
    #: Span no texto bruto -- clicar navega para ca.
    start_index: int
    end_index: int
    #: `node_id` do primeiro lance, para casar com as entradas de `move_tree`.
    node_id: str
    children: list[OutlineLine] = field(default_factory=list)

    @property
    def title(self) -> str:
        return f"{self.label})" if self.label else "Linha principal"


def build_outline(ast: GameAST) -> OutlineLine:
    """A linha principal como raiz, com as variantes penduradas nela.

    Rotulo e `node_id` vem de `tree_walk`, os mesmos de `pgn_tree` e
    `move_tree`: clicar na arvore e clicar no preview chegam ao mesmo lance.
    """
    return _outline_of(Line(ast.moves))


def _outline_of(line: Line) -> OutlineLine:
    moves = line.moves
    return OutlineLine(
        label=line.label,
        depth=line.depth,
        anchor=move_label(line.anchor, force_number=True) if line.anchor else "",
        preview=line.preview(PREVIEW_MOVES),
        move_count=len(moves),
        start_index=moves[0].start_index if moves else 0,
        end_index=moves[-1].end_index if moves else 0,
        # Linha vazia so a principal de uma partida sem lances.
        node_id=line.node_id(0) if moves else "",
        children=[_outline_of(branch) for branch in line.branches()],
    )


def flatten_outline(root: OutlineLine) -> list[OutlineLine]:
    """A arvore em ordem de leitura -- e a ordem em que o livro imprime."""
    flat: list[OutlineLine] = []

    def visit(line: OutlineLine):
        flat.append(line)
        for child in line.children:
            visit(child)

    visit(root)
    return flat


def render_outline_text(root: OutlineLine, indent: str = "    ") -> str:
    """A mesma arvore em texto, para copiar ou conferir ao lado da pagina."""
    rows: list[str] = []
    for line in flatten_outline(root):
        if not line.preview:
            continue
        head = f"{indent * line.depth}{line.title}"
        anchor = f" [após {line.anchor}]" if line.anchor else ""
        rows.append(f"{head}{anchor} {line.preview}".rstrip())
    return "\n".join(rows)
