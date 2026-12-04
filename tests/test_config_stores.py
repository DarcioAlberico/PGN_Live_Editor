"""Arquivos JSON de configuracao: dicionario global e motor (R-606, sobre R-101 e R-103).

O que cada arquivo promete hoje, pela API publica de cada servico, no diretorio
de dados isolado dos testes:

- ausente, ilegivel ou que nao e JSON: o programa abre com o padrao, sem excecao;
  ausente e normal e nao diz nada, mas ilegivel e **perda do que o usuario
  salvou**: vai para o log, o arquivo ilegivel fica guardado ao lado como
  `.corrompido` para a proxima gravacao nao apaga-lo, e o aviso do dicionario
  do usuario chega ao dialogo do dicionario (R-906, SPEC v3 par. 3.2);
- gravado de forma duravel (troca atomica, sem `.bak`), em UTF-8 legivel e indentado;
- falha de gravacao nao derruba o programa, deixa o arquivo anterior intacto e
  vai para o log **do servico**, com a mensagem dele.
"""

from __future__ import annotations

import json
import unittest
from unittest import mock

import _isolation  # noqa: F401

from pgn_live_editor.core.substitutions import LAYER_GLOBAL, SCOPE_PREFIX, Dictionary, Substitution
from pgn_live_editor.services import durable_io
from pgn_live_editor.services.dictionary_service import (
    GLOBAL_DICTIONARY_FILE,
    DictionaryService,
    global_dictionary_path,
    load_global_dictionary,
    save_global_dictionary,
)
from pgn_live_editor.services.engine_service import (
    ENGINE_SETTINGS_FILE,
    EngineSettings,
    load_engine_settings,
    save_engine_settings,
)
from pgn_live_editor.services.project_service import app_data_dir

DICTIONARY_LOGGER = "pgn_live_editor.services.dictionary_service"
ENGINE_LOGGER = "pgn_live_editor.services.engine_service"


def _failing_replace():
    """O `os.replace` final da gravacao duravel falha, como num disco cheio."""
    return mock.patch.object(durable_io.os, "replace", side_effect=OSError(28, "Sem espaco"))


class _DataDirFile:
    file_name: str

    def setUp(self):
        self.path = app_data_dir() / self.file_name
        self._clean()
        self.addCleanup(self._clean)

    def _clean(self):
        for leftover in self.path.parent.glob(self.file_name + "*"):
            leftover.unlink()

    def siblings(self) -> list[str]:
        return sorted(item.name for item in self.path.parent.glob("*" + self.file_name + "*"))


