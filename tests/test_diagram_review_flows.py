"""A revisao de diagramas na janela segue a politica unica da R-505 (SPEC v3 6.4).

Tres caminhos levam a revisao manual -- o lote do botao, o duplo clique num diagrama e a
fila -- e antes eles discordavam: o lote mantinha pendente a leitura de confianca baixa
que a pessoa acabara de conferir, e o clique revisava uma copia que o projeto nao guardava.
"""

from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401
from pdf_fixture import write_pdf
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication, QDialog, QFileDialog, QMessageBox
from window_driver import trigger

from pgn_live_editor.chess_diagram_ocr.provenance import DiagramProvenance
from pgn_live_editor.core.diagram_review import apply_manual_fen, record_review_reasons
from pgn_live_editor.core.diagram_text import diagram_block, diagram_comment, mark_comment
from pgn_live_editor.core.fen_tools import DIAGRAM_MARK
from pgn_live_editor.services.diagram_ocr import DiagramRecognition
from pgn_live_editor.services.export_service import build_book_pgn
from pgn_live_editor.services.parse_worker import build_games_for_export
from pgn_live_editor.services.project_service import Project, ProjectState, load_project, save_project
from pgn_live_editor.ui.diagram_queue_dialog import ORDER_BY_CONFIDENCE, DiagramQueueDialog
from pgn_live_editor.ui.main_window import MainWindow
from pgn_live_editor.ui.position_editor import PositionEditorDialog

_app = QApplication.instance() or QApplication([])

# O caso real da O-02: lido com confianca alta, as duas vezes legais, o lado e chute.
FEN = "8/8/5N2/8/7p/8/8/5K1k w - - 0 1"
# A mesma posicao com as pretas jogando: o que a pessoa decide na fila ou no duplo clique.
BLACK_TO_MOVE = "8/8/5N2/8/7p/8/8/5K1k b - - 0 1"
# Legal com as brancas jogando; com as pretas, o rei branco ficaria em xeque sem ser a vez dele.
WHITE_IN_CHECK = "4k3/8/8/8/8/8/8/4K2r w - - 0 1"
# A posicao da O-02 com um peao branco fantasma em g4, do tipo que um algarismo impresso na
# casa produz (Fase 53): a posicao e legal, e o lance que o livro imprime nao sai dela.
PHANTOM_PAWN = "8/8/5N2/8/6Pp/8/8/5K1k w - - 0 1"


def _reading(**fields) -> DiagramRecognition:
    values = {
        "index": 1,
        "provenance": DiagramProvenance.from_record({"fen": FEN, "side_source": "default", "orientation_margin": 0.9}),
        "min_confidence": 0.99,
        "mean_confidence": 0.99,
        "uncertain_squares": (),
        "rotation": 0,
        "orientation_ambiguous": False,
        "is_legal": True,
        "problems": (),
        "bbox_pdf": (10.0, 10.0, 200.0, 200.0),
        "detection_source": "teste",
        "source_root": "",
    }
    return DiagramRecognition(**{**values, **fields})


def _person_confirms():
    """A pessoa abre o dialogo de revisao e confirma a posicao como esta."""
    return mock.patch.object(PositionEditorDialog, "exec", return_value=QDialog.DialogCode.Accepted)


class ReviewFlowTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        book = write_pdf(Path(self._temp.name) / "livro.pdf", [["Diagrama 1"]])
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            self.window = MainWindow()
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.pdf_panel.close_pdf)
        mock.patch.object(self.window.diagram_ocr, "request", return_value=1).start()
        self.addCleanup(mock.patch.stopall)
        self.window.pdf_panel.open_pdf(book)
        self.window.editor_panel.load_document_text("1. e4 e5")

    def stored(self) -> dict:
        (record,) = self.window.project.state.diagram_records
        return record

    def test_a_reading_with_a_guessed_side_reaches_the_project_pending(self):
        trigger(self.window, "Ler todos os diagramas da página")
        with mock.patch.object(PositionEditorDialog, "exec", return_value=QDialog.DialogCode.Rejected):
            self.window.diagram_ocr.finished_signal.emit((0, [_reading()]))

        self.assertEqual(("pending", "default"), (self.stored()["review"], self.stored()["side_source"]))

    def test_a_doubtful_reading_the_person_confirmed_in_the_batch_is_accepted(self):
        trigger(self.window, "Ler todos os diagramas da página")
        with _person_confirms():
            self.window.diagram_ocr.finished_signal.emit((0, [_reading(min_confidence=0.5)]))

        self.assertEqual(("accepted", "manual"), (self.stored()["review"], self.stored()["side_source"]))
        self.assertNotIn("revisão necessária", self.window.editor_panel.document_text())

    def test_reviewing_a_clicked_reading_is_kept_in_the_project(self):
        self.window.pdf_panel.diagram_clicked_signal.emit(0, 50.0, 50.0)
        with _person_confirms(), mock.patch.object(self.window.chess_panel, "show_fen_position"):
            self.window.diagram_ocr.finished_signal.emit((0, [_reading(min_confidence=0.5)]))

        self.assertEqual(("accepted", "manual"), (self.stored()["review"], self.stored()["side_source"]))

    def test_the_export_warning_says_how_many_wait_only_for_the_side(self):
        self.window.project.state.diagram_records = [
            _reading().to_record(pdf_path="livro.pdf", page=10),
            _reading().to_record(pdf_path="livro.pdf", page=11),
            _reading(min_confidence=0.5).to_record(pdf_path="livro.pdf", page=12),
        ]
        with (
            mock.patch.object(QMessageBox, "warning", return_value=QMessageBox.StandardButton.Cancel) as warned,
            mock.patch.object(QFileDialog, "getSaveFileName", return_value=("", "")) as save_dialog,
        ):
            trigger(self.window, "Exportar o livro num arquivo...")

        save_dialog.assert_not_called()
        text = warned.call_args.args[2]
        self.assertIn("Há 3 posição(ões)", text)
        self.assertIn("Destas, 2 só pelo lado a jogar", text)


class ReviewDialogTests(unittest.TestCase):
    @staticmethod
    def _deduced_castling_record() -> dict[str, object]:
        """Uma leitura cujo roque saiu da posicao: ele vem no FEN, e por isso pede conferencia."""
        return {
            "pdf_path": "livro.pdf",
            "page": 126,
            "diagram": 0,
            "fen": "4k2r/8/8/8/8/8/8/2RR2K1 b k - 0 20",
            "side_source": "caption-move",
            "castling": "k",
            "castling_source": "inferred",
            "orientation_margin": 0.9,
            "min_confidence": 0.999,
        }

    def test_the_deduced_castling_stays_in_the_fen_the_person_confirms(self):
        """R-505: o roque deduzido e motivo de revisao, e confirma-lo e nao mexer nele."""
        dialog = PositionEditorDialog.for_record(self._deduced_castling_record())
        self.addCleanup(dialog.deleteLater)

        self.assertEqual("Conferir: roque inferido", dialog.lbl_reasons.text())
        self.assertTrue(dialog.chk_rights["k"].isChecked())
        self.assertEqual("4k2r/8/8/8/8/8/8/2RR2K1 b k - 0 20", dialog.reviewed_fen())

    def test_the_person_can_take_the_deduced_castling_out_of_the_fen(self):
        """A deducao erra quando o rei ou a torre andou e voltou; tirar o direito e a resposta."""
        dialog = PositionEditorDialog.for_record(self._deduced_castling_record())
        self.addCleanup(dialog.deleteLater)

        dialog.chk_rights["k"].setChecked(False)
        dialog.chk_rights["k"].clicked.emit(False)
        self.assertEqual("4k2r/8/8/8/8/8/8/2RR2K1 b - - 0 20", dialog.reviewed_fen())

    def test_reopening_a_reviewed_diagram_does_not_bring_the_right_back(self):
        """`castling_source` segue dizendo `inferred` depois da revisao; o `side_source`, nao.

        Sem isto a caixa reaparecia marcada sobre o FEN da pessoa e devolvia ao PGN o direito
        que ela acabara de tirar, a cada vez que o diagrama fosse reaberto.

        Com as quatro caixas do editor de posicao isso sai do FEN da pessoa, e nao de um campo
        a parte: o direito que ela tirou nao esta no FEN, entao a caixa reabre desmarcada.
        """
        record = self._deduced_castling_record()
        apply_manual_fen(record, "4k2r/8/8/8/8/8/8/2RR2K1 b - - 0 20")
        dialog = PositionEditorDialog.for_record(record)
        self.addCleanup(dialog.deleteLater)

        self.assertFalse(dialog.chk_rights["k"].isChecked())
        self.assertEqual("4k2r/8/8/8/8/8/8/2RR2K1 b - - 0 20", dialog.reviewed_fen())

    def test_a_castling_nobody_deduced_is_left_alone(self):
        """Roque escrito a mao no FEN: ninguem o zera por tras, e as tres caixas chegam marcadas."""
        record = {**self._deduced_castling_record(), "fen": "4k2r/8/8/8/8/8/8/R3K2R w KQk - 0 20"}
        apply_manual_fen(record, str(record["fen"]))
        dialog = PositionEditorDialog.for_record(record)
        self.addCleanup(dialog.deleteLater)

        self.assertEqual([True, True, True, False], [dialog.chk_rights[letter].isChecked() for letter in "KQkq"])
        self.assertEqual("4k2r/8/8/8/8/8/8/R3K2R w KQk - 0 20", dialog.reviewed_fen())


