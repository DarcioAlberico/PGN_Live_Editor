"""Ensinar o padrao de cabecalho do livro a partir de um exemplo (Fase 82, etapa 2).

A pessoa seleciona no editor o cabecalho de uma partida, e o dialogo mostra cada
linha impressa ao lado da linha do padrao que a sugestao propoe (`suggest_pattern`).
Ela corrige o padrao ali mesmo, e duas coisas respondem na hora:

- a coluna **Lê**, que diz o que cada linha do padrao le na linha impressa ao lado;
- a **previa no livro inteiro**: quantos blocos o padrao le, e os que quase casaram,
  com a linha que o padrao nao leu. Duplo clique leva o editor ate o bloco.

Com um provedor de IA local configurado, **Sugerir com a IA** pede a ela as linhas que a
sugestao por regra chutou (`ai_header_pattern`), em segundo plano. Cada linha dela so
entra se ler a sua linha impressa, e so onde a pessoa ainda nao mexeu.

Nada muda no texto: o dialogo so grava o padrao no projeto. Quem o usa e a conversao
de livro (Ctrl+Shift+L), que e onde a pessoa ve o resultado antes de aplicar.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import cast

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
    PatternScan,
    SuggestedLine,
    document_lines,
    scan_text,
    suggest_pattern,
)
from ..core.pgn_headers import tags_on_one_line
from ..services.ai_header_pattern import AiPatternSuggestion, near_miss_headers
from ..services.worker_host import JobContext, WorkerFailed, WorkerHost

#: Quem pergunta a IA: recebe o exemplo, outros cabecalhos do livro e a sugestao por
#: regra, e devolve a sugestao ja conferida. Roda fora da thread da janela.
AskAi = Callable[[Sequence[str], Sequence[Sequence[str]], Sequence[SuggestedLine]], AiPatternSuggestion]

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

#: Entre uma tag e outra, na coluna Lê e na previa.
TAG_SEPARATOR = " · "


def scan_summary(scan: PatternScan) -> str:
    return f"No livro inteiro: {len(scan.matches)} bloco(s) lido(s), {len(scan.misses)} quase."


class PatternPreview(QListWidget):
    """A previa no livro inteiro; duplo clique num item pede a linha dele ao editor."""

    line_requested = pyqtSignal(int)

    def __init__(self) -> None:
        super().__init__()
        self.setToolTip("Duplo clique leva o editor até a linha")
        self.itemDoubleClicked.connect(self._on_preview_double_clicked)

    def show_scan(self, lines: Sequence[str], scan: PatternScan) -> None:
        """Os blocos lidos e os "quase", na ordem do livro, cada um com a linha dele."""
        self.clear()
        entries: list[tuple[int, str, str]] = [
            (match.start, f"linha {match.start + 1}: {tags_on_one_line(match.headers, TAG_SEPARATOR)}", "")
            for match in scan.matches
        ]
        for miss in scan.misses:
            shown = lines[miss.failed_line].strip() if miss.failed_line < len(lines) else ""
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
            self.addItem(item)
        if len(entries) > PREVIEW_LIMIT:
            more = QListWidgetItem(f"… e mais {len(entries) - PREVIEW_LIMIT}")
            more.setForeground(QColor(COLOR_MUTED))
            self.addItem(more)

    def _on_preview_double_clicked(self, item: QListWidgetItem) -> None:
        line_index = item.data(Qt.ItemDataRole.UserRole)
        if line_index is not None:
            self.line_requested.emit(int(line_index))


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
        ask_ai: AskAi | None = None,
        ai_label: str = "",
    ):
        super().__init__(parent)
        self.example_lines = list(example_lines)
        #: A linha do documento onde o exemplo comeca. O padrao pode comecar mais abaixo
        #: (`pattern_row`), e e la que a previa confere se ele le o proprio exemplo.
        self.example_start = example_start
        self.document_text = document_text
        self.document_lines = document_lines(document_text)
        self.existing = list(existing)
        self._pattern: HeaderPattern | None = None
        self._bad_rows: list[int] = []
        #: A linha da tabela onde o padrao comeca (`pattern_row`).
        self._pattern_row = 0
        #: A sugestao por regra, linha a linha: a IA so troca a linha que ainda esta igual a ela.
        self._rule = suggest_pattern(self.example_lines)
        self._ask_ai = ask_ai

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

        self.lbl_ai = QLabel()
        self.lbl_ai.setWordWrap(True)
        self.lbl_ai.hide()
        layout.addWidget(self.lbl_ai)

        self.lbl_summary = QLabel()
        self.lbl_summary.setWordWrap(True)
        self.lbl_summary.setStyleSheet("font-weight: bold; padding-top: 6px;")
        layout.addWidget(self.lbl_summary)

        self.list_preview = PatternPreview()
        self.list_preview.line_requested.connect(self.line_requested)
        layout.addWidget(self.list_preview, 3)

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        ok_button = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        assert ok_button is not None
        self.ok_button: QPushButton = ok_button
        self.ok_button.setText("Gravar no projeto")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.btn_ai: QPushButton | None = None
        self._ai_host: WorkerHost | None = None
        self._ai_text = f"Sugerir com a IA ({ai_label})" if ai_label else "Sugerir com a IA"
        if ask_ai is not None:
            self.btn_ai = QPushButton(self._ai_text)
            self.btn_ai.setToolTip(
                "Pergunta ao modelo local as linhas que a sugestão chutou. O texto do livro não sai da máquina."
            )
            self.btn_ai.clicked.connect(self.ask_ai_suggestion)
            self.buttons.addButton(self.btn_ai, QDialogButtonBox.ButtonRole.ActionRole)
            self._ai_host = WorkerHost(self._run_ai, self)
            self._ai_host.finished_signal.connect(self._on_ai_finished)
            self._ai_host.failed_signal.connect(self._on_ai_failed)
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
        for suggestion in self._rule:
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
        self._pattern_row = next(iter(lines), 0)
        try:
            name = self.txt_name.text().strip()
            self._pattern = HeaderPattern(lines=tuple(lines.values()), name=name) if lines else None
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

    def _read_rows(self) -> tuple[dict[int, PatternLine], list[int]]:
        """A coluna Le, linha a linha; devolve as linhas do padrao que dao para ler (por linha da tabela), e as que nao."""
        lines: dict[int, PatternLine] = {}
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
            lines[row] = line
            values = line.read(printed)
            if values is None:
                self._paint(reads, "não lê esta linha", COLOR_WARNING)
            else:
                self._paint(reads, tags_on_one_line(values, TAG_SEPARATOR) or "lê (sem tag)", "")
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
        return [self._pattern] if self.replaces_saved() else [*self.existing, self._pattern]

    def _show_preview(self) -> None:
        patterns = self.chosen_patterns()
        if not patterns:
            self.list_preview.clear()
            self.lbl_summary.setText("Sem padrão válido, sem prévia.")
            return
        scan = scan_text(self.document_text, patterns)
        example_line = self.example_start + self._pattern_row
        example = self._pattern.match_at(self.document_lines, example_line) if self._pattern else None
        reads_example = isinstance(example, PatternMatch)
        self.lbl_summary.setText(
            f"{scan_summary(scan)} "
            + ("O exemplo selecionado é lido." if reads_example else "O padrão não lê o exemplo selecionado.")
        )
        self.list_preview.show_scan(self.document_lines, scan)

    # ------------------------------------------------------------------
    # A IA
    # ------------------------------------------------------------------

    def other_headers(self) -> list[list[str]]:
        """Os blocos que o padrao atual quase leu, para a pergunta a IA."""
        if self._pattern is None:
            return []
        return near_miss_headers(self.document_text, self._pattern, self.example_start, len(self.example_lines))

    def ask_ai_suggestion(self) -> None:
        """Pede a sugestao a IA em segundo plano; a resposta chega em `_on_ai_finished`."""
        if self._ai_host is None or self.btn_ai is None:
            return
        self.btn_ai.setEnabled(False)
        self.btn_ai.setText("Perguntando à IA…")
        self._show_ai("Perguntando à IA local. Leva de alguns segundos a um minuto ou mais, conforme o modelo.", "")
        self._ai_host.submit((list(self.example_lines), self.other_headers(), list(self._rule)))

    def _run_ai(self, payload: object, _context: JobContext) -> AiPatternSuggestion:
        assert self._ask_ai is not None
        example, others, rule = cast("tuple[list[str], list[list[str]], list[SuggestedLine]]", payload)
        return self._ask_ai(example, others, rule)

    def _ai_done(self) -> None:
        if self.btn_ai is not None:
            self.btn_ai.setEnabled(True)
            self.btn_ai.setText(self._ai_text)

    def _show_ai(self, text: str, color: str) -> None:
        self.lbl_ai.setText(text)
        self.lbl_ai.setStyleSheet(f"color: {color};" if color else "")
        self.lbl_ai.setVisible(bool(text))

    def _on_ai_finished(self, _request_id: int, result: object) -> None:
        self._ai_done()
        if isinstance(result, AiPatternSuggestion):
            self.apply_ai(result)

    def _on_ai_failed(self, failure: object) -> None:
        self._ai_done()
        message = failure.message if isinstance(failure, WorkerFailed) else str(failure)
        self._show_ai(f"A IA não ajudou: {message} A sugestão da tabela segue a da regra.", COLOR_WARNING)

    def apply_ai(self, result: AiPatternSuggestion) -> list[int]:
        """Troca as linhas que a IA mudou e que a pessoa nao tocou; devolve as linhas trocadas (de 0)."""
        changed: list[int] = []
        kept: list[int] = []
        for row, (line, from_ai) in enumerate(zip(result.lines, result.from_ai, strict=True)):
            if not from_ai or row >= self.table.rowCount():
                continue
            if self._cell(row, COL_PATTERN).text().strip() != self._rule[row].text:
                kept.append(row)
                continue
            self.set_line(row, line.text, optional=line.optional)
            self._cell(row, COL_PATTERN).setToolTip("Sugerida pela IA")
            changed.append(row)
        self.refresh()
        seconds = f" em {result.seconds:.0f} s" if result.seconds else ""
        if changed:
            shown = ", ".join(str(row + 1) for row in changed)
            text = f"A IA mudou a linha {shown}{seconds}. Confira na coluna Lê e na prévia antes de gravar."
        else:
            text = f"A IA não achou nada melhor que a sugestão da tabela{seconds}."
        if kept:
            text += " Ficaram as linhas que você já tinha mudado: " + ", ".join(str(row + 1) for row in kept) + "."
        self._show_ai(text, "")
        self.lbl_ai.setToolTip("\n".join(result.notes))
        return changed

    def done(self, code: int) -> None:
        if self._ai_host is not None:
            # A pergunta em curso nao e interrompida no servidor: so a resposta e descartada.
            self._ai_host.shutdown(timeout_ms=100)
        super().done(code)

    # ------------------------------------------------------------------
    # O resultado
    # ------------------------------------------------------------------

    def pattern(self) -> HeaderPattern | None:
        return self._pattern

    def pattern_row(self) -> int:
        """A linha do exemplo (contada de 0) onde o padrao comeca: as de cima ficaram fora dele."""
        return self._pattern_row

    def replaces_saved(self) -> bool:
        """A pessoa pediu para trocar os padroes do projeto por este, em vez de somar."""
        return self.cmb_mode.currentData() == MODE_REPLACE

    def patterns_to_save(self) -> list[HeaderPattern]:
        """O que o projeto guarda: os de antes e este, ou so este. Nada com linha por corrigir."""
        return [] if self._bad_rows else self.chosen_patterns()

    def accept(self) -> None:
        self.refresh()
        if self._pattern is None or self._bad_rows:
            return
        super().accept()
