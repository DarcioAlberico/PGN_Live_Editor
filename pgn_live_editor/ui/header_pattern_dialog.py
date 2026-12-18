"""Ensinar o padrao de cabecalho do livro a partir de um exemplo (Fase 82, etapa 2).

A pessoa seleciona no editor o cabecalho de uma partida, e o dialogo mostra cada
linha impressa ao lado da linha do padrao que a sugestao propoe (`suggest_pattern`).
Ela corrige o padrao ali mesmo, e duas coisas respondem na hora:

- a coluna **Lê**, que diz o que cada linha do padrao le na linha impressa ao lado;
- a **previa no livro inteiro**: quantos blocos o padrao le, e os que quase casaram,
  com a linha que o padrao nao leu. Duplo clique leva o editor ate o bloco.

Nada muda no texto: o dialogo so grava o padrao no projeto. Quem o usa e a conversao
de livro (Ctrl+Shift+L), que e onde a pessoa ve o resultado antes de aplicar.
"""

from __future__ import annotations

from collections.abc import Sequence

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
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
    PatternLine,
    PatternMatch,
    document_lines,
    scan_text,
    suggest_pattern,
)

COL_PRINTED, COL_PATTERN, COL_OPTIONAL, COL_READS = range(4)

MODE_ADD = "somar"
MODE_REPLACE = "substituir"

#: Quantos itens a previa lista. A conta do resumo e a do livro inteiro; a lista
#: para aqui para o dialogo nao travar num livro de milhares de partidas.
PREVIEW_LIMIT = 400

#: Espera depois da ultima tecla antes de varrer o livro de novo.
REFRESH_DELAY_MS = 250

COLOR_ERROR = "#f07a7a"
COLOR_WARNING = "#f0c05a"
COLOR_MUTED = "#8a8f98"


def shown_headers(headers: dict[str, str]) -> str:
    return " · ".join(f"{tag}={value}" for tag, value in headers.items())


