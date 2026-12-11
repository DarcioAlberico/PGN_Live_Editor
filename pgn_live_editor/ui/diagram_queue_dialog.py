"""Fila de revisão persistente dos diagramas OCR."""

from __future__ import annotations

from typing import Literal

from PyQt6.QtCore import pyqtSignal as Signal
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from ..chess_diagram_ocr.provenance import ReviewReason, record_fen
from ..chess_diagram_ocr.semantics import side_source_label
from ..core.diagram_review import (
    apply_manual_fen,
    pending_only_for_side,
    record_key,
    record_review_reasons,
    set_review_state,
    side_decision_fen,
)
from .position_editor import PositionEditorDialog

#: `detection_warnings` esta aqui porque e onde o reconhecimento diz o que so ele sabe, e
#: nada mais na linha da fila conta: buscar "dividido" acha as partes de um tabuleiro
#: dividido (Fase 63), que entram na fila por `MISSING_KING` como qualquer posicao sem rei e
#: sem isto nao teriam como ser separadas delas.
_SEARCHED_FIELDS = (
    "pdf_path",
    "page",
    "diagram",
    "side_to_move",
    "side_source",
    "problems",
    "review",
    "detection_warnings",
)

#: A ordem que põe na frente o diagrama que o reconhecedor julgou pior.
ORDER_BY_CONFIDENCE = "confidence"

#: Os estados do filtro da fila que separam "não sei ler isto" de "não sei de quem é a vez"
#: (Fase 61): o pendente só pelo lado era 956 de 1 379 nos quatro livros de teste, e
#: misturado aos outros escondia os que pedem que se confira a leitura.
STATE_READING = "reading"
STATE_SIDE_ONLY = "side"


def _in_state(record: dict, state: str) -> bool:
    """O registro passa pelo filtro "Estado" da fila."""
    if state == "all":
        return True
    pending = str(record.get("review", "pending")) == "pending"
    if state == STATE_READING:
        return pending and not pending_only_for_side(record)
    if state == STATE_SIDE_ONLY:
        return pending_only_for_side(record)
    return str(record.get("review", "pending")) == state


def _side_label(record: dict) -> str:
    """O lado a jogar e de onde ele veio (R-504), como "b (da pergunta do livro)".

    A fila é para pessoa, então a procedência aparece por extenso
    (`semantics.side_source_label`). O valor cru -- `question`, `legality` -- é o que a tag
    `[DiagramOCRSide]` leva ao texto, e continua encontrável pela busca da fila (`_haystack`).
    """
    side = str(record.get("side_to_move", "?"))
    source = str(record.get("side_source", ""))
    return f"{side} ({side_source_label(source)})" if source else side


def _reason_labels(record: dict) -> list[str]:
    """Por que o diagrama pede revisão, pela política da R-505."""
    return [reason.label for reason in record_review_reasons(record)]


def _haystack(record: dict) -> str:
    """O texto em que a busca da fila procura, motivos e rótulo da procedência inclusive.

    A procedência entra duas vezes de propósito: `side_source` cru, porque é o que a tag
    `[DiagramOCRSide]` escreve no texto e o que um relatório cita, e o rótulo, porque é o que
    a linha da fila mostra. Buscar o que se está lendo tem de funcionar, e quem já buscava
    `question` não perde nada.
    """
    fields = [str(record.get(field, "")) for field in _SEARCHED_FIELDS]
    source = side_source_label(str(record.get("side_source", "")))
    return " ".join([*fields, source, *_reason_labels(record)]).casefold()


