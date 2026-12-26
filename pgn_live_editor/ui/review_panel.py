"""Fila de revisão humana dos registros de reconhecimento."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtCore import pyqtSignal as Signal
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..core.recognition_record import RecognitionRecord, ReviewAction
from ..core.review_queue import ReviewFilter, filter_records

_MARKS = {ReviewAction.PENDING: "⚠", ReviewAction.WAITING: "…"}


class ReviewPanel(QWidget):
    record_selected_signal = Signal(object)
    accept_requested_signal = Signal(object)
    reject_rule_requested_signal = Signal(str)
    comment_requested_signal = Signal(object)

    def __init__(self):
        super().__init__()
        self.records: list[RecognitionRecord] = []
        self.visible_records: list[RecognitionRecord] = []
        # O que cada linha da tabela mostra, com o id do registro.
        self._rows: list[tuple[str, ...]] = []

        layout = QVBoxLayout(self)
        filters = QHBoxLayout()
        self.cmb_game = self._combo(filters, "Partida")
        self.cmb_page = self._combo(filters, "Página")
        self.cmb_confidence = self._combo(filters, "Confiança")
        self.cmb_type = self._combo(filters, "Tipo")
        self.cmb_altered = self._combo(filters, "Alterou")
        self.cmb_action = self._combo(filters, "Estado")
        self.lbl_count = QLabel("0 pendência(s)")
        filters.addWidget(self.lbl_count)
        layout.addLayout(filters)

        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(["", "Trecho", "Interpretação", "Confiança", "Regra", "Origem", "Estado"])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.itemSelectionChanged.connect(self._on_selected)
        layout.addWidget(self.table, 1)

        actions = QHBoxLayout()
        self.btn_accept = QPushButton("Aceitar idênticos")
        self.btn_reject_rule = QPushButton("Rejeitar regra")
        self.btn_comment = QPushButton("Virar comentário")
        for button in (self.btn_accept, self.btn_reject_rule, self.btn_comment):
            button.setEnabled(False)
            actions.addWidget(button)
        actions.addStretch()
        layout.addLayout(actions)
        self.btn_accept.clicked.connect(lambda: self.accept_requested_signal.emit(self.selected_records()))
        self.btn_reject_rule.clicked.connect(self._reject_rule)
        self.btn_comment.clicked.connect(lambda: self.comment_requested_signal.emit(self.selected_records()))

        for combo in (
            self.cmb_game,
            self.cmb_page,
            self.cmb_confidence,
            self.cmb_type,
            self.cmb_altered,
            self.cmb_action,
        ):
            combo.currentIndexChanged.connect(self._rebuild_table)

    @staticmethod
    def _combo(layout, label: str) -> QComboBox:
        combo = QComboBox()
        combo.setToolTip(label)
        layout.addWidget(combo)
        return combo

    @staticmethod
    def _fill(combo: QComboBox, values: list[str], all_label: str):
        combo.blockSignals(True)
        combo.clear()
        combo.addItem(all_label, "all")
        for value in values:
            combo.addItem(value, value)
        combo.blockSignals(False)

    def set_records(self, records: list[RecognitionRecord]):
        self.records = records
        games = sorted({str(record.game) for record in records if record.game is not None})
        pages = sorted({str(record.source.page) for record in records if record.source.page is not None})
        types = sorted({record.interpretation for record in records})
        self._fill(self.cmb_game, games, "Todas as partidas")
        self._fill(self.cmb_page, pages, "Todas as páginas")
        self._fill(self.cmb_confidence, ["high", "medium", "low"], "Todas as confianças")
        self._fill(self.cmb_type, types, "Todos os tipos")
        self._fill(self.cmb_altered, ["yes", "no"], "Alteração: todas")
        self._fill(self.cmb_action, [action.value for action in ReviewAction], "Todos os estados")
        # Calado: a tabela e montada uma vez, logo abaixo.
        blocked = self.cmb_action.blockSignals(True)
        self.cmb_action.setCurrentIndex(self.cmb_action.findData("pending"))
        self.cmb_action.blockSignals(blocked)
        self._rebuild_table()

    def show_preparing(self) -> None:
        """O livro ainda esta sendo lido: fila vazia aqui nao quer dizer nada a revisar."""
        self.set_records([])
        self.lbl_count.setText("lendo o livro...")

    def _criteria(self) -> ReviewFilter:
        def value(combo):
            value = combo.currentData()
            return value if value != "all" else None

        return ReviewFilter(
            game=int(value(self.cmb_game)) if value(self.cmb_game) is not None else None,
            page=int(value(self.cmb_page)) if value(self.cmb_page) is not None else None,
            confidence=value(self.cmb_confidence) or "all",
            interpretation=value(self.cmb_type) or "all",
            altered=value(self.cmb_altered) or "all",
            action=value(self.cmb_action) or "all",
        )

    def _rebuild_table(self):
        # A selecao segue o registro, nao a linha (U-15): depois de uma decisao
        # a lista muda, e a linha selecionada passaria a ser outro registro.
        selected_ids = {record.source_id for record in self.selected_records()} if self.visible_records else set()
        self.visible_records = filter_records(self.records, self._criteria())
        self.lbl_count.setText(f"{len(self.visible_records)} item(ns)")
        self._show_rows([self._row_of(record) for record in self.visible_records])
        self._reselect(selected_ids)
        self._update_buttons()

    @staticmethod
    def _row_of(record: RecognitionRecord) -> tuple[str, ...]:
        return (
            record.source_id,
            _MARKS.get(record.action, "✓"),
            record.raw_text,
            record.interpretation,
            record.confidence,
            record.rule_id,
            f"p. {record.source.page}" if record.source.page is not None else "texto",
            record.action.value,
        )

    def _show_rows(self, rows: list[tuple[str, ...]]) -> None:
        """Troca so as linhas que mudaram: a cada tecla a fila volta quase sempre igual."""
        self.table.setRowCount(len(rows))
        for row, values in enumerate(rows):
            if row < len(self._rows) and self._rows[row] == values:
                continue
            source_id, *cells = values
            for column, value in enumerate(cells):
                item = QTableWidgetItem(value)
                item.setData(Qt.ItemDataRole.UserRole, source_id)
                self.table.setItem(row, column, item)
        self._rows = rows

    def _reselect(self, source_ids: set[str]) -> None:
        model = self.table.selectionModel()
        if model is None:
            return
        blocked = model.blockSignals(True)
        try:
            self.table.clearSelection()
            for row, record in enumerate(self.visible_records):
                if record.source_id in source_ids:
                    self.table.selectRow(row)
        finally:
            model.blockSignals(blocked)

    def selected_records(self) -> list[RecognitionRecord]:
        ids = {
            str(self.table.item(index.row(), 0).data(Qt.ItemDataRole.UserRole))
            for index in self.table.selectionModel().selectedRows()
        }
        return [record for record in self.visible_records if record.source_id in ids]

    def _on_selected(self):
        selected = self.selected_records()
        if selected:
            self.record_selected_signal.emit(selected[0])
        self._update_buttons()

    def _update_buttons(self):
        selected = self.selected_records()
        enabled = bool(selected)
        self.btn_accept.setEnabled(enabled and all(record.altered and record.proposal for record in selected))
        self.btn_reject_rule.setEnabled(enabled and len({record.rule_id for record in selected}) == 1)
        self.btn_comment.setEnabled(enabled)

    def _reject_rule(self):
        selected = self.selected_records()
        if selected:
            self.reject_rule_requested_signal.emit(selected[0].rule_id)
