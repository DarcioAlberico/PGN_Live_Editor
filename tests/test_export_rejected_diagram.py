"""A partida do diagrama rejeitado na revisao fica fora do PGN exportado (R-901, Fase 27).

A R-901 passou a **avisar** do diagrama rejeitado e deixou o FEN ir ao arquivo: a pessoa
olhou a posicao, disse que esta errada, e o PGN exportado a levava igual. A politica
`quarantine` do `ExportPolicy` existia sem uso; agora e a da exportacao.

Sai o bloco inteiro, nao so as tags de posicao. A partida de um diagrama e o que
`diagram_text.diagram_header_block` escreve -- `[SetUp]`, `[FEN]` e as tags do OCR, sem
lance nenhum --, e o FEN e a unica coisa que ela diz. Tirar `[FEN]` e `[SetUp]` e deixar
o resto faria o arquivo afirmar a posicao inicial debaixo de um `[Site]` que diz "pagina
10 do livro": uma posicao que nunca esteve no livro, e que `validate_pgn_headers` nem
reprovaria. Lance que a pessoa digitou embaixo do cabecalho partiu da posicao rejeitada,
entao sai com ela.

O texto do editor nao muda: a decisao segue escrita nele em `[DiagramOCRReview
"rejected"]`, que e de onde a exportacao a le.
"""

from __future__ import annotations

import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401
import chess.pgn
import pytest
from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox
from window_driver import trigger

from pgn_live_editor.services.export_service import ExportGame, build_book_pgn
from pgn_live_editor.services.parse_worker import ParseConfig, ParsePipeline, build_games_for_export
from pgn_live_editor.ui.main_window import MainWindow

_app = QApplication.instance() or QApplication([])

#: Lida com confianca alta e as duas vezes legais, como a leitura de um diagrama de livro.
FEN = "8/8/5N2/8/7p/8/8/5K1k w - - 0 1"

ITALIAN = "1.e4 e5 2.Nf3 Nc6 3.Bc4"
SPANISH = "1.e4 e5 2.Nf3 Nc6 3.Bb5"

#: O rotulo com que o laudo nomeia o diagrama que saiu: o `[Site]` do bloco e o numero dele.
LABEL = "livro.pdf - página 10/d.0"


#: Uma partida de verdade, com cabecalho e lances -- a que o usuario escreve embaixo do diagrama.
GAME_UNDER_DIAGRAM = (
    '[Event "Torneio de Moscou"]\n[White "Smyslov"]\n[Black "Rudakovsky"]\n[Result "1-0"]\n\n1.e4 e5 2.Nf3 Nc6 1-0\n'
)


def analyze(text: str, number: int = 0) -> ExportGame:
    """Uma partida como a exportacao do livro a recebe: o numero do painel vem com ela."""
    analysis = ParsePipeline(ParseConfig.build(locale="en")).analyze_all(text)[0]
    return ExportGame(number, analysis.ast, analysis.start_fen)


def book(*texts: str) -> list[ExportGame]:
    """Varias partidas numeradas na ordem, como um documento as entregaria."""
    return [analyze(text, number) for number, text in enumerate(texts)]


def analyze_book(text: str):
    """Todas as partidas do documento, como a exportacao do livro as recebe."""
    pipeline = ParsePipeline(ParseConfig.build(locale="en"))
    return build_games_for_export(pipeline.analyze_all(text))


def diagram(review: str = "rejected", moves: str = "") -> str:
    """O bloco que o OCR de diagramas escreve, com a marca de revisao pedida."""
    return (
        '[Event "PDF Diagram OCR"]\n[Site "livro.pdf - página 10"]\n[Result "*"]\n'
        f'[SetUp "1"]\n[FEN "{FEN}"]\n[DiagramOCR "0"]\n[DiagramOCRReview "{review}"]\n'
        f"\n{moves}\n"
    )


def mainlines(pgn_text: str) -> list[list[str]]:
    """A linha principal de cada partida do PGN, relida pelo python-chess."""
    stream = io.StringIO(pgn_text)
    lines: list[list[str]] = []
    while (game := chess.pgn.read_game(stream)) is not None:
        assert not game.errors, game.errors
        board = game.board()
        lines.append([board.san_and_push(move) for move in game.mainline_moves()])
    return lines


def test_the_rejected_diagram_game_does_not_reach_the_exported_pgn():
    pgn_text, _report = build_book_pgn(book(ITALIAN, diagram(), SPANISH))

    assert FEN not in pgn_text
    assert "PDF Diagram OCR" not in pgn_text
    assert pgn_text.count("[Event ") == 2


def test_the_other_games_come_back_whole_from_the_exported_pgn():
    """O que o python-chess rele do arquivo: as duas partidas inteiras, na ordem, sem a do diagrama."""
    pgn_text, report = build_book_pgn(book(ITALIAN, diagram(), SPANISH))

    assert mainlines(pgn_text) == [["e4", "e5", "Nf3", "Nc6", "Bc4"], ["e4", "e5", "Nf3", "Nc6", "Bb5"]]
    assert report.ok, report.summary()
    assert report.games == 2


