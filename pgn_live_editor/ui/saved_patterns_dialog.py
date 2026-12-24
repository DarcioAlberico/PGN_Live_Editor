"""Os padroes de cabecalho que o projeto ja guarda: editar, ordenar e apagar um deles.

Ensinar um padrao parte de um exemplo selecionado (`header_pattern_dialog`). Aqui nao ha
exemplo: a lista mostra cada padrao gravado, e as linhas do escolhido se editam ao lado. A
ordem importa, porque o primeiro padrao que le um bloco fica com ele.

O dialogo trabalha sobre o JSON do projeto, e nao sobre os padroes lidos: o que nao da para
ler tambem aparece, com o motivo, e so sai se a pessoa o apagar ou corrigir.
"""

from __future__ import annotations

import copy
from collections.abc import Sequence

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..core.header_patterns import (
    HeaderPattern,
    HeaderPatternError,
    document_lines,
    pattern_from_json,
    scan_text,
)
from .header_pattern_dialog import COLOR_ERROR, REFRESH_DELAY_MS, PatternPreview, scan_summary

COL_PATTERN, COL_OPTIONAL = range(2)


def _read(payload: object) -> tuple[HeaderPattern | None, str]:
    """O padrao do JSON, ou o motivo de ele nao servir."""
    try:
        return pattern_from_json(payload), ""
    except HeaderPatternError as exc:
        return None, str(exc)


def _lines_of(payload: object) -> list[tuple[str, bool]]:
    """As linhas que dao para mostrar, mesmo de um padrao com erro."""
    raw = payload.get("linhas") if isinstance(payload, dict) else None
    lines: list[tuple[str, bool]] = []
    for entry in raw if isinstance(raw, list) else []:
        if isinstance(entry, dict):
            lines.append((str(entry.get("padrao", "")), bool(entry.get("opcional", False))))
        else:
            lines.append((str(entry), False))
    return lines


def _name_of(payload: object) -> str:
    name = payload.get("nome", "") if isinstance(payload, dict) else ""
    return name if isinstance(name, str) else ""


