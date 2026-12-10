"""O editor de posição completo (Fase 54): o rascunho e a caixa que o mostra.

A lógica está em `core/position_draft.py` e tem teste sem Qt: que roque pode ser marcado,
que casa pode estar em en passant, por que a posição é ilegal e o que cada ferramenta da
paleta escreve. Com janela ficam só os testes que precisam de widget -- a linha do FEN nos
dois sentidos, o sim que a posição ilegal pede, o gesto do mouse e o recorte da página.

O último grupo é o do editor aberto para a partida do editor de texto ("Editar posição
inicial..."), onde o que importa não é a caixa: é o cabeçalho que ela escreve e o aviso de
que os lances da partida deixam de sair da posição nova.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401
import chess
from pdf_fixture import write_pdf
from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QGuiApplication, QMouseEvent
from PyQt6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QMessageBox
from window_driver import trigger

from pgn_live_editor.core.position_draft import PALETTE, TOOL_ERASE, TOOL_MOVE, PositionDraft
from pgn_live_editor.ui.main_window import MainWindow
from pgn_live_editor.ui.position_editor import PositionEditorDialog, record_crop

_app = QApplication.instance() or QApplication([])

EMPTY = "8/8/8/8/8/8/8/8 w - - 0 1"
#: Rei e torre nas casas de origem dos dois lados: os quatro direitos de roque existem.
BOTH_SIDES_CAN_CASTLE = "r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1"
#: A posição do diagrama da página 291 do *100 Finais*, como ela é de verdade.
PAGE_291 = "2k5/8/p1P5/P2K4/8/8/8/8 w - - 0 1"

BOARD_SIZE = 440

#: A posição inicial sem o peão de e2: dela "1. e4" não é lance nenhum.
NO_E_PAWN = "rnbqkbnr/pppppppp/8/8/8/8/PPPP1PPP/RNBQKBNR w KQkq - 0 1"
#: A posição inicial sem o cavalo de g1: "1. e4 e5" continua saindo dela.
NO_G1_KNIGHT = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKB1R w KQkq - 0 1"


def tool(key: str):
    """A ferramenta da paleta com esta chave (o símbolo FEN da peça, ou `mover`/`apagar`)."""
    return next(item for item in PALETTE if item.key == key)


class DraftTests(unittest.TestCase):
    """O rascunho, sem janela nenhuma."""

    def test_the_fen_goes_in_and_comes_back_whole(self):
        draft = PositionDraft(PAGE_291)

        self.assertEqual(PAGE_291, draft.fen)
        self.assertIsNone(draft.set_fen("4k3/8/8/8/8/8/8/4K3 b - - 3 17"))
        self.assertEqual("4k3/8/8/8/8/8/8/4K3 b - - 3 17", draft.fen)

    def test_a_fen_that_is_not_a_position_says_why_and_changes_nothing(self):
        draft = PositionDraft(PAGE_291)

        problem = draft.set_fen("isto não é um fen")

        self.assertIsNotNone(problem)
        self.assertEqual(PAGE_291, draft.fen)

    def test_a_right_needs_the_king_and_the_rook_on_their_squares(self):
        self.assertEqual(set("KQkq"), set(PositionDraft(BOTH_SIDES_CAN_CASTLE).available_rights()))
        self.assertEqual(set(), set(PositionDraft(PAGE_291).available_rights()))

    def test_taking_the_rook_out_takes_the_right_with_it(self):
        draft = PositionDraft(BOTH_SIDES_CAN_CASTLE)

        draft.put(chess.A1, None)

        self.assertEqual(set("Kkq"), set(draft.rights()))
        self.assertEqual((), draft.problems())

    def test_a_right_the_position_does_not_sustain_cannot_be_marked(self):
        """A torre preta esta em h8, mas o rei branco nao esta em e1: so o `k` entra."""
        draft = PositionDraft("4k2r/8/8/8/8/8/8/4K3 w - - 0 1")

        draft.set_rights(frozenset("KQ"))
        self.assertEqual(set(), set(draft.rights()))

        draft.set_rights(frozenset("Kk"))
        self.assertEqual({"k"}, set(draft.rights()))

    def test_the_en_passant_candidates_are_the_squares_the_rule_allows(self):
        """A casa e do lado que acabou de avancar: com as brancas a jogar, dos peoes pretos."""
        draft = PositionDraft("4k3/8/8/3p1p2/8/8/8/4K3 w - - 0 1")
        self.assertEqual(["d6", "f6"], [chess.square_name(square) for square in draft.ep_candidates()])

        draft.set_turn(False)
        self.assertEqual([], [chess.square_name(square) for square in draft.ep_candidates()])

        black_to_move = PositionDraft("4k3/8/8/8/3P1P2/8/8/4K3 b - - 0 1")
        self.assertEqual(["d3", "f3"], [chess.square_name(square) for square in black_to_move.ep_candidates()])

    def test_a_square_whose_pawn_did_not_jump_is_no_candidate(self):
        """O peao tem de estar atras da casa, e a casa que ele atravessou, vazia."""
        blocked = PositionDraft("4k3/3p1p2/3p1p2/8/8/8/8/4K3 w - - 0 1")

        self.assertEqual([], [chess.square_name(square) for square in blocked.ep_candidates()])

    def test_changing_the_turn_drops_an_en_passant_square_it_invalidates(self):
        draft = PositionDraft("4k3/8/8/8/4p3/8/8/4K3 w - e3 0 1")
        self.assertEqual("4k3/8/8/8/4p3/8/8/4K3 w - e3 0 1", draft.fen)

        draft.set_turn(False)

        self.assertEqual("4k3/8/8/8/4p3/8/8/4K3 b - - 0 1", draft.fen)

    def test_moving_the_pawn_away_drops_the_en_passant_square(self):
        draft = PositionDraft("4k3/8/8/8/4p3/8/8/4K3 w - e3 0 1")

        draft.move(chess.E4, chess.E5)

        self.assertEqual("4k3/8/8/4p3/8/8/8/4K3 w - - 0 1", draft.fen)

    def test_a_pasted_en_passant_the_position_does_not_sustain_is_kept_and_said(self):
        """Apagá-la calado esconderia justamente o que torna a posição ilegal."""
        draft = PositionDraft("4k3/8/8/8/8/8/8/4K3 w - e6 0 1")

        self.assertEqual(("casa de en passant inválida",), draft.problems())
        self.assertFalse(draft.is_legal)
        self.assertIn("e6", draft.fen)

    def test_the_reasons_name_what_is_wrong_in_portuguese(self):
        cases = {
            EMPTY: "falta o rei branco, falta o rei preto, tabuleiro vazio",
            "4k3/8/8/8/8/8/8/4KK2 w - - 0 1": "mais de um rei da mesma cor",
            "4k3/8/8/8/8/8/8/P3K3 w - - 0 1": "peão na primeira ou na oitava fila",
            "4k3/8/8/8/8/8/8/4K2r b - - 0 1": "o lado que não joga está em xeque",
            "4k3/8/8/8/8/8/8/4K3 w - - 0 1": "",
        }
        for fen, expected in cases.items():
            with self.subTest(fen=fen):
                problems = PositionDraft(fen).problems()
                self.assertEqual(expected, ", ".join(problems) if expected else "")

    def test_too_many_pieces_is_named_too(self):
        crowded = "qqqqkqqq/qqqqqqqq/qqqqqqqq/8/8/8/8/4K3 w - - 0 1"

        self.assertIn("peças pretas demais", PositionDraft(crowded).problems())

    def test_the_eraser_clears_and_the_move_tool_writes_nothing(self):
        draft = PositionDraft(PAGE_291)

        draft.use(tool(TOOL_MOVE), chess.C6)
        self.assertEqual(chess.Piece.from_symbol("P"), draft.board.piece_at(chess.C6))

        draft.use(tool(TOOL_ERASE), chess.C6)
        self.assertIsNone(draft.board.piece_at(chess.C6))

    def test_a_piece_tool_writes_the_piece_over_what_was_there(self):
        draft = PositionDraft(PAGE_291)

        draft.use(tool("Q"), chess.C6)

        self.assertEqual(chess.Piece.from_symbol("Q"), draft.board.piece_at(chess.C6))

    def test_moving_a_piece_does_not_ask_whether_the_move_is_legal(self):
        """Montar uma posição não é jogar: o rei vai para onde o livro o imprime."""
        draft = PositionDraft(PAGE_291)

        draft.move(chess.D5, chess.H8)
        draft.move(chess.D5, chess.H7)

        self.assertEqual("2k4K/8/p1P5/P7/8/8/8/8 w - - 0 1", draft.fen)

    def test_the_board_goes_back_to_the_initial_position_and_to_empty(self):
        draft = PositionDraft(PAGE_291)

        draft.reset(chess.STARTING_FEN)
        self.assertEqual(chess.STARTING_FEN, draft.fen)

        draft.reset(EMPTY)
        self.assertEqual(EMPTY, draft.fen)

    def test_the_clocks_reach_the_fen(self):
        draft = PositionDraft(PAGE_291)

        draft.set_clocks(3, 17)

        self.assertEqual("2k5/8/p1P5/P2K4/8/8/8/8 w - - 3 17", draft.fen)


def center(square: int, size: int = BOARD_SIZE) -> tuple[float, float]:
    """O centro da casa, em pixels de um tabuleiro de `size` não invertido."""
    step = size / 8
    return (chess.square_file(square) + 0.5) * step, (7 - chess.square_rank(square) + 0.5) * step


class EditorDialogTests(unittest.TestCase):
    """A caixa: o que a pessoa vê e os gestos que ela faz."""

    def open(self, fen: str = chess.STARTING_FEN, **options) -> PositionEditorDialog:
        dialog = PositionEditorDialog(fen, **options)
        self.addCleanup(dialog.deleteLater)
        dialog.board_view.resize(BOARD_SIZE, BOARD_SIZE)
        dialog.board_view.set_board_geometry(BOARD_SIZE, flipped=dialog.flipped)
        return dialog

    @staticmethod
    def _event(kind, x: float, y: float, button):
        return QMouseEvent(kind, QPointF(x, y), QPointF(x, y), button, button, Qt.KeyboardModifier.NoModifier)

    def click(self, dialog: PositionEditorDialog, square: int, button=Qt.MouseButton.LeftButton) -> None:
        x, y = center(square)
        dialog.board_view.mousePressEvent(self._event(QMouseEvent.Type.MouseButtonPress, x, y, button))
        dialog.board_view.mouseReleaseEvent(self._event(QMouseEvent.Type.MouseButtonRelease, x, y, button))

    def drag(self, dialog: PositionEditorDialog, origin: int, *path: tuple[float, float]) -> None:
        """Pressiona na casa, passa por cada ponto de `path` e solta no ultimo."""
        start_x, start_y = center(origin)
        button = Qt.MouseButton.LeftButton
        dialog.board_view.mousePressEvent(self._event(QMouseEvent.Type.MouseButtonPress, start_x, start_y, button))
        for point_x, point_y in path:
            dialog.board_view.mouseMoveEvent(self._event(QMouseEvent.Type.MouseMove, point_x, point_y, button))
        end_x, end_y = path[-1]
        dialog.board_view.mouseReleaseEvent(self._event(QMouseEvent.Type.MouseButtonRelease, end_x, end_y, button))

    def ok_enabled(self, dialog: PositionEditorDialog) -> bool:
        return dialog.buttons.button(QDialogButtonBox.StandardButton.Ok).isEnabled()

    # ------------------------------------------------------------------

    def test_the_fen_line_and_the_board_follow_each_other(self):
        dialog = self.open()
        self.assertEqual(chess.STARTING_FEN, dialog.txt_fen.text())

        dialog.txt_fen.setText(PAGE_291)
        dialog.txt_fen.textEdited.emit(PAGE_291)

        self.assertEqual(PAGE_291, dialog.reviewed_fen())
        self.assertEqual(chess.Piece.from_symbol("K"), dialog.draft.board.piece_at(chess.D5))

    def test_a_fen_being_typed_says_why_it_is_not_a_position_and_holds_the_ok(self):
        dialog = self.open(PAGE_291)

        dialog.txt_fen.textEdited.emit("2k5/8")

        self.assertIn("FEN inválida", dialog.lbl_status.text())
        self.assertFalse(self.ok_enabled(dialog))
        self.assertEqual(PAGE_291, dialog.reviewed_fen())

    def test_the_reason_the_position_is_illegal_is_on_the_screen_while_it_is(self):
        dialog = self.open(EMPTY)

        self.assertIn("falta o rei branco", dialog.lbl_status.text())
        self.assertTrue(self.ok_enabled(dialog), "ilegal sai daqui, mas so com um sim")

        dialog.txt_fen.textEdited.emit(PAGE_291)

        self.assertIn("Posição legal", dialog.lbl_status.text())

    def test_confirming_an_illegal_position_takes_a_yes(self):
        """Ha diagrama de livro legitimamente impossivel, e ha erro de leitura: quem separa
        os dois e a pessoa, e por isso o motivo vai na pergunta."""
        dialog = self.open(EMPTY)

        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No) as asked:
            dialog.accept()

        self.assertEqual(0, dialog.result())
        self.assertEqual(
            "A posição é ilegal (falta o rei branco, falta o rei preto, tabuleiro vazio): gravar assim mesmo?",
            asked.call_args.args[2],
        )

        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            dialog.accept()

        self.assertEqual((QDialog.DialogCode.Accepted, EMPTY), (dialog.result(), dialog.reviewed_fen()))

    def test_a_legal_position_is_confirmed_without_a_question(self):
        dialog = self.open(PAGE_291)

        with mock.patch.object(QMessageBox, "question") as asked:
            dialog.accept()

        asked.assert_not_called()
        self.assertEqual(QDialog.DialogCode.Accepted, dialog.result())

    def test_choosing_a_piece_in_the_palette_and_clicking_puts_it_on_the_square(self):
        dialog = self.open(EMPTY)

        dialog.palette_group.button(1).click()
        self.click(dialog, chess.E4)

        self.assertEqual("Ferramenta: Brancas: rei", dialog.lbl_tool.text())
        self.assertEqual(chess.Piece.from_symbol("K"), dialog.draft.board.piece_at(chess.E4))

    def test_dragging_with_a_piece_chosen_paints_every_square_it_crosses(self):
        dialog = self.open(EMPTY)
        dialog._choose_tool(tool("P"))

        self.drag(dialog, chess.A2, center(chess.B2), center(chess.C2))

        placed = [chess.square_name(square) for square in chess.SQUARES if dialog.draft.board.piece_at(square)]
        self.assertEqual(["a2", "b2", "c2"], placed)

    def test_with_the_move_tool_a_drag_moves_the_piece_between_squares(self):
        dialog = self.open(PAGE_291)

        self.drag(dialog, chess.D5, center(chess.D6))

        self.assertEqual("2k5/8/p1PK4/P7/8/8/8/8 w - - 0 1", dialog.reviewed_fen())

    def test_dragging_off_the_board_takes_the_piece_out_of_it(self):
        dialog = self.open(PAGE_291)

        self.drag(dialog, chess.C6, (BOARD_SIZE + 40.0, BOARD_SIZE / 2))

        self.assertIsNone(dialog.draft.board.piece_at(chess.C6))

    def test_the_right_button_takes_the_piece_out_of_the_square(self):
        dialog = self.open(PAGE_291)

        self.click(dialog, chess.A6, button=Qt.MouseButton.RightButton)

        self.assertIsNone(dialog.draft.board.piece_at(chess.A6))

    def test_the_castling_boxes_are_off_until_the_position_sustains_them(self):
        dialog = self.open(BOTH_SIDES_CAN_CASTLE)
        self.assertEqual([True] * 4, [dialog.chk_rights[letter].isEnabled() for letter in "KQkq"])

        self.click(dialog, chess.A1, button=Qt.MouseButton.RightButton)

        self.assertEqual([True, False, True, True], [dialog.chk_rights[letter].isEnabled() for letter in "KQkq"])
        self.assertEqual("r3k2r/8/8/8/8/8/8/4K2R w Kkq - 0 1", dialog.reviewed_fen())

    def test_unmarking_a_castling_box_takes_the_right_out_of_the_fen(self):
        dialog = self.open(BOTH_SIDES_CAN_CASTLE)

        dialog.chk_rights["Q"].setChecked(False)
        dialog.chk_rights["Q"].clicked.emit(False)

        self.assertEqual("r3k2r/8/8/8/8/8/8/R3K2R w Kkq - 0 1", dialog.reviewed_fen())

    def test_the_en_passant_list_offers_only_the_legal_candidates(self):
        dialog = self.open("4k3/8/8/3p1p2/8/8/8/4K3 w - - 0 1")

        labels = [dialog.cmb_ep.itemText(index) for index in range(dialog.cmb_ep.count())]
        self.assertEqual(["nenhuma", "d6", "f6"], labels)

        dialog.cmb_ep.setCurrentIndex(labels.index("f6"))

        self.assertEqual("4k3/8/8/3p1p2/8/8/8/4K3 w - f6 0 1", dialog.reviewed_fen())

    def test_the_impossible_en_passant_of_a_pasted_fen_is_on_the_list_as_such(self):
        dialog = self.open("4k3/8/8/8/8/8/8/4K3 w - e6 0 1")

        labels = [dialog.cmb_ep.itemText(index) for index in range(dialog.cmb_ep.count())]

        self.assertEqual(["nenhuma", "e6 (impossível)"], labels)

    def test_the_side_to_move_comes_from_the_box(self):
        dialog = self.open(PAGE_291)

        dialog.cmb_side.setCurrentIndex(1)

        self.assertEqual("2k5/8/p1P5/P2K4/8/8/8/8 b - - 0 1", dialog.reviewed_fen())

    def test_the_counters_reach_the_fen_and_never_go_below_what_a_pgn_accepts(self):
        """A faixa das caixas de giro e o que protege o FEN: lance 0 nao existe."""
        dialog = self.open(PAGE_291)

        dialog.spn_halfmove.setValue(7)
        dialog.spn_fullmove.setValue(42)
        self.assertEqual("2k5/8/p1P5/P2K4/8/8/8/8 w - - 7 42", dialog.reviewed_fen())

        dialog.spn_halfmove.setValue(-5)
        dialog.spn_fullmove.setValue(0)
        self.assertEqual("2k5/8/p1P5/P2K4/8/8/8/8 w - - 0 1", dialog.reviewed_fen())

    def test_the_initial_position_and_the_empty_board_are_one_button_each(self):
        dialog = self.open(PAGE_291)

        dialog.btn_start.click()
        self.assertEqual(chess.STARTING_FEN, dialog.reviewed_fen())

        dialog.btn_clear.click()
        self.assertEqual(EMPTY, dialog.reviewed_fen())

    def test_flipping_the_board_turns_the_squares_around_without_moving_a_piece(self):
        dialog = self.open(PAGE_291)

        dialog.btn_flip.click()
        dialog.board_view.set_board_geometry(BOARD_SIZE, flipped=dialog.flipped)
        self.click(dialog, chess.A1, button=Qt.MouseButton.RightButton)

        # Invertido, o canto que o clique de a1 atinge é h8 -- e lá não havia peça nenhuma.
        self.assertTrue(dialog.flipped)
        self.assertEqual(PAGE_291, dialog.reviewed_fen())

    def test_the_fen_goes_to_the_clipboard_and_comes_back_from_it(self):
        dialog = self.open(PAGE_291)

        dialog.btn_copy.click()
        self.assertEqual(PAGE_291, QGuiApplication.clipboard().text())

        QGuiApplication.clipboard().setText(chess.STARTING_FEN)
        dialog.btn_paste.click()
        self.assertEqual(chess.STARTING_FEN, dialog.reviewed_fen())

    def test_pasting_something_that_is_not_a_fen_says_so_and_keeps_the_position(self):
        dialog = self.open(PAGE_291)
        QGuiApplication.clipboard().setText("nada disso")

        dialog.btn_paste.click()

        self.assertIn("FEN inválida", dialog.lbl_status.text())
        self.assertEqual(PAGE_291, dialog.reviewed_fen())

    def test_a_square_the_person_fixed_stops_being_a_doubt_of_the_ocr(self):
        # O índice do OCR conta de a8 (0) até h1 (63): c6 é o 18.
        dialog = self.open(PAGE_291, uncertain_squares=(18, 19))
        self.assertIn("2 casa(s) incerta(s)", dialog.lbl_status.text())

        dialog._choose_tool(tool("P"))
        self.click(dialog, chess.C6)

        self.assertEqual({19}, dialog.uncertain_squares)
        self.assertIn("1 casa(s) incerta(s)", dialog.lbl_status.text())


class RecordTests(unittest.TestCase):
    """O editor aberto a partir de um registro do projeto."""

    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.book = write_pdf(Path(self._temp.name) / "livro.pdf", [["Diagrama 1"]])

    def record(self, **fields) -> dict:
        values = {
            "pdf_path": str(self.book),
            "page": 1,
            "diagram": 3,
            "fen": PAGE_291,
            "bbox_pdf": [10.0, 10.0, 200.0, 200.0],
            "min_confidence": 0.068,
            "side_source": "default",
        }
        return {**values, **fields}

    def open(self, record: dict) -> PositionEditorDialog:
        dialog = PositionEditorDialog.for_record(record)
        self.addCleanup(dialog.deleteLater)
        return dialog

    def test_the_page_crop_appears_beside_the_board(self):
        dialog = self.open(self.record())

        self.assertFalse(dialog.lbl_crop.isHidden())
        self.assertFalse(dialog.lbl_crop.pixmap().isNull())

    def test_the_reasons_of_the_queue_are_shown_and_the_title_names_the_diagram(self):
        dialog = self.open(self.record())

        self.assertIn("confiança baixa", dialog.lbl_reasons.text())
        self.assertEqual("Revisar diagrama 3", dialog.windowTitle())

    def test_a_record_whose_pdf_is_gone_opens_without_the_crop(self):
        dialog = self.open(self.record(pdf_path=str(self.book) + ".que-nao-existe"))

        self.assertTrue(dialog.lbl_crop.isHidden())
        self.assertEqual(PAGE_291, dialog.reviewed_fen())

    def test_a_record_without_a_rectangle_opens_without_the_crop(self):
        self.assertIsNone(record_crop(self.record(bbox_pdf=None)))

    def test_a_record_pointing_past_the_last_page_opens_without_the_crop(self):
        self.assertIsNone(record_crop(self.record(page=99)))


class StartPositionTests(unittest.TestCase):
    """ "Editar posição inicial...": o mesmo editor, para a partida que está no texto."""

    def setUp(self):
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            self.window = MainWindow()
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.editor_panel.shutdown)
        self.editor = self.window.editor_panel
        self.editor.load_document_text("1. e4 e5 *")
        self.editor.reparse_now()

    def edit(self, fen: str, *, accept: bool = True):
        """A pessoa abre o editor, monta `fen` e confirma (ou desiste, com `accept=False`)."""
        code = QDialog.DialogCode.Accepted if accept else QDialog.DialogCode.Rejected
        with (
            mock.patch.object(PositionEditorDialog, "exec", return_value=code),
            mock.patch.object(PositionEditorDialog, "reviewed_fen", return_value=fen),
        ):
            trigger(self.window, "Editar posição inicial...")

    def test_the_position_the_person_built_becomes_the_header_of_the_game(self):
        self.edit(NO_G1_KNIGHT)

        text = self.editor.document_text()
        self.assertIn(f'[FEN "{NO_G1_KNIGHT}"]', text)
        self.assertIn('[SetUp "1"]', text)
        self.assertIn("1. e4 e5", text)

    def test_one_ctrl_z_undoes_the_change_of_the_initial_position(self):
        before = self.editor.document_text()

        self.edit(NO_G1_KNIGHT)
        self.editor.text_edit.undo()

        self.assertEqual(before, self.editor.document_text())

    def test_giving_up_in_the_editor_leaves_the_text_alone(self):
        before = self.editor.document_text()

        self.edit(NO_G1_KNIGHT, accept=False)

        self.assertEqual(before, self.editor.document_text())

    def test_the_editor_opens_on_the_position_the_game_already_starts_from(self):
        self.editor.load_document_text('[SetUp "1"]\n[FEN "' + PAGE_291 + '"]\n\n1. Kd6 *\n')
        self.editor.reparse_now()
        seen: list[str] = []

        def refuse(dialog: PositionEditorDialog) -> QDialog.DialogCode:
            """O `exec` entra como função simples: chamada no objeto, ela recebe o diálogo."""
            seen.append(dialog.draft.fen)
            return QDialog.DialogCode.Rejected

        with mock.patch.object(PositionEditorDialog, "exec", refuse):
            trigger(self.window, "Editar posição inicial...")

        self.assertEqual([PAGE_291], seen)

    def test_a_position_the_moves_do_not_come_out_of_is_asked_about_first(self):
        """Nenhum lance e apagado: o aviso existe para a pessoa decidir se vale."""
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No) as asked:
            self.edit(NO_E_PAWN)

        self.assertNotIn("[FEN", self.editor.document_text())
        self.assertIn("passa de 0 para 2 alerta(s) de erro", asked.call_args.args[2])
        self.assertIn("Nenhum lance é apagado", asked.call_args.args[2])
        self.assertEqual("A posição inicial ficou como estava.", self.window.statusBar().currentMessage())

    def test_the_person_can_take_the_position_anyway(self):
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            self.edit(NO_E_PAWN)

        self.assertIn(f'[FEN "{NO_E_PAWN}"]', self.editor.document_text())
        self.assertIn("1. e4 e5", self.editor.document_text())

    def test_a_position_the_moves_still_come_out_of_asks_nothing(self):
        """Tirar o cavalo de g1 nao impede "1. e4 e5": nada a avisar."""
        with mock.patch.object(QMessageBox, "question") as asked:
            self.edit(NO_G1_KNIGHT)

        asked.assert_not_called()
        self.assertIn("1. e4 e5", self.editor.document_text())


if __name__ == "__main__":
    unittest.main()
