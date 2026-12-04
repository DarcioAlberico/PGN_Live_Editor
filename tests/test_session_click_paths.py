"""Os caminhos de clique do ciclo de vida da sessao (R-706, SPEC_V3 §10.1).

A §10.1 manda um teste por fluxo. Cada fluxo tem mais de um fim -- o portao de
descarte oferece Salvar, Descartar e Cancelar, e salvar pode falhar -- e e o
fim que muda o que a pessoa ve. O que ja estava fixado fica onde esta:

- `test_session_switch.py`: abrir cancelado, recente cancelado, importar sem
  herdar dicionario, projeto novo sem a sessao anterior, decisoes humanas que
  sobrevivem a abertura;
- `test_full_pdf_result.py`: o PDF inteiro que termina durante a edicao;
- `test_recovery.py`: crash, recuperar e salvar sem perder nada do projeto;
- `test_schemas.py`: o `.plez` com configuracao ilegivel que abre com aviso;
- `test_text_hygiene.py`: "Salvar como" que falha na serializacao.

Aqui ficam os fins que faltavam: salvar pelo portao (e falhar, e desistir do
dialogo), descartar numa entrada de recentes, cancelar o projeto novo, recusar
o arquivo que nao abre, fechar a janela com trabalho, recusar a recuperacao e o
autosave que nao consegue gravar.
"""

from __future__ import annotations

import gc
import os
import sys
import tempfile
import unittest
from contextlib import suppress
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401
from pdf_fixture import write_pdf
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QMessageBox
from window_driver import (
    AUTOSAVE_INTERVAL_MS,
    answering_questions,
    choosing_open,
    choosing_save,
    open_project,
    refusals,
    tick,
    trigger,
    trigger_recent,
    type_text,
)

from pgn_live_editor.core.recognition_record import ReviewAction, build_recognition_records
from pgn_live_editor.services.engine_service import ENGINE_ENV_VAR
from pgn_live_editor.services.project_service import Project, load_project, recovery_dir, save_project
from pgn_live_editor.services.recovery import RecoverySession, orphan_snapshots
from pgn_live_editor.ui.main_window import MainWindow

CANCEL = QMessageBox.StandardButton.Cancel
DISCARD = QMessageBox.StandardButton.Discard
NO = QMessageBox.StandardButton.No
SAVE = QMessageBox.StandardButton.Save
YES = QMessageBox.StandardButton.Yes

GATE = "Trabalho não salvo"


def keep(test: unittest.TestCase, window: MainWindow) -> MainWindow:
    """Ao fim do teste a janela morre e a recuperacao dela sai do disco.

    Um snapshot esquecido aqui vira "sessao para recuperar" na proxima janela
    da suite -- de outro teste, que nao pediu dialogo nenhum.
    """
    test.addCleanup(window.deleteLater)
    test.addCleanup(window.recovery.clear)
    return window


def open_window(test: unittest.TestCase) -> MainWindow:
    """Uma janela nova, com qualquer oferta de recuperacao recusada."""
    with mock.patch.object(QMessageBox, "question", return_value=NO):
        return keep(test, MainWindow())


def forget_other_sessions() -> None:
    """Esvazia a pasta de recuperacao. O que uma instancia viva segura fica."""
    for path in recovery_dir().iterdir():
        with suppress(OSError):
            path.unlink()


