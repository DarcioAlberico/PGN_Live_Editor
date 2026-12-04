"""Auxiliares finos de Qt -- por um defeito concreto, ou por uma regra que dois
paineis escreviam cada um do seu jeito."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from PyQt6.QtCore import QObject, QTimer
from PyQt6.QtWidgets import QTableView, QTreeWidgetItem


def single_shot(owner: QObject, msec: int, slot: Callable[[], None]) -> QTimer:
    """Um disparo unico que **morre junto com `owner`**.

    `QTimer.singleShot` estatico nao tem dono: ele guarda o metodo ligado e
    dispara mesmo que o objeto ja tenha sido destruido do lado C++. Com um
    `QMainWindow` fechado no meio, isso nao levanta excecao -- corrompe a
    memoria do processo e derruba tudo, longe da causa. (O PyQt6 tambem nao
    oferece a sobrecarga com objeto de contexto que o Qt/C++ tem.)

    Um `QTimer` com pai e destruido com o pai, e o disparo simplesmente nao
    acontece, que e o que se queria.
    """
    timer = QTimer(owner)
    timer.setSingleShot(True)
    timer.timeout.connect(slot)
    timer.start(msec)
    return timer


def span_at(item: QTreeWidgetItem, role: int) -> tuple[int, int] | None:
    """O trecho `(inicio, fim)` guardado em `item`, ou `None` se ele nao aponta nada.

    Um item sem trecho (`None`) e um que cobre zero caractere sao a mesma coisa
    para quem clica: nao ha o que selecionar no editor. A regra estava escrita
    nos dois paineis de arvore, e e ela, nao o `item.data`, que precisa de nome.

    O item pode guardar mais do que o par -- o painel da arvore de variantes poe
    a cor no terceiro campo. So os dois primeiros valem aqui.
    """
    span = item.data(0, role)
    if span and span[1] > span[0]:
        return int(span[0]), int(span[1])
    return None


def selected_row_item[T](table: QTableView, items: Sequence[T]) -> T | None:
    """O item de `items` na linha selecionada de `table`, ou `None`.

    Tres respostas diferentes viram `None`: tabela sem modelo de selecao (antes
    do primeiro `setModel`), nenhuma linha selecionada, e linha selecionada que
    ja nao existe na lista. A ultima e a que morde: a lista encolhe (um alerta
    aceito, uma regra removida) e a selecao do Qt fica apontando para fora dela.
    """
    model = table.selectionModel()
    rows = model.selectedRows() if model else []
    if not rows:
        return None
    index = rows[0].row()
    return items[index] if 0 <= index < len(items) else None
