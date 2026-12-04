"""O que todo controlador da janela tem: a janela, a sessao e os paineis por ela."""

from __future__ import annotations

from PyQt6.QtCore import QObject


class Controller(QObject):
    """Filho da janela: morre com ela, e os dialogos que abre sao dela.

    A janela da os paineis (pela API publica deles), a barra de status
    (`window.report`) e o pai dos dialogos; a sessao da o projeto aberto.
    """

    def __init__(self, window, session=None):
        super().__init__(window)
        self.window = window
        self.session = session
        self.editor = window.editor_panel
