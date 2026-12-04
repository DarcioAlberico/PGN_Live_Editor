"""O duplo clique num diagrama do PDF nao escreve o FEN na partida sob o cursor.

Defeito achado no fim da Fase 20: `open_record` gravava a posicao lida no cabecalho da
partida que estava sob o cursor do editor. Com duas partidas no texto, a posicao do
diagrama da partida 2 entrava na partida 1 -- e sem a ancora (`Site` + `DiagramOCR`) que a
revisao usa depois, nada ligava aquele FEN ao diagrama que o gerou.

O FEN de um diagrama entra no texto so como o bloco dele. Quando o bloco ja esta la, o
clique nao muda o texto: a revisao o mantem em dia (`sync_reviewed_blocks`).
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401
from pdf_fixture import write_pdf
from PyQt6.QtWidgets import QApplication, QMessageBox
from window_driver import status_messages, trigger

from pgn_live_editor.chess_diagram_ocr.provenance import DiagramProvenance
from pgn_live_editor.core.diagram_text import has_block
from pgn_live_editor.services.diagram_ocr import DiagramRecognition
from pgn_live_editor.ui.main_window import MainWindow

_app = QApplication.instance() or QApplication([])

FEN = "8/8/5N2/8/7p/8/8/5K1k w - - 0 1"
GAME = "1. e4 e5 *\n\n"


def _clean_reading(**fields) -> DiagramRecognition:
    """Uma leitura que a politica da R-505 aceita: o clique nao abre dialogo de revisao."""
    values = {
        "index": 1,
        "provenance": DiagramProvenance.from_record({"fen": FEN, "side_source": "text", "orientation_margin": 0.9}),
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


class DoubleClickDestinationTests(unittest.TestCase):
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

    def double_click(self) -> None:
        """O duplo clique no diagrama, sem levar a posicao ao tabuleiro de verdade."""
        with mock.patch.object(self.window.chess_panel, "show_fen_position"):
            self.window.pdf_panel.diagram_clicked_signal.emit(0, 50.0, 50.0)

    def arrive(self) -> None:
        with mock.patch.object(self.window.chess_panel, "show_fen_position"):
            self.window.diagram_ocr.finished_signal.emit((0, [_clean_reading()]))

    def games(self) -> list[str]:
        """O texto partido nas partidas que o editor ve."""
        text = self.editor.document_text()
        return [text[segment.raw_offset : segment.end_offset] for segment in self.editor.segments()]

    def test_the_fen_goes_to_the_diagrams_own_game_not_the_one_under_the_cursor(self):
        self.editor.load_document_text(GAME, cursor_position=len(GAME))
        trigger(self.window, "Ler todos os diagramas da página")
        self.arrive()
        # A pessoa volta o cursor para a partida dela, acima do bloco do diagrama.
        self.editor.load_document_text(self.editor.document_text(), cursor_position=2)

        self.double_click()

        text = self.editor.document_text()
        self.assertEqual(1, text.count('[FEN "'), f"o FEN tem de ficar num bloco so:\n{text}")
        first = text[: text.index('[Event "PDF Diagram OCR"]')]
        self.assertNotIn("FEN", first, "o FEN do diagrama entrou na partida sob o cursor")
        self.assertIn(f'[FEN "{FEN}"]', text[text.index('[Event "PDF Diagram OCR"]') :])

    def test_a_click_on_a_page_never_read_writes_the_diagram_block_with_its_anchor(self):
        """Sem bloco no texto, o FEN entra como o bloco do diagrama -- com a ancora da revisao."""
        self.editor.load_document_text(GAME, cursor_position=len(GAME))
        messages = status_messages(self.window)

        self.double_click()
        self.arrive()

        text = self.editor.document_text()
        self.assertEqual(1, text.count('[FEN "'), f"um bloco, um FEN:\n{text}")
        self.assertIn('[Site "livro.pdf - página 1"]', text)
        self.assertIn('[DiagramOCR "1"]', text)
        self.assertTrue(text.startswith(GAME), f"a partida da pessoa fica como estava:\n{text[:40]!r}")
        # A pessoa pediu um diagrama e ganhou uma partida no texto: a barra diz.
        self.assertIn("Diagrama 1 escrito no texto como partida própria.", messages)

    def test_a_block_written_between_two_games_does_not_glue_onto_the_next_line(self):
        """Emendado nos lances seguintes, o cabecalho deixa de ser o bloco deste diagrama."""
        text = GAME + "1. d4 d5 *\n"
        self.editor.load_document_text(text, cursor_position=len(GAME))

        self.double_click()
        self.arrive()

        after = self.editor.document_text()
        self.assertIn('[DiagramOCRReview "0"]\n', after)
        self.assertIn("1. d4 d5 *", after)
        self.assertEqual(1, after.count('[FEN "'), f"um bloco, um FEN:\n{after}")

    def test_a_fen_changed_by_hand_in_the_block_is_neither_overwritten_nor_duplicated(self):
        """O bloco mudado a mao fica como esta, como na fila: o clique nao e uma revisao."""
        hand_fen = "8/8/5N2/8/8/7p/8/5K1k w - - 0 1"
        self.editor.load_document_text(GAME, cursor_position=len(GAME))
        trigger(self.window, "Ler todos os diagramas da página")
        self.arrive()
        self.editor.load_document_text(self.editor.document_text().replace(FEN, hand_fen), cursor_position=2)

        self.double_click()

        text = self.editor.document_text()
        self.assertEqual(1, text.count('[FEN "'), f"nenhum bloco a mais:\n{text}")
        self.assertIn(f'[FEN "{hand_fen}"]', text)
        self.assertNotIn(FEN, text)

    def test_clicking_the_same_diagram_twice_does_not_write_a_second_block(self):
        self.editor.load_document_text(GAME, cursor_position=len(GAME))
        self.double_click()
        self.arrive()
        after_first = self.editor.document_text()

        self.double_click()

        self.assertEqual(after_first, self.editor.document_text())


class HasBlockTests(unittest.TestCase):
    """`has_block` acha o bloco pela ancora -- e cala quando o texto nao a tem.

    O livro real de finais tem blocos de diagrama com o `[Site]` apagado e outros com ele
    reescrito a mao: nenhum deles diz de que diagrama e, e nenhum pode levar um FEN.
    """

    record = {"pdf_path": r"C:\livros\livro.pdf", "page": 7, "diagram": 2, "fen": FEN}

    def block(self, *lines: str) -> str:
        return "\n".join(('[Event "PDF Diagram OCR"]', *lines, f'[FEN "{FEN}"]', '[DiagramOCRReview "0"]')) + "\n"

    def test_the_block_of_this_diagram_is_found_by_its_site_and_index(self):
        text = self.block('[Site "livro.pdf - página 7"]', '[DiagramOCR "2"]')

        self.assertTrue(has_block(text, self.record))

    def test_another_page_is_not_this_diagram(self):
        text = self.block('[Site "livro.pdf - página 8"]', '[DiagramOCR "2"]')

        self.assertFalse(has_block(text, self.record))

    def test_a_block_whose_site_was_deleted_by_hand_holds_no_diagram(self):
        text = self.block('[DiagramOCR "2"]')

        self.assertFalse(has_block(text, self.record))

    def test_a_block_with_two_sites_says_nothing_about_which_diagram_it_is(self):
        text = self.block('[Site "livro.pdf - página 7"]', '[Site "Nurnberg"]', '[DiagramOCR "2"]')

        self.assertFalse(has_block(text, self.record))


if __name__ == "__main__":
    unittest.main()
