"""O diagrama rejeitado que os lances da propria partida confirmam vai ao PGN, e a exportacao avisa.

A quarentena da exportacao tira do arquivo a partida do diagrama que a revisao rejeitou, e ela
acha esse diagrama pelo cabecalho da partida (`diagram_text.rejected_diagram`). O diagrama que
a partida alcanca nao tem mais cabecalho: o bloco saiu do texto e a posicao virou marca `{[#]}`
dentro de uma partida que vai ao arquivo inteira (`core/diagram_merge`). Rejeitado, ele escapava
calado -- e o aviso ainda dizia que a partida dele ficava fora do PGN.

Nao e defeito da juncao: a decisao da pessoa foi sobre a leitura do tabuleiro, e os lances da
partida provam a colocacao de pecas melhor do que ela. O que faltava era dizer isso a quem
exporta.
"""

from __future__ import annotations

import os
import unittest
from unittest import mock

import _isolation  # noqa: F401

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox  # noqa: E402
from window_driver import convert_book, trigger  # noqa: E402

from pgn_live_editor.core.diagram_text import diagram_block  # noqa: E402
from pgn_live_editor.services.export_service import build_book_pgn  # noqa: E402
from pgn_live_editor.services.parse_worker import build_games_for_export  # noqa: E402
from pgn_live_editor.ui.main_window import MainWindow  # noqa: E402

_app = QApplication.instance() or QApplication([])

#: A posicao depois de `1.e4 e5 2.Nf3 Nc6 3.Bb5`, que a partida da pagina alcanca.
REACHED = "r1bqkbnr/pppp1ppp/2n5/1B2p3/4P3/5N2/PPPP1PPP/RNBQK2R"

#: Uma posicao que a partida da pagina nao alcanca: o bloco deste diagrama fica no texto.
APART = "r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R"


def rejected(placement: str, diagram: int) -> dict:
    """Um diagrama que a pessoa olhou e reprovou na fila de revisao."""
    return {
        "pdf_path": "C:/livros/exemplo.pdf",
        "page": 7,
        "diagram": diagram,
        "fen": f"{placement} w - - 0 1",
        "placement": placement,
        "side_to_move": "w",
        "side_source": "caption-move",
        "min_confidence": 0.97,
        "orientation_margin": 0.8,
        "castling_source": "text",
        "is_legal": True,
        "review": "rejected",
        "problems": [],
    }


def page_text(*records: dict) -> str:
    """A pagina como o reconhecimento integral a escreve: os lances e o bloco de cada diagrama."""
    blocks = "".join(diagram_block(record) for record in records)
    return f"{{ PDF página 7 }}\n1.e4 e5 2.Nf3 Nc6 3.Bb5\n{blocks}3...a6 4.Ba4 Nf6 1-0\n"


class ExportWarningTests(unittest.TestCase):
    def setUp(self):
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            self.window = MainWindow()
        self.addCleanup(self.window.deleteLater)

    def open_page(self, *records: dict) -> None:
        self.window.project.state.diagram_records = [dict(record) for record in records]
        self.window.editor_panel.load_document_text(page_text(*records))
        convert_book(self.window)

    def export_warning(self) -> str:
        """O texto do aviso de diagramas nao aprovados, com a exportacao do livro cancelada."""
        with (
            mock.patch.object(QMessageBox, "warning", return_value=QMessageBox.StandardButton.Cancel) as warned,
            mock.patch.object(QFileDialog, "getSaveFileName", return_value=("", "")),
        ):
            trigger(self.window, "Exportar o livro num arquivo...")
        return warned.call_args.args[2]

    def test_the_warning_says_the_game_confirmed_the_rejected_diagram(self):
        self.open_page(rejected(REACHED, 0))

        warning = self.export_warning()

        self.assertIn("1 posição(ões) rejeitada(s) na revisão que os lances da partida confirmaram", warning)
        self.assertIn("essas partidas vão ao PGN", warning)
        self.assertIn("pág. 7/d.0", warning)

    def test_it_no_longer_claims_that_game_stays_out_of_the_file(self):
        """O aviso de quarentena fala do bloco; este diagrama nao tem mais bloco nenhum."""
        self.open_page(rejected(REACHED, 0))

        self.assertNotIn("fica fora do PGN exportado", self.export_warning())

    def test_the_game_of_the_confirmed_diagram_is_in_the_exported_pgn(self):
        """O que o aviso diz e o que o arquivo faz: nada a quarentenar, e os lances no PGN."""
        self.open_page(rejected(REACHED, 0))

        pgn_text, report = build_book_pgn(build_games_for_export(self.window.editor_panel.analyze_whole_book()))

        self.assertEqual([], report.quarantined)
        self.assertIn("Bb5", pgn_text)

    def test_a_rejected_diagram_that_kept_its_block_still_stays_out(self):
        self.open_page(rejected(APART, 0))

        warning = self.export_warning()

        self.assertIn("1 posição(ões) de diagrama rejeitada(s) na revisão", warning)
        self.assertIn("fica fora do PGN exportado", warning)
        self.assertNotIn("os lances da partida confirmaram", warning)

    def test_the_two_kinds_are_counted_apart(self):
        self.open_page(rejected(REACHED, 0), rejected(APART, 1))

        warning = self.export_warning()

        self.assertIn("Há 1 posição(ões) de diagrama rejeitada(s) na revisão", warning)
        self.assertIn("Há 1 posição(ões) rejeitada(s) na revisão que os lances", warning)


if __name__ == "__main__":
    unittest.main()
