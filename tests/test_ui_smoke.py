"""Testes de fumaca da interface (rodam sem tela, com QT_QPA_PLATFORM=offscreen)."""

from __future__ import annotations

import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtGui import QTextCursor  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QMessageBox  # noqa: E402

# `tests/` nao e pacote: o discover (e o pytest) poem a pasta no sys.path.
from test_engine import HANGING_KNIGHT_FEN, shallow_search  # noqa: E402
from window_driver import (  # noqa: E402
    choose_preferences,
    requested_scan,
    save_project_as,
    trigger,
)

from pgn_live_editor.core.issues import ENGINE_PREFERENCE, SUSPECT_BLUNDER  # noqa: E402
from pgn_live_editor.services.engine_service import (  # noqa: E402
    EngineSettings,
    scan_game,
)
from pgn_live_editor.services.preferences_service import (  # noqa: E402
    THEME_DARK,
    THEME_LIGHT,
    load_preferences,
    save_preferences,
)
from pgn_live_editor.services.project_service import load_project  # noqa: E402
from pgn_live_editor.ui import header_dialog  # noqa: E402
from pgn_live_editor.ui.dictionary_dialog import DictionaryDialog  # noqa: E402
from pgn_live_editor.ui.editor_panel import EditorPanel  # noqa: E402
from pgn_live_editor.ui.header_dialog import HeaderDialog  # noqa: E402
from pgn_live_editor.ui.main_window import MainWindow  # noqa: E402

BOOK_TEXT = "{Defesa Siciliana} 1.e4 c5 2.Nf3 e6 3.d4 cxd4 (3... Nf6 4.e5) 4.Nxd4"
HEADER_DIALOG_LOGGER = "pgn_live_editor.ui.header_dialog"

_app = QApplication.instance() or QApplication([])


class EditorPanelEditingTests(unittest.TestCase):
    def setUp(self):
        self.panel = EditorPanel()
        self.addCleanup(self.panel.deleteLater)

    def test_join_lines_keeps_undo_history(self):
        """Antes, `setPlainText` apagava a pilha de Ctrl+Z."""
        self.panel.load_document_text("1.e4 e5\n2.Nf3 Nc6")

        self.panel.action_join_lines()
        self.assertEqual("1.e4 e5 2.Nf3 Nc6", self.panel.document_text())

        self.assertTrue(self.panel.text_edit.document().isUndoAvailable())
        self.panel.text_edit.undo()
        self.assertEqual("1.e4 e5\n2.Nf3 Nc6", self.panel.document_text())

    def test_insert_headers_keeps_undo_history(self):
        self.panel.load_document_text("1.e4 e5")

        self.panel.insert_default_headers()
        self.assertIn('[Event "PGN Live Editor Export"]', self.panel.document_text())

        self.panel.text_edit.undo()
        self.assertEqual("1.e4 e5", self.panel.document_text())

    def test_replace_all_text_keeps_the_cursor_where_it_was(self):
        self.panel.load_document_text("1.e4 e5 2.Nf3 Nc6")
        cursor = self.panel.text_edit.textCursor()
        cursor.setPosition(8)
        self.panel.text_edit.setTextCursor(cursor)

        self.panel.replace_all_text("1.e4 e5 2.Nf3 Nc6 3.Bb5")

        self.assertEqual(8, self.panel.cursor_position())

    def test_replace_span_is_undoable_and_reparses(self):
        self.panel.load_document_text("1.e4 e5 2.Nf3 Nc6")

        self.panel.replace_span(0, 4, "1.d4")

        self.assertTrue(self.panel.document_text().startswith("1.d4"))
        self.panel.text_edit.undo()
        self.assertTrue(self.panel.document_text().startswith("1.e4"))

    def test_fen_header_sets_the_starting_position(self):
        """Fragmento de livro que parte de um diagrama."""
        self.panel.load_document_text('[FEN "8/8/8/4k3/8/8/4P3/4K3 w - - 0 1"]\n[SetUp "1"]\n\n1.e4 Kf6 2.e5+ Kf5')

        self.assertEqual("8/8/8/4k3/8/8/4P3/4K3 w - - 0 1", self.panel.current_start_fen)
        self.assertEqual(["e4", "Kf6", "e5+", "Kf5"], [move.display_san for move in self.panel.current_ast.moves])
        self.assertTrue(all(move.is_valid for move in self.panel.current_ast.moves))

    def test_invalid_fen_falls_back_to_the_initial_position(self):
        self.panel.load_document_text('[FEN "isto não e um fen"]\n\n1.e4 e5')

        self.assertEqual(["e4", "e5"], [move.display_san for move in self.panel.current_ast.moves])


