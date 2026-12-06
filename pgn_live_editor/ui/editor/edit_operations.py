"""As mudancas de texto que partem do painel, cada uma um passo so de desfazer.

`EditOperations` e uma das partes do `EditorPanel` (R-602) e so usa a API
publica dele: `text_edit`, `current_ast`, `document_text()`,
`cursor_position()`, `reparse_now()`, `ensure_current_analysis()`,
`analyze_whole_book()`, os sinais e o que `CursorContext` responde. Nao
guarda estado.
"""

import re
from typing import TYPE_CHECKING, cast

import chess
from PyQt6.QtGui import QGuiApplication, QTextCursor

from ...core.book_import import BookImportOptions, convert_book_text
from ...core.fen_tools import normalize_diagram_marks, set_start_fen
from ...core.layout import flatten_variations, indent_variations
from ...core.paste_cleanup import clean_pdf_text
from ...core.pgn_headers import insert_or_replace_headers, upsert_headers
from ...core.revision import SpanRef
from ...core.text_hygiene import replace_lone_surrogates
from ...core.text_insertion import build_board_move_insertion
from ...core.text_ops import (
    OperationResult,
    TextEdit,
    check_balance,
    convert_to_algebraic,
    insert_comment,
    paragraph_to_comment,
    renumber_document,
    unwrap_at,
    wrap_as_comment,
    wrap_as_variation,
)

if TYPE_CHECKING:
    from ..editor_panel import EditorPanel


