from collections.abc import Callable, Sequence

from PyQt6.QtWidgets import QDialog, QDialogButtonBox, QGridLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ...core.nag_table import NAG_TABLE

# O dialogo, o rodape e a exportacao leem da **mesma** tabela. Eram tres
# listas independentes, e as tres estavam incompletas de um jeito diferente:
# faltava `+-`/`-+` numa, compensacao noutra, ataque na terceira.
SYMBOL_PALETTE: Sequence[tuple[str, str, str]] = tuple(
    (nag.insert_text, f"{nag.code}/{nag.black_code}" if nag.black_code else nag.code, nag.name) for nag in NAG_TABLE
)


class SymbolPaletteDialog(QDialog):
    def __init__(self, insert_symbol: Callable[[str], None], parent: QWidget | None = None):
        super().__init__(parent)
        self._insert_symbol = insert_symbol

        self.setWindowTitle("Paleta de Símbolos")
        self.setModal(False)
        self.resize(420, 320)

        layout = QVBoxLayout(self)
        intro = QLabel("Clique em um símbolo para inseri-lo no cursor do editor de texto.")
        intro.setWordWrap(True)
        layout.addWidget(intro)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)

        for index, (symbol, nag_code, description) in enumerate(SYMBOL_PALETTE):
            button = QPushButton(f"{symbol}\n{nag_code}")
            button.setToolTip(description)
            button.setMinimumSize(84, 56)
            button.clicked.connect(lambda _checked=False, value=symbol: self._insert_symbol(value))
            grid.addWidget(button, index // 3, index % 3)

        layout.addLayout(grid)

        note = QLabel("No PGN salvo, os símbolos são convertidos para o NAG canônico correspondente.")
        note.setWordWrap(True)
        layout.addWidget(note)

        close_button_box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close_button_box.rejected.connect(self.close)
        layout.addWidget(close_button_box)
