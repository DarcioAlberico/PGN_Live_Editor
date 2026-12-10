"""O lado a jogar a parte de "nao sei ler isto" (Fase 61).

Nos quatro livros de teste, 956 das 1 379 leituras pendentes esperavam so porque o livro nao
diz de quem e a vez. A fila, o resumo do PDF inteiro e o comentario do diagrama no texto as
contavam junto das que pedem que se confira a leitura, e as escondiam. Decisao do dono de
2026-12-10, "Fila e textos": a fila abre nas pendencias de leitura e tem um filtro so do lado,
com as duas contagens; o resumo diz as duas; o comentario diz "lado a jogar incerto". A tag
`[DiagramOCRReview]` continua "1": a pergunta binaria dela nao muda.
"""

from __future__ import annotations

import unittest

import _isolation  # noqa: F401
from PyQt6.QtWidgets import QApplication
from test_diagram_review_flows import FEN, _reading

from pgn_live_editor.core.diagram_review import apply_manual_fen, side_decision_fen
from pgn_live_editor.core.diagram_text import diagram_block, diagram_comment, sync_reviewed_blocks
from pgn_live_editor.core.text_ops import apply_edits
from pgn_live_editor.ui.controllers.full_pdf import full_pdf_document
from pgn_live_editor.ui.diagram_queue_dialog import STATE_READING, STATE_SIDE_ONLY, DiagramQueueDialog

_app = QApplication.instance() or QApplication([])


def _side_only(page: int = 10) -> dict:
    """Lido com confianca alta, as duas vezes legais: so o lado espera."""
    return _reading().to_record(pdf_path="livro.pdf", page=page)


def _doubtful(page: int = 11) -> dict:
    """A leitura que pede olho: confianca baixa, alem do lado."""
    return _reading(min_confidence=0.5).to_record(pdf_path="livro.pdf", page=page)


class QueueTests(unittest.TestCase):
    def open(self, *records: dict) -> DiagramQueueDialog:
        dialog = DiagramQueueDialog(list(records))
        self.addCleanup(dialog.deleteLater)
        return dialog

    @staticmethod
    def pages(dialog: DiagramQueueDialog) -> list[str]:
        return [dialog.table.item(row, 1).text() for row in range(dialog.table.rowCount())]

    def test_the_queue_opens_on_what_needs_the_reading_checked(self):
        dialog = self.open(_side_only(), _doubtful())

        self.assertEqual(STATE_READING, dialog.cmb_state.currentData())
        self.assertEqual(["11"], self.pages(dialog))

    def test_the_side_only_filter_shows_the_rest(self):
        dialog = self.open(_side_only(), _doubtful())

        dialog.cmb_state.setCurrentIndex(dialog.cmb_state.findData(STATE_SIDE_ONLY))

        self.assertEqual(["10"], self.pages(dialog))

    def test_the_count_says_both_whatever_the_filter(self):
        dialog = self.open(_side_only(10), _side_only(12), _doubtful())

        self.assertEqual("1 na lista; 1 pendente(s) de leitura, 2 só pelo lado a jogar", dialog.lbl_count.text())
        dialog.cmb_state.setCurrentIndex(dialog.cmb_state.findData(STATE_SIDE_ONLY))
        self.assertEqual("2 na lista; 1 pendente(s) de leitura, 2 só pelo lado a jogar", dialog.lbl_count.text())

    def test_a_decided_diagram_is_in_neither_count(self):
        dialog = self.open({**_side_only(), "review": "accepted"}, {**_doubtful(), "review": "rejected"})

        self.assertEqual("0 na lista; 0 pendente(s) de leitura, 0 só pelo lado a jogar", dialog.lbl_count.text())


class CommentTests(unittest.TestCase):
    def test_the_side_only_diagram_says_so_and_still_asks_for_review_in_the_tag(self):
        record = _side_only()

        self.assertIn(" lado a jogar incerto |", diagram_comment(record, problems=False))
        self.assertNotIn("revisão necessária", diagram_comment(record, problems=True))
        self.assertIn('[DiagramOCRReview "1"]', diagram_block(record))

    def test_the_doubtful_reading_still_asks_for_review(self):
        self.assertIn(" revisão necessária |", diagram_comment(_doubtful(), problems=False))

    def test_a_project_written_before_still_follows_the_side_decided_in_the_queue(self):
        """O comentario gravado antes da Fase 61 diz "revisão necessária" do pendente so pelo lado.

        Sem a grafia antiga, a revisao deixava o bloco inteiro como estava -- o FEN junto -- e o
        lado decidido na fila nao chegava ao texto.
        """
        before = _side_only()
        old_text = diagram_block(before).replace(" lado a jogar incerto |", " revisão necessária |")
        after = dict(before)
        fen = side_decision_fen(after, "b")
        assert fen is not None
        apply_manual_fen(after, fen)

        sync = sync_reviewed_blocks(old_text, [(before, after)])
        text = apply_edits(old_text, sync.edits)

        self.assertEqual([], sync.left_alone)
        self.assertIn(f'[FEN "{FEN.replace(" w ", " b ")}"]', text)
        self.assertNotIn("revisão necessária", text)
        self.assertNotIn("lado a jogar incerto", text)


class FullPdfSummaryTests(unittest.TestCase):
    def test_the_summary_counts_the_side_apart(self):
        page = {"page": 10, "text": "Texto da página.", "diagrams": [_side_only(10), _doubtful(10)]}

        _text, _records, summary = full_pdf_document([page])

        self.assertIn("1 pendente(s) de revisão, 1 só pelo lado a jogar", summary)

    def test_only_the_side_says_only_the_side(self):
        page = {"page": 10, "text": "Texto da página.", "diagrams": [_side_only(10)]}

        _text, _records, summary = full_pdf_document([page])

        self.assertIn(", 1 só pelo lado a jogar", summary)
        self.assertNotIn("pendente(s) de revisão", summary)
