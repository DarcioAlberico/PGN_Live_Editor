"""Fase 96: os botoes da fila de revisao mexem no trecho certo do texto."""

from __future__ import annotations

import time
import unittest
from dataclasses import replace
from unittest import mock

import _isolation  # noqa: F401
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from pgn_live_editor.core.issues import UNRECOGNIZED_MOVE
from pgn_live_editor.core.recognition_record import DOUBTFUL_MOVE, Reading, ReviewAction, build_recognition_records
from pgn_live_editor.services.parse_worker import readings_in
from pgn_live_editor.services.project_service import Project
from pgn_live_editor.ui.main_window import MainWindow

_app = QApplication.instance() or QApplication([])

# `3. Bc4` nao deixa `4. Bxc6` legal; o unico bispo que deixa e o de `Bb5` (Fase 97).
DEDUCED = "1. e4 e5 2. Nf3 Nc6 3. Bc4 a6 4. Bxc6 dxc6"
# `P4C` pode ser `b4` ou `g4`; so `b4` deixa o `BXP` seguinte legal (Fase 102).
TIED_DESCRIPTIVE = "1. P4R P4R 2. C3BR C3BR 3. P4C BXP"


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
        self.editor.load_document_text("1. e4 Qz7 e5 2. d4 Bx99 exd4 3. Nf3 Rte1 Nc6 4. c3")
        self.assertEqual(["Qz7", "Bx99", "Rte1"], self.queue())

        for _ in range(3):
            self.panel.comment_requested_signal.emit(self.panel.visible_records[:1])
            self.queued_in_place()

        self.assertEqual("1. e4 {Qz7} e5 2. d4 {Bx99} exd4 3. Nf3 {Rte1} Nc6 4. c3", self.editor.document_text())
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
        old = self.panel.visible_records[:1]
        cursor = self.editor.text_edit.textCursor()
        cursor.setPosition(0)
        cursor.insertText("abc ")

        for signal in (self.panel.comment_requested_signal, self.panel.accept_requested_signal):
            signal.emit(old)

        self.assertEqual("abc 1. e4 Qz7 2. d4 Bx99", self.editor.document_text())
        self.queued_in_place()

    def test_the_table_shows_the_queue_after_it_shrinks_grows_and_moves(self):
        """So a linha que mudou e trocada: nenhuma pode ficar com o texto de antes."""
        for text in (
            "1. e4 Qz7 2. d4 Bx99 3. Nf3 Rte1",
            "1. e4 e5 2. d4 Bx99 3. Nf3 Rte1",
            "1. e4 Zz9 2. d4 Qz7 3. Nf3 Bx99 4. c3 Rte1",
            "1. e4 e5",
            "1. e4 Qz7",
        ):
            with self.subTest(text):
                self.editor.load_document_text(text)
                table = self.panel.table
                shown = [table.item(row, 1).text() for row in range(table.rowCount())]
                ids = [table.item(row, 0).data(Qt.ItemDataRole.UserRole) for row in range(table.rowCount())]
                self.assertEqual(self.queue(), shown)
                self.assertEqual([record.source_id for record in self.panel.visible_records], ids)

    def test_a_row_that_looks_the_same_but_is_another_item_is_replaced(self):
        records = build_recognition_records("1. e4 Qz7 2. d4 Qz7")
        first, second = (index for index, record in enumerate(records) if record.raw_text == "Qz7")
        self.panel.set_records(records)

        records[first] = records[first].decide(ReviewAction.REJECTED)
        self.panel.set_records(records)

        shown = self.panel.table.item(0, 0).data(Qt.ItemDataRole.UserRole)
        self.assertEqual((1, records[second].source_id), (self.panel.table.rowCount(), shown))

    def test_the_same_queue_keeps_the_cells_and_a_new_one_is_built_once(self):
        self.editor.load_document_text("1. e4 Qz7 2. d4 Bx99")
        with mock.patch.object(self.panel.table, "setItem", wraps=self.panel.table.setItem) as built:
            self.editor.reparse_now()
            self.assertEqual(0, built.call_count)
            self.editor.load_document_text("1. e4 Qz8 2. d4 Bx99")
            self.assertEqual(7, built.call_count, "uma linha, uma vez")

    def wait_for_the_book(self) -> None:
        deadline = time.monotonic() + 20
        while not self.editor.analysis.is_complete and time.monotonic() < deadline:
            QTest.qWait(10)
        self.assertTrue(self.editor.analysis.is_complete)

    def test_a_move_read_from_the_continuation_waits_for_review(self):
        """Antes nascia aceito, enquanto o editor o pintava de amarelo (Fase 99)."""
        self.editor.load_document_text(DEDUCED)
        self.wait_for_the_book()

        found = [(r.raw_text, r.interpretation, r.proposal, r.action) for r in self.panel.visible_records]
        self.assertEqual([("Bc4", DOUBTFUL_MOVE, "Bb5", ReviewAction.PENDING)], found)
        self.queued_in_place()

    def test_accepting_it_writes_the_reading_and_it_leaves_the_queue(self):
        self.editor.load_document_text(DEDUCED)
        self.wait_for_the_book()

        self.panel.accept_requested_signal.emit(self.panel.visible_records[:1])

        self.assertEqual(DEDUCED.replace("Bc4", "Bb5"), self.editor.document_text())
        self.assertEqual([], self.queue())

    def states(self, text: str) -> list[tuple[str, str]]:
        """Os itens por conferir, com o estado; no livro pequeno a lista tem tambem os aceitos."""
        self.editor.load_document_text(text)
        self.wait_for_the_book()
        self.editor.reparse_now()
        self.queued_in_place()
        automatic = (ReviewAction.PENDING, ReviewAction.WAITING)
        return [(r.raw_text, r.action.value) for r in self.panel.records if r.action in automatic]

    def test_a_move_glued_to_its_number_and_read_does_not_wait_for_review(self):
        """O `e4` de `1.e4` ficava pendente so por nao ter espaco antes (Fase 105)."""
        self.assertEqual([], self.states("1.e4 e5 2.Nf3! Nc6 3.Bb5 a6"))

    def test_a_well_written_move_that_was_refused_waits_for_review(self):
        """`Ke3` tem forma de lance e nascia aceito, com alerta vermelho no editor."""
        self.assertEqual([("Ke3", "pending")], self.states("1. e4 e5 2. Ke3"))

    def test_only_the_first_refusal_is_pending_and_the_next_waits_for_it(self):
        text = "1. e4 e5 2. Ke3 Nc6 3. Kd4 Nf6"
        found = self.states(text)
        self.assertEqual(("Ke3", "pending"), found[0])
        self.assertIn(("Kd4", "waiting"), found)
        self.assertEqual(1, sum(state == "pending" for _raw, state in found))

        self.assertEqual([("Kd4", "pending")], [item for item in self.states(text.replace("Ke3", "Ke2"))][:1])

    def test_a_quoted_line_left_in_the_comment_does_not_wait_for_review(self):
        self.assertEqual([], self.states("1.e4 e5 {Como em} 1.d4 d5 2.c4 {e tambem} 2.Nf3 Nc6"))

    def test_a_descriptive_move_read_with_certainty_does_not_wait_for_review(self):
        self.assertEqual([], self.states("1. P4R P4R 2. C3BR C3BD"))

    def test_the_comment_mark_glued_to_a_doubtful_move_stays_when_accepting(self):
        """O token de `3.Bc4!` leva o `!`, e o lance do parser nao: a duvida passava sem ser vista."""
        text = "1.e4 e5 2.Nf3 Nc6 3.Bc4! a6 4.Bxc6 dxc6"
        self.assertEqual([("Bc4!", "pending")], self.states(text))
        self.assertEqual([("Bc4!", "Bb5!", ReviewAction.PENDING)], self.doubts())

        self.panel.accept_requested_signal.emit(self.panel.visible_records[:1])

        self.assertEqual(text.replace("Bc4!", "Bb5!"), self.editor.document_text())

    def test_what_an_old_project_left_pending_by_itself_is_not_kept(self):
        """O projeto gravado antes desta fase traz como pendente o `e4` que ninguem olhou."""
        text = "1.e4 e5 2.Nf3 Nc6 3.Bb5"
        old = build_recognition_records(text)
        self.assertEqual(["e4", "Nf3", "Bb5"], [r.raw_text for r in old if r.action is ReviewAction.PENDING])
        old = [r.decide(ReviewAction.REJECTED, at=1.0) if r.raw_text == "Nf3" else r for r in old]
        project = Project(raw_text=text)
        project.state.recognition_records = old

        self.window.session.switch_to(project)
        self.wait_for_the_book()
        self.editor.reparse_now()

        self.assertEqual([], self.queue())
        kept = [(r.raw_text, r.action) for r in project.state.recognition_records if r.is_human_decision]
        self.assertEqual([("Nf3", ReviewAction.REJECTED)], kept)
        self.assertNotIn("sem o trecho", self.window.statusBar().currentMessage())

    def test_the_row_that_waits_has_its_own_mark(self):
        self.states("1. e4 e5 2. Ke3 Nc6 3. Kd4")
        self.panel.cmb_action.setCurrentIndex(self.panel.cmb_action.findData("waiting"))
        self.assertIn("Kd4", self.queue())
        self.assertEqual("…", self.panel.table.item(0, 0).text())

    def row(self, number: int = 0) -> list[str]:
        table = self.panel.table
        return [table.item(number, column).text() for column in range(table.columnCount())]

    def choose(self, combo, value) -> None:
        index = combo.findData(value)
        self.assertGreaterEqual(index, 0, value)
        combo.setCurrentIndex(index)

    def test_the_row_says_in_portuguese_what_the_item_is(self):
        """Mostrava `MOVE_CANDIDATE`, `low`, `lance-recusado`, `pending` (Fase 108)."""
        self.states("1. e4 e5 2. Nf6 Nc6 3. Kd4")
        self.assertEqual(["⚠", "Nf6", "Nf3", "Lance recusado", "1", "—", "Pendente"], self.row())

        self.choose(self.panel.cmb_action, "waiting")
        waiting = ["…", "Kd4", "—", "Depende da recusa anterior", "1", "—", "Aguardando"]
        self.assertEqual(waiting, self.row(self.queue().index("Kd4")))

        self.states(DEDUCED)
        self.choose(self.panel.cmb_action, "pending")
        self.assertEqual(["⚠", "Bc4", "Bb5", "Leitura incerta", "1", "—", "Pendente"], self.row())

    def test_every_state_has_a_name(self):
        from pgn_live_editor.ui.review_panel import _STATES

        self.assertEqual(set(ReviewAction), set(_STATES))

    def test_accepting_a_refused_move_writes_the_suggestion_of_its_alert(self):
        text = "1.e4 e5 2.Nf3 Nc6 3.Bh5! a6"
        self.assertEqual(("Bh5!", "pending"), self.states(text)[0])
        self.panel.table.selectRow(0)
        self.assertTrue(self.panel.btn_accept.isEnabled())

        self.panel.btn_accept.click()

        self.assertEqual(text.replace("Bh5!", "Bb5!"), self.editor.document_text())
        self.assertEqual([], self.queue())

    def test_the_proposal_is_the_text_the_alert_would_write(self):
        """O alerta grava a escrita do livro quando ha uma, e nao o SAN (Fase 102)."""
        self.states("1. e4 e5 2. Ke3")
        segment = self.editor.analysis.active
        issue = next(issue for issue in segment.ast.issues if issue.code == UNRECOGNIZED_MOVE)
        issue.candidates[0] = replace(issue.candidates[0], replacement="R2R")

        self.assertEqual(["R2R"], [reading.suggestion for reading in readings_in(segment).values()])

    def test_dismissing_one_item_leaves_the_others_of_the_same_kind(self):
        """`Rejeitar regra` tirava da fila todos os lances recusados do livro (Fase 108)."""
        text = "1. e4 Qz7 e5 2. d4 Bx99 exd4 3. Nf3 Rte1 Nc6 4. c3"
        self.editor.load_document_text(text)
        self.panel.table.selectRow(1)

        self.panel.btn_dismiss.click()

        self.assertEqual(["Qz7", "Rte1"], self.queue())
        self.assertEqual(text, self.editor.document_text())
        self.editor.reparse_now()
        self.assertEqual(["Qz7", "Rte1"], self.queue())

    def dismiss(self, *raw_texts: str) -> None:
        self.panel.dismiss_requested_signal.emit([r for r in self.panel.records if r.raw_text in raw_texts])

    def test_a_dismissed_item_goes_back_to_the_queue_and_stays_there(self):
        """O filtro "Dispensado" mostrava o item, e nada o devolvia (Fase 110)."""
        text = "1. e4 Qz7 e5 2. d4 Bx99 exd4 3. Nf3 Rte1 Nc6 4. c3"
        before = self.states(text)
        self.panel.table.selectRow(0)
        self.assertFalse(self.panel.btn_restore.isEnabled(), "ainda na fila")
        self.dismiss("Qz7", "Rte1")
        self.assertFalse(self.panel.btn_restore.isEnabled())
        self.choose(self.panel.cmb_action, "rejected")
        self.assertEqual(["Qz7", "Rte1"], self.queue())
        self.panel.table.selectRow(1)
        self.assertTrue(self.panel.btn_restore.isEnabled())
        self.window.session.state_dirty = False

        self.panel.btn_restore.click()

        self.assertEqual(["Qz7"], self.queue())
        self.assertEqual("1 item(ns) devolvido(s) à fila.", self.window.statusBar().currentMessage())
        self.assertTrue(self.window.session.state_dirty)
        self.panel.table.selectRow(0)
        self.panel.btn_restore.click()
        self.assertEqual([], self.queue())
        self.assertEqual(before, self.states(text), "a analise seguinte mantem o que foi devolvido")

    def test_a_returned_item_that_depends_on_another_refusal_waits_for_it(self):
        before = self.states("1. e4 Qz7 2. d4 Bx99")
        self.assertIn(("Bx99", "waiting"), before)
        self.dismiss("Bx99")

        self.panel.restore_requested_signal.emit([r for r in self.panel.records if r.raw_text == "Bx99"])

        states = [(r.raw_text, r.action.value) for r in self.panel.records]
        self.assertEqual(before, [item for item in states if item[1] in ("pending", "waiting")])

    def test_a_returned_item_that_was_resolved_meanwhile_does_not_ask_for_review(self):
        """Dispensou o lance, e a correcao de outro o tornou legal: nada mais a conferir."""
        self.states("1. e4 e5 2. Ke3 Nc6 3. Nf3 a6 4. Kd3")
        self.dismiss("Kd3")
        self.assertIn("Kd3", [r.raw_text for r in self.panel.records if r.action is ReviewAction.REJECTED])
        self.states("1. e4 e5 2. Ke2 Nc6 3. Nf3 a6 4. Kd3")
        self.panel.restore_requested_signal.emit([r for r in self.panel.records if r.raw_text == "Kd3"])

        self.assertNotIn("Kd3", self.queue())
        self.assertEqual(
            "0 item(ns) devolvido(s) à fila. 1 já não pede(m) revisão.", self.window.statusBar().currentMessage()
        )

    def test_only_an_item_still_to_decide_can_be_dismissed(self):
        self.editor.load_document_text("1. e4 Qz7")
        self.choose(self.panel.cmb_action, "accepted")
        self.panel.table.selectRow(0)
        self.assertFalse(self.panel.btn_dismiss.isEnabled())
        self.choose(self.panel.cmb_action, "pending")
        self.panel.table.selectRow(0)
        self.assertTrue(self.panel.btn_dismiss.isEnabled())

    def test_each_filter_narrows_the_queue(self):
        refused, doubt = build_recognition_records(
            "1. e4 Ke3 e5 Bc4", readings={6: Reading(9), 13: Reading(16, "Bb5")}
        )[2::2]
        self.panel.set_records(
            [
                refused.with_provenance(game=0, page=4, pdf_path=None),
                doubt.with_provenance(game=0, page=5, pdf_path=None),
            ]
        )
        for combo, value, expected in (
            (self.panel.cmb_page, 4, ["Ke3"]),
            (self.panel.cmb_rule, "leitura-incerta", ["Bc4"]),
            (self.panel.cmb_altered, "no", ["Ke3"]),
        ):
            with self.subTest(value):
                self.panel.reset_filters()
                self.choose(combo, value)
                self.assertEqual(expected, self.queue())

    def test_the_filters_stay_when_the_text_is_read_again(self):
        """Cada tecla e cada decisao devolvia os filtros ao comeco (Fase 108)."""
        book = "\n\n".join(f'[Event "{n}"]\n\n1. e4 e5 2. Ke3 1-0' for n in range(3))
        self.states(book)
        self.assertEqual(3, len(self.queue()))
        self.choose(self.panel.cmb_game, 1)
        self.choose(self.panel.cmb_altered, "yes")
        self.choose(self.panel.cmb_rule, "lance-recusado")

        self.editor.reparse_now()
        self.assertEqual([1], [record.game for record in self.panel.visible_records])

        self.panel.set_records([record for record in self.panel.records if record.game != 1])
        self.assertEqual("Partida 2", self.panel.cmb_game.currentText(), "a partida resolvida continua escolhida")
        self.assertEqual([], self.queue())
        self.panel.show_preparing()
        self.assertEqual(1, self.panel.cmb_game.currentData())

    def test_another_project_starts_with_the_filters_at_the_beginning(self):
        self.states("1. e4 e5 2. Ke3")
        self.choose(self.panel.cmb_game, 0)
        self.choose(self.panel.cmb_action, "all")

        self.window.session.switch_to(Project(raw_text="1. d4 d5 2. Ke3"))

        self.assertIsNone(self.panel.cmb_game.currentData())
        self.assertEqual("pending", self.panel.cmb_action.currentData())
        self.choose(self.panel.cmb_game, 0)
        self.window.review.forget_origins()
        self.assertIsNone(self.panel.cmb_game.currentData())

    def test_games_and_pages_are_listed_in_order_and_numbered_from_one(self):
        """Vinham como texto, `1, 10, 11, 2`, e a primeira partida era a 0."""
        record = build_recognition_records("1. e4 Qz7")[-1]
        numbers = (10, 1, 9)
        self.panel.set_records([record.with_provenance(game=n, page=n, pdf_path=None) for n in numbers])
        for combo, labels in (
            (self.panel.cmb_game, ["Todas as partidas", "Partida 2", "Partida 10", "Partida 11"]),
            (self.panel.cmb_page, ["Todas as páginas", "Página 1", "Página 9", "Página 10"]),
        ):
            self.assertEqual(labels, [combo.itemText(index) for index in range(combo.count())])

    def doubts(self) -> list[tuple[str, str, ReviewAction]]:
        return [(r.raw_text, r.proposal, r.action) for r in self.panel.records if r.interpretation == DOUBTFUL_MOVE]

    def test_a_descriptive_move_read_from_the_continuation_waits_with_its_writing(self):
        """Antes era token nao reconhecido, e a proposta era o proprio `P4C` (Fase 102)."""
        self.editor.load_document_text(TIED_DESCRIPTIVE)
        self.wait_for_the_book()

        self.assertEqual([("P4C", "P4CD", ReviewAction.PENDING)], self.doubts())
        self.queued_in_place()

    def test_accepting_it_writes_descriptive_and_it_leaves_the_queue(self):
        self.editor.load_document_text(TIED_DESCRIPTIVE)
        self.wait_for_the_book()
        doubt = [r for r in self.panel.records if r.interpretation == DOUBTFUL_MOVE]

        self.panel.accept_requested_signal.emit(doubt)
        self.editor.reparse_now()
        self.wait_for_the_book()

        self.assertEqual(TIED_DESCRIPTIVE.replace("P4C", "P4CD"), self.editor.document_text())
        self.assertEqual([], self.doubts())

    def test_the_doubt_of_a_game_away_from_the_cursor_is_queued_too(self):
        book = f'[Event "A"]\n\n1. d4 d5 1-0\n\n[Event "B"]\n\n{DEDUCED} 0-1\n'
        self.editor.load_document_text(book)
        self.wait_for_the_book()
        self.editor.reparse_now()

        self.assertIn(("Bc4", "Bb5"), [(r.raw_text, r.proposal) for r in self.panel.visible_records])
        self.queued_in_place()

    def test_a_saved_project_asks_again_for_the_move_it_took_as_read(self):
        """O registro gravado antes desta fase dizia aceito sozinho; a analise de agora pede revisao."""
        project = Project(raw_text=DEDUCED)
        project.state.recognition_records = build_recognition_records(DEDUCED)
        self.window.session.switch_to(project)
        self.wait_for_the_book()
        self.editor.reparse_now()

        self.assertEqual(["Bc4"], self.queue())

    def test_a_decision_is_not_reported_as_lost_after_the_edit(self):
        self.editor.load_document_text("1. e4 Qz7 2. d4 Bx99")

        self.panel.comment_requested_signal.emit(self.panel.visible_records[:1])
        self.editor.reparse_now()

        self.assertNotIn("sem o trecho", self.window.statusBar().currentMessage())


