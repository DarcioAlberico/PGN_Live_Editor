from collections.abc import Callable

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QAction, QKeySequence, QTextCursor
from PyQt6.QtWidgets import QPlainTextEdit


class PGNTextEdit(QPlainTextEdit):
    """Editor com auto-fechamento de `{}` e `()`.

    Com texto selecionado, digitar o delimitador **envolve a selecao** -- e o
    caminho mais curto do fluxo: selecionar a prosa e apertar `{`.

    O texto do documento sai daqui guardado entre duas edicoes: uma unica volta
    do laco de eventos pergunta por ele varias vezes -- o guarda da analise que
    chega, o do livro, o despacho da analise seguinte, o auto-fechamento -- e
    num livro de 1 MB cada copia custava ~4 ms na thread da interface (R-401).
    """

    PAIRS = {"{": "}", "(": ")"}

    #: Teclas que levam ao começo ou ao fim do documento: (tecla, vai ao fim, seleciona).
    DOCUMENT_JUMPS = (
        (QKeySequence.StandardKey.MoveToStartOfDocument, False, False),
        (QKeySequence.StandardKey.MoveToEndOfDocument, True, False),
        (QKeySequence.StandardKey.SelectStartOfDocument, False, True),
        (QKeySequence.StandardKey.SelectEndOfDocument, True, True),
    )

    def __init__(self):
        super().__init__()
        self.auto_close_enabled = True
        # Quem sabe renumerar e o painel: aqui so se pergunta.
        self.renumber_paste: Callable[[str], str] | None = None
        # E a higiene da entrada (R-107): quem sabe avisar e o painel.
        self.clean_text: Callable[[str], str] | None = None
        self._plain_text: str | None = None
        # `contentsChange`, e nao `textChanged`: o Qt avisa `textChanged`
        # tambem quando o realce repinta, e ali nenhum caractere mudou --
        # jogar a copia fora a cada repintura deixava o cache sempre frio.
        self.document().contentsChange.connect(self._on_contents_change)
        # Acoes da janela que tambem aparecem no botao direito, no topo do menu.
        self.context_actions: list[QAction] = []
        # No modo "uma partida por vez", o trecho a vista; quem sabe e o painel.
        self.visible_region: Callable[[], tuple[int, int] | None] | None = None
        self.selectionChanged.connect(self._keep_select_all_visible)

    def _region(self) -> tuple[int, int] | None:
        return self.visible_region() if self.visible_region else None

    def _select(self, anchor: int, position: int) -> None:
        cursor = self.textCursor()
        cursor.setPosition(anchor)
        cursor.setPosition(position, QTextCursor.MoveMode.KeepAnchor)
        self.setTextCursor(cursor)

    def _keep_select_all_visible(self) -> None:
        # "Selecionar tudo" (tecla ou menu) com o resto do livro escondido
        # apagaria, na tecla seguinte, o que nao se esta vendo.
        region = self._region()
        if region is None:
            return
        cursor = self.textCursor()
        document = self.document()
        if document is None:
            return
        length = document.characterCount() - 1
        if cursor.selectionStart() == 0 and cursor.selectionEnd() == length and region != (0, length):
            self._select(*region)

    def _handle_region_key(self, event) -> bool:
        """As teclas que sairiam da partida mostrada; `True` quando ja foram tratadas."""
        region = self._region()
        if region is None:
            return False
        start, end = region
        cursor = self.textCursor()

        if event.matches(QKeySequence.StandardKey.SelectAll):
            self._select(start, end)
            return True
        for key, to_end, keep in self.DOCUMENT_JUMPS:
            if event.matches(key):
                target = end if to_end else start
                self._select(cursor.anchor() if keep else target, target)
                return True

        if cursor.hasSelection():
            return False
        if event.key() == Qt.Key.Key_Backspace:
            return cursor.position() <= start
        if event.key() == Qt.Key.Key_Delete:
            return cursor.position() >= end
        return False

    def _on_contents_change(self, _position: int, characters_removed: int, characters_added: int) -> None:
        if characters_removed or characters_added:
            self._plain_text = None

    def toPlainText(self) -> str:
        if self._plain_text is None:
            self._plain_text = super().toPlainText()
        return self._plain_text

    def contextMenuEvent(self, event):
        # Sem selecao, o botao direito leva o cursor ao ponto clicado: o gesto
        # vale para a linha que se apontou, e nao para onde o cursor tinha ficado.
        if not self.textCursor().hasSelection():
            self.setTextCursor(self.cursorForPosition(event.pos()))
        menu = self.createStandardContextMenu(event.pos())
        standard = menu.actions()
        if self.context_actions and standard:
            menu.insertActions(standard[0], self.context_actions)
            menu.insertSeparator(standard[0])
        elif self.context_actions:
            menu.addActions(self.context_actions)
        menu.exec(event.globalPos())
        menu.deleteLater()

    def insertFromMimeData(self, source):
        """Colar um trecho de movetext o renumera a partir da posicao do cursor.

        Copiar uma linha de outro ponto do livro traz os numeros de la, e no
        destino eles estao errados. Renumerar na colagem tira esse retrabalho --
        e como a renumeracao empurra os lances num tabuleiro de verdade, um
        trecho que nao encaixa na posicao volta **intocado** em vez de sair
        numerado errado.
        """
        if not source.hasText():
            super().insertFromMimeData(source)
            return

        text = source.text()
        cleaned = self.clean_text(text) if self.clean_text else text
        renumbered = self.renumber_paste(cleaned) if self.renumber_paste else cleaned
        if renumbered == text:
            super().insertFromMimeData(source)
            return

        cursor = self.textCursor()
        cursor.beginEditBlock()
        cursor.insertText(renumbered)
        cursor.endEditBlock()

    def keyPressEvent(self, event):
        if self._handle_region_key(event):
            return

        if not self.auto_close_enabled:
            super().keyPressEvent(event)
            return

        typed = event.text()
        cursor = self.textCursor()

        if typed in self.PAIRS:
            closing = self.PAIRS[typed]
            if cursor.hasSelection():
                start, end = cursor.selectionStart(), cursor.selectionEnd()
                body = cursor.selectedText()
                cursor.beginEditBlock()
                cursor.insertText(f"{typed}{body}{closing}")
                cursor.endEditBlock()
                selection = self.textCursor()
                selection.setPosition(start)
                selection.setPosition(end + 2, QTextCursor.MoveMode.KeepAnchor)
                self.setTextCursor(selection)
                return

            cursor.beginEditBlock()
            cursor.insertText(typed + closing)
            cursor.endEditBlock()
            cursor.setPosition(cursor.position() - 1)
            self.setTextCursor(cursor)
            return

        if typed in self.PAIRS.values() and not cursor.hasSelection():
            position = cursor.position()
            text = self.toPlainText()
            # Ja existe o fechamento logo a frente: so passa por cima dele.
            if position < len(text) and text[position] == typed:
                cursor.setPosition(position + 1)
                self.setTextCursor(cursor)
                return

        super().keyPressEvent(event)
