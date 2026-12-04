"""A caixa "Idioma do texto" do editor, com a sugestao de idioma para um texto colado."""

from collections.abc import Callable

from PyQt6.QtCore import Qt
from PyQt6.QtCore import pyqtSignal as Signal
from PyQt6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton, QWidget

from ...core.notation_detect import detect_notation_locale
from ...services.preferences_service import LOCALE_EXAMPLES, LOCALE_NAME, LOCALES


class NotationLocaleBox(QWidget):
    """Idioma do texto a vista, e nao so nas Preferencias.

    E a primeira coisa a acertar ao colar um livro novo -- um livro espanhol
    lido como portugues perde todo lance de bispo (`A5C`) sem dizer por que.
    """

    #: O usuario escolheu outro idioma na caixa (ou aceitou a sugestao).
    locale_chosen_signal = Signal(str)

    def __init__(self, current_locale: Callable[[], str]):
        super().__init__()
        self._current_locale = current_locale

        label = QLabel("Idioma do texto:")
        self.combo = QComboBox()
        for code in LOCALES:
            self.combo.addItem(LOCALE_NAME[code], code)
            self.combo.setItemData(self.combo.count() - 1, LOCALE_EXAMPLES[code], Qt.ItemDataRole.ToolTipRole)
        self.combo.setToolTip(
            "Idioma da notação do livro: letras das peças e notação descritiva.\n"
            "Vale para este documento e é gravado no projeto; a análise é refeita na hora."
        )
        label.setBuddy(self.combo)
        self.show_locale()
        self.combo.currentIndexChanged.connect(self._on_combo_changed)

        # Sugestao, nunca troca sozinha: o texto colado parece de outro idioma.
        self.hint_button = QPushButton()
        self.hint_button.setVisible(False)
        self.hint_button.setStyleSheet("color: #d08a00; font-weight: bold;")
        self.hint_button.clicked.connect(self._accept_hint)
        self._suggested_locale: str | None = None
        self._dismissed_suggestion: str | None = None
        self._hint_checked_length = -1

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(label)
        layout.addWidget(self.combo)
        layout.addWidget(self.hint_button)

    def show_locale(self) -> None:
        """A caixa mostra o idioma em uso, sem disparar a troca de volta."""
        index = self.combo.findData(self._current_locale())
        if index < 0 or index == self.combo.currentIndex():
            return
        self.combo.blockSignals(True)
        self.combo.setCurrentIndex(index)
        self.combo.blockSignals(False)

    def drop_suggestion(self, locale: str) -> None:
        """O idioma sugerido acabou de entrar em uso: a sugestao sai da tela."""
        if self._suggested_locale == locale:
            self._show_hint(None)

    def check_new_document(self, text: str) -> None:
        """Documento novo: uma sugestao recusada no anterior volta a valer."""
        self._dismissed_suggestion = None
        self._check(text)

    def check_paste(self, text: str) -> None:
        # Uma colagem muda o tamanho de uma vez; digitar, nao. So a colagem
        # merece olhar o idioma de novo.
        if abs(len(text) - self._hint_checked_length) > 200:
            self._check(text)

    def _check(self, text: str) -> None:
        self._hint_checked_length = len(text)
        detected = detect_notation_locale(text)
        if detected == self._dismissed_suggestion:
            detected = None
        self._show_hint(detected if detected != self._current_locale() else None)

    def _on_combo_changed(self, _index: int) -> None:
        locale = self.combo.currentData()
        if not locale or locale == self._current_locale():
            return
        if self._suggested_locale and locale != self._suggested_locale:
            # O usuario escolheu outro idioma com a sugestao na tela: nao insistir.
            self._dismissed_suggestion = self._suggested_locale
        self.locale_chosen_signal.emit(locale)

    def hide_hint(self) -> None:
        self._show_hint(None)

    def _show_hint(self, locale: str | None) -> None:
        self._suggested_locale = locale
        if locale is None:
            self.hint_button.setVisible(False)
            return
        name = LOCALE_NAME.get(locale, locale)
        self.hint_button.setText(f"Parece {name} — usar")
        self.hint_button.setToolTip(
            f"Os lances deste texto têm cara de notação {name.lower()} ({LOCALE_EXAMPLES[locale]}). "
            "Clique para ler o texto nesse idioma."
        )
        self.hint_button.setVisible(True)

    def _accept_hint(self) -> None:
        if self._suggested_locale:
            self.combo.setCurrentIndex(self.combo.findData(self._suggested_locale))
