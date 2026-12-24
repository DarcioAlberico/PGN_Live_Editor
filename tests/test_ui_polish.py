"""Defeitos de acabamento da interface: travamento, atalhos, "Ignorar" sem volta,
asterisco falso, paineis que desobedecem, textos sem acento, pasta dos dialogos
e dialogos que nunca morrem."""

from __future__ import annotations

import ast
import gc
import os
import re
import tempfile
import unittest
from collections import Counter, defaultdict
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pdf_fixture import write_pdf  # noqa: E402
from PyQt6.QtCore import QEvent, Qt, QTimer  # noqa: E402
from PyQt6.QtGui import QAction, QShortcut  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialog, QFileDialog, QInputDialog, QMessageBox  # noqa: E402
from window_driver import open_project, trigger  # noqa: E402

import pgn_live_editor.ui.main_window as main_window_module  # noqa: E402
from pgn_live_editor.services.project_service import Project, save_project  # noqa: E402
from pgn_live_editor.ui.editor_panel import SymbolPaletteDialog  # noqa: E402
from pgn_live_editor.ui.main_window import MainWindow  # noqa: E402
from pgn_live_editor.ui.search_dialog import SearchDialog  # noqa: E402

_app = QApplication.instance() or QApplication([])

TWO_GAMES = '[Event "A"]\n\n1.e4 e5 2.Nf3 *\n\n[Event "B"]\n\n1.d4 d5 2.c4 *\n'


def _when_modal_opens(action):
    """Roda `action(dialogo)` assim que o proximo dialogo modal abrir.

    Sem dialogo aberto, nao faz nada: excecao num slot do Qt derruba o processo,
    e o teste que esperava o dialogo falha pela propria assercao.
    """

    def run():
        dialog = QApplication.activeModalWidget()
        if dialog is not None:
            action(dialog)

    QTimer.singleShot(0, run)


def _flush_deletions():
    for _ in range(2):
        _app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        _app.processEvents()


class _WindowTest(unittest.TestCase):
    def setUp(self):
        self.window = MainWindow()
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.editor_panel.shutdown)

    def show_active(self):
        self.window.show()
        self.window.activateWindow()
        self.assertTrue(QTest.qWaitForWindowActive(self.window))
        self.window.editor_panel.text_edit.setFocus()
        _app.processEvents()

    def count_book_analyses(self):
        pipeline = self.window.editor_panel.async_parser.pipeline
        spy = mock.Mock(wraps=pipeline.analyze_all)
        patcher = mock.patch.object(pipeline, "analyze_all", spy)
        patcher.start()
        self.addCleanup(patcher.stop)
        return spy

    def is_marked_changed(self) -> bool:
        return self.window.windowTitle().startswith("*")


class BookAnalysisOffTheHotPathTests(_WindowTest):
    """Item 1: buscar texto nao analisa o livro; o livro analisado e reaproveitado."""

    def setUp(self):
        super().setUp()
        self.window.editor_panel.load_document_text(TWO_GAMES)

    def search(self, mode: int, *queries: str) -> list[int]:
        found: list[int] = []

        def drive(dialog):
            dialog.mode.setCurrentIndex(mode)
            for query in queries:
                dialog.query.setText(query)
                QTest.keyClick(dialog.query, Qt.Key.Key_Return)
                found.append(dialog.results.count())
            dialog.done(0)

        _when_modal_opens(drive)
        trigger(self.window, "Buscar no documento...")
        return found

    def test_searching_text_does_not_analyze_the_whole_book(self):
        analyses = self.count_book_analyses()

        self.assertEqual([1], self.search(0, "Nf3"))
        self.assertEqual(0, analyses.call_count)

    def test_searching_moves_analyzes_the_book_once(self):
        analyses = self.count_book_analyses()

        self.assertEqual([1, 1], self.search(1, "e4 e5", "d4 d5"))
        self.assertEqual(1, analyses.call_count)

    def test_the_book_analysis_is_reused_until_the_text_changes(self):
        analyses = self.count_book_analyses()

        with mock.patch.object(QMessageBox, "exec", return_value=0):
            trigger(self.window, "Relatório de qualidade")
            trigger(self.window, "Relatório de qualidade")
        self.assertEqual(1, analyses.call_count)

        self.window.editor_panel.text_edit.textCursor().insertText(" ")
        self.assertEqual(2, len(self.window.editor_panel.analyze_whole_book()))
        self.assertEqual(2, analyses.call_count)

    def test_a_wait_cursor_shows_while_the_book_is_analyzed(self):
        pipeline = self.window.editor_panel.async_parser.pipeline
        shapes = []
        original = pipeline.analyze_all

        def analyze_all(raw_text):
            shapes.append(QApplication.overrideCursor().shape())
            return original(raw_text)

        with mock.patch.object(pipeline, "analyze_all", side_effect=analyze_all):
            trigger(self.window, "Analisar o livro inteiro")

        self.assertEqual([Qt.CursorShape.WaitCursor], shapes)
        self.assertIsNone(QApplication.overrideCursor())

    def test_the_wait_cursor_goes_away_when_the_analysis_fails(self):
        pipeline = self.window.editor_panel.async_parser.pipeline
        with mock.patch.object(pipeline, "analyze_all", side_effect=RuntimeError("falhou")):
            with self.assertRaises(RuntimeError):
                self.window.editor_panel.analyze_whole_book()

        self.assertIsNone(QApplication.overrideCursor())


