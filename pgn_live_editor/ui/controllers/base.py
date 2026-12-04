"""O que todo controlador da janela tem: a janela, a sessao e os paineis por ela."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QObject
from PyQt6.QtWidgets import QFileDialog, QMessageBox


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

    def save_via_dialog(
        self,
        title: str,
        file_name: str,
        file_filter: str,
        writer,
        *,
        suffix=None,
        failure_title: str = "",
        failure: str = "Não foi possível gravar o arquivo.",
        errors: tuple[type[Exception], ...] = (OSError,),
    ) -> Path | None:
        """Pergunta onde salvar e grava com `writer(caminho)` (R-605); devolve o caminho gravado.

        `suffix` e a extensao posta quando a pessoa nao digita uma -- ou uma funcao do
        filtro escolhido. Falha de gravacao vira aviso com `failure_title` (o titulo do
        dialogo, se vazio) e nada e devolvido.
        """
        file_path, chosen_filter = QFileDialog.getSaveFileName(
            self.window, title, str(self.session.dialog_directory() / file_name), file_filter
        )
        if not file_path:
            return None
        path = Path(file_path)
        if not path.suffix and suffix is not None:
            path = path.with_suffix(suffix(chosen_filter) if callable(suffix) else suffix)
        try:
            writer(path)
        except errors as exc:
            QMessageBox.critical(self.window, failure_title or title, f"{failure}\n\n{exc}")
            return None
        return path