def _from_question() -> DiagramProvenance:
    """A leitura cuja vez saiu da pergunta impressa ao lado do diagrama (Fase 50)."""
    return DiagramProvenance.from_record({"fen": FEN, "side_source": "question", "orientation_margin": 0.9})


def _cell(dialog: DiagramQueueDialog, row: int, header: str) -> str:
    """O texto da celula desta linha na coluna com este titulo."""
    headers = [dialog.table.horizontalHeaderItem(column).text() for column in range(dialog.table.columnCount())]
    return dialog.table.item(row, headers.index(header)).text()


def _all_pending(dialog: DiagramQueueDialog) -> None:
    """O filtro "Pendentes": o diagrama so pelo lado junto dos outros, como a fila era antes da Fase 61."""
    dialog.cmb_state.setCurrentIndex(dialog.cmb_state.findData("pending"))


class QueueOrderTests(unittest.TestCase):
    """Chegar primeiro na pior leitura: 101 das 1 740 partidas exportadas comecam numa delas."""

    def open(self, *confidences: float) -> DiagramQueueDialog:
        records = [
            _reading(min_confidence=value).to_record(pdf_path="livro.pdf", page=10 + index)
            for index, value in enumerate(confidences)
        ]
        dialog = DiagramQueueDialog(records)
        self.addCleanup(dialog.deleteLater)
        _all_pending(dialog)
        return dialog

    @staticmethod
    def pages(dialog: DiagramQueueDialog) -> list[str]:
        return [dialog.table.item(row, 1).text() for row in range(dialog.table.rowCount())]

    def test_the_queue_opens_with_the_least_confident_reading_first(self):
        dialog = self.open(0.99, 0.07, 0.5)

        self.assertEqual(ORDER_BY_CONFIDENCE, dialog.cmb_order.currentData())
        self.assertEqual(["11", "12", "10"], self.pages(dialog))

    def test_the_order_of_the_document_is_one_choice_away(self):
        dialog = self.open(0.99, 0.07, 0.5)

        dialog.cmb_order.setCurrentIndex(dialog.cmb_order.findData(None))

        self.assertEqual(["10", "11", "12"], self.pages(dialog))

    def test_two_readings_of_the_same_confidence_keep_the_order_of_the_document(self):
        dialog = self.open(0.5, 0.07, 0.5)

        self.assertEqual(["11", "10", "12"], self.pages(dialog))

    def test_reviewing_the_next_one_takes_the_most_doubtful_of_the_list(self):
        dialog = self.open(0.99, 0.07)

        with (
            _person_confirms(),
            mock.patch.object(PositionEditorDialog, "reviewed_fen", return_value=BLACK_TO_MOVE),
        ):
            dialog.btn_next.click()

        self.assertEqual(("accepted", BLACK_TO_MOVE), (dialog.records[1]["review"], dialog.records[1]["fen"]))
        self.assertEqual("pending", dialog.records[0]["review"])

    def test_the_band_of_confidence_leaves_out_what_is_above_the_ceiling(self):
        dialog = self.open(0.99, 0.07, 0.5)

        dialog.spn_confidence_max.setValue(80.0)
        self.assertEqual(["11", "12"], self.pages(dialog))

        dialog.spn_confidence.setValue(10.0)
        self.assertEqual(["12"], self.pages(dialog))


