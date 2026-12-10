"""O editor de posição completo: paleta, roque, en passant e FEN nos dois sentidos.

Substitui o "editor simples casa a casa" que havia antes. Ele tinha uma caixa de peças e um
clique, e os 101 diagramas que o reconhecedor reprova precisam de mais: são páginas com
algarismo impresso sobre a casa, em que meia posição sai errada, e a correção quase sempre
inclui dizer de quem é a vez e tirar um roque que a posição não sustenta.

O que decide o desenho é que **a posição ilegal não sai daqui calada**. O motivo aparece por
extenso ao lado do OK enquanto `Board.status()` reprovar, e confirmar assim mesmo pede um sim
-- antes dava para gravar uma leitura com dois reis brancos sem reparar, e o PGN exportado
ficava com ela. O sim existe porque há diagrama de livro legitimamente impossível: posição
composta, diagrama cortado com um rei de fora.

A lógica mora em `core/position_draft.py`, que não conhece Qt: que roque pode ser marcado,
que casa pode estar em en passant e por que a posição é ilegal têm teste sem janela nenhuma.
Aqui ficam só os widgets e o que eles mandam para o rascunho.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path

import chess
import chess.svg
from PyQt6.QtCore import QByteArray, QRect, QSignalBlocker, QSize, Qt
from PyQt6.QtGui import QGuiApplication, QIcon, QImage, QPainter, QPixmap
from PyQt6.QtPdf import QPdfDocument
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..chess_diagram_ocr.provenance import ReviewReason, record_fen
from ..chess_diagram_ocr.record_fields import as_bbox, as_int
from ..core.diagram_review import record_review_reasons
from ..core.position_draft import CASTLING_RIGHTS, PALETTE, PositionDraft, Tool
from .board_view import InteractiveBoardView, button_value

#: Resolução do recorte da página; o suficiente para conferir peça a peça na tela.
CROP_DPI = 110

#: Cor das casas que o reconhecedor marcou como duvidosas.
UNCERTAIN_FILL = "#d59b3f"

_EMPTY_BOARD_FEN = "8/8/8/8/8/8/8/8 w - - 0 1"


def record_crop(record: Mapping[str, object]) -> QImage | None:
    """O recorte da página que o diagrama ocupa, ou `None` quando ele não está à mão.

    O registro não guarda imagem: guarda o PDF, a página e o retângulo em pontos
    (`bbox_pdf`). Com os três, a figura que o livro imprime volta pelo `QPdfDocument`, que vem
    com o Qt -- o PyMuPDF é extra opcional e não pode ser condição para revisar um diagrama.

    Devolve `None` sem reclamar quando o PDF saiu do lugar: o editor continua servindo, só
    sem a figura ao lado.
    """
    sides = as_bbox(record.get("bbox_pdf"))
    path = str(record.get("pdf_path", ""))
    page = as_int(record.get("page")) - 1
    if sides is None or page < 0 or not path or not Path(path).is_file():
        return None
    document = QPdfDocument(None)
    if document.load(path) != QPdfDocument.Error.None_ or page >= document.pageCount():
        return None
    scale = CROP_DPI / 72.0
    points = document.pagePointSize(page)
    rendered = document.render(page, QSize(round(points.width() * scale), round(points.height() * scale)))
    left, top, right, bottom = sides
    area = QRect(
        round(left * scale), round(top * scale), round((right - left) * scale), round((bottom - top) * scale)
    ).intersected(rendered.rect())
    return rendered.copy(area) if not area.isEmpty() else None


def piece_icon(piece: chess.Piece, size: int = 30) -> QIcon:
    """O ícone da peça para o botão da paleta, desenhado do mesmo SVG do tabuleiro."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(QByteArray(chess.svg.piece(piece).encode("utf-8"))).render(painter)
    painter.end()
    return QIcon(pixmap)


