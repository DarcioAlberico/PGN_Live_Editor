"""A mudanca que um gesto faz nos registros de diagrama, pendurada no Ctrl+Z do texto.

O editor nao tem `QUndoStack`. Desfazer e o do proprio `QTextDocument`, e cada gesto entra
nele como um bloco de edicao so (`EditOperations.apply_operation`): o que nao e texto nao tem
como entrar ali, e e por isso que a decisao de revisao fica fora da pilha
(`PdfDiagramController._sync_blocks`).

A conversao de livro era o caso em que isso mentia. Ela muda os registros **no mesmo gesto**
em que reescreve o texto (`diagram_merge.apply_diagram_verdicts`), e o Ctrl+Z devolvia ao
texto o bloco pendente deixando o registro aceito: o diagrama nao voltava para a fila de
revisao, e o `.plez` salvo depois guardava um aceite que a pessoa acabara de desfazer.

A altura da pilha do texto (`availableUndoSteps()`) e o que liga as duas. O gesto fica anotado
com a altura em que ele entrou; a altura descer abaixo dela diz que o texto dele saiu, e subir
de volta, que o Ctrl+Y o trouxe. Um passo novo apaga o refazer do que estava desfeito, e com
ele a anotacao -- e o que o Qt faz com a pilha dele.
"""

from __future__ import annotations

import copy
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from PyQt6.QtGui import QTextDocument

Record = dict[str, Any]


@dataclass
class _Step:
    """Um passo da pilha do texto que tambem mudou os registros, com os dois estados deles."""

    height: int
    """A altura da pilha do texto com este passo aplicado. Abaixo dela ele esta desfeito."""
    before: list[Record]
    after: list[Record]
    applied: bool = True


class DiagramRecordUndo:
    """Desfaz e refaz com o texto a mudanca que um gesto fez nos registros de diagrama.

    `records` e consultada a cada uso, e nao guardada: trocar de projeto troca a lista inteira
    (`SessionController.switch_to`). A troca tambem zera a pilha do texto, e por isso quem
    monta isto liga `forget` ao `leaving` da sessao -- sem ele a altura cair a zero pareceria
    um Ctrl+Z, e os registros do projeto anterior entrariam no novo.
    """

    def __init__(self, document: QTextDocument, records: Callable[[], list[Record]]) -> None:
        self._document = document
        self._records = records
        self._steps: list[_Step] = []
        document.undoCommandAdded.connect(self._on_command_added)
        document.contentsChange.connect(self._on_contents_change)

    @contextmanager
    def tracking(self) -> Iterator[None]:
        """O gesto do `with` entra na pilha do texto levando consigo o que ele fizer nos registros.

        O estado de antes e copiado na entrada, antes de o gesto mexer em registro nenhum, e o
        de depois na saida. Gesto que nao chegou a mudar o texto nao e anotado: nao ha passo na
        pilha a que pendurar a mudanca, e pendura-la num passo anterior faria o Ctrl+Z daquele
        outro gesto mexer nos registros.
        """
        before, height = self._snapshot(), self._document.availableUndoSteps()
        yield
        if self._document.availableUndoSteps() > height:
            self._steps.append(_Step(self._document.availableUndoSteps(), before, self._snapshot()))

    def forget(self) -> None:
        """Outro projeto entrou: os registros anotados nao sao mais os que esta lista guarda."""
        self._steps.clear()

    # ------------------------------------------------------------------
    # A pilha do texto
    # ------------------------------------------------------------------

    def _on_command_added(self) -> None:
        """Um passo novo entrou na pilha: o que estava desfeito perdeu o refazer dele.

        O Qt corta o topo da pilha dele aqui, e o passo desfeito nunca mais volta. O sinal vem
        **antes** do `contentsChange` do mesmo passo, entao a altura nova ja nao pode ser lida
        como o Ctrl+Y do que acabou de ser cortado.
        """
        self._steps = [step for step in self._steps if step.applied]

    def _on_contents_change(self, _position: int, _removed: int, _added: int) -> None:
        """A altura da pilha mudou: cada passo anotado volta ao estado que ela diz que ele tem."""
        height = self._document.availableUndoSteps()
        for step in reversed(self._steps):
            if step.applied and height < step.height:
                self._restore(step.before)
                step.applied = False
        for step in self._steps:
            if not step.applied and height >= step.height:
                self._restore(step.after)
                step.applied = True

    def _snapshot(self) -> list[Record]:
        return copy.deepcopy(self._records())

    def _restore(self, records: list[Record]) -> None:
        # No lugar, como `diagram_review.upsert_record`: quem guardou a lista do projeto
        # (`PdfDiagramController.records`) continua vendo a mesma.
        self._records()[:] = copy.deepcopy(records)
