"""Lance pelo tabuleiro: o mesmo gesto no tabuleiro principal e no construtor (R-606).

Os dois paineis sao dirigidos pelos sinais do `InteractiveBoardView`, que e por
onde o mouse chega a eles: clicar a peca e depois o destino, soltar o botao no
destino, arrastar. O que se confere e o que o usuario ve -- a casa selecionada,
as casas acesas, a barra de status -- e para onde o lance vai.
"""

from __future__ import annotations

import os
import unittest
from unittest import mock

import _isolation  # noqa: F401
import chess
import chess.svg

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from pgn_live_editor.core.annotations import SquareMark  # noqa: E402
from pgn_live_editor.ui.chess_panel import ChessPanel  # noqa: E402
from pgn_live_editor.ui.promotion_dialog import PromotionDialog  # noqa: E402
from pgn_live_editor.ui.variant_builder_panel import VariantBuilderPanel  # noqa: E402

_app = QApplication.instance() or QApplication([])

LEFT = Qt.MouseButton.LeftButton.value
RIGHT = Qt.MouseButton.RightButton.value
SHIFT = Qt.KeyboardModifier.ShiftModifier.value

SELECTED = "#f1c75b88"
TARGET = "#6ecf8b88"

PROMOTION_FEN = "8/4P3/8/8/8/8/8/K6k w - - 0 1"
BLACK_TO_MOVE_FEN = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1"


class _BoardGestures:
    """Mouse sobre `self.panel.board_view`, como o `InteractiveBoardView` emite."""

    panel: ChessPanel | VariantBuilderPanel

    def press(self, square: chess.Square, button: int = LEFT) -> None:
        self.panel.board_view.square_pressed_signal.emit(square, button)

    def release(self, square: chess.Square, button: int = LEFT) -> None:
        self.panel.board_view.square_released_signal.emit(square, button)

    def last_fill(self, gesture) -> dict[chess.Square, str]:
        """As casas pintadas no ultimo desenho do tabuleiro que `gesture` provocou."""
        with mock.patch.object(chess.svg, "board", wraps=chess.svg.board) as drawn:
            gesture()
        return drawn.call_args.kwargs["fill"]


