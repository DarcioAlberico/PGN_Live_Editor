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

    def test_the_reading_from_the_continuation_is_not_the_one_that_asks_for_review(self):
        """O painel de alertas da esse lance como automatico, nao como pendente.

        E por isso que o aviso antigo nao o via, e e o que mantem o teste de cima honesto:
        se um dia ele passar a pedir revisao, o caso deixa de ser o caso que falta.
        """
        self.window.editor_panel.load_document_text(READ_FROM_CONTINUATION)

        alert = next(issue for issue in self.window.issues_panel.issues if "C3B" in issue.message)

        self.assertEqual("AUTO_CORRECTED", alert.code)
        self.assertEqual("info", alert.severity)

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


if __name__ == "__main__":
    unittest.main()
