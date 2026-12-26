"""O painel do editor: o texto do livro, a arvore de lances e a barra de simbolos.

Compoe as partes de `ui/editor/` (R-602): `AnalysisBinder` liga o texto a
analise dele, `EditorHighlighting` pinta a analise, `NotationLocaleBox` e a
caixa do idioma do texto, e `EditOperations` e `CursorContext` sao os gestos
e as perguntas que a janela faz ao painel. A API publica e esta classe; as
partes ficam atras dela.
"""

from PyQt6.QtCore import Qt
from PyQt6.QtCore import pyqtSignal as Signal
from PyQt6.QtGui import QFont, QFontDatabase, QTextCursor
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QSplitter, QVBoxLayout, QWidget

from ..core.parser import GameAST
from ..core.revision import SpanRef
from ..services.parse_worker import AsyncParser, DocumentAnalysis, SegmentAnalysis
from .editor.analysis_binder import AnalysisBinder
from .editor.cursor_context import CursorContext
from .editor.edit_operations import EditOperations
from .editor.highlighting import EditorHighlighting
from .editor.locale_box import NotationLocaleBox
from .editor.pgn_text_edit import PGNTextEdit
from .editor.single_game import SingleGameBar, SingleGameView
from .editor.symbol_palette_dialog import SymbolPaletteDialog
from .nag_bar import NagBar
from .pgn_tree_panel import PgnTreePanel