class DiscardGateTests(unittest.TestCase):
    """Editar e trocar de projeto: o que acontece em cada botao do portao (R-105)."""

    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.tmp = Path(tempfile.mkdtemp(prefix="click-paths-"))
        self.mine = save_project(Project(raw_text="1. e4 e5"), self.tmp / "meu.plez")
        self.other = save_project(Project(raw_text="1. d4 d5"), self.tmp / "outro.plez")
        self.window = open_window(self)

    def edited_project(self) -> None:
        """O estado de onde todo fluxo parte: um projeto aberto e uma edicao por salvar."""
        open_project(self.window, self.other)  # entra nos recentes
        open_project(self.window, self.mine)
        type_text(self.window, " 2. Nf3")
        self.assertEqual("*meu - PGN Live Editor", self.window.windowTitle())

    def test_saving_at_the_gate_writes_the_project_then_opens_the_recent_one(self):
        self.edited_project()

        with answering_questions(SAVE) as asked:
            trigger_recent(self.window, self.other)

        self.assertEqual([GATE], [title for title, _ in asked])
        self.assertEqual("1. e4 e5 2. Nf3", load_project(self.mine).raw_text, "a edicao foi gravada")
        self.assertEqual("1. d4 d5", self.window.editor_panel.document_text())
        self.assertEqual("outro - PGN Live Editor", self.window.windowTitle())

    def test_discarding_at_the_gate_opens_the_recent_one_and_loses_the_edit(self):
        self.edited_project()

        with answering_questions(DISCARD) as asked:
            trigger_recent(self.window, self.other)

        self.assertEqual([GATE], [title for title, _ in asked])
        self.assertEqual("1. d4 d5", self.window.editor_panel.document_text())
        self.assertEqual("1. e4 e5", load_project(self.mine).raw_text, "descartar nao grava")
        self.assertEqual("outro - PGN Live Editor", self.window.windowTitle())

    def test_cancelling_the_gate_keeps_the_new_project_command_from_running(self):
        self.edited_project()

        with answering_questions(CANCEL) as asked:
            trigger(self.window, "Novo")

        self.assertEqual([GATE], [title for title, _ in asked])
        self.assertEqual("1. e4 e5 2. Nf3", self.window.editor_panel.document_text())
        self.assertEqual("*meu - PGN Live Editor", self.window.windowTitle())

    def test_a_save_that_fails_at_the_gate_keeps_the_work_and_never_opens_the_other(self):
        self.edited_project()
        # O disco encheu. A causa nao importa aqui -- `test_text_hygiene` fixa
        # uma falha de verdade; o que este teste cobra e o portao desistir da
        # troca quando a gravacao nao foi feita.
        failing = mock.patch(
            "pgn_live_editor.ui.controllers.session.save_project", side_effect=OSError("sem espaço no disco")
        )

        with failing, refusals() as refused, answering_questions(SAVE), choosing_open(self.other) as dialog:
            trigger(self.window, "Abrir projeto...")

        self.assertEqual(["Salvar projeto"], [title for title, _ in refused])
        self.assertIn("sem espaço no disco", refused[0][1])
        dialog.assert_not_called()
        self.assertEqual("1. e4 e5 2. Nf3", self.window.editor_panel.document_text())
        self.assertEqual("*meu - PGN Live Editor", self.window.windowTitle(), "o trabalho continua por salvar")
        self.assertEqual("1. e4 e5", load_project(self.mine).raw_text)

    def test_saving_an_unnamed_project_at_the_gate_adds_the_project_suffix(self):
        type_text(self.window, "1. c4 c5")
        target = self.tmp / "sem extensão"

        with answering_questions(SAVE), choosing_save(target), choosing_open(self.other):
            trigger(self.window, "Abrir projeto...")

        self.assertEqual("1. c4 c5", load_project(self.tmp / "sem extensão.plez").raw_text)
        self.assertEqual("1. d4 d5", self.window.editor_panel.document_text())

    def test_giving_up_on_the_save_dialog_leaves_everything_as_it_was(self):
        type_text(self.window, "1. f4 f5")
        before = sorted(path.name for path in self.tmp.iterdir())

        with answering_questions(SAVE), choosing_save(None), choosing_open(self.other) as dialog:
            trigger(self.window, "Abrir projeto...")

        dialog.assert_not_called()
        self.assertEqual(before, sorted(path.name for path in self.tmp.iterdir()), "nada foi gravado")
        self.assertEqual("1. f4 f5", self.window.editor_panel.document_text())
        self.assertEqual("*Sem título - PGN Live Editor", self.window.windowTitle())

    def test_a_project_file_that_does_not_open_is_refused_and_the_work_stays(self):
        self.edited_project()
        broken = self.tmp / "estragado.plez"
        broken.write_text("isto nao e um projeto", encoding="utf-8")

        with refusals() as refused, answering_questions(DISCARD), choosing_open(broken):
            trigger(self.window, "Abrir projeto...")

        self.assertEqual(["Abrir projeto"], [title for title, _ in refused])
        self.assertIn("Não foi possível abrir o projeto", refused[0][1])
        self.assertEqual("1. e4 e5 2. Nf3", self.window.editor_panel.document_text(), "nada abriu: o texto fica")
        self.assertEqual("*meu - PGN Live Editor", self.window.windowTitle())

    def test_a_file_that_cannot_be_read_is_refused_and_the_work_stays(self):
        self.edited_project()

        # Uma pasta no lugar do arquivo: `open` recusa em qualquer sistema.
        with refusals() as refused, answering_questions(DISCARD), choosing_open(self.tmp):
            trigger(self.window, "Importar PGN ou texto...")

        self.assertEqual(["Importar"], [title for title, _ in refused])
        self.assertIn("Não foi possível ler o arquivo", refused[0][1])
        self.assertEqual("1. e4 e5 2. Nf3", self.window.editor_panel.document_text())


