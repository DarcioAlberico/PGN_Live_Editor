"""C1 no painel do tabuleiro: a posicao de antes do lance torto nao e a posicao pedida.

Rejogar o caminho de um lance para no primeiro lance que o programa nao
conseguiu ler -- e onde tem de parar, porque dali em diante ninguem sabe o que o
livro jogou. O que faltava era dizer isso. O painel mostrava a posicao de
**antes** do lance ilegivel com o rotulo do lance selecionado, e um livro de OCR
quase sempre tem um lance torto no meio: clicar em `22... Qc5+` desenhava a
posicao do lance 15 e a barra de estado dizia `22... Qc5+`.

Pior do que ver a posicao errada e escrever a partir dela. O lance jogado nesse
tabuleiro saia como se viesse depois do lance que ninguem leu, e o construtor de
variantes ancorava a variante numa posicao que nunca esteve no livro -- o mesmo
defeito que `clipboard_service.board_at` ja resolve devolvendo `None`.

A politica aqui e a mesma: a barra de estado diz qual lance nao foi lido, a
entrada pelo tabuleiro e recusada enquanto a posicao for de outro lance, e a
variante nao ancora no que nao se sabe. Onde a posicao e conhecida -- o lance
**antes** do ilegivel -- nada muda, porque e dali que se corrige o livro.
"""

from __future__ import annotations

import os
import unittest

import _isolation  # noqa: F401
import chess

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from pgn_live_editor.core.move_tree import MoveEntry  # noqa: E402
from pgn_live_editor.core.normalizer import LiveTextNormalizer  # noqa: E402
from pgn_live_editor.core.parser import GameAST, TolerantParser  # noqa: E402
from pgn_live_editor.core.tokenizer import PGNTokenizer  # noqa: E402
from pgn_live_editor.ui.chess_panel import ChessPanel  # noqa: E402

_app = QApplication.instance() or QApplication([])

LEFT = Qt.MouseButton.LeftButton.value
RIGHT = Qt.MouseButton.RightButton.value

#: O lance que o OCR entortou, como em `test_clipboard_unreadable_move`.
GARBLED_SAN = "Qz9"

#: `3. Qz9` nao e lance nenhum, e o que vem depois dele o parser tambem nao
#: consegue jogar -- e o que um lance perdido faz com a linha inteira.
GAME = f"1. e4 e5 2. Nf3 Nc6 3. {GARBLED_SAN} Bc5 4. O-O Nf6\n"

#: A unica posicao que se sabe neste trecho: a de antes do lance torto.
_before_the_hole = chess.Board()
for _san in ("e4", "e5", "Nf3", "Nc6"):
    _before_the_hole.push_san(_san)
BEFORE_THE_HOLE = _before_the_hole.fen()

BOARD_NOTICE = f"Lance ilegível (3. {GARBLED_SAN}): o tabuleiro mostra a posição antes dele"
INPUT_REFUSED = f"Lance ilegível (3. {GARBLED_SAN}): corrija-o antes de jogar pelo tabuleiro"
ANCHOR_REFUSED = f"Lance ilegível (3. {GARBLED_SAN}): não se sabe a posição para ancorar a variante"


def parse(text: str) -> GameAST:
    normalized = LiveTextNormalizer(locale="en").normalize_with_mapping(text)
    return TolerantParser(locale="en").parse(PGNTokenizer().tokenize(normalized))


