"""Aparencia e arrumacao da janela: preferencias, tema e layout (fase 6, R-601)."""

from __future__ import annotations

from PyQt6.QtCore import QByteArray, pyqtSignal
from PyQt6.QtWidgets import QApplication

from ...services.preferences_service import Layout, save_preferences
from ..preferences_dialog import PreferencesDialog
from ..theme import apply_theme
from .base import Controller


def _encoded(state: QByteArray) -> str:
    return state.toBase64().data().decode("ascii")


def _decoded(text: str) -> QByteArray:
    return QByteArray.fromBase64(text.encode("ascii"))


class ViewSettings(Controller):
    """As preferencias em uso agora, e a janela como a pessoa a deixou.

    `preferences_applied` leva as preferencias a quem guarda uma copia delas
    (os ajustes do motor).
    """

    preferences_applied = pyqtSignal(object)

    def __init__(self, window, session, dictionary_service, preferences):
        super().__init__(window, session)
        self.dictionary_service = dictionary_service
        self.preferences = preferences

    def edit_preferences(self):
        dialog = PreferencesDialog(self.preferences, self.window)
        if dialog.exec() != PreferencesDialog.DialogCode.Accepted:
            return

        previous = self.preferences
        self.preferences = dialog.values()
        save_preferences(self.preferences)
        # Mudar o tema nao pode trocar o idioma do livro aberto: a preferencia de
        # idioma so vale para o documento quando foi ela que mudou.
        self.apply_preferences(
            apply_notation_locale=self.preferences.effective_notation_locale != previous.effective_notation_locale,
            apply_dictionary_locale=self.preferences.effective_dictionary_locale
            != previous.effective_dictionary_locale,
        )
        self.window.report("Preferências gravadas.")

    def apply_preferences(self, apply_notation_locale: bool = True, apply_dictionary_locale: bool = True):
        """Poe as preferencias em uso agora, sem precisar reabrir o programa."""
        preferences = self.preferences
        application = QApplication.instance()
        if application is not None:
            apply_theme(application, preferences.theme)

        editor = self.editor
        editor.set_theme(preferences.theme)
        self.window.chess_panel.outline_panel.set_theme(preferences.theme)
        editor.set_editor_font(preferences.editor_font_family, preferences.editor_font_size)
        editor.text_edit.auto_close_enabled = preferences.auto_close_delimiters
        if apply_notation_locale:
            editor.set_locale(preferences.effective_notation_locale)
            self.session.project.meta.notation_locale = editor.notation_locale
        if apply_dictionary_locale:
            self.dictionary_service.set_locale(preferences.effective_dictionary_locale)
            self.session.project.meta.dictionary_locale = self.dictionary_service.locale
            editor.set_dictionary(self.dictionary_service.for_analysis())
        self.preferences_applied.emit(preferences)

    def remember_engine_path(self, path: str) -> None:
        # A abertura aplica as preferencias por cima do engine.json: sem isto o
        # motor escolhido voltava a vazio no proximo inicio.
        self.preferences.engine_path = path
        save_preferences(self.preferences)

    def restore_layout(self):
        """Devolve a janela ao tamanho e a divisao em que foi fechada."""
        window = self.window
        layout = self.preferences.layout
        if layout.geometry:
            window.restoreGeometry(_decoded(layout.geometry))
        if layout.window_state:
            window.restoreState(_decoded(layout.window_state))
        if layout.horizontal_splitter:
            window.splitter.restoreState(_decoded(layout.horizontal_splitter))
        if layout.vertical_splitter:
            window.vertical_splitter.restoreState(_decoded(layout.vertical_splitter))

        window.review_tabs.setVisible(layout.issues_panel_visible)
        # A lista de partidas e o PDF continuam mandados pelo conteudo: aparecem
        # quando ha livro e quando ha PDF, nao porque estavam abertos ontem.

    def save_layout(self) -> None:
        window = self.window
        self.preferences.layout = Layout(
            geometry=_encoded(window.saveGeometry()),
            window_state=_encoded(window.saveState()),
            horizontal_splitter=_encoded(window.splitter.saveState()),
            vertical_splitter=_encoded(window.vertical_splitter.saveState()),
            games_panel_visible=window.games_panel.isVisible(),
            pdf_panel_visible=window.pdf_panel.isVisible(),
            issues_panel_visible=window.review_tabs.isVisible(),
        )
        save_preferences(self.preferences)

    def toggle_issues_panel(self):
        """F9: a faixa de alertas inteira some, e nao so o conteudo da aba."""
        tabs = self.window.review_tabs
        visible = not tabs.isVisible()
        tabs.setVisible(visible)
        if visible:
            tabs.setCurrentWidget(self.window.issues_panel)
