"""Uma partida por vez: o editor mostra so a partida do cursor, sem cortar o livro."""

import _isolation  # noqa: F401
import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from pgn_live_editor.ui.editor_panel import EditorPanel

GAMES = [f'[Event "Jogo {n}"]\n[White "Branco {n}"]\n\n1. e4 e5 2. Nf3 Nc6 *\n\n' for n in (1, 2, 3)]
BOOK = "".join(GAMES)
CTRL = Qt.KeyboardModifier.ControlModifier

_app = QApplication.instance() or QApplication([])


@pytest.fixture
def panel():
    widget = EditorPanel()
    widget.load_document_text(BOOK)
    widget.set_single_game(True)
    yield widget
    widget.shutdown()
    widget.deleteLater()


def visible_text(panel) -> str:
    block = panel.text_edit.document().firstBlock()
    lines = []
    while block.isValid():
        if block.isVisible():
            lines.append(block.text())
        block = block.next()
    return "\n".join(lines).strip()


def test_shows_only_the_active_game(panel):
    assert visible_text(panel) == GAMES[0].strip()
    assert panel.document_text() == BOOK


def test_next_and_previous_walk_the_games(panel):
    panel.game_bar.btn_next.click()
    assert visible_text(panel) == GAMES[1].strip()
    assert panel.game_bar.label.text().startswith("2 de 3")
    panel.game_bar.btn_previous.click()
    assert visible_text(panel) == GAMES[0].strip()


def test_jumping_to_another_game_takes_the_view_along(panel):
    start = BOOK.index("Nf3", len(GAMES[0]) + len(GAMES[1]))
    panel.focus_span(start, start + 3)
    assert visible_text(panel) == GAMES[2].strip()


def test_turning_off_shows_the_whole_book(panel):
    panel.set_single_game(False)
    assert visible_text(panel) == BOOK.strip()
    assert not panel.text_edit.document().isUndoAvailable()


def test_select_all_and_delete_spare_the_hidden_games(panel):
    panel.go_to_segment(1)
    QTest.keyClick(panel.text_edit, Qt.Key.Key_A, CTRL)
    QTest.keyClick(panel.text_edit, Qt.Key.Key_Delete)
    # A quebra de linha final fica: e o que separa as partidas vizinhas.
    assert panel.document_text() == GAMES[0] + "\n" + GAMES[2]


def test_select_all_from_the_menu_stays_inside_the_game(panel):
    panel.go_to_segment(1)
    panel.text_edit.selectAll()
    assert panel.text_edit.textCursor().selectedText().replace("\u2029", "\n").strip() == GAMES[1].strip()


def test_backspace_and_delete_do_not_cross_the_edges(panel):
    panel.go_to_segment(1)
    QTest.keyClick(panel.text_edit, Qt.Key.Key_Home, CTRL)
    QTest.keyClick(panel.text_edit, Qt.Key.Key_Backspace)
    QTest.keyClick(panel.text_edit, Qt.Key.Key_End, CTRL)
    QTest.keyClick(panel.text_edit, Qt.Key.Key_Delete)
    assert panel.document_text() == BOOK
    assert visible_text(panel) == GAMES[1].strip()


def test_typing_and_undo_keep_the_other_games_hidden(panel):
    panel.go_to_segment(1)
    QTest.keyClick(panel.text_edit, Qt.Key.Key_Return)
    QTest.keyClicks(panel.text_edit, "3. Bb5 ")
    panel.reparse_now()
    assert "Jogo 1" not in visible_text(panel) and "Jogo 3" not in visible_text(panel)
    while panel.text_edit.document().isUndoAvailable():
        panel.text_edit.undo()
    panel.reparse_now()
    assert panel.document_text() == BOOK
    assert "Jogo 1" not in visible_text(panel) or "Jogo 3" not in visible_text(panel)


def test_a_single_game_document_hides_nothing(panel):
    panel.load_document_text(GAMES[0])
    assert visible_text(panel) == GAMES[0].strip()
    assert panel.game_bar.isHidden()
