"""Fase 6: preferencias globais e layout persistido (SPEC 5.1)."""

from __future__ import annotations

import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication  # noqa: E402
from window_driver import choose_preferences, requested_scan, trigger  # noqa: E402

from pgn_live_editor.services import preferences_service  # noqa: E402
from pgn_live_editor.services.preferences_service import (  # noqa: E402
    THEME_DARK,
    THEME_LIGHT,
    Layout,
    Preferences,
    database_path,
    load_preferences,
    save_preferences,
)
from pgn_live_editor.ui.main_window import MainWindow  # noqa: E402
from pgn_live_editor.ui.preferences_dialog import PreferencesDialog  # noqa: E402
from pgn_live_editor.ui.theme import PALETTES, palette_of  # noqa: E402

_app = QApplication.instance() or QApplication([])

PREFERENCES_LOGGER = "pgn_live_editor.services.preferences_service"


class PreferencesStorageTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        patcher = mock.patch.object(preferences_service, "app_data_dir", return_value=Path(self._temp.name))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_defaults_come_back_when_nothing_was_ever_saved(self):
        preferences = load_preferences()

        self.assertEqual("pt", preferences.locale)
        self.assertEqual(THEME_DARK, preferences.theme)
        self.assertTrue(preferences.auto_close_delimiters)

    def test_what_is_saved_is_what_comes_back(self):
        save_preferences(
            Preferences(
                locale="de",
                theme=THEME_LIGHT,
                editor_font_family="Cascadia Mono",
                editor_font_size=14,
                engine_path="C:/motor/stockfish.exe",
                engine_threshold_cp=250,
                engine_include_variations=False,
                auto_close_delimiters=False,
            )
        )

        restored = load_preferences()

        self.assertEqual("de", restored.locale)
        self.assertEqual(THEME_LIGHT, restored.theme)
        self.assertEqual("Cascadia Mono", restored.editor_font_family)
        self.assertEqual(14, restored.editor_font_size)
        self.assertEqual("C:/motor/stockfish.exe", restored.engine_path)
        self.assertEqual(250, restored.engine_threshold_cp)
        self.assertFalse(restored.engine_include_variations)
        self.assertFalse(restored.auto_close_delimiters)

    def test_the_layout_survives_too(self):
        save_preferences(Preferences(layout=Layout(geometry="AAAA", issues_panel_visible=False)))

        layout = load_preferences().layout

        self.assertEqual("AAAA", layout.geometry)
        self.assertFalse(layout.issues_panel_visible)

    def test_a_value_out_of_range_falls_back_instead_of_breaking_the_ui(self):
        save_preferences(Preferences(locale="klingon", theme="neon", editor_font_size=999))

        restored = load_preferences()

        self.assertEqual("pt", restored.locale)
        self.assertEqual(THEME_DARK, restored.theme)
        self.assertEqual(11, restored.editor_font_size)

    def test_the_notation_locale_survives_and_the_old_dictionary_option_is_dropped(self):
        """Fase 95: o dicionario segue a notacao; a opcao antiga gravada no banco nao atrapalha."""
        preferences_service.write_all({"dictionary_locale": "fr"})
        save_preferences(Preferences(locale="pt", notation_locale="de"))

        restored = load_preferences()

        self.assertEqual("de", restored.notation_locale)
        self.assertFalse(hasattr(restored, "dictionary_locale"))
        dialog = PreferencesDialog(restored)
        self.addCleanup(dialog.deleteLater)
        self.assertFalse(hasattr(dialog, "cmb_dictionary_locale"))

    def test_a_corrupt_database_does_not_take_the_program_down(self):
        database_path().write_bytes(b"isto nao e um banco")

        self.assertEqual(Preferences(), load_preferences())

    def test_a_corrupt_database_says_that_every_preference_went_back_to_default(self):
        """Perder o `app.db` inteiro em silencio e o pior caso do R-906."""
        database_path().write_bytes(b"isto nao e um banco")

        with self.assertLogs(PREFERENCES_LOGGER, level="WARNING") as logs:
            load_preferences()

        self.assertIn("app.db", logs.output[0])

    def test_a_row_with_broken_json_is_reported_and_only_that_one_goes_back_to_default(self):
        """A preferencia volta ao padrao dela, e o usuario fica sabendo qual (R-906)."""
        save_preferences(Preferences(theme=THEME_LIGHT, editor_font_family="Cascadia Mono"))
        with closing(sqlite3.connect(database_path())) as connection, connection:
            connection.execute("UPDATE preferences SET value = '\"escu' WHERE key = 'theme'")

        with self.assertLogs(PREFERENCES_LOGGER, level="WARNING") as logs:
            restored = load_preferences()

        self.assertEqual(THEME_DARK, restored.theme, "a preferencia estragada volta ao padrao")
        self.assertEqual("Cascadia Mono", restored.editor_font_family, "as outras sobrevivem")
        self.assertEqual(1, len(logs.records))
        self.assertIn("theme", logs.output[0])

    def test_an_intact_database_is_loaded_without_a_single_warning(self):
        save_preferences(Preferences(theme=THEME_LIGHT))

        with self.assertNoLogs(PREFERENCES_LOGGER, level="WARNING"):
            self.assertEqual(THEME_LIGHT, load_preferences().theme)

    def test_a_row_written_by_a_future_version_is_ignored(self):
        save_preferences(Preferences())
        with closing(sqlite3.connect(database_path())) as connection, connection:
            connection.execute("INSERT INTO preferences (key, value) VALUES ('funcionalidade_do_futuro', '42')")

        self.assertEqual("pt", load_preferences().locale)