class QueueReasonsTests(unittest.TestCase):
    def test_the_queue_says_why_each_diagram_waits(self):
        record = _reading().to_record(pdf_path="livro.pdf", page=10)
        dialog = DiagramQueueDialog([record])
        self.addCleanup(dialog.deleteLater)
        _all_pending(dialog)

        self.assertEqual("lado a jogar incerto", _cell(dialog, 0, "Motivos"))

    def test_the_queue_names_where_the_side_came_from_in_words(self):
        """A fila e para pessoa: ela le o rotulo, e nao o `question` que a tag leva ao texto."""
        record = _reading(provenance=_from_question()).to_record(pdf_path="livro.pdf", page=10)
        dialog = DiagramQueueDialog([{**record, "review": "pending"}])
        self.addCleanup(dialog.deleteLater)

        self.assertEqual("w (da pergunta do livro)", _cell(dialog, 0, "Lado"))

    def test_a_source_outside_the_vocabulary_shows_the_value_that_is_written(self):
        """Registro de uma versao anterior, ou campo editado a mao: a linha aparece como esta."""
        record = _reading().to_record(pdf_path="livro.pdf", page=10)
        dialog = DiagramQueueDialog([{**record, "side_source": "inventado"}])
        self.addCleanup(dialog.deleteLater)

        self.assertEqual("w (inventado)", _cell(dialog, 0, "Lado"))

    def test_the_queue_is_searched_by_the_label_and_by_the_raw_value_alike(self):
        """Busca-se o que se le na linha, e tambem o que a tag escreve no texto."""
        question = _reading(provenance=_from_question()).to_record(pdf_path="livro.pdf", page=10)
        records = [{**question, "review": "pending"}, _reading().to_record(pdf_path="livro.pdf", page=11)]
        dialog = DiagramQueueDialog(records)
        self.addCleanup(dialog.deleteLater)

        for query in ("da pergunta do livro", "pergunta", "question"):
            with self.subTest(query=query):
                dialog.txt_filter.setText(query)
                self.assertEqual(["10"], [dialog.table.item(row, 1).text() for row in range(dialog.table.rowCount())])

    def test_the_queue_can_be_searched_by_reason(self):
        legal = _reading(provenance=DiagramProvenance.from_record({"fen": FEN, "side_source": "caption-move"}))
        records = [
            _reading().to_record(pdf_path="livro.pdf", page=10),
            {**legal.to_record(pdf_path="livro.pdf", page=11), "review": "pending"},
        ]
        dialog = DiagramQueueDialog(records)
        self.addCleanup(dialog.deleteLater)
        _all_pending(dialog)

        dialog.txt_filter.setText("lado a jogar")

        self.assertEqual(1, dialog.table.rowCount())
        self.assertEqual("10", dialog.table.item(0, 1).text())


def _answer(choice):
    """A pessoa responde a confirmacao do lote; o mock guarda o que ela leu."""
    return mock.patch.object(QMessageBox, "question", return_value=choice)


