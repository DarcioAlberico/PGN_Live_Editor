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

from ..core.recognition_record import (
    RULE_CASCADE,
    RULE_DOUBT,
    RULE_READ,
    RULE_REFUSED,
    RecognitionRecord,
    ReviewAction,
)
from ..core.review_queue import ReviewFilter, can_dismiss, can_restore, filter_records

_MARKS = {ReviewAction.PENDING: "⚠", ReviewAction.WAITING: "…"}
_STATES = {
    ReviewAction.PENDING: "Pendente",
    ReviewAction.WAITING: "Aguardando",
    ReviewAction.ACCEPTED: "Aceito",
    ReviewAction.REJECTED: "Dispensado",
    ReviewAction.COMMENTED: "Virou comentário",
    ReviewAction.IGNORED: "Ignorado",
}
_REASONS = {
    RULE_REFUSED: "Lance recusado",
    RULE_DOUBT: "Leitura incerta",
    RULE_CASCADE: "Depende da recusa anterior",
    RULE_READ: "Lido pelo programa",
}
_NONE = "—"
_COLUMN_WIDTHS = {0: 28, 3: 190}


class ReviewPanel(QWidget):
    record_selected_signal = Signal(object)
    accept_requested_signal = Signal(object)
    dismiss_requested_signal = Signal(object)
    restore_requested_signal = Signal(object)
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
        self.cmb_rule = self._combo(filters, "Motivo")
        self.cmb_altered = self._combo(filters, "Proposta")
        self.cmb_action = self._combo(filters, "Estado")
        self._fill_filters()
        self.reset_filters()
        self.lbl_count = QLabel("0 pendência(s)")
        filters.addWidget(self.lbl_count)
        layout.addLayout(filters)

        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(["", "Trecho", "Proposta", "Motivo", "Partida", "Página", "Estado"])
        for column, width in _COLUMN_WIDTHS.items():
            self.table.setColumnWidth(column, width)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.itemSelectionChanged.connect(self._on_selected)
        layout.addWidget(self.table, 1)

        actions = QHBoxLayout()
        self.btn_accept = QPushButton("Aceitar idênticos")
        self.btn_dismiss = QPushButton("Dispensar")
        self.btn_dismiss.setToolTip("Tira da fila os itens selecionados, sem mexer no texto. Ctrl+A seleciona todos.")
        self.btn_restore = QPushButton("Devolver à fila")
        self.btn_restore.setToolTip(
            'Desfaz o "Dispensar" dos itens selecionados. O estado "Dispensado" mostra quais são.'
        )
        self.btn_comment = QPushButton("Virar comentário")
        for button in (self.btn_accept, self.btn_dismiss, self.btn_restore, self.btn_comment):
            button.setEnabled(False)
            actions.addWidget(button)
        actions.addStretch()
        layout.addLayout(actions)
        self.btn_accept.clicked.connect(lambda: self.accept_requested_signal.emit(self.selected_records()))
        self.btn_dismiss.clicked.connect(lambda: self.dismiss_requested_signal.emit(self.selected_records()))
        self.btn_restore.clicked.connect(lambda: self.restore_requested_signal.emit(self.selected_records()))
        self.btn_comment.clicked.connect(lambda: self.comment_requested_signal.emit(self.selected_records()))

        for combo in self._filters():
            combo.currentIndexChanged.connect(self._rebuild_table)

    def _filters(self) -> tuple[QComboBox, ...]:
        return self.cmb_game, self.cmb_page, self.cmb_rule, self.cmb_altered, self.cmb_action

    @staticmethod
    def _combo(layout, label: str) -> QComboBox:
        combo = QComboBox()
        combo.setToolTip(label)
        layout.addWidget(combo)
        return combo

    @staticmethod
    def _fill(combo: QComboBox, options: list[tuple[str, object]], all_label: str, all_value: object = "all"):
        """Troca as opcoes sem perder a escolhida, nem quando nenhum item a tem mais."""
        chosen, label = combo.currentData(), combo.currentText()
        blocked = combo.blockSignals(True)
        combo.clear()
        combo.addItem(all_label, all_value)
        for text, value in options:
            combo.addItem(text, value)
        if chosen is not None and combo.findData(chosen) < 0:
            combo.addItem(label, chosen)
        combo.setCurrentIndex(max(0, combo.findData(chosen)) if chosen is not None else 0)
        combo.blockSignals(blocked)

    def _fill_filters(self) -> None:
        games = sorted({record.game for record in self.records if record.game is not None})
        pages = sorted({record.source.page for record in self.records if record.source.page is not None})
        rules = {record.rule_id for record in self.records}
        self._fill(self.cmb_game, [(f"Partida {game + 1}", game) for game in games], "Todas as partidas", None)
        self._fill(self.cmb_page, [(f"Página {page}", page) for page in pages], "Todas as páginas", None)
        self._fill(self.cmb_rule, sorted((_reason(rule), rule) for rule in rules), "Todos os motivos")
        self._fill(self.cmb_altered, [("Com proposta", "yes"), ("Sem proposta", "no")], "Com e sem proposta")
        self._fill(self.cmb_action, [(label, action.value) for action, label in _STATES.items()], "Todos os estados")

    def reset_filters(self) -> None:
        """Texto de outro livro: a partida e a pagina escolhidas eram do anterior."""
        for combo in self._filters():
            blocked = combo.blockSignals(True)
            combo.setCurrentIndex(combo.findData("pending") if combo is self.cmb_action else 0)
            combo.blockSignals(blocked)

    def set_records(self, records: list[RecognitionRecord]):
        self.records = records
        self._fill_filters()
        self._rebuild_table()

    def show_preparing(self) -> None:
        """O livro ainda esta sendo lido: fila vazia aqui nao quer dizer nada a revisar."""
        self.set_records([])
        self.lbl_count.setText("lendo o livro...")

    def _criteria(self) -> ReviewFilter:
        return ReviewFilter(
            game=self.cmb_game.currentData(),
            page=self.cmb_page.currentData(),
            rule=self.cmb_rule.currentData(),
            altered=self.cmb_altered.currentData(),
            action=self.cmb_action.currentData(),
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
            record.proposal if record.altered else _NONE,
            _reason(record.rule_id),
            str(record.game + 1) if record.game is not None else _NONE,
            f"p. {record.source.page}" if record.source.page is not None else _NONE,
            _STATES[record.action],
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
        self.btn_dismiss.setEnabled(any(can_dismiss(record) for record in selected))
        self.btn_restore.setEnabled(any(can_restore(record) for record in selected))
        self.btn_comment.setEnabled(enabled)


def _reason(rule_id: str) -> str:
    return _REASONS.get(rule_id, rule_id)