class EditorPanel(EditOperations, CursorContext, QWidget):
    text_parsed_signal = Signal(object)
    #: O usuario (ou um gesto) mudou o texto. Recolorir e carregar um
    #: documento nao contam -- ao contrario do `textChanged` do Qt (U-07).
    edited_signal = Signal()
    document_analyzed_signal = Signal(object)
    cursor_position_changed_signal = Signal(int)
    #: Recado de um gesto que partiu **de dentro** do painel -- da arvore, por
    #: exemplo. Os gestos que a janela dispara devolvem a mensagem no retorno.
    status_message_signal = Signal(str)
    #: Quantos caracteres invalidos (surrogate sem par) viraram U+FFFD na entrada.
    invalid_characters_replaced = Signal(int)
    #: O usuario trocou o idioma do texto na caixa do cabecalho.
    notation_locale_changed_signal = Signal(str)
    main_line_locale_changed_signal = Signal(str)
    #: O modo "uma partida por vez" foi ligado ou desligado.
    single_game_changed_signal = Signal(bool)

    def __init__(self):
        super().__init__()

        self.text_edit = PGNTextEdit()
        self._binder = AnalysisBinder(self.text_edit, parent=self)
        self._binder.applied_signal.connect(self._show_analysis)
        self._highlighting = EditorHighlighting(self.text_edit)
        self._single_game = SingleGameView(self.text_edit)
        self.text_edit.visible_region = self._single_game.region
        self._suspend_cursor_sync = False
        self._loading_document = False
        # Um movimento do cursor que ficou por servir porque a analise na tela
        # era mais velha que o texto (ver `_on_cursor_position_changed`).
        self._cursor_move_pending = False
        self._symbol_palette_dialog: SymbolPaletteDialog | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        toolbar = QHBoxLayout()
        lbl = QLabel("Editor de texto (texto bruto do PDF)")
        lbl.setStyleSheet("font-weight: bold;")

        btn_clean = QPushButton("Juntar linhas")
        btn_clean.setToolTip("Junta as linhas que a cópia do PDF quebrou no meio da frase")
        btn_clean.clicked.connect(self.action_join_lines)

        btn_palette = QPushButton("Paleta de Símbolos")
        btn_palette.setToolTip("Insere sinais de avaliação no cursor do editor")
        btn_palette.clicked.connect(self.open_symbol_palette)

        btn_headers = QPushButton("Inserir cabeçalhos")
        btn_headers.setToolTip("Insere ou atualiza os cabeçalhos PGN padrão no topo do editor")
        btn_headers.clicked.connect(self.insert_default_headers)

        self._locale_box = NotationLocaleBox(lambda: self.notation_locale, lambda: self.main_line_locale)
        self._locale_box.locale_chosen_signal.connect(self._on_locale_chosen)
        self._locale_box.main_line_locale_chosen_signal.connect(self._on_main_line_locale_chosen)
        self._binder.scheduled_signal.connect(self._locale_box.check_paste)
        self.cmb_notation_locale = self._locale_box.combo
        self.cmb_main_line_locale = self._locale_box.main_line_combo
        self.btn_locale_hint = self._locale_box.hint_button

        toolbar.addWidget(lbl)
        toolbar.addStretch()
        toolbar.addWidget(self._locale_box)
        toolbar.addWidget(btn_headers)
        toolbar.addWidget(btn_palette)
        toolbar.addWidget(btn_clean)
        layout.addLayout(toolbar)

        self.game_bar = SingleGameBar()
        self.game_bar.toggled_signal.connect(self._on_single_game_toggled)
        self.game_bar.step_requested_signal.connect(self._step_single_game)
        layout.addWidget(self.game_bar)

        self.text_edit.renumber_paste = self._renumber_pasted_movetext
        self.text_edit.clean_text = self._clean
        editor_font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        editor_font.setPointSize(11)
        self.text_edit.setFont(editor_font)
        # A arvore de lances mora **aqui**, e nao do outro lado da janela: a
        # pergunta que ela responde ("em que variante estou?") aparece
        # enquanto se digita, e olhar para o outro extremo da tela a cada
        # duvida custa mais do que a resposta vale.
        self.pgn_tree = PgnTreePanel()
        self.pgn_tree.move_selected_signal.connect(self.focus_span)
        self.pgn_tree.comment_paste_requested_signal.connect(self._on_tree_comment_requested)

        self.body_splitter = QSplitter(Qt.Orientation.Vertical)
        self.body_splitter.addWidget(self.text_edit)
        self.body_splitter.addWidget(self.pgn_tree)
        self.body_splitter.setStretchFactor(0, 3)
        self.body_splitter.setStretchFactor(1, 2)
        self.body_splitter.setSizes([460, 260])
        layout.addWidget(self.body_splitter, 1)

        # Rodape de simbolos: sempre visivel, porque anotar e o gesto mais
        # repetido da transcricao e abrir um dialogo para cada `!` custa mais
        # do que o simbolo vale.
        self.nag_bar = NagBar()
        self.nag_bar.symbol_requested_signal.connect(self.insert_symbol_at_cursor)
        layout.addWidget(self.nag_bar)

        self.text_edit.textChanged.connect(self._on_text_changed)
        self.text_edit.cursorPositionChanged.connect(self._on_cursor_position_changed)

    def toggle_pgn_tree(self) -> bool:
        visible = not self.pgn_tree.isVisibleTo(self)
        self.pgn_tree.setVisible(visible)
        return visible

    def toggle_nag_bar(self) -> bool:
        # `isVisibleTo`, e nao `isVisible`: com a janela ainda nao mostrada --
        # ao restaurar o layout, e nos testes -- `isVisible` e sempre falso e
        # o interruptor so ligava.
        visible = not self.nag_bar.isVisibleTo(self)
        self.nag_bar.setVisible(visible)
        return visible

    @property
    def single_game(self) -> bool:
        return self.game_bar.check.isChecked()

    def set_single_game(self, enabled: bool) -> None:
        self.game_bar.check.setChecked(enabled)

    def _on_single_game_toggled(self, enabled: bool) -> None:
        self.ensure_current_analysis()
        self._show_single_game()
        self.single_game_changed_signal.emit(enabled)

    def go_to_segment(self, index: int):
        super().go_to_segment(index)
        self._single_game.scroll_to_top()

    def _step_single_game(self, delta: int) -> None:
        self.ensure_current_analysis()
        self.go_to_segment(self.analysis.active_index + delta)

    def _show_single_game(self) -> None:
        segment = self.active_segment()
        total = len(self.segments())
        self.game_bar.show_position(segment, total)
        if self.single_game and segment is not None and total > 1:
            self._single_game.show(segment, is_last=segment.index == total - 1)
        else:
            self._single_game.show_all()

    def shutdown(self):
        """Encerra a thread de analise. A janela chama isto ao fechar."""
        self.async_parser.shutdown()

    # ------------------------------------------------------------------
    # Estado lido pela janela: a analise na tela e como ela e pintada
    # ------------------------------------------------------------------

    @property
    def async_parser(self) -> AsyncParser:
        return self._binder.parser

    @property
    def analysis(self) -> DocumentAnalysis:
        return self._binder.analysis

    @property
    def current_ast(self) -> GameAST:
        return self._binder.current_ast

    @property
    def current_start_fen(self) -> str:
        return self._binder.current_start_fen

    @property
    def notation_locale(self) -> str:
        """O idioma da notacao do texto (`pt`, `en`, ...)."""
        return self.async_parser.config.locale

    @property
    def main_line_locale(self) -> str:
        """O idioma so da linha principal; vazio quando e o mesmo do texto."""
        return self.async_parser.config.main_line_locale

    @property
    def theme(self) -> str:
        return self._highlighting.theme

    @property
    def review_mode(self) -> bool:
        return self._highlighting.review_mode

    # ------------------------------------------------------------------
    # Documento
    # ------------------------------------------------------------------

    def document_text(self) -> str:
        return self.text_edit.toPlainText()

    def cursor_position(self) -> int:
        return self.text_edit.textCursor().position()

    def load_document_text(self, text: str, cursor_position: int = 0):
        """Carrega um documento novo (abrir/importar). Zera o historico de desfazer."""
        text = self._clean(text)
        # Carregar nao e editar: sem isto o `textChanged` do `setPlainText`
        # armava o timer, e a abertura fazia uma segunda analise completa (U-10).
        self._loading_document = True
        self._single_game.forget()
        try:
            self.text_edit.setPlainText(text)
        finally:
            self._loading_document = False
        self._binder.cancel_scheduled()
        cursor = self.text_edit.textCursor()
        cursor.setPosition(max(0, min(cursor_position, len(text))))
        self.text_edit.setTextCursor(cursor)
        self.text_edit.document().setModified(False)
        self._locale_box.check_new_document(text)
        # Ao abrir, so a partida sob o cursor e analisada aqui; as outras vao
        # sendo resumidas em segundo plano e a lista e o realce se completam
        # sozinhos (R-401). Antes o livro inteiro era analisado nesta thread:
        # 10 s para abrir um projeto de 1 MB.
        self._binder.parse(text)

    def open_symbol_palette(self):
        # Uma paleta so, reaberta: fechar so a esconde. Criar outra a cada
        # abertura deixava as anteriores vivas, filhas do painel.
        if self._symbol_palette_dialog is None:
            self._symbol_palette_dialog = SymbolPaletteDialog(self.insert_symbol_at_cursor, self)

        self._symbol_palette_dialog.show()
        self._symbol_palette_dialog.raise_()
        self._symbol_palette_dialog.activateWindow()

    def focus_span(self, start_index: int, end_index: int):
        if start_index < 0 or end_index < start_index:
            return

        self._suspend_cursor_sync = True
        try:
            cursor = self.text_edit.textCursor()
            cursor.setPosition(start_index)
            cursor.setPosition(end_index, QTextCursor.MoveMode.KeepAnchor)
            self.text_edit.setTextCursor(cursor)
            self.text_edit.centerCursor()
        finally:
            self._suspend_cursor_sync = False

        self.set_current_move_span(start_index, end_index)
        self.cursor_position_changed_signal.emit(self.text_edit.textCursor().position())

    def set_current_move_span(self, start_index: int | None, end_index: int | None):
        self._highlighting.set_current_move_span(start_index, end_index)

    def _on_text_changed(self):
        if self._highlighting.repainting or self._loading_document:
            return
        self.edited_signal.emit()
        self._binder.schedule()

    def _on_cursor_position_changed(self):
        position = self.text_edit.textCursor().position()
        self._binder.follow_cursor(position)

        # Dentro do debounce da digitacao, a analise na tela ainda e do texto
        # de antes das teclas: procurar o lance do cursor nos offsets dela
        # aponta um lance que o cursor nao visitou -- digitar `Nf3 Nc6 Bb5 a6 `
        # levava o tabuleiro de `a5` para `Be3`, `a4` e `Nbd2`, e refazer
        # tabuleiro e previa a cada salto era a maior volta da digitacao
        # (U-05, R-401). Quem tem os offsets do texto que esta na tela e a
        # analise a caminho, e e ela que avisa -- o mesmo motivo que ja faz
        # `follow_cursor` esperar (U-09).
        if self._binder.edited_since_analysis:
            self._cursor_move_pending = True
            return

        # A arvore segue o cursor mesmo quando a sincronia com o tabuleiro
        # esta suspensa: quem suspendeu foi um `focus_span`, e nesse caso o
        # cursor acabou de ir para o lance que se quer ver marcado ali.
        self.pgn_tree.select_at(position)

        if self._suspend_cursor_sync:
            return
        self.cursor_position_changed_signal.emit(position)

    def _show_analysis(self, analysis: DocumentAnalysis, same_game: bool):
        # Antes do realce, que pinta o que esta a vista.
        self._show_single_game()
        self._highlighting.show(analysis)
        if not same_game:
            self.pgn_tree.set_game(self.current_ast)
            self.pgn_tree.select_at(self.cursor_position())
        self.document_analyzed_signal.emit(analysis)
        if not same_game:
            self.text_parsed_signal.emit(self.current_ast)

        if self._cursor_move_pending:
            # Os movimentos do cursor que esta analise deixou por servir sao um
            # so: o que vale e onde o cursor esta agora.
            self._cursor_move_pending = False
            self._on_cursor_position_changed()

    # ------------------------------------------------------------------
    # Analise do texto na tela (R-301, R-302)
    # ------------------------------------------------------------------

    def reparse_now(self) -> GameAST:
        return self._binder.reparse_now()

    def ensure_current_analysis(self) -> None:
        """Antes de um gesto que le a arvore: a arvore tem de ser do texto que esta na tela.

        Dentro do debounce da digitacao a analise ainda e do texto anterior; um
        gesto estrutural calculado com os offsets dela edita o lugar errado (U-05).
        """
        self._binder.ensure_current()

    def analyze_whole_book(self) -> list[SegmentAnalysis]:
        """Analisa todas as partidas -- exportacao em lote e contagens da lista.

        Sao segundos num livro de 1 MB, na thread da interface: o cursor de
        espera avisa, e o resultado vale ate o texto ou a configuracao mudarem --
        buscar, exportar e o relatorio em seguida nao refazem o livro.
        """
        return self._binder.analyze_whole_book()

    def span_ref(self, start_index: int, end_index: int) -> SpanRef:
        """Referencia a um trecho da analise que esta na tela (alerta, registro)."""
        return SpanRef(self.analysis.raw_text, start_index, end_index)

    # ------------------------------------------------------------------
    # Configuracao do reconhecimento
    # ------------------------------------------------------------------

    def configure_recognition(
        self,
        locale: str,
        dictionary: dict[str, str],
        ignored_tokens,
        *,
        main_line_locale: str = "",
        reparse: bool = True,
    ):
        """Idioma, dicionario e silenciados de uma vez -- uma unica reanalise.

        `reparse=False` quando o texto vai ser trocado logo em seguida: reanalisar
        o texto **antigo** com a configuracao nova so produz um resultado que nao
        vale para nada -- e que reconciliava as decisoes do projeto novo contra o
        texto velho (U-01).
        """
        self._binder.configure(
            locale=locale, main_line_locale=main_line_locale, dictionary=dictionary, ignored_tokens=ignored_tokens
        )
        self._locale_box.show_locale()
        self._locale_box.show_main_line_locale()
        if reparse:
            self.reparse_now()

    def set_locale(self, locale: str):
        if locale == self.notation_locale:
            self._locale_box.show_locale()
            return
        self._binder.configure(locale=locale)
        self._locale_box.show_locale()
        self._locale_box.drop_suggestion(locale)
        self.reparse_now()

    def set_main_line_locale(self, locale: str) -> None:
        """Idioma so da linha principal; vazio volta a ler tudo no idioma do texto."""
        locale = locale or ""
        if locale != self.main_line_locale:
            self._binder.configure(main_line_locale=locale)
            self.reparse_now()
        self._locale_box.show_main_line_locale()

    def set_dictionary(self, dictionary):
        self._binder.configure(dictionary=dictionary)
        self.reparse_now()

    def set_ignored_tokens(self, tokens):
        self._binder.configure(ignored_tokens=tokens)
        self.reparse_now()

    def _on_locale_chosen(self, locale: str) -> None:
        self.set_locale(locale)
        self._locale_box.hide_hint()
        self.notation_locale_changed_signal.emit(locale)

    def _on_main_line_locale_chosen(self, locale: str) -> None:
        self.set_main_line_locale(locale)
        self.main_line_locale_changed_signal.emit(locale)

    # ------------------------------------------------------------------
    # Aparencia
    # ------------------------------------------------------------------

    def set_theme(self, theme: str):
        self.pgn_tree.set_theme(theme)
        self._highlighting.set_theme(theme)

    def set_editor_font(self, family: str, size: int):
        font = QFont(family, size)
        self.text_edit.setFont(font)

    def set_review_mode(self, enabled: bool):
        """Liga a dupla visao: confirmado apaga, tocado permanece."""
        self._highlighting.set_review_mode(enabled)

    def touch_counts(self) -> dict[str, int]:
        """`{confirmado, corrigido, por_conferir, nao_entendido}` do livro inteiro.

        Vem dos mesmos spans do realce, e por isso conta o **documento**, nao so
        a partida sob o cursor.
        """
        counts = {"confirmado": 0, "corrigido": 0, "por_conferir": 0, "nao_entendido": 0}
        names = {"valid": "confirmado", "fixed": "corrigido", "review": "por_conferir", "error": "nao_entendido"}
        for _start, _end, kind, _depth in self.analysis.highlight_spans:
            key = names.get(kind)
            if key:
                counts[key] += 1
        return counts