class ShortcutTests(_WindowTest):
    """Item 2: nenhum atalho repetido, e cada um faz o que diz."""

    def test_every_shortcut_in_the_window_is_unique(self):
        window_wide: Counter[str] = Counter()
        per_widget: defaultdict[str, list[object]] = defaultdict(list)
        global_contexts = (Qt.ShortcutContext.WindowShortcut, Qt.ShortcutContext.ApplicationShortcut)
        for action in self.window.findChildren(QAction):
            for sequence in action.shortcuts():
                if action.shortcutContext() in global_contexts:
                    window_wide[sequence.toString()] += 1
                else:
                    per_widget[sequence.toString()].append(action.parent())
        for shortcut in self.window.findChildren(QShortcut):
            if shortcut.context() in global_contexts:
                window_wide[shortcut.key().toString()] += 1
            else:
                per_widget[shortcut.key().toString()].append(shortcut.parent())

        repeated = sorted(key for key, count in window_wide.items() if count > 1)
        repeated += sorted(
            key
            for key, owners in per_widget.items()
            if key in window_wide or len({id(owner) for owner in owners}) < len(owners)
        )
        self.assertEqual([], repeated)

    def test_f10_toggles_the_games_list(self):
        self.window.editor_panel.load_document_text(TWO_GAMES)
        self.show_active()
        self.assertTrue(self.window.games_panel.isVisible())

        QTest.keyClick(self.window.editor_panel.text_edit, Qt.Key.Key_F10)

        self.assertFalse(self.window.games_panel.isVisible())

    def test_shift_f9_opens_the_recognition_queue(self):
        self.show_active()

        QTest.keyClick(self.window.editor_panel.text_edit, Qt.Key.Key_F9, Qt.KeyboardModifier.ShiftModifier)

        self.assertIs(self.window.review_panel, self.window.review_tabs.currentWidget())

    def test_ctrl_f_and_ctrl_shift_f_open_the_search(self):
        opened = []
        for modifiers in (
            Qt.KeyboardModifier.ControlModifier,
            Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier,
        ):
            # Sem tela, a janela nao volta a ser a ativa quando o dialogo fecha.
            self.show_active()
            _when_modal_opens(lambda dialog: (opened.append(type(dialog)), dialog.done(0)))
            QTest.keyClick(self.window.editor_panel.text_edit, Qt.Key.Key_F, modifiers)

        self.assertEqual([SearchDialog, SearchDialog], opened)
        self.assertFalse(self.window.chess_panel.board_flipped)

    def test_ctrl_alt_f_flips_the_board(self):
        self.show_active()

        QTest.keyClick(
            self.window.editor_panel.text_edit,
            Qt.Key.Key_F,
            Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier,
        )

        self.assertTrue(self.window.chess_panel.board_flipped)

    def test_ctrl_return_in_the_pdf_text_sends_it_to_the_editor(self):
        self.window.pdf_panel.setVisible(True)
        self.show_active()
        self.window.pdf_panel.txt_page.setPlainText("1.e4 e5")
        self.window.pdf_panel.txt_page.setFocus()
        _app.processEvents()

        QTest.keyClick(self.window.pdf_panel.txt_page, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)

        self.assertEqual("1.e4 e5", self.window.editor_panel.document_text())


class UnignoreTests(_WindowTest):
    """Item 3: o "Ignorar" tem volta, e o botao diz que vale para o projeto todo."""

    def test_the_ignore_button_says_it_covers_the_whole_project(self):
        self.assertIn("todo o projeto", self.window.issues_panel.btn_ignore.toolTip())

    def test_an_ignored_token_can_be_analyzed_again(self):
        project = Project()
        project.raw_text = "1.e4 e5 2.Nf3 Xf6z"
        project.state.ignored_issue_tokens = ["Xf6z"]
        path = save_project(project, Path(tempfile.mkdtemp()) / "ignorado.plez")
        open_project(self.window, path)
        self.assertNotIn("UNRECOGNIZED_MOVE", [issue.code for issue in self.window.issues_panel.issues])
        self.assertFalse(self.is_marked_changed())

        with mock.patch.object(QInputDialog, "getItem", return_value=("Xf6z", True)):
            trigger(self.window, "Textos ignorados...")

        self.assertEqual([], self.window.project.state.ignored_issue_tokens)
        self.assertIn("UNRECOGNIZED_MOVE", [issue.code for issue in self.window.issues_panel.issues])
        self.assertTrue(self.is_marked_changed())

    def test_cancelling_the_choice_keeps_the_token_ignored(self):
        self.window.project.state.ignored_issue_tokens = ["Xf6z"]

        with mock.patch.object(QInputDialog, "getItem", return_value=("Xf6z", False)):
            trigger(self.window, "Textos ignorados...")

        self.assertEqual(["Xf6z"], self.window.project.state.ignored_issue_tokens)
        self.assertFalse(self.is_marked_changed())