class GlobalDictionaryFileTests(_DataDirFile, unittest.TestCase):
    file_name = GLOBAL_DICTIONARY_FILE

    def test_it_lives_in_the_data_dir(self):
        self.assertEqual(self.path, global_dictionary_path())

    def test_a_missing_file_is_an_empty_dictionary_without_a_warning(self):
        loaded, warnings = load_global_dictionary()

        self.assertEqual([], loaded.to_list())
        self.assertEqual([], warnings)

    def test_a_file_that_is_not_json_is_an_empty_dictionary_with_a_warning(self):
        self.path.write_text('{"entries": [', encoding="utf-8")

        loaded, warnings = load_global_dictionary()

        self.assertEqual([], loaded.to_list())
        self.assertEqual(1, len(warnings))
        self.assertIn(GLOBAL_DICTIONARY_FILE, warnings[0])

    def test_a_file_that_is_not_utf8_is_an_empty_dictionary_with_a_warning(self):
        self.path.write_bytes(b"\xff\xfe\x00{")

        loaded, warnings = load_global_dictionary()

        self.assertEqual([], loaded.to_list())
        self.assertEqual(1, len(warnings))

    def test_the_unreadable_file_is_kept_so_the_next_save_cannot_erase_it(self):
        """O que o usuario poderia recuperar a mao nao pode ir embora calado (R-906).

        A gravacao do dicionario nao guarda `.bak` (`backups=0`), entao a
        primeira correcao aprendida depois da abertura passava por cima do
        arquivo ilegivel -- junto com as correcoes que ainda estavam legiveis
        dentro dele.
        """
        self.path.write_text('{"entries": [{"pattern": "tD", "replacement": "N"', encoding="utf-8")
        broken = self.path.read_bytes()

        _loaded, warnings = load_global_dictionary()
        save_global_dictionary(Dictionary([Substitution(pattern="a", replacement="b")]))

        kept = self.path.with_name(GLOBAL_DICTIONARY_FILE + ".corrompido")
        self.assertEqual(broken, kept.read_bytes())
        self.assertIn(kept.name, warnings[0])

    def test_the_old_map_format_still_opens_in_the_global_layer(self):
        self.path.write_text(json.dumps({"Bh5": "Bb5"}), encoding="utf-8")

        loaded, _warnings = load_global_dictionary()

        self.assertEqual({"Bh5": "Bb5"}, loaded.token_map("pt"))
        self.assertEqual([LAYER_GLOBAL], [entry.layer for entry in loaded])

    def test_what_is_saved_comes_back_in_the_global_layer(self):
        entry = Substitution(pattern="4)", replacement="Q", scope=SCOPE_PREFIX, locale="pt", note="scanner Ç")

        save_global_dictionary(Dictionary([entry]))
        loaded, _warnings = load_global_dictionary()

        self.assertEqual([entry.to_dict()], loaded.to_list())
        self.assertEqual([LAYER_GLOBAL], [item.layer for item in loaded])

    def test_the_file_is_readable_utf8_indented_json(self):
        save_global_dictionary(Dictionary([Substitution(pattern="Ç", replacement="C")]))

        text = self.path.read_text(encoding="utf-8")

        self.assertEqual({"entries": [Substitution(pattern="Ç", replacement="C").to_dict()]}, json.loads(text))
        self.assertIn('"pattern": "Ç"', text)
        self.assertTrue(text.startswith('{\n  "entries": [\n'))

    def test_saving_twice_leaves_one_file_and_no_backup(self):
        save_global_dictionary(Dictionary([Substitution(pattern="a", replacement="b")]))
        save_global_dictionary(Dictionary([Substitution(pattern="c", replacement="d")]))

        self.assertEqual([GLOBAL_DICTIONARY_FILE], self.siblings())

    def test_a_failed_save_keeps_the_old_file_and_goes_to_the_service_log(self):
        save_global_dictionary(Dictionary([Substitution(pattern="a", replacement="b")]))
        before = self.path.read_bytes()

        with _failing_replace(), self.assertLogs(DICTIONARY_LOGGER, level="WARNING") as logs:
            save_global_dictionary(Dictionary([Substitution(pattern="c", replacement="d")]))

        self.assertEqual(before, self.path.read_bytes())
        self.assertEqual([GLOBAL_DICTIONARY_FILE], self.siblings())
        self.assertEqual(["Dicionario global nao gravado"], [record.getMessage() for record in logs.records])
        self.assertIsInstance(logs.records[0].exc_info[1], OSError)

    def test_the_service_logs_the_broken_user_layer_and_keeps_it_in_reach(self):
        """O dialogo do dicionario e onde o usuario ve as camadas; e la que ele ve a falta."""
        self.path.write_text("nao e json", encoding="utf-8")

        with self.assertLogs(DICTIONARY_LOGGER, level="WARNING") as logs:
            service = DictionaryService(locale="pt")

        self.assertEqual(1, len(service.user_warnings))
        self.assertIn(GLOBAL_DICTIONARY_FILE, logs.output[0])
        self.assertEqual([], service.user.to_list())

    def test_a_whole_user_layer_leaves_the_service_quiet(self):
        save_global_dictionary(Dictionary([Substitution(pattern="tD", replacement="N")]))

        with self.assertNoLogs(DICTIONARY_LOGGER, level="WARNING"):
            service = DictionaryService(locale="pt")

        self.assertEqual([], service.user_warnings)
        self.assertEqual({"tD": "N"}, service.user.token_map("pt"))


