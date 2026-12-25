"""Quanta certeza o programa tem da leitura de um lance.

A pergunta e uma, e dois lugares a fazem antes de deixar o texto do livro para
tras: o gesto "Converter para algebrica" (`text_ops`), que nao reescreve o
lance lido sem certeza, e a exportacao (`ui/controllers/export`), que avisa
dele antes de gravar. Enquanto a regra morava so no gesto, a exportacao
contava menos lances que ele: o gesto preservava a descritiva do livro e o
arquivo saia calado com o SAN que o programa inferiu. A cor do lance no editor
e na arvore (`move_kind`) faz a mesma pergunta.

Mora em `core/` e nao em `text_ops` porque nao e um gesto de edicao: e uma
pergunta sobre o lance analisado, e quem exporta precisa dela sem precisar de
texto nem de `TextEdit`.
"""

from __future__ import annotations

from .parser import MoveNode

#: Como o parser marca a leitura que ele **inferiu** da partida, em vez de
#: le-la do que esta escrito: o conserto pela continuacao
#: (`parser._apply_contextual_reading`) e o desempate entre leituras
#: igualmente provaveis (`parser._break_tie_by_continuation`). As duas valem
#: `CONTINUATION_CONFIDENCE`, e o comentario dela no parser diz por que: "a
#: continuacao e evidencia forte, mas continua sendo inferencia".
_INFERRED_READING_MARKS = ("contexto", "continuação")


def read_with_doubt(move: MoveNode) -> bool:
    """O programa leu este lance com pouca confianca?

    Sao os dois casos que o proprio programa ja marca, e nenhum limiar novo
    entra aqui. `needs_review` e a correcao aplicada abaixo de
    `CONFIDENCE_AUTO_APPLY`, que fica amarela no editor. O outro e a leitura
    tirada da continuacao da partida: ali o SAN nao saiu do que esta escrito,
    saiu do que vem depois, e o parser a aplicou sem pedir revisao.
    """
    if move.needs_review:
        return True
    best = move.candidates[0] if move.candidates else None
    return best is not None and any(mark in best.source for mark in _INFERRED_READING_MARKS)


def move_kind(move: MoveNode) -> str:
    """A cor do lance no editor e na arvore: `error`, `review`, `fixed` ou `valid`.

    O lance lido sem certeza (`read_with_doubt`) fica amarelo, como "por conferir". O lido pela
    continuacao saia verde, como correcao certa, mas o SAN dele nao saiu do que esta escrito:
    onde o livro diz `c3` a partida leva `f5`. Nos projetos da maquina eram 1 037 lances assim,
    contra 66 amarelos (Fase 97).
    """
    if not move.is_valid:
        return "error"
    if read_with_doubt(move):
        return "review"
    if move.corrected_san:
        return "fixed"
    return "valid"
