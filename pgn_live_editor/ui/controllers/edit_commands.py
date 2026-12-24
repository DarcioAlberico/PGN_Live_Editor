"""Os gestos de edicao: estrutura do texto, comentarios, variantes, busca e copia (R-605, R-601)."""

from __future__ import annotations

from PyQt6.QtWidgets import QMessageBox

from ...core.diagram_merge import DiagramVerdict, apply_diagram_verdicts
from ...core.header_patterns import apply_to_block, line_span, pattern_to_json, selected_lines
from ...core.text_ops import (
    OperationResult,
    insert_comment,
    move_variation,
    promote_variation,
    reanchor_variation,
    set_move_annotations,
)
from ...services.ai_header_pattern import local_asker
from ...services.project_service import header_patterns_of
from ..book_import_dialog import BookImportDialog
from ..cleanup_dialog import CleanupDialog
from ..comment_editor_dialog import CommentEditorDialog
from ..header_pattern_dialog import HeaderPatternDialog
from ..legal_move_dialog import LegalMoveDialog
from ..saved_patterns_dialog import SavedPatternsDialog
from ..search_dialog import SearchDialog
from .base import Controller
from .record_undo import DiagramRecordUndo


class EditCommands(Controller):
    """Cada gesto vira uma edicao no texto bruto: um Ctrl+Z desfaz, e a reanalise vem atras."""

    def __init__(self, window, session):
        super().__init__(window, session)
        self.board = window.chess_panel
        #: Os registros de diagrama que a conversao de livro muda, no Ctrl+Z do texto com ela.
        self.record_undo = DiagramRecordUndo(
            self.editor.text_edit.document(), lambda: session.project.state.diagram_records
        )

    def run(self, action, *args) -> None:
        """Um gesto do editor que devolve o aviso para a barra de status."""
        self.window.report(action(*args))

    def apply(self, op) -> None:
        """O caminho comum dos gestos que reescrevem o texto bruto (R-605).

        A analise fica em dia antes de `op()` olhar a arvore. `op` devolve a
        edicao (`OperationResult`), um aviso para a barra de status, ou None
        quando nao ha nada a fazer nem a dizer.
        """
        self.editor.ensure_current_analysis()
        outcome = op()
        if isinstance(outcome, OperationResult):
            outcome = self.editor.apply_operation(outcome) or outcome.message
        self.window.report(outcome)

    # ------------------------------------------------------------------
    # Comentarios e anotacoes
    # ------------------------------------------------------------------

    def paste_comment(self, before: bool):
        """A prosa da area de transferencia vira comentario do lance escolhido.

        O lance e o da arvore do PGN, quando ha um selecionado ali, e o do
        cursor quando nao ha -- os dois andam juntos, porque a arvore segue o
        cursor e clicar nela move o cursor.
        """
        self.run(self.editor.action_paste_comment, before, self.editor.pgn_tree.selected_node_id())

    def comment_edit(self):
        """Edita o comentario do lance selecionado, preservando NAGs e setas."""
        entry = self.board.current_entry()
        if entry is None:
            return "Selecione um lance no tabuleiro ou na árvore primeiro."
        from ...core.annotations import strip_annotations

        current = " ".join(entry.node.comments_after)
        dialog = CommentEditorDialog(strip_annotations(current), self.board.current_annotations(), self.window)
        if dialog.exec() != CommentEditorDialog.DialogCode.Accepted:
            return None
        return insert_comment(self.editor.document_text(), entry.node, dialog.comment_text(), before=False)

    def on_annotations_changed(self, node_id: str, annotations) -> None:
        """A seta desenhada no tabuleiro vira `[%cal]` no texto bruto.

        Passa pelo mesmo caminho de qualquer outro gesto. Nao existe anotacao
        que viva fora do texto.
        """
        self.apply(lambda: self._annotations_edit(node_id, annotations))

    def _annotations_edit(self, node_id: str, annotations):
        entry = self.board.entry_by_node_id.get(node_id)
        if entry is None:
            return None
        result = set_move_annotations(self.editor.document_text(), entry.node, annotations)
        return result if result.ok else None

    # ------------------------------------------------------------------
    # Variantes
    # ------------------------------------------------------------------

    def promotion(self):
        entry = self.board.current_entry()
        if entry is None or len(entry.path) < 2:
            return "Selecione um lance de variante para promovê-la."
        owner, variation_index = self.board.variation_owner_of(entry)
        if owner is None:
            return "Este lance já está na linha principal."
        return promote_variation(self.editor.document_text(), self.editor.current_ast, owner, variation_index)

    def demotion(self):
        """O inverso de promover: a linha principal daqui vira variante.

        E a mesma troca, vista do outro lado -- por isso o lance sob o cursor
        precisa ter uma variante para trocar de lugar com ele.
        """
        entry = self.board.current_entry()
        if entry is None or not entry.node.variations:
            return "Ponha o cursor num lance que tenha variante para rebaixar a linha principal."
        return promote_variation(self.editor.document_text(), self.editor.current_ast, entry.node, 0)

    def _variation_edit(self, missing: str, build):
        """Gesto sobre a variante sob o cursor: `build(texto, dono, indice)`, ou o aviso `missing`."""
        entry = self.board.current_entry()
        owner, variation_index = (None, None)
        if entry is not None and len(entry.path) >= 2:
            owner, variation_index = self.board.variation_owner_of(entry)
        if owner is None:
            return missing
        return build(self.editor.document_text(), owner, variation_index)

    def variation_move(self, delta: int):
        return self._variation_edit(
            "Selecione um lance de variante para movê-la entre as irmãs.",
            lambda text, owner, index: move_variation(text, owner, index, delta),
        )

    def reanchoring(self):
        """Pendura a variante selecionada no lance onde o cursor esta.

        A ancoragem por legalidade acerta quase sempre; quando erra, este e o
        caminho de volta -- sem recortar e colar a mao.
        """

        def build(text, owner, index):
            destination = self.editor.move_at_cursor()
            if destination is None:
                return "Ponha o cursor no lance que deve passar a segurar a variante."
            return reanchor_variation(text, owner, index, destination)

        return self._variation_edit("Selecione um lance da variante que precisa mudar de lugar.", build)

    # ------------------------------------------------------------------
    # Lances, arvores e conferencias
    # ------------------------------------------------------------------

    def suggest_legal_move(self):
        """Ctrl+Espaco: sugere e pode inserir um lance legal no cursor."""
        suggestions = self.editor.legal_move_suggestions()
        if not suggestions:
            self.window.report("Não da para saber a posição neste ponto do texto.")
            return
        dialog = LegalMoveDialog(suggestions, self.window)
        if dialog.exec() != LegalMoveDialog.DialogCode.Accepted:
            return
        san = dialog.selected_move()
        board = self.editor.board_at_cursor()
        if not san or board is None:
            return
        self.editor.insert_board_move(san, board.turn, board.fullmove_number)
        self.window.report(f"Lance {san} inserido no ponto do cursor.")

    def toggle_pgn_tree(self):
        visible = self.editor.toggle_pgn_tree()
        self.window.report("Árvore do PGN visível." if visible else "Árvore do PGN oculta.")

    def copy_outline(self):
        text = self.board.outline_panel.copy_outline()
        self.window.report(
            f"Árvore copiada ({len(text.splitlines())} linha(s))." if text else "Não há árvore para copiar."
        )

    def toggle_nag_bar(self):
        visible = self.editor.toggle_nag_bar()
        self.window.report("Rodapé de símbolos visível." if visible else "Rodapé de símbolos oculto.")

    def check_balance(self):
        problems = self.editor.balance_problems()
        if not problems:
            self.window.report("Delimitadores balanceados.")
            return

        self.editor.focus_span(problems[0].position, problems[0].position + 1)
        detail = "\n".join(f"- posição {problem.position}: {problem.message}" for problem in problems[:12])
        QMessageBox.warning(self.window, "Delimitadores", f"{len(problems)} problema(s) encontrado(s):\n\n{detail}")

    def copy_excerpt(self, key: str):
        text = self.board.copy_excerpt(key)
        if text:
            first_line = text.splitlines()[0]
            preview = first_line[:60] + ("..." if len(first_line) > 60 else "")
            self.window.report(f"Copiado: {preview}")

    def search_document(self):
        dialog = SearchDialog(self.editor.document_text(), self.editor.analyze_whole_book, self.window)
        dialog.hit_selected_signal.connect(self.editor.focus_span)
        dialog.exec()

    # ------------------------------------------------------------------
    # Conversao e limpeza do texto inteiro
    # ------------------------------------------------------------------

    def convert_book_text(self):
        """Ctrl+Shift+L -- converte a selecao, ou o documento inteiro."""
        cursor = self.editor.text_edit.textCursor()
        source = cursor.selectedText().replace("\u2029", "\n") if cursor.hasSelection() else self.editor.document_text()
        if not source.strip():
            self.window.report("Não há texto para converter.")
            return

        patterns, problems = header_patterns_of(self.session.project.state)
        if problems:
            self.window.report(" ".join(problems))
        dialog = BookImportDialog(
            source, self.window, notation_locale=self.editor.notation_locale, header_patterns=patterns
        )
        if dialog.exec() != BookImportDialog.DialogCode.Accepted:
            return

        self.apply_book_conversion(dialog.options(), dialog.converted_text(), dialog.diagram_verdicts())

    def teach_header_pattern(self):
        """O padrao de cabecalho do livro, ensinado pelo bloco selecionado (Fase 82)."""
        cursor = self.editor.text_edit.textCursor()
        if not cursor.hasSelection():
            self.window.report("Selecione no editor as linhas do cabeçalho de uma partida, e repita o comando.")
            return
        text = self.editor.document_text()
        first_line, lines = selected_lines(text, cursor.selectionStart(), cursor.selectionEnd())
        state = self.session.project.state
        existing, problems = header_patterns_of(state)
        if problems:
            self.window.report(" ".join(problems))
        ask_ai, ai_label = local_asker()
        dialog = HeaderPatternDialog(
            lines, text, existing, self.window, example_start=first_line, ask_ai=ask_ai, ai_label=ai_label
        )
        dialog.line_requested.connect(lambda index: self.focus_line(text, index))
        chosen = dialog.patterns_to_save() if dialog.exec() == HeaderPatternDialog.DialogCode.Accepted else []
        if not chosen:
            return
        # Somar mexe no que o projeto guarda, e nao no que deu para ler dele: o padrao com
        # erro continua la, para ser corrigido em "Padrões de cabeçalho do projeto...".
        kept = [] if dialog.replaces_saved() else state.header_patterns
        state.header_patterns = [*kept, pattern_to_json(chosen[-1])]
        self.session.mark_dirty()
        saved = f"Padrão de cabeçalho gravado no projeto ({len(state.header_patterns)} no total)."
        applied = self.apply_pattern_to_selection(text, first_line, lines, chosen, dialog.pattern_row())
        self.window.report(f"{saved} {applied} A conversão de livro (Ctrl+Shift+L) passa a usá-lo no resto.")

    def manage_header_patterns(self):
        """Editar, ordenar e apagar os padroes de cabecalho que o projeto ja guarda."""
        state = self.session.project.state
        if not state.header_patterns:
            self.window.report(
                "O projeto não tem padrão de cabeçalho. Selecione o cabeçalho de uma partida e use Ctrl+Shift+H."
            )
            return
        text = self.editor.document_text()
        dialog = SavedPatternsDialog(state.header_patterns, text, self.window)
        dialog.line_requested.connect(lambda index: self.focus_line(text, index))
        if dialog.exec() != SavedPatternsDialog.DialogCode.Accepted or dialog.payloads() == state.header_patterns:
            return
        state.header_patterns = dialog.payloads()
        self.session.mark_dirty()
        self.window.report(
            f"Padrões de cabeçalho gravados no projeto ({len(state.header_patterns)} no total). "
            "O texto não mudou: quem os usa é a conversão de livro (Ctrl+Shift+L)."
        )

    def apply_pattern_to_selection(
        self, text: str, first_line: int, lines: list[str], patterns, pattern_row: int
    ) -> str:
        """O bloco que ensinou o padrao vira o cabecalho que ele le, num Ctrl+Z so.

        Gravar e aplicar no mesmo gesto: antes o padrao so ia para o projeto, e a pessoa
        esperava ver as tags no PGN sem passar pela conversao de livro. So o bloco
        selecionado muda; o resto do livro espera o Ctrl+Shift+L, que converte os lances
        tambem. As linhas do bloco acima de `pattern_row` a pessoa deixou fora do padrao,
        e elas ficam como estao.
        """
        if self.editor.document_text() != text:
            return "O texto mudou enquanto o diálogo estava aberto; o bloco ficou como estava."
        applied = apply_to_block(patterns, lines, pattern_row)
        if applied is None:
            return "O padrão não lê o bloco selecionado; o bloco ficou como estava."
        new_lines, tags = applied
        start = line_span(text, first_line)[0]
        end = line_span(text, first_line + len(lines) - 1)[1]
        self.editor.replace_span(start, end, "\n".join(new_lines))
        return f"O bloco selecionado virou cabeçalho ({tags} tags); Ctrl+Z desfaz."

    def focus_line(self, text: str, line_index: int) -> None:
        """Seleciona no editor a linha `line_index` de `text` (o texto de quando o dialogo abriu)."""
        start, end = line_span(text, line_index)
        if self.editor.document_text() == text:
            self.editor.focus_span(start, end)

    def apply_book_conversion(self, options, converted: str, verdicts: tuple[DiagramVerdict, ...]) -> None:
        """A previa aprovada entra no texto, e os lances julgam o registro de cada diagrama.

        O registro do diagrama que virou marca `{[#]}` recebe a posicao da partida naquele
        lance e sai da fila de revisao: a colocacao de pecas bate exatamente, e a vez, o roque
        e o en passant passam a vir dos lances em vez do chute do leitor de diagrama
        (`core/diagram_merge.apply_diagram_verdicts`). O diagrama cujo bloco ficou no texto e
        cujo lance seguinte e do outro lado volta para a fila, com a posicao como esta.

        Num Ctrl+Z so: o comentario de cada marca ja entra reescrito no texto que e aplicado,
        e nao numa segunda edicao em cima dele. E o registro vai no mesmo passo
        (`record_undo`): desfazer a conversao devolve ao texto o bloco pendente e ao projeto o
        registro pendente, e refazer traz os dois de volta. Decisao de revisao continua fora da
        pilha (`PdfDiagramController._sync_blocks`) -- esta aqui nao e decisao de pessoa, e
        parte do gesto que desfazer desfaz.
        """
        with self.record_undo.tracking():
            acceptance = apply_diagram_verdicts(converted, self.session.project.state.diagram_records, verdicts)
            notes = [self.editor.action_convert_book_text(options, acceptance.text)]
        if acceptance.accepted:
            self.session.mark_dirty(retitle=False)
            notes.append(f"{len(acceptance.accepted)} diagrama(s) confirmado(s) pelos lances e aceito(s).")
        if acceptance.kept:
            notes.append(f"{len(acceptance.kept)} já não estavam pendentes e ficaram como estavam.")
        if acceptance.contradicted:
            self.session.mark_dirty(retitle=False)
            notes.append(f"{len(acceptance.contradicted)} voltaram à revisão: o lance seguinte contraria o lado lido.")
        self.window.report(" ".join(notes))

    def clean_paste(self):
        text = self.editor.document_text()
        if not text.strip():
            self.window.report("Não há texto para limpar.")
            return

        dialog = CleanupDialog(text, self.window)
        if dialog.exec() == CleanupDialog.DialogCode.Accepted:
            self.run(self.editor.action_clean_paste, dialog.options())
