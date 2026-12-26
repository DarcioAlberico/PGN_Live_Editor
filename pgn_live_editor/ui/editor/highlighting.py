"""Realce do editor (R-307, R-401).

Pinta a analise que esta na tela: os lances pela profundidade e pelo que o
programa fez com eles, os delimitadores pelo aninhamento; e marca o lance
corrente e o par do delimitador sob o cursor. Num documento grande pinta so
as partidas perto da area visivel, e acompanha a rolagem.
"""

from collections.abc import Callable, Sequence
from functools import lru_cache

from PyQt6.QtCore import QPoint, QTimer
from PyQt6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat, QTextCursor
from PyQt6.QtWidgets import QPlainTextEdit, QTextEdit

from ...core.game_splitter import GameSegment
from ...services.parse_worker import DocumentAnalysis
from ...services.preferences_service import THEME_DARK
from ..theme import color_for_depth, palette_of

#: Partidas com o realce de delimitadores guardado. Sem limite, cada tecla
#: deixava uma entrada nova (o corpo da partida muda) e o cache so crescia (U-10).
DELIMITER_CACHE_LIMIT = 256

Ranges = list[tuple[int, int, QTextCharFormat]]


class EditorHighlighting:
    # Acima disto, o realce cobre so as partidas perto do que esta na tela, e
    # acompanha a rolagem (R-401): realcar um livro de 1 MB inteiro eram 150
    # mil intervalos e ~1 s na thread da interface a cada analise que chegava.
    HIGHLIGHT_WINDOW_TEXT_CHARS = 200_000
    #: A folga da janela, em telas do editor de cada lado do que esta visivel.
    #: Ela existe para que rolar nao mostre texto sem cor, e por isso a unidade
    #: dela e a tela, nao o caractere: com os 30 000 caracteres fixos de antes,
    #: um editor de 922 caracteres visiveis pintava ~66 telas de texto -- 9 700
    #: intervalos e 260 blocos repintados a cada analise que chegava, 20 a 40 ms
    #: na thread da interface ao digitar num livro de 1 MB (R-401).
    HIGHLIGHT_WINDOW_SCREENS = 3
    #: Piso da tela: um editor ainda sem leiaute (nos testes, antes do `show`)
    #: diz que nada esta visivel, e sem piso ficaria sem folga nenhuma.
    HIGHLIGHT_SCREEN_FLOOR_CHARS = 2_000

    def __init__(self, text_edit: QPlainTextEdit):
        self._text_edit = text_edit
        self._highlighter = MoveHighlighter(text_edit.document())
        self.theme = THEME_DARK
        # Dupla visao: quando ligada, o realce apaga o que so foi confirmado.
        self.review_mode = False
        self.current_move_span: tuple[int, int] | None = None
        # A analise pintada agora: tema, dupla visao e rolagem repintam ela.
        self._analysis = DocumentAnalysis()
        self._window: tuple[int, int] | None = None
        self._delimiter_pairs: dict[int, int] = {}
        self._scroll_timer = QTimer(text_edit)
        self._scroll_timer.setSingleShot(True)
        self._scroll_timer.setInterval(60)
        self._scroll_timer.timeout.connect(self._on_scrolled)
        text_edit.verticalScrollBar().valueChanged.connect(lambda _value: self._scroll_timer.start())

    @property
    def repainting(self) -> bool:
        """Recolorir faz o Qt avisar `textChanged`; quem escuta precisa saber que nao foi edicao (U-07)."""
        return self._highlighter.applying

    def show(self, analysis: DocumentAnalysis) -> None:
        """Pinta a analise nova do texto que esta na tela."""
        self._analysis = analysis
        if not analysis.raw_text.strip():
            self.current_move_span = None
        self._paint()

    def set_theme(self, theme: str) -> None:
        self.theme = theme
        self._paint()

    def set_review_mode(self, enabled: bool) -> None:
        if enabled == self.review_mode:
            return
        self.review_mode = enabled
        self._paint()

    def set_current_move_span(self, start_index: int | None, end_index: int | None) -> None:
        if start_index is None or end_index is None or start_index < 0 or end_index < start_index:
            self.current_move_span = None
        else:
            self.current_move_span = (start_index, end_index)

        # So a selecao muda aqui. Refazer o realce sintatico do documento
        # inteiro a cada movimento do cursor custava O(blocos x lances).
        self._mark_cursor()

    def _paint(self) -> None:
        """Realce do **livro inteiro**, e nao so da partida sob o cursor.

        As partidas que nao estao sendo editadas vem do resumo em cache, ja
        deslocado para a posicao atual delas -- por isso elas nao apagam quando
        uma edicao acima empurra o texto.
        """
        analysis = self._analysis
        # Corrigido, duvidoso e nao entendido mantem a **sua** cor, e nao a da
        # profundidade: "o programa mexeu aqui" vale mais do que "isto e uma
        # sub-variante", e o recuo do texto continua dizendo a profundidade.
        if len(analysis.raw_text) > self.HIGHLIGHT_WINDOW_TEXT_CHARS and analysis.segments:
            visible = self._visible_range()
            margin = self._window_margin(visible)
            low = max(0, visible[0] - margin)
            high = min(len(analysis.raw_text), visible[1] + margin)
            self._window = (low, high)
            spans = analysis.highlight_spans_between(low, high)
            delimiter_segments = analysis.segments_between(low, high)
        else:
            self._window = None
            spans = analysis.highlight_spans
            delimiter_segments = analysis.segments
        format_for = _span_formats(self.theme, self.review_mode)
        ranges = [(start, end, format_for(kind, depth)) for start, end, kind, depth in spans]
        delimiter_ranges, self._delimiter_pairs = _delimiter_highlight_data(delimiter_segments, self.theme)
        ranges.extend(delimiter_ranges)
        self._highlighter.set_ranges(ranges)
        self._mark_cursor()

    def _visible_range(self) -> tuple[int, int]:
        """Do primeiro ao ultimo caractere visivel no editor."""
        region = self._shown_region()
        if region is not None:
            # Uma partida por vez: abaixo dela nao ha nada, e perguntar o que
            # esta no pe da tela devolve o fim do livro.
            return region
        viewport = self._text_edit.viewport()
        top = self._text_edit.cursorForPosition(QPoint(0, 0)).position()
        bottom = self._text_edit.cursorForPosition(QPoint(viewport.width(), viewport.height())).position()
        return (min(top, bottom), max(top, bottom))

    def _shown_region(self) -> tuple[int, int] | None:
        region = getattr(self._text_edit, "visible_region", None)
        return region() if region else None

    def _window_margin(self, visible: tuple[int, int]) -> int:
        """Quanto texto pintar de cada lado do visivel, em telas do editor."""
        if self._shown_region() is not None:
            return 0
        screen = max(visible[1] - visible[0], self.HIGHLIGHT_SCREEN_FLOOR_CHARS)
        return screen * self.HIGHLIGHT_WINDOW_SCREENS

    def _on_scrolled(self) -> None:
        window = self._window
        if window is None:
            return
        low, high = self._visible_range()
        # So refaz quando a tela chega a uma tela da borda do que ja esta realcado.
        margin = self._window_margin((low, high)) // self.HIGHLIGHT_WINDOW_SCREENS
        if (
            low - margin < window[0]
            and window[0] > 0
            or high + margin > window[1]
            and window[1] < len(self._analysis.raw_text)
        ):
            self._paint()

    def _mark_cursor(self) -> None:
        """Realce o lance e o delimitador correspondente sob o cursor."""
        selections: list[QTextEdit.ExtraSelection] = []

        if self.current_move_span:
            fmt_current = QTextCharFormat()
            fmt_current.setBackground(QColor(palette_of(self.theme)["current_move"]))
            start_index, end_index = self.current_move_span
            selections.append(self._make_selection(start_index, end_index, fmt_current))

        delimiter = self._delimiter_at_cursor()
        if delimiter is not None:
            colors = palette_of(self.theme)
            fmt_delimiter = QTextCharFormat()
            fmt_delimiter.setBackground(QColor(colors["current_move"]))
            fmt_delimiter.setForeground(QColor(colors["text"]))
            fmt_delimiter.setFontWeight(QFont.Weight.Bold)
            selections.append(self._make_selection(delimiter, delimiter + 1, fmt_delimiter))

            pair = self._delimiter_pairs.get(delimiter)
            if pair is not None:
                selections.append(self._make_selection(pair, pair + 1, fmt_delimiter))

        self._text_edit.setExtraSelections(selections)

    def _make_selection(
        self, start_index: int, end_index: int, text_format: QTextCharFormat
    ) -> QTextEdit.ExtraSelection:
        selection = QTextEdit.ExtraSelection()
        selection.cursor = self._text_edit.textCursor()
        selection.cursor.setPosition(start_index)
        selection.cursor.setPosition(end_index, QTextCursor.MoveMode.KeepAnchor)
        selection.format = text_format
        return selection

    def _delimiter_at_cursor(self) -> int | None:
        position = self._text_edit.textCursor().position()
        document = self._text_edit.document()
        # Um caractere do documento, sem copiar o documento inteiro (era um
        # `toPlainText()` de 1 MB por movimento do cursor).
        length = document.characterCount() - 1
        for candidate in (position, position - 1):
            if 0 <= candidate < length and document.characterAt(candidate) in "(){}":
                return candidate
        return None