class EditorGestureTests(unittest.TestCase):
    """Fase 3: transcrever sem digitar delimitador nenhum."""

    def setUp(self):
        self.panel = EditorPanel()
        self.addCleanup(self.panel.deleteLater)

    def _select(self, start: int, end: int):
        cursor = self.panel.text_edit.textCursor()
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        self.panel.text_edit.setTextCursor(cursor)

    def _place(self, position: int):
        cursor = self.panel.text_edit.textCursor()
        cursor.setPosition(position)
        self.panel.text_edit.setTextCursor(cursor)

    def test_wrap_comment_gesture(self):
        text = "1.e4 e5 as brancas ficam melhor 2.Nf3"
        self.panel.load_document_text(text)
        self._select(text.index("as brancas"), text.index(" 2.Nf3"))

        self.panel.action_wrap_comment()

        self.assertEqual("1.e4 e5 {as brancas ficam melhor} 2.Nf3", self.panel.document_text())

    def test_wrap_variation_gesture_adds_the_move_number(self):
        text = "1.e4 e5 2.Nf3 Nc6 3.Bb5 a6"
        self.panel.load_document_text(text)
        self._select(text.index("Nc6"), text.index(" 3.Bb5"))

        self.panel.action_wrap_variation()

        self.assertEqual("1.e4 e5 2.Nf3 (2... Nc6) 3.Bb5 a6", self.panel.document_text())

    def test_a_gesture_is_a_single_undo_step(self):
        text = "1.e4 e5 2.Nf3 Nc6 Bb5"
        self.panel.load_document_text(text)
        self._select(text.index("Nc6"), text.index("Nc6") + 3)

        self.panel.action_wrap_variation()
        self.assertNotEqual(text, self.panel.document_text())

        self.panel.text_edit.undo()
        self.assertEqual(text, self.panel.document_text())

    def test_unwrap_gesture(self):
        text = "1.e4 e5 {um comentário} 2.Nf3"
        self.panel.load_document_text(text)
        self._place(text.index("comentário"))

        self.panel.action_unwrap()

        self.assertEqual("1.e4 e5 um comentário 2.Nf3", self.panel.document_text())

    def test_paragraph_to_comment_gesture(self):
        text = "1.e4 e5 2.Nf3 recurso tatico fortissimo 3.Bb5"
        self.panel.load_document_text(text)
        self._place(text.index("tatico"))

        self.panel.action_paragraph_to_comment()

        self.assertEqual("1.e4 e5 2.Nf3 {recurso tatico fortissimo} 3.Bb5", self.panel.document_text())

    def test_convert_to_algebraic_without_a_selection_takes_the_line_of_the_cursor(self):
        text = "1.e4 e5 2.Nf3 Nc6\n\n3. B5C, C3BR\n"
        self.panel.load_document_text(text)
        self._place(text.index("C3BR"))

        self.panel.action_convert_to_algebraic()

        self.assertEqual("1.e4 e5 2.Nf3 Nc6\n\n3. Bb5 Nf6\n", self.panel.document_text())

    def test_convert_to_algebraic_keeps_the_move_read_without_certainty(self):
        """`C3B` sai de `AUTO_CORRECTED`: a continuacao escolheu f3, nao o texto do livro."""
        text = "1. d4 d5 2. a3 Bg4 3. C3B, BXC\n"
        self.panel.load_document_text(text)
        self._place(text.index("C3B"))

        message = self.panel.action_convert_to_algebraic()

        self.assertEqual("1. d4 d5 2. a3 Bg4 3. C3B Bxf3\n", self.panel.document_text())
        self.assertIn("1 lance(s) lido(s) sem certeza", message)

    def test_renumber_gesture_repairs_the_whole_document(self):
        self.panel.load_document_text("1.e4 e5 7.Nf3 Nc6 3.Bb5 (9.Bc4 d6)")

        self.panel.action_renumber()

        self.assertEqual("1. e4 e5 2. Nf3 Nc6 3. Bb5 (3. Bc4 d6)", self.panel.document_text())

    def test_typing_an_opening_brace_wraps_the_selection(self):
        text = "1.e4 e5 comentário solto 2.Nf3"
        self.panel.load_document_text(text)
        self._select(text.index("comentário"), text.index(" 2.Nf3"))

        QTest.keyClicks(self.panel.text_edit, "{")

        self.assertEqual("1.e4 e5 {comentário solto} 2.Nf3", self.panel.document_text())

    def test_typing_an_opening_brace_auto_closes_it(self):
        self.panel.load_document_text("1.e4 e5 ")
        self._place(len("1.e4 e5 "))

        QTest.keyClicks(self.panel.text_edit, "{")

        self.assertEqual("1.e4 e5 {}", self.panel.document_text())
        self.assertEqual(len("1.e4 e5 {"), self.panel.cursor_position())

    def test_typing_the_closing_brace_steps_over_it(self):
        self.panel.load_document_text("1.e4 e5 ")
        self._place(len("1.e4 e5 "))

        QTest.keyClicks(self.panel.text_edit, "{nota}")

        self.assertEqual("1.e4 e5 {nota}", self.panel.document_text())

    def test_balance_check_finds_the_unclosed_paren(self):
        self.panel.load_document_text("1.e4 (2.Nf3 Nc6")

        problems = self.panel.balance_problems()

        self.assertEqual(1, len(problems))
        self.assertEqual(5, problems[0].position)


