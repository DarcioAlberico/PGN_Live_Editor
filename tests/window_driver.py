"""A `MainWindow` dirigida como a pessoa a dirige: menus, dialogos e sinais (R-601).

Os testes de interface nao tocam membros privados da janela. O que eles
exercitam e o que a pessoa ve -- o texto de cada acao de menu, as caixas de
dialogo, os sinais dos paineis e dos trabalhos em segundo plano. Assim a
janela pode ser reorganizada por dentro sem que um teste mude.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QAction, QTextCursor
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QFileDialog, QMessageBox

from pgn_live_editor.services.engine_service import ENGINE_ENV_VAR
from pgn_live_editor.ui.book_import_dialog import BookImportDialog
from pgn_live_editor.ui.preferences_dialog import PreferencesDialog

# O relogio que a pessoa sente: a recuperacao e gravada a cada 30 s, e o OCR de
# diagramas esquenta 3 s depois de um PDF abrir.
AUTOSAVE_INTERVAL_MS = 30_000
OCR_WARM_UP_MS = 3_000


def trigger(window, text: str) -> None:
    """Clica a acao de menu com este texto."""
    actions = [action for action in window.findChildren(QAction) if action.text() == text]
    if not actions:
        raise LookupError(f"nenhuma acao de menu chamada {text!r}")
    actions[0].trigger()


def open_project(window, path: Path) -> None:
    """Arquivo > Abrir projeto..., escolhendo `path`. Trabalho nao salvo e descartado."""
    with (
        mock.patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")),
        mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Discard),
    ):
        trigger(window, "Abrir projeto...")


def import_file(window, path: Path) -> None:
    """Arquivo > Importar PGN ou texto..., escolhendo `path`. Trabalho nao salvo e descartado."""
    with (
        mock.patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")),
        mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Discard),
    ):
        trigger(window, "Importar PGN ou texto...")


def convert_book(window) -> None:
    """Estrutura > Converter texto de livro..., aplicando a previa como o dialogo a mostra."""
    with mock.patch.object(BookImportDialog, "exec", return_value=BookImportDialog.DialogCode.Accepted):
        trigger(window, "Converter texto de livro...")


def save_project_as(window, path: Path) -> None:
    """Arquivo > Salvar projeto como..., escolhendo `path`."""
    with mock.patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
        trigger(window, "Salvar projeto como...")


def type_text(window, text: str) -> None:
    """Digita `text` no fim do documento, tecla por tecla -- editar, e nao carregar.

    Carregar um documento nao e edicao: `load_document_text` nao avisa ninguem.
    Digitar avisa, e e por esse aviso que o titulo ganha o asterisco e o
    autosave conta os caracteres.
    """
    edit = window.editor_panel.text_edit
    edit.setFocus()
    cursor = edit.textCursor()
    cursor.movePosition(QTextCursor.MoveOperation.End)
    edit.setTextCursor(cursor)
    QTest.keyClicks(edit, text)


@contextmanager
def answering_questions(*buttons) -> Iterator[list[tuple[str, str]]]:
    """Cada pergunta modal (`QMessageBox.question`) e respondida com o proximo botao da lista.

    E o portao de descarte -- "Trabalho nao salvo", "Sair" -- e a oferta de
    recuperacao. Diferente de `answering`, que responde as caixas montadas na
    mao (`QMessageBox.exec`).

    Devolve a lista de (titulo, texto) das perguntas feitas, uma por caixa.
    """
    pending = list(buttons)
    asked: list[tuple[str, str]] = []

    def question(_parent, title, text, *_args, **_kwargs):
        asked.append((title, text))
        return pending.pop(0)

    with mock.patch.object(QMessageBox, "question", question):
        yield asked


@contextmanager
def refusals() -> Iterator[list[tuple[str, str]]]:
    """Os avisos de erro modais (`QMessageBox.critical`): (titulo, texto), um por caixa."""
    shown: list[tuple[str, str]] = []

    def critical(_parent, title, text, *_args, **_kwargs):
        shown.append((title, text))
        return QMessageBox.StandardButton.Ok

    with mock.patch.object(QMessageBox, "critical", critical):
        yield shown


@contextmanager
def choosing_open(path: Path | None) -> Iterator[mock.Mock]:
    """O dialogo de abrir devolve `path` -- ou nada, com `None`: a pessoa desistiu.

    Devolve o espiao do dialogo; `assert_not_called()` diz que ele nunca abriu.
    """
    with mock.patch.object(QFileDialog, "getOpenFileName", return_value=(str(path) if path else "", "")) as dialog:
        yield dialog


@contextmanager
def choosing_save(path: Path | None) -> Iterator[mock.Mock]:
    """O dialogo de salvar devolve `path` -- ou nada, com `None`: a pessoa desistiu."""
    with mock.patch.object(QFileDialog, "getSaveFileName", return_value=(str(path) if path else "", "")) as dialog:
        yield dialog


def trigger_recent(window, path: Path) -> None:
    """Clica a entrada de `path` no menu de arquivos recentes."""
    for action in window.recent_menu.actions():
        if action.statusTip() == str(path):
            action.trigger()
            return
    raise LookupError(f"{path} nao esta nos recentes")


def choose_preferences(window, preferences) -> None:
    """Arquivo > Preferencias..., saindo do dialogo com `preferences` escolhidas."""
    with (
        mock.patch.object(PreferencesDialog, "exec", return_value=PreferencesDialog.DialogCode.Accepted),
        mock.patch.object(PreferencesDialog, "values", return_value=preferences),
    ):
        trigger(window, "Preferências...")


def requested_scan(window) -> tuple:
    """O que Revisao > Conferir a partida com o motor pede ao motor: (arvore, FEN inicial, ajustes).

    O motor nao roda: o executavel e qualquer arquivo que exista, e o pedido e
    interceptado. O resultado chega pelo sinal `engine_scanner.finished_signal`.
    """
    with (
        mock.patch.dict(os.environ, {ENGINE_ENV_VAR: sys.executable}),
        mock.patch.object(window.engine_scanner, "scan") as scan,
    ):
        trigger(window, "Conferir a partida com o motor")
    return scan.call_args.args


@contextmanager
def answering(title: str, *buttons: str) -> Iterator[list[str]]:
    """Cada caixa de mensagem `title` que abrir e respondida com o proximo botao da lista.

    Devolve a lista das perguntas feitas, uma por caixa.
    """
    pending = list(buttons)
    asked: list[str] = []
    original = QMessageBox.exec

    def exec_(box):
        if box.windowTitle() != title:
            return original(box)
        asked.append(box.text())
        label = pending.pop(0)
        next(button for button in box.buttons() if button.text() == label).click()
        return 0

    with mock.patch.object(QMessageBox, "exec", exec_):
        yield asked


def status_messages(window) -> list[str]:
    """Todas as mensagens que a barra de status mostrar daqui em diante."""
    messages: list[str] = []
    window.statusBar().messageChanged.connect(lambda message: message and messages.append(message))
    return messages


def notices(window, title: str) -> list[QMessageBox]:
    """As caixas nao modais com este titulo que a janela mostra."""
    return [box for box in window.findChildren(QMessageBox) if box.windowTitle() == title]


def tick(window, interval_ms: int) -> None:
    """Passa o tempo de um temporizador: dispara os que estao armados com este intervalo."""
    for timer in window.findChildren(QTimer):
        if timer.isActive() and timer.interval() == interval_ms:
            if timer.isSingleShot():
                timer.stop()
            timer.timeout.emit()
