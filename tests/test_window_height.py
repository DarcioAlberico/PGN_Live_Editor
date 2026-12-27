"""A janela cabe na tela: o Construtor de Variantes rola em vez de empurrar a altura."""

from __future__ import annotations

import os
import unittest

import _isolation  # noqa: F401

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QPoint  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from pgn_live_editor.ui.main_window import MainWindow  # noqa: E402

_app = QApplication.instance() or QApplication([])

#: Tela de 1080 linhas menos a barra de tarefas (48) e a barra de titulo (31).
FULL_HD_CLIENT_HEIGHT = 1001


class WindowHeightTests(unittest.TestCase):
    def setUp(self) -> None:
        self.window = MainWindow()
        self.addCleanup(self.window.deleteLater)
        self.window.show()
        self.window.resize(1600, FULL_HD_CLIENT_HEIGHT)
        self._settle()

    def _settle(self) -> None:
        for _ in range(5):
            _app.processEvents()

    def test_window_fits_a_full_hd_screen(self):
        self.assertLessEqual(self.window.minimumSizeHint().height(), FULL_HD_CLIENT_HEIGHT)
        self.assertEqual(self.window.height(), FULL_HD_CLIENT_HEIGHT)

    def test_no_panel_is_squeezed_below_its_minimum(self):
        chess_panel = self.window.chess_panel
        builder = chess_panel.variant_builder

        self.assertGreaterEqual(chess_panel.board_view.height(), chess_panel.board_view.minimumHeight())
        self.assertGreaterEqual(builder.height(), builder.minimumSizeHint().height())
        self.assertGreater(self.window.review_tabs.height(), 0)

    def test_scrolling_reaches_the_end_of_the_builder(self):
        scroll = self.window.chess_panel.variant_builder_scroll
        status = self.window.chess_panel.variant_builder.lbl_status
        self.assertGreater(scroll.verticalScrollBar().maximum(), 0)

        scroll.verticalScrollBar().setValue(scroll.verticalScrollBar().maximum())
        self._settle()

        viewport = scroll.viewport()
        bottom = status.mapTo(viewport, QPoint(0, status.height())).y()
        self.assertLessEqual(bottom, viewport.height())

    def test_builder_is_not_cut_sideways(self):
        scroll = self.window.chess_panel.variant_builder_scroll
        self.assertEqual(scroll.horizontalScrollBar().maximum(), 0)


if __name__ == "__main__":
    unittest.main()