class MainWindowSmokeTests(unittest.TestCase):
    def setUp(self):
        self.window = MainWindow()
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.editor_panel.shutdown)

    def test_window_builds_and_wires_the_panels(self):
        self.window.editor_panel.load_document_text(BOOK_TEXT)

        self.assertEqual(9, len(self.window.chess_panel.entries))
        self.assertEqual("*", self.window.chess_panel.game_ast.result or "*")

    def test_board_navigation_moves_the_position(self):
        self.window.editor_panel.load_document_text(BOOK_TEXT)
        panel = self.window.chess_panel

        panel.go_next()
        panel.go_next()

        self.assertEqual("e4", panel.entries[panel.current_entry_index - 1].node.display_san)
        self.assertGreater(panel.board.fullmove_number, 1)

    def test_flip_board_toggles_orientation(self):
        panel = self.window.chess_panel
        self.assertFalse(panel.board_flipped)

        panel.flip_board()
        self.assertTrue(panel.board_flipped)

    def test_issues_panel_shows_what_the_parser_did(self):
        self.window.editor_panel.load_document_text("1.e4 e5 2.d4 4Jc6 3.C3B")
        panel = self.window.issues_panel

        codes = [issue.code for issue in panel.issues]
        self.assertIn("AUTO_CORRECTED", codes)
        self.assertIn("AMBIGUOUS_MOVE", codes)
        self.assertGreater(panel.table.rowCount(), 0)
        self.assertIn("aviso", panel.lbl_summary.text())

    def test_accepting_a_correction_rewrites_the_raw_text_and_clears_the_alert(self):
        # `Bh5` nao joga, e `Bb5` fica de hipotese do erro: aceitar e um clique (Fase 69).
        self.window.editor_panel.load_document_text("1.e4 e5 2.Nf3 Nc6 3.Bh5")
        panel = self.window.issues_panel

        issue = next(issue for issue in panel.issues if issue.code == "UNRECOGNIZED_MOVE")
        self.window.issues_panel.accept_requested_signal.emit(issue)

        self.assertEqual("1.e4 e5 2.Nf3 Nc6 3.Bb5", self.window.editor_panel.document_text())
        self.assertEqual([], panel.issues)

    def test_turning_an_unrecognized_token_into_a_comment(self):
        self.window.editor_panel.load_document_text("1.e4 e5 2.Nf3 Xf6z")
        panel = self.window.issues_panel

        issue = next(issue for issue in panel.issues if issue.code == "UNRECOGNIZED_MOVE")
        self.window.issues_panel.comment_requested_signal.emit(issue)

        self.assertEqual("1.e4 e5 2.Nf3 {Xf6z}", self.window.editor_panel.document_text())
        self.assertEqual([], panel.issues)

    def test_learning_a_correction_applies_it_from_then_on(self):
        self.window.editor_panel.load_document_text("1.e4 e5 2.Nf3 Nc6 3.Bh5")
        panel = self.window.issues_panel

        issue = next(issue for issue in panel.issues if issue.code == "UNRECOGNIZED_MOVE")
        self.window.issues_panel.learn_requested_signal.emit(issue)

        self.assertEqual({"Bh5": "Bb5"}, self.window.project.dictionary.token_map("pt"))
        # Agora a mesma leitura entra com confianca de dicionario, sem pedir revisao.
        self.assertEqual([], [i for i in panel.issues if i.severity == "warning"])
        self.assertFalse(self.window.editor_panel.current_ast.moves[-1].needs_review)

    def test_ignoring_a_token_silences_it_for_the_project(self):
        self.window.editor_panel.load_document_text("1.e4 e5 2.Nf3 Xf6z")
        panel = self.window.issues_panel

        issue = next(issue for issue in panel.issues if issue.code == "UNRECOGNIZED_MOVE")
        self.window.issues_panel.ignore_requested_signal.emit(issue)

        self.assertIn("Xf6z", self.window.project.state.ignored_issue_tokens)
        self.assertEqual([], panel.issues)

    def test_invalid_date_header_is_reported(self):
        self.window.editor_panel.load_document_text('[Date "1945"]\n\n1.e4 e5')

        codes = [issue.code for issue in self.window.issues_panel.issues]
        self.assertIn("INVALID_DATE", codes)

    def test_dirty_flag_tracks_unsaved_work(self):
        self.assertFalse(self.window.is_dirty())

        self.window.editor_panel.load_document_text(BOOK_TEXT)
        self.assertTrue(self.window.is_dirty())

        self.window.project.raw_text = BOOK_TEXT
        self.assertFalse(self.window.is_dirty())


BOOK_DOCUMENT = (
    '[Event "Torneio"]\n[Site "Moscou"]\n[White "Smyslov"]\n[Black "Rudakovsky"]\n[Result "1-0"]\n'
    "\n1.e4 c5 2.Nf3 e6 1-0\n"
    "\n=== Estudo 2 ===\n"
    '[FEN "8/8/8/4k3/8/8/4P3/4K3 w - - 0 1"]\n[SetUp "1"]\n'
    "\n1.e4 Kf6 2.e5+ Kf5 *\n"
)


