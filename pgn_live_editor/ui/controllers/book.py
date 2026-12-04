"""O livro: as partidas do documento, a lista delas e o que a barra de status conta (fase 4, R-601)."""

from __future__ import annotations

from ...core.parser import iter_moves
from ..header_dialog import HeaderDialog
from .base import Controller


class BookController(Controller):
    """Partidas, cabecalhos, posicao inicial e o modo dupla visao."""

    def __init__(self, window, session, review):
        super().__init__(window, session)
        self.review = review
        self.games = window.games_panel
        # Escolha explicita do usuario (F10) sobre a lista; vale mais que o conteudo.
        self._games_panel_choice: bool | None = None

    def on_parsed(self, _ast) -> None:
        self.window.chess_panel.start_fen = self.editor.current_start_fen

    def on_document_analyzed(self, analysis):
        if analysis.raw_text != self.editor.document_text():
            # Analise de um texto que ja saiu do editor (troca de projeto no meio
            # dela): reconciliar contra ele rebaixava decisoes do projeto novo
            # (U-01). A analise do texto atual vem logo atras.
            return
        self.review.reconcile(analysis)
        self.games.set_completed(self.session.project.state.completed_games)
        self.games.set_summaries(analysis.summaries(), analysis.active_index)
        # A lista so aparece quando ha livro: uma partida sozinha nao precisa dela.
        # Quem a mostrou ou escondeu com F10 manda mais que essa regra.
        choice = self._games_panel_choice
        self.games.setVisible(analysis.game_count > 1 if choice is None else choice)
        self._update_book_status(analysis)
        self.update_touch_status()

    def _update_book_status(self, analysis):
        moves = len(list(iter_moves(analysis.ast.moves)))
        label = self.window.lbl_book
        if analysis.game_count > 1:
            completed = self.session.project.state.completed_games
            done = len([index for index in completed if index < analysis.game_count])
            label.setText(
                f"partida {analysis.active_index + 1}/{analysis.game_count} | {moves} lances | {done} concluída(s)"
            )
        else:
            label.setText(f"{moves} lances")

    def on_completion_toggled(self, index: int, completed: bool):
        state = self.session.project.state
        marked = set(state.completed_games)
        if completed:
            marked.add(index)
        else:
            marked.discard(index)

        state.completed_games = sorted(marked)
        self.session.mark_dirty(retitle=False)
        self._update_book_status(self.editor.analysis)
        self.session.update_window_title()

    def step_game(self, delta: int):
        analysis = self.editor.analysis
        if analysis.game_count <= 1:
            self.window.report("Este documento tem uma partida só.")
            return

        target = (analysis.active_index + delta) % analysis.game_count
        self.editor.go_to_segment(target)

    def analyze_book(self):
        analyses = self.editor.analyze_whole_book()
        moves = sum(analysis.move_count for analysis in analyses)
        errors = sum(analysis.issue_counts["error"] for analysis in analyses)
        suffix = f", {errors} erro(s)" if errors else ""
        self.window.report(f"{len(analyses)} partida(s) analisada(s): {moves} lances{suffix}.")

    def toggle_games_panel(self):
        self._games_panel_choice = not self.games.isVisible()
        self.games.setVisible(self._games_panel_choice)

    def edit_headers(self):
        segment = self.editor.active_segment()
        headers = dict(segment.headers) if segment else {}

        project = self.session.project
        dialog = HeaderDialog(headers, project.header_template, self.window)
        if dialog.exec() != HeaderDialog.DialogCode.Accepted:
            return

        if dialog.should_save_template:
            project.header_template = dialog.book_template_values()
            self.session.mark_dirty(retitle=False)

        values = dialog.values()
        # A posicao inicial nao passa pelo dialogo; nao pode sumir por causa dele.
        for tag in ("FEN", "SetUp"):
            if tag in headers:
                values[tag] = headers[tag]

        self.window.report(self.editor.action_apply_headers(values))

    def set_start_fen_from_board(self):
        self.window.report(self.editor.action_set_start_fen(self.window.chess_panel.board.fen()))

    def normalize_diagrams(self):
        self.window.report(self.editor.action_normalize_diagrams())

    def toggle_review_mode(self, enabled: bool):
        """Dupla visao: apaga o confirmado para sobrar o que o programa mexeu."""
        self.editor.set_review_mode(enabled)
        self.update_touch_status()

        if not enabled:
            self.window.report("Realce normal.")
            return

        counts = self.editor.touch_counts()
        touched = counts["corrigido"] + counts["por_conferir"] + counts["nao_entendido"]
        if touched:
            self.window.report(f"Dupla visão: {touched} lance(s) que o programa mexeu, de {sum(counts.values())}.")
        else:
            self.window.report("Dupla visão: o programa não mexeu em nenhum lance deste livro.")

    def update_touch_status(self):
        """A conta que o modo dupla visao existe para mostrar."""
        label = self.window.lbl_touched
        if not self.editor.review_mode:
            label.setText("")
            return

        counts = self.editor.touch_counts()
        label.setText(
            f"confirmados {counts['confirmado']} | "
            f"corrigidos {counts['corrigido']} | "
            f"por conferir {counts['por_conferir']} | "
            f"não entendidos {counts['nao_entendido']}"
        )
