"""O que esta sob o cursor: a partida, o lance e a posicao do tabuleiro.

`CursorContext` e uma das partes do `EditorPanel` (R-602) e so usa a API
publica dele: `analysis`, `current_ast`, `current_start_fen`, `text_edit`,
`document_text()`, `cursor_position()`, `ensure_current_analysis()` e
`reparse_now()`. Nao guarda estado.
"""

import chess

from ...core.game_splitter import GameSegment
from ...core.move_tree import build_entry_maps, build_move_entries
from ...core.parser import MoveNode, iter_moves
from ...core.text_ops import renumber_movetext


class CursorContext:
    # ------------------------------------------------------------------
    # Segmentos (fase 4)
    # ------------------------------------------------------------------

    def segments(self) -> list[GameSegment]:
        return self.analysis.segments

    def active_segment(self) -> GameSegment | None:
        segments = self.analysis.segments
        if not segments:
            return None
        return segments[min(self.analysis.active_index, len(segments) - 1)]

    def active_region(self) -> tuple[int, int]:
        """Limites da partida sob o cursor -- toda edicao de cabecalho usa isto."""
        segment = self.active_segment()
        if segment is None:
            return (0, len(self.document_text()))
        return (segment.content_offset, segment.end_offset)

    def go_to_segment(self, index: int):
        segments = self.analysis.segments
        if not 0 <= index < len(segments):
            return

        segment = segments[index]
        cursor = self.text_edit.textCursor()
        cursor.setPosition(min(segment.raw_offset, len(self.document_text())))
        self.text_edit.setTextCursor(cursor)
        self.text_edit.centerCursor()
        self.text_edit.setFocus()
        self.reparse_now()

    # ------------------------------------------------------------------
    # Lance e tabuleiro
    # ------------------------------------------------------------------

    def move_by_node_id(self, node_id: str) -> MoveNode | None:
        """O lance a que um `node_id` da arvore se refere.

        Os `node_id` da arvore do PGN, do preview e da anotacao visual saem
        todos da mesma convencao (`move_tree.build_move_entries`), e e por isso
        que este caminho existe uma vez so.
        """
        self.ensure_current_analysis()
        by_node_id, _by_identity = build_entry_maps(build_move_entries(self.current_ast))
        entry = by_node_id.get(node_id)
        return entry.node if entry else None

    def board_at_cursor(self) -> chess.Board | None:
        """A posicao do tabuleiro no ponto do cursor, se der para saber."""
        self.ensure_current_analysis()
        position = self.cursor_position()
        board = chess.Board(self.current_start_fen)
        for move in self.current_ast.moves:
            if move.san_start_index >= position:
                break
            if not move.is_valid:
                return None
            try:
                board.push_san(move.display_san)
            except (ValueError, AssertionError):
                return None
        return board

    def move_at_cursor(self):
        """O lance sobre o qual o cursor esta, se houver um."""
        self.ensure_current_analysis()
        position = self.cursor_position()
        for move in iter_moves(self.current_ast.moves):
            if move.san_start_index <= position <= move.san_end_index:
                return move
        return None

    def legal_move_suggestions(self, limit: int = 12) -> list[str]:
        """Lances legais na posicao do cursor -- o `Ctrl+Espaco` da SPEC 4.5."""
        board = self.board_at_cursor()
        if board is None:
            return []
        return sorted(board.san(move) for move in board.legal_moves)[:limit]

    def _renumber_pasted_movetext(self, text: str) -> str:
        """Renumera o trecho colado a partir da posicao do tabuleiro no cursor."""
        if "\n" in text.strip() or not text.strip():
            # Colagem de bloco (uma pagina inteira, por exemplo) nao e uma linha
            # de lances: não há posicao unica de onde renumerar.
            return text

        board = self.board_at_cursor()
        if board is None:
            return text
        return renumber_movetext(text, board)
