import sys
from pathlib import Path

import chess
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QAction, QKeySequence
from PyQt6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QSplitter,
    QTabWidget,
    QWidget,
)

from ..core.diagram_review import pending_only_for_side
from ..core.parser import iter_moves
from ..core.project_diff import compare_projects, format_project_diff
from ..core.quality_report import format_quality_report, validate_book
from ..core.text_ops import (
    OperationResult,
    insert_comment,
    move_variation,
    promote_variation,
    reanchor_variation,
    set_move_annotations,
)
from ..services.clipboard_service import COPY_FORMATS
from ..services.diagnostics import build_diagnostic_report
from ..services.diagram_generator import render_diagram_svg, write_png, write_svg
from ..services.diagram_ocr_worker import AsyncDiagramOcr
from ..services.dictionary_service import DictionaryService
from ..services.durable_io import write_durable_text
from ..services.engine_service import EngineScanner
from ..services.export_service import (
    build_book_pgn,
    build_html,
    build_normalized_text,
    build_pgn,
    build_structural_json,
    export_audit_text,
    game_file_name,
    validate_pgn_headers,
    write_pgn,
)
from ..services.full_pdf_recognition_worker import AsyncFullPdfRecognition
from ..services.parse_worker import SegmentAnalysis, build_games_for_export
from ..services.preferences_service import load_preferences
from ..services.project_service import PROJECT_SUFFIX, Project, load_project, load_recent_files
from .book_import_dialog import BookImportDialog
from .chess_panel import ChessPanel
from .cleanup_dialog import CleanupDialog
from .comment_editor_dialog import CommentEditorDialog
from .controllers.book import BookController
from .controllers.engine import EngineController
from .controllers.full_pdf import FullPdfController
from .controllers.pdf_diagram import PdfDiagramController
from .controllers.recovery import RecoveryController
from .controllers.review import ReviewController
from .controllers.session import SessionController
from .controllers.view import ViewSettings
from .editor_panel import EditorPanel
from .games_panel import GamesPanel
from .issues_panel import IssuesPanel
from .legal_move_dialog import LegalMoveDialog
from .pdf_panel import PdfPanel
from .qt_helpers import single_shot
from .review_panel import ReviewPanel
from .search_dialog import SearchDialog