class DecidedProjectTests(unittest.TestCase):
    """Abrir um `.plez` com decisoes aceitas: a fila volta vazia (SPEC_V3 §10.1)."""

    TEXT = "1. e4 Xa9 2. Nf3 Xb9 3. Bb5 Xc9 4. Ba4 Xd9 5. O-O Xe9 6. Re1 Xf9 7. c3 Xg9 8. d4 Xh9 9. h3 Xi9"

    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.tmp = Path(tempfile.mkdtemp(prefix="click-paths-decided-"))
        self.window = open_window(self)

    def test_nine_accepted_decisions_come_back_accepted_and_the_queue_is_empty(self):
        project = Project(raw_text=self.TEXT)
        fresh = build_recognition_records(self.TEXT)
        project.state.recognition_records = [
            record.decide(ReviewAction.ACCEPTED, decision="conferido na folha")
            if record.confidence == "low"
            else record
            for record in fresh
        ]
        path = save_project(project, self.tmp / "decidido.plez")
        self.assertEqual(9, sum(record.confidence == "low" for record in fresh), "nove tokens para decidir")

        open_project(self.window, path)

        records = self.window.project.state.recognition_records
        decided = [record for record in records if record.decision == "conferido na folha"]
        self.assertEqual(9, len(decided))
        self.assertEqual({ReviewAction.ACCEPTED}, {record.action for record in decided})
        self.assertEqual("0 item(ns)", self.window.review_panel.lbl_count.text(), "nada voltou para a fila")


class ClosingTests(unittest.TestCase):
    """Fechar a janela com trabalho por salvar (R-102, R-105)."""

    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.tmp = Path(tempfile.mkdtemp(prefix="click-paths-close-"))
        forget_other_sessions()
        self.window = open_window(self)
        self.window.show()
        self.window.editor_panel.load_document_text("1. e4 e5 2. Nf3 Nc6")
        type_text(self.window, " 3. Bb5")

    def test_cancelling_the_exit_keeps_the_window_open_with_the_work(self):
        tick(self.window, AUTOSAVE_INTERVAL_MS)
        self.assertTrue(self.window.recovery.snapshot_path.exists())

        with answering_questions(CANCEL) as asked:
            self.window.close()

        self.assertEqual(["Sair"], [title for title, _ in asked])
        self.assertTrue(self.window.isVisible(), "a janela continua aberta")
        self.assertEqual("1. e4 e5 2. Nf3 Nc6 3. Bb5", self.window.editor_panel.document_text())
        self.assertTrue(self.window.recovery.snapshot_path.exists(), "a recuperacao continua de pe")

    def test_saving_on_the_way_out_writes_the_file_and_closes(self):
        target = self.tmp / "ao sair.plez"

        with answering_questions(SAVE) as asked, choosing_save(target):
            self.window.close()

        self.assertEqual(["Sair"], [title for title, _ in asked])
        self.assertFalse(self.window.isVisible(), "a janela fechou")
        self.assertEqual("1. e4 e5 2. Nf3 Nc6 3. Bb5", load_project(target).raw_text)
        self.assertFalse(self.window.recovery.snapshot_path.exists(), "salvo: nada para recuperar")

    def test_leaving_with_work_running_erases_only_this_window_snapshot(self):
        """Fechar com o PDF aberto, uma analise em andamento e um pedido ao motor em voo.

        O OCR de diagramas precisa do extra `diagram-ocr`, que o venv de
        desenvolvimento nao tem: o `WorkerHost` dele existe e e desligado, mas
        nao chega a rodar.
        """
        other_window = RecoverySession()
        self.addCleanup(other_window.clear)
        other_window.write(Project(raw_text="o livro da outra janela"), "o livro da outra janela")
        tick(self.window, AUTOSAVE_INTERVAL_MS)
        self.window.pdf_panel.open_pdf(write_pdf(self.tmp / "livro.pdf", [["1.e4 e5"], ["2.Nf3 Nc6"]]))
        type_text(self.window, " a6")
        with mock.patch.dict(os.environ, {ENGINE_ENV_VAR: sys.executable}):
            trigger(self.window, "Conferir a partida com o motor")

        with (
            answering_questions(DISCARD),
            # O motor pode reclamar do executavel que nao fala UCI: ninguem
            # precisa ficar preso nesse aviso para a janela fechar.
            mock.patch.object(QMessageBox, "warning", return_value=QMessageBox.StandardButton.Ok),
        ):
            self.window.close()

        self.assertFalse(self.window.isVisible(), "a janela fechou")
        self.assertFalse(self.window.recovery.snapshot_path.exists(), "saiu limpo: nada para recuperar")
        self.assertTrue(other_window.snapshot_path.exists(), "o trabalho da outra janela nao foi apagado")