class UnreadableMoveOnTheBoardTests(unittest.TestCase):
    """O painel com a partida furada carregada, dirigido como o usuario o dirige."""

    def setUp(self):
        self.panel = ChessPanel()
        self.addCleanup(self.panel.deleteLater)
        self.played: list[tuple] = []
        self.panel.move_insert_requested_signal.connect(lambda *args: self.played.append(args))
        self.panel.on_game_parsed(parse(GAME))

    def status(self) -> str:
        return self.panel.lbl_status.text()

    def select(self, san: str) -> MoveEntry:
        """Anda com o botao `>` ate o lance pedido ficar selecionado."""
        for _ in self.panel.entries:
            self.panel.btn_next.click()
            entry = self.panel.current_entry()
            if entry is not None and entry.node.display_san == san:
                return entry
        raise AssertionError(f"{san} nao esta nesta partida")

    def press(self, square: chess.Square, button: int = LEFT) -> None:
        self.panel.board_view.square_pressed_signal.emit(square, button)

    def test_the_game_has_one_unreadable_move_in_the_middle(self):
        """O gabarito deste arquivo: sem o lance torto, nada aqui faz sentido."""
        unreadable = [move.display_san for move in self.panel.game_ast.moves if not move.is_valid]

        self.assertIn(GARBLED_SAN, unreadable)

    def test_selecting_a_move_after_the_unreadable_one_says_which_move_was_not_read(self):
        self.select("Bc5")

        self.assertEqual(BOARD_NOTICE, self.status())

    def test_the_board_is_the_position_before_the_unreadable_move(self):
        """O tabuleiro para onde tem de parar; o que mudou e ele dizer onde parou."""
        self.select("Bc5")

        self.assertEqual(BEFORE_THE_HOLE, self.panel.board.fen())

    def test_selecting_the_unreadable_move_itself_says_it_too(self):
        self.select(GARBLED_SAN)

        self.assertEqual(BOARD_NOTICE, self.status())

    def test_the_notice_survives_the_reparse_of_every_keystroke(self):
        self.select("Bc5")

        self.panel.on_game_parsed(parse(GAME))

        self.assertEqual(BOARD_NOTICE, self.status())

    def test_a_move_the_board_could_read_goes_back_to_its_own_label(self):
        self.select("Bc5")

        self.panel.go_first()
        self.select("e4")

        self.assertEqual("1. e4", self.status())

    def test_a_move_played_on_a_board_that_stopped_is_not_written(self):
        """O lance saia como se viesse depois do lance que ninguem leu."""
        self.select("Bc5")

        self.press(chess.D2)
        self.press(chess.D4)

        self.assertEqual([], self.played)
        self.assertEqual(BEFORE_THE_HOLE, self.panel.board.fen())
        self.assertEqual(INPUT_REFUSED, self.status())

    def test_a_variation_started_after_the_unreadable_move_says_so(self):
        """O botao direito abre variante; a barra dizia a vez de jogar de outra posicao."""
        self.select("Bc5")

        self.press(chess.E1, RIGHT)

        self.assertEqual(BOARD_NOTICE, self.status())

    def test_the_variant_builder_is_not_anchored_where_nobody_knows_the_position(self):
        self.select("Bc5")

        self.panel.variant_builder.anchor_current_requested_signal.emit()

        self.assertEqual(chess.STARTING_FEN, self.panel.variant_builder.start_fen)
        self.assertEqual("Base: posição inicial", self.panel.variant_builder.lbl_anchor.text())
        self.assertEqual(ANCHOR_REFUSED, self.status())


class PositionsThatAreStillKnownTests(unittest.TestCase):
    """A posicao **antes** do lance torto se sabe, e e dali que se corrige o livro."""

    def setUp(self):
        self.panel = ChessPanel()
        self.addCleanup(self.panel.deleteLater)
        self.played: list[tuple] = []
        self.panel.move_insert_requested_signal.connect(lambda *args: self.played.append(args))
        self.panel.on_game_parsed(parse(GAME))
        for _ in self.panel.entries:
            self.panel.btn_next.click()
            entry = self.panel.current_entry()
            if entry is not None and entry.node.display_san == GARBLED_SAN:
                break

    def status(self) -> str:
        return self.panel.lbl_status.text()

    def test_a_variation_in_place_of_the_unreadable_move_still_opens(self):
        self.panel.board_view.square_pressed_signal.emit(chess.E1, RIGHT)

        self.assertIn("Variante de", self.status())
        self.assertNotIn("ilegível", self.status())

    def test_a_move_of_that_variation_is_written(self):
        self.panel.board_view.square_pressed_signal.emit(chess.E1, RIGHT)

        self.panel.board_view.square_pressed_signal.emit(chess.D2, LEFT)
        self.panel.board_view.square_pressed_signal.emit(chess.D4, LEFT)

        self.assertEqual([("d4", True, 3)], self.played)

    def test_the_builder_anchors_before_the_unreadable_move(self):
        self.panel.variant_builder.anchor_previous_requested_signal.emit()

        self.assertEqual(BEFORE_THE_HOLE, self.panel.variant_builder.start_fen)
        self.assertIn(f"antes de 3. {GARBLED_SAN}", self.panel.variant_builder.lbl_anchor.text())


class CleanGameTests(unittest.TestCase):
    """Partida sem furo: nada do aviso aparece, e o tabuleiro escreve como antes."""

    def setUp(self):
        self.panel = ChessPanel()
        self.addCleanup(self.panel.deleteLater)
        self.played: list[tuple] = []
        self.panel.move_insert_requested_signal.connect(lambda *args: self.played.append(args))
        self.panel.on_game_parsed(parse("1. e4 e5 2. Nf3 Nc6\n"))

    def test_the_last_move_shows_its_own_label(self):
        self.panel.go_last()

        self.assertEqual("2... Nc6", self.panel.lbl_status.text())

    def test_a_move_played_from_the_last_position_is_written(self):
        self.panel.go_last()

        self.panel.board_view.square_pressed_signal.emit(chess.F1, LEFT)
        self.panel.board_view.square_pressed_signal.emit(chess.B5, LEFT)

        self.assertEqual([("Bb5", True, 3)], self.played)


if __name__ == "__main__":
    unittest.main()