class DictionaryInTheWindowTests(unittest.TestCase):
    """Fase 5: o dicionario aprendiz."""

    def setUp(self):
        self.window = MainWindow()
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.editor_panel.shutdown)

    def _rejected_issue(self):
        self.window.editor_panel.load_document_text("1.e4 e5 2.Nf3 Nc6 3.Bh5")
        return next(issue for issue in self.window.issues_panel.issues if issue.code == "UNRECOGNIZED_MOVE")

    def _accept_the_hypothesis(self):
        self.window.issues_panel.accept_requested_signal.emit(self._rejected_issue())

    def test_the_third_acceptance_offers_to_learn_the_correction(self):
        counters = self.window.project.state.accepted_corrections

        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes) as asked:
            for _ in range(2):
                self._accept_the_hypothesis()
            self.assertEqual(0, asked.call_count, "duas vezes ainda e coincidencia")

            self._accept_the_hypothesis()
            self.assertEqual(1, asked.call_count, "na terceira, o programa pergunta")

        self.assertEqual(3, counters["Bh5→Bb5"])
        self.assertEqual({"Bh5": "Bb5"}, self.window.project.dictionary.token_map("pt"))

    def _main_line_issue(self):
        """Fase 95: texto em portugues, partida em ingles (o fluxo das partidas Smyslov)."""
        editor = self.window.editor_panel
        editor.configure_recognition("pt", self.window.dictionary_service.merged(), [], main_line_locale="en")
        editor.load_document_text("1.e4 e5 2.Nf3 Nc6 3.Bz5 {As brancas cravam.} a6")
        editor.reparse_now()
        return next(issue for issue in self.window.issues_panel.issues if issue.raw_text == "Bz5")

    def test_the_offer_learns_in_the_language_of_the_main_line(self):
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            for _ in range(3):
                self.window.issues_panel.accept_requested_signal.emit(self._main_line_issue())

        self.assertEqual({"Bz5": "Bb5"}, self.window.project.dictionary.token_map("en"))
        self.assertEqual({}, self.window.project.dictionary.token_map("pt"))

    def test_a_rule_learned_from_the_main_line_is_kept_in_its_language(self):
        """A regra vale na linha onde o lance estava, e a analise seguinte a usa."""
        editor = self.window.editor_panel

        self.window.issues_panel.learn_requested_signal.emit(self._main_line_issue())
        editor.reparse_now()

        self.assertEqual({"Bz5": "Bb5"}, self.window.project.dictionary.token_map("en"))
        self.assertEqual({}, self.window.project.dictionary.token_map("pt"))
        codes = [found.code for found in self.window.issues_panel.issues if found.raw_text == "Bz5"]
        self.assertEqual(["AUTO_CORRECTED"], codes)

    def test_declining_the_offer_leaves_the_dictionary_alone(self):
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            for _ in range(3):
                self._accept_the_hypothesis()

        self.assertEqual(0, len(self.window.project.dictionary))

    def test_the_dialog_lists_the_three_layers_with_their_reach(self):
        self.window.editor_panel.load_document_text("1.e4 e5 2.Nf3 Nc6 3.Bh5 Bh5")
        issue = next(issue for issue in self.window.issues_panel.issues if issue.raw_text == "Bh5")
        self.window.issues_panel.learn_requested_signal.emit(issue)

        dialog = DictionaryDialog(
            self.window.dictionary_service,
            self.window.editor_panel.document_text(),
            locales=("pt",),
        )
        self.addCleanup(dialog.deleteLater)

        rows = [(entry.layer, entry.pattern, count) for entry, count, _ in dialog._rows]
        self.assertIn(("projeto", "Bh5", 2), rows)
        self.assertTrue(any(layer == "base" for layer, _pattern, _count in rows))

    def test_the_dialog_writes_a_typed_rule_in_every_project_language(self):
        """Fase 95: sem alerta nao ha linha que diga o idioma; a regra vale no texto e na partida."""
        editor = self.window.editor_panel
        editor.configure_recognition("pt", self.window.dictionary_service.merged(), [], main_line_locale="en")
        opened = []

        def type_a_rule(dialog):
            dialog.txt_pattern.setText("Bz5")
            dialog.txt_replacement.setText("Bb5")
            dialog._add_entry()
            opened.append(dialog)

        with mock.patch.object(DictionaryDialog, "exec", type_a_rule):
            trigger(self.window, "Dicionário de OCR...")

        self.assertEqual(("pt", "en"), opened[0].locales)
        rules = sorted((entry.locale, entry.pattern) for entry in self.window.project.dictionary)
        self.assertEqual([("en", "Bz5"), ("pt", "Bz5")], rules)
        languages = [opened[0].table.item(row, 2).text() for row in range(opened[0].table.rowCount())]
        self.assertIn("Inglês", languages)
        self.assertIn("Português", languages)

    def test_intact_layers_show_no_warning_in_the_dialog(self):
        dialog = DictionaryDialog(self.window.dictionary_service, locales=("pt",))
        self.addCleanup(dialog.deleteLater)

        # `isVisibleTo` responde sem precisar abrir o dialogo de verdade.
        self.assertFalse(dialog.lbl_layers.isVisibleTo(dialog))
        self.assertEqual("", dialog.lbl_layers.text())

    def test_a_broken_embedded_layer_is_said_in_the_dialog(self):
        """A camada de baixo encolheu: o dialogo e onde o usuario ve as camadas (R-906)."""
        service = self.window.dictionary_service
        service.base_warnings = ["substitutions.json: não deu para ler; valem só as 7 embutidas."]

        dialog = DictionaryDialog(service, locales=("pt",))
        self.addCleanup(dialog.deleteLater)

        self.assertIn("substitutions.json", dialog.lbl_layers.text())
        self.assertTrue(dialog.lbl_layers.isVisibleTo(dialog))

    def test_a_broken_user_layer_is_said_in_the_dialog_too(self):
        """O dicionario do usuario voltou vazio: a mesma linha serve, a camada e outra (R-906)."""
        service = self.window.dictionary_service
        service.user_warnings = ["dictionary.json: não deu para ler; o dicionário salvo não vale nesta sessão."]

        dialog = DictionaryDialog(service, locales=("pt",))
        self.addCleanup(dialog.deleteLater)

        self.assertIn("dictionary.json", dialog.lbl_layers.text())
        self.assertTrue(dialog.lbl_layers.isVisibleTo(dialog))


REVIEW_MODE = "Dupla visão: só o que foi mexido"


