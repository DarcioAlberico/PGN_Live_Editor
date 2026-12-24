"""Os padroes de cabecalho gravados no projeto: editar, ordenar e apagar um deles (Fase 92).

A Fase 82 deixou aberto: sem um exemplo selecionado, so dava para substituir todos.
Roda sem tela; nomes inventados.
"""

from __future__ import annotations

import os
import unittest
from unittest import mock

import _isolation  # noqa: F401

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402
from window_driver import status_messages, trigger  # noqa: E402

from pgn_live_editor.ui.main_window import MainWindow  # noqa: E402
from pgn_live_editor.ui.saved_patterns_dialog import (  # noqa: E402
    COL_OPTIONAL,
    COL_PATTERN,
    SavedPatternsDialog,
)

_app = QApplication.instance() or QApplication([])

BOOK = "12\nFerraz,G – Quintela,A\nLisboa 1985\n1.e4 e5 1-0\n\n13\nQuintela,A – Ferraz,G\nPorto\n1.d4 d5 0-1\n"
NUMBERED = {"nome": "Numerado", "linhas": ["{Round}", "{White} – {Black}", "{Site} {Date}"]}
PLAYERS = {"linhas": ["{White} – {Black}", {"padrao": "{Site}", "opcional": True}]}
BROKEN = {"nome": "Torto", "linhas": ["{Branco Preto}"]}
MENU = "Padrões de cabeçalho do projeto..."


class DialogTests(unittest.TestCase):
    def dialog(self, *payloads) -> SavedPatternsDialog:
        dialog = SavedPatternsDialog(payloads, BOOK)
        self.addCleanup(dialog.deleteLater)
        return dialog

    def labels(self, dialog) -> list[str]:
        return [dialog.list_patterns.item(row).text() for row in range(dialog.list_patterns.count())]

    def test_it_lists_the_patterns_and_shows_the_lines_of_the_chosen_one(self):
        dialog = self.dialog(NUMBERED, PLAYERS)

        self.assertEqual(["1. Numerado", "2. {White} – {Black} / {Site}"], self.labels(dialog))
        self.assertEqual("Numerado", dialog.txt_name.text())
        self.assertEqual(3, dialog.table.rowCount())

        dialog.list_patterns.setCurrentRow(1)

        self.assertEqual("", dialog.txt_name.text())
        self.assertEqual("{Site}", dialog.table.item(1, COL_PATTERN).text())
        self.assertEqual(Qt.CheckState.Checked, dialog.table.item(1, COL_OPTIONAL).checkState())
        self.assertEqual(Qt.CheckState.Unchecked, dialog.table.item(0, COL_OPTIONAL).checkState())
        self.assertEqual([NUMBERED, PLAYERS], dialog.payloads(), "so olhar nao muda nada")

    def test_the_preview_reads_the_whole_book_with_all_of_them(self):
        dialog = self.dialog(NUMBERED)
        self.assertIn("1 bloco(s) lido(s), 1 quase", dialog.lbl_summary.text())

        dialog = self.dialog(NUMBERED, PLAYERS)
        self.assertIn("2 bloco(s) lido(s)", dialog.lbl_summary.text())

    def test_editing_a_line_changes_only_that_pattern(self):
        dialog = self.dialog(PLAYERS, NUMBERED)
        dialog.list_patterns.setCurrentRow(1)

        dialog.table.item(2, COL_PATTERN).setText("{Site}")
        dialog.refresh()

        self.assertEqual(
            [PLAYERS, NUMBERED | {"linhas": ["{Round}", "{White} – {Black}", "{Site}"]}], dialog.payloads()
        )
        self.assertEqual(3, len(NUMBERED["linhas"]))
        self.assertEqual("{Site} {Date}", NUMBERED["linhas"][2], "o projeto so muda ao gravar")

    def test_the_optional_mark_and_the_name_are_kept(self):
        dialog = self.dialog(NUMBERED)

        dialog.table.item(2, COL_OPTIONAL).setCheckState(Qt.CheckState.Checked)
        dialog.txt_name.setText("Outro nome")
        dialog.txt_name.textEdited.emit("Outro nome")
        dialog.refresh()

        self.assertEqual(
            [
                {
                    "nome": "Outro nome",
                    "linhas": ["{Round}", "{White} – {Black}", {"padrao": "{Site} {Date}", "opcional": True}],
                }
            ],
            dialog.payloads(),
        )
        self.assertEqual(["1. Outro nome"], self.labels(dialog))
        self.assertIn("2 bloco(s) lido(s)", dialog.lbl_summary.text())

    def test_a_new_line_goes_below_the_chosen_one_and_a_blank_one_leaves_the_pattern(self):
        dialog = self.dialog(NUMBERED)
        dialog.table.setCurrentCell(0, COL_PATTERN)
        dialog.add_line("{Event}", optional=True)
        self.assertEqual({"padrao": "{Event}", "opcional": True}, dialog.payloads()[0]["linhas"][1])

        dialog.table.item(1, COL_PATTERN).setText("  ")
        self.assertEqual([NUMBERED], dialog.payloads())

    def test_deleting_takes_only_the_chosen_one(self):
        dialog = self.dialog(NUMBERED, PLAYERS, BROKEN)
        dialog.list_patterns.setCurrentRow(1)

        dialog.btn_delete.click()

        self.assertEqual([NUMBERED, BROKEN], dialog.payloads())
        self.assertEqual("Torto", dialog.txt_name.text(), "a escolha passa ao seguinte")

    def test_deleting_the_last_one_leaves_nothing_to_edit(self):
        dialog = self.dialog(NUMBERED)

        dialog.btn_delete.click()

        self.assertEqual([], dialog.payloads())
        self.assertEqual((0, ""), (dialog.table.rowCount(), dialog.txt_name.text()))
        for widget in (dialog.btn_delete, dialog.btn_line, dialog.btn_up, dialog.btn_down, dialog.txt_name):
            self.assertFalse(widget.isEnabled())
        self.assertTrue(dialog.ok_button.isEnabled())
        self.assertIn("0 bloco(s) lido(s)", dialog.lbl_summary.text())

    def test_the_order_can_change_and_the_first_one_wins(self):
        dialog = self.dialog(NUMBERED, PLAYERS)
        self.assertFalse(dialog.btn_up.isEnabled())
        first = dialog.list_preview.item(0).text()
        dialog.move_pattern(-1)
        self.assertEqual([NUMBERED, PLAYERS], dialog.payloads(), "o primeiro nao da a volta para o fim")

        dialog.btn_down.click()

        self.assertEqual([PLAYERS, NUMBERED], dialog.payloads())
        self.assertEqual((1, "Numerado"), (dialog.list_patterns.currentRow(), dialog.txt_name.text()))
        self.assertFalse(dialog.btn_down.isEnabled())
        self.assertIn("Round=12", first)

        dialog.btn_up.click()
        self.assertEqual([NUMBERED, PLAYERS], dialog.payloads())

    def test_a_pattern_the_project_cannot_read_is_shown_and_does_not_block_the_others(self):
        dialog = self.dialog(BROKEN, NUMBERED)

        self.assertIn("não é nome de tag", dialog.lbl_error.text())
        self.assertEqual("{Branco Preto}", dialog.table.item(0, COL_PATTERN).text())
        self.assertTrue(dialog.ok_button.isEnabled())
        self.assertIn("1 bloco(s) lido(s)", dialog.lbl_summary.text())

        dialog.table.item(0, COL_PATTERN).setText("{White} – {Black}")
        dialog.refresh()
        self.assertFalse(dialog.lbl_error.isVisibleTo(dialog))

    def test_json_of_another_shape_is_shown_as_an_error(self):
        dialog = self.dialog({"linhas": 3}, {"linhas": [7]}, {})

        self.assertEqual(3, dialog.lbl_error.text().count("Padrão "))
        self.assertEqual([{"linhas": 3}, {"linhas": [7]}, {}], dialog.payloads())

    def test_an_error_the_person_just_wrote_blocks_saving(self):
        dialog = self.dialog(NUMBERED)
        dialog.table.item(1, COL_PATTERN).setText("{White} – {White}")

        dialog.accept()  # antes de a previa responder

        self.assertNotEqual(SavedPatternsDialog.DialogCode.Accepted, dialog.result())
        self.assertFalse(dialog.ok_button.isEnabled())
        self.assertIn("aparece duas vezes", dialog.lbl_error.text())

    def test_double_click_asks_the_editor_for_the_line(self):
        dialog = self.dialog(NUMBERED)
        asked: list[int] = []
        dialog.line_requested.connect(asked.append)

        dialog.list_preview.itemDoubleClicked.emit(dialog.list_preview.item(1))

        self.assertEqual([7], asked)


