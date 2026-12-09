"""Revisão manual de uma posição reconhecida pelo OCR de diagramas."""

from __future__ import annotations

from collections.abc import Sequence

import chess
import chess.svg
from PyQt6.QtWidgets import QCheckBox, QComboBox, QDialog, QDialogButtonBox, QLabel, QVBoxLayout

from ..chess_diagram_ocr.provenance import ReviewReason, castling_deduced, record_fen
from ..core.diagram_review import record_review_reasons
from .board_view import InteractiveBoardView


class DiagramReviewDialog(QDialog):
    """Editor simples casa a casa para confirmar ou corrigir uma FEN."""

    def __init__(
        self,
        fen: str,
        *,
        uncertain_squares: tuple[int, ...] = (),
        reasons: Sequence[ReviewReason] = (),
        inferred_castling: str = "-",
        title: str = "Revisar diagrama",
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(520, 620)
        self.board = chess.Board(fen)
        self.uncertain_squares = set(int(square) for square in uncertain_squares)

        layout = QVBoxLayout(self)
        # O que a politica de revisao apontou (R-505): onde olhar antes de confirmar.
        self.lbl_reasons = QLabel(f"Conferir: {', '.join(reason.label for reason in reasons)}" if reasons else "")
        self.lbl_reasons.setVisible(bool(reasons))
        layout.addWidget(self.lbl_reasons)
        self.lbl_status = QLabel()
        layout.addWidget(self.lbl_status)

        self.piece_picker = QComboBox()
        choices: list[tuple[str, chess.Piece | None]] = [("Apagar", None)]
        choices += [
            (f"Brancas: {name}", chess.Piece(kind, chess.WHITE))
            for kind, name in (
                (chess.PAWN, "peão"),
                (chess.KNIGHT, "cavalo"),
                (chess.BISHOP, "bispo"),
                (chess.ROOK, "torre"),
                (chess.QUEEN, "dama"),
                (chess.KING, "rei"),
            )
        ]
        choices += [
            (f"Pretas: {name}", chess.Piece(kind, chess.BLACK))
            for kind, name in (
                (chess.PAWN, "peão"),
                (chess.KNIGHT, "cavalo"),
                (chess.BISHOP, "bispo"),
                (chess.ROOK, "torre"),
                (chess.QUEEN, "dama"),
                (chess.KING, "rei"),
            )
        ]
        for label, piece in choices:
            self.piece_picker.addItem(label, piece)
        layout.addWidget(self.piece_picker)

        self.side_picker = QComboBox()
        self.side_picker.addItem("Brancas jogam", "w")
        self.side_picker.addItem("Pretas jogam", "b")
        self.side_picker.setCurrentIndex(0 if self.board.turn == chess.WHITE else 1)
        self.side_picker.currentIndexChanged.connect(self._refresh_status)
        layout.addWidget(self.side_picker)

        # O roque deduzido da posicao ja vem no FEN da leitura; aqui a pessoa o tira, que e a
        # decisao que ela tem a dar. Marcada, a caixa nao muda nada -- e a leitura como esta.
        # Sem direito deduzido ela nao aparece, e `reviewed_fen` nao toca no roque do FEN.
        self.inferred_castling = inferred_castling
        self.chk_castling = QCheckBox(f"Manter o roque que a posição sugere ({inferred_castling})")
        self.chk_castling.setChecked(True)
        self.chk_castling.setVisible(inferred_castling != "-")
        layout.addWidget(self.chk_castling)

        self.board_view = InteractiveBoardView()
        self.board_view.setMinimumSize(440, 440)
        self.board_view.square_released_signal.connect(self._set_square)
        layout.addWidget(self.board_view, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Ok)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._render()

    def _set_square(self, square: int, _button: int):
        piece = self.piece_picker.currentData()
        self.board.set_piece_at(square, piece)
        # Uma casa alterada manualmente deixa de ser uma pendência do OCR.
        self.uncertain_squares.discard(self._reading_index(square))
        self._render()

    @staticmethod
    def _reading_index(square: int) -> int:
        """Converte a ordem FEN (a8…h1) para o índice usado pelo OCR."""
        return (7 - chess.square_rank(square)) * 8 + chess.square_file(square)

    def _refresh_status(self):
        validity = "posição legal" if self.board.is_valid() else "posição precisa de revisão"
        pending = f" — {len(self.uncertain_squares)} casa(s) incerta(s)" if self.uncertain_squares else ""
        self.lbl_status.setText(f"{self.board.board_fen()} — {validity}{pending}")

    def _render(self):
        size = min(max(self.board_view.width(), 440), 520)
        self.board_view.set_board_geometry(size)
        fill = {
            chess.square(index % 8, 7 - index // 8): "#d59b3f" for index in self.uncertain_squares if 0 <= index < 64
        }
        self.board_view.set_svg(chess.svg.board(self.board, size=size, coordinates=True, fill=fill))
        self._refresh_status()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._render()

    def reviewed_fen(self) -> str:
        """A posicao que a pessoa confirmou. Legalidade e estado de revisao saem dela (R-505)."""
        # O FEN de `board.fen()`, e nao montado a parte: o numero do lance e o roque que
        # vieram com a leitura continuam nele (R-504).
        self.board.turn = self.side_picker.currentData() == "w"
        if self.inferred_castling != "-":
            # So o direito deduzido esta em jogo aqui. O roque de um FEN que ninguem deduziu --
            # declarado no livro, ou escrito pela pessoa numa revisao anterior -- nao e pergunta
            # desta caixa, e zera-lo seria desfazer a decisao que ela ja tomou.
            self.board.set_castling_fen(self.inferred_castling if self.chk_castling.isChecked() else "-")
            # Rei ou torre que a pessoa tirou da casa de origem leva o direito junto.
            self.board.castling_rights = self.board.clean_castling_rights()
        return self.board.fen()

    @classmethod
    def for_record(cls, record: dict, parent=None) -> DiagramReviewDialog:
        """O dialogo de um registro do projeto: posicao, casas incertas, motivos e roque inferido.

        A caixa do roque aparece pela mesma pergunta que a fila mostra como "roque inferido":
        num diagrama que a pessoa ja conferiu, `castling_source` continua dizendo `inferred` e
        a caixa marcada devolveria ao FEN o direito que ela tirou.
        """
        inferred = castling_deduced(
            castling_source=str(record.get("castling_source", "")), side_source=str(record.get("side_source", ""))
        )
        return cls(
            record_fen(record),
            uncertain_squares=tuple(int(square) for square in record.get("uncertain_squares") or ()),
            reasons=record_review_reasons(record),
            inferred_castling=str(record.get("castling", "-")) if inferred else "-",
            title=f"Revisar diagrama {record.get('diagram', '')}",
            parent=parent,
        )