class ThemeTests(unittest.TestCase):
    def test_both_palettes_answer_the_same_questions(self):
        """Tema claro nao e trocar o fundo: e trocar o conjunto inteiro."""
        dark, light = PALETTES[THEME_DARK], PALETTES[THEME_LIGHT]

        self.assertEqual(set(dark), set(light))
        self.assertNotEqual(dark["move"], light["move"])

    def test_an_unknown_theme_falls_back_to_the_dark_one(self):
        self.assertEqual(PALETTES[THEME_DARK], palette_of("neon"))


class PreferencesInTheWindowTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        patcher = mock.patch.object(preferences_service, "app_data_dir", return_value=Path(self._temp.name))
        patcher.start()
        self.addCleanup(patcher.stop)

        self.window = MainWindow()
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.editor_panel.shutdown)

    def test_choosing_a_theme_reaches_the_editor_without_reopening(self):
        choose_preferences(self.window, Preferences(theme=THEME_LIGHT))

        self.assertEqual(THEME_LIGHT, self.window.editor_panel.theme)

    def test_the_font_choice_reaches_the_editor(self):
        choose_preferences(self.window, Preferences(editor_font_family="Courier New", editor_font_size=15))

        self.assertEqual(15, self.window.editor_panel.text_edit.font().pointSize())

    def test_turning_off_auto_close_reaches_the_editor(self):
        choose_preferences(self.window, Preferences(auto_close_delimiters=False))

        self.assertFalse(self.window.editor_panel.text_edit.auto_close_enabled)

    def test_the_engine_settings_follow_the_preferences(self):
        choose_preferences(
            self.window,
            Preferences(engine_threshold_cp=450, engine_movetime_ms=500, engine_include_variations=False),
        )
        self.window.editor_panel.load_document_text("1. e4 e5")

        _ast, _start_fen, settings = requested_scan(self.window)

        self.assertEqual(450, settings.threshold_cp)
        self.assertEqual(500, settings.movetime_ms)
        self.assertFalse(settings.include_variations)

    def test_the_dialog_gives_back_what_was_chosen(self):
        dialog = PreferencesDialog(Preferences(), self.window)
        self.addCleanup(dialog.deleteLater)

        dialog.cmb_locale.setCurrentIndex(1)  # en
        dialog.spn_font_size.setValue(13)
        dialog.chk_auto_close.setChecked(False)

        values = dialog.values()

        self.assertEqual("en", values.locale)
        self.assertEqual(13, values.editor_font_size)
        self.assertFalse(values.auto_close_delimiters)

    def test_the_layout_is_captured_and_restored(self):
        self.window.show()
        trigger(self.window, "Mostrar/ocultar alertas")
        self.assertFalse(self.window.review_tabs.isVisible())

        self.window.close()
        self.assertTrue(load_preferences().layout.geometry)

        reopened = MainWindow()
        self.addCleanup(reopened.deleteLater)
        self.addCleanup(reopened.editor_panel.shutdown)
        reopened.show()

        self.assertFalse(reopened.review_tabs.isVisible(), "a faixa de alertas inteira volta escondida")


if __name__ == "__main__":
    unittest.main()