TEXT_REPORT_FILTER = "Relatório de texto (*.txt);;Todos os arquivos (*)"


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
        self.chess_panel.annotations_changed_signal.connect(
            lambda node_id, annotations: self._apply_text_edit(lambda: self._annotations_edit(node_id, annotations))
        )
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
        self._add_action(file_menu, "Exportar esta partida...", "Ctrl+Shift+E", self.export_pgn)
        self._add_action(file_menu, "Exportar o livro num arquivo...", None, self.export_book)
        self._add_action(file_menu, "Exportar uma partida por arquivo...", None, self.export_games_separately)
        self._add_action(file_menu, "Exportar análise em .json...", None, self.export_structural_json)
        self._add_action(file_menu, "Exportar texto normalizado em .txt...", None, self.export_normalized_text)
        self._add_action(file_menu, "Exportar HTML navegável...", None, self.export_html)
        self._add_action(file_menu, "Exportar diagrama da posição atual...", "Ctrl+Alt+G", self._export_current_diagram)
        self._add_action(file_menu, "Comparar com outro projeto...", None, self._compare_with_project)
        self._add_action(file_menu, "Salvar comparação de projetos...", None, self._save_project_comparison)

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
        self._add_action(book_menu, "Relatório de qualidade", None, self._show_quality_report)
        self._add_action(book_menu, "Salvar relatório de qualidade...", None, self._save_quality_report)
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
        self._add_action(structure_menu, "Envolver em comentário", "Ctrl+K", self._wrap_comment)
        self._add_action(structure_menu, "Envolver em variante", "Ctrl+9", self._wrap_variation)
        self._add_action(structure_menu, "Desenvolver (tirar delimitador)", "Ctrl+Shift+K", self._unwrap)
        self._add_action(structure_menu, "Parágrafo vira comentário", "Ctrl+Shift+C", self._paragraph_to_comment)
        self._add_action(
            structure_menu,
            "Editar comentário do lance atual",
            "Ctrl+Alt+E",
            lambda: self._apply_text_edit(self._comment_edit),
        )
        structure_menu.addSeparator()
        self._add_action(
            structure_menu,
            "Colar comentário antes do lance",
            "Ctrl+Alt+A",
            lambda: self._paste_comment(before=True),
        )
        self._add_action(
            structure_menu,
            "Colar comentário depois do lance",
            "Ctrl+Alt+D",
            lambda: self._paste_comment(before=False),
        )
        structure_menu.addSeparator()
        self._add_action(structure_menu, "Dispor em árvore de variantes", "Ctrl+T", self._indent_variations)
        self._add_action(structure_menu, "Voltar a texto corrido", "Ctrl+Shift+T", self._flatten_variations)
        structure_menu.addSeparator()
        self._add_action(structure_menu, "Renumerar documento", "Ctrl+R", self._renumber)
        for label, shortcut, op in (
            ("Promover variante", "Ctrl+Shift+Up", self._promotion),
            ("Rebaixar a linha principal", "Ctrl+Shift+Down", self._demotion),
            ("Subir a variante", "Alt+Up", lambda: self._variation_move(-1)),
            ("Descer a variante", "Alt+Down", lambda: self._variation_move(1)),
            ("Reancorar a variante aqui", "Ctrl+Shift+A", self._reanchoring),
        ):
            self._add_action(structure_menu, label, shortcut, lambda _checked=False, op=op: self._apply_text_edit(op))
        structure_menu.addSeparator()
        self._add_action(structure_menu, "Converter texto de livro...", "Ctrl+Shift+L", self._convert_book_text)
        self._add_action(structure_menu, "Limpar texto colado...", "Ctrl+Shift+V", self._clean_paste)
        self._add_action(structure_menu, "Conferir delimitadores", "Ctrl+Shift+B", self._check_balance)
        # Ctrl+F e o atalho de busca que todo mundo tenta primeiro; Ctrl+Shift+F continua.
        self._add_action(structure_menu, "Buscar no documento...", None, self._search_document).setShortcuts(
            [QKeySequence("Ctrl+F"), QKeySequence("Ctrl+Shift+F")]
        )
        structure_menu.addSeparator()
        self._add_action(structure_menu, "Árvore do PGN no editor", "F5", self._toggle_pgn_tree)
        self._add_action(structure_menu, "Árvore de variantes (ao lado do tabuleiro)", "F7", self._show_outline)
        self._add_action(structure_menu, "Copiar a árvore indentada", None, self._copy_outline)
        self._add_action(structure_menu, "Mostrar/ocultar o rodapé de símbolos", "F6", self._toggle_nag_bar)

        copy_menu = self.menuBar().addMenu("&Copiar")
        for copy_format in COPY_FORMATS:
            self._add_action(
                copy_menu,
                copy_format.label,
                None,
                lambda _checked=False, key=copy_format.key: self._copy_excerpt(key),
            )

        move_menu = self.menuBar().addMenu("&Lances")
        self._add_action(move_menu, "Lance anterior", "Ctrl+Left", self.chess_panel.go_prev)
        self._add_action(move_menu, "Próximo lance", "Ctrl+Right", self.chess_panel.go_next)
        move_menu.addSeparator()
        self._add_action(move_menu, "Inverter tabuleiro", "Ctrl+Alt+F", self.chess_panel.flip_board)
        move_menu.addSeparator()
        self._add_action(move_menu, "Primeiro lance", "Ctrl+Home", self.chess_panel.go_first)
        self._add_action(move_menu, "Último lance", "Ctrl+End", self.chess_panel.go_last)
        self._add_action(move_menu, "Sugerir lance legal", "Ctrl+Space", self._suggest_legal_move)
        self._add_action(move_menu, "Paleta de símbolos", "Ctrl+D", self.editor_panel.open_symbol_palette)

        review_menu = self.menuBar().addMenu("&Revisão")
        self._add_action(review_menu, "Próximo alerta", "F8", lambda: self.issues_panel.go_to_next_issue(1))
        self._add_action(review_menu, "Alerta anterior", "Shift+F8", lambda: self.issues_panel.go_to_next_issue(-1))
        self._add_action(review_menu, "Aceitar correção", "F4", self.issues_panel.accept_selected)
        review_menu.addSeparator()
        self._add_action(review_menu, "Conferir a partida com o motor", "Ctrl+E", self.engine.scan)
        self._add_action(review_menu, "Motor de xadrez...", None, self.engine.configure_engine)
        help_menu = self.menuBar().addMenu("&Ajuda")
        self._add_action(help_menu, "Copiar diagnóstico", None, self._copy_diagnostic)
        self._add_action(help_menu, "Salvar diagnóstico...", None, self._save_diagnostic)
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

    def _save_text_report(self, title: str, slug: str, report: str, failure_title: str) -> Path | None:
        """Grava um relatorio de texto ao lado do projeto: `<projeto>_<slug>.txt`."""
        return self._save_via_dialog(
            title,
            f"{self.project.display_name}_{slug}.txt",
            TEXT_REPORT_FILTER,
            lambda path: write_durable_text(path, report + "\n"),
            suffix=".txt",
            failure_title=failure_title,
        )

    def _apply_text_edit(self, op) -> None:
        """O caminho comum dos gestos que reescrevem o texto bruto (R-605).

        A analise fica em dia antes de `op()` olhar a arvore. `op` devolve a
        edicao (`OperationResult`), um aviso para a barra de status, ou None
        quando nao ha nada a fazer nem a dizer. A edicao entra como qualquer
        outra: um Ctrl+Z desfaz, e a reanalise vem em seguida.
        """
        self.editor_panel.ensure_current_analysis()
        outcome = op()
        if isinstance(outcome, OperationResult):
            outcome = self.editor_panel.apply_operation(outcome) or outcome.message
        self.report(outcome)

    def _save_via_dialog(
        self,
        title: str,
        file_name: str,
        file_filter: str,
        writer,
        *,
        suffix=None,
        failure_title: str = "",
        failure: str = "Não foi possível gravar o arquivo.",
        errors: tuple[type[Exception], ...] = (OSError,),
    ) -> Path | None:
        """Pergunta onde salvar e grava com `writer(caminho)` (R-605); devolve o caminho gravado.

        `suffix` e a extensao posta quando a pessoa nao digita uma -- ou uma funcao do
        filtro escolhido. Falha de gravacao vira aviso com `failure_title` (o titulo do
        dialogo, se vazio) e nada e devolvido.
        """
        file_path, chosen_filter = QFileDialog.getSaveFileName(
            self, title, str(self.session.dialog_directory() / file_name), file_filter
        )
        if not file_path:
            return None
        path = Path(file_path)
        if not path.suffix and suffix is not None:
            path = path.with_suffix(suffix(chosen_filter) if callable(suffix) else suffix)
        try:
            writer(path)
        except errors as exc:
            QMessageBox.critical(self, failure_title or title, f"{failure}\n\n{exc}")
            return None
        return path

    def _show_quality_report(self):
        analyses = self._book_analyses()
        findings = validate_book((index, analysis.ast) for index, analysis in enumerate(analyses))
        dialog = QMessageBox(self)
        dialog.setWindowTitle("Qualidade do livro")
        dialog.setText(format_quality_report(findings))
        dialog.setDetailedText("\n".join(f"{item.code}: {item.message}" for item in findings))
        dialog.exec()

    def _save_quality_report(self):
        analyses = self._book_analyses()
        report = format_quality_report(validate_book((index, analysis.ast) for index, analysis in enumerate(analyses)))
        saved = self._save_text_report("Salvar relatório de qualidade", "qualidade", report, "Relatório de qualidade")
        if saved is not None:
            self.statusBar().showMessage(f"Relatório de qualidade gravado em {saved}", 8000)

    def _build_project_comparison(self):
        file_path, _filter = QFileDialog.getOpenFileName(
            self,
            "Comparar com projeto",
            str(self.session.dialog_directory()),
            f"Projetos do PGN Live Editor (*{PROJECT_SUFFIX});;Todos os arquivos (*)",
        )
        if not file_path:
            return
        try:
            other = load_project(Path(file_path))
        except (OSError, ValueError) as exc:
            QMessageBox.critical(self, "Comparar projetos", f"Não foi possível abrir o projeto.\n\n{exc}")
            return None
        current = Project(
            raw_text=self.editor_panel.document_text(),
            meta=self.project.meta,
            header_template=self.project.header_template,
            dictionary=self.project.dictionary,
            state=self.project.state,
        )
        return compare_projects(other, current)

    def _compare_with_project(self):
        diff = self._build_project_comparison()
        if diff is not None:
            QMessageBox.information(self, "Comparar projetos", format_project_diff(diff))

    def _save_project_comparison(self):
        diff = self._build_project_comparison()
        if diff is None:
            return
        saved = self._save_text_report(
            "Salvar comparação de projetos", "comparacao", format_project_diff(diff), "Comparar projetos"
        )
        if saved is not None:
            self.statusBar().showMessage(f"Comparação gravada em {saved}", 8000)

    def _diagnostic_text(self) -> str:
        return build_diagnostic_report(project_path=self.project.path, pdf_path=self.pdf_panel.path)

    def _copy_diagnostic(self):
        QApplication.clipboard().setText(self._diagnostic_text())
        self.report("Diagnóstico copiado sem incluir o texto do documento.")

    def _save_diagnostic(self):
        saved = self._save_via_dialog(
            "Salvar diagnóstico",
            "pgn-live-editor-diagnostic.txt",
            "Arquivo de texto (*.txt);;Todos os arquivos (*)",
            lambda path: write_durable_text(path, self._diagnostic_text()),
            failure_title="Diagnóstico",
            failure="Não foi possível salvar o diagnóstico.",
        )
        if saved is not None:
            self.report(f"Diagnóstico salvo em {saved.name}.")

    def _wrap_comment(self):
        self.report(self.editor_panel.action_wrap_comment())

    def _wrap_variation(self):
        self.report(self.editor_panel.action_wrap_variation())

    def _unwrap(self):
        self.report(self.editor_panel.action_unwrap())

    def _paragraph_to_comment(self):
        self.report(self.editor_panel.action_paragraph_to_comment())

    def _paste_comment(self, before: bool):
        """A prosa da area de transferencia vira comentario do lance escolhido.

        O lance e o da arvore do PGN, quando ha um selecionado ali, e o do
        cursor quando nao ha -- os dois andam juntos, porque a arvore segue o
        cursor e clicar nela move o cursor.
        """
        self.report(self.editor_panel.action_paste_comment(before, self.editor_panel.pgn_tree.selected_node_id()))

    def _comment_edit(self):
        """Edita o comentário do lance selecionado, preservando NAGs e setas."""
        entry = self.chess_panel.current_entry()
        if entry is None:
            return "Selecione um lance no tabuleiro ou na árvore primeiro."
        from ..core.annotations import strip_annotations

        current = " ".join(entry.node.comments_after)
        dialog = CommentEditorDialog(strip_annotations(current), self.chess_panel.current_annotations(), self)
        if dialog.exec() != CommentEditorDialog.DialogCode.Accepted:
            return None
        return insert_comment(self.editor_panel.document_text(), entry.node, dialog.comment_text(), before=False)

    def _export_current_diagram(self):
        board = self.chess_panel.board.copy(stack=False)

        def write(target: Path) -> None:
            svg = render_diagram_svg(
                board,
                arrows=self.chess_panel.current_annotations().arrows,
                squares=self.chess_panel.current_annotations().squares,
                orientation=chess.BLACK if self.chess_panel.board_flipped else chess.WHITE,
                lastmove=self.chess_panel.current_last_move,
            )
            (write_png if target.suffix.lower() == ".png" else write_svg)(target, svg)

        saved = self._save_via_dialog(
            "Exportar diagrama",
            "diagrama.svg",
            "SVG (*.svg);;PNG (*.png)",
            write,
            suffix=lambda chosen_filter: ".png" if "PNG" in chosen_filter else ".svg",
            failure="Não foi possível exportar o diagrama.",
            errors=(OSError, RuntimeError),
        )
        if saved is not None:
            self.report(f"Diagrama exportado para {saved.name}.")

    def _renumber(self):
        self.report(self.editor_panel.action_renumber())

    def _annotations_edit(self, node_id: str, annotations):
        """A seta desenhada no tabuleiro vira `[%cal]` no texto bruto.

        Passa pelo mesmo caminho de qualquer outro gesto: uma edicao no texto,
        um Ctrl+Z para desfazer, reanalise em seguida. Nao existe anotacao que
        viva fora do texto.
        """
        entry = self.chess_panel.entry_by_node_id.get(node_id)
        if entry is None:
            return None
        result = set_move_annotations(self.editor_panel.document_text(), entry.node, annotations)
        return result if result.ok else None

    def _promotion(self):
        entry = self.chess_panel.current_entry()
        if entry is None or len(entry.path) < 2:
            return "Selecione um lance de variante para promovê-la."
        owner, variation_index = self.chess_panel.variation_owner_of(entry)
        if owner is None:
            return "Este lance já está na linha principal."
        return promote_variation(
            self.editor_panel.document_text(), self.editor_panel.current_ast, owner, variation_index
        )

    def _variation_target(self):
        """`(dono, indice)` da variante sob o cursor, ou `(None, None)`."""
        entry = self.chess_panel.current_entry()
        if entry is None or len(entry.path) < 2:
            return (None, None)
        return self.chess_panel.variation_owner_of(entry)

    def _demotion(self):
        """O inverso de promover: a linha principal daqui vira variante.

        E a mesma troca, vista do outro lado -- por isso o lance sob o cursor
        precisa ter uma variante para trocar de lugar com ele.
        """
        entry = self.chess_panel.current_entry()
        if entry is None or not entry.node.variations:
            return "Ponha o cursor num lance que tenha variante para rebaixar a linha principal."
        return promote_variation(self.editor_panel.document_text(), self.editor_panel.current_ast, entry.node, 0)

    def _variation_move(self, delta: int):
        owner, variation_index = self._variation_target()
        if owner is None:
            return "Selecione um lance de variante para movê-la entre as irmãs."
        return move_variation(self.editor_panel.document_text(), owner, variation_index, delta)

    def _reanchoring(self):
        """Pendura a variante selecionada no lance onde o cursor esta.

        A ancoragem por legalidade acerta quase sempre; quando erra, este e o
        caminho de volta -- sem recortar e colar a mao.
        """
        owner, variation_index = self._variation_target()
        if owner is None:
            return "Selecione um lance da variante que precisa mudar de lugar."
        destination = self.editor_panel.move_at_cursor()
        if destination is None:
            return "Ponha o cursor no lance que deve passar a segurar a variante."
        return reanchor_variation(self.editor_panel.document_text(), owner, variation_index, destination)

    def _suggest_legal_move(self):
        """Ctrl+Espaço: sugere e pode inserir um lance legal no cursor."""
        suggestions = self.editor_panel.legal_move_suggestions()
        if not suggestions:
            self.report("Não da para saber a posição neste ponto do texto.")
            return
        dialog = LegalMoveDialog(suggestions, self)
        if dialog.exec() != LegalMoveDialog.DialogCode.Accepted:
            return
        san = dialog.selected_move()
        board = self.editor_panel.board_at_cursor()
        if not san or board is None:
            return
        self.editor_panel.insert_board_move(san, board.turn, board.fullmove_number)
        self.report(f"Lance {san} inserido no ponto do cursor.")

    def _indent_variations(self):
        self.report(self.editor_panel.action_indent_variations())

    def _flatten_variations(self):
        self.report(self.editor_panel.action_flatten_variations())

    def _toggle_pgn_tree(self):
        visible = self.editor_panel.toggle_pgn_tree()
        self.report("Árvore do PGN visível." if visible else "Árvore do PGN oculta.")

    def _show_outline(self):
        self.chess_panel.show_outline()

    def _copy_outline(self):
        text = self.chess_panel.outline_panel.copy_outline()
        self.report(f"Árvore copiada ({len(text.splitlines())} linha(s))." if text else "Não há árvore para copiar.")

    def _toggle_nag_bar(self):
        visible = self.editor_panel.toggle_nag_bar()
        self.report("Rodapé de símbolos visível." if visible else "Rodapé de símbolos oculto.")

    def _convert_book_text(self):
        """Ctrl+Shift+L -- converte a selecao, ou o documento inteiro."""
        cursor = self.editor_panel.text_edit.textCursor()
        source = (
            cursor.selectedText().replace(" ", "\n") if cursor.hasSelection() else self.editor_panel.document_text()
        )
        if not source.strip():
            self.report("Não há texto para converter.")
            return

        dialog = BookImportDialog(source, self)
        if dialog.exec() != BookImportDialog.DialogCode.Accepted:
            return

        self.report(self.editor_panel.action_convert_book_text(dialog.options(), dialog.converted_text()))

    def _clean_paste(self):
        text = self.editor_panel.document_text()
        if not text.strip():
            self.report("Não há texto para limpar.")
            return

        dialog = CleanupDialog(text, self)
        if dialog.exec() == CleanupDialog.DialogCode.Accepted:
            self.report(self.editor_panel.action_clean_paste(dialog.options()))

    def _check_balance(self):
        problems = self.editor_panel.balance_problems()
        if not problems:
            self.report("Delimitadores balanceados.")
            return

        self.editor_panel.focus_span(problems[0].position, problems[0].position + 1)
        detail = "\n".join(f"- posição {problem.position}: {problem.message}" for problem in problems[:12])
        QMessageBox.warning(
            self,
            "Delimitadores",
            f"{len(problems)} problema(s) encontrado(s):\n\n{detail}",
        )

    def _copy_excerpt(self, key: str):
        text = self.chess_panel.copy_excerpt(key)
        if text:
            first_line = text.splitlines()[0]
            preview = first_line[:60] + ("..." if len(first_line) > 60 else "")
            self.report(f"Copiado: {preview}")

    # ------------------------------------------------------------------
    # Exportacao
    # ------------------------------------------------------------------

    def _confirm_diagram_export(self) -> bool:
        pending = [
            record for record in self.project.state.diagram_records if str(record.get("review", "pending")) == "pending"
        ]
        if not pending:
            return True
        preview = ", ".join(f"pág. {record.get('page', '?')}/d.{record.get('diagram', '?')}" for record in pending[:8])
        side_only = sum(map(pending_only_for_side, pending))
        side_note = f"Destas, {side_only} só pelo lado a jogar, que a fila de revisão decide em lote.\n\n"
        choice = QMessageBox.warning(
            self,
            "Diagramas por conferir",
            f"Há {len(pending)} posição(ões) de diagrama ainda pendente(s) de revisão.\n\n"
            f"{preview}\n\n{side_note if side_only else ''}Exportar mesmo assim?",
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        return choice == QMessageBox.StandardButton.Save

    def export_pgn(self):
        ast = self.editor_panel.reparse_now()
        if not ast.moves and not ast.result:
            QMessageBox.information(self, "Exportar PGN", "Não há PGN analisado para exportar.")
            return

        pgn_text, report = build_pgn(ast, self.editor_panel.current_start_fen)

        header_problems = validate_pgn_headers(dict(ast.headers), self.editor_panel.current_start_fen)
        if header_problems:
            QMessageBox.warning(
                self,
                "Cabeçalhos PGN incoerentes",
                "\n".join(f"- {problem}" for problem in header_problems)
                + "\n\nAjuste os cabeçalhos antes de exportar.",
            )
            return

        if not self._confirm_diagram_export():
            return

        pending = [move for move in iter_moves(ast.moves) if move.needs_review]
        if pending:
            preview = ", ".join(f"{move.san} -> {move.display_san}" for move in pending[:5])
            choice = QMessageBox.warning(
                self,
                "Correções por conferir",
                f"{len(pending)} lance(s) foram corrigidos automaticamente sem certeza e ainda\n"
                f"não foram conferidos:\n\n{preview}\n\n"
                "Exportar assim mesmo?",
                QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if choice != QMessageBox.StandardButton.Save:
                return

        if not report.ok:
            choice = QMessageBox.warning(
                self,
                "Conferência do PGN",
                f"O PGN gerado não confere com o que foi analisado:\n\n{report.summary()}\n\nSalvar assim mesmo?",
                QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if choice != QMessageBox.StandardButton.Save:
                return

        def write(output_path: Path) -> None:
            write_pgn(output_path, pgn_text)
            pending_diagrams = sum(
                str(record.get("review", "pending")) == "pending" for record in self.project.state.diagram_records
            )
            write_durable_text(
                output_path.with_suffix(output_path.suffix + ".report.txt"),
                export_audit_text(
                    report,
                    pending_diagrams=pending_diagrams,
                    policy="exportado após confirmação" if pending_diagrams else "sem pendências",
                ),
            )

        saved = self._save_via_dialog(
            "Exportar PGN",
            f"{self.project.display_name}.pgn",
            "Arquivos PGN (*.pgn);;Arquivos de texto (*.txt);;Todos os arquivos (*)",
            write,
            suffix=".pgn",
        )
        if saved is not None:
            self.statusBar().showMessage(f"{report.actual_nodes} lances exportados para {saved}", 6000)

    # ------------------------------------------------------------------
    # Exportacao em lote (fase 4)
    # ------------------------------------------------------------------

    def _book_analyses(self) -> list[SegmentAnalysis]:
        """Todas as partidas do documento, analisadas e com conteudo."""
        return [
            analysis
            for analysis in self.editor_panel.analyze_whole_book()
            if analysis.ast.moves or analysis.ast.result or analysis.segment.headers
        ]

    def _confirm_book_report(self, report) -> bool:
        if not self._confirm_diagram_export():
            return False
        if report.ok:
            return True

        choice = QMessageBox.warning(
            self,
            "Conferência do livro",
            f"{report.summary()}\n\nSalvar assim mesmo?",
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        return choice == QMessageBox.StandardButton.Save

    def _export_other_format(self, title: str, suffix: str, builder, file_filter: str):
        """Caminho comum das saidas que nao sao PGN (SPEC 5.5)."""
        analyses = self.editor_panel.analyze_whole_book()
        games = build_games_for_export(analyses)
        if not games:
            QMessageBox.information(self, title, "Não há partida analisada para exportar.")
            return

        saved = self._save_via_dialog(
            title,
            f"{self.project.display_name}{suffix}",
            file_filter,
            lambda path: write_durable_text(path, builder(games)),
            suffix=suffix,
        )
        if saved is not None:
            self.report(f"{len(games)} partida(s) em {saved.name}.")

    def export_structural_json(self):
        self._export_other_format(
            "Exportar análise em .json",
            ".json",
            build_structural_json,
            "Arquivos JSON (*.json);;Todos os arquivos (*)",
        )

    def export_normalized_text(self):
        self._export_other_format(
            "Exportar texto normalizado",
            ".txt",
            build_normalized_text,
            "Arquivos de texto (*.txt);;Todos os arquivos (*)",
        )

    def _analyses_to_export(self, title: str):
        """As partidas analisadas do livro; sem nenhuma, avisa e devolve lista vazia."""
        analyses = self._book_analyses()
        if not analyses:
            QMessageBox.information(self, title, "Não há partida analisada para exportar.")
        return analyses

    def export_html(self):
        analyses = self._analyses_to_export("Exportar HTML")
        if not analyses:
            return
        saved = self._save_via_dialog(
            "Exportar HTML navegável",
            f"{self.project.display_name}.html",
            "Página HTML (*.html);;Todos os arquivos (*)",
            lambda path: write_durable_text(path, build_html(build_games_for_export(analyses))),
            suffix=".html",
            failure_title="Exportar HTML",
        )
        if saved is not None:
            self.statusBar().showMessage(f"HTML navegável gravado em {saved}", 8000)

    def _search_document(self):
        dialog = SearchDialog(self.editor_panel.document_text(), self.editor_panel.analyze_whole_book, self)
        dialog.hit_selected_signal.connect(self.editor_panel.focus_span)
        dialog.exec()

    def export_book(self):
        analyses = self._analyses_to_export("Exportar livro")
        if not analyses:
            return

        pgn_text, report = build_book_pgn(build_games_for_export(analyses))
        if not self._confirm_book_report(report):
            return

        saved = self._save_via_dialog(
            "Exportar livro",
            f"{self.project.display_name}.pgn",
            "Arquivos PGN (*.pgn);;Todos os arquivos (*)",
            lambda path: write_pgn(path, pgn_text),
            suffix=".pgn",
        )
        if saved is not None:
            self.statusBar().showMessage(f"{report.summary()} Arquivo: {saved}", 8000)

    def export_games_separately(self):
        analyses = self._analyses_to_export("Exportar partidas")
        if not analyses:
            return

        _book_text, report = build_book_pgn(build_games_for_export(analyses))
        if not self._confirm_book_report(report):
            return

        directory = QFileDialog.getExistingDirectory(self, "Pasta de destino", str(self.session.dialog_directory()))
        if not directory:
            return

        target_dir = Path(directory)
        written: list[Path] = []
        try:
            for position, analysis in enumerate(analyses):
                pgn_text, _game_report = build_pgn(analysis.ast, analysis.start_fen)
                name = game_file_name(position, analysis.segment.headers, self.project.display_name)
                write_pgn(target_dir / name, pgn_text)
                written.append(target_dir / name)
        except OSError as exc:
            QMessageBox.critical(self, "Exportar partidas", f"Não foi possível gravar os arquivos.\n\n{exc}")
            return

        self.statusBar().showMessage(f"{len(written)} arquivo(s) gravado(s) em {target_dir}", 8000)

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