class ReviewModeTests(unittest.TestCase):
    """Fase 5: dupla visao -- o que foi mexido contra o que so foi confirmado."""

    def setUp(self):
        self.window = MainWindow()
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.editor_panel.shutdown)

    def test_the_counts_separate_confirmed_from_touched(self):
        # `C3B` serve aos dois cavalos e entra em carater provisorio; o resto entra sem duvida.
        self.window.editor_panel.load_document_text("1.e4 e5 2.d4 exd4 3.C3B")

        counts = self.window.editor_panel.touch_counts()

        self.assertEqual(4, counts["confirmado"])
        self.assertEqual(1, counts["por_conferir"])
        self.assertEqual(0, counts["nao_entendido"])

    def test_an_unreadable_move_is_counted_apart(self):
        self.window.editor_panel.load_document_text("1.e4 e5 2.Nf3 Xf6z")

        self.assertEqual(1, self.window.editor_panel.touch_counts()["nao_entendido"])

    def test_turning_the_mode_on_dims_what_was_only_confirmed(self):
        self.window.editor_panel.load_document_text("1.e4 e5 2.d4 exd4 3.C3B")
        self.assertFalse(self.window.editor_panel.review_mode)

        trigger(self.window, REVIEW_MODE)

        self.assertTrue(self.window.editor_panel.review_mode)
        self.assertIn("confirmados 4", self.window.lbl_touched.text())
        self.assertIn("por conferir 1", self.window.lbl_touched.text())

    def test_turning_it_off_clears_the_status(self):
        self.window.editor_panel.load_document_text("1.e4 e5")
        trigger(self.window, REVIEW_MODE)

        trigger(self.window, REVIEW_MODE)

        self.assertFalse(self.window.editor_panel.review_mode)
        self.assertEqual("", self.window.lbl_touched.text())

    def test_the_counts_cover_the_whole_book_not_just_the_current_game(self):
        self.window.editor_panel.load_document_text("1.e4 e5 2.Nf3 Nc6\n\n=== Partida 2 ===\n\n1.d4 d5 2.c4")
        self.window.editor_panel.analyze_whole_book()

        counts = self.window.editor_panel.touch_counts()

        self.assertEqual(7, counts["confirmado"])


SCANNED_GAME = f'[FEN "{HANGING_KNIGHT_FEN}"]\n[SetUp "1"]\n\n1. Nd5'


class EngineIssuesInTheWindowTests(unittest.TestCase):
    """Fase 5: a suspeita do motor convive com os alertas do parser.

    Nenhum teste aqui abre motor nenhum: a varredura roda com o avaliador
    material dos testes de `test_engine`, e o que se verifica e a costura com a
    janela -- os alertas entram na lista, sobrevivem a uma edicao acima e somem
    quando a partida deles muda.
    """

    GAME = "1. Nd5"

    def setUp(self):
        self.window = MainWindow()
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.editor_panel.shutdown)

    def test_the_chosen_engine_survives_a_restart(self):
        from PyQt6.QtWidgets import QFileDialog

        chosen = Path(tempfile.mkdtemp()) / "meu_motor.exe"
        chosen.write_bytes(b"")
        with mock.patch.object(QFileDialog, "getOpenFileName", return_value=(str(chosen), "")):
            trigger(self.window, "Motor de xadrez...")

        reopened = MainWindow()
        self.addCleanup(reopened.deleteLater)
        self.addCleanup(reopened.editor_panel.shutdown)
        reopened.editor_panel.load_document_text(self.GAME)

        _ast, _start_fen, settings = requested_scan(reopened)
        self.assertEqual(str(chosen), settings.path)

    def _scan(self, text: str = "") -> None:
        """Pede a conferencia pelo menu e entrega o resultado, sem o processo do motor."""
        self.window.editor_panel.load_document_text(text or self.GAME)
        ast, start_fen, _settings = requested_scan(self.window)
        report = scan_game(ast, start_fen, shallow_search, EngineSettings(threshold_cp=250))
        self.window.engine_scanner.finished_signal.emit(report)
        return report

    def test_a_suspect_move_reaches_the_issues_panel(self):
        self._scan(f'[FEN "{HANGING_KNIGHT_FEN}"]\n[SetUp "1"]\n\n{self.GAME}')

        codes = [issue.code for issue in self.window.issues_panel.issues]
        self.assertIn(SUSPECT_BLUNDER, codes)
        self.assertGreater(self.window.issues_panel.table.rowCount(), 0)

    def test_accepting_the_engine_suggestion_rewrites_the_raw_text(self):
        self._scan(f'[FEN "{HANGING_KNIGHT_FEN}"]\n[SetUp "1"]\n\n{self.GAME}')

        issue = next(i for i in self.window.issues_panel.issues if i.code == SUSPECT_BLUNDER)
        self.assertEqual(issue.best_candidate.san, "Nd1")

        self.window.issues_panel.accept_requested_signal.emit(issue)
        self.assertIn("1. Nd1", self.window.editor_panel.document_text())

    def test_dismissing_a_suspicion_does_not_touch_the_text(self):
        """'Ignorar' um alerta do motor nao pode virar token silenciado no parser."""
        self._scan(f'[FEN "{HANGING_KNIGHT_FEN}"]\n[SetUp "1"]\n\n{self.GAME}')
        before = self.window.editor_panel.document_text()

        issue = next(i for i in self.window.issues_panel.issues if i.code == SUSPECT_BLUNDER)
        self.window.issues_panel.ignore_requested_signal.emit(issue)

        self.assertEqual(before, self.window.editor_panel.document_text())
        self.assertEqual([], self.window.project.state.ignored_issue_tokens)
        self.assertNotIn(SUSPECT_BLUNDER, [i.code for i in self.window.issues_panel.issues])

    def test_dismissing_an_engine_preference_does_not_silence_the_token(self):
        """'Ignorar' a preferencia do motor entre leituras so a tira da lista."""
        self.window.editor_panel.set_locale("en")
        fen = "6k1/8/4p3/8/7N/3N4/8/6K1 w - - 0 1"
        self._scan(f'[FEN "{fen}"]\n[SetUp "1"]\n\n1. N-B5')

        issue = next(i for i in self.window.issues_panel.issues if i.code == ENGINE_PREFERENCE)
        self.window.issues_panel.ignore_requested_signal.emit(issue)

        self.assertEqual([], self.window.project.state.ignored_issue_tokens)
        self.assertNotIn(ENGINE_PREFERENCE, [i.code for i in self.window.issues_panel.issues])

    def test_editing_the_scanned_game_drops_the_stale_suspicion(self):
        self._scan(SCANNED_GAME)
        self.assertIn(SUSPECT_BLUNDER, [i.code for i in self.window.issues_panel.issues])

        # O lance conferido mudou: o alerta falava de outro texto.
        self.window.editor_panel.load_document_text(f'[FEN "{HANGING_KNIGHT_FEN}"]\n[SetUp "1"]\n\n1. Nd1')
        self.window.editor_panel.reparse_now()
        self.assertNotIn(SUSPECT_BLUNDER, [i.code for i in self.window.issues_panel.issues])

        # E nao volta com o texto antigo: a varredura foi esquecida, nao escondida.
        self.window.editor_panel.load_document_text(SCANNED_GAME)
        self.window.editor_panel.reparse_now()
        self.assertNotIn(SUSPECT_BLUNDER, [i.code for i in self.window.issues_panel.issues])