class MainBoardInputTests(_BoardGestures, unittest.TestCase):
    def setUp(self):
        self.panel = ChessPanel()
        self.addCleanup(self.panel.deleteLater)
        self.played: list[tuple] = []
        self.panel.move_insert_requested_signal.connect(lambda *args: self.played.append(args))

    def drag(self, origin: chess.Square, target: chess.Square, button: int = LEFT, modifiers: int = 0) -> None:
        self.panel.board_view.drag_finished_signal.emit(origin, target, button, modifiers)

    def status(self) -> str:
        return self.panel.lbl_status.text()

    def test_clicking_a_piece_of_the_side_to_move_selects_it(self):
        self.press(chess.E2)

        self.assertEqual(chess.E2, self.panel.selected_square)
        self.assertEqual("Selecionado e2", self.status())

    def test_the_selection_lights_the_squares_the_piece_can_reach(self):
        fill = self.last_fill(lambda: self.press(chess.E2))

        self.assertEqual({chess.E2: SELECTED, chess.E3: TARGET, chess.E4: TARGET}, fill)

    def test_the_ghost_piece_is_only_a_piece_of_the_side_to_move(self):
        with mock.patch.object(self.panel.board_view, "set_ghost_piece") as ghost:
            self.press(chess.E2)
            self.press(chess.E7)
            self.press(chess.E4)

        self.assertEqual(
            [chess.Piece(chess.PAWN, chess.WHITE), None, None], [call.args[0] for call in ghost.call_args_list]
        )

    def test_an_empty_square_or_an_enemy_piece_selects_nothing(self):
        self.press(chess.E4)
        self.press(chess.E7)

        self.assertIsNone(self.panel.selected_square)
        self.assertEqual("Start Position", self.status())

    def test_clicking_the_selected_square_again_drops_the_selection(self):
        self.press(chess.E2)

        fill = self.last_fill(lambda: self.press(chess.E2))

        self.assertIsNone(self.panel.selected_square)
        self.assertEqual({}, fill)
        self.assertEqual("Start Position", self.status())

    def test_click_then_click_plays_the_move(self):
        self.press(chess.E2)
        self.press(chess.E4)

        self.assertEqual([("e4", True, 1)], self.played)
        self.assertEqual(chess.Piece(chess.PAWN, chess.WHITE), self.panel.board.piece_at(chess.E4))
        self.assertIsNone(self.panel.selected_square)
        self.assertEqual("Digitacao pelo tabuleiro | 1...", self.status())

    def test_black_to_move_plays_with_its_own_number(self):
        self.panel.board.set_fen(BLACK_TO_MOVE_FEN)

        self.press(chess.E7)
        self.press(chess.E5)

        self.assertEqual([("e5", False, 1)], self.played)

    def test_releasing_over_the_target_plays_the_move(self):
        self.press(chess.E2)
        self.release(chess.E4)

        self.assertEqual([("e4", True, 1)], self.played)

    def test_releasing_over_the_selected_square_keeps_the_selection(self):
        self.press(chess.E2)
        self.release(chess.E2)

        self.assertEqual([], self.played)
        self.assertEqual(chess.E2, self.panel.selected_square)

    def test_releasing_with_nothing_selected_plays_nothing(self):
        self.release(chess.E4)

        self.assertEqual([], self.played)
        self.assertIsNone(self.panel.selected_square)

    def test_releasing_over_an_unreachable_square_plays_nothing(self):
        self.press(chess.E2)
        self.release(chess.E5)

        self.assertEqual([], self.played)
        self.assertEqual(chess.E2, self.panel.selected_square)

    def test_the_right_button_release_never_plays(self):
        self.press(chess.E2)
        self.release(chess.E4, RIGHT)

        self.assertEqual([], self.played)
        self.assertEqual(chess.E2, self.panel.selected_square)

    def test_an_unreachable_target_keeps_the_selection_and_says_so(self):
        self.press(chess.E2)
        self.press(chess.E5)

        self.assertEqual([], self.played)
        self.assertEqual(chess.E2, self.panel.selected_square)
        self.assertEqual("Destino ilegal para a peça selecionada", self.status())

    def test_clicking_another_own_piece_moves_the_selection(self):
        self.press(chess.E2)
        self.press(chess.D2)

        self.assertEqual(chess.D2, self.panel.selected_square)
        self.assertEqual("Selecionado d2", self.status())

    def test_a_drag_plays_from_its_origin_even_with_another_square_selected(self):
        self.press(chess.G1)

        self.drag(chess.E2, chess.E4)

        self.assertEqual([("e4", True, 1)], self.played)
        self.assertIsNone(self.panel.selected_square)

    def test_a_drag_from_a_square_with_no_move_there_only_selects_the_origin(self):
        self.drag(chess.E4, chess.E5)

        self.assertEqual([], self.played)
        self.assertEqual(chess.E4, self.panel.selected_square)

    def test_a_right_button_drag_never_plays(self):
        self.drag(chess.E2, chess.E4, RIGHT)

        self.assertEqual([], self.played)
        self.assertIsNone(self.panel.selected_square)

    def test_a_promotion_by_clicks_asks_which_piece(self):
        self.panel.board.set_fen(PROMOTION_FEN)

        with mock.patch.object(PromotionDialog, "ask", return_value=chess.KNIGHT) as asked:
            self.press(chess.E7)
            self.press(chess.E8)

        asked.assert_called_once()
        self.assertEqual([("e8=N", True, 1)], self.played)

    def test_a_promotion_by_release_asks_too(self):
        self.panel.board.set_fen(PROMOTION_FEN)

        with mock.patch.object(PromotionDialog, "ask", return_value=chess.ROOK):
            self.press(chess.E7)
            self.release(chess.E8)

        self.assertEqual([("e8=R", True, 1)], self.played)

    def test_a_cancelled_promotion_drops_the_selection_and_plays_nothing(self):
        self.panel.board.set_fen(PROMOTION_FEN)
        self.press(chess.E7)

        with mock.patch.object(PromotionDialog, "ask", return_value=None):
            self.press(chess.E8)

        self.assertEqual([], self.played)
        self.assertEqual(PROMOTION_FEN, self.panel.board.fen())
        self.assertIsNone(self.panel.selected_square)
        self.assertEqual("Start Position", self.status())

    def test_a_drag_with_shift_promotes_to_queen_without_asking(self):
        self.panel.board.set_fen(PROMOTION_FEN)

        with mock.patch.object(PromotionDialog, "ask") as asked:
            self.drag(chess.E7, chess.E8, modifiers=SHIFT)

        asked.assert_not_called()
        self.assertEqual([("e8=Q", True, 1)], self.played)

    def test_a_drag_without_shift_asks_which_piece(self):
        self.panel.board.set_fen(PROMOTION_FEN)

        with mock.patch.object(PromotionDialog, "ask", return_value=chess.BISHOP):
            self.drag(chess.E7, chess.E8)

        self.assertEqual([("e8=B", True, 1)], self.played)

    def test_a_right_click_in_annotation_mode_marks_the_square(self):
        self.panel.btn_annotate.setChecked(True)

        self.press(chess.E4, RIGHT)

        self.assertEqual([SquareMark(chess.E4, "G")], list(self.panel.annotations.squares))
        self.assertIsNone(self.panel.selected_square)

    def test_a_right_click_without_a_move_asks_for_one_before_a_variation(self):
        self.press(chess.E2, RIGHT)

        self.assertEqual("Selecione um lance antes de iniciar uma variante", self.status())
        self.assertIsNone(self.panel.selected_square)


