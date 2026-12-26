"""A barra de menus: cada acao, seu atalho e o controlador que a atende (R-601)."""

from __future__ import annotations

from PyQt6.QtGui import QAction, QKeySequence

from ...services.clipboard_service import COPY_FORMATS
from ...services.project_service import load_recent_files
from .base import Controller


class Menus(Controller):
    """Monta os menus da janela na ordem de sempre; as acoes sao filhas da janela."""

    def __init__(self, window, session):
        super().__init__(window, session)
        self.recent_menu = None
        self.action_review_mode = None

    def add(self, menu, title: str, shortcut, slot) -> QAction:
        action = QAction(title, self.window)
        if shortcut is not None:
            action.setShortcut(QKeySequence(shortcut) if isinstance(shortcut, str) else shortcut)
        action.triggered.connect(slot)
        menu.addAction(action)
        return action

    def build(self) -> None:
        bar = self.window.menuBar()
        for build_menu in (
            self._file_menu,
            self._games_menu,
            self._structure_menu,
            self._copy_and_move_menus,
            self._review_and_help_menus,
        ):
            build_menu(bar)

    def _file_menu(self, bar) -> None:
        window, add, session = self.window, self.add, self.session
        file_menu = bar.addMenu("&Arquivo")
        add(file_menu, "Novo", QKeySequence.StandardKey.New, session.new_project)
        add(file_menu, "Abrir projeto...", QKeySequence.StandardKey.Open, session.open_project)

        self.recent_menu = file_menu.addMenu("Abrir recente")
        self.rebuild_recent()

        file_menu.addSeparator()
        add(file_menu, "Salvar projeto", QKeySequence.StandardKey.Save, session.save_project)
        add(file_menu, "Salvar projeto como...", QKeySequence.StandardKey.SaveAs, session.save_project_as)

        file_menu.addSeparator()
        add(file_menu, "Importar PGN ou texto...", "Ctrl+I", session.import_text)
        add(file_menu, "Exportar esta partida...", "Ctrl+Shift+E", window.exports.export_pgn)
        add(file_menu, "Exportar o livro num arquivo...", None, window.exports.export_book)
        add(file_menu, "Exportar uma partida por arquivo...", None, window.exports.export_games_separately)
        add(file_menu, "Exportar análise em .json...", None, window.exports.export_structural_json)
        add(file_menu, "Exportar texto normalizado em .txt...", None, window.exports.export_normalized_text)
        add(file_menu, "Exportar HTML navegável...", None, window.exports.export_html)
        add(file_menu, "Exportar diagrama da posição atual...", "Ctrl+Alt+G", window.exports.export_current_diagram)
        add(file_menu, "Comparar com outro projeto...", None, window.reports.compare_with_project)
        add(file_menu, "Salvar comparação de projetos...", None, window.reports.save_project_comparison)

        file_menu.addSeparator()
        file_menu.addSeparator()
        add(file_menu, "Preferências...", "Ctrl+,", window.view.edit_preferences)
        file_menu.addSeparator()
        add(file_menu, "Sair", QKeySequence.StandardKey.Quit, window.close)

    def _games_menu(self, bar) -> None:
        window, add = self.window, self.add
        book_menu = bar.addMenu("&Partidas")
        book = window.book
        add(book_menu, "Próxima partida", "Ctrl+Shift+P", lambda: book.step_game(1))
        add(book_menu, "Partida anterior", "Ctrl+Shift+O", lambda: book.step_game(-1))
        book_menu.addSeparator()
        add(book_menu, "Cabeçalhos da partida...", "Ctrl+H", book.edit_headers)
        add(book_menu, "Marcar como concluída", "Ctrl+Shift+D", window.games_panel.toggle_current_completion)
        add(book_menu, "Analisar o livro inteiro", None, book.analyze_book)
        add(book_menu, "Relatório de qualidade", None, window.reports.show_quality_report)
        add(book_menu, "Salvar relatório de qualidade...", None, window.reports.save_quality_report)
        book_menu.addSeparator()
        add(book_menu, "Editar posição inicial...", None, book.edit_start_position)
        add(book_menu, "Usar a posição do tabuleiro como inicial", None, book.set_start_fen_from_board)
        add(book_menu, "Converter marcadores de diagrama", None, book.normalize_diagrams)
        book_menu.addSeparator()
        single = add(book_menu, "Uma partida por vez", "Ctrl+Shift+U", lambda: None)
        single.setCheckable(True)
        single.toggled.connect(window.editor_panel.set_single_game)
        window.editor_panel.single_game_changed_signal.connect(single.setChecked)
        add(book_menu, "Mostrar/ocultar lista de partidas", "F10", book.toggle_games_panel)
        book_menu.addSeparator()
        add(book_menu, "Abrir o PDF do livro...", None, window.pdf_panel.choose_pdf)
        add(book_menu, "Ler todos os diagramas da página", "Ctrl+Alt+O", window.diagrams.read_diagrams)
        add(book_menu, "Reconhecer PDF inteiro", "Ctrl+Alt+Shift+O", window.full_pdf.recognize)
        add(book_menu, "Fila de revisão de diagramas...", None, window.diagrams.review_queue)
        add(book_menu, "Mostrar/ocultar o PDF", "F11", window.diagrams.toggle_panel)

    def _structure_menu(self, bar) -> None:
        window, add = self.window, self.add
        structure_menu = bar.addMenu("&Estrutura")
        edits, editor = window.edits, window.editor_panel
        for label, shortcut, action in (
            ("Envolver em comentário", "Ctrl+K", editor.action_wrap_comment),
            ("Envolver em variante", "Ctrl+9", editor.action_wrap_variation),
            ("Desenvolver (tirar delimitador)", "Ctrl+Shift+K", editor.action_unwrap),
            ("Parágrafo vira comentário", "Ctrl+Shift+C", editor.action_paragraph_to_comment),
        ):
            add(structure_menu, label, shortcut, lambda _checked=False, a=action: edits.run(a))
        # Tambem no botao direito do editor: o gesto parte de um trecho marcado ali.
        to_algebraic = add(
            structure_menu,
            "Converter seleção para algébrica",
            "Ctrl+Shift+N",
            lambda: edits.run(editor.action_convert_to_algebraic),
        )
        editor.text_edit.context_actions.append(to_algebraic)
        add(structure_menu, "Editar comentário do lance atual", "Ctrl+Alt+E", lambda: edits.apply(edits.comment_edit))
        structure_menu.addSeparator()
        add(structure_menu, "Colar comentário antes do lance", "Ctrl+Alt+A", lambda: edits.paste_comment(before=True))
        add(structure_menu, "Colar comentário depois do lance", "Ctrl+Alt+D", lambda: edits.paste_comment(before=False))
        structure_menu.addSeparator()
        add(
            structure_menu,
            "Dispor em árvore de variantes",
            "Ctrl+T",
            lambda: edits.run(editor.action_indent_variations),
        )
        add(
            structure_menu,
            "Voltar a texto corrido",
            "Ctrl+Shift+T",
            lambda: edits.run(editor.action_flatten_variations),
        )
        structure_menu.addSeparator()
        add(structure_menu, "Renumerar documento", "Ctrl+R", lambda: edits.run(editor.action_renumber))
        for label, shortcut, op in (
            ("Promover variante", "Ctrl+Shift+Up", edits.promotion),
            ("Rebaixar a linha principal", "Ctrl+Shift+Down", edits.demotion),
            ("Subir a variante", "Alt+Up", lambda: edits.variation_move(-1)),
            ("Descer a variante", "Alt+Down", lambda: edits.variation_move(1)),
            ("Reancorar a variante aqui", "Ctrl+Shift+A", edits.reanchoring),
        ):
            add(structure_menu, label, shortcut, lambda _checked=False, op=op: edits.apply(op))
        structure_menu.addSeparator()
        add(structure_menu, "Converter texto de livro...", "Ctrl+Shift+L", edits.convert_book_text)
        # Tambem no botao direito: o padrao parte do cabecalho que se marcou ali.
        teach_pattern = add(
            structure_menu, "Ensinar padrão de cabeçalho pela seleção...", "Ctrl+Shift+H", edits.teach_header_pattern
        )
        editor.text_edit.context_actions.append(teach_pattern)
        add(structure_menu, "Padrões de cabeçalho do projeto...", None, edits.manage_header_patterns)
        add(structure_menu, "Limpar texto colado...", "Ctrl+Shift+V", edits.clean_paste)
        add(structure_menu, "Conferir delimitadores", "Ctrl+Shift+B", edits.check_balance)
        # Ctrl+F e o atalho de busca que todo mundo tenta primeiro; Ctrl+Shift+F continua.
        add(structure_menu, "Buscar no documento...", None, edits.search_document).setShortcuts(
            [QKeySequence("Ctrl+F"), QKeySequence("Ctrl+Shift+F")]
        )
        structure_menu.addSeparator()
        add(structure_menu, "Árvore do PGN no editor", "F5", edits.toggle_pgn_tree)
        add(structure_menu, "Árvore de variantes (ao lado do tabuleiro)", "F7", window.chess_panel.show_outline)
        add(structure_menu, "Copiar a árvore indentada", None, edits.copy_outline)
        add(structure_menu, "Mostrar/ocultar o rodapé de símbolos", "F6", edits.toggle_nag_bar)

    def _copy_and_move_menus(self, bar) -> None:
        window, add, edits = self.window, self.add, self.window.edits
        copy_menu = bar.addMenu("&Copiar")
        for copy_format in COPY_FORMATS:
            add(
                copy_menu,
                copy_format.label,
                None,
                lambda _checked=False, key=copy_format.key: edits.copy_excerpt(key),
            )

        move_menu = bar.addMenu("&Lances")
        add(move_menu, "Lance anterior", "Ctrl+Left", window.chess_panel.go_prev)
        add(move_menu, "Próximo lance", "Ctrl+Right", window.chess_panel.go_next)
        move_menu.addSeparator()
        add(move_menu, "Inverter tabuleiro", "Ctrl+Alt+F", window.chess_panel.flip_board)
        move_menu.addSeparator()
        add(move_menu, "Primeiro lance", "Ctrl+Home", window.chess_panel.go_first)
        add(move_menu, "Último lance", "Ctrl+End", window.chess_panel.go_last)
        add(move_menu, "Sugerir lance legal", "Ctrl+Space", edits.suggest_legal_move)
        add(move_menu, "Paleta de símbolos", "Ctrl+D", window.editor_panel.open_symbol_palette)

    def _review_and_help_menus(self, bar) -> None:
        # A Ajuda nasce no meio da Revisao: a ordem das acoes e a de sempre.
        window, add = self.window, self.add
        review_menu = bar.addMenu("&Revisão")
        add(review_menu, "Próximo alerta", "F8", lambda: window.issues_panel.go_to_next_issue(1))
        add(review_menu, "Alerta anterior", "Shift+F8", lambda: window.issues_panel.go_to_next_issue(-1))
        add(review_menu, "Aceitar correção", "F4", window.issues_panel.accept_selected)
        review_menu.addSeparator()
        add(review_menu, "Conferir a partida com o motor", "Ctrl+E", window.engine.scan)
        add(review_menu, "Motor de xadrez...", None, window.engine.configure_engine)
        help_menu = bar.addMenu("&Ajuda")
        add(help_menu, "Copiar diagnóstico", None, window.reports.copy_diagnostic)
        add(help_menu, "Salvar diagnóstico...", None, window.reports.save_diagnostic)
        add(review_menu, "Fila de revisão de diagramas...", "Ctrl+Alt+R", window.diagrams.review_queue)
        review_menu.addSeparator()
        add(review_menu, "Dicionário de OCR...", "Ctrl+Shift+I", window.review.edit_dictionary)
        add(review_menu, "Textos ignorados...", None, window.review.stop_ignoring_token)
        review_menu.addSeparator()
        add(review_menu, "Mostrar/ocultar alertas", "F9", window.view.toggle_issues_panel)
        add(review_menu, "Fila de reconhecimento", "Shift+F9", window.review.show_queue)
        self.action_review_mode = add(
            review_menu, "Dupla visão: só o que foi mexido", "F12", window.book.toggle_review_mode
        )
        self.action_review_mode.setCheckable(True)

    def rebuild_recent(self) -> None:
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