class BookWindowTests(unittest.TestCase):
    """Fase 4: um documento com varias partidas."""

    def setUp(self):
        self.window = MainWindow()
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.editor_panel.shutdown)
        self.window.editor_panel.load_document_text(BOOK_DOCUMENT)

    def test_the_games_panel_lists_every_game(self):
        panel = self.window.games_panel

        self.assertEqual(2, panel.list_widget.count())
        self.assertIn("Smyslov", panel.list_widget.item(0).text())
        self.assertIn("partida 1/2", panel.lbl_progress.text())

    def test_the_status_bar_shows_where_in_the_book_we_are(self):
        self.assertIn("partida 1/2", self.window.lbl_book.text())
        self.assertIn("4 lances", self.window.lbl_book.text())

    def test_moving_the_cursor_switches_the_active_game(self):
        cursor = self.window.editor_panel.text_edit.textCursor()
        cursor.setPosition(BOOK_DOCUMENT.index("Kf6"))
        self.window.editor_panel.text_edit.setTextCursor(cursor)

        self.assertEqual(1, self.window.editor_panel.analysis.active_index)
        # O tabuleiro passa a partir do diagrama do estudo, nao da posicao inicial.
        self.assertEqual("8/8/8/4k3/8/8/4P3/4K3 w - - 0 1", self.window.chess_panel.start_fen)
        self.assertEqual(
            ["e4", "Kf6", "e5+", "Kf5"], [move.display_san for move in self.window.editor_panel.current_ast.moves]
        )

    def test_stepping_to_the_next_game_moves_the_cursor_there(self):
        trigger(self.window, "Próxima partida")

        self.assertEqual(1, self.window.editor_panel.analysis.active_index)
        self.assertIn("partida 2/2", self.window.lbl_book.text())

        trigger(self.window, "Próxima partida")
        self.assertEqual(0, self.window.editor_panel.analysis.active_index, "deve dar a volta")

    def test_clicking_a_game_in_the_list_navigates_to_it(self):
        self.window.games_panel.list_widget.setCurrentRow(1)

        self.assertEqual(1, self.window.editor_panel.analysis.active_index)

    def test_marking_a_game_as_done_is_unsaved_work(self):
        self.window.project.raw_text = self.window.editor_panel.document_text()
        self.assertFalse(self.window.is_dirty())

        self.window.games_panel.list_widget.setCurrentRow(1)
        self.window.games_panel.toggle_current_completion()

        self.assertEqual([1], self.window.project.state.completed_games)
        self.assertTrue(self.window.is_dirty(), "marcar como concluida não pode sumir ao fechar")
        self.assertIn("1 concluída", self.window.lbl_book.text())

    def test_analyzing_the_book_fills_in_the_list(self):
        trigger(self.window, "Analisar o livro inteiro")

        self.assertIn("4 lances", self.window.games_panel.list_widget.item(1).text())

    def test_headers_are_written_into_the_game_under_the_cursor(self):
        trigger(self.window, "Próxima partida")

        self.window.editor_panel.action_apply_headers(
            {
                "Event": "Final de peões",
                "White": "Estudo",
                "FEN": "8/8/8/4k3/8/8/4P3/4K3 w - - 0 1",
                "SetUp": "1",
            }
        )
        text = self.window.editor_panel.document_text()

        self.assertEqual(1, text.count('[Event "Final de peões"]'))
        self.assertIn('[White "Smyslov"]', text, "a primeira partida não pode ser tocada")
        self.assertGreater(text.index("Final de peões"), text.index("Estudo 2"))

    def test_the_board_position_becomes_the_start_of_the_current_game(self):
        self.window.chess_panel.go_next()
        self.window.chess_panel.go_next()
        expected = self.window.chess_panel.board.fen()

        trigger(self.window, "Usar a posição do tabuleiro como inicial")

        segment = self.window.editor_panel.active_segment()
        self.assertEqual(expected, segment.headers["FEN"])
        self.assertEqual("1", segment.headers["SetUp"])

    def test_diagram_markers_become_comments(self):
        self.window.editor_panel.load_document_text("1.e4 e5 [D] 2.Nf3")

        trigger(self.window, "Converter marcadores de diagrama")

        self.assertEqual("1.e4 e5 {[#]} 2.Nf3", self.window.editor_panel.document_text())

    def test_renumbering_repairs_every_game_of_the_book(self):
        self.window.editor_panel.load_document_text("1.e4 e5 7.Nf3\n\n=== 2 ===\n\n1.d4 d5 9.c4")

        self.window.editor_panel.action_renumber()

        self.assertEqual(
            "1. e4 e5 2. Nf3\n\n=== 2 ===\n\n1. d4 d5 2. c4",
            self.window.editor_panel.document_text(),
        )

    def test_a_single_game_document_keeps_the_list_out_of_the_way(self):
        self.window.editor_panel.load_document_text("1.e4 e5 2.Nf3 Nc6")

        self.assertEqual(1, self.window.games_panel.list_widget.count())
        self.assertFalse(self.window.games_panel.isVisibleTo(self.window.splitter))
        self.assertNotIn("partida", self.window.lbl_book.text())


