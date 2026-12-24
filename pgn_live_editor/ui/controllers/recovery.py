"""Autosave, recuperacao de sessao e o aviso de erro inesperado (R-102, S-03, R-601)."""

from __future__ import annotations

import logging
from dataclasses import replace

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QMessageBox

from ...services.recovery import discard, orphan_snapshots, restore_project
from ..qt_helpers import single_shot
from .base import Controller

logger = logging.getLogger(__name__)

AUTOSAVE_INTERVAL_MS = 30_000
AUTOSAVE_CHAR_THRESHOLD = 200


class RecoveryController(Controller):
    """Guarda o trabalho nao salvo num snapshot e o oferece de volta depois de uma queda."""

    def __init__(self, window, session):
        super().__init__(window, session)
        self._chars_since_autosave = 0
        self._last_autosaved_text = ""
        self._last_autosaved_generation = 0
        self._unexpected_error_box: QMessageBox | None = None
        session.settled.connect(self._settle)

        self.autosave_timer = QTimer(self)
        self.autosave_timer.setInterval(AUTOSAVE_INTERVAL_MS)
        self.autosave_timer.timeout.connect(self.autosave)
        self.autosave_timer.start()

    def _settle(self) -> None:
        """O texto do projeto e o do disco: a recuperacao recomeca daqui."""
        self._last_autosaved_text = self.session.project.raw_text
        self._chars_since_autosave = 0
        self._last_autosaved_generation = self.session.generation

    def on_edited(self) -> None:
        self._chars_since_autosave += 1
        if self._chars_since_autosave >= AUTOSAVE_CHAR_THRESHOLD:
            self.autosave()

    def autosave(self) -> None:
        text = self.editor.document_text()
        self._chars_since_autosave = 0

        generation = self.session.generation
        if not text.strip() or (text == self._last_autosaved_text and generation == self._last_autosaved_generation):
            return

        label = self.window.lbl_autosave
        try:
            self._write_snapshot(text)
        except OSError:
            logger.warning("Autosave falhou", exc_info=True)
            label.setText("autosave indisponível")
            return

        self._last_autosaved_text = text
        self._last_autosaved_generation = generation
        label.setText("recuperação gravada")
        single_shot(self, 4000, lambda: label.setText(""))

    def emergency_snapshot(self) -> None:
        """Grava a recuperacao ja, sem olhar contador: chamado por `crash_safety`."""
        text = self.editor.document_text()
        if text.strip():
            generation = self.session.generation
            self._write_snapshot(text)
            self._last_autosaved_text = text
            self._last_autosaved_generation = generation

    def _write_snapshot(self, text: str) -> None:
        """O projeto inteiro com o texto do editor -- sem mexer no projeto da sessao.

        `is_dirty` compara o editor com `project.raw_text`; sincronizar o
        projeto aqui faria o programa esquecer que ha trabalho nao salvo.
        """
        project = self.session.project
        meta = replace(
            project.meta,
            notation_locale=self.editor.notation_locale,
            main_line_locale=self.editor.main_line_locale,
        )
        self.session.recovery.write(replace(project, meta=meta), text, cursor_position=self.editor.cursor_position())

    def offer_session_recovery(self) -> None:
        """Oferece o snapshot mais novo de uma instancia que morreu (R-102)."""
        orphans = orphan_snapshots()
        if not orphans:
            return
        snapshot = orphans[0]

        minutes = int(snapshot.age_seconds // 60)
        when = f"há {minutes} min" if minutes else "há menos de 1 min"
        origin = snapshot.origin_path.name if snapshot.origin_path else "projeto sem nome"
        others = f"\n(Há mais {len(orphans) - 1} sessão(ões) para recuperar depois.)" if len(orphans) > 1 else ""

        choice = QMessageBox.question(
            self.window,
            "Recuperar sessão",
            f"O editor foi fechado sem salvar.\n\n"
            f"Origem: {origin}\n"
            f"Gravado {when} ({len(snapshot.raw_text)} caracteres).{others}\n\n"
            "Deseja recuperar esse trabalho?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if choice == QMessageBox.StandardButton.Yes:
            self._recover(snapshot)
        else:
            discard(snapshot)

    def _recover(self, snapshot) -> None:
        """Reabre o projeto inteiro do snapshot; ele passa a ser desta janela."""
        self.session.switch_to(restore_project(snapshot), cursor_position=snapshot.cursor_position)
        # O texto recuperado ainda nao esta no `.plez`: salvar e o que consolida.
        self.session.mark_dirty(retitle=False)
        self._write_snapshot(self.editor.document_text())
        discard(snapshot)
        self.session.update_window_title()
        recovered = "Sessão recuperada. Salve o projeto para consolidar."
        self.window.report(f"{recovered} {self.window.diagrams.pdf_notice}".strip(), 8000)

    def show_unexpected_error(self, summary: str) -> None:
        """Aviso nao modal: o programa continua aberto e o trabalho foi guardado."""
        from ...services.crash_safety import log_path

        location = log_path()
        text = (
            "Ocorreu um erro inesperado. O programa continua aberto e o texto foi "
            "guardado para recuperação.\n\n"
            f"{summary}" + (f"\n\nDetalhes no log:\n{location}" if location else "")
        )
        box = self._unexpected_error_box
        if box is None:
            box = QMessageBox(self.window)
            box.setIcon(QMessageBox.Icon.Warning)
            box.setWindowTitle("Erro inesperado")
            box.setModal(False)
            self._unexpected_error_box = box
        box.setText(text)
        box.show()