class EditOperations:
    def _clean(self, text: str) -> str:
        """Toda porta de entrada de texto passa por aqui (R-107)."""
        cleaned, count = replace_lone_surrogates(text)
        if count:
            self.invalid_characters_replaced.emit(count)
            self.status_message_signal.emit(
                f"{count} caractere(s) inválido(s) trocado(s) por '�' -- confira os alertas."
            )
        return cleaned

    # ------------------------------------------------------------------
    # Texto
    # ------------------------------------------------------------------

    def replace_all_text(self, new_text: str):
        """Substitui todo o texto **preservando o historico de desfazer**.

        Usar sempre isto no lugar de `setPlainText` para transformacoes do
        proprio usuario: `setPlainText` apaga a pilha de Ctrl+Z e joga o cursor
        para o inicio, o que ja custou trabalho perdido em capítulos grandes.
        """
        new_text = self._clean(new_text)
        if new_text == self.text_edit.toPlainText():
            return

        previous_position = self.text_edit.textCursor().position()
        scrollbar = self.text_edit.verticalScrollBar()
        previous_scroll = scrollbar.value()

        cursor = self.text_edit.textCursor()
        cursor.beginEditBlock()
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.insertText(new_text)
        cursor.endEditBlock()

        restored = self.text_edit.textCursor()
        restored.setPosition(max(0, min(previous_position, len(new_text))))
        self.text_edit.setTextCursor(restored)
        scrollbar.setValue(previous_scroll)

    def replace_span(self, start_index: int, end_index: int, replacement: str):
        """Troca um trecho do texto bruto, de forma undoavel."""
        if start_index < 0 or end_index < start_index:
            return
        replacement = self._clean(replacement)

        cursor = self.text_edit.textCursor()
        cursor.beginEditBlock()
        cursor.setPosition(start_index)
        cursor.setPosition(end_index, QTextCursor.MoveMode.KeepAnchor)
        cursor.insertText(replacement)
        cursor.endEditBlock()
        self.text_edit.setTextCursor(cursor)
        self.reparse_now()

    def action_join_lines(self):
        text = self.text_edit.toPlainText()
        clean_text = re.sub(r"(?<!\n)\n(?!\n)", " ", text)
        self.replace_all_text(clean_text)

    def insert_symbol_at_cursor(self, symbol: str):
        cursor = self.text_edit.textCursor()
        cursor.insertText(symbol)
        self.text_edit.setTextCursor(cursor)
        self.text_edit.setFocus()

    def insert_text_at(self, position: int, text: str):
        """Insere em `position` (e deixa o cursor depois do texto inserido)."""
        cursor = self.text_edit.textCursor()
        cursor.setPosition(max(0, min(position, len(self.document_text()))))
        self.text_edit.setTextCursor(cursor)
        self.insert_text_at_cursor(text)

    def insert_text_at_cursor(self, text: str):
        if not text:
            return
        text = self._clean(text)

        cursor = self.text_edit.textCursor()
        cursor.insertText(text)
        self.text_edit.setTextCursor(cursor)
        self.text_edit.setFocus()
        self.reparse_now()

    def insert_default_headers(self):
        updated_text = insert_or_replace_headers(self.text_edit.toPlainText())
        self.replace_all_text(updated_text)
        self.text_edit.setFocus()
        self.reparse_now()

    def insert_board_move(self, san: str, is_white_turn: bool, fullmove_number: int):
        cursor = self.text_edit.textCursor()
        start = cursor.selectionStart()
        end = cursor.selectionEnd()
        insertion = build_board_move_insertion(
            self.text_edit.toPlainText(),
            start,
            end,
            san,
            chess.WHITE if is_white_turn else chess.BLACK,
            fullmove_number,
        )

        cursor.insertText(insertion)
        self.text_edit.setTextCursor(cursor)
        self.text_edit.setFocus()
        self.reparse_now()

    # ------------------------------------------------------------------
    # Trechos conferidos (R-302)
    # ------------------------------------------------------------------

    def replace_ref(self, ref: SpanRef, replacement: str) -> bool:
        """`replace_span` no lugar onde o trecho esta agora; `False` se ele mudou."""
        located = ref.locate(self.document_text())
        if located is None:
            return False
        self.replace_span(*located, replacement)
        return True

    def wrap_ref_as_comment(self, ref: SpanRef) -> bool:
        located = ref.locate(self.document_text())
        if located is None:
            return False
        self.wrap_span_as_comment(*located)
        return True

    def wrap_span_as_comment(self, start_index: int, end_index: int):
        """Envolve um trecho do texto bruto em chaves, de forma undoavel."""
        text = self.text_edit.toPlainText()
        if start_index < 0 or end_index > len(text) or end_index <= start_index:
            return
        self.replace_span(start_index, end_index, "{" + text[start_index:end_index] + "}")

    # ------------------------------------------------------------------
    # Gestos de edicao estrutural (Fase 3)
    # ------------------------------------------------------------------

    def apply_operation(self, result: OperationResult) -> str:
        """Aplica um gesto inteiro num unico bloco de desfazer."""
        if not result.ok:
            return result.message

        cursor = self.text_edit.textCursor()
        cursor.beginEditBlock()
        for edit in sorted(result.edits, key=lambda item: item.start, reverse=True):
            cursor.setPosition(edit.start)
            cursor.setPosition(edit.end, QTextCursor.MoveMode.KeepAnchor)
            cursor.insertText(edit.replacement)
        cursor.endEditBlock()

        if result.select_start is not None and result.select_end is not None:
            selection = self.text_edit.textCursor()
            selection.setPosition(result.select_start)
            selection.setPosition(result.select_end, QTextCursor.MoveMode.KeepAnchor)
            self.text_edit.setTextCursor(selection)

        self.text_edit.setFocus()
        self.reparse_now()
        return result.message

    def _selection(self) -> tuple[int, int]:
        cursor = self.text_edit.textCursor()
        return (cursor.selectionStart(), cursor.selectionEnd())

    def action_wrap_comment(self) -> str:
        start, end = self._selection()
        return self.apply_operation(wrap_as_comment(self.document_text(), start, end))

    def action_wrap_variation(self) -> str:
        self.ensure_current_analysis()
        start, end = self._selection()
        return self.apply_operation(wrap_as_variation(self.document_text(), start, end, self.current_ast))

    def action_convert_to_algebraic(self) -> str:
        """A selecao -- ou, sem selecao, a linha do cursor -- passa para algebrica."""
        # Esta parte e sempre o painel inteiro (R-602), e so aqui isso esta
        # dito em tipo: a catraca da `ui/` nao aceita erro novo (R-703), e todo
        # `self.<api do painel>` e um. Os gestos antigos ainda nao dizem.
        panel = cast("EditorPanel", self)
        panel.ensure_current_analysis()
        cursor = panel.text_edit.textCursor()
        if cursor.hasSelection():
            start, end = cursor.selectionStart(), cursor.selectionEnd()
        else:
            block = cursor.block()
            start, end = block.position(), block.position() + block.length() - 1
        return panel.apply_operation(convert_to_algebraic(panel.document_text(), start, end, panel.current_ast))

    def action_unwrap(self) -> str:
        return self.apply_operation(unwrap_at(self.document_text(), self.cursor_position()))

    def action_paragraph_to_comment(self) -> str:
        self.ensure_current_analysis()
        return self.apply_operation(
            paragraph_to_comment(self.document_text(), self.cursor_position(), self.current_ast)
        )

    # ------------------------------------------------------------------
    # Comentario no lance escolhido
    # ------------------------------------------------------------------

    def paste_comment_on_move(self, body: str, *, before: bool, node_id: str | None = None) -> str:
        """Cola prosa como comentario de um lance -- o da arvore, ou o do cursor."""
        move = self.move_by_node_id(node_id) if node_id else self.move_at_cursor()
        if move is None:
            return "Escolha o lance na árvore, ou ponha o cursor nele, para colar o comentário."
        return self.apply_operation(insert_comment(self.document_text(), move, body, before=before))

    def action_paste_comment(self, before: bool, node_id: str | None = None) -> str:
        """Ctrl+Alt+A / Ctrl+Alt+D -- a area de transferencia vira comentario."""
        return self.paste_comment_on_move(QGuiApplication.clipboard().text(), before=before, node_id=node_id)

    def _on_tree_comment_requested(self, node_id: str, before: bool):
        self.status_message_signal.emit(self.action_paste_comment(before, node_id))

    def action_renumber(self) -> str:
        """Ctrl+R -- renumera o **livro inteiro**, nao so a partida sob o cursor."""
        text = self.document_text()
        edits: list[TextEdit] = []
        for analysis in self.analyze_whole_book():
            edits.extend(renumber_document(text, analysis.ast).edits)

        if not edits:
            return "A numeração já está correta."
        return self.apply_operation(OperationResult(edits, f"{len(edits)} número(s) de lance corrigido(s)."))

    def action_indent_variations(self) -> str:
        """Ctrl+T -- uma variante por linha, recuada pela profundidade."""
        return self.apply_operation(indent_variations(self.document_text(), self.segments()))

    def action_flatten_variations(self) -> str:
        """Ctrl+Shift+T -- o inverso, para voltar ao movetext corrido."""
        return self.apply_operation(flatten_variations(self.document_text(), self.segments()))

    def action_normalize_diagrams(self) -> str:
        return self.apply_operation(normalize_diagram_marks(self.document_text()))

    def action_set_start_fen(self, fen: str) -> str:
        """Grava a posicao do tabuleiro como inicio da partida sob o cursor."""
        region_start, region_end = self.active_region()
        return self.apply_operation(set_start_fen(self.document_text(), fen, region_start, region_end))

    def action_apply_headers(self, headers: dict[str, str]) -> str:
        """Reescreve o bloco de cabecalhos da partida sob o cursor."""
        text = self.document_text()
        region_start, region_end = self.active_region()

        segment = self.active_segment()
        current = dict(segment.headers) if segment else {}
        # Um cabecalho que existia e voltou vazio deve sumir, nao virar `""`.
        updates: dict[str, str | None] = {tag: None for tag in current if tag not in headers}
        updates.update(headers)

        change = upsert_headers(text, updates, region_start, region_end)
        if change is None:
            return "Os cabeçalhos já estão assim."

        start, end, block = change
        return self.apply_operation(OperationResult([TextEdit(start, end, block)], "Cabeçalhos atualizados."))

    def action_convert_book_text(self, options: BookImportOptions | None = None, converted: str | None = None) -> str:
        """Converte o documento (ou a selecao) de texto de livro em movetext.

        Se `converted` vier pronto -- e vem, quando o dialogo ja mostrou a
        previa --, ele e usado como esta: reconverter aqui poderia dar um
        resultado diferente do que o usuario aprovou.
        """
        start, end = self._selection()
        has_selection = end > start
        source = self.document_text()[start:end] if has_selection else self.document_text()

        if converted is None:
            converted = convert_book_text(source, options).text
        if not converted or converted == source:
            return "Nada a converter."

        if has_selection:
            self.replace_span(start, end, converted)
        else:
            self.replace_all_text(converted)
        self.reparse_now()
        return "Texto de livro convertido."

    def action_clean_paste(self, options) -> str:
        report = clean_pdf_text(self.document_text(), options)
        if report.text == self.document_text():
            return "Nada a limpar."
        self.replace_all_text(report.text)
        self.reparse_now()
        return report.summary()

    def balance_problems(self):
        return check_balance(self.document_text())