class PositionEditorDialog(QDialog):
    """Monta uma posição inteira: peças, vez, roque, en passant e os dois contadores."""

    def __init__(
        self,
        fen: str = chess.STARTING_FEN,
        *,
        uncertain_squares: tuple[int, ...] = (),
        reasons: Sequence[ReviewReason] = (),
        crop: QImage | None = None,
        title: str = "Editar posição",
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.draft = PositionDraft(fen)
        self.uncertain_squares = {int(square) for square in uncertain_squares}
        self.flipped = False
        self.tool: Tool = PALETTE[0]

        layout = QHBoxLayout(self)
        layout.addLayout(self._build_board_side(), 1)
        layout.addLayout(self._build_form_side(reasons, crop))
        self.resize(940, 620)
        self._refresh()

    # ------------------------------------------------------------------
    # Montagem
    # ------------------------------------------------------------------

    def _build_board_side(self) -> QVBoxLayout:
        side = QVBoxLayout()
        self.board_view = InteractiveBoardView()
        self.board_view.setMinimumSize(420, 420)
        self.board_view.square_pressed_signal.connect(self._on_square_pressed)
        self.board_view.square_entered_signal.connect(self._on_square_entered)
        self.board_view.square_released_signal.connect(self._on_square_released)
        self.board_view.drag_finished_signal.connect(self._on_drag_finished)
        self.board_view.drag_left_board_signal.connect(self._on_drag_left_board)
        side.addWidget(self.board_view, 1)
        self.lbl_tool = QLabel()
        side.addWidget(self.lbl_tool)
        side.addWidget(self._build_palette())
        hint = QLabel(
            "Clique na peça e depois nas casas. Arraste entre casas para mover; "
            "o botão direito, ou arrastar para fora, apaga."
        )
        hint.setWordWrap(True)
        side.addWidget(hint)
        return side

    def _build_palette(self) -> QWidget:
        """Os quatorze botões da paleta: mover, as doze peças e apagar."""
        holder = QWidget()
        grid = QGridLayout(holder)
        grid.setContentsMargins(0, 0, 0, 0)
        self.palette_group = QButtonGroup(self)
        self.palette_group.setExclusive(True)
        for index, tool in enumerate(PALETTE):
            button = QPushButton()
            button.setCheckable(True)
            button.setToolTip(tool.label)
            if tool.piece is None:
                button.setText(tool.label)
            else:
                button.setIcon(piece_icon(tool.piece))
                button.setFixedWidth(44)
            button.clicked.connect(lambda _checked=False, chosen=tool: self._choose_tool(chosen))
            self.palette_group.addButton(button, index)
            grid.addWidget(button, 0 if index <= 6 else 1, index if index <= 6 else index - 7)
        first = self.palette_group.button(0)
        if first is not None:
            first.setChecked(True)
        return holder

    def _build_form_side(self, reasons: Sequence[ReviewReason], crop: QImage | None) -> QVBoxLayout:
        side = QVBoxLayout()
        # O que a política de revisão apontou (R-505): onde olhar antes de confirmar.
        self.lbl_reasons = QLabel(f"Conferir: {', '.join(reason.label for reason in reasons)}" if reasons else "")
        self.lbl_reasons.setWordWrap(True)
        self.lbl_reasons.setVisible(bool(reasons))
        side.addWidget(self.lbl_reasons)
        side.addWidget(self._build_crop(crop))
        side.addLayout(self._build_fields())
        side.addWidget(self._build_castling())
        side.addLayout(self._build_actions())
        self.lbl_status = QLabel()
        self.lbl_status.setWordWrap(True)
        side.addWidget(self.lbl_status)
        side.addStretch()
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Ok)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        side.addWidget(self.buttons)
        return side

    def _build_crop(self, crop: QImage | None) -> QWidget:
        """A figura como o livro a imprime, ao lado do tabuleiro que se corrige."""
        self.lbl_crop = QLabel()
        self.lbl_crop.setVisible(crop is not None)
        if crop is not None:
            self.lbl_crop.setPixmap(
                QPixmap.fromImage(crop).scaled(
                    300, 300, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
                )
            )
            self.lbl_crop.setToolTip("O diagrama como está impresso na página.")
        return self.lbl_crop

    def _build_fields(self) -> QFormLayout:
        form = QFormLayout()
        self.txt_fen = QLineEdit()
        self.txt_fen.setToolTip("A posição em FEN; o que se escreve aqui vai para o tabuleiro.")
        self.txt_fen.textEdited.connect(self._on_fen_typed)
        form.addRow("FEN:", self.txt_fen)

        self.cmb_side = QComboBox()
        self.cmb_side.addItem("Brancas jogam", True)
        self.cmb_side.addItem("Pretas jogam", False)
        self.cmb_side.currentIndexChanged.connect(self._on_side_chosen)
        form.addRow("Vez de jogar:", self.cmb_side)

        self.cmb_ep = QComboBox()
        self.cmb_ep.setToolTip("Só as casas em que um peão acabou de avançar duas aparecem aqui.")
        self.cmb_ep.currentIndexChanged.connect(self._on_ep_chosen)
        form.addRow("En passant:", self.cmb_ep)

        self.spn_halfmove = QSpinBox()
        self.spn_halfmove.setRange(0, 999)
        self.spn_halfmove.valueChanged.connect(self._on_clocks_changed)
        form.addRow("Meios-lances sem captura:", self.spn_halfmove)

        self.spn_fullmove = QSpinBox()
        self.spn_fullmove.setRange(1, 9999)
        self.spn_fullmove.valueChanged.connect(self._on_clocks_changed)
        form.addRow("Número do lance:", self.spn_fullmove)
        return form

    def _build_castling(self) -> QWidget:
        """As quatro caixas do roque, ligadas só quando rei e torre estão na casa de origem."""
        box = QGroupBox("Roque")
        grid = QGridLayout(box)
        self.chk_rights: dict[str, QCheckBox] = {}
        for index, right in enumerate(CASTLING_RIGHTS):
            check = QCheckBox(right.label)
            check.setToolTip("Precisa do rei e da torre nas casas de origem.")
            check.clicked.connect(self._on_rights_changed)
            grid.addWidget(check, index // 2, index % 2)
            self.chk_rights[right.letter] = check
        return box

    def _build_actions(self) -> QGridLayout:
        grid = QGridLayout()
        self.btn_start = QPushButton("Posição inicial")
        self.btn_start.clicked.connect(lambda: self._reset_to(chess.STARTING_FEN))
        self.btn_clear = QPushButton("Limpar tabuleiro")
        self.btn_clear.clicked.connect(lambda: self._reset_to(_EMPTY_BOARD_FEN))
        self.btn_flip = QPushButton("Inverter tabuleiro")
        self.btn_flip.clicked.connect(self._flip)
        self.btn_copy = QPushButton("Copiar FEN")
        self.btn_copy.clicked.connect(self.copy_fen)
        self.btn_paste = QPushButton("Colar FEN")
        self.btn_paste.clicked.connect(self.paste_fen)
        for index, button in enumerate((self.btn_start, self.btn_clear, self.btn_flip, self.btn_copy, self.btn_paste)):
            grid.addWidget(button, index // 3, index % 3)
        return grid

    # ------------------------------------------------------------------
    # Gestos
    # ------------------------------------------------------------------

    def _choose_tool(self, tool: Tool) -> None:
        self.tool = tool
        self._refresh()

    def _paint(self, square: int) -> None:
        self.draft.use(self.tool, square)
        self._wrote(square)

    def _erase(self, square: int) -> None:
        self.draft.put(square, None)
        self._wrote(square)

    def _on_square_pressed(self, square: int, button: int) -> None:
        if button == button_value(Qt.MouseButton.RightButton):
            self._erase(square)
        elif self.tool.paints:
            self._paint(square)
        else:
            # Sem ferramenta de peça o gesto é arrastar, e o fantasma é o que diz de onde.
            self.board_view.set_ghost_piece(self.draft.board.piece_at(square))

    def _on_square_entered(self, square: int, buttons: int) -> None:
        """Arrastar com a ferramenta de peça escolhida pinta as casas por onde se passa."""
        if self.tool.paints and buttons & button_value(Qt.MouseButton.LeftButton):
            self._paint(square)

    def _on_square_released(self, square: int, button: int) -> None:
        if button == button_value(Qt.MouseButton.RightButton):
            self._erase(square)

    def _on_drag_finished(self, origin: int, destination: int, _button: int, _modifiers: int) -> None:
        if self.tool.paints:
            self._paint(destination)
            return
        self.draft.move(origin, destination)
        self._wrote(origin, destination)

    def _on_drag_left_board(self, origin: int, _button: int) -> None:
        """Arrastar a peça para fora do tabuleiro a tira dele, como em qualquer editor."""
        self._erase(origin)

    def _wrote(self, *squares: int) -> None:
        """Depois de um gesto sobre o tabuleiro: as casas tocadas deixam de ser dúvida do OCR.

        Vale mesmo quando a peça era a que já estava ali: clicar na casa incerta com a peça
        que o leitor viu é confirmá-la, e era assim no editor casa a casa que havia antes.
        """
        for square in squares:
            self.uncertain_squares.discard(reading_index(square))
        self._refresh()

    def _on_fen_typed(self, text: str) -> None:
        problem = self.draft.set_fen(text)
        if problem is not None:
            # Enquanto se digita, meia FEN é FEN inválida: diz-se o motivo e o tabuleiro
            # fica como estava, em vez de piscar a cada tecla.
            self.lbl_status.setText(f"FEN inválida: {problem}")
            self._allow_ok(False)
            return
        self.uncertain_squares.clear()
        self._refresh(keep_fen_text=True)

    def _on_side_chosen(self) -> None:
        self.draft.set_turn(bool(self.cmb_side.currentData()))
        self._refresh()

    def _on_ep_chosen(self) -> None:
        self.draft.set_ep(self.cmb_ep.currentData())
        self._refresh()

    def _on_rights_changed(self) -> None:
        self.draft.set_rights(frozenset(letter for letter, check in self.chk_rights.items() if check.isChecked()))
        self._refresh()

    def _on_clocks_changed(self) -> None:
        self.draft.set_clocks(self.spn_halfmove.value(), self.spn_fullmove.value())
        self._refresh()

    def _reset_to(self, fen: str) -> None:
        self.draft.reset(fen)
        self.uncertain_squares.clear()
        self._refresh()

    def _flip(self) -> None:
        self.flipped = not self.flipped
        self._refresh()

    def copy_fen(self) -> None:
        clipboard = QGuiApplication.clipboard()
        if clipboard is None:
            self.lbl_status.setText("Sem área de transferência neste sistema.")
            return
        clipboard.setText(self.draft.fen)
        self.lbl_status.setText("FEN copiada para a área de transferência.")

    def paste_fen(self) -> None:
        clipboard = QGuiApplication.clipboard()
        if clipboard is None:
            self.lbl_status.setText("Sem área de transferência neste sistema.")
            return
        problem = self.draft.set_fen(clipboard.text().strip())
        if problem is not None:
            self.lbl_status.setText(f"FEN inválida na área de transferência: {problem}")
            return
        self.uncertain_squares.clear()
        self._refresh()

    # ------------------------------------------------------------------
    # Desenho
    # ------------------------------------------------------------------

    def _refresh(self, *, keep_fen_text: bool = False) -> None:
        """Põe na tela tudo o que o rascunho diz, numa passada só.

        Os widgets ficam calados enquanto isso: escrever neles dispara os mesmos sinais que a
        pessoa dispara, e o eco voltaria ao rascunho como se fosse escolha dela.
        """
        blockers = [QSignalBlocker(widget) for widget in self._echoing_widgets()]
        try:
            self._refresh_fields(keep_fen_text=keep_fen_text)
        finally:
            del blockers
        self._render()

    def _echoing_widgets(self) -> tuple[QWidget, ...]:
        """Os widgets que `_refresh_fields` escreve e que avisam quando são escritos."""
        return (
            self.txt_fen,
            self.cmb_side,
            self.cmb_ep,
            self.spn_halfmove,
            self.spn_fullmove,
            *self.chk_rights.values(),
        )

    def _refresh_fields(self, *, keep_fen_text: bool) -> None:
        if not keep_fen_text:
            self.txt_fen.setText(self.draft.fen)
        self.cmb_side.setCurrentIndex(0 if self.draft.board.turn == chess.WHITE else 1)
        available, marked = self.draft.available_rights(), self.draft.rights()
        for letter, check in self.chk_rights.items():
            check.setEnabled(letter in available)
            check.setChecked(letter in marked)
        self._refresh_ep()
        self.spn_halfmove.setValue(self.draft.board.halfmove_clock)
        self.spn_fullmove.setValue(self.draft.board.fullmove_number)
        self.lbl_tool.setText(f"Ferramenta: {self.tool.label}")
        problems = self.draft.problems()
        pending = f" — {len(self.uncertain_squares)} casa(s) incerta(s)" if self.uncertain_squares else ""
        self.lbl_status.setText(f"Posição ilegal: {', '.join(problems)}." if problems else f"Posição legal{pending}.")
        self._allow_ok(True)

    def accept(self) -> None:
        """O OK confirma; a posição ilegal passa, mas só depois de a pessoa dizer que sim.

        Há diagrama de livro legitimamente impossível -- posição composta, diagrama cortado
        com um rei de fora --, e o OK travado deixava esses sem saída nenhuma. O motivo já
        está na tela o tempo todo; a pergunta é para que um erro de leitura não seja gravado
        sem ninguém reparar.
        """
        problems = self.draft.problems()
        if problems and not self._taken_anyway(problems):
            return
        super().accept()

    def _taken_anyway(self, problems: Sequence[str]) -> bool:
        question = f"A posição é ilegal ({', '.join(problems)}): gravar assim mesmo?"
        return QMessageBox.question(self, "Posição ilegal", question) == QMessageBox.StandardButton.Yes

    def _allow_ok(self, allowed: bool) -> None:
        """Liga ou desliga o OK. Só o texto que nem FEN é o desliga: o tabuleiro não o mostra."""
        ok = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        if ok is not None:
            ok.setEnabled(allowed)

    def _refresh_ep(self) -> None:
        """A lista de en passant: as casas possíveis, mais a que já está no FEN.

        A casa colada que a posição não sustenta continua na lista, selecionada: tirá-la
        calado esconderia justamente o que deixa a posição ilegal.
        """
        current = self.draft.board.ep_square
        candidates = self.draft.ep_candidates()
        self.cmb_ep.clear()
        self.cmb_ep.addItem("nenhuma", None)
        for square in candidates:
            self.cmb_ep.addItem(chess.square_name(square), square)
        if current is not None and current not in candidates:
            self.cmb_ep.addItem(f"{chess.square_name(current)} (impossível)", current)
        index = self.cmb_ep.findData(current)
        self.cmb_ep.setCurrentIndex(max(0, index))

    def _render(self) -> None:
        size = min(max(self.board_view.width(), 420), 560)
        self.board_view.set_board_geometry(size, flipped=self.flipped)
        fill = {
            chess.square(index % 8, 7 - index // 8): UNCERTAIN_FILL
            for index in self.uncertain_squares
            if 0 <= index < 64
        }
        self.board_view.set_svg(
            chess.svg.board(
                self.draft.board,
                size=size,
                coordinates=True,
                fill=fill,
                orientation=chess.BLACK if self.flipped else chess.WHITE,
            )
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._render()

    # ------------------------------------------------------------------

    def reviewed_fen(self) -> str:
        """A posição que a pessoa confirmou.

        Sai de `chess.Board.fen()`: o número do lance e o roque que vieram com a leitura
        continuam nela, menos o que a pessoa desmarcou (R-504, R-505).
        """
        return self.draft.fen

    @classmethod
    def for_record(cls, record: dict, parent=None) -> PositionEditorDialog:
        """O editor de um registro do projeto: posição, casas incertas, motivos e o recorte.

        O roque não é mais uma pergunta de sim ou não sobre o que a leitura deduziu: são as
        quatro caixas, marcadas pelo que o FEN traz. Confirmar sem tocar nelas devolve o
        roque deduzido, e desmarcar uma o tira -- e um diagrama já revisado reabre com o que
        a pessoa decidiu, porque é o FEN dela que chega aqui.
        """
        return cls(
            record_fen(record),
            uncertain_squares=tuple(int(square) for square in record.get("uncertain_squares") or ()),
            reasons=record_review_reasons(record),
            crop=record_crop(record),
            title=f"Revisar diagrama {record.get('diagram', '')}",
            parent=parent,
        )


def reading_index(square: int) -> int:
    """Converte a ordem FEN (a8…h1) para o índice usado pelo OCR."""
    return (7 - chess.square_rank(square)) * 8 + chess.square_file(square)