class SavedPatternsDialog(QDialog):
    """A lista dos padroes do projeto, as linhas do escolhido e a previa no livro inteiro."""

    #: O indice (contado de 0) da linha do documento que a pessoa quer ver no editor.
    line_requested = pyqtSignal(int)

    def __init__(self, payloads: Sequence[dict[str, object]], document_text: str, parent: QWidget | None = None):
        super().__init__(parent)
        self._saved = copy.deepcopy(list(payloads))
        self._payloads = copy.deepcopy(self._saved)
        self.document_text = document_text
        self.document_lines = document_lines(document_text)

        self.setWindowTitle("Padrões de cabeçalho do projeto")
        self.resize(960, 640)
        layout = QVBoxLayout(self)
        intro = QLabel(
            "O primeiro padrão da lista que lê um bloco fica com ele. Linha vazia sai do padrão. "
            "Gravar muda só o projeto; o texto muda na conversão de livro (Ctrl+Shift+L)."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        columns = QHBoxLayout()
        layout.addLayout(columns, 2)
        left = QVBoxLayout()
        columns.addLayout(left, 2)
        self.list_patterns = QListWidget()
        left.addWidget(self.list_patterns)
        left_buttons = QHBoxLayout()
        left.addLayout(left_buttons)
        self.btn_up = self._button("Subir", lambda: self.move_pattern(-1), left_buttons)
        self.btn_down = self._button("Descer", lambda: self.move_pattern(1), left_buttons)
        self.btn_delete = self._button("Apagar", self.delete_pattern, left_buttons)

        right = QVBoxLayout()
        columns.addLayout(right, 3)
        self.txt_name = QLineEdit()
        self.txt_name.setPlaceholderText("Nome do padrão (opcional)")
        right.addWidget(self.txt_name)
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Padrão", "Opcional"])
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        header = self.table.horizontalHeader()
        assert header is not None
        header.setSectionResizeMode(COL_PATTERN, QHeaderView.ResizeMode.Stretch)
        right.addWidget(self.table)
        self.btn_line = QPushButton("Nova linha")
        self.btn_line.setToolTip("Entra abaixo da linha escolhida")
        self.btn_line.clicked.connect(lambda: self.add_line())
        right.addWidget(self.btn_line)

        self.lbl_error = QLabel()
        self.lbl_error.setWordWrap(True)
        self.lbl_error.setStyleSheet(f"color: {COLOR_ERROR};")
        layout.addWidget(self.lbl_error)
        self.lbl_summary = QLabel()
        self.lbl_summary.setStyleSheet("font-weight: bold; padding-top: 6px;")
        layout.addWidget(self.lbl_summary)
        self.list_preview = PatternPreview()
        self.list_preview.line_requested.connect(self.line_requested)
        layout.addWidget(self.list_preview, 2)

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        ok_button = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        assert ok_button is not None
        self.ok_button: QPushButton = ok_button
        self.ok_button.setText("Gravar no projeto")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(REFRESH_DELAY_MS)
        self._timer.timeout.connect(self.refresh)
        self.list_patterns.currentRowChanged.connect(self._show_pattern)
        self.table.itemChanged.connect(self._store_edit)
        self.txt_name.textEdited.connect(self._store_edit)
        self._fill_list(0)

    def _button(self, text: str, action, layout: QHBoxLayout) -> QPushButton:
        button = QPushButton(text)
        button.clicked.connect(lambda: action())
        layout.addWidget(button)
        return button

    # ------------------------------------------------------------------
    # A lista
    # ------------------------------------------------------------------

    def _fill_list(self, row: int) -> None:
        """A lista refeita, com `row` escolhida (ou a ultima, se ela passou do fim)."""
        self.list_patterns.blockSignals(True)
        self.list_patterns.clear()
        for _payload in self._payloads:
            self.list_patterns.addItem(QListWidgetItem())
        row = min(row, len(self._payloads) - 1)
        self.list_patterns.setCurrentRow(row)
        self.list_patterns.blockSignals(False)
        self._show_pattern(row)
        self.refresh()

    def move_pattern(self, step: int) -> None:
        row = self.list_patterns.currentRow()
        target = row + step
        if row < 0 or not 0 <= target < len(self._payloads):
            return
        self._payloads[row], self._payloads[target] = self._payloads[target], self._payloads[row]
        self._fill_list(target)

    def delete_pattern(self) -> None:
        """Tira o padrao da lista; do projeto ele so sai ao gravar."""
        row = self.list_patterns.currentRow()
        if row >= 0:
            del self._payloads[row]
            self._fill_list(row)

    # ------------------------------------------------------------------
    # As linhas do padrao escolhido
    # ------------------------------------------------------------------

    def _show_pattern(self, row: int) -> None:
        chosen = row >= 0
        payload = self._payloads[row] if chosen else {}
        self.txt_name.setText(_name_of(payload))
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        for text, optional in _lines_of(payload):
            self._insert_line(self.table.rowCount(), text, optional)
        self.table.blockSignals(False)
        for widget in (self.txt_name, self.table, self.btn_line, self.btn_delete):
            widget.setEnabled(chosen)
        self.btn_up.setEnabled(row > 0)
        self.btn_down.setEnabled(chosen and row < len(self._payloads) - 1)

    def _insert_line(self, row: int, text: str, optional: bool) -> None:
        self.table.insertRow(row)
        self.table.setItem(row, COL_PATTERN, QTableWidgetItem(text))
        mark = QTableWidgetItem()
        mark.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
        mark.setCheckState(Qt.CheckState.Checked if optional else Qt.CheckState.Unchecked)
        self.table.setItem(row, COL_OPTIONAL, mark)

    def add_line(self, text: str = "", *, optional: bool = False) -> None:
        """Uma linha abaixo da escolhida (ou no fim), pronta para escrever."""
        current = self.table.currentRow()
        row = current + 1 if current >= 0 else self.table.rowCount()
        self.table.blockSignals(True)
        self._insert_line(row, text, optional)
        self.table.blockSignals(False)
        self.table.setCurrentCell(row, COL_PATTERN)
        self._store_edit()

    def _store_edit(self, *_args) -> None:
        """O que a pessoa escreveu vai para a lista; vazia, a linha fica fora do padrao."""
        lines: list[object] = []
        for row in range(self.table.rowCount()):
            text, mark = self.table.item(row, COL_PATTERN), self.table.item(row, COL_OPTIONAL)
            assert text is not None and mark is not None
            written = text.text().strip()
            if written:
                optional = mark.checkState() == Qt.CheckState.Checked
                lines.append({"padrao": written, "opcional": True} if optional else written)
        name = self.txt_name.text().strip()
        self._payloads[self.list_patterns.currentRow()] = {"nome": name, "linhas": lines} if name else {"linhas": lines}
        self._timer.start()

    # ------------------------------------------------------------------
    # A previa e o resultado
    # ------------------------------------------------------------------

    def refresh(self) -> None:
        """Os rotulos da lista, os erros e a previa com todos os padroes que dao para ler."""
        self._timer.stop()
        patterns: list[HeaderPattern] = []
        problems: list[str] = []
        blocked = False
        for row, payload in enumerate(self._payloads):
            pattern, problem = _read(payload)
            item = self.list_patterns.item(row)
            assert item is not None
            if pattern is None:
                item.setText(f"{row + 1}. {_name_of(payload) or 'padrão com erro'}")
                item.setForeground(QColor(COLOR_ERROR))
                problems.append(f"Padrão {row + 1}: {problem}")
                # O que ja estava com erro no projeto nao impede de mexer nos outros.
                blocked = blocked or payload not in self._saved
            else:
                item.setText(f"{row + 1}. {pattern.label}")
                item.setForeground(QColor())
                patterns.append(pattern)
            item.setToolTip(problem)
        self.lbl_error.setText("\n".join(problems))
        self.lbl_error.setVisible(bool(problems))
        self.ok_button.setEnabled(not blocked)
        scan = scan_text(self.document_text, patterns)
        self.lbl_summary.setText(scan_summary(scan))
        self.list_preview.show_scan(self.document_lines, scan)

    def payloads(self) -> list[dict[str, object]]:
        """O que o projeto passa a guardar."""
        return self._payloads

    def accept(self) -> None:
        self.refresh()
        if self.ok_button.isEnabled():
            super().accept()