class QueueSideDecisionTests(unittest.TestCase):
    """O lado chutado e quase toda a fila (R-505): filtra-se por motivo e decide-se em lote,
    so onde ele e o unico motivo."""

    def setUp(self):
        self.side_only = _reading().to_record(pdf_path="livro.pdf", page=10)
        self.doubtful = _reading(min_confidence=0.5).to_record(pdf_path="livro.pdf", page=11)
        in_check = DiagramProvenance.from_record({"fen": WHITE_IN_CHECK, "side_source": "default"})
        self.in_check = _reading(provenance=in_check).to_record(pdf_path="livro.pdf", page=12)

    def open(self, *records) -> DiagramQueueDialog:
        dialog = DiagramQueueDialog(list(records))
        self.addCleanup(dialog.deleteLater)
        _all_pending(dialog)
        return dialog

    @staticmethod
    def pages(dialog: DiagramQueueDialog) -> list[str]:
        return [dialog.table.item(row, 1).text() for row in range(dialog.table.rowCount())]

    def test_the_queue_filters_by_reason(self):
        dialog = self.open(self.side_only, self.doubtful)

        dialog.cmb_reason.setCurrentIndex(dialog.cmb_reason.findText("confiança baixa"))
        self.assertEqual(["11"], self.pages(dialog))
        dialog.cmb_reason.setCurrentIndex(dialog.cmb_reason.findText("lado a jogar incerto"))
        # A fila abre pela menor confianca, entao a de 50% vem antes da de 99%.
        self.assertEqual(["11", "10"], self.pages(dialog))

    def test_accepting_the_assumed_side_leaves_every_other_row_as_it_was(self):
        rejected = {**_reading().to_record(pdf_path="livro.pdf", page=13), "review": "rejected"}
        untouched = copy.deepcopy([self.doubtful, rejected])
        dialog = self.open(self.side_only, self.doubtful, rejected)
        dialog.cmb_state.setCurrentIndex(dialog.cmb_state.findData("all"))
        dialog.table.selectAll()

        with _answer(QMessageBox.StandardButton.Yes) as asked:
            dialog.btn_side_assumed.click()

        self.assertEqual(
            ("accepted", "manual", "w"),
            (self.side_only["review"], self.side_only["side_source"], self.side_only["side_to_move"]),
        )
        self.assertEqual(untouched, [self.doubtful, rejected])
        self.assertIn("Aceitar o lado assumido em 1 diagrama(s)?", asked.call_args.args[2])
        self.assertIn("2 não estão pendentes só pelo lado", asked.call_args.args[2])

    def test_a_selection_with_no_side_only_row_has_nothing_to_decide(self):
        before = copy.deepcopy(self.doubtful)
        dialog = self.open(self.doubtful)
        dialog.table.selectAll()

        with _answer(QMessageBox.StandardButton.Yes) as asked, mock.patch.object(QMessageBox, "information") as told:
            dialog.btn_side_assumed.click()

        asked.assert_not_called()
        self.assertIn("1 não estão pendentes só pelo lado", told.call_args.args[2])
        self.assertEqual(before, self.doubtful)

    def test_declining_the_confirmation_changes_nothing(self):
        before = copy.deepcopy(self.side_only)
        dialog = self.open(self.side_only)
        dialog.table.selectAll()

        with _answer(QMessageBox.StandardButton.No):
            dialog.btn_side_assumed.click()

        self.assertEqual(before, self.side_only)
        self.assertEqual(["10"], self.pages(dialog))

    def test_black_to_move_in_bulk_skips_positions_where_black_cannot_move(self):
        dialog = self.open(self.side_only, self.in_check)
        dialog.table.selectAll()

        with _answer(QMessageBox.StandardButton.Yes) as asked:
            dialog.btn_side_black.click()

        self.assertEqual(
            ("accepted", "8/8/5N2/8/7p/8/8/5K1k b - - 0 1"), (self.side_only["review"], self.side_only["fen"])
        )
        self.assertEqual(
            ("pending", "default", WHITE_IN_CHECK),
            (self.in_check["review"], self.in_check["side_source"], self.in_check["fen"]),
        )
        self.assertIn("1 ficam como estão: as pretas não podem jogar", asked.call_args.args[2])
        self.assertEqual(["12"], self.pages(dialog))

    def test_a_selection_does_not_survive_a_change_of_filter(self):
        """A selecao e por linha: depois de filtrar, as mesmas linhas seriam outros diagramas."""
        dialog = self.open(self.side_only, self.doubtful)
        self.assertFalse(dialog.btn_side_assumed.isEnabled())
        dialog.table.selectAll()
        self.assertTrue(dialog.btn_side_assumed.isEnabled())

        dialog.cmb_reason.setCurrentIndex(dialog.cmb_reason.findText("confiança baixa"))

        self.assertFalse(dialog.btn_side_assumed.isEnabled())

    def test_the_side_decision_survives_saving_and_reopening_the_project(self):
        dialog = self.open(self.side_only)
        dialog.table.selectAll()
        with _answer(QMessageBox.StandardButton.Yes):
            dialog.btn_side_black.click()

        with tempfile.TemporaryDirectory() as folder:
            path = save_project(
                Project(state=ProjectState(diagram_records=dialog.records)), Path(folder) / "livro.plez"
            )
            (record,) = load_project(path).state.diagram_records

        self.assertEqual(("accepted", "manual", "b"), (record["review"], record["side_source"], record["side_to_move"]))
        self.assertEqual([], record_review_reasons(record))
        self.assertEqual(0, self.open(record).table.rowCount())


