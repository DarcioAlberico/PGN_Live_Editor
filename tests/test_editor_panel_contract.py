"""O contrato do `EditorPanel` visto de fora (R-602).

Fixado antes de decompor o `editor_panel.py`: cada teste dirige o painel pela
API publica, pelos sinais e pelo `text_edit` -- o que a janela e os
controladores usam --, e confere o que o usuario veria na tela. Nada aqui
depende de como o painel se organiza por dentro.
"""

from __future__ import annotations

import time
import unittest

import _isolation  # noqa: F401
import chess
from PyQt6.QtCore import QLocale, QMimeData, QPoint, Qt
from PyQt6.QtGui import QFont, QTextCharFormat
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QDialog, QPushButton

from pgn_live_editor.core.text_ops import OperationResult, TextEdit
from pgn_live_editor.ui.editor_panel import EditorPanel
from pgn_live_editor.ui.theme import color_for_depth, palette_of

_app = QApplication.instance() or QApplication([])

BOOK = '[Event "A"]\n\n1. e4 e5 2. Nf3 *\n\n[Event "B"]\n\n1. d4 d5 *\n'
BOLD, NORMAL = QFont.Weight.Bold.value, QFont.Weight.Normal.value


def wait_until(condition, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        _app.processEvents()
        if condition():
            return True
        time.sleep(0.005)
    return condition()


def painted_format(panel: EditorPanel, position: int) -> QTextCharFormat | None:
    """O formato com que o realce pintou o caractere em `position`, se pintou."""
    block = panel.text_edit.document().findBlock(position)
    offset = position - block.position()
    for painted in block.layout().formats():
        if painted.start <= offset < painted.start + painted.length:
            return painted.format
    return None


def painted_color(panel: EditorPanel, position: int) -> str | None:
    text_format = painted_format(panel, position)
    if text_format is None or text_format.foreground().style() == Qt.BrushStyle.NoBrush:
        return None
    return text_format.foreground().color().name()


def marked_spans(panel: EditorPanel) -> list[tuple[int, int, str]]:
    """As marcas de fundo do editor: lance corrente e par de delimitadores."""
    return [
        (mark.cursor.selectionStart(), mark.cursor.selectionEnd(), mark.format.background().color().name())
        for mark in panel.text_edit.extraSelections()
    ]


class PanelTestCase(unittest.TestCase):
    def setUp(self):
        self.panel = EditorPanel()
        self.addCleanup(self.panel.deleteLater)
        self.addCleanup(self.panel.shutdown)

    def place(self, position: int) -> None:
        cursor = self.panel.text_edit.textCursor()
        cursor.setPosition(position)
        self.panel.text_edit.setTextCursor(cursor)

    def sans(self, ast=None) -> list[str]:
        return [move.display_san for move in (ast or self.panel.current_ast).moves]


class LoadingTests(PanelTestCase):
    def test_loading_is_not_an_edit_and_starts_a_clean_history(self):
        edits: list[None] = []
        self.panel.edited_signal.connect(lambda: edits.append(None))

        self.panel.load_document_text("1. e4 e5 2. Nf3", cursor_position=5)

        self.assertEqual([], edits)
        self.assertEqual(5, self.panel.cursor_position())
        self.assertFalse(self.panel.text_edit.document().isUndoAvailable())
        self.assertFalse(self.panel.text_edit.document().isModified())
        self.assertEqual(["e4", "e5", "Nf3"], self.sans())

    def test_the_cursor_is_kept_inside_the_text(self):
        self.panel.load_document_text("1. d4", cursor_position=99)

        self.assertEqual(len("1. d4"), self.panel.cursor_position())

    def test_loading_announces_the_analysis_and_the_game(self):
        analysed, parsed = [], []
        self.panel.document_analyzed_signal.connect(analysed.append)
        self.panel.text_parsed_signal.connect(parsed.append)

        self.panel.load_document_text("1. e4 e5")

        self.assertEqual(["1. e4 e5"], [analysis.raw_text for analysis in analysed])
        self.assertEqual([["e4", "e5"]], [self.sans(ast) for ast in parsed])


class DocumentTextTests(PanelTestCase):
    """`document_text()` e sempre o texto que esta na tela.

    O painel guarda a copia do documento entre duas edicoes (num livro de 1 MB
    cada copia custa ~4 ms na thread da interface), e e esse cache que estes
    testes cercam: o que for guardado tem de valer.
    """

    def test_the_text_follows_a_replacement_of_the_same_length(self):
        self.panel.load_document_text("1. e4 e5")
        self.assertEqual("1. e4 e5", self.panel.document_text())

        cursor = self.panel.text_edit.textCursor()
        cursor.setPosition(3)
        cursor.setPosition(5, cursor.MoveMode.KeepAnchor)
        cursor.insertText("d4")

        self.assertEqual("1. d4 e5", self.panel.document_text())

    def test_the_text_follows_an_undo(self):
        self.panel.load_document_text("1. e4 e5", cursor_position=len("1. e4 e5"))
        self.panel.text_edit.textCursor().insertText(" 2. Nf3")
        self.assertEqual("1. e4 e5 2. Nf3", self.panel.document_text())

        self.panel.text_edit.undo()

        self.assertEqual("1. e4 e5", self.panel.document_text())

    def test_repainting_the_highlight_does_not_change_the_text(self):
        """Repintar faz o Qt avisar `textChanged` sem mudar caractere nenhum."""
        self.panel.load_document_text(BOOK)

        self.panel.set_theme("claro")

        self.assertEqual(BOOK, self.panel.document_text())
        self.assertEqual(BOOK, self.panel.text_edit.toPlainText())


class AnalysisBindingTests(PanelTestCase):
    def test_typing_is_one_edit_per_key_and_the_analysis_follows(self):
        self.panel.load_document_text("1. e4 e5 2. Nf3")
        self.place(len("1. e4 e5 2. Nf3"))
        edits: list[None] = []
        analysed, parsed = [], []
        self.panel.edited_signal.connect(lambda: edits.append(None))
        self.panel.document_analyzed_signal.connect(analysed.append)
        self.panel.text_parsed_signal.connect(parsed.append)

        QTest.keyClicks(self.panel.text_edit, " Nc6")

        self.assertEqual(4, len(edits))
        self.assertEqual([], analysed, "a analise espera a digitacao parar")
        self.assertTrue(wait_until(lambda: bool(analysed) and analysed[-1].raw_text == self.panel.document_text()))
        self.assertEqual(["e4", "e5", "Nf3", "Nc6"], self.sans())
        self.assertEqual(["e4", "e5", "Nf3", "Nc6"], self.sans(parsed[-1]))

    def test_a_result_for_another_text_is_dropped(self):
        self.panel.load_document_text("1. e4 e5")
        analysed = []
        self.panel.document_analyzed_signal.connect(analysed.append)

        stale = self.panel.async_parser.pipeline.analyze("1. d4 d5", 0)
        self.panel.async_parser.analysis_ready_signal.emit(stale)

        self.assertEqual([], analysed)
        self.assertEqual(["e4", "e5"], self.sans())

        current = self.panel.async_parser.pipeline.analyze("1. e4 e5", 0)
        self.panel.async_parser.analysis_ready_signal.emit(current)

        self.assertEqual([current], analysed)

    def test_reanalysing_the_same_game_does_not_announce_a_new_game(self):
        self.panel.load_document_text(BOOK)
        analysed, parsed = [], []
        self.panel.document_analyzed_signal.connect(analysed.append)
        self.panel.text_parsed_signal.connect(parsed.append)

        tree = self.panel.reparse_now()

        self.assertIs(self.panel.current_ast, tree)
        self.assertEqual(1, len(analysed))
        self.assertEqual([], parsed)

    def test_a_gesture_sees_the_text_typed_inside_the_debounce(self):
        self.panel.load_document_text("1. e4 e5")
        self.place(len("1. e4 e5"))
        self.panel.text_edit.textCursor().insertText(" 2. Nf3")
        self.assertNotEqual(self.panel.document_text(), self.panel.analysis.raw_text)

        self.panel.ensure_current_analysis()

        self.assertEqual(self.panel.document_text(), self.panel.analysis.raw_text)
        self.assertEqual(["e4", "e5", "Nf3"], self.sans())

    def test_the_whole_book_is_analysed_once_per_text(self):
        self.panel.load_document_text(BOOK)

        first = self.panel.analyze_whole_book()

        self.assertEqual([["e4", "e5", "Nf3"], ["d4", "d5"]], [self.sans(game.ast) for game in first])
        self.assertIs(first, self.panel.analyze_whole_book())
        self.panel.replace_span(BOOK.index("d5"), BOOK.index("d5") + 2, "Nf6")
        self.assertEqual(["d4", "Nf6"], self.sans(self.panel.analyze_whole_book()[1].ast))

    def test_a_new_language_reanalyses_the_text(self):
        self.panel.load_document_text("1. e4 e5 2. Sf3")
        self.assertFalse(self.panel.current_ast.moves[2].is_valid)

        self.panel.configure_recognition("de", {}, [])

        self.assertEqual("de", self.panel.notation_locale)
        self.assertEqual(["e4", "e5", "Nf3"], self.sans())

    def test_the_notation_language_does_not_take_over_the_qt_locale(self):
        # Com a notacao morando em `locale`, o mypy recusava o override do
        # `QWidget` e `painel.locale()` levantava `TypeError: 'str' object is
        # not callable` em vez de devolver o `QLocale`.
        self.panel.configure_recognition("de", {}, [])

        self.assertEqual("de", self.panel.notation_locale)
        self.assertIsInstance(self.panel.locale(), QLocale)


class CursorTests(PanelTestCase):
    def test_entering_another_game_follows_it(self):
        self.panel.load_document_text(BOOK)
        parsed, positions = [], []
        self.panel.text_parsed_signal.connect(parsed.append)
        self.panel.cursor_position_changed_signal.connect(positions.append)

        target = BOOK.index("d4")
        self.place(target)

        self.assertEqual(1, self.panel.analysis.active_index)
        self.assertEqual([["d4", "d5"]], [self.sans(ast) for ast in parsed])
        self.assertEqual([target], positions)
        self.assertEqual(BOOK.index("1. d4"), self.panel.active_segment().raw_offset)

    def test_typing_announces_the_cursor_only_when_the_analysis_matches_the_text(self):
        """Dentro do debounce os offsets da analise sao os de antes das teclas (U-05).

        Anunciar o cursor ali levava quem escuta -- o tabuleiro e a previa --
        a procurar o lance do cursor numa analise velha, e a mostrar um lance
        que o cursor nunca visitou.
        """
        text = "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6"
        self.panel.load_document_text(text)
        self.place(text.index("Nc6") + len("Nc6"))
        # De cada anuncio, a posicao e se a analise na tela era a do texto.
        announced: list[tuple[int, bool]] = []
        self.panel.cursor_position_changed_signal.connect(
            lambda position: announced.append((position, self.panel.analysis.raw_text == self.panel.document_text()))
        )

        for char in "!? Bd6":
            self.panel.text_edit.textCursor().insertText(char)

        self.assertEqual([], announced)

        self.assertTrue(wait_until(lambda: bool(announced)))
        self.assertEqual([(self.panel.cursor_position(), True)], announced)

    def test_focus_span_selects_the_move_and_announces_it_once(self):
        self.panel.load_document_text("1. e4 e5 2. Nf3 Nc6")
        positions = []
        self.panel.cursor_position_changed_signal.connect(positions.append)
        start = self.panel.document_text().index("Nf3")

        self.panel.focus_span(start, start + 3)

        cursor = self.panel.text_edit.textCursor()
        self.assertEqual((start, start + 3), (cursor.selectionStart(), cursor.selectionEnd()))
        self.assertEqual([start + 3], positions)
        current = palette_of(self.panel.theme)["current_move"]
        self.assertIn((start, start + 3, current), marked_spans(self.panel))

    def test_focus_span_ignores_a_span_that_does_not_exist(self):
        self.panel.load_document_text("1. e4 e5")
        positions = []
        self.panel.cursor_position_changed_signal.connect(positions.append)

        self.panel.focus_span(-1, 3)

        self.assertEqual([], positions)
        self.assertFalse(self.panel.text_edit.textCursor().hasSelection())

    def test_go_to_segment_puts_the_cursor_at_the_start_of_the_moves(self):
        self.panel.load_document_text(BOOK)

        self.panel.go_to_segment(1)

        self.assertEqual(BOOK.index("1. d4"), self.panel.cursor_position())
        self.assertEqual(1, self.panel.analysis.active_index)
        self.panel.go_to_segment(7)
        self.assertEqual(BOOK.index("1. d4"), self.panel.cursor_position())

    def test_the_board_and_the_move_at_the_cursor(self):
        text = "1. e4 e5 2. Nf3 Nc6"
        self.panel.load_document_text(text)
        self.place(text.index("Nf3") + 1)

        expected = chess.Board()
        for san in ("e4", "e5", "Nf3"):
            expected.push_san(san)
        self.assertEqual("Nf3", self.panel.move_at_cursor().display_san)
        self.assertEqual(expected.fen(), self.panel.board_at_cursor().fen())
        self.assertEqual(
            sorted(expected.san(move) for move in expected.legal_moves)[:5], self.panel.legal_move_suggestions(5)
        )

    def test_no_board_after_an_illegal_move(self):
        self.panel.load_document_text("1. e4 e5 2. Rxa8 Nc6")
        self.place(len("1. e4 e5 2. Rxa8 Nc6"))

        self.assertIsNone(self.panel.board_at_cursor())
        self.assertEqual([], self.panel.legal_move_suggestions())

    def test_a_pasted_line_is_renumbered_from_the_cursor(self):
        self.panel.load_document_text("1. e4 e5 2. Nf3 Nc6 ")
        self.place(len("1. e4 e5 2. Nf3 Nc6 "))
        source = QMimeData()
        source.setText("7. Bb5 a6")

        self.panel.text_edit.insertFromMimeData(source)

        self.assertEqual("1. e4 e5 2. Nf3 Nc6 3. Bb5 a6", self.panel.document_text())

    def test_a_pasted_block_is_left_as_it_came(self):
        self.panel.load_document_text("1. e4 e5 ")
        self.place(len("1. e4 e5 "))
        source = QMimeData()
        source.setText("7. Bb5\na6")

        self.panel.text_edit.insertFromMimeData(source)

        self.assertEqual("1. e4 e5 7. Bb5\na6", self.panel.document_text())


class EditOperationTests(PanelTestCase):
    TEXT = "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6"

    def test_every_edit_of_an_operation_is_one_undo_step(self):
        """O sincronismo dos blocos de diagrama chega assim: varias trocas, uma mensagem vazia."""
        self.panel.load_document_text(self.TEXT)
        end = len(self.TEXT)
        edits = [TextEdit(12, 15, "Nc3"), TextEdit(3, 5, "d4"), TextEdit(end, end, " *")]

        message = self.panel.apply_operation(OperationResult(edits))

        self.assertEqual("", message)
        self.assertEqual("1. d4 e5 2. Nc3 Nc6 3. Bb5 a6 *", self.panel.document_text())
        self.assertEqual(self.panel.document_text(), self.panel.analysis.raw_text)
        self.assertEqual("d4", self.sans()[0])
        self.panel.text_edit.undo()
        self.assertEqual(self.TEXT, self.panel.document_text())

    def test_an_operation_can_leave_a_selection(self):
        self.panel.load_document_text(self.TEXT)

        message = self.panel.apply_operation(OperationResult([TextEdit(3, 5, "d4")], "feito", 3, 5))

        cursor = self.panel.text_edit.textCursor()
        self.assertEqual("feito", message)
        self.assertEqual((3, 5), (cursor.selectionStart(), cursor.selectionEnd()))

    def test_an_empty_operation_only_reports(self):
        self.panel.load_document_text(self.TEXT)

        self.assertEqual("nada a fazer", self.panel.apply_operation(OperationResult([], "nada a fazer")))
        self.assertEqual(self.TEXT, self.panel.document_text())
        self.assertFalse(self.panel.text_edit.document().isUndoAvailable())

    def test_insert_text_at_leaves_the_cursor_after_it(self):
        self.panel.load_document_text("1. e4 e5")

        self.panel.insert_text_at(5, "!")

        self.assertEqual("1. e4! e5", self.panel.document_text())
        self.assertEqual(6, self.panel.cursor_position())
        self.assertEqual(self.panel.document_text(), self.panel.analysis.raw_text)

    def test_a_board_move_is_written_with_its_number(self):
        self.panel.load_document_text("1. e4 e5 ")
        self.place(len("1. e4 e5 "))

        self.panel.insert_board_move("Nf3", True, 2)

        self.assertEqual("1. e4 e5 2. Nf3", self.panel.document_text())
        self.assertEqual(["e4", "e5", "Nf3"], self.sans())

    def test_a_reference_follows_the_text_typed_before_it(self):
        self.panel.load_document_text(self.TEXT)
        ref = self.panel.span_ref(3, 5)
        self.panel.text_edit.textCursor().insertText("{nota} ")

        self.assertTrue(self.panel.wrap_ref_as_comment(ref))

        self.assertEqual("{nota} 1. {e4} e5 2. Nf3 Nc6 3. Bb5 a6", self.panel.document_text())

    def test_a_reference_whose_text_changed_is_not_edited(self):
        self.panel.load_document_text(self.TEXT)
        ref = self.panel.span_ref(3, 5)
        self.place(4)
        self.panel.text_edit.textCursor().insertText("x")
        typed = self.panel.document_text()

        self.assertFalse(self.panel.replace_ref(ref, "d4"))
        self.assertFalse(self.panel.wrap_ref_as_comment(ref))
        self.assertEqual(typed, self.panel.document_text())

    def test_replace_ref_edits_the_located_span(self):
        self.panel.load_document_text(self.TEXT)

        self.assertTrue(self.panel.replace_ref(self.panel.span_ref(3, 5), "d4"))

        self.assertEqual("1. d4 e5 2. Nf3 Nc6 3. Bb5 a6", self.panel.document_text())


class HighlightingTests(PanelTestCase):
    TEXT = "1. e4 e5 (1... c5 2. Nf3) 2. Nf3 Kxe5 *"

    def load(self) -> None:
        self.panel.configure_recognition("en", {}, [])
        self.panel.load_document_text(self.TEXT)

    def test_moves_take_the_colour_of_their_depth_and_delimiters_of_their_nesting(self):
        self.load()
        theme = self.panel.theme

        self.assertEqual(color_for_depth(theme, 0), painted_color(self.panel, self.TEXT.index("e4")))
        self.assertEqual(color_for_depth(theme, 1), painted_color(self.panel, self.TEXT.index("c5")))
        self.assertEqual(color_for_depth(theme, 0), painted_color(self.panel, self.TEXT.index("(")))
        self.assertEqual(color_for_depth(theme, 0), painted_color(self.panel, self.TEXT.index(")")))
        self.assertIsNone(painted_format(self.panel, self.TEXT.index("*")))
        self.assertEqual(BOLD, painted_format(self.panel, self.TEXT.index("e4")).fontWeight())
        self.assertEqual(NORMAL, painted_format(self.panel, self.TEXT.index("c5")).fontWeight())

    def test_an_illegal_move_is_painted_as_an_error(self):
        self.load()

        painted = painted_format(self.panel, self.TEXT.index("Kxe5"))

        self.assertEqual(palette_of(self.panel.theme)["error_text"], painted.foreground().color().name())
        self.assertEqual(QTextCharFormat.UnderlineStyle.WaveUnderline, painted.underlineStyle())
        self.assertEqual(BOLD, painted.fontWeight())

    def test_a_doubtful_correction_is_dotted_and_only_the_main_line_is_bold(self):
        """`Bh5` vira `Bb5`, mas mudar a casa e duvidoso: pede conferencia."""
        text = "1. e4 e5 2. Nf3 Nc6 3. Bh5 (3. Bh5) (3. Qxh8) *"
        self.panel.configure_recognition("en", {}, [])
        self.panel.load_document_text(text)
        colors = palette_of(self.panel.theme)

        main_line = painted_format(self.panel, text.index("Bh5"))
        variation = painted_format(self.panel, text.index("(3. Bh5") + len("(3. "))
        variation_error = painted_format(self.panel, text.index("Qxh8"))

        for painted in (main_line, variation):
            self.assertEqual(colors["review"], painted.foreground().color().name())
            self.assertEqual(QTextCharFormat.UnderlineStyle.DotLine, painted.underlineStyle())
        self.assertEqual(colors["error_text"], variation_error.foreground().color().name())
        self.assertEqual(QTextCharFormat.UnderlineStyle.WaveUnderline, variation_error.underlineStyle())
        self.assertEqual(
            [BOLD, NORMAL, NORMAL], [painted.fontWeight() for painted in (main_line, variation, variation_error)]
        )

    def test_changing_the_theme_repaints(self):
        self.load()

        self.panel.set_theme("claro")

        self.assertEqual("claro", self.panel.theme)
        self.assertEqual(color_for_depth("claro", 0), painted_color(self.panel, self.TEXT.index("e4")))

    def test_review_mode_dims_what_was_only_confirmed(self):
        self.load()

        self.panel.set_review_mode(True)

        dimmed = palette_of(self.panel.theme)["confirmed_dimmed"]
        self.assertTrue(self.panel.review_mode)
        self.assertEqual(dimmed, painted_color(self.panel, self.TEXT.index("e4")))
        self.assertEqual(dimmed, painted_color(self.panel, self.TEXT.index("c5")))
        self.panel.set_review_mode(False)
        self.assertEqual(color_for_depth(self.panel.theme, 0), painted_color(self.panel, self.TEXT.index("e4")))

    def test_the_current_move_and_the_delimiter_pair_at_the_cursor_are_marked(self):
        self.load()
        opening, closing = self.TEXT.index("("), self.TEXT.index(")")
        self.place(opening)

        self.panel.set_current_move_span(3, 5)

        current = palette_of(self.panel.theme)["current_move"]
        self.assertEqual(
            [(3, 5, current), (opening, opening + 1, current), (closing, closing + 1, current)],
            marked_spans(self.panel),
        )
        self.panel.set_current_move_span(None, None)
        self.assertEqual([(opening, opening + 1, current), (closing, closing + 1, current)], marked_spans(self.panel))

    def test_delimiters_of_a_later_game_are_coloured_and_paired_where_they_are(self):
        text = '[Event "A"]\n\n1. e4 e5 *\n\n[Event "B"]\n\n1. d4 (1. c4 (1. Nf3) e5) {nota} d5 *\n'
        self.panel.configure_recognition("en", {}, [])
        self.panel.load_document_text(text)
        outer, inner = text.index("(1. c4"), text.index("(1. Nf3")
        inner_close = text.index(")", inner)
        outer_close = text.index(")", inner_close + 1)
        brace, brace_close = text.index("{nota}"), text.index("{nota}") + len("{nota")
        theme = self.panel.theme

        self.assertEqual(color_for_depth(theme, 0), painted_color(self.panel, outer))
        self.assertEqual(color_for_depth(theme, 1), painted_color(self.panel, inner))
        self.assertEqual(color_for_depth(theme, 1), painted_color(self.panel, inner_close))
        self.assertEqual(color_for_depth(theme, 0), painted_color(self.panel, outer_close))
        self.assertEqual(color_for_depth(theme, 0), painted_color(self.panel, brace))

        current = palette_of(theme)["current_move"]
        self.place(inner)
        self.panel.set_current_move_span(None, None)
        self.assertEqual(
            [(inner, inner + 1, current), (inner_close, inner_close + 1, current)], marked_spans(self.panel)
        )
        self.place(brace_close + 1)
        self.panel.set_current_move_span(None, None)
        self.assertEqual(
            [(brace_close, brace_close + 1, current), (brace, brace + 1, current)], marked_spans(self.panel)
        )

    def test_touch_counts_come_from_the_whole_document(self):
        self.load()

        self.assertEqual(
            {"confirmado": 5, "corrigido": 0, "por_conferir": 0, "nao_entendido": 1}, self.panel.touch_counts()
        )


class BigDocumentHighlightingTests(PanelTestCase):
    """Fase 18: num livro grande o realce cobre so as partidas perto da tela e acompanha a rolagem."""

    GAME = "1. e4 {" + "prosa " * 40 + "} e5 2. Nf3 Nc6 *"

    def setUp(self):
        super().setUp()
        games = [f'[Event "Partida {n}"]\n\n{self.GAME}\n\n' for n in range(1000)]
        self.text = "".join(games)
        # O `e4` da primeira e da ultima partida.
        self.first_move = self.text.index("1. e4") + 3
        self.last_move = self.text.rindex("1. e4") + 3
        self.assertGreater(len(self.text), 250_000)
        self.panel.resize(800, 600)
        self.panel.show()
        self.panel.configure_recognition("en", {}, [])
        self.panel.load_document_text(self.text)
        self.panel.analyze_whole_book()

    def test_only_the_games_near_the_screen_are_painted(self):
        self.assertIsNotNone(painted_color(self.panel, self.first_move))
        self.assertIsNone(painted_color(self.panel, self.last_move))

    def test_the_painting_follows_the_scroll(self):
        scrollbar = self.panel.text_edit.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

        self.assertTrue(wait_until(lambda: painted_color(self.panel, self.last_move) is not None))
        self.assertIsNone(painted_color(self.panel, self.first_move))

    def test_a_screenful_of_scrolling_lands_on_text_that_is_already_painted(self):
        """A folga da janela existe para isto: rolar nao pode mostrar texto sem cor.

        Sem esperar nada depois de rolar -- o que o usuario ve e o que ja estava
        pintado quando a tela mudou.
        """
        text_edit = self.panel.text_edit
        scrollbar = text_edit.verticalScrollBar()

        # `pageStep` e uma tela, na unidade da barra (linhas, nao pixels).
        scrollbar.setValue(scrollbar.value() + scrollbar.pageStep())

        top = text_edit.cursorForPosition(QPoint(0, 0)).position()
        move = self.text.index("1. e4", top) + 3
        self.assertIsNotNone(painted_color(self.panel, move), "o texto que entrou na tela veio sem cor")


class SymbolTests(PanelTestCase):
    def test_a_palette_button_inserts_its_symbol_at_the_cursor(self):
        self.panel.load_document_text("1. e4 e5")
        self.place(len("1. e4"))

        self.panel.open_symbol_palette()
        palettes = self.panel.findChildren(QDialog)
        self.assertEqual(1, len(palettes))
        self.assertTrue(palettes[0].isVisible())
        button = next(b for b in palettes[0].findChildren(QPushButton) if b.text().split("\n")[0] == "!!")
        button.click()

        self.assertEqual("1. e4!! e5", self.panel.document_text())

    def test_the_symbol_bar_inserts_at_the_cursor(self):
        self.panel.load_document_text("1. e4 e5")
        self.place(len("1. e4"))

        self.panel.nag_bar.symbol_requested_signal.emit("!?")

        self.assertEqual("1. e4!? e5", self.panel.document_text())


if __name__ == "__main__":
    unittest.main()