class WindowTests(unittest.TestCase):
    def setUp(self):
        self.window = MainWindow()
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.editor_panel.shutdown)
        self.window.editor_panel.load_document_text(BOOK)
        self.window.project.raw_text = BOOK
        self.state = self.window.project.state
        self.messages = status_messages(self.window)

    def manage(self, gesture, code=SavedPatternsDialog.DialogCode.Accepted) -> None:
        def run(dialog):
            gesture(dialog)
            return code

        with mock.patch.object(SavedPatternsDialog, "exec", new=run):
            trigger(self.window, MENU)

    def test_without_patterns_it_says_how_to_teach_one(self):
        with mock.patch.object(SavedPatternsDialog, "exec") as exec_:
            trigger(self.window, MENU)

        exec_.assert_not_called()
        self.assertIn("Ctrl+Shift+H", self.messages[-1])

    def test_saving_changes_the_project_and_not_the_text(self):
        self.state.header_patterns = [NUMBERED, PLAYERS]

        self.manage(lambda dialog: dialog.delete_pattern())

        self.assertEqual([PLAYERS], self.state.header_patterns)
        self.assertTrue(self.window.is_dirty())
        self.assertEqual(BOOK, self.window.editor_panel.document_text())
        self.assertIn("1 no total", self.messages[-1])

    def test_cancelling_or_changing_nothing_leaves_the_project_clean(self):
        self.state.header_patterns = [NUMBERED, PLAYERS]

        self.manage(lambda dialog: dialog.delete_pattern(), SavedPatternsDialog.DialogCode.Rejected)
        self.manage(lambda dialog: None)

        self.assertEqual([NUMBERED, PLAYERS], self.state.header_patterns)
        self.assertFalse(self.window.is_dirty())

    def test_the_preview_takes_the_editor_to_the_line(self):
        self.state.header_patterns = [NUMBERED]

        self.manage(lambda dialog: dialog.line_requested.emit(1))

        self.assertEqual("Ferraz,G – Quintela,A", self.window.editor_panel.text_edit.textCursor().selectedText())


if __name__ == "__main__":
    unittest.main()