class LargeBookQueueTests(QueueActionsTests):
    """Os mesmos gestos com o livro acima do limite, e o que so acontece ali."""

    GAMES = (
        '[Event "A"]\n\n{ PDF livro.pdf - página 3 } 1. e4 Qz7 2. d4 Bx99 1-0\n\n'
        '[Event "B"]\n\n{ PDF livro.pdf - página 4 } 1. d4 Qz7 2. c4 0-1\n'
    )

    def setUp(self):
        super().setUp()
        patcher = mock.patch("pgn_live_editor.ui.controllers.review.MAX_FULL_INVENTORY_CHARS", 10)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_queue_has_only_what_asks_for_review_with_its_page_and_game(self):
        self.editor.load_document_text(self.GAMES)
        self.assertEqual("lendo o livro...", self.panel.lbl_count.text())
        self.wait_for_the_book()

        self.assertEqual("2 item(ns)", self.panel.lbl_count.text())
        found = [(r.raw_text, r.game, r.source.page) for r in self.panel.visible_records]
        self.assertEqual([("Qz7", 0, 3), ("Qz7", 1, 4)], found)
        self.assertEqual(7, len(self.panel.records), "com os tres que esperam e as duas marcas de pagina")
        self.queued_in_place()

    def test_opening_a_large_project_keeps_the_saved_decisions(self):
        """Antes a lista era esvaziada, e o proximo salvamento apagava as decisoes do arquivo."""
        project = Project(raw_text=self.GAMES)
        project.state.recognition_records = [
            record.decide(ReviewAction.REJECTED, at=1.0) if record.raw_text == "Bx99" else record
            for record in build_recognition_records(self.GAMES)
        ]

        self.window.session.switch_to(project)

        def rejected():
            return [r.raw_text for r in project.state.recognition_records if r.action is ReviewAction.REJECTED]

        self.assertEqual(["Bx99"], rejected(), "enquanto o livro e lido")
        self.wait_for_the_book()
        self.assertEqual(["Bx99"], rejected())
        self.assertEqual(["Qz7", "Qz7"], self.queue())

    def test_a_saved_full_inventory_does_not_lose_the_decision_of_a_repeated_token(self):
        """Inventario completo contra a fila curta: sem token unico no meio, nada se alinhava."""
        text = "1. e4 Qz7 Bx99 " * 200
        records = build_recognition_records(text)
        middle = [index for index, record in enumerate(records) if record.raw_text == "Qz7"][100]
        records[middle] = records[middle].decide(ReviewAction.REJECTED, at=1.0)
        project = Project(raw_text=text)
        project.state.recognition_records = records

        self.window.session.switch_to(project)
        self.wait_for_the_book()

        kept = [r.source.start for r in project.state.recognition_records if r.is_human_decision]
        self.assertEqual([records[middle].source.start], kept)

    def test_ignoring_an_alert_before_the_book_is_read_touches_no_record(self):
        project = Project(raw_text=self.GAMES)
        project.state.recognition_records = build_recognition_records(self.GAMES)
        self.window.session.switch_to(project)
        issue = next(issue for issue in self.window.issues_panel.issues if issue.raw_text == "Qz7")

        self.window.review.ignore_issue(issue)

        self.assertFalse([record for record in project.state.recognition_records if record.is_human_decision])
        self.assertIn("Qz7", project.state.ignored_issue_tokens)


if __name__ == "__main__":
    unittest.main()
