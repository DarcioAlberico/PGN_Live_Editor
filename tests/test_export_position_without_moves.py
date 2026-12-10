"""A posicao sem lance vai ao arquivo com a legenda dela; a prosa sem posicao fica fora.

Decisao do dono de 2026-12-10 ("Exportar posicao"). A pagina de exercicio de um livro e um
diagrama e uma legenda, sem lance nenhum: o bloco de cabecalho do diagrama abre partida e o
`[FEN]` dela e a posicao lida. A partida ja ia ao arquivo com `[SetUp "1"]`, `[FEN]` e `*`,
mas sem a legenda -- `GameAST` nao tinha onde guardar a prosa de antes do primeiro lance
quando nao havia primeiro lance, e o parser a descartava. Eram 116 legendas nos quatro
livros de teste (100 Finais 72, Meu Sistema 36, Stonewall 8, Hansen 0).

O que NAO e posicao continua fora: um trecho sem `[FEN]` e sem lance e prosa -- titulo de
capitulo, marcador de pagina, nome de jogador solto -- e `build_games_for_export` nao o
exporta. Nos quatro livros sao 66 trechos, e nenhum deles carrega legenda de diagrama.

Textos inventados e curtos; nada copiado de livro.
"""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401
import chess.pgn
from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox
from window_driver import trigger

from pgn_live_editor.core.issues import PROSE_WITHOUT_MOVES
from pgn_live_editor.services.export_service import build_book_pgn, build_structural_json
from pgn_live_editor.services.parse_worker import ParseConfig, ParsePipeline, build_games_for_export
from pgn_live_editor.ui.main_window import MainWindow

_app = QApplication.instance() or QApplication([])

EXPORT_THIS_GAME = "Exportar esta partida..."

CAPTION = "Posicao I.2: as brancas ganham"
LOOSE_PROSE = "Prosa solta antes de qualquer cabecalho"
TITLE_ONLY = "Um titulo de capitulo e nada mais"

#: Os quatro casos: prosa sem cabecalho nenhum, uma posicao sem lance, uma partida comum e
#: um cabecalho sem `[FEN]` e sem lance.
BOOK = f"""{{{LOOSE_PROSE}}}

[Event "Exercicio 1"]
[FEN "7k/8/8/8/8/8/8/R6K w - - 0 1"]
[SetUp "1"]

{{{CAPTION}}}

[Event "Partida"]

1. e4 e5 2. Nf3 1-0

[Event "Capitulo dois"]

{{{TITLE_ONLY}}}
"""


def analyze(text: str):
    return ParsePipeline(ParseConfig.build(locale="en")).analyze_all(text)


