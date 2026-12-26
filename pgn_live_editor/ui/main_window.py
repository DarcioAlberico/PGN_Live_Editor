"""A janela principal: monta paineis, controladores e menus e os liga (R-601).

O trabalho mora nos controladores de `ui/controllers`; a janela so compoe.
"""

import sys

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QSplitter,
    QTabWidget,
    QWidget,
)

from ..services.diagram_ocr_worker import AsyncDiagramOcr
from ..services.dictionary_service import DictionaryService
from ..services.engine_service import EngineScanner
from ..services.full_pdf_recognition_worker import AsyncFullPdfRecognition
from ..services.preferences_service import load_preferences
from .chess_panel import ChessPanel
from .controllers.book import BookController
from .controllers.edit_commands import EditCommands
from .controllers.engine import EngineController
from .controllers.export import ExportController
from .controllers.full_pdf import FullPdfController
from .controllers.menus import Menus
from .controllers.pdf_diagram import PdfDiagramController
from .controllers.recovery import RecoveryController
from .controllers.reports import ReportsController
from .controllers.review import ReviewController
from .controllers.session import SessionController
from .controllers.view import ViewSettings
from .editor_panel import EditorPanel
from .games_panel import GamesPanel
from .issues_panel import IssuesPanel
from .pdf_panel import PdfPanel
from .qt_helpers import single_shot
from .review_panel import ReviewPanel


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.resize(1280, 860)

        preferences = load_preferences()
        self.dictionary_service = DictionaryService()
        self.engine_scanner = EngineScanner(self)
        self.diagram_ocr = AsyncDiagramOcr(self)
        self.full_pdf_recognition = AsyncFullPdfRecognition(self)

        self._build_panels()
        self._build_controllers(preferences)
        self.menus = Menus(self, self.session)
        self.menus.build()
        self.recent_menu = self.menus.recent_menu
        self.action_review_mode = self.menus.action_review_mode
        self._connect_panels()
        self._connect_session()

        self.view.preferences_applied.connect(self.engine.apply_preferences)
        self.view.apply_preferences()
        self.view.restore_layout()
        self.session.update_window_title()
        # Com dono: uma janela ja destruida nao pode abrir dialogo de
        # recuperacao. Ver `qt_helpers.single_shot`.
        single_shot(self, 0, self.recovery_controller.offer_session_recovery)

    def _build_panels(self) -> None:
        central_widget = QWidget()
        self.setCentralWidget(central_widget)

        main_layout = QHBoxLayout(central_widget)
        main_layout.setContentsMargins(10, 10, 10, 10)

        self.vertical_splitter = QSplitter(Qt.Orientation.Vertical)
        main_layout.addWidget(self.vertical_splitter)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.vertical_splitter.addWidget(self.splitter)

        self.games_panel = GamesPanel()
        self.pdf_panel = PdfPanel()
        self.editor_panel = EditorPanel()
        self.chess_panel = ChessPanel()

        self.splitter.addWidget(self.games_panel)
        self.splitter.addWidget(self.pdf_panel)
        self.splitter.addWidget(self.editor_panel)
        self.splitter.addWidget(self.chess_panel)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 2)
        self.splitter.setStretchFactor(2, 3)
        self.splitter.setStretchFactor(3, 3)
        self.splitter.setSizes([210, 420, 560, 500])
        # Um livro de uma partida so nao precisa de lista de partidas, e quem
        # nao tem o PDF a mao nao precisa do painel dele ocupando a tela.
        self.games_panel.setVisible(False)
        self.pdf_panel.setVisible(False)

        self.issues_panel = IssuesPanel()
        self.review_panel = ReviewPanel()
        self.review_tabs = QTabWidget()
        self.review_tabs.addTab(self.issues_panel, "Alertas")
        self.review_tabs.addTab(self.review_panel, "Fila de reconhecimento")
        self.vertical_splitter.addWidget(self.review_tabs)
        self.vertical_splitter.setStretchFactor(0, 4)
        self.vertical_splitter.setStretchFactor(1, 1)
        self.vertical_splitter.setSizes([640, 180])

        self.lbl_touched = QLabel("")
        self.statusBar().addPermanentWidget(self.lbl_touched)
        self.lbl_book = QLabel("")
        self.statusBar().addPermanentWidget(self.lbl_book)
        self.lbl_autosave = QLabel("")
        self.statusBar().addPermanentWidget(self.lbl_autosave)

    def _build_controllers(self, preferences) -> None:
        self.session = SessionController(self, self.dictionary_service)
        self.recovery = self.session.recovery
        self.recovery_controller = RecoveryController(self, self.session)
        self.view = ViewSettings(self, self.session, self.dictionary_service, preferences)
        self.engine = EngineController(self, self.session)
        self.review = ReviewController(self, self.session, self.dictionary_service)
        self.book = BookController(self, self.session, self.review)
        self.diagrams = PdfDiagramController(self, self.session)
        self.full_pdf = FullPdfController(self, self.session)
        self.edits = EditCommands(self, self.session)
        self.exports = ExportController(self, self.session)
        self.reports = ReportsController(self, self.session)
        self.pdf_panel.dialog_directory = self.session.dialog_directory

    def _connect_panels(self) -> None:
        # Ligacoes de parsing em tempo real
        self.editor_panel.text_parsed_signal.connect(self.chess_panel.on_game_parsed)
        self.editor_panel.cursor_position_changed_signal.connect(self.chess_panel.on_editor_cursor_moved)
        self.chess_panel.current_move_span_signal.connect(self.editor_panel.set_current_move_span)
        self.chess_panel.move_focused_signal.connect(self.editor_panel.focus_span)
        self.chess_panel.move_insert_requested_signal.connect(self.editor_panel.insert_board_move)
        self.chess_panel.variant_builder.insert_requested_signal.connect(self.editor_panel.insert_text_at_cursor)

        self.editor_panel.text_parsed_signal.connect(self.engine.on_parsed)
        self.editor_panel.text_parsed_signal.connect(self.book.on_parsed)
        self.editor_panel.document_analyzed_signal.connect(self.book.on_document_analyzed)
        self.editor_panel.status_message_signal.connect(self.report)
        self.editor_panel.notation_locale_changed_signal.connect(self.session.on_notation_locale_changed)
        self.editor_panel.notation_locale_changed_signal.connect(self.engine.on_locale_changed)
        self.editor_panel.main_line_locale_changed_signal.connect(self.session.on_main_line_locale_changed)
        self.editor_panel.main_line_locale_changed_signal.connect(self.engine.on_locale_changed)
        self.games_panel.game_selected_signal.connect(self.editor_panel.go_to_segment)
        self.games_panel.completion_toggled_signal.connect(self.book.on_completion_toggled)
        self.games_panel.analyze_book_requested_signal.connect(self.book.analyze_book)
        self.chess_panel.start_fen_requested_signal.connect(self.book.set_start_fen_from_board)
        self.chess_panel.annotations_changed_signal.connect(self.edits.on_annotations_changed)
        self.issues_panel.issue_selected_signal.connect(self.editor_panel.focus_span)
        self.issues_panel.accept_requested_signal.connect(self.review.accept_issue)
        self.issues_panel.ignore_requested_signal.connect(self.review.ignore_issue)
        self.issues_panel.ignore_requested_signal.connect(self.engine.ignore)
        self.issues_panel.learn_requested_signal.connect(self.review.learn_issue)
        self.issues_panel.comment_requested_signal.connect(self.review.comment_issue)
        self.review_panel.record_selected_signal.connect(self.review.focus_record)
        self.review_panel.accept_requested_signal.connect(self.review.accept_records)
        self.review_panel.dismiss_requested_signal.connect(self.review.dismiss_records)
        self.review_panel.restore_requested_signal.connect(self.review.restore_records)
        self.review_panel.comment_requested_signal.connect(self.review.comment_records)
        self.chess_panel.outline_panel.line_selected_signal.connect(self.editor_panel.focus_span)
        self.pdf_panel.text_requested_signal.connect(self.diagrams.insert_from_pdf)
        self.pdf_panel.status_message_signal.connect(self.report)
        self.pdf_panel.book_text_requested_signal.connect(self.diagrams.convert_from_pdf)
        self.pdf_panel.page_changed_signal.connect(self.diagrams.on_page_changed)
        self.pdf_panel.document_opened_signal.connect(self.diagrams.on_pdf_opened)
        self.pdf_panel.diagram_ocr_requested_signal.connect(self.diagrams.read_diagrams)
        self.pdf_panel.full_pdf_recognition_requested_signal.connect(self.full_pdf.recognize)
        self.pdf_panel.full_pdf_recognition_cancel_requested_signal.connect(self.full_pdf.cancel)
        self.pdf_panel.diagram_ocr_cancel_requested_signal.connect(self.diagrams.cancel_reading)
        self.pdf_panel.diagram_review_queue_requested_signal.connect(self.diagrams.review_queue)
        self.pdf_panel.diagram_clicked_signal.connect(self.diagrams.on_diagram_clicked)
        self.diagram_ocr.finished_signal.connect(self.diagrams.on_diagrams_read)
        self.full_pdf_recognition.finished_signal.connect(self.full_pdf.on_recognized)
        self.full_pdf_recognition.failed_signal.connect(self.full_pdf.on_failed)
        self.full_pdf_recognition.progress_signal.connect(self.full_pdf.on_progress)
        self.diagram_ocr.failed_signal.connect(self.diagrams.on_reading_failed)
        self.engine_scanner.finished_signal.connect(self.engine.on_scan_finished)
        self.engine_scanner.failed_signal.connect(self.engine.on_scan_failed)
        self.engine.engine_chosen.connect(self.view.remember_engine_path)

    def _connect_session(self) -> None:
        # O que rodava para o projeto anterior nao tem onde cair no novo.
        self.session.leaving.connect(self.diagrams.forget_request)
        self.session.leaving.connect(self.full_pdf_recognition.cancel)
        self.session.leaving.connect(self.engine.forget_findings)
        self.session.leaving.connect(self.edits.record_undo.forget)
        self.session.switched.connect(self.diagrams.restore_pdf)
        self.session.switched.connect(lambda _project: self.review_panel.reset_filters())
        self.session.recent_changed.connect(self.menus.rebuild_recent)

        self.editor_panel.edited_signal.connect(self.session.retitle_while_typing)
        self.editor_panel.edited_signal.connect(self.recovery_controller.on_edited)

    # ------------------------------------------------------------------
    # Ciclo de vida do projeto
    # ------------------------------------------------------------------

    @property
    def project(self):
        """O projeto aberto -- o da sessao."""
        return self.session.project

    def is_dirty(self) -> bool:
        return self.session.is_dirty()

    # ------------------------------------------------------------------
    # Barra de status
    # ------------------------------------------------------------------

    def report(self, message: str | None, timeout: int = 5000) -> None:
        """Uma mensagem na barra de status; vazia, nada muda."""
        if message:
            self.statusBar().showMessage(message, timeout)

    # ------------------------------------------------------------------
    # Autosave e recuperacao
    # ------------------------------------------------------------------

    def emergency_snapshot(self) -> None:
        """Grava a recuperacao ja: chamado por `crash_safety`."""
        self.recovery_controller.emergency_snapshot()

    def show_unexpected_error(self, summary: str) -> None:
        """Aviso nao modal de erro inesperado: chamado por `crash_safety`."""
        self.recovery_controller.show_unexpected_error(summary)

    def closeEvent(self, event):
        if not self.session.confirm_discard("Sair", "sair"):
            event.ignore()
            return

        self.view.save_layout()
        self.diagram_ocr.shutdown()
        self.full_pdf_recognition.shutdown()
        self.editor_panel.shutdown()
        self.engine_scanner.shutdown()
        self.pdf_panel.shutdown()
        self.recovery.clear()
        event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())