PENDING_DIAGRAM = {
    "pdf_path": "livro.pdf",
    "page": 3,
    "diagram": 1,
    "fen": "8/8/8/4k3/8/8/4P3/4K3 w - - 0 1",
    "min_confidence": 0.5,
    "review": "pending",
}


class UnsavedMarkTests(_WindowTest):
    """Item 4: o "*" so aparece quando algo mudou de verdade."""

    def test_closing_the_diagram_queue_untouched_leaves_the_project_clean(self):
        self.window.project.state.diagram_records = [dict(PENDING_DIAGRAM)]

        _when_modal_opens(lambda dialog: dialog.done(0))
        trigger(self.window, "Fila de revisão de diagramas...")

        self.assertFalse(self.window.is_dirty())
        self.assertFalse(self.is_marked_changed())

    def test_deciding_a_diagram_marks_the_project_changed(self):
        self.window.project.state.diagram_records = [dict(PENDING_DIAGRAM)]

        def accept_first(dialog):
            dialog.table.selectRow(0)
            dialog.btn_accept.click()
            dialog.done(0)

        _when_modal_opens(accept_first)
        trigger(self.window, "Fila de revisão de diagramas...")

        self.assertEqual("accepted", self.window.project.state.diagram_records[0]["review"])
        self.assertTrue(self.is_marked_changed())

    def test_closing_the_dictionary_untouched_leaves_the_project_clean(self):
        _when_modal_opens(lambda dialog: dialog.done(0))
        trigger(self.window, "Dicionário de OCR...")

        self.assertFalse(self.window.is_dirty())
        self.assertFalse(self.is_marked_changed())

    def test_a_new_project_rule_marks_the_project_changed(self):
        def add_rule(dialog):
            dialog.txt_pattern.setText("Zf3")
            dialog.txt_replacement.setText("Nf3")
            dialog.btn_add.click()
            dialog.done(0)

        _when_modal_opens(add_rule)
        trigger(self.window, "Dicionário de OCR...")

        self.assertEqual({"Zf3": "Nf3"}, self.window.project.dictionary.token_map("pt"))
        self.assertTrue(self.is_marked_changed())

    def test_a_rule_written_in_the_dialog_is_used_in_a_book_of_another_notation(self):
        """Fase 94: o caminho da janela do dicionario, com o livro em `en` e as regras em `pt`."""

        def add_rule(dialog):
            dialog.txt_pattern.setText("Bh5")
            dialog.txt_replacement.setText("Bb5")
            dialog.btn_add.click()
            dialog.done(0)

        self.window.editor_panel.set_locale("en")
        self.window.editor_panel.load_document_text("1.e4 e5 2.Nf3 Nc6 3.Bh5")
        self.assertIn("UNRECOGNIZED_MOVE", [issue.code for issue in self.window.issues_panel.issues])

        _when_modal_opens(add_rule)
        trigger(self.window, "Dicionário de OCR...")

        self.assertNotIn("UNRECOGNIZED_MOVE", [issue.code for issue in self.window.issues_panel.issues])


class PanelVisibilityTests(_WindowTest):
    """Item 5: o que o usuario escondeu fica escondido."""

    def test_a_hidden_games_list_stays_hidden_after_the_next_analysis(self):
        self.window.editor_panel.load_document_text(TWO_GAMES)
        self.window.show()
        self.assertTrue(self.window.games_panel.isVisible())

        trigger(self.window, "Mostrar/ocultar lista de partidas")
        self.window.editor_panel.text_edit.textCursor().insertText(" ")
        self.window.editor_panel.reparse_now()

        self.assertFalse(self.window.games_panel.isVisible())

    def test_f9_hides_and_brings_back_the_whole_review_strip(self):
        self.window.show()
        trigger(self.window, "Fila de reconhecimento")

        trigger(self.window, "Mostrar/ocultar alertas")
        self.assertFalse(self.window.review_tabs.isVisible())

        trigger(self.window, "Mostrar/ocultar alertas")
        self.assertTrue(self.window.review_tabs.isVisible())
        self.assertIs(self.window.issues_panel, self.window.review_tabs.currentWidget())