class BuiltinHeaderTemplatesTests(unittest.TestCase):
    """`data/header_templates.json` quebrado nao pode sumir calado (R-906).

    O arquivo e parte do programa, nao configuracao do usuario: nao existe o
    caso "ausente e normal". Sem ele, a caixa de templates nasce vazia e
    desligada, e o usuario volta a digitar evento, local, data e comentarista
    64 vezes sem nada que explique por que o atalho desapareceu.
    """

    def _templates_from(self, directory: Path):
        with mock.patch.object(header_dialog, "DATA_DIR", directory):
            return header_dialog.load_builtin_templates()

    def test_the_file_that_ships_with_the_program_loads_without_a_word(self):
        templates, warnings = header_dialog.load_builtin_templates()

        self.assertIn("Date", next(iter(templates.values())))
        self.assertEqual([], warnings)

    def test_a_truncated_file_leaves_no_template_and_says_what_was_lost(self):
        folder = Path(tempfile.mkdtemp(prefix="templates-truncado-"))
        (folder / "header_templates.json").write_text('{"Livro": {"Event": "Torneio"', encoding="utf-8")

        templates, warnings = self._templates_from(folder)

        self.assertEqual({}, templates)
        self.assertEqual(1, len(warnings))
        self.assertIn("header_templates.json", warnings[0])

    def test_a_missing_file_is_also_a_loss_worth_saying(self):
        templates, warnings = self._templates_from(Path(tempfile.mkdtemp(prefix="templates-vazio-")))

        self.assertEqual({}, templates)
        self.assertEqual(1, len(warnings))
        self.assertIn("header_templates.json", warnings[0])

    def test_a_file_whose_root_is_not_an_object_is_reported_too(self):
        folder = Path(tempfile.mkdtemp(prefix="templates-lista-"))
        (folder / "header_templates.json").write_text("[1, 2]", encoding="utf-8")

        templates, warnings = self._templates_from(folder)

        self.assertEqual({}, templates)
        self.assertEqual(1, len(warnings))


class HeaderDialogTests(unittest.TestCase):
    def test_a_broken_template_file_is_said_in_the_dialog_and_in_the_log(self):
        """E aqui que o usuario usa os templates, entao e aqui que ele descobre a falta (R-906)."""
        folder = Path(tempfile.mkdtemp(prefix="templates-dialogo-"))
        (folder / "header_templates.json").write_text("nao e json", encoding="utf-8")

        with (
            mock.patch.object(header_dialog, "DATA_DIR", folder),
            self.assertLogs(HEADER_DIALOG_LOGGER, level="WARNING") as logs,
        ):
            dialog = HeaderDialog({"White": "Smyslov"})
        self.addCleanup(dialog.deleteLater)

        self.assertIn("header_templates.json", logs.output[0])
        self.assertIn("header_templates.json", dialog.lbl_templates.text())
        self.assertTrue(dialog.lbl_templates.isVisibleTo(dialog))
        self.assertFalse(dialog.combo_templates.isEnabled())

    def test_intact_templates_leave_the_dialog_quiet(self):
        with self.assertNoLogs(HEADER_DIALOG_LOGGER, level="WARNING"):
            dialog = HeaderDialog({"White": "Smyslov"})
        self.addCleanup(dialog.deleteLater)

        # `isVisibleTo` responde sem precisar abrir o dialogo de verdade.
        self.assertFalse(dialog.lbl_templates.isVisibleTo(dialog))
        self.assertEqual("", dialog.lbl_templates.text())
        self.assertTrue(dialog.combo_templates.isEnabled())

    def test_empty_fields_do_not_become_empty_headers(self):
        dialog = HeaderDialog({"Event": "Torneio", "White": "Smyslov"})
        self.addCleanup(dialog.deleteLater)

        self.assertEqual({"Event": "Torneio", "White": "Smyslov"}, dialog.values())

    def test_the_book_template_only_carries_what_repeats(self):
        dialog = HeaderDialog(
            {
                "Event": "Torneio",
                "Site": "Moscou",
                "Date": "1945.??.??",
                "White": "Smyslov",
                "Black": "Rudakovsky",
            }
        )
        self.addCleanup(dialog.deleteLater)

        self.assertEqual(
            {"Event": "Torneio", "Site": "Moscou", "Date": "1945.??.??"},
            dialog.book_template_values(),
        )

    def test_applying_a_template_does_not_overwrite_this_game(self):
        dialog = HeaderDialog(
            {"White": "Smyslov", "Event": "Já preenchido"},
            {"Event": "Torneio do livro", "Site": "Moscou"},
        )
        self.addCleanup(dialog.deleteLater)

        dialog.combo_templates.setCurrentIndex(0)
        dialog._apply_template()

        self.assertEqual("Já preenchido", dialog.values()["Event"])
        self.assertEqual("Moscou", dialog.values()["Site"])


