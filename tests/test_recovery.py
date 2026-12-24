"""Recuperacao de sessao v2 (R-102 do docs/ROADMAP_V3.md).

Antes o snapshot guardava so o texto; recuperar e salvar gravava por cima do
`.plez` um projeto sem cabecalhos, dicionario, partidas concluidas e diagramas
(S-01). E havia um unico `recovery/session.json`: a segunda instancia aberta
sobrescrevia e, ao fechar, apagava a recuperacao da primeira (S-14).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401

from pgn_live_editor.core.substitutions import SCOPE_PREFIX, Dictionary, Substitution
from pgn_live_editor.services import recovery
from pgn_live_editor.services.project_service import (
    Project,
    load_project,
    pinned_original_path,
    recovery_dir,
    save_project,
)
from pgn_live_editor.services.recovery import RecoverySession, discard, orphan_snapshots, restore_project

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RECOVERY_LOGGER = "pgn_live_editor.services.recovery"


def rich_project(directory: Path) -> Project:
    project = Project(raw_text="1. e4 e5 2. Nf3 Nc6")
    project.meta.title = "Meu livro"
    project.header_template = {"Event": "Torneio", "White": "Smyslov"}
    project.dictionary = Dictionary([Substitution("tD", "N", scope=SCOPE_PREFIX)])
    project.state.completed_games = [0, 3]
    project.state.ignored_issue_tokens = ["Xq9"]
    project.state.diagram_records = [{"page": 4, "fen": "8/8/8/8/8/8/8/K6k w - - 0 1", "review": "accepted"}]
    save_project(project, directory / "livro.plez")
    return project


def truncate_part(path: Path, part: str) -> None:
    """Corta uma parte do `.plez` no meio: o ZIP fica valido e o JSON acaba sem fechar."""
    with zipfile.ZipFile(path) as archive:
        members = {name: archive.read(name) for name in archive.namelist()}
    members[part] = members[part][: len(members[part]) // 2]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in members.items():
            archive.writestr(name, data)


def _refusing_to_unlink(suffix: str):
    """`Path.unlink` que recusa so os arquivos com este sufixo (antivirus, indexador)."""
    real_unlink = Path.unlink

    def unlink(self: Path, missing_ok: bool = False) -> None:
        if self.suffix == suffix:
            raise OSError(13, "Acesso negado")
        real_unlink(self, missing_ok=missing_ok)

    return unlink


def run_instance(script: str, *args: str, wait: bool = False):
    """Outra instancia do programa: so o servico de recuperacao, num processo a parte."""
    code = textwrap.dedent(script)
    command = [sys.executable, "-c", code, *args]
    env = dict(os.environ)
    if wait:
        return subprocess.Popen(
            command, cwd=PROJECT_ROOT, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
        )
    return subprocess.run(command, cwd=PROJECT_ROOT, env=env, capture_output=True, text=True, timeout=60)


WRITE_AND_CRASH = """
    import os, sys
    from pathlib import Path
    from pgn_live_editor.services.project_service import load_project
    from pgn_live_editor.services.recovery import RecoverySession
    project = load_project(Path(sys.argv[1]))
    RecoverySession().write(project, sys.argv[2], cursor_position=7)
    os._exit(1)   # sem limpar nada: e o crash
"""

UNTITLED_AND_CRASH = """
    import json, os, sys
    from pgn_live_editor.services.project_service import Project
    from pgn_live_editor.services.recovery import RecoverySession
    project = Project(raw_text="rascunho", header_template=json.loads(sys.argv[1]))
    RecoverySession().write(project, sys.argv[2])
    os._exit(1)
"""

WRITE_AND_STAY_ALIVE = """
    import sys
    from pgn_live_editor.services.project_service import Project
    from pgn_live_editor.services.recovery import RecoverySession
    session = RecoverySession()
    session.write(Project(raw_text=sys.argv[1]), sys.argv[1])
    print("pronto", flush=True)
    sys.stdin.readline()