# Palavras que so existem com acento: sem ele, e erro de digitacao na tela.
UNACCENTED = {
    "nao", "voce", "ja", "so", "ha", "ate", "tambem", "estao", "entao", "botao", "avanca",
    "concluida", "preferencias", "hipoteses", "irmas", "visao", "indisponivel", "substituido",
    "canonico", "numeracao", "oes", "posicao", "revisao", "correcao", "especifica",
}  # fmt: skip


def _user_strings(source: str):
    """Literais de string que nao sao docstring nem chave interna (`nao_entendido`)."""
    tree = ast.parse(source)
    docstrings = {
        id(node.body[0].value)
        for node in ast.walk(tree)
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef))
        and node.body
        and isinstance(node.body[0], ast.Expr)
        and isinstance(node.body[0].value, ast.Constant)
    }
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
            if not re.fullmatch(r"[a-z0-9_]+", node.value):
                yield node.lineno, node.value


class UserFacingTextTests(_WindowTest):
    """Item 6: a interface fala portugues, com acento, e da um nome so a cada coisa."""

    def test_user_strings_in_the_interface_keep_their_accents(self):
        found = []
        for path in sorted(Path(main_window_module.__file__).parent.rglob("*.py")):
            for line, text in _user_strings(path.read_text(encoding="utf-8")):
                words = {word.lower() for word in re.findall(r"[A-Za-zÀ-ÿ]+", text)} & UNACCENTED
                if words:
                    found.append(f"{path.name}:{line} {sorted(words)} {text[:60]!r}")
        self.assertEqual([], found)

    def test_the_editor_toolbar_speaks_portuguese(self):
        from PyQt6.QtWidgets import QLabel, QPushButton

        labels = {widget.text() for widget in self.window.editor_panel.findChildren((QLabel, QPushButton))}

        self.assertTrue({"Editor de texto (texto bruto do PDF)", "Juntar linhas", "Inserir cabeçalhos"} <= labels)

    def test_the_diagram_queue_has_one_name_in_the_menus(self):
        names = {
            action.text()
            for action in self.window.findChildren(QAction)
            if "de diagramas" in action.text() and ("revis" in action.text().lower() or "pendên" in action.text())
        }

        self.assertEqual({"Fila de revisão de diagramas..."}, names)


class DialogFolderTests(_WindowTest):
    """Item 7: os dialogos de arquivo abrem onde o trabalho esta."""

    def setUp(self):
        super().setUp()
        self.folder = Path(tempfile.mkdtemp())

    def save_dialog_folder(self) -> Path:
        with mock.patch.object(QFileDialog, "getSaveFileName", return_value=("", "")) as dialog:
            trigger(self.window, "Salvar diagnóstico...")
        return Path(dialog.call_args.args[2]).parent

    def test_they_open_in_the_project_folder(self):
        self.window.project.path = self.folder / "livro.plez"

        self.assertEqual(self.folder, self.save_dialog_folder())

        with mock.patch.object(QFileDialog, "getOpenFileName", return_value=("", "")) as dialog:
            self.window.pdf_panel.choose_pdf()
        self.assertEqual(self.folder, Path(dialog.call_args.args[2]))

    def test_without_a_project_file_they_open_in_the_pdf_folder(self):
        pdf = write_pdf(self.folder / "livro.pdf", [["1.e4 e5"]])
        self.assertFalse(self.window.pdf_panel.open_pdf(pdf))

        self.assertEqual(self.folder, self.save_dialog_folder())


class DialogLifetimeTests(_WindowTest):
    """Item 8: dialogo fechado morre -- e leva junto o que segurava."""

    def test_closed_modal_dialogs_do_not_pile_up(self):
        """O PyQt devolve ao Python o dono de um dialogo em `exec()`: fechado e
        sem referencia, ele morre. Guardar o dialogo num atributo quebraria isso."""
        self.window.editor_panel.load_document_text(TWO_GAMES)
        openers = (
            "Buscar no documento...",
            "Dicionário de OCR...",
            "Fila de revisão de diagramas...",
            "Relatório de qualidade",
        )
        for _round in range(2):
            for opener in openers:
                _when_modal_opens(lambda dialog: dialog.done(0))
                trigger(self.window, opener)
        gc.collect()
        _flush_deletions()

        self.assertEqual([], [type(dialog).__name__ for dialog in self.window.findChildren(QDialog)])

    def test_the_symbol_palette_is_one_window_reopened(self):
        panel = self.window.editor_panel
        for _round in range(3):
            panel.open_symbol_palette()
            for palette in panel.findChildren(SymbolPaletteDialog):
                palette.close()
        gc.collect()
        _flush_deletions()

        self.assertEqual(1, len(panel.findChildren(SymbolPaletteDialog)))


if __name__ == "__main__":
    unittest.main()