def test_the_export_report_names_the_game_that_left():
    _pgn, report = build_book_pgn(book(ITALIAN, diagram()))

    assert [left_out.label for left_out in report.quarantined] == [LABEL]
    assert LABEL in report.summary()


def test_the_moves_typed_under_a_rejected_diagram_leave_with_it():
    """Sem o FEN eles seriam outra partida, entao o bloco sai inteiro -- e o laudo o nomeia."""
    pgn_text, report = build_book_pgn(book(diagram(moves="1. Nd5 h3")))

    assert pgn_text == ""
    assert [left_out.label for left_out in report.quarantined] == [LABEL]


def test_the_game_written_right_under_a_rejected_diagram_still_reaches_the_pgn():
    """A quarentena tira a partida do diagrama, nao a de baixo dele.

    O bloco de tags embaixo do diagrama e outra partida -- `[Event]` repetido nao cabe num
    bloco so. Fundidos, o diagrama rejeitado levava a partida legitima consigo, e o laudo
    dizia que saira uma partida de diagrama: a perda nao aparecia em lugar nenhum.
    """
    pgn_text, report = build_book_pgn(analyze_book(diagram() + GAME_UNDER_DIAGRAM))

    assert mainlines(pgn_text) == [["e4", "e5", "Nf3", "Nc6"]]
    assert FEN not in pgn_text
    assert "Smyslov" in pgn_text
    assert [left_out.label for left_out in report.quarantined] == [LABEL]
    assert report.ok, report.summary()


@pytest.mark.parametrize("review", ["1", "0", "ignored", "estado-de-outra-versao"])
def test_only_the_rejected_diagram_leaves(review):
    """Pendente, aceito, comentado e ignorado seguem levando o FEN lido ao arquivo."""
    pgn_text, report = build_book_pgn(book(diagram(review)))

    assert FEN in pgn_text
    assert report.quarantined == []


def test_the_policy_in_force_until_now_keeps_the_rejected_fen_in_the_file():
    pgn_text, report = build_book_pgn(book(diagram()), policy="confirm_pending")

    assert FEN in pgn_text
    assert report.quarantined == []


class ExportedFileTests(unittest.TestCase):
    """As saidas de PGN da janela, gravadas em arquivo de verdade."""

    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.tmp = Path(self._temp.name)
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            self.window = MainWindow()
        self.addCleanup(self.window.deleteLater)
        # Um livro com a partida do texto e, embaixo, o bloco do diagrama rejeitado.
        self.window.editor_panel.load_document_text(f"{ITALIAN}\n\n{diagram()}")

    def test_the_exported_book_file_has_no_rejected_fen(self):
        path = self.tmp / "livro.pgn"
        with mock.patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")):
            trigger(self.window, "Exportar o livro num arquivo...")

        written = path.read_text(encoding="utf-8")
        self.assertNotIn(FEN, written)
        self.assertEqual([["e4", "e5", "Nf3", "Nc6", "Bc4"]], mainlines(written))

    def test_the_game_under_the_rejected_diagram_is_in_the_exported_file(self):
        """O arquivo gravado de verdade: a partida de baixo esta nele, a posicao rejeitada nao.

        E sem caixa nenhuma no caminho. Fundidas, a quarentena levava as duas e a exportacao
        parava em "Não sobrou partida para o arquivo": o unico aviso que a pessoa recebia de
        que a partida dela nao foi gravada.
        """
        self.window.editor_panel.load_document_text(diagram() + GAME_UNDER_DIAGRAM)
        path = self.tmp / "livro.pgn"
        with (
            mock.patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")),
            mock.patch.object(QMessageBox, "warning", return_value=QMessageBox.StandardButton.Cancel) as warning,
            mock.patch.object(QMessageBox, "information") as information,
        ):
            trigger(self.window, "Exportar o livro num arquivo...")

        warning.assert_not_called()
        information.assert_not_called()
        written = path.read_text(encoding="utf-8")
        self.assertNotIn(FEN, written)
        self.assertIn("Smyslov", written)
        self.assertEqual([["e4", "e5", "Nf3", "Nc6"]], mainlines(written))

    def test_no_file_is_written_for_the_rejected_diagram(self):
        """Uma partida por arquivo: a do diagrama rejeitado nao ganha arquivo nenhum."""
        with mock.patch.object(QFileDialog, "getExistingDirectory", return_value=str(self.tmp)):
            trigger(self.window, "Exportar uma partida por arquivo...")

        written = sorted(path.name for path in self.tmp.glob("*.pgn"))
        self.assertEqual(1, len(written), written)
        self.assertNotIn(FEN, (self.tmp / written[0]).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
