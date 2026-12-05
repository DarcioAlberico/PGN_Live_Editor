"""Prévia e escolha da ordem de colunas de uma página PDF."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
)

from ..core.pdf_columns import PdfGroup, order_columns


def _group_labels(groups: list[PdfGroup]) -> list[str]:
    """O rotulo de cada grupo, com a amostra do seu texto em uma linha.

    Faixa e coluna contam separado. Um titulo de largura total e lido antes das
    colunas, e numerado junto com elas tomava o numero 1: o usuario procurava a
    coluna da esquerda e achava "Coluna 2".
    """
    labels: list[str] = []
    bands = columns = 0
    for group in groups:
        sample = " ".join(word for block in group.blocks for word in block.text.split())[:100]
        if group.is_band:
            bands += 1
            labels.append(f"Faixa {bands}: {sample}")
        else:
            columns += 1
            labels.append(f"Coluna {columns}: {sample}")
    return labels


class PdfColumnsDialog(QDialog):
    def __init__(self, groups: list[PdfGroup], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Ordenar colunas do PDF")
        self.resize(520, 420)
        self.groups = groups
        layout = QVBoxLayout(self)
        layout.addWidget(
            QLabel("Arraste ou selecione uma coluna ou faixa e use os botões para definir a ordem de leitura:")
        )
        self.list = QListWidget()
        for index, label in enumerate(_group_labels(groups)):
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, index)
            self.list.addItem(item)
        self.list.setCurrentRow(0)
        layout.addWidget(self.list)
        up = QPushButton("Subir coluna")
        down = QPushButton("Descer coluna")
        up.clicked.connect(lambda: self._move(-1))
        down.clicked.connect(lambda: self._move(1))
        layout.addWidget(up)
        layout.addWidget(down)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _move(self, delta: int):
        row = self.list.currentRow()
        target = row + delta
        if not 0 <= target < self.list.count():
            return
        item = self.list.takeItem(row)
        self.list.insertItem(target, item)
        self.list.setCurrentRow(target)

    def ordered_text(self) -> str:
        # O item ja mudou de lugar na lista: a ordem de leitura vem do indice
        # original que o construtor guardou em `UserRole`, nao do rotulo.
        items = (self.list.item(row) for row in range(self.list.count()))
        order = [int(item.data(Qt.ItemDataRole.UserRole)) for item in items if item is not None]
        return order_columns(self.groups, order)