"""


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        for path in recovery_dir().iterdir():
            path.unlink()
        self.tmp = Path(tempfile.mkdtemp(prefix="recovery-"))

    def test_recovering_after_a_crash_and_saving_keeps_the_whole_project(self):
        rich_project(self.tmp)
        origin = self.tmp / "livro.plez"
        result = run_instance(WRITE_AND_CRASH, str(origin), "1. e4 e5 2. Nf3 Nc6 3. Bb5 {editado}")
        self.assertEqual(1, result.returncode, result.stderr[-1500:])

        (snapshot,) = orphan_snapshots()
        restored = restore_project(snapshot)
        save_project(restored, restored.path)
        reopened = load_project(origin)

        self.assertEqual("1. e4 e5 2. Nf3 Nc6 3. Bb5 {editado}", reopened.raw_text)
        self.assertEqual("Meu livro", reopened.meta.title)
        self.assertEqual({"Event": "Torneio", "White": "Smyslov"}, reopened.header_template)
        self.assertEqual(["tD"], [entry.pattern for entry in reopened.dictionary.entries])
        self.assertEqual([0, 3], reopened.state.completed_games)
        self.assertEqual(["Xq9"], reopened.state.ignored_issue_tokens)
        self.assertEqual(4, reopened.state.diagram_records[0]["page"])
        self.assertEqual(7, snapshot.cursor_position)
        self.assertLess(snapshot.age_seconds, 60)

    def test_a_running_instance_does_not_see_or_erase_the_other_instance_snapshot(self):
        other = run_instance(WRITE_AND_STAY_ALIVE, "texto da outra janela", wait=True)
        self.addCleanup(other.wait, 30)
        self.addCleanup(other.stdin.close)
        self.assertEqual("pronto", other.stdout.readline().strip())

        mine = RecoverySession()
        mine.write(Project(raw_text="meu texto"), "meu texto")
        self.assertEqual([], orphan_snapshots(), "a outra instancia esta viva: nada e orfao")

        mine.clear()
        survivors = [
            json.loads(p.read_text(encoding="utf-8"))["project"]["raw_text"] for p in recovery_dir().glob("*.json")
        ]
        self.assertEqual(["texto da outra janela"], survivors)

    def test_a_snapshot_whose_instance_closed_cleanly_is_gone(self):
        session = RecoverySession()
        session.write(Project(raw_text="algo"), "algo")

        session.clear()

        self.assertEqual([], list(recovery_dir().glob("*.json")))

    def test_the_newest_orphan_comes_first(self):
        rich_project(self.tmp)
        origin = str(self.tmp / "livro.plez")
        run_instance(WRITE_AND_CRASH, origin, "primeiro")
        time.sleep(0.05)
        run_instance(WRITE_AND_CRASH, origin, "segundo")

        self.assertEqual(["segundo", "primeiro"], [s.raw_text for s in orphan_snapshots()])

    def test_discarding_removes_the_orphan(self):
        run_instance(WRITE_AND_CRASH, str(save_project(Project(raw_text="x"), self.tmp / "a.plez")), "texto")
        (snapshot,) = orphan_snapshots()

        discard(snapshot)

        self.assertEqual([], orphan_snapshots())

    def test_a_snapshot_without_origin_restores_as_untitled(self):
        run_instance(UNTITLED_AND_CRASH, json.dumps({"Event": "Treino"}), "rascunho editado")

        (snapshot,) = orphan_snapshots()
        restored = restore_project(snapshot)

        self.assertIsNone(restored.path)
        self.assertEqual("rascunho editado", restored.raw_text)
        self.assertEqual({"Event": "Treino"}, restored.header_template)

    def test_the_old_single_file_snapshot_still_restores_over_its_origin(self):
        rich_project(self.tmp)
        origin = self.tmp / "livro.plez"
        legacy = {
            "version": 3,
            "raw_text": "texto antigo recuperado",
            "origin_path": str(origin),
            "saved_at": time.time(),
        }
        (recovery_dir() / "session.json").write_text(json.dumps(legacy), encoding="utf-8")

        (snapshot,) = orphan_snapshots()
        restored = restore_project(snapshot)

        self.assertEqual("texto antigo recuperado", restored.raw_text)
        self.assertEqual({"Event": "Torneio", "White": "Smyslov"}, restored.header_template)
        self.assertEqual(origin, restored.path)

    def test_recovering_a_damaged_project_still_owes_the_pinned_original(self):
        """Abriu com avisos, caiu, recuperou: a gravacao ainda tem de guardar o original.

        O arquivo no disco continua sendo a unica copia completa do que o
        programa nao conseguiu ler. Recuperar desarmava o `partial_source`, e a
        primeira gravacao sobre o arquivo apagava aquilo sem guardar nada.
        """
        rich_project(self.tmp)
        origin = self.tmp / "livro.plez"
        truncate_part(origin, "state.json")
        original = origin.read_bytes()
        self.assertTrue(load_project(origin).load_warnings)
        self.assertEqual(1, run_instance(WRITE_AND_CRASH, str(origin), "texto recuperado").returncode)

        (snapshot,) = orphan_snapshots()
        restored = restore_project(snapshot)

        self.assertEqual(origin, restored.partial_source)

        save_project(restored, origin)

        self.assertEqual(original, pinned_original_path(origin).read_bytes())
        self.assertEqual("texto recuperado", load_project(origin).raw_text)

    def test_recovering_a_whole_project_owes_no_pinned_original(self):
        """O arquivo abriu inteiro: nao ha nada nele que o programa nao leia."""
        rich_project(self.tmp)
        origin = self.tmp / "livro.plez"
        self.assertEqual(1, run_instance(WRITE_AND_CRASH, str(origin), "texto recuperado").returncode)

        (snapshot,) = orphan_snapshots()
        restored = restore_project(snapshot)
        save_project(restored, origin)

        self.assertIsNone(restored.partial_source)
        self.assertEqual([], list(self.tmp.glob("*.original")))

    def test_the_debt_does_not_follow_the_project_to_another_file(self):
        """Recuperado e a origem sumiu: nao ha arquivo sendo sobrescrito, nada a guardar."""
        rich_project(self.tmp)
        origin = self.tmp / "livro.plez"
        truncate_part(origin, "state.json")
        self.assertEqual(1, run_instance(WRITE_AND_CRASH, str(origin), "texto recuperado").returncode)
        origin.rename(self.tmp / "levado-para-outra-pasta.plez")

        (snapshot,) = orphan_snapshots()
        restored = restore_project(snapshot)

        self.assertEqual(origin, snapshot.partial_source, "o snapshot nao guardou a divida")
        self.assertIsNone(restored.path)
        self.assertIsNone(restored.partial_source)

    def test_the_old_single_file_snapshot_asks_the_origin_about_the_debt(self):
        """Formato 1 nao tem o campo e nem precisa: restaurar carrega a origem."""
        rich_project(self.tmp)
        origin = self.tmp / "livro.plez"
        truncate_part(origin, "state.json")
        original = origin.read_bytes()
        legacy = {"version": 3, "raw_text": "texto antigo", "origin_path": str(origin), "saved_at": time.time()}
        (recovery_dir() / "session.json").write_text(json.dumps(legacy), encoding="utf-8")

        (snapshot,) = orphan_snapshots()
        restored = restore_project(snapshot)
        save_project(restored, origin)

        self.assertEqual(original, pinned_original_path(origin).read_bytes())

    def test_malformed_snapshots_are_skipped_not_raised(self):
        for index, payload in enumerate(
            [
                "[1, 2]",
                '{"project": 5}',
                '{"saved_at": "ontem"}',
                "nao e json",
                '{"project": {"raw_text": 7}}',
                '{"project": {"raw_text": "x", "state": ' + "[" * 200_000 + "]" * 200_000 + "}}",
            ]
        ):
            (recovery_dir() / f"lixo{index}.json").write_text(payload, encoding="utf-8")

        self.assertEqual([], orphan_snapshots())

    def test_one_broken_snapshot_does_not_hide_the_others(self):
        """Isto roda na abertura: um arquivo estragado nao pode esconder a recuperacao.

        O inteiro imenso em `saved_at` levantava `OverflowError` no meio da
        listagem, e o aninhamento fundo um `RecursionError` -- nenhum dos dois e
        `ValueError`, entao a lista inteira morria e a oferta nunca aparecia.

        O que sobra depois do conserto segue a regra do R-103: a data imensa
        volta ao padrao (o snapshot vai para o fim da fila, como o mais antigo) e
        o texto, que e o trabalho, continua sendo oferecido; o JSON que nem da
        para decodificar e que sai de vez.
        """
        run_instance(WRITE_AND_CRASH, str(save_project(Project(raw_text="x"), self.tmp / "a.plez")), "texto bom")
        (recovery_dir() / "zz-grande.json").write_text(
            '{"saved_at": ' + "9" * 400 + ', "project": {"raw_text": "texto de data imensa"}}', encoding="utf-8"
        )
        (recovery_dir() / "zz-fundo.json").write_text(
            '{"saved_at": 1.0, "project": {"raw_text": "texto fundo demais", "state": '
            + "[" * 200_000
            + "]" * 200_000
            + "}}",
            encoding="utf-8",
        )

        offered = orphan_snapshots()

        self.assertEqual(["texto bom", "texto de data imensa"], [snapshot.raw_text for snapshot in offered])
        self.assertEqual(0.0, offered[1].saved_at)

    def test_blank_text_is_not_worth_a_snapshot(self):
        run_instance(UNTITLED_AND_CRASH, "{}", "   \n  ")

        self.assertEqual([], orphan_snapshots())

    def test_a_lock_that_will_not_release_is_logged_and_still_does_not_hide_a_snapshot(self):
        """Soltar a trava pode falhar; o que nao pode e ninguem saber (R-906).

        Fechar o arquivo solta a trava do sistema operacional de qualquer
        jeito, e so por isso a proxima abertura nao fica presa num lock orfao
        -- se ficasse, o snapshot de um crash seguinte nao seria oferecido. O
        teste prende as duas coisas: o aviso no log e a oferta que sobrevive.
        """
        session = RecoverySession()
        session.write(Project(raw_text="1. e4 e5"), "1. e4 e5")
        snapshot_path = session.snapshot_path

        with (
            mock.patch.object(recovery, "_unlock", side_effect=OSError(13, "Acesso negado")),
            self.assertLogs(RECOVERY_LOGGER, level="WARNING") as logs,
        ):
            session.clear()

        self.assertIn("trava", logs.output[0])
        snapshot_path.write_text(
            json.dumps({"saved_at": time.time(), "project": {"raw_text": "depois do crash"}}), encoding="utf-8"
        )
        self.assertEqual(["depois do crash"], [snapshot.raw_text for snapshot in orphan_snapshots()])

    def test_a_lock_file_that_will_not_be_deleted_reaches_the_log(self):
        """Apagar o `.lock` pode falhar, e o aviso tem de chegar ao arquivo de log (R-906).

        `crash_safety.install` deixa o logger do programa em INFO, entao o
        `logger.debug` que estava aqui nunca entrava no log: na pratica era o
        silencio que a SPEC v3 par. 3.2 proibe. Nenhum snapshot se perde (a
        oferta olha os `.json`), mas quem for ver por que o `recovery/` vai
        enchendo precisa achar a linha.
        """
        session = RecoverySession()
        session.write(Project(raw_text="1. e4 e5"), "1. e4 e5")
        lock_path = session.lock_path

        with (
            mock.patch.object(Path, "unlink", _refusing_to_unlink(".lock")),
            self.assertLogs(RECOVERY_LOGGER, level="WARNING") as logs,
        ):
            session.clear()

        self.assertIn(lock_path.name, logs.output[0])
        self.assertTrue(lock_path.exists())
        self.assertFalse(session.snapshot_path.exists())

    def test_a_clean_close_says_nothing(self):
        session = RecoverySession()
        session.write(Project(raw_text="1. e4 e5"), "1. e4 e5")

        with self.assertNoLogs(RECOVERY_LOGGER, level="WARNING"):
            session.clear()


class WindowRecoveryTests(unittest.TestCase):
    """O mesmo caminho pela janela: o que o usuario faz depois de um crash (S-01 / U-02)."""

    def setUp(self):
        from PyQt6.QtWidgets import QApplication

        for path in recovery_dir().iterdir():
            path.unlink()
        self.app = QApplication.instance() or QApplication([])
        self.tmp = Path(tempfile.mkdtemp(prefix="recovery-ui-"))

    def test_recover_then_save_keeps_headers_dictionary_and_progress(self):
        from unittest import mock

        from PyQt6.QtTest import QTest
        from PyQt6.QtWidgets import QMessageBox
        from window_driver import save_project_as

        from pgn_live_editor.ui.main_window import MainWindow

        rich_project(self.tmp)
        origin = self.tmp / "livro.plez"
        run_instance(WRITE_AND_CRASH, str(origin), "1. e4 e5 2. Nf3 Nc6 3. Bb5 {depois do crash}")

        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            window = MainWindow()
            self.addCleanup(window.deleteLater)
            # A oferta vem logo depois de a janela abrir, na primeira volta do laco.
            QTest.qWait(0)

        self.assertTrue(window.is_dirty(), "o texto recuperado ainda nao esta no .plez")
        self.assertEqual([], orphan_snapshots(), "o orfao foi assumido por esta janela")
        self.assertTrue(window.recovery.snapshot_path.exists())

        save_project_as(window, origin)
        reopened = load_project(origin)
        self.assertIn("depois do crash", reopened.raw_text)
        self.assertEqual({"Event": "Torneio", "White": "Smyslov"}, reopened.header_template)
        self.assertEqual(["tD"], [entry.pattern for entry in reopened.dictionary.entries])
        self.assertEqual([0, 3], reopened.state.completed_games)
        self.assertEqual(4, reopened.state.diagram_records[0]["page"])
        self.assertFalse(window.recovery.snapshot_path.exists(), "salvo: o snapshot nao e mais preciso")

    def test_recovering_says_that_the_book_of_the_project_did_not_open(self):
        """ "Sessão recuperada" vinha depois e cobria o aviso do PDF."""
        from PyQt6.QtTest import QTest
        from PyQt6.QtWidgets import QMessageBox

        from pgn_live_editor.ui.main_window import MainWindow

        project = rich_project(self.tmp)
        project.state.pdf_path = str(self.tmp / "sumiu.pdf")
        origin = save_project(project, self.tmp / "livro.plez")
        run_instance(WRITE_AND_CRASH, str(origin), "1. e4 e5 {depois do crash}")

        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            window = MainWindow()
            self.addCleanup(window.deleteLater)
            self.addCleanup(window.recovery.clear)
            QTest.qWait(0)

        shown = window.statusBar().currentMessage()
        self.assertIn("Sessão recuperada", shown)
        self.assertIn("sumiu.pdf", shown)

    def test_work_outside_the_text_reaches_the_snapshot(self):
        from window_driver import AUTOSAVE_INTERVAL_MS, tick

        from pgn_live_editor.ui.main_window import MainWindow

        window = MainWindow()
        self.addCleanup(window.deleteLater)
        # Um snapshot esquecido vira "sessao para recuperar" na proxima janela da suite.
        self.addCleanup(window.recovery.clear)
        window.editor_panel.load_document_text("1. e4 e5 2. Nf3 Nc6")
        tick(window, AUTOSAVE_INTERVAL_MS)
        self.assertTrue(window.recovery.snapshot_path.exists())

        # So a partida concluida muda: o texto e o mesmo do ultimo autosave.
        window.games_panel.completion_toggled_signal.emit(0, True)
        tick(window, AUTOSAVE_INTERVAL_MS)

        snapshot = json.loads(window.recovery.snapshot_path.read_text(encoding="utf-8"))
        self.assertEqual([0], snapshot["project"]["state"]["completed_games"])


if __name__ == "__main__":
    unittest.main()