def _when_modal_opens(action):
    """Roda `action(dialogo)` e fecha o dialogo assim que o proximo modal abrir."""

    def run():
        dialog = QApplication.activeModalWidget()
        if dialog is not None:
            action(dialog)
            dialog.done(0)

    QTimer.singleShot(0, run)


def _diagram_block(text: str) -> str:
    """O cabecalho que a janela escreveu para o diagrama, do `[Event]` ao `[DiagramOCRReview]`."""
    start = text.index('[Event "PDF Diagram OCR"]')
    end = text.find("\n", text.index("[DiagramOCRReview", start))
    return text[start : end if end >= 0 else len(text)]


class ReviewedBlockTests(unittest.TestCase):
    """O bloco que a janela escreveu para o diagrama segue a revisao, em todo caminho dela.

    Antes so o registro mudava: o texto, e o PGN exportado, seguiam com o FEN lido, o
    `DiagramOCRReview "1"` e a marca de revisao necessaria, sem aviso.
    """

    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.book = write_pdf(Path(self._temp.name) / "livro.pdf", [["Diagrama 1"]])
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            self.window = MainWindow()
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.pdf_panel.close_pdf)
        mock.patch.object(self.window.diagram_ocr, "request", return_value=1).start()
        self.addCleanup(mock.patch.stopall)
        self.window.pdf_panel.open_pdf(self.book)
        self.editor = self.window.editor_panel

    def whole_pdf(self) -> str:
        """O PDF inteiro chega com um diagrama pendente so pelo lado, na pagina 10."""
        record = _reading().to_record(pdf_path=str(self.book), page=10)
        self.window.full_pdf_recognition.finished_signal.emit(
            [{"page": 10, "text": "Texto da página.", "diagrams": [record]}]
        )
        return self.editor.document_text()

    def review_in_queue(self, action):
        def all_pending_then(dialog):
            _all_pending(dialog)
            action(dialog)

        _when_modal_opens(all_pending_then)
        trigger(self.window, "Fila de revisão de diagramas...")

    def test_the_queue_opened_from_the_window_names_the_side_source_in_words(self):
        """Pela janela, como a pessoa abre: a linha diz de onde veio a vez, por extenso."""
        self.whole_pdf()
        record = _reading(provenance=_from_question()).to_record(pdf_path=str(self.book), page=10)
        self.window.project.state.diagram_records = [{**record, "review": "pending"}]
        seen: list[str] = []

        self.review_in_queue(lambda dialog: seen.append(_cell(dialog, 0, "Lado")))

        self.assertEqual(["w (da pergunta do livro)"], seen)

    def test_black_decided_in_bulk_reaches_the_text_and_the_exported_pgn(self):
        loaded = self.whole_pdf()

        def black_to_move(dialog):
            dialog.table.selectAll()
            with _answer(QMessageBox.StandardButton.Yes):
                dialog.btn_side_black.click()

        self.review_in_queue(black_to_move)

        block = _diagram_block(self.editor.document_text())
        self.assertIn(f'[FEN "{BLACK_TO_MOVE}"]', block)
        self.assertIn('[DiagramOCRReview "0"]', block)
        self.assertIn("{ Diagrama OCR 1: confiança 99.0% | origem: página 10 }", self.editor.document_text())
        pgn, _report = build_book_pgn(build_games_for_export(self.editor.analyze_whole_book()))
        self.assertIn(f'[FEN "{BLACK_TO_MOVE}"]', pgn)
        self.assertNotIn(f'[FEN "{FEN}"]', pgn)
        self.assertIn("1 diagrama(s) atualizado(s) no texto", self.window.statusBar().currentMessage())

        self.editor.text_edit.undo()
        self.assertEqual(loaded, self.editor.document_text(), "um Ctrl+Z desfaz o lote inteiro no texto")

    def test_accepting_in_the_queue_clears_the_marks(self):
        self.whole_pdf()

        def accept(dialog):
            dialog.table.selectRow(0)
            dialog.btn_accept.click()

        self.review_in_queue(accept)

        text = self.editor.document_text()
        self.assertIn(f'[FEN "{FEN}"]', _diagram_block(text))
        self.assertIn('[DiagramOCRReview "0"]', _diagram_block(text))
        self.assertNotIn("revisão necessária", text)

    def test_accepting_a_diagram_confirmed_by_the_moves_rewrites_its_comment(self):
        """Sem bloco no texto, o comentario da marca e o que segue a revisao -- e e dito.

        `diagram_merge` troca o bloco do diagrama que a partida confirma pela marca `{[#]}` e
        leva o comentario com ela. Nao ha FEN nem `[DiagramOCRReview]` ali, mas o comentario
        dizia "revisão necessária" depois de a pessoa aceitar. No Hansen eram 104 dos 126
        diagramas revisados, e a passada pelo texto nao dizia uma palavra sobre nenhum deles.
        """
        record = _reading().to_record(pdf_path=str(self.book), page=10)
        self.window.project.state.diagram_records.append(record)
        text = f"1. e4 e5 {DIAGRAM_MARK} {diagram_comment(record, problems=False)}\n2. Nf3 *\n"
        self.editor.load_document_text(text, cursor_position=0)

        def accept(dialog):
            dialog.table.selectRow(0)
            dialog.btn_accept.click()

        self.review_in_queue(accept)

        accepted = mark_comment({**record, "review": "accepted"}, problems=False)
        self.assertEqual(f"1. e4 e5 {DIAGRAM_MARK} {accepted}\n2. Nf3 *\n", self.editor.document_text())
        self.assertIn("1 confirmado(s) pelos lances: ali só há o comentário", self.window.statusBar().currentMessage())

    def test_a_diagram_reviewed_by_double_click_rewrites_its_block(self):
        self.editor.load_document_text("1. e4 e5 *", cursor_position=len("1. e4 e5 *"))
        trigger(self.window, "Ler todos os diagramas da página")
        with mock.patch.object(PositionEditorDialog, "exec", return_value=QDialog.DialogCode.Rejected):
            self.window.diagram_ocr.finished_signal.emit((0, [_reading()]))
        # O cursor volta a partida da pessoa: o FEN do duplo clique vai para ela, e o bloco
        # do diagrama so muda pela revisao.
        self.editor.load_document_text(self.editor.document_text(), cursor_position=2)

        with (
            _person_confirms(),
            mock.patch.object(PositionEditorDialog, "reviewed_fen", return_value=BLACK_TO_MOVE),
            mock.patch.object(self.window.chess_panel, "show_fen_position"),
        ):
            self.window.pdf_panel.diagram_clicked_signal.emit(0, 50.0, 50.0)

        text = self.editor.document_text()
        self.assertIn(f'[FEN "{BLACK_TO_MOVE}"]', _diagram_block(text))
        self.assertIn('[DiagramOCRReview "0"]', _diagram_block(text))
        self.assertIn("{ Diagrama OCR 1: confiança 99.0% | problemas: nenhum | origem: página 1 }", text)
        self.assertNotIn("revisão necessária", text)

    def test_a_fen_corrected_in_the_queue_reaches_the_pgn_and_the_moves_are_judged_again(self):
        """O elo inteiro: a correcao na fila, o `[FEN]` do texto, o PGN exportado e os lances.

        E a forma que o conversor de livro produz: o bloco do diagrama e, na mesma partida, os
        lances que partem dele. 52 das 101 partidas que comecam num FEN que o reconhecedor
        reprova tem lances, e e nelas que a correcao precisa chegar ate o julgamento deles.

        O caso e o da Fase 53: um algarismo impresso na casa lido como peca. Com o peao branco
        fantasma em g4, `1. Ng4` nao e lance nenhum; apagado o fantasma, e.
        """
        phantom = DiagramProvenance.from_record(
            {"fen": PHANTOM_PAWN, "side_source": "default", "orientation_margin": 0.9}
        )
        record = _reading(provenance=phantom, min_confidence=0.3).to_record(pdf_path=str(self.book), page=10)
        self.window.project.state.diagram_records.append(record)
        self.editor.load_document_text(f"{diagram_block(record)}\n1. Ng4 *\n", cursor_position=0)
        before = self.game_from_fen(PHANTOM_PAWN)
        self.assertEqual(1, before.issue_counts["error"], "com o fantasma em g4, `Ng4` nao sai desta posicao")

        def correct(dialog):
            dialog.table.selectRow(0)
            with _person_confirms(), mock.patch.object(PositionEditorDialog, "reviewed_fen", return_value=FEN):
                dialog.btn_review.click()

        self.review_in_queue(correct)

        block = _diagram_block(self.editor.document_text())
        self.assertIn(f'[FEN "{FEN}"]', block)
        self.assertIn('[DiagramOCRReview "0"]', block)
        pgn, _report = build_book_pgn(build_games_for_export(self.editor.analyze_whole_book()))
        self.assertIn(f'[FEN "{FEN}"]', pgn)
        self.assertIn("1. Ng4", pgn)
        after = self.game_from_fen(FEN)
        self.assertEqual((0, 1), (after.issue_counts["error"], after.move_count))

    def game_from_fen(self, fen: str):
        """A partida do livro que parte de `fen`, analisada agora."""
        return next(item for item in self.editor.analyze_whole_book() if item.start_fen == fen)

    def test_a_block_changed_by_hand_is_left_alone_and_the_person_is_told(self):
        hand_fen = "8/8/5N2/8/8/7p/8/5K1k w - - 0 1"
        self.editor.load_document_text(self.whole_pdf().replace(FEN, hand_fen))

        def accept(dialog):
            dialog.table.selectRow(0)
            dialog.btn_accept.click()

        with mock.patch.object(QMessageBox, "information") as told:
            self.review_in_queue(accept)

        block = _diagram_block(self.editor.document_text())
        self.assertIn(f'[FEN "{hand_fen}"]', block)
        self.assertIn('[DiagramOCRReview "1"]', block)
        self.assertIn("1 bloco(s) de diagrama", told.call_args.args[2])
        self.assertIn("pág. 10/d.1", told.call_args.args[2])

    def test_using_the_fen_in_the_game_still_sets_the_game_under_the_cursor(self):
        """'Usar FEN na partida' e para outra partida: o bloco do diagrama ja segue sozinho."""
        record = _reading().to_record(pdf_path=str(self.book), page=10)
        self.window.full_pdf_recognition.finished_signal.emit([{"page": 10, "text": "", "diagrams": [record]}])
        text = self.editor.document_text() + "\n*\n\n"
        self.editor.load_document_text(text + '[Event "Exercício 1"]\n\n*\n', cursor_position=len(text) + 2)

        def review_then_use(dialog):
            dialog.cmb_state.setCurrentIndex(dialog.cmb_state.findData("all"))
            dialog.table.selectRow(0)
            with (
                _person_confirms(),
                mock.patch.object(PositionEditorDialog, "reviewed_fen", return_value=BLACK_TO_MOVE),
            ):
                dialog.btn_review.click()
            dialog.table.selectRow(0)
            dialog.btn_apply.click()

        with mock.patch.object(QMessageBox, "information") as told:
            self.review_in_queue(review_then_use)

        result = self.editor.document_text()
        self.assertEqual(2, result.count(f'[FEN "{BLACK_TO_MOVE}"]'))
        self.assertIn(f'[FEN "{BLACK_TO_MOVE}"]', _diagram_block(result))
        self.assertIn('[DiagramOCRReview "0"]', _diagram_block(result))
        told.assert_not_called()


if __name__ == "__main__":
    unittest.main()
