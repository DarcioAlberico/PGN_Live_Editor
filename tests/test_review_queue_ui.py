"""Fase 96: os botoes da fila de revisao mexem no trecho certo do texto."""

from __future__ import annotations

import unittest
from dataclasses import replace

import _isolation  # noqa: F401
from PyQt6.QtWidgets import QApplication

from pgn_live_editor.core.recognition_record import build_recognition_records
from pgn_live_editor.services.project_service import Project
from pgn_live_editor.ui.main_window import MainWindow

_app = QApplication.instance() or QApplication([])


class QueueActionsTests(unittest.TestCase):
    def setUp(self):
        self.window = MainWindow()
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.recovery.clear)
        self.addCleanup(self.window.editor_panel.shutdown)
        self.editor = self.window.editor_panel
        self.panel = self.window.review_panel

    def queue(self) -> list[str]:
        return [record.raw_text for record in self.panel.visible_records]

    def queued_in_place(self) -> None:
        """Cada item da fila aponta para o proprio trecho no texto que esta na tela."""
        text = self.editor.document_text()
        for record in self.panel.records:
            self.assertEqual(record.raw_text, text[record.source.start : record.source.end])

    def test_commenting_one_item_after_another_wraps_each_in_place(self):
        """O segundo usava a posicao de antes da primeira edicao: `2. d{4 Bx}99`."""
        self.editor.load_document_text("1. e4 Qz7 2. d4 Bx99 3. Nf3 Rte1 4. c3")
        self.assertEqual(["Qz7", "Bx99", "Rte1"], self.queue())

        for _ in range(3):
            self.panel.comment_requested_signal.emit(self.panel.visible_records[:1])
            self.queued_in_place()

        self.assertEqual("1. e4 {Qz7} 2. d4 {Bx99} 3. Nf3 {Rte1} 4. c3", self.editor.document_text())
        self.assertEqual([], self.queue())

    def test_accepting_one_correction_after_another_replaces_each_in_place(self):
        # A proposta vem do projeto gravado; a analise de hoje nao propoe nenhuma.
        text = "1. e4 Qzz7 2. d4 Bxx9 3. c3"
        proposals = {"Qzz7": "e5", "Bxx9": "d5"}
        project = Project(raw_text=text)
        project.state.recognition_records = [
            replace(record, decision=proposals.get(record.raw_text)) for record in build_recognition_records(text)
        ]
        self.window.session.switch_to(project)
        self.assertEqual(["Qzz7", "Bxx9"], self.queue())

        for _ in proposals:
            self.panel.accept_requested_signal.emit(self.panel.visible_records[:1])
            self.queued_in_place()

        self.assertEqual("1. e4 e5 2. d4 d5 3. c3", self.editor.document_text())
        self.assertEqual([], self.queue())

    def test_an_item_older_than_the_text_is_not_applied(self):
        """Digitou e clicou antes de a analise chegar: a fila se refaz e nada e trocado."""
        self.editor.load_document_text("1. e4 Qz7 2. d4 Bx99")
        old = self.panel.visible_records[1:]
        cursor = self.editor.text_edit.textCursor()
        cursor.setPosition(0)
        cursor.insertText("abc ")

        for signal in (self.panel.comment_requested_signal, self.panel.accept_requested_signal):
            signal.emit(old)

        self.assertEqual("abc 1. e4 Qz7 2. d4 Bx99", self.editor.document_text())
        self.queued_in_place()

    def test_a_decision_is_not_reported_as_lost_after_the_edit(self):
        self.editor.load_document_text("1. e4 Qz7 2. d4 Bx99")

        self.panel.comment_requested_signal.emit(self.panel.visible_records[:1])
        self.editor.reparse_now()

        self.assertNotIn("sem o trecho", self.window.statusBar().currentMessage())


if __name__ == "__main__":
    unittest.main()
