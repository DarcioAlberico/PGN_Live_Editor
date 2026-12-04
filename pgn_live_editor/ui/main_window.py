import sys

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QAction, QKeySequence
from PyQt6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QSplitter,
    QTabWidget,
    QWidget,
)

from ..services.clipboard_service import COPY_FORMATS
from ..services.diagram_ocr_worker import AsyncDiagramOcr
from ..services.dictionary_service import DictionaryService
from ..services.engine_service import EngineScanner
from ..services.full_pdf_recognition_worker import AsyncFullPdfRecognition
from ..services.preferences_service import load_preferences
from ..services.project_service import load_recent_files
from .chess_panel import ChessPanel
from .controllers.book import BookController
from .controllers.edit_commands import EditCommands
from .controllers.engine import EngineController
from .controllers.export import ExportController
from .controllers.full_pdf import FullPdfController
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
        self.dictionary_service = DictionaryService(locale=preferences.effective_dictionary_locale)
        self.engine_scanner = EngineScanner(self)
        self.diagram_ocr = AsyncDiagramOcr(self)
        self.full_pdf_recognition = AsyncFullPdfRecognition(self)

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

        self.session = SessionController(self, self.dictionary_service)
        self.recovery = self.session.recovery
        self.recovery_controller = RecoveryController(self, self.session)
        self.view = ViewSettings(self, self.session, self.dictionary_service, preferences)
        self.engine = EngineController(self, self.session)
        self.review = ReviewController(self, self.session, self.dictionary_service)
        self.book = BookController(self, self.session, self.review)
        self.diagrams = PdfDiagramController(self, self.session)
        self.full_pdf = FullPdfController(self, self.session)
        self.edits = EditCommands(self)
        self.exports = ExportController(self, self.session)
        self.reports = ReportsController(self, self.session)
        self.pdf_panel.dialog_directory = self.session.dialog_directory

        self._build_menu()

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
        self.review_panel.reject_rule_requested_signal.connect(self.review.reject_rule)
        self.review_panel.comment_requested_signal.connect(self.review.comment_records)
        self.chess_panel.outline_panel.line_selected_signal.connect(self.editor_panel.focus_span)
        self.pdf_panel.text_requested_signal.connect(self.diagrams.insert_from_pdf)
        self.pdf_panel.range_status_signal.connect(self.report)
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

        # O que rodava para o projeto anterior nao tem onde cair no novo.
        self.session.leaving.connect(self.diagrams.forget_request)
        self.session.leaving.connect(self.full_pdf_recognition.cancel)
        self.session.leaving.connect(self.engine.forget_findings)
        self.session.switched.connect(self.diagrams.restore_pdf)
        self.session.recent_changed.connect(self._rebuild_recent_menu)

        self.editor_panel.edited_signal.connect(self.session.retitle_while_typing)
        self.editor_panel.edited_signal.connect(self.recovery_controller.on_edited)

        self.view.preferences_applied.connect(self.engine.apply_preferences)
        self.view.apply_preferences()
        self.view.restore_layout()
        self.session.update_window_title()
        # Com dono: uma janela ja destruida nao pode abrir dialogo de
        # recuperacao. Ver `qt_helpers.single_shot`.
        single_shot(self, 0, self.recovery_controller.offer_session_recovery)

    # ------------------------------------------------------------------
    # Menu
    # ------------------------------------------------------------------

    def _build_menu(self):
        file_menu = self.menuBar().addMenu("&Arquivo")

        session = self.session
        self._add_action(file_menu, "Novo", QKeySequence.StandardKey.New, session.new_project)
        self._add_action(file_menu, "Abrir projeto...", QKeySequence.StandardKey.Open, session.open_project)

        self.recent_menu = file_menu.addMenu("Abrir recente")
        self._rebuild_recent_menu()

        file_menu.addSeparator()
        self._add_action(file_menu, "Salvar projeto", QKeySequence.StandardKey.Save, session.save_project)
        self._add_action(file_menu, "Salvar projeto como...", QKeySequence.StandardKey.SaveAs, session.save_project_as)

        file_menu.addSeparator()
        self._add_action(file_menu, "Importar PGN ou texto...", "Ctrl+I", session.import_text)
        self._add_action(file_menu, "Exportar esta partida...", "Ctrl+Shift+E", self.exports.export_pgn)
        self._add_action(file_menu, "Exportar o livro num arquivo...", None, self.exports.export_book)
        self._add_action(file_menu, "Exportar uma partida por arquivo...", None, self.exports.export_games_separately)
        self._add_action(file_menu, "Exportar análise em .json...", None, self.exports.export_structural_json)
        self._add_action(file_menu, "Exportar texto normalizado em .txt...", None, self.exports.export_normalized_text)
        self._add_action(file_menu, "Exportar HTML navegável...", None, self.exports.export_html)
        self._add_action(
            file_menu, "Exportar diagrama da posição atual...", "Ctrl+Alt+G", self.exports.export_current_diagram
        )
        self._add_action(file_menu, "Comparar com outro projeto...", None, self.reports.compare_with_project)
        self._add_action(file_menu, "Salvar comparação de projetos...", None, self.reports.save_project_comparison)

        file_menu.addSeparator()
        file_menu.addSeparator()
        self._add_action(file_menu, "Preferências...", "Ctrl+,", self.view.edit_preferences)
        file_menu.addSeparator()
        self._add_action(file_menu, "Sair", QKeySequence.StandardKey.Quit, self.close)

        book_menu = self.menuBar().addMenu("&Partidas")
        book = self.book
        self._add_action(book_menu, "Próxima partida", "Ctrl+Shift+P", lambda: book.step_game(1))
        self._add_action(book_menu, "Partida anterior", "Ctrl+Shift+O", lambda: book.step_game(-1))
        book_menu.addSeparator()
        self._add_action(book_menu, "Cabeçalhos da partida...", "Ctrl+H", book.edit_headers)
        self._add_action(book_menu, "Marcar como concluída", "Ctrl+Shift+D", self.games_panel.toggle_current_completion)
        self._add_action(book_menu, "Analisar o livro inteiro", None, book.analyze_book)
        self._add_action(book_menu, "Relatório de qualidade", None, self.reports.show_quality_report)
        self._add_action(book_menu, "Salvar relatório de qualidade...", None, self.reports.save_quality_report)
        book_menu.addSeparator()
        self._add_action(book_menu, "Usar a posição do tabuleiro como inicial", None, book.set_start_fen_from_board)
        self._add_action(book_menu, "Converter marcadores de diagrama", None, book.normalize_diagrams)
        book_menu.addSeparator()
        self._add_action(book_menu, "Mostrar/ocultar lista de partidas", "F10", book.toggle_games_panel)
        book_menu.addSeparator()
        self._add_action(book_menu, "Abrir o PDF do livro...", None, self.pdf_panel.choose_pdf)
        self._add_action(book_menu, "Ler todos os diagramas da página", "Ctrl+Alt+O", self.diagrams.read_diagrams)
        self._add_action(book_menu, "Reconhecer PDF inteiro", "Ctrl+Alt+Shift+O", self.full_pdf.recognize)
        self._add_action(book_menu, "Fila de revisão de diagramas...", None, self.diagrams.review_queue)
        self._add_action(book_menu, "Mostrar/ocultar o PDF", "F11", self.diagrams.toggle_panel)

        structure_menu = self.menuBar().addMenu("&Estrutura")
        edits, editor = self.edits, self.editor_panel
        for label, shortcut, action in (
            ("Envolver em comentário", "Ctrl+K", editor.action_wrap_comment),
            ("Envolver em variante", "Ctrl+9", editor.action_wrap_variation),
            ("Desenvolver (tirar delimitador)", "Ctrl+Shift+K", editor.action_unwrap),
            ("Parágrafo vira comentário", "Ctrl+Shift+C", editor.action_paragraph_to_comment),
        ):
            self._add_action(structure_menu, label, shortcut, lambda _checked=False, a=action: edits.run(a))
        self._add_action(
            structure_menu, "Editar comentário do lance atual", "Ctrl+Alt+E", lambda: edits.apply(edits.comment_edit)
        )
        structure_menu.addSeparator()
        self._add_action(
            structure_menu, "Colar comentário antes do lance", "Ctrl+Alt+A", lambda: edits.paste_comment(before=True)
        )
        self._add_action(
            structure_menu, "Colar comentário depois do lance", "Ctrl+Alt+D", lambda: edits.paste_comment(before=False)
        )
        structure_menu.addSeparator()
        self._add_action(
            structure_menu,
            "Dispor em árvore de variantes",
            "Ctrl+T",
            lambda: edits.run(editor.action_indent_variations),
        )
        self._add_action(
            structure_menu,
            "Voltar a texto corrido",
            "Ctrl+Shift+T",
            lambda: edits.run(editor.action_flatten_variations),
        )
        structure_menu.addSeparator()
        self._add_action(structure_menu, "Renumerar documento", "Ctrl+R", lambda: edits.run(editor.action_renumber))
        for label, shortcut, op in (
            ("Promover variante", "Ctrl+Shift+Up", edits.promotion),
            ("Rebaixar a linha principal", "Ctrl+Shift+Down", edits.demotion),
            ("Subir a variante", "Alt+Up", lambda: edits.variation_move(-1)),
            ("Descer a variante", "Alt+Down", lambda: edits.variation_move(1)),
            ("Reancorar a variante aqui", "Ctrl+Shift+A", edits.reanchoring),
        ):
            self._add_action(structure_menu, label, shortcut, lambda _checked=False, op=op: edits.apply(op))
        structure_menu.addSeparator()
        self._add_action(structure_menu, "Converter texto de livro...", "Ctrl+Shift+L", edits.convert_book_text)
        self._add_action(structure_menu, "Limpar texto colado...", "Ctrl+Shift+V", edits.clean_paste)
        self._add_action(structure_menu, "Conferir delimitadores", "Ctrl+Shift+B", edits.check_balance)
        # Ctrl+F e o atalho de busca que todo mundo tenta primeiro; Ctrl+Shift+F continua.
        self._add_action(structure_menu, "Buscar no documento...", None, edits.search_document).setShortcuts(
            [QKeySequence("Ctrl+F"), QKeySequence("Ctrl+Shift+F")]
        )
        structure_menu.addSeparator()
        self._add_action(structure_menu, "Árvore do PGN no editor", "F5", edits.toggle_pgn_tree)
        self._add_action(
            structure_menu, "Árvore de variantes (ao lado do tabuleiro)", "F7", self.chess_panel.show_outline
        )
        self._add_action(structure_menu, "Copiar a árvore indentada", None, edits.copy_outline)
        self._add_action(structure_menu, "Mostrar/ocultar o rodapé de símbolos", "F6", edits.toggle_nag_bar)

        copy_menu = self.menuBar().addMenu("&Copiar")
        for copy_format in COPY_FORMATS:
            self._add_action(
                copy_menu,
                copy_format.label,
                None,
                lambda _checked=False, key=copy_format.key: edits.copy_excerpt(key),
            )

        move_menu = self.menuBar().addMenu("&Lances")
        self._add_action(move_menu, "Lance anterior", "Ctrl+Left", self.chess_panel.go_prev)
        self._add_action(move_menu, "Próximo lance", "Ctrl+Right", self.chess_panel.go_next)
        move_menu.addSeparator()
        self._add_action(move_menu, "Inverter tabuleiro", "Ctrl+Alt+F", self.chess_panel.flip_board)
        move_menu.addSeparator()
        self._add_action(move_menu, "Primeiro lance", "Ctrl+Home", self.chess_panel.go_first)
        self._add_action(move_menu, "Último lance", "Ctrl+End", self.chess_panel.go_last)
        self._add_action(move_menu, "Sugerir lance legal", "Ctrl+Space", self.edits.suggest_legal_move)
        self._add_action(move_menu, "Paleta de símbolos", "Ctrl+D", self.editor_panel.open_symbol_palette)

        review_menu = self.menuBar().addMenu("&Revisão")
        self._add_action(review_menu, "Próximo alerta", "F8", lambda: self.issues_panel.go_to_next_issue(1))
        self._add_action(review_menu, "Alerta anterior", "Shift+F8", lambda: self.issues_panel.go_to_next_issue(-1))
        self._add_action(review_menu, "Aceitar correção", "F4", self.issues_panel.accept_selected)
        review_menu.addSeparator()
        self._add_action(review_menu, "Conferir a partida com o motor", "Ctrl+E", self.engine.scan)
        self._add_action(review_menu, "Motor de xadrez...", None, self.engine.configure_engine)
        help_menu = self.menuBar().addMenu("&Ajuda")
        self._add_action(help_menu, "Copiar diagnóstico", None, self.reports.copy_diagnostic)
        self._add_action(help_menu, "Salvar diagnóstico...", None, self.reports.save_diagnostic)
        self._add_action(review_menu, "Fila de revisão de diagramas...", "Ctrl+Alt+R", self.diagrams.review_queue)
        review_menu.addSeparator()
        self._add_action(review_menu, "Dicionário de OCR...", "Ctrl+Shift+I", self.review.edit_dictionary)
        self._add_action(review_menu, "Textos ignorados...", None, self.review.stop_ignoring_token)
        review_menu.addSeparator()
        self._add_action(review_menu, "Mostrar/ocultar alertas", "F9", self.view.toggle_issues_panel)
        self._add_action(review_menu, "Fila de reconhecimento", "Shift+F9", self.review.show_queue)
        self.action_review_mode = self._add_action(
            review_menu, "Dupla visão: só o que foi mexido", "F12", self.book.toggle_review_mode
        )
        self.action_review_mode.setCheckable(True)

    def _add_action(self, menu, title: str, shortcut, slot) -> QAction:
        action = QAction(title, self)
        if shortcut is not None:
            action.setShortcut(QKeySequence(shortcut) if isinstance(shortcut, str) else shortcut)
        action.triggered.connect(slot)
        menu.addAction(action)
        return action

    def _rebuild_recent_menu(self):
        self.recent_menu.clear()
        entries = load_recent_files()
        if not entries:
            # Filhas do menu: o `clear()` as apaga. Filhas da janela, cada
            # reconstrucao deixava as anteriores na memoria (U-13).
            empty = QAction("(nenhum)", self.recent_menu)
            empty.setEnabled(False)
            self.recent_menu.addAction(empty)
            return

        for path in entries:
            if path.is_file():
                action = QAction(path.name, self.recent_menu)
                action.setStatusTip(str(path))
                action.triggered.connect(lambda _checked=False, target=path: self.session.open_path(target))
            else:
                # Cinza e com o motivo, mas na lista (R-108): o arquivo pode
                # voltar quando a pasta de rede ou o OneDrive voltarem.
                action = QAction(f"{path.name} (não encontrado)", self.recent_menu)
                action.setStatusTip(f"{path} -- não encontrado agora; pasta de rede ou sincronização?")
                action.setEnabled(False)
            self.recent_menu.addAction(action)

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
    # Gestos de edicao estrutural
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