def _span_formats(theme: str, review_mode: bool) -> Callable[[str, int], QTextCharFormat]:
    """O formato de um span do realce, pelo tipo (`valid`, `fixed`, ...) e pela profundidade."""
    colors = palette_of(theme)

    fmt_fixed = QTextCharFormat()
    fmt_fixed.setForeground(QColor(colors["fixed"]))
    fmt_fixed.setUnderlineStyle(QTextCharFormat.UnderlineStyle.SingleUnderline)
    fmt_fixed.setUnderlineColor(QColor(colors["fixed_underline"]))
    fmt_fixed.setFontWeight(QFont.Weight.Bold)

    fmt_fixed_variation = QTextCharFormat(fmt_fixed)
    fmt_fixed_variation.setFontWeight(QFont.Weight.Normal)

    # Pontilhado: aplicado em carater provisorio, pendente de conferencia.
    fmt_review = QTextCharFormat()
    fmt_review.setForeground(QColor(colors["review"]))
    fmt_review.setUnderlineStyle(QTextCharFormat.UnderlineStyle.DotLine)
    fmt_review.setUnderlineColor(QColor(colors["review"]))
    fmt_review.setFontWeight(QFont.Weight.Bold)

    fmt_review_variation = QTextCharFormat(fmt_review)
    fmt_review_variation.setFontWeight(QFont.Weight.Normal)

    fmt_error = QTextCharFormat()
    fmt_error.setUnderlineStyle(QTextCharFormat.UnderlineStyle.WaveUnderline)
    fmt_error.setUnderlineColor(QColor(colors["error_underline"]))
    fmt_error.setForeground(QColor(colors["error_text"]))
    fmt_error.setFontWeight(QFont.Weight.Bold)

    fmt_error_variation = QTextCharFormat(fmt_error)
    fmt_error_variation.setFontWeight(QFont.Weight.Normal)

    touched = {
        ("fixed", False): fmt_fixed,
        ("fixed", True): fmt_fixed_variation,
        ("review", False): fmt_review,
        ("review", True): fmt_review_variation,
        ("error", False): fmt_error,
        ("error", True): fmt_error_variation,
    }

    # Um formato por profundidade, criado sob demanda: um livro tem quatro
    # ou cinco niveis, nao trinta, e construir tudo de antemao seria gastar
    # com o que nao aparece.
    valid_by_depth: dict[int, QTextCharFormat] = {}

    def format_for(kind: str, depth: int) -> QTextCharFormat:
        if kind != "valid":
            return touched[(kind, depth > 0)]
        if depth not in valid_by_depth:
            text_format = QTextCharFormat()
            if review_mode:
                # Dupla visao (SPEC 5, fase 5): a pergunta deixa de ser "o
                # que e lance?" e passa a ser "onde o programa **mexeu**?".
                # Tudo que ele apenas confirmou apaga -- inclusive a cor de
                # profundidade, que aqui so atrapalharia.
                text_format.setForeground(QColor(colors["confirmed_dimmed"]))
            else:
                text_format.setForeground(QColor(color_for_depth(theme, depth)))
                # So a linha principal em negrito: e o fio que se segue
                # quando os olhos passam pela pagina.
                text_format.setFontWeight(QFont.Weight.Bold if depth == 0 else QFont.Weight.Normal)
            valid_by_depth[depth] = text_format
        return valid_by_depth[depth]

    return format_for


