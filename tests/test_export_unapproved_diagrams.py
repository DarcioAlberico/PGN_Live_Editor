"""O aviso da exportacao conta tambem o diagrama que a revisao rejeitou (R-901).

O aviso falava so de diagrama **pendente**. Um diagrama **rejeitado** sai da fila
com o FEN lido intacto no bloco (`[DiagramOCRReview "rejected"]`), e esse FEN vai
ao PGN exportado: a pessoa disse que a posicao esta errada e a exportacao seguia
calada. Agora os dois aparecem no aviso, cada um com a sua contagem -- pendente e
"ninguem olhou", rejeitado e "a pessoa olhou e reprovou".

Desde a Fase 27 o aviso diz tambem o que acontece com cada um no arquivo: o FEN do pendente
vai ao PGN, a partida do rejeitado fica fora dele (`test_export_rejected_diagram.py`).
"""

from __future__ import annotations

import unittest
from unittest import mock

import _isolation  # noqa: F401
from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox
from window_driver import trigger

from pgn_live_editor.ui.main_window import MainWindow

_app = QApplication.instance() or QApplication([])

#: Lida com confianca alta e as duas vezes legais: pendente so pelo lado a jogar.
FEN = "8/8/5N2/8/7p/8/8/5K1k w - - 0 1"


def _record(page: int, review: str) -> dict:
    """Uma leitura de diagrama guardada no projeto, no estado de revisao pedido."""
    return {
        "pdf_path": "livro.pdf",
        "page": page,
        "diagram": 0,
        "fen": FEN,
        "placement": FEN.split()[0],
        "side_to_move": "w",
        "side_source": "default",
        "orientation_margin": 0.9,
        "min_confidence": 0.99,
        "is_legal": True,
        "problems": [],
        "review": review,
    }


class UnapprovedDiagramWarningTests(unittest.TestCase):
    def setUp(self):
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            self.window = MainWindow()
        self.addCleanup(self.window.deleteLater)
        self.window.editor_panel.load_document_text("1. e4 e5")

    def export_book(self, records: list[dict]) -> tuple[mock.Mock, mock.Mock]:
        """Exporta o livro com estas leituras no projeto, cancelando o aviso que abrir."""
        self.window.project.state.diagram_records = records
        with (
            mock.patch.object(QMessageBox, "warning", return_value=QMessageBox.StandardButton.Cancel) as warned,
            mock.patch.object(QFileDialog, "getSaveFileName", return_value=("", "")) as save_dialog,
        ):
            trigger(self.window, "Exportar o livro num arquivo...")
        return warned, save_dialog

    def test_a_rejected_diagram_is_warned_about_like_a_pending_one(self):
        warned, save_dialog = self.export_book([_record(13, "rejected")])

        warned.assert_called_once()
        text = warned.call_args.args[2]
        self.assertIn("1 posição(ões) de diagrama rejeitada(s)", text)
        self.assertIn("pág. 13/d.0", text)
        # Cancelar o aviso impede a gravacao, como ja impedia com os pendentes.
        save_dialog.assert_not_called()

    def test_pending_rejected_and_ignored_are_counted_apart(self):
        warned, _save_dialog = self.export_book(
            [_record(10, "pending"), _record(11, "pending"), _record(13, "rejected"), _record(21, "ignored")]
        )

        text = warned.call_args.args[2]
        self.assertIn("Há 2 posição(ões) de diagrama ainda pendente(s)", text)
        self.assertIn("Há 1 posição(ões) de diagrama rejeitada(s)", text)
        self.assertIn("Há 1 posição(ões) de diagrama ignorada(s)", text)
        self.assertIn("pág. 10/d.0, pág. 11/d.0", text)
        self.assertIn("pág. 13/d.0", text)
        self.assertIn("pág. 21/d.0", text)

    def test_an_ignored_diagram_alone_is_warned_about(self):
        """Ignorar tira o diagrama da fila; a exportacao seguia calada sobre ele."""
        warned, save_dialog = self.export_book([_record(21, "ignored")])

        warned.assert_called_once()
        self.assertIn("1 posição(ões) de diagrama ignorada(s)", warned.call_args.args[2])
        # Cancelar o aviso impede a gravacao, como com o pendente e o rejeitado.
        save_dialog.assert_not_called()

    def test_what_happens_to_the_ignored_diagram_in_the_file_is_in_the_warning(self):
        """Ignorar e decisao sobre a fila, nao sobre a posicao: o FEN lido continua indo."""
        warned, _save_dialog = self.export_book([_record(21, "ignored")])

        self.assertIn("o FEN lido vai ao PGN como está", warned.call_args.args[2])

    def test_what_happens_to_the_rejected_diagram_in_the_file_is_in_the_warning(self):
        """A partida do rejeitado fica fora do arquivo: e isso que a pessoa precisa saber para decidir."""
        warned, _save_dialog = self.export_book([_record(13, "rejected")])

        self.assertIn("a partida de cada uma fica fora do PGN exportado", warned.call_args.args[2])

    def test_an_accepted_diagram_warns_about_nothing(self):
        warned, save_dialog = self.export_book([_record(10, "accepted")])

        warned.assert_not_called()
        save_dialog.assert_called_once()


if __name__ == "__main__":
    unittest.main()
