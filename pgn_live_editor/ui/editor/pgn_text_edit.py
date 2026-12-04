from collections.abc import Callable

from PyQt6.QtGui import QTextCursor
from PyQt6.QtWidgets import QPlainTextEdit


class PGNTextEdit(QPlainTextEdit):
    """Editor com auto-fechamento de `{}` e `()`.

    Com texto selecionado, digitar o delimitador **envolve a selecao** -- e o
    caminho mais curto do fluxo: selecionar a prosa e apertar `{`.
    """

    PAIRS = {"{": "}", "(": ")"}

    def __init__(self):
        super().__init__()
        self.auto_close_enabled = True
        # Quem sabe renumerar e o painel: aqui so se pergunta.
        self.renumber_paste: Callable[[str], str] | None = None
        # E a higiene da entrada (R-107): quem sabe avisar e o painel.
        self.clean_text: Callable[[str], str] | None = None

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