def _delimiter_highlight_data(segments: Sequence[GameSegment], theme: str) -> tuple[Ranges, dict[int, int]]:
    """Retorna realce e pares de `{}`, `()` apenas no movetext das partidas."""
    ranges: Ranges = []
    pairs: dict[int, int] = {}
    for segment in segments:
        segment_ranges, segment_pairs = segment_delimiters(segment.body, theme)
        offset = segment.raw_offset
        ranges.extend((start + offset, end + offset, text_format) for start, end, text_format in segment_ranges)
        pairs.update({start + offset: end + offset for start, end in segment_pairs.items()})
    return ranges, pairs


@lru_cache(maxsize=DELIMITER_CACHE_LIMIT)
def segment_delimiters(body: str, theme: str) -> tuple[tuple[tuple[int, int, QTextCharFormat], ...], dict[int, int]]:
    """Realce e pares de `{}`, `()` no movetext de uma partida, em posicoes relativas ao corpo.

    Guardado por corpo: as partidas que a tecla nao tocou voltam do cache,
    so deslocadas para onde estao agora.
    """
    stack: list[tuple[str, int]] = []
    in_comment = False
    ranges: Ranges = []
    pairs: dict[int, int] = {}

    for position, char in enumerate(body):
        if in_comment:
            if char == "}":
                in_comment = False
                ranges.append((position, position + 1, _delimiter_format(theme, len(stack))))
                if stack and stack[-1][0] == "{":
                    _opening, opening_position = stack.pop()
                    pairs[opening_position] = position
                    pairs[position] = opening_position
            continue

        if char == "{":
            in_comment = True
            stack.append((char, position))
            ranges.append((position, position + 1, _delimiter_format(theme, len(stack) - 1)))
        elif char == "(":
            stack.append((char, position))
            ranges.append((position, position + 1, _delimiter_format(theme, len(stack) - 1)))
        elif char == ")":
            depth = max(0, len(stack) - 1)
            ranges.append((position, position + 1, _delimiter_format(theme, depth)))
            if stack and stack[-1][0] == "(":
                _opening, opening_position = stack.pop()
                pairs[opening_position] = position
                pairs[position] = opening_position

    return tuple(ranges), pairs