class DiagramQueueDialog(QDialog):
    page_requested_signal = Signal(int)
    fen_requested_signal = Signal(str)

    def __init__(self, records: list[dict], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Fila de revisão de diagramas")
        self.resize(760, 420)
        self.records = records
        layout = QVBoxLayout(self)
        filters = QHBoxLayout()
        filters.addWidget(QLabel("Estado:"))
        self.cmb_state = QComboBox()
        self.cmb_state.addItem("Pendentes de leitura", STATE_READING)
        self.cmb_state.addItem("Só lado a jogar", STATE_SIDE_ONLY)
        self.cmb_state.addItem("Pendentes", "pending")
        self.cmb_state.addItem("Todos", "all")
        self.cmb_state.currentIndexChanged.connect(self._refilter)
        filters.addWidget(self.cmb_state)
        filters.addWidget(QLabel("Motivo:"))
        self.cmb_reason = QComboBox()
        self.cmb_reason.addItem("Todos", None)
        for reason in ReviewReason:
            self.cmb_reason.addItem(reason.label, reason)
        self.cmb_reason.currentIndexChanged.connect(self._refilter)
        filters.addWidget(self.cmb_reason)
        filters.addWidget(QLabel("Confiança de:"))
        self.spn_confidence = self._confidence_box(0.0)
        filters.addWidget(self.spn_confidence)
        filters.addWidget(QLabel("até:"))
        # O teto e o que leva as duvidosas para a tela: o piso sozinho escondia justamente
        # as 101 partidas que o reconhecedor reprova.
        self.spn_confidence_max = self._confidence_box(100.0)
        filters.addWidget(self.spn_confidence_max)
        filters.addWidget(QLabel("Ordem:"))
        self.cmb_order = QComboBox()
        # A fila abre pela pior leitura: e para as duvidosas que ela existe. A ordem do
        # documento continua na caixa, para quem quiser percorrer o livro de ponta a ponta.
        self.cmb_order.addItem("menor confiança primeiro", ORDER_BY_CONFIDENCE)
        self.cmb_order.addItem("do documento", None)
        self.cmb_order.setToolTip("Com a menor primeiro, 'Revisar próximo' pega a mais duvidosa da lista.")
        self.cmb_order.currentIndexChanged.connect(self._refilter)
        filters.addWidget(self.cmb_order)
        self.txt_filter = QLineEdit()
        self.txt_filter.setPlaceholderText("Buscar PDF, página, diagrama, motivo ou problema…")
        self.txt_filter.textChanged.connect(self._refilter)
        filters.addWidget(self.txt_filter, 1)
        layout.addLayout(filters)
        self.table = QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(
            ("PDF", "Página", "Diagrama", "Confiança", "Lado", "Motivos", "Legal", "Problemas")
        )
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.doubleClicked.connect(lambda _index: self.review_selected())
        self.table.itemSelectionChanged.connect(self._update_side_buttons)
        layout.addWidget(self.table)

        # O lado chutado e a maior parte da fila (R-505): responde-se em lote, so nas linhas
        # em que ele e o unico motivo.
        side = QHBoxLayout()
        side.addWidget(QLabel("Só lado a jogar incerto, nas linhas selecionadas:"))
        hint = "Vale só para as selecionadas pendentes apenas pelo lado. Ctrl+A seleciona todas as visíveis."
        self.btn_side_assumed = QPushButton("Aceitar o lado assumido")
        self.btn_side_assumed.setToolTip(hint)
        self.btn_side_assumed.clicked.connect(lambda: self.decide_side(None))
        self.btn_side_black = QPushButton("Pretas jogam")
        self.btn_side_black.setToolTip(hint)
        self.btn_side_black.clicked.connect(lambda: self.decide_side("b"))
        side.addWidget(self.btn_side_assumed)
        side.addWidget(self.btn_side_black)
        side.addStretch()
        layout.addLayout(side)

        actions = QHBoxLayout()
        self.btn_review = QPushButton("Revisar selecionado")
        self.btn_review.clicked.connect(self.review_selected)
        self.btn_accept = QPushButton("Aceitar selecionado")
        self.btn_accept.clicked.connect(self.accept_selected)
        self.btn_reject = QPushButton("Rejeitar selecionado")
        self.btn_reject.clicked.connect(self.reject_selected)
        self.btn_ignore = QPushButton("Ignorar selecionado")
        self.btn_ignore.clicked.connect(self.ignore_selected)
        self.btn_copy = QPushButton("Copiar FEN")
        self.btn_copy.clicked.connect(self.copy_fen)
        self.btn_apply = QPushButton("Usar FEN na partida")
        self.btn_apply.setToolTip(
            "Põe esta posição como início da partida sob o cursor do editor. "
            "O bloco do próprio diagrama no texto já acompanha a revisão ao fechar a fila."
        )
        self.btn_apply.clicked.connect(self.apply_fen)
        self.btn_next = QPushButton("Revisar próximo")
        self.btn_next.clicked.connect(self.review_next)
        self.lbl_count = QLabel()
        actions.addWidget(self.btn_review)
        actions.addWidget(self.btn_accept)
        actions.addWidget(self.btn_reject)
        actions.addWidget(self.btn_ignore)
        actions.addWidget(self.btn_copy)
        actions.addWidget(self.btn_apply)
        actions.addWidget(self.btn_next)
        actions.addWidget(self.lbl_count)
        actions.addStretch()
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.reject)
        actions.addWidget(close)
        layout.addLayout(actions)
        self.refresh()

    def refresh(self):
        rows = self._visible_records()
        self.table.setRowCount(len(rows))
        for row, record in enumerate(rows):
            values = (
                str(record.get("pdf_path", "")),
                str(record.get("page", "")),
                str(record.get("diagram", "")),
                f"{float(record.get('min_confidence', 0)):.1%}",
                _side_label(record),
                ", ".join(_reason_labels(record)) or "nenhum",
                "sim" if record.get("is_legal") is True else "não" if record.get("is_legal") is False else "?",
                ", ".join(str(item) for item in record.get("problems", [])) or "nenhum",
            )
            for column, value in enumerate(values):
                self.table.setItem(row, column, QTableWidgetItem(value))
        self.table.resizeColumnsToContents()
        self.lbl_count.setText(f"{len(rows)} na lista; {self._pending_counts()}")
        self.btn_review.setEnabled(bool(rows))
        self.btn_accept.setEnabled(bool(rows))
        self.btn_reject.setEnabled(bool(rows))
        self.btn_ignore.setEnabled(bool(rows))
        self.btn_copy.setEnabled(bool(rows))
        self.btn_apply.setEnabled(bool(rows))
        self.btn_next.setEnabled(bool(rows))
        self._update_side_buttons()

    def _pending_counts(self) -> str:
        """As pendências da fila inteira, a leitura a parte do lado a jogar, qualquer que seja o filtro."""
        unique = {record_key(record): record for record in reversed(self.records)}.values()
        side = sum(pending_only_for_side(record) for record in unique)
        reading = sum(_in_state(record, STATE_READING) for record in unique)
        return f"{reading} pendente(s) de leitura, {side} só pelo lado a jogar"

    def _refilter(self):
        # A selecao e por linha: com outro filtro ela apontaria para outros diagramas.
        self.table.clearSelection()
        self.refresh()

    def _update_side_buttons(self):
        selected = self.table.selectionModel().hasSelection()
        self.btn_side_assumed.setEnabled(selected)
        self.btn_side_black.setEnabled(selected)

    def _confidence_box(self, value: float) -> QDoubleSpinBox:
        """Uma ponta da faixa de confiança, em por cento."""
        box = QDoubleSpinBox()
        box.setRange(0.0, 100.0)
        box.setValue(value)
        box.setSuffix("%")
        box.valueChanged.connect(self._refilter)
        return box

    def _visible_records(self) -> list[dict]:
        state = self.cmb_state.currentData()
        reason = self.cmb_reason.currentData()
        query = self.txt_filter.text().strip().casefold()
        band = (self.spn_confidence.value() / 100.0, self.spn_confidence_max.value() / 100.0)
        result = []
        seen = set()
        for record in self.records:
            key = record_key(record)
            if key in seen:
                continue
            seen.add(key)
            if not _in_state(record, state):
                continue
            if not band[0] <= float(record.get("min_confidence", 0.0)) <= band[1]:
                continue
            if reason is not None and reason not in record_review_reasons(record):
                continue
            if query and query not in _haystack(record):
                continue
            result.append(record)
        if self.cmb_order.currentData() == ORDER_BY_CONFIDENCE:
            # Ordenação estável: entre duas de mesma confiança vale a ordem do documento.
            result.sort(key=lambda record: float(record.get("min_confidence", 0.0)))
        return result

    def _selected_record(self) -> dict | None:
        row = self.table.currentRow()
        rows = self._visible_records()
        return rows[row] if 0 <= row < len(rows) else None

    def _selected_records(self) -> list[dict]:
        rows = self._visible_records()
        selection = self.table.selectionModel()
        selected_rows = selection.selectedRows() if selection is not None else []
        return [rows[index.row()] for index in selected_rows]

    def decide_side(self, side: Literal["b"] | None):
        """Responde a vez dos selecionados pendentes so pelo lado; `side` None aceita o da leitura.

        E decisao humana, gravada como a revisao manual (`apply_manual_fen`), e nao mexe em
        nenhum diagrama com outro motivo.
        """
        selected = self._selected_records()
        side_only = [record for record in selected if pending_only_for_side(record)]
        decided = [(record, fen) for record in side_only if (fen := side_decision_fen(record, side)) is not None]
        notes = []
        if len(selected) > len(side_only):
            notes.append(f"{len(selected) - len(side_only)} não estão pendentes só pelo lado e ficam como estão.")
        if len(side_only) > len(decided):
            notes.append(f"{len(side_only) - len(decided)} ficam como estão: as pretas não podem jogar nessa posição.")
        if not decided:
            QMessageBox.information(self, "Lado a jogar", "\n".join(["Nada a decidir.", *notes]))
            return
        question = "Aceitar o lado assumido" if side is None else "Decidir que as pretas jogam"
        choice = QMessageBox.question(
            self, "Lado a jogar", "\n\n".join([f"{question} em {len(decided)} diagrama(s)?", *notes])
        )
        if choice != QMessageBox.StandardButton.Yes:
            return
        for record, fen in decided:
            apply_manual_fen(record, fen)
        self._refilter()

    def review_selected(self):
        record = self._selected_record()
        if record is None:
            return
        self.page_requested_signal.emit(max(0, int(record.get("page", 1)) - 1))
        dialog = PositionEditorDialog.for_record(record, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        apply_manual_fen(record, dialog.reviewed_fen())
        self.refresh()

    def accept_selected(self):
        record = self._selected_record()
        if record is not None:
            set_review_state(self.records, record_key(record), "accepted")
            self.refresh()

    def reject_selected(self):
        record = self._selected_record()
        if record is not None:
            set_review_state(self.records, record_key(record), "rejected")
            self.refresh()

    def review_next(self):
        if self.table.rowCount():
            self.table.selectRow(0)
            self.review_selected()

    def copy_fen(self):
        record = self._selected_record()
        if record is not None:
            QGuiApplication.clipboard().setText(record_fen(record))

    def apply_fen(self):
        record = self._selected_record()
        if record is not None and record.get("fen"):
            self.fen_requested_signal.emit(record_fen(record))

    def ignore_selected(self):
        record = self._selected_record()
        if record is not None:
            set_review_state(self.records, record_key(record), "ignored")
            self.refresh()