class NotationLocaleBoxTests(unittest.TestCase):
    """A caixa "Idioma do texto" no cabecalho do editor."""

    GERMAN = "1. e4 e5 2. Sf3 Sc6 3. Lb5"

    def setUp(self):
        self.window = MainWindow()
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.editor_panel.shutdown)
        self.panel = self.window.editor_panel
        self.box = self.panel.cmb_notation_locale

    def choose(self, locale: str) -> None:
        self.box.setCurrentIndex(self.box.findData(locale))

    def test_box_shows_the_language_in_use(self):
        self.assertEqual(self.panel.notation_locale, self.box.currentData())
        self.panel.set_locale("en")
        self.assertEqual("en", self.box.currentData())

    def test_choosing_a_language_reparses_the_text(self):
        # `S` de Springer so e cavalo em alemao: em portugues o lance nao existe.
        self.choose("pt")
        self.panel.load_document_text(self.GERMAN)
        self.panel.reparse_now()
        self.assertFalse(self.panel.current_ast.moves[2].is_valid)

        self.choose("de")
        self.panel.reparse_now()

        self.assertEqual("de", self.panel.notation_locale)
        self.assertEqual(["e4", "e5", "Nf3", "Nc6", "Bb5"], [m.display_san for m in self.panel.current_ast.moves])

    def test_the_choice_goes_to_the_project_and_marks_it_changed(self):
        self.choose("pt")
        with tempfile.TemporaryDirectory() as folder:
            save_project_as(self.window, Path(folder) / "livro.plez")
        self.assertFalse(self.window.is_dirty())
        self.choose("es")

        self.assertEqual("es", self.window.project.meta.notation_locale)
        self.assertTrue(self.window.is_dirty())

    def test_saving_records_the_language_in_use(self):
        self.choose("en")
        self.window.project.meta.notation_locale = "pt"  # projeto antigo, gravado com o padrao
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "livro.plez"
            save_project_as(self.window, target)
            self.assertEqual("en", load_project(target).meta.notation_locale)

    def test_new_project_keeps_the_language(self):
        self.choose("es")
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Discard):
            trigger(self.window, "Novo")

        self.assertEqual("es", self.panel.notation_locale)
        self.assertEqual("es", self.window.project.meta.notation_locale)

    MIXED = "1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 4. Rf1 (4. Cc3 Cf6) 4... d6"

    def test_main_line_language_reads_the_game_apart_from_the_variations(self):
        self.choose("pt")
        self.panel.load_document_text(self.MIXED)
        self.panel.reparse_now()
        self.assertEqual("Kf1", self.panel.current_ast.moves[6].display_san)

        main = self.panel.cmb_main_line_locale
        self.assertEqual("", main.currentData())
        main.setCurrentIndex(main.findData("en"))
        self.panel.reparse_now()

        self.assertEqual("en", self.panel.main_line_locale)
        self.assertEqual("en", self.window.project.meta.main_line_locale)
        self.assertEqual("Rf1", self.panel.current_ast.moves[6].display_san)
        variations = [variation for move in self.panel.current_ast.moves for variation in move.variations]
        self.assertEqual([["Nc3", "Nf6"]], [[move.display_san for move in variation] for variation in variations])

    def test_the_main_line_language_is_saved_in_the_project(self):
        main = self.panel.cmb_main_line_locale
        main.setCurrentIndex(main.findData("en"))
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "livro.plez"
            save_project_as(self.window, target)
            self.assertEqual("en", load_project(target).meta.main_line_locale)

    SPANISH_PAGE = (
        "1. P4R P4AD 2. C3AR P3R 3. P4D PxP 4. CxP C3AR 5. C3AD A5C 6. P5R C4D "
        "7. A2D CxC 8. PxC A2R 9. D4C P3C 10. A3D P4D"
    )

    def test_a_pasted_page_in_another_language_gets_a_suggestion(self):
        self.choose("pt")
        self.panel.load_document_text(self.SPANISH_PAGE)

        self.assertTrue(self.panel.btn_locale_hint.isVisibleTo(self.panel))
        self.assertIn("Espanhol", self.panel.btn_locale_hint.text())

        self.panel.btn_locale_hint.click()

        self.assertEqual("es", self.panel.notation_locale)
        self.assertEqual("es", self.window.project.meta.notation_locale)
        self.assertFalse(self.panel.btn_locale_hint.isVisibleTo(self.panel))

    def test_no_suggestion_when_the_language_already_matches(self):
        self.choose("es")
        self.panel.load_document_text(self.SPANISH_PAGE)

        self.assertFalse(self.panel.btn_locale_hint.isVisibleTo(self.panel))

    def test_choosing_another_language_dismisses_the_suggestion(self):
        self.choose("pt")
        self.panel.load_document_text(self.SPANISH_PAGE)
        self.choose("en")

        # Colar mais duas paginas faz o editor olhar o idioma de novo.
        self.panel.text_edit.textCursor().insertText(f"\n{self.SPANISH_PAGE}\n{self.SPANISH_PAGE}")
        for _ in range(300):
            if self.panel.analysis.raw_text == self.panel.document_text():
                break
            QTest.qWait(10)

        self.assertEqual(self.panel.document_text(), self.panel.analysis.raw_text)
        self.assertFalse(self.panel.btn_locale_hint.isVisibleTo(self.panel))

    def test_changing_only_the_theme_keeps_the_document_language(self):
        saved = load_preferences()
        self.addCleanup(save_preferences, saved)
        self.choose("es")

        other_theme = THEME_LIGHT if saved.theme == THEME_DARK else THEME_DARK
        choose_preferences(self.window, replace(saved, theme=other_theme))

        self.assertEqual("es", self.panel.notation_locale)
        self.assertEqual("es", self.box.currentData())


if __name__ == "__main__":
    unittest.main()