@lru_cache(maxsize=32)
def _delimiter_format(theme: str, depth: int) -> QTextCharFormat:
    text_format = QTextCharFormat()
    # A cor do delimitador acompanha a mesma escala visual das variantes.
    text_format.setForeground(QColor(color_for_depth(theme, depth)))
    return text_format


class MoveHighlighter(QSyntaxHighlighter):
    """Realce sintatico com os ranges pre-indexados por bloco.

    A versao anterior varria a lista inteira de lances para cada bloco do
    documento, o que dava O(blocos x lances) a cada rehighlight.
    """

    def __init__(self, document):
        super().__init__(document)
        self._ranges_by_block: dict[int, Ranges] = {}
        # Ligado enquanto o realce e reaplicado: o Qt avisa `textChanged` por
        # isso, e quem escuta precisa saber que nao foi edicao (U-07).
        self.applying = False

    def set_ranges(self, ranges):
        self.applying = True
        try:
            self._set_ranges(ranges)
        finally:
            self.applying = False

    def _set_ranges(self, ranges):
        document = self.document()
        indexed: dict[int, Ranges] = {}

        for start_index, end_index, text_format in ranges:
            first_block = document.findBlock(start_index)
            if not first_block.isValid():
                continue

            block = first_block
            while block.isValid() and block.position() < end_index:
                indexed.setdefault(block.blockNumber(), []).append((start_index, end_index, text_format))
                block = block.next()

        # `rehighlight()` percorre todos os blocos do documento. Em um livro
        # grande, porém, quase sempre só uma pequena parte dos ranges mudou
        # depois de uma tecla. Reaplicar apenas os blocos cujo índice mudou
        # mantém a formatação incremental e evita congelar o editor ao fim do
        # debounce do parser.
        changed_blocks = set(self._ranges_by_block) | set(indexed)
        changed_blocks = {
            block_number
            for block_number in changed_blocks
            if self._ranges_by_block.get(block_number) != indexed.get(block_number)
        }
        self._ranges_by_block = indexed

        for block_number in changed_blocks:
            block = document.findBlockByNumber(block_number)
            if block.isValid():
                self.rehighlightBlock(block)

    def highlightBlock(self, text: str):
        block_ranges = self._ranges_by_block.get(self.currentBlock().blockNumber())
        if not block_ranges:
            return

        block_start = self.currentBlock().position()
        for start_index, end_index, text_format in block_ranges:
            local_start = max(0, start_index - block_start)
            local_end = min(len(text), end_index - block_start)
            if local_end > local_start:
                self.setFormat(local_start, local_end - local_start, text_format)
