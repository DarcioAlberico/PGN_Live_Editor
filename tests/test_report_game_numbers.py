"""C3: o numero que um laudo cita tem de ser o numero que o painel mostra.

O painel de partidas numera por `GameSegment.index`: a partida 7 do livro e a
setima do documento, prosa e diagrama incluidos. Os dois laudos numeravam a
lista **filtrada** que cada um recebia:

* o laudo do livro contava a lista que sai da quarentena, e a quarentena tira
  do meio a partida do diagrama rejeitado: "partida 1" era a que o painel
  mostra como 2;
* o laudo de qualidade contava a lista de `book_games`, que deixa de fora o
  segmento sem lance, sem resultado e sem cabecalho -- um capitulo de prosa no
  meio do livro empurrava o numero de todas as partidas depois dele.

Em livro de 40 partidas, conferir o alerta da "partida 7" na partida 8 e o tipo
de erro que custa a tarde toda. Os dois laudos agora citam o numero do painel,
que viaja dentro de cada partida (`ExportGame.number`).
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401
from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox
from window_driver import trigger

from pgn_live_editor.services.export_service import build_book_pgn, quarantine_rejected
from pgn_live_editor.services.parse_worker import ParseConfig, ParsePipeline, build_games_for_export
from pgn_live_editor.ui.main_window import MainWindow

_app = QApplication.instance() or QApplication([])

#: Linha separadora sem titulo: ela parte o documento sem nomear a partida, que
#: e o que deixa um capitulo de prosa sem cabecalho nenhum.
SEPARATOR = "=====\n"

ITALIAN = "1. e4 e5 2. Nf3 Nc6 3. Bc4 1-0\n"
#: `Qz9` nao e lance: e o que faz o round-trip da partida reprovar.
BROKEN = '[White "Smyslov"]\n[Black "Rudakovsky"]\n\n1. e4 e5 2. Qz9 Nf6 1-0\n'
PROSE = "só prosa de capítulo aqui, nenhum lance.\n"
#: Partida limpa, com os jogadores no cabecalho -- e deles que sai o nome do arquivo.
SMYSLOV = '[White "Smyslov"]\n[Black "Rudakovsky"]\n[Result "1-0"]\n\n1. e4 e5 2. Nf3 Nc6 1-0\n'

REJECTED_DIAGRAM = (
    '[Event "PDF Diagram OCR"]\n'
    '[Site "livro.pdf - página 10"]\n'
    '[SetUp "1"]\n'
    '[FEN "8/8/5N2/8/7p/8/8/5K1k w - - 0 1"]\n'
    '[DiagramOCR "0"]\n'
    '[DiagramOCRReview "rejected"]\n'
    "\n"
)


def analyses(text: str):
    return ParsePipeline(ParseConfig.build(locale="en")).analyze_all(text)


def games(text: str) -> list:
    """As partidas como a exportacao do livro as recebe, na ordem do documento."""
    return build_games_for_export(analyses(text))


class BookReportNumbersTests(unittest.TestCase):
    """O laudo do livro, contra o numero de painel que cada partida recebida traz."""

    def test_the_quarantined_game_does_not_shift_the_games_after_it(self):
        document = REJECTED_DIAGRAM + SEPARATOR + BROKEN
        panel = {analysis.segment.index: analysis.segment.title for analysis in analyses(document)}

        _pgn, report = build_book_pgn(games(document))

        # O painel mostra o diagrama como 1 e a partida torta como 2.
        self.assertEqual(2, len(panel))
        self.assertIn("Smyslov", panel[1])
        # Antes: `[(0, ...)]`, e o laudo dizia "partida 1".
        self.assertEqual([1], [index for index, _game_report in report.failed_games])
        self.assertIn("- partida 2:", report.summary())

    def test_a_header_problem_is_reported_under_the_same_number(self):
        bad_result = '[White "A"]\n[Black "B"]\n[Result "1:0"]\n\n1. e4 1-0\n'
        document = REJECTED_DIAGRAM + SEPARATOR + bad_result

        _pgn, report = build_book_pgn(games(document))

        self.assertEqual([1], [index for index, _problems in report.header_problems])
        self.assertIn("- partida 2:", report.summary())

    def test_the_index_follows_the_game_out_of_the_quarantine(self):
        document = ITALIAN + SEPARATOR + REJECTED_DIAGRAM + SEPARATOR + BROKEN

        kept, left_out = quarantine_rejected(games(document))

        self.assertEqual(1, len(left_out))
        self.assertEqual([0, 2], [game.number for game in kept])

    def test_without_the_quarantine_each_game_keeps_its_own_number(self):
        document = ITALIAN + SEPARATOR + BROKEN

        _pgn, report = build_book_pgn(games(document), policy="confirm_pending")

        self.assertEqual([1], [index for index, _game_report in report.failed_games])
        self.assertIn("- partida 2:", report.summary())


class WindowExportNumbersTests(unittest.TestCase):
    """As saidas do livro dirigidas pela janela, com uma partida fora da conta.

    Duas coisas tiram partida do meio da lista antes de a exportacao numerar: a quarentena
    do diagrama rejeitado e o filtro de `build_games_for_export`, que deixa de fora o segmento sem
    lance, sem resultado e sem cabecalho. O nome do arquivo e o laudo citam o numero do
    painel, nao a posicao na lista que sobrou.
    """

    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.directory = Path(self._temp.name)
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            self.window = MainWindow()
        self.addCleanup(self.window.deleteLater)

    def test_each_file_is_named_after_the_number_the_panel_shows(self):
        """Antes: `01_Smyslov-Rudakovsky.pgn` para a partida que o painel mostra como 2.

        A quarentena tirou a partida do diagrama rejeitado, e o nome do arquivo contava a
        lista que sobrou. Num livro de 40 partidas, o `03_` era a 4 do painel.
        """
        self.window.editor_panel.load_document_text(REJECTED_DIAGRAM + SEPARATOR + SMYSLOV)

        with mock.patch.object(QFileDialog, "getExistingDirectory", return_value=str(self.directory)):
            trigger(self.window, "Exportar uma partida por arquivo...")

        self.assertEqual(["02_Smyslov-Rudakovsky.pgn"], sorted(path.name for path in self.directory.glob("*.pgn")))

    def test_the_book_report_cites_the_number_the_panel_shows(self):
        """Antes: "- partida 1:", que no painel e o capitulo de prosa.

        O filtro de `book_games` tira a prosa antes de a exportacao contar, e a caixa de
        conferencia do livro numerava a lista filtrada.
        """
        self.window.editor_panel.load_document_text(PROSE + SEPARATOR + BROKEN)

        with mock.patch.object(QMessageBox, "warning", return_value=QMessageBox.StandardButton.Cancel) as warning:
            trigger(self.window, "Exportar o livro num arquivo...")

        self.assertEqual(1, warning.call_count)
        title, text = warning.call_args.args[1:3]
        self.assertEqual("Conferência do livro", title)
        self.assertIn("- partida 2:", text)
        self.assertNotIn("- partida 1:", text)

    def exported(self, action: str, name: str, document: str = PROSE + SEPARATOR + ITALIAN) -> str:
        """O que a janela gravou ao clicar `action`, com a prosa na frente da partida.

        A partida nao tem jogador nem `Event`, entao o numero e a unica coisa que a nomeia
        nas tres saidas -- e e justo nela que o deslocamento aparece.
        """
        self.window.editor_panel.load_document_text(document)
        path = self.directory / name
        with mock.patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
            trigger(self.window, action)
        return path.read_text(encoding="utf-8")

    def test_the_html_titles_the_game_by_the_number_the_panel_shows(self):
        """Antes: "Partida 1", que no painel e o capitulo de prosa."""
        html = self.exported("Exportar HTML navegável...", "livro.html")

        self.assertIn("<h2>Partida 2</h2>", html)
        self.assertNotIn("Partida 1", html)

    def test_the_normalized_text_numbers_the_block_by_the_panel(self):
        """O bloco e para conferir ao lado da pagina impressa, entao o numero tem de ser o do painel."""
        text = self.exported("Exportar texto normalizado em .txt...", "livro.txt")

        self.assertIn("# 2. Partida", text)
        self.assertNotIn("# 1.", text)

    def test_the_structural_json_indexes_the_game_as_the_panel_does(self):
        """O `index` do JSON e por onde uma ferramenta externa casa a partida com o painel."""
        payload = json.loads(self.exported("Exportar análise em .json...", "livro.json"))

        self.assertEqual([1], [game["index"] for game in payload["games"]])


class QualityReportNumbersTests(unittest.TestCase):
    """O laudo de qualidade gravado pela janela, com um capitulo de prosa no caminho."""

    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.directory = Path(self._temp.name)
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            self.window = MainWindow()
        self.addCleanup(self.window.deleteLater)

    def saved_report(self, document: str) -> str:
        self.window.editor_panel.load_document_text(document)
        path = self.directory / "qualidade.txt"
        with mock.patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
            trigger(self.window, "Salvar relatório de qualidade...")
        return path.read_text(encoding="utf-8")

    def test_a_prose_chapter_does_not_shift_the_game_numbers(self):
        document = PROSE + SEPARATOR + BROKEN

        report = self.saved_report(document)

        panel = [analysis.segment.title for analysis in analyses(document)]
        self.assertEqual(2, len(panel), panel)
        # Antes: "Partida 1", porque a prosa saia da lista antes da contagem.
        self.assertIn("Partida 2", report)
        self.assertNotIn("Partida 1", report)

    def test_the_first_game_of_a_clean_book_is_still_partida_1(self):
        report = self.saved_report(BROKEN)

        self.assertIn("Partida 1", report)


if __name__ == "__main__":
    unittest.main()