class EngineSettingsStoreTests(_DataDirFile, unittest.TestCase):
    file_name = ENGINE_SETTINGS_FILE

    def test_a_missing_file_is_the_default_without_a_warning(self):
        with self.assertNoLogs(ENGINE_LOGGER, level="WARNING"):
            self.assertEqual(EngineSettings(), load_engine_settings())

    def test_a_file_that_is_not_json_is_the_default_with_a_warning(self):
        """As regulagens que o usuario escolheu voltaram ao padrao: ele tem de poder saber."""
        self.path.write_text("{movetime_ms: 500", encoding="utf-8")

        with self.assertLogs(ENGINE_LOGGER, level="WARNING") as logs:
            self.assertEqual(EngineSettings(), load_engine_settings())

        self.assertIn(ENGINE_SETTINGS_FILE, logs.output[0])
        self.assertTrue(self.path.with_name(ENGINE_SETTINGS_FILE + ".corrompido").is_file())

    def test_a_null_root_is_the_default_with_a_warning(self):
        self.path.write_text("null", encoding="utf-8")

        with self.assertLogs(ENGINE_LOGGER, level="WARNING") as logs:
            self.assertEqual(EngineSettings(), load_engine_settings())

        self.assertIn("engine.json", logs.output[0])

    def test_what_is_saved_comes_back(self):
        chosen = EngineSettings(
            path="C:/Motores/Peão/sf.exe", movetime_ms=750, depth=18, threshold_cp=180, include_variations=False
        )

        save_engine_settings(chosen)

        self.assertEqual(chosen, load_engine_settings())

    def test_only_the_user_settings_go_to_the_file(self):
        save_engine_settings(EngineSettings(path="C:/Motores/Peão/sf.exe", lost_position_cp=1200, max_moves=10))

        text = self.path.read_text(encoding="utf-8")

        self.assertEqual(
            {
                "path": "C:/Motores/Peão/sf.exe",
                "movetime_ms": 200,
                "depth": 0,
                "threshold_cp": 300,
                "include_variations": True,
            },
            json.loads(text),
        )
        self.assertIn("Peão", text)
        self.assertTrue(text.startswith('{\n  "path": '))

    def test_saving_twice_leaves_one_file_and_no_backup(self):
        save_engine_settings(EngineSettings(movetime_ms=300))
        save_engine_settings(EngineSettings(movetime_ms=400))

        self.assertEqual([ENGINE_SETTINGS_FILE], self.siblings())
        self.assertEqual(400, load_engine_settings().movetime_ms)

    def test_a_failed_save_keeps_the_old_file_and_goes_to_the_service_log(self):
        save_engine_settings(EngineSettings(movetime_ms=300))
        before = self.path.read_bytes()

        with _failing_replace(), self.assertLogs(ENGINE_LOGGER, level="WARNING") as logs:
            save_engine_settings(EngineSettings(movetime_ms=900))

        self.assertEqual(before, self.path.read_bytes())
        self.assertEqual([ENGINE_SETTINGS_FILE], self.siblings())
        self.assertEqual(["Configuracao do motor nao gravada"], [record.getMessage() for record in logs.records])
        self.assertIsInstance(logs.records[0].exc_info[1], OSError)

    def test_zero_time_and_threshold_fall_back_to_the_defaults(self):
        self.path.write_text(json.dumps({"movetime_ms": 0, "threshold_cp": 0, "depth": -3}), encoding="utf-8")

        loaded = load_engine_settings()

        self.assertEqual((200, 300, 0), (loaded.movetime_ms, loaded.threshold_cp, loaded.depth))


if __name__ == "__main__":
    unittest.main()