class PositionWithoutMovesTests(unittest.TestCase):
    def setUp(self):
        self.analyses = analyze(BOOK)
        self.games = build_games_for_export(self.analyses)
        self.pgn_text, self.report = build_book_pgn(self.games)

    def test_the_position_carries_its_caption_to_the_file(self):
        self.assertIn(CAPTION, self.pgn_text)

    def test_the_position_goes_out_as_a_position(self):
        position = next(game for game in self.games if "7k/8" in dict(game.ast.headers).get("FEN", ""))
        block = next(part for part in self.pgn_text.split("\n\n\n") if CAPTION in part)

        self.assertEqual([], position.ast.moves)
        self.assertIn('[SetUp "1"]', block)
        self.assertIn('[FEN "7k/8/8/8/8/8/8/R6K w - - 0 1"]', block)
        self.assertIn('[Result "*"]', block)

    def test_a_position_without_moves_is_not_a_roundtrip_failure(self):
        # Zero lance esperado e zero lance relido conferem: a partida e fiel.
        self.assertEqual([], self.report.failed_games)
        self.assertEqual([], self.report.header_problems)

    def test_prose_without_any_header_is_not_a_game_at_all(self):
        loose = next(a for a in self.analyses if LOOSE_PROSE in a.segment.body)

        self.assertNotIn(id(loose.ast), {id(game.ast) for game in self.games})
        self.assertNotIn(LOOSE_PROSE, self.pgn_text)
        self.assertIn(PROSE_WITHOUT_MOVES, [issue.code for issue in loose.ast.issues])

    def test_a_header_without_a_position_keeps_its_prose_out_of_the_file(self):
        # Esta partida ja ia ao arquivo (tem cabecalho), e continua indo sem a prosa dela.
        # Guardar a prosa de quem nao tem `[FEN]` punha o livro inteiro no PGN: nos quatro
        # livros de teste, +149 KB em 213 partidas, nenhuma delas uma posicao.
        titled = next(a for a in self.analyses if TITLE_ONLY in a.segment.body)

        self.assertIn(id(titled.ast), {id(game.ast) for game in self.games})
        self.assertEqual([], titled.ast.comments)
        self.assertNotIn(TITLE_ONLY, self.pgn_text)
        self.assertIn(PROSE_WITHOUT_MOVES, [issue.code for issue in titled.ast.issues])

    def test_the_position_raises_no_nothing_to_export_alert(self):
        # O aviso diz "nao ha partida para exportar": numa posicao isso virou mentira.
        position = next(a for a in self.analyses if a.segment.headers.get("FEN"))

        self.assertNotIn(PROSE_WITHOUT_MOVES, [issue.code for issue in position.ast.issues])

    def test_python_chess_reads_the_position_and_its_caption(self):
        read = []
        handle = io.StringIO(self.pgn_text)
        while (game := chess.pgn.read_game(handle)) is not None:
            read.append(game)

        # Tres das quatro: a prosa sem cabecalho nenhum nao e partida.
        self.assertEqual(3, len(read))
        self.assertEqual([], [error for game in read for error in game.errors])
        position = next(game for game in read if game.headers.get("SetUp") == "1")
        self.assertEqual(CAPTION, position.comment)
        self.assertEqual([], list(position.mainline_moves()))

    def test_the_structural_json_carries_the_caption(self):
        # A saida que "nao perde nada" perderia justo a unica prosa dessas partidas.
        payload = json.loads(build_structural_json(self.games))
        position = next(g for g in payload["games"] if g["headers"].get("SetUp") == "1")

        self.assertEqual([CAPTION], position["comments"])

    def test_a_game_with_moves_keeps_its_prose_on_the_first_move(self):
        # A prosa de antes do primeiro lance continua em `comments_before` dele: so a
        # partida sem lance nenhum usa `ast.comments`.
        analyses = analyze('[Event "x"]\n\n{antes do primeiro} 1. e4 e5 1-0\n')
        ast = analyses[0].ast

        self.assertEqual([], ast.comments)
        self.assertIn("antes do primeiro", ast.moves[0].comments_before)


#: Um bloco de diagrama e a legenda dele, que e o que o editor mostra numa pagina de
#: exercicio: nenhum lance, nenhum resultado.
POSITION_ONLY = f"""[Event "Exercicio 1"]
[FEN "7k/8/8/8/8/8/8/R6K w - - 0 1"]
[SetUp "1"]

{{{CAPTION}}}
"""


class EditorExportsThePositionTests(unittest.TestCase):
    """O menu "Exportar esta partida" tinha regra propria, e ela recusava a posicao.

    A exportacao do livro ja levava a posicao ao arquivo (`build_games_for_export`); a de
    uma partida so barrava em `not ast.moves and not ast.result` e respondia "nao ha PGN
    analisado para exportar". Duas respostas para a mesma partida.
    """

    def setUp(self):
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            self.window = MainWindow()
        self.addCleanup(self.window.deleteLater)

    def test_the_editor_writes_the_position_with_its_caption(self):
        self.window.editor_panel.load_document_text(POSITION_ONLY)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "posicao.pgn"
            with (
                mock.patch.object(QFileDialog, "getSaveFileName", return_value=(str(path), "")),
                mock.patch.object(QMessageBox, "information") as told,
                mock.patch.object(QMessageBox, "warning") as warned,
            ):
                trigger(self.window, EXPORT_THIS_GAME)

            self.assertEqual([], told.call_args_list, "nao devia recusar a posicao")
            self.assertEqual([], warned.call_args_list)
            written = path.read_text(encoding="utf-8")

        self.assertIn(CAPTION, written)
        self.assertIn('[SetUp "1"]', written)
        self.assertIn('[FEN "7k/8/8/8/8/8/8/R6K w - - 0 1"]', written)
        self.assertIn('[Result "*"]', written)

    def test_an_empty_editor_still_has_nothing_to_export(self):
        self.window.editor_panel.load_document_text("Prosa sem posicao nenhuma.\n")
        with (
            mock.patch.object(QFileDialog, "getSaveFileName", return_value=("", "")) as save_dialog,
            mock.patch.object(QMessageBox, "information") as told,
        ):
            trigger(self.window, EXPORT_THIS_GAME)

        self.assertEqual([], save_dialog.call_args_list)
        self.assertIn("Não há PGN analisado para exportar.", told.call_args.args)


if __name__ == "__main__":
    unittest.main()