class HeaderPatternDialog(QDialog):
    """O padrao de cabecalho montado a partir do bloco de exemplo, com a previa no livro."""

    #: O indice (contado de 0) da linha do documento que a pessoa quer ver no editor.
    line_requested = pyqtSignal(int)

    def __init__(
        self,
        example_lines: Sequence[str],
        document_text: str,
        existing: Sequence[HeaderPattern] = (),
        parent: QWidget | None = None,
        *,
        example_start: int = 0,
    ):
        super().__init__(parent)
        self.example_lines = list(example_lines)
        #: A linha do documento onde o exemplo comeca: e ali que a previa confere se o
        #: padrao le o proprio exemplo.
        self.example_start = example_start
        self.document_text = document_text
        self.document_lines = document_lines(document_text)
        self.existing = list(existing)
        self._pattern: HeaderPattern | None = None
        self._bad_rows: list[int] = []

        self.setWindowTitle("Padrão de cabeçalho do livro")
        self.resize(960, 680)
        layout = QVBoxLayout(self)

        intro = QLabel(
            "Cada linha impressa do cabeçalho ganha uma linha do padrão, com as tags entre chaves: "
            "<b>{White} – {Black}</b>, <b>{Event}, {Site} {Date}</b>. O texto fora das chaves é fixo; "
            "<b>{_}</b> lê um trecho e o descarta, e uma linha do padrão vazia fica fora dele. "
            "Tags que leem só o que podem ser: {Date}, {Round}, {WhiteElo}, {BlackElo}, {ECO}, {Result}."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        form = QFormLayout()
        self.txt_name = QLineEdit()
        self.txt_name.setPlaceholderText("opcional, para achar o padrão depois")
        self.txt_name.textChanged.connect(self._schedule_refresh)
        form.addRow("Nome:", self.txt_name)
        self.cmb_mode = QComboBox()
        count = len(self.existing)
        self.cmb_mode.addItem(f"Somar aos {count} padrão(ões) já gravados no projeto", MODE_ADD)
        self.cmb_mode.addItem(f"Substituir os {count} padrão(ões) já gravados no projeto", MODE_REPLACE)
        self.cmb_mode.currentIndexChanged.connect(self._schedule_refresh)
        if count:
            form.addRow("Ao gravar:", self.cmb_mode)
        else:
            self.cmb_mode.hide()
        layout.addLayout(form)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Linha impressa", "Padrão", "Opcional", "Lê"])
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        header = self.table.horizontalHeader()
        assert header is not None
        header.setSectionResizeMode(COL_PRINTED, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(COL_PATTERN, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(COL_OPTIONAL, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(COL_READS, QHeaderView.ResizeMode.Stretch)
        self._fill_table()
        self.table.itemChanged.connect(self._schedule_refresh)
        layout.addWidget(self.table, 2)

        self.lbl_error = QLabel()
        self.lbl_error.setWordWrap(True)
        self.lbl_error.setStyleSheet(f"color: {COLOR_ERROR};")
        layout.addWidget(self.lbl_error)

        self.lbl_summary = QLabel()
        self.lbl_summary.setWordWrap(True)
        self.lbl_summary.setStyleSheet("font-weight: bold; padding-top: 6px;")
        layout.addWidget(self.lbl_summary)

        self.list_preview = QListWidget()
        self.list_preview.setToolTip("Duplo clique leva o editor até a linha")
        self.list_preview.itemDoubleClicked.connect(self._on_preview_double_clicked)
        layout.addWidget(self.list_preview, 3)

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
        self.refresh()

    # ------------------------------------------------------------------
    # A tabela
    # ------------------------------------------------------------------

    def _fill_table(self) -> None:
        for suggestion in suggest_pattern(self.example_lines):
            row = self.table.rowCount()
            self.table.insertRow(row)
            printed = QTableWidgetItem(suggestion.printed.strip())
            printed.setFlags(printed.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(row, COL_PRINTED, printed)
            self.table.setItem(row, COL_PATTERN, QTableWidgetItem(suggestion.text))
            optional = QTableWidgetItem()
            optional.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
            optional.setCheckState(Qt.CheckState.Checked if suggestion.optional else Qt.CheckState.Unchecked)
            self.table.setItem(row, COL_OPTIONAL, optional)
            reads = QTableWidgetItem()
            reads.setFlags(reads.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(row, COL_READS, reads)

    def _cell(self, row: int, column: int) -> QTableWidgetItem:
        item = self.table.item(row, column)
        assert item is not None
        return item

    def set_line(self, row: int, text: str, *, optional: bool | None = None) -> None:
        """Troca a linha do padrao de `row` (e a marca de opcional, se dada); a previa segue."""
        self._cell(row, COL_PATTERN).setText(text)
        if optional is not None:
            state = Qt.CheckState.Checked if optional else Qt.CheckState.Unchecked
            self._cell(row, COL_OPTIONAL).setCheckState(state)

    def rows(self) -> list[tuple[str, str, bool]]:
        """Cada linha da tabela: o texto impresso, a linha do padrao e se e opcional."""
        return [
            (
                self._cell(row, COL_PRINTED).text(),
                self._cell(row, COL_PATTERN).text().strip(),
                self._cell(row, COL_OPTIONAL).checkState() == Qt.CheckState.Checked,
            )
            for row in range(self.table.rowCount())
        ]

    # ------------------------------------------------------------------
    # A previa
    # ------------------------------------------------------------------

    def _schedule_refresh(self, *_args) -> None:
        self._timer.start()

    def refresh(self) -> None:
        """Le cada linha, monta o padrao e varre o livro: tudo o que a pessoa ve responder."""
        self._timer.stop()
        self.table.blockSignals(True)
        try:
            lines, bad_rows = self._read_rows()
        finally:
            self.table.blockSignals(False)
        try:
            name = self.txt_name.text().strip()
            self._pattern = HeaderPattern(lines=tuple(lines), name=name) if lines else None
            error = "" if lines else "O padrão não tem nenhuma linha: escreva o padrão de ao menos uma."
        except HeaderPatternError as exc:
            self._pattern, error = None, str(exc)
        if bad_rows:
            # A linha que nao da para ler nao some calada do padrao: a previa mostra o resto,
            # mas gravar fica para quando ela estiver certa (ou vazia, fora do padrao).
            shown = ", ".join(str(row + 1) for row in bad_rows)
            error = f"Corrija a linha {shown} do padrão, ou deixe-a vazia para ficar fora dele. {error}".strip()
        self.lbl_error.setText(error)
        self.lbl_error.setVisible(bool(error))
        self._bad_rows = bad_rows
        self.ok_button.setEnabled(self._pattern is not None and not bad_rows)
        self._show_preview()

    def _read_rows(self) -> tuple[list[PatternLine], list[int]]:
        """A coluna Le, linha a linha; devolve as linhas do padrao que dao para ler, e as que nao."""
        lines: list[PatternLine] = []
        bad_rows: list[int] = []
        for row, (printed, text, optional) in enumerate(self.rows()):
            reads = self._cell(row, COL_READS)
            if not text:
                self._paint(reads, "fora do padrão", COLOR_MUTED)
                continue
            try:
                line = PatternLine(text, optional=optional)
            except HeaderPatternError as exc:
                self._paint(reads, str(exc), COLOR_ERROR)
                bad_rows.append(row)
                continue
            lines.append(line)
            values = line.read(printed)
            if values is None:
                self._paint(reads, "não lê esta linha", COLOR_WARNING)
            else:
                self._paint(reads, shown_headers(values) or "lê (sem tag)", "")
        return lines, bad_rows

    @staticmethod
    def _paint(item: QTableWidgetItem, text: str, color: str) -> None:
        item.setText(text)
        item.setToolTip(text)
        item.setForeground(QColor(color) if color else QColor())

    def chosen_patterns(self) -> list[HeaderPattern]:
        """Os padroes da previa: os do projeto que ficam e este, sem as linhas que nao dao para ler."""
        if self._pattern is None:
            return []
        if self.existing and self.cmb_mode.currentData() == MODE_ADD:
            return [*self.existing, self._pattern]
        return [self._pattern]

    def _show_preview(self) -> None:
        self.list_preview.clear()
        patterns = self.chosen_patterns()
        if not patterns:
            self.lbl_summary.setText("Sem padrão válido, sem prévia.")
            return
        scan = scan_text(self.document_text, patterns)
        example = self._pattern.match_at(self.document_lines, self.example_start) if self._pattern else None
        reads_example = isinstance(example, PatternMatch)
        self.lbl_summary.setText(
            f"No livro inteiro: {len(scan.matches)} bloco(s) lido(s), {len(scan.misses)} quase. "
            + ("O exemplo selecionado é lido." if reads_example else "O padrão não lê o exemplo selecionado.")
        )
        entries: list[tuple[int, str, str]] = [
            (match.start, f"linha {match.start + 1}: {shown_headers(match.headers)}", "") for match in scan.matches
        ]
        for miss in scan.misses:
            shown = self.document_lines[miss.failed_line].strip() if miss.failed_line < len(self.document_lines) else ""
            entries.append(
                (
                    miss.failed_line,
                    f"linha {miss.failed_line + 1}: quase — a linha {miss.pattern_line} do padrão não leu «{shown}»",
                    COLOR_WARNING,
                )
            )
        entries.sort(key=lambda entry: entry[0])
        for line_index, text, color in entries[:PREVIEW_LIMIT]:
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, line_index)
            if color:
                item.setForeground(QColor(color))
            self.list_preview.addItem(item)
        if len(entries) > PREVIEW_LIMIT:
            more = QListWidgetItem(f"… e mais {len(entries) - PREVIEW_LIMIT}")
            more.setForeground(QColor(COLOR_MUTED))
            self.list_preview.addItem(more)

    def _on_preview_double_clicked(self, item: QListWidgetItem) -> None:
        line_index = item.data(Qt.ItemDataRole.UserRole)
        if line_index is not None:
            self.line_requested.emit(int(line_index))

    # ------------------------------------------------------------------
    # O resultado
    # ------------------------------------------------------------------

    def pattern(self) -> HeaderPattern | None:
        return self._pattern

    def patterns_to_save(self) -> list[HeaderPattern]:
        """O que o projeto guarda: os de antes e este, ou so este. Nada com linha por corrigir."""
        return [] if self._bad_rows else self.chosen_patterns()

    def accept(self) -> None:
        self.refresh()
        if self._pattern is None or self._bad_rows:
            return
        super().accept()
