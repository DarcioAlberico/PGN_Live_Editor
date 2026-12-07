"""O texto na tela ligado a analise dele (R-301, U-09, U-10).

Digitar agenda uma analise em segundo plano; um gesto pede uma na hora. Um
resultado so e aplicado se for do texto que esta na tela, e a partida so e
anunciada de novo quando mudou.
"""

import chess
from PyQt6.QtCore import QObject, Qt, QTimer
from PyQt6.QtCore import pyqtSignal as Signal
from PyQt6.QtWidgets import QApplication, QPlainTextEdit

from ...core.parser import GameAST
from ...services.parse_worker import AsyncParser, DocumentAnalysis, ParseConfig, SegmentAnalysis


class AnalysisBinder(QObject):
    #: Uma analise do texto na tela foi aplicada; o `bool` diz se a partida e a mesma de antes.
    applied_signal = Signal(object, bool)
    #: O texto que vai para a analise em segundo plano (copiado uma vez, aqui).
    scheduled_signal = Signal(str)

    def __init__(self, text_edit: QPlainTextEdit, parent: QObject | None = None):
        super().__init__(parent)
        self._text_edit = text_edit
        self.parser = AsyncParser(ParseConfig.build(locale="pt"), parent=self)
        self.parser.analysis_ready_signal.connect(self._on_background_analysis)

        self.analysis = DocumentAnalysis()
        self.current_ast = GameAST()
        self.current_start_fen = chess.STARTING_FEN
        # A ultima analise do livro inteiro, com o texto e a configuracao dela.
        self._whole_book: tuple[tuple, list[SegmentAnalysis]] | None = None
        self._edited_since_analysis = False
        # O que a arvore e o tabuleiro mostram agora (ver `_apply`).
        self._applied_game_key: tuple | None = None
        self._schedule_timer = QTimer(self)
        self._schedule_timer.setSingleShot(True)
        self._schedule_timer.timeout.connect(self._dispatch_scheduled)
        # `contentsChange`, e nao o `textChanged` do painel: o Qt avisa a troca
        # de caracteres **antes** do `cursorPositionChanged`, e e nessa ordem
        # que quem segue o cursor precisa saber que os offsets da analise
        # acabaram de ficar velhos. Tambem nao dispara quando o realce repinta,
        # que nao muda caractere nenhum (U-07).
        document = text_edit.document()
        if document is not None:
            document.contentsChange.connect(self._on_contents_change)

    def _cursor_position(self) -> int:
        return self._text_edit.textCursor().position()

    @property
    def edited_since_analysis(self) -> bool:
        """A analise na tela e mais velha que o texto, logo os offsets dela nao valem.

        Saber isto sem comparar o documento inteiro -- `ensure_current` copia
        1 MB -- e o que permite a um gesto por tecla decidir se pode usar os
        offsets da analise que esta na tela.
        """
        return self._edited_since_analysis

    # ------------------------------------------------------------------
    # Digitacao
    # ------------------------------------------------------------------

    def _on_contents_change(self, _position: int, removed: int, added: int) -> None:
        # A analise na tela deixou de ser a do texto. Saber isto sem comparar o
        # documento inteiro (uma copia de 1 MB por movimento do cursor).
        if removed or added:
            self._edited_since_analysis = True

    def schedule(self) -> None:
        # A analise sai da thread de UI enquanto se digita; o resultado so e
        # aplicado se ainda corresponder ao texto que esta na tela. Nao copie o
        # documento aqui: `toPlainText()` seria O(tamanho do livro) por tecla.
        interval = self.parser.FAST_DEBOUNCE_MS
        document = self._text_edit.document()
        if document is not None and document.characterCount() > self.parser.SMALL_DOCUMENT_BYTES:
            interval = self.parser.SLOW_DEBOUNCE_MS
        self._schedule_timer.start(interval)

    def cancel_scheduled(self) -> None:
        self._schedule_timer.stop()
        self.parser.cancel_pending()

    def _dispatch_scheduled(self) -> None:
        text = self._text_edit.toPlainText()
        self.scheduled_signal.emit(text)
        self.parser.schedule(text, self._cursor_position())

    def _on_background_analysis(self, analysis: DocumentAnalysis) -> None:
        # O texto pode ter mudado enquanto a thread trabalhava: nesse caso ja ha
        # um pedido mais novo a caminho e este resultado nao vale nada.
        if analysis.raw_text != self._text_edit.toPlainText():
            return
        self._apply(analysis)

    # ------------------------------------------------------------------
    # Analise na hora
    # ------------------------------------------------------------------

    def parse(self, text: str) -> None:
        """Analisa `text` -- o que esta na tela -- agora, na posicao do cursor."""
        self._apply(self.parser.parse_now(text, self._cursor_position()))

    def reparse_now(self) -> GameAST:
        self.cancel_scheduled()
        self.parse(self._text_edit.toPlainText())
        return self.current_ast

    def ensure_current(self) -> None:
        if self.analysis.raw_text != self._text_edit.toPlainText():
            self.reparse_now()

    def follow_cursor(self, position: int) -> None:
        # Ao entrar noutra partida do livro, o tabuleiro e o preview passam a
        # segui-la. Vem do cache, entao não há custo de analise aqui. So vale
        # com a analise do texto **atual**: com o texto mudado e a analise ainda
        # a caminho, os offsets das partidas estao velhos e cada passo do cursor
        # disparava uma analise sincrona completa (U-09); a que esta a caminho
        # ja traz a partida certa.
        if (
            self.analysis.segments
            and not self._edited_since_analysis
            and self.analysis.active_index != self._segment_index_at(position)
        ):
            self.parse(self._text_edit.toPlainText())

    def _segment_index_at(self, position: int) -> int:
        segment = self.analysis.segment_at(position)
        return segment.index if segment else 0

    def analyze_whole_book(self) -> list[SegmentAnalysis]:
        raw_text = self._text_edit.toPlainText()
        key = (raw_text, self.parser.config)
        if self._whole_book is not None and self._whole_book[0] == key:
            return self._whole_book[1]
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            analyses = self.parser.pipeline.analyze_all(raw_text)
            self.parse(raw_text)
        finally:
            QApplication.restoreOverrideCursor()
        self._whole_book = (key, analyses)
        return analyses

    def configure(self, **changes) -> None:
        """Troca parte da configuracao do reconhecimento; quem chama reanalisa."""
        config = self.parser.config
        self.parser.configure(
            ParseConfig.build(
                locale=changes.get("locale", config.locale),
                main_line_locale=changes.get("main_line_locale", config.main_line_locale),
                dictionary=changes.get("dictionary", config.dictionary_map),
                ignored_tokens=changes.get("ignored_tokens", config.ignored_tokens),
                separator_pattern=changes.get("separator_pattern", config.separator_pattern),
            )
        )

    def _apply(self, analysis: DocumentAnalysis) -> None:
        # Quem chama garante que a analise e do texto que esta na tela.
        self._edited_since_analysis = False
        self.analysis = analysis
        # A mesma partida, no mesmo lugar e com a mesma configuracao (o
        # preenchimento do livro chegando, por exemplo): arvore, tabuleiro e
        # alertas ja mostram exatamente isto. Refaze-los era o maior pico na
        # thread da interface a cada analise que chegava (R-401).
        active = analysis.active
        game_key = (
            (active.segment.raw_offset, active.segment.body, tuple(active.segment.headers.items()), active.start_fen)
            if active is not None
            else None,
            self.parser.config,
        )
        same_game = game_key == self._applied_game_key and analysis.raw_text.strip() != ""
        self._applied_game_key = game_key
        if not same_game:
            self.current_ast = analysis.ast
            self.current_start_fen = analysis.start_fen
        self.applied_signal.emit(analysis, same_game)
