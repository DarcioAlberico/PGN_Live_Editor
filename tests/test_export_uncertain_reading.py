"""A exportacao avisa dos dois tipos de leitura duvidosa, com a regra do gesto de converter.

Havia duas regras para o mesmo lance. O gesto "Converter para algebrica" nao reescreve
nem o lance com `needs_review` nem o lido pela continuacao da partida -- gravar o SAN
apagaria o alerta junto com a descritiva do livro. A exportacao olhava so `needs_review`:
o lance lido pela continuacao saia no arquivo sem aviso nenhum, e era justamente o que o
gesto tinha preservado por ser inferencia, nao leitura.

Agora a regra e uma so, `core.move_reading.read_with_doubt`, e os dois a importam.
`C3B` desta partida e c3 ou f3; quem escolheu f3 foi a continuacao (`BXC` depois), e nao
o que esta escrito. Ele vale 0.93, acima do limiar de aplicacao automatica, entao
`needs_review` fica em `False` -- e por isso o aviso antigo nao o via.
"""

from __future__ import annotations

import unittest
from unittest import mock

import _isolation  # noqa: F401
from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox
from window_driver import trigger

from pgn_live_editor.ui.main_window import MainWindow

_app = QApplication.instance() or QApplication([])

EXPORT_THIS_GAME = "Exportar esta partida..."

#: `C3B` -> `Nf3` pelo desempate da continuacao: aplicado sem pedir revisao.
READ_FROM_CONTINUATION = "1. d4 d5 2. a3 Bg4 3. C3B, BXC\n"

#: `N-B3` serve aos dois cavalos, e `Nf3` e palpite abaixo do limiar: `needs_review`.
CORRECTED_BELOW_THE_FLOOR = "1. d4 d5 2. c4 e6 3. e4 PXP, N-B3\n"


class UncertainReadingWarningTests(unittest.TestCase):
    def setUp(self):
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            self.window = MainWindow()
        self.addCleanup(self.window.deleteLater)

    def export(self, text: str) -> tuple[mock.Mock, mock.Mock]:
        """Exporta esta partida, cancelando o aviso que abrir."""
        self.window.editor_panel.load_document_text(text)
        with (
            mock.patch.object(QMessageBox, "warning", return_value=QMessageBox.StandardButton.Cancel) as warned,
            mock.patch.object(QFileDialog, "getSaveFileName", return_value=("", "")) as save_dialog,
        ):
            trigger(self.window, EXPORT_THIS_GAME)
        return warned, save_dialog

    def test_a_move_read_from_the_continuation_is_warned_about(self):
        warned, save_dialog = self.export(READ_FROM_CONTINUATION)

        warned.assert_called_once()
        self.assertIn("1 lance(s) o programa leu sem certeza", warned.call_args.args[2])
        self.assertIn("C3B -> Nf3", warned.call_args.args[2])
        # Cancelar o aviso impede a gravacao, como ja impedia com `needs_review`.
        save_dialog.assert_not_called()

    def test_the_reading_from_the_continuation_is_a_warning_without_needs_review(self):
        """O painel de alertas o dava como nota; desde a Fase 99 e aviso, como o amarelo do editor.

        Continua sem `needs_review`, e e o que mantem o teste de cima honesto: o aviso da
        exportacao o ve pela continuacao, nao pela correcao abaixo do limiar.
        """
        self.window.editor_panel.load_document_text(READ_FROM_CONTINUATION)

        alert = next(issue for issue in self.window.issues_panel.issues if "C3B" in issue.message)
        move = next(m for m in self.window.editor_panel.analysis.active.ast.moves if m.raw_text == "C3B")

        self.assertEqual(("AUTO_CORRECTED", "warning"), (alert.code, alert.severity))
        self.assertFalse(move.needs_review)

    def test_a_correction_below_the_certainty_floor_is_still_warned_about(self):
        warned, save_dialog = self.export(CORRECTED_BELOW_THE_FLOOR)

        warned.assert_called_once()
        self.assertIn("1 lance(s) o programa leu sem certeza", warned.call_args.args[2])
        self.assertIn("N-B3 -> Nf3", warned.call_args.args[2])
        save_dialog.assert_not_called()

    def test_the_warning_says_both_reasons_because_it_counts_both(self):
        """Dizer so "corrigidos automaticamente" era falso para o lido pela continuacao."""
        warned, _save_dialog = self.export(READ_FROM_CONTINUATION)

        # Sem a quebra de linha da caixa: o que precisa ser verdade e o que a pessoa le,
        # nao onde o texto dobra.
        text = " ".join(warned.call_args.args[2].split())
        self.assertIn("corrigidos abaixo do limiar de certeza", text)
        self.assertIn("lidos pela continuação da partida em vez do que está escrito", text)

    def test_a_game_read_with_certainty_warns_about_nothing(self):
        warned, save_dialog = self.export("1. e4 e5 2. Nf3 Nc6\n")

        warned.assert_not_called()
        save_dialog.assert_called_once()


#: O livro diz `Bc4`, e a partida leva `Bb5`: so ele deixa `a6` e `Bxc6` legais.
DEDUCED_FROM_THE_NEXT_MOVES = "1. e4 e5 2. Nf3 Nc6 3. Bc4 a6 4. Bxc6 dxc6\n"


class BookExportWarningTests(unittest.TestCase):
    """A exportacao do livro levava ao arquivo, calada, o que a de uma partida pergunta (Fase 97)."""

    def setUp(self):
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            self.window = MainWindow()
        self.addCleanup(self.window.deleteLater)

    def export_book(self, text: str, menu: str = "Exportar o livro num arquivo...") -> tuple[mock.Mock, mock.Mock]:
        self.window.editor_panel.load_document_text(text)
        with (
            mock.patch.object(QMessageBox, "warning", return_value=QMessageBox.StandardButton.Cancel) as warned,
            mock.patch.object(QFileDialog, "getSaveFileName", return_value=("", "")) as save_dialog,
            mock.patch.object(QFileDialog, "getExistingDirectory", return_value="") as folder_dialog,
        ):
            trigger(self.window, menu)
        return warned, save_dialog if menu.startswith("Exportar o livro") else folder_dialog

    def test_the_book_export_asks_about_a_move_deduced_from_the_next_moves(self):
        warned, save_dialog = self.export_book(DEDUCED_FROM_THE_NEXT_MOVES)

        warned.assert_called_once()
        self.assertIn("1 lance(s) lido(s) sem certeza em 1 partida(s)", warned.call_args.args[2])
        self.assertIn("partida 1: Bc4 -> Bb5", warned.call_args.args[2])
        save_dialog.assert_not_called()

    def test_one_file_per_game_asks_too(self):
        warned, folder_dialog = self.export_book(DEDUCED_FROM_THE_NEXT_MOVES, "Exportar uma partida por arquivo...")

        warned.assert_called_once()
        folder_dialog.assert_not_called()

    def test_a_book_read_with_certainty_asks_nothing(self):
        warned, save_dialog = self.export_book("1. e4 e5 2. Nf3 Nc6\n")

        warned.assert_not_called()
        save_dialog.assert_called_once()


if __name__ == "__main__":
    unittest.main()
