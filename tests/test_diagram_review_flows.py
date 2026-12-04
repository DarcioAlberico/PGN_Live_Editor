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
from PyQt6.QtWidgets import QApplication, QDialog, QMessageBox

from pgn_live_editor.chess_diagram_ocr.provenance import DiagramProvenance
from pgn_live_editor.core.diagram_review import record_review_reasons
from pgn_live_editor.services.diagram_ocr import DiagramRecognition
from pgn_live_editor.services.project_service import Project, ProjectState, load_project, save_project
from pgn_live_editor.ui.diagram_queue_dialog import DiagramQueueDialog
from pgn_live_editor.ui.diagram_review_dialog import DiagramReviewDialog
from pgn_live_editor.ui.main_window import MainWindow

_app = QApplication.instance() or QApplication([])

# O caso real da O-02: lido com confianca alta, as duas vezes legais, o lado e chute.
FEN = "8/8/5N2/8/7p/8/8/5K1k w - - 0 1"
# Legal com as brancas jogando; com as pretas, o rei branco ficaria em xeque sem ser a vez dele.
WHITE_IN_CHECK = "4k3/8/8/8/8/8/8/4K2r w - - 0 1"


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
    return mock.patch.object(DiagramReviewDialog, "exec", return_value=QDialog.DialogCode.Accepted)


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
        self.window._read_diagrams_from_pdf()
        with mock.patch.object(DiagramReviewDialog, "exec", return_value=QDialog.DialogCode.Rejected):
            self.window._on_diagrams_read((0, [_reading()]))

        self.assertEqual(("pending", "default"), (self.stored()["review"], self.stored()["side_source"]))

    def test_a_doubtful_reading_the_person_confirmed_in_the_batch_is_accepted(self):
        self.window._read_diagrams_from_pdf()
        with _person_confirms():
            self.window._on_diagrams_read((0, [_reading(min_confidence=0.5)]))

        self.assertEqual(("accepted", "manual"), (self.stored()["review"], self.stored()["side_source"]))
        self.assertNotIn("revisão necessária", self.window.editor_panel.document_text())

    def test_reviewing_a_clicked_reading_is_kept_in_the_project(self):
        self.window._on_diagram_clicked(0, 50.0, 50.0)
        with _person_confirms(), mock.patch.object(self.window.chess_panel, "show_fen_position"):
            self.window._on_diagrams_read((0, [_reading(min_confidence=0.5)]))

        self.assertEqual(("accepted", "manual"), (self.stored()["review"], self.stored()["side_source"]))

    def test_the_export_warning_says_how_many_wait_only_for_the_side(self):
        self.window.project.state.diagram_records = [
            _reading().to_record(pdf_path="livro.pdf", page=10),
            _reading().to_record(pdf_path="livro.pdf", page=11),
            _reading(min_confidence=0.5).to_record(pdf_path="livro.pdf", page=12),
        ]
        with mock.patch.object(QMessageBox, "warning", return_value=QMessageBox.StandardButton.Cancel) as warned:
            self.assertFalse(self.window._confirm_diagram_export())

        text = warned.call_args.args[2]
        self.assertIn("Há 3 posição(ões)", text)
        self.assertIn("Destas, 2 só pelo lado a jogar", text)


class ReviewDialogTests(unittest.TestCase):
    def test_inferred_castling_enters_the_fen_only_when_the_person_confirms_it(self):
        """O-04 + R-505: o roque que so a posicao sugere e motivo de revisao e se resolve nela."""
        record = {
            "pdf_path": "livro.pdf",
            "page": 126,
            "diagram": 0,
            "fen": "4k2r/8/8/8/8/8/8/2RR2K1 b - - 0 20",
            "side_source": "caption-move",
            "castling": "k",
            "castling_source": "inferred",
            "orientation_margin": 0.9,
            "min_confidence": 0.999,
        }
        dialog = DiagramReviewDialog.for_record(record)
        self.addCleanup(dialog.deleteLater)

        self.assertEqual("Conferir: roque inferido", dialog.lbl_reasons.text())
        self.assertEqual("4k2r/8/8/8/8/8/8/2RR2K1 b - - 0 20", dialog.reviewed_fen())
        dialog.chk_castling.setChecked(True)
        self.assertEqual("4k2r/8/8/8/8/8/8/2RR2K1 b k - 0 20", dialog.reviewed_fen())


class QueueReasonsTests(unittest.TestCase):
    def test_the_queue_says_why_each_diagram_waits(self):
        record = _reading().to_record(pdf_path="livro.pdf", page=10)
        dialog = DiagramQueueDialog([record])
        self.addCleanup(dialog.deleteLater)

        headers = [dialog.table.horizontalHeaderItem(column).text() for column in range(dialog.table.columnCount())]
        self.assertEqual("lado a jogar incerto", dialog.table.item(0, headers.index("Motivos")).text())

    def test_the_queue_can_be_searched_by_reason(self):
        legal = _reading(provenance=DiagramProvenance.from_record({"fen": FEN, "side_source": "caption-move"}))
        records = [
            _reading().to_record(pdf_path="livro.pdf", page=10),
            {**legal.to_record(pdf_path="livro.pdf", page=11), "review": "pending"},
        ]
        dialog = DiagramQueueDialog(records)
        self.addCleanup(dialog.deleteLater)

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
        return dialog

    @staticmethod
    def pages(dialog: DiagramQueueDialog) -> list[str]:
        return [dialog.table.item(row, 1).text() for row in range(dialog.table.rowCount())]

    def test_the_queue_filters_by_reason(self):
        dialog = self.open(self.side_only, self.doubtful)

        dialog.cmb_reason.setCurrentIndex(dialog.cmb_reason.findText("confiança baixa"))
        self.assertEqual(["11"], self.pages(dialog))
        dialog.cmb_reason.setCurrentIndex(dialog.cmb_reason.findText("lado a jogar incerto"))
        self.assertEqual(["10", "11"], self.pages(dialog))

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


if __name__ == "__main__":
    unittest.main()