class RecoveryOfferTests(unittest.TestCase):
    """A oferta de recuperacao ao abrir, depois de uma instancia morrer (R-102)."""

    LOST = "1. e4 e5 {perdido no crash}"

    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.tmp = Path(tempfile.mkdtemp(prefix="click-paths-recovery-"))
        forget_other_sessions()

    def plant_dead_session(self, text: str) -> Path:
        """Uma instancia que gravou e morreu: o arquivo fica, a trava do sistema cai."""
        origin = save_project(Project(raw_text="1. e4 e5"), self.tmp / "origem.plez")
        dead = RecoverySession()
        dead.write(load_project(origin), text)
        self.assertEqual([], orphan_snapshots(), "enquanto vive, o snapshot nao e oferecido")
        del dead
        gc.collect()
        return origin

    def test_declining_the_offer_leaves_the_editor_empty_and_does_not_ask_again(self):
        origin = self.plant_dead_session(self.LOST)

        with answering_questions(NO) as asked:
            window = keep(self, MainWindow())
            # A oferta vem na primeira volta do laco, logo depois de a janela abrir.
            QTest.qWait(0)

        (title, text) = asked[0]
        self.assertEqual("Recuperar sessão", title)
        self.assertIn(origin.name, text, "a oferta diz de qual projeto e o trabalho")
        self.assertIn(f"{len(self.LOST)} caracteres", text, "e quanto trabalho ha nele")
        self.assertEqual("", window.editor_panel.document_text(), "recusado: nada entrou no editor")
        self.assertEqual("Sem título - PGN Live Editor", window.windowTitle())
        self.assertEqual([], orphan_snapshots(), "o snapshot recusado nao volta na proxima abertura")

    def test_accepting_the_offer_opens_the_lost_work_as_unsaved(self):
        self.plant_dead_session(self.LOST)

        with answering_questions(YES):
            window = keep(self, MainWindow())
            QTest.qWait(0)

        self.assertEqual(self.LOST, window.editor_panel.document_text())
        self.assertEqual("*origem - PGN Live Editor", window.windowTitle(), "o asterisco pede o salvar")
        self.assertEqual([], orphan_snapshots(), "o orfao passou a ser desta janela")
        self.assertTrue(window.recovery.snapshot_path.exists())


class AutosaveTests(unittest.TestCase):
    """O que a pessoa ve do autosave enquanto digita (R-102)."""

    # Mais de 200 teclas: o autosave nao espera os 30 s do temporizador.
    LONG_STRETCH = " 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 5. O-O Be7 6. Re1 b5 7. Bb3 d6" * 4

    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        forget_other_sessions()
        self.window = open_window(self)
        self.window.editor_panel.load_document_text("1. e4 e5")

    def test_two_hundred_characters_are_snapshotted_without_waiting_for_the_timer(self):
        self.assertFalse(self.window.recovery.snapshot_path.exists())
        self.assertGreater(len(self.LONG_STRETCH), 200)

        type_text(self.window, self.LONG_STRETCH)

        self.assertTrue(self.window.recovery.snapshot_path.exists())
        self.assertEqual("recuperação gravada", self.window.lbl_autosave.text())

    def test_a_session_with_nothing_new_is_not_snapshotted_again(self):
        """Sem edicao, o temporizador passa em branco: nao ha estado novo para guardar."""
        tick(self.window, AUTOSAVE_INTERVAL_MS)
        self.assertEqual("recuperação gravada", self.window.lbl_autosave.text())

        # Uma segunda gravacao nao passaria calada: o disco cheio apareceria no rotulo.
        with mock.patch.object(RecoverySession, "write", side_effect=OSError("disco cheio")):
            tick(self.window, AUTOSAVE_INTERVAL_MS)

        self.assertEqual("recuperação gravada", self.window.lbl_autosave.text(), "nao houve segunda gravacao")

    def test_an_autosave_that_cannot_write_says_so_and_keeps_the_text(self):
        with mock.patch.object(RecoverySession, "write", side_effect=OSError("disco cheio")):
            type_text(self.window, " 2. Nf3")
            tick(self.window, AUTOSAVE_INTERVAL_MS)

        self.assertEqual("autosave indisponível", self.window.lbl_autosave.text())
        self.assertFalse(self.window.recovery.snapshot_path.exists())
        self.assertEqual("1. e4 e5 2. Nf3", self.window.editor_panel.document_text())


if __name__ == "__main__":
    unittest.main()
