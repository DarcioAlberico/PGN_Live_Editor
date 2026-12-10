"""Os botoes que o Qt desenha sozinho, em portugues (item aberto da Fase 54).

Tudo que o programa escreve esta em portugues, mas "Cancel", "&Yes", "&No" e o
menu de botao direito dos campos de texto vem da traducao embutida do Qt, e sem
`QTranslator` nenhuma era carregada -- nem neste Windows, cujo sistema **esta**
em pt-BR. Relabelar caixa por caixa so alcancaria as que alguem lembrasse.

O que se confere aqui e o texto dos botoes depois da instalacao, e nao a chamada:
e o que o usuario le. Os casos se pulam quando o ambiente nao tem o `.qm`
(instalacao do Qt sem traducoes); o que nao se pula e a falta ser silenciosa --
o programa tem de abrir, em ingles, e dizer isso no log e no diagnostico.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from unittest import mock

import _isolation  # noqa: F401
from PyQt6.QtCore import QObject
from PyQt6.QtWidgets import QApplication, QDialogButtonBox, QLineEdit, QMessageBox

from pgn_live_editor.services import qt_translation
from pgn_live_editor.services.diagnostics import QT_TRANSLATION_PREFIX, build_diagnostic_report

_app = QApplication.instance() or QApplication([])

#: Ambiente sem traducao do Qt existe (instalacao propria, roda enxuta), e o CI
#: roda em dois sistemas: um caso que exigisse o arquivo reprovaria por causa da
#: maquina, e nao do programa.
WITHOUT_TRANSLATION = not qt_translation.translation_file()
REASON = "este ambiente nao tem o .qm do Qt para pt-BR"


class StandardButtonTests(unittest.TestCase):
    """Com a traducao instalada, como `__main__.main` a instala na abertura."""

    def setUp(self):
        if WITHOUT_TRANSLATION:
            self.skipTest(REASON)
        translator = qt_translation.install(_app)
        self.assertIsNotNone(translator)
        # A QApplication e a da sessao inteira (ver `conftest.py`): o tradutor sai
        # dela no fim do caso, senao este teste mudaria a lingua dos outros.
        self.addCleanup(translator.deleteLater)
        self.addCleanup(_app.removeTranslator, translator)

    def test_the_button_box_comes_out_in_portuguese(self):
        box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel
            | QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Open
        )
        self.addCleanup(box.deleteLater)

        self.assertEqual(
            ["Abrir", "Cancelar", "Salvar"],
            sorted(button.text() for button in box.buttons()),
        )

    def test_the_question_box_answers_in_portuguese(self):
        box = QMessageBox()
        self.addCleanup(box.deleteLater)
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)

        yes = box.button(QMessageBox.StandardButton.Yes)
        no = box.button(QMessageBox.StandardButton.No)

        self.assertEqual("&Sim", yes.text())
        self.assertEqual("&Não", no.text())

    def test_the_context_menu_of_a_text_field_is_in_portuguese(self):
        """`qtbase` cobre tambem o menu de botao direito de qualquer campo de texto.

        E a outra metade do sintoma, e a que nenhum conserto caixa por caixa
        alcancaria: o menu e do Qt, o programa nao o monta em lugar nenhum.
        """
        field = QLineEdit()
        self.addCleanup(field.deleteLater)
        menu = field.createStandardContextMenu()
        self.addCleanup(menu.deleteLater)

        texts = [action.text().split("\t")[0] for action in menu.actions() if action.text()]

        self.assertIn("&Desfazer", texts)
        self.assertIn("C&olar", texts)
        self.assertIn("Selecionar tudo", texts)


class MissingTranslationTests(unittest.TestCase):
    """Sem o `.qm`, o programa abre em ingles e **diz** isso. Nao levanta."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        patch = mock.patch.object(qt_translation, "translations_directory", return_value=self.folder.name)
        patch.start()
        self.addCleanup(patch.stop)

    def test_installing_without_the_file_warns_and_keeps_english(self):
        with self.assertLogs("pgn_live_editor.services.qt_translation", level="WARNING") as logged:
            self.assertIsNone(qt_translation.install(_app))

        self.assertIn("pt_BR", logged.output[0])
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.addCleanup(box.deleteLater)
        self.assertEqual("Cancel", box.buttons()[0].text())

    def test_the_diagnostic_says_the_file_is_absent(self):
        report = build_diagnostic_report()

        self.assertIn(f"{QT_TRANSLATION_PREFIX}ausente", report)
        self.assertIn("botões padrão dos diálogos saem em inglês", report)


class DiagnosticTests(unittest.TestCase):
    def test_the_diagnostic_names_the_file_the_package_found(self):
        """A linha que o `tools/ci/smoke_exe.py` le no executavel empacotado.

        A suite roda do codigo-fonte: que o exe **leve** o `.qm` e que o programa
        o ache dentro do bundle so o smoke prova, e e por esta linha. Ela nao
        precisa de janela nenhuma -- o `--diagnostico` sai antes da QApplication.
        """
        if WITHOUT_TRANSLATION:
            self.skipTest(REASON)

        lines = [line for line in build_diagnostic_report().splitlines() if line.startswith(QT_TRANSLATION_PREFIX)]

        self.assertEqual(1, len(lines))
        self.assertTrue(lines[0].endswith(".qm"), lines[0])


class ApplicationDouble(QObject):
    """Dublê da QApplication, e QObject de verdade: o tradutor vira filho dela.

    A QApplication da sessao e unica (`conftest.py`) e `exec()` dela nao
    retornaria; mas um dublê sem QObject nenhum nao serve, porque `install` da a
    posse do tradutor ao programa justamente pela paternidade.
    """

    def __init__(self) -> None:
        super().__init__()
        self.translators: list[object] = []

    def installTranslator(self, translator: object) -> bool:  # noqa: N802 - nome do Qt
        self.translators.append(translator)
        return True

    def exec(self) -> int:
        return 0


class StartUpTests(unittest.TestCase):
    def test_the_start_up_installs_the_translation_on_the_application(self):
        """A abertura instala a traducao na aplicacao que o programa usa.

        Sem este caso, apagar a linha de `__main__` devolveria os botoes ao ingles
        com a suite verde: nada mais no programa carrega tradutor.
        """
        if WITHOUT_TRANSLATION:
            self.skipTest(REASON)
        from pgn_live_editor.__main__ import main

        application = ApplicationDouble()
        self.addCleanup(application.deleteLater)
        # O intervalo de troca do GIL e do processo: `main` o fixa para a interface.
        self.addCleanup(sys.setswitchinterval, sys.getswitchinterval())
        with (
            mock.patch.object(sys, "argv", ["pgn-live-editor"]),
            mock.patch("PyQt6.QtWidgets.QApplication", return_value=application),
            mock.patch("pgn_live_editor.ui.main_window.MainWindow"),
            # O log em arquivo, as acoes de emergencia e os ouvintes de erro sao
            # estado de processo: instalados aqui, sobrariam para a suite inteira.
            mock.patch("pgn_live_editor.services.crash_safety.install"),
            mock.patch("pgn_live_editor.services.crash_safety.add_emergency_action"),
            mock.patch("pgn_live_editor.services.crash_safety.add_error_listener"),
            self.assertRaises(SystemExit) as raised,
        ):
            main()

        self.assertEqual(0, raised.exception.code)
        self.assertEqual(1, len(application.translators), "a abertura nao instalou tradutor nenhum")
        path = application.translators[0].filePath()
        self.assertTrue(path.endswith(".qm"), path)


if __name__ == "__main__":
    unittest.main()
