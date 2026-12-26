"""Uma partida por vez: o editor mostra so a partida do cursor.

O documento continua inteiro -- as outras partidas so ficam escondidas, bloco a
bloco. Por isso nada muda em salvar, exportar, desfazer, buscar ou nos offsets da
analise. Quem leva o cursor para outra partida (um alerta, a busca, a lista) leva
a tela junto, porque a partida mostrada e sempre a ativa da analise.
"""

from __future__ import annotations

from PyQt6.QtCore import pyqtSignal as Signal
from PyQt6.QtGui import QTextCursor, QTextDocument
from PyQt6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QWidget

from ...core.game_splitter import GameSegment


class SingleGameBar(QWidget):
    """A barra acima do texto: liga o modo e anda de partida em partida."""

    toggled_signal = Signal(bool)
    step_requested_signal = Signal(int)

    def __init__(self) -> None:
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.check = QCheckBox("Uma partida por vez")
        self.check.setToolTip("Mostra no editor só a partida do cursor; o livro continua inteiro (Ctrl+Shift+U)")
        self.check.toggled.connect(self.toggled_signal)

        self.btn_previous = QPushButton("◀ Anterior")
        self.btn_previous.setToolTip("Partida anterior (Ctrl+Shift+O)")
        self.btn_previous.clicked.connect(lambda: self.step_requested_signal.emit(-1))
        self.btn_next = QPushButton("Próxima ▶")
        self.btn_next.setToolTip("Próxima partida (Ctrl+Shift+P)")
        self.btn_next.clicked.connect(lambda: self.step_requested_signal.emit(1))
        self.label = QLabel("")

        layout.addWidget(self.check)
        layout.addStretch()
        layout.addWidget(self.btn_previous)
        layout.addWidget(self.label)
        layout.addWidget(self.btn_next)
        self.show_position(None, 1)

    def show_position(self, segment: GameSegment | None, total: int) -> None:
        # Uma partida so nao tem o que escolher: a barra some.
        self.setVisible(total > 1)
        active = self.check.isChecked() and segment is not None and total > 1
        for widget in (self.btn_previous, self.label, self.btn_next):
            widget.setVisible(active)
        if segment is None or not active:
            return
        title = segment.title if len(segment.title) <= 60 else segment.title[:57] + "..."
        self.label.setText(f"{segment.index + 1} de {total} — {title}")
        self.btn_previous.setEnabled(segment.index > 0)
        self.btn_next.setEnabled(segment.index < total - 1)


class SingleGameView:
    """Esconde os blocos de fora da partida mostrada."""

    def __init__(self, text_edit: QPlainTextEdit):
        self._text_edit = text_edit
        # Cursores, e nao numeros: acompanham o texto enquanto se digita, antes
        # de a analise seguinte chegar.
        self._bounds: tuple[QTextCursor, QTextCursor] | None = None
        # Verdadeiro quando o resto do documento ja esta escondido e basta
        # acertar a partida que sai e a que entra.
        self._rest_is_hidden = False
        self._document().contentsChange.connect(self._on_contents_change)

    def _document(self) -> QTextDocument:
        document = self._text_edit.document()
        assert document is not None  # um `QPlainTextEdit` sempre tem documento
        return document

    def _scroll_to_top(self) -> None:
        bar = self._text_edit.verticalScrollBar()
        if bar is not None:
            bar.setValue(0)
        self._text_edit.ensureCursorVisible()

    def _on_contents_change(self, position: int, _removed: int, added: int) -> None:
        # Uma edicao fora da partida (substituir no livro todo, por exemplo)
        # cria blocos visiveis longe daqui: a proxima passada olha todos.
        region = self.region()
        if region is not None and (position < region[0] or position + added > region[1] + 1):
            self._rest_is_hidden = False

    def region(self) -> tuple[int, int] | None:
        """Primeira e ultima posicao editavel; `None` quando o livro esta todo a vista."""
        if self._bounds is None:
            return None
        start, end = self._bounds
        return start.position(), end.position()

    def show(self, segment: GameSegment, *, is_last: bool) -> None:
        document = self._document()
        length = document.characterCount() - 1
        # O ultimo caractere de uma partida do meio e a quebra de linha antes da
        # seguinte; apagar ali juntaria as duas.
        end = length if is_last else max(segment.start_offset, segment.end_offset - 1)
        previous = self.region()
        old = None
        if self._bounds is not None and self._rest_is_hidden:
            old = (self._bounds[0].blockNumber(), self._bounds[1].blockNumber())

        start_cursor = QTextCursor(document)
        start_cursor.setPosition(min(segment.start_offset, length))
        start_cursor.setKeepPositionOnInsert(True)
        end_cursor = QTextCursor(document)
        end_cursor.setPosition(min(end, length))
        self._bounds = (start_cursor, end_cursor)

        first = start_cursor.blockNumber()
        last = end_cursor.blockNumber()
        self._set_visible_blocks(first, last, [old, (first, last)] if old else None)
        self._rest_is_hidden = True
        if previous is None or previous[0] != start_cursor.position():
            self._scroll_to_top()

    def scroll_to_top(self) -> None:
        """Depois de um salto: o `centerCursor` dele cortava o cabecalho no alto."""
        if self._bounds is not None:
            self._scroll_to_top()

    def show_all(self) -> None:
        if self._bounds is None:
            return
        self._bounds = None
        self._rest_is_hidden = False
        self._set_visible_blocks(0, self._document().blockCount() - 1)
        self._text_edit.centerCursor()

    def forget(self) -> None:
        """Documento novo: os blocos dele ja nascem visiveis."""
        self._bounds = None
        self._rest_is_hidden = False

    def _set_visible_blocks(self, first: int, last: int, ranges: list[tuple[int, int]] | None = None) -> None:
        """Deixa visivel so de `first` a `last`, olhando os blocos de `ranges` (ou todos)."""
        document = self._document()
        changed = False
        for low, high in ranges or [(0, document.blockCount() - 1)]:
            block = document.findBlockByNumber(low)
            dirty_from = dirty_to = -1
            while block.isValid() and block.blockNumber() <= high:
                visible = first <= block.blockNumber() <= last
                if block.isVisible() != visible:
                    block.setVisible(visible)
                    text_layout = block.layout()
                    lines = text_layout.lineCount() if text_layout else 1
                    block.setLineCount(max(1, lines) if visible else 0)
                    if dirty_from < 0:
                        dirty_from = block.position()
                    dirty_to = block.position() + block.length()
                block = block.next()
            if dirty_from >= 0:
                # Avisa o layout sem contar como edicao: nao entra no desfazer.
                document.markContentsDirty(dirty_from, dirty_to - dirty_from)
                changed = True

        if changed:
            layout = document.documentLayout()
            viewport = self._text_edit.viewport()
            if layout is not None and viewport is not None:
                layout.documentSizeChanged.emit(layout.documentSize())
                viewport.update()