class VariantBuilderInputTests(_BoardGestures, unittest.TestCase):
    def setUp(self):
        self.panel = VariantBuilderPanel()
        self.addCleanup(self.panel.deleteLater)

    def status(self) -> str:
        return self.panel.lbl_status.text()

    def test_clicking_a_piece_of_the_side_to_move_selects_it(self):
        self.press(chess.E2)

        self.assertEqual(chess.E2, self.panel.selected_square)
        self.assertEqual("Selecionado e2.", self.status())

    def test_the_selection_lights_the_squares_the_piece_can_reach(self):
        fill = self.last_fill(lambda: self.press(chess.G1))

        self.assertEqual({chess.G1: SELECTED, chess.F3: TARGET, chess.H3: TARGET}, fill)

    def test_an_empty_square_or_an_enemy_piece_selects_nothing(self):
        before = self.status()

        self.press(chess.E4)
        self.press(chess.E7)

        self.assertIsNone(self.panel.selected_square)
        self.assertEqual(before, self.status())

    def test_clicking_the_selected_square_again_drops_the_selection(self):
        self.press(chess.E2)

        fill = self.last_fill(lambda: self.press(chess.E2))

        self.assertIsNone(self.panel.selected_square)
        self.assertEqual({}, fill)
        self.assertEqual("Seleção cancelada.", self.status())

    def test_click_then_click_adds_the_move_to_the_variation(self):
        self.press(chess.E2)
        self.press(chess.E4)

        self.assertEqual(["e4"], self.panel.moves_san)
        self.assertEqual("( 1. e4 )", self.panel.text_box.toPlainText())
        self.assertIsNone(self.panel.selected_square)
        self.assertEqual("Lance adicionado a variante.", self.status())

    def test_a_variation_from_a_black_move_starts_with_the_ellipsis(self):
        self.panel.set_anchor(BLACK_TO_MOVE_FEN, "antes de 1... e5")

        self.press(chess.E7)
        self.press(chess.E5)

        self.assertEqual("( 1... e5 )", self.panel.text_box.toPlainText())

    def test_releasing_over_the_target_adds_the_move(self):
        self.press(chess.E2)
        self.release(chess.E4)

        self.assertEqual(["e4"], self.panel.moves_san)

    def test_releasing_over_the_selected_square_keeps_the_selection(self):
        self.press(chess.E2)
        self.release(chess.E2)

        self.assertEqual([], self.panel.moves_san)
        self.assertEqual(chess.E2, self.panel.selected_square)

    def test_releasing_with_nothing_selected_adds_nothing(self):
        self.release(chess.E4)

        self.assertEqual([], self.panel.moves_san)

    def test_releasing_over_an_unreachable_square_adds_nothing(self):
        self.press(chess.E2)
        self.release(chess.E5)

        self.assertEqual([], self.panel.moves_san)
        self.assertEqual(chess.E2, self.panel.selected_square)

    def test_an_unreachable_target_keeps_the_selection_and_says_so(self):
        self.press(chess.E2)
        self.press(chess.E5)

        self.assertEqual([], self.panel.moves_san)
        self.assertEqual(chess.E2, self.panel.selected_square)
        self.assertEqual("Destino ilegal para a peça selecionada.", self.status())

    def test_clicking_another_own_piece_moves_the_selection(self):
        self.press(chess.E2)
        self.press(chess.D2)

        self.assertEqual(chess.D2, self.panel.selected_square)
        self.assertEqual("Selecionado d2.", self.status())

    def test_the_right_button_neither_selects_nor_plays(self):
        self.press(chess.E2, RIGHT)
        self.assertIsNone(self.panel.selected_square)

        self.press(chess.E2)
        self.press(chess.E4, RIGHT)
        self.release(chess.E4, RIGHT)

        self.assertEqual([], self.panel.moves_san)
        self.assertEqual(chess.E2, self.panel.selected_square)

    def test_a_promotion_is_a_queen_without_asking(self):
        self.panel.set_anchor(PROMOTION_FEN, "promocao")

        with mock.patch.object(PromotionDialog, "ask") as asked:
            self.press(chess.E7)
            self.press(chess.E8)

        asked.assert_not_called()
        self.assertEqual(["e8=Q"], self.panel.moves_san)


if __name__ == "__main__":
    unittest.main()
