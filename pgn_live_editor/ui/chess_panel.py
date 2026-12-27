from collections.abc import Sequence

import chess
import chess.svg
from PyQt6.QtCore import Qt
from PyQt6.QtCore import pyqtSignal as Signal
from PyQt6.QtCore import pyqtSlot as Slot
from PyQt6.QtGui import QGuiApplication, QResizeEvent
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ..core.annotations import (
    ANNOTATION_COLORS,
    DEFAULT_COLOR,
    Arrow,
    SquareMark,
    VisualAnnotations,
    parse_annotations,
)
from ..core.move_tree import (
    MoveEntry,
    SelectionKey,
    build_entry_maps,
    build_move_entries,
    find_entry_for_insertion_position,
    render_game_html,
    resolve_selection_key,
)
from ..core.parser import GameAST, MoveNode
from ..services.clipboard_service import COPY_FORMATS, copy_text
from .board_input import BoardAction, Deselect, Illegal, Play, Select, legal_targets, movable_piece, press, release
from .board_view import InteractiveBoardView
from .outline_panel import OutlinePanel
from .promotion_dialog import PromotionDialog, wants_default_promotion
from .qt_helpers import single_shot
from .variant_builder_panel import VariantBuilderPanel

#: Menor altura visivel do Construtor de Variantes; o resto dele rola.
BUILDER_MIN_VISIBLE_HEIGHT = 120


class ChessPanel(QWidget):
    current_move_span_signal = Signal(int, int)
    move_focused_signal = Signal(int, int)
    move_insert_requested_signal = Signal(str, bool, int)
    excerpt_copied_signal = Signal(str)
    start_fen_requested_signal = Signal()
    #: `(node_id, VisualAnnotations)` -- a janela grava no comentario do lance.
    annotations_changed_signal = Signal(str, object)

    def __init__(self):
        super().__init__()

        self.game_ast = GameAST()
        self.start_fen = chess.STARTING_FEN
        self.entries: list[MoveEntry] = []
        self.entry_by_node_id: dict[str, MoveEntry] = {}
        self.current_entry_index = -1
        self.current_selection_key: SelectionKey | None = None
        self.current_last_move = None
        # O lance em que o replay do caminho parou, quando parou. Depois de um
        # lance que o programa nao leu ninguem sabe o que o livro jogou, e o
        # tabuleiro mostra a posicao de **antes** dele: so quem sabe disso pode
        # dizer ao usuario que a posicao nao e a do lance selecionado (C1).
        self.unreadable_move: MoveNode | None = None
        self.board = chess.Board()
        self.board_flipped = False
        # Setas e casas coloridas do lance atual (SPEC 4.4).
        self.annotations = VisualAnnotations([], [])
        self.selected_square: chess.Square | None = None
        self.input_mode: str | None = None
        self.annotate_mode = False
        self.input_origin_label: str | None = None
        self._suppress_next_editor_sync = False

        layout = QVBoxLayout(self)

        controls = QHBoxLayout()
        self.btn_prev = QPushButton("<")
        self.btn_next = QPushButton(">")
        self.btn_prev.clicked.connect(self.go_prev)
        self.btn_next.clicked.connect(self.go_next)

        self.lbl_status = QLabel("Start Position")
        self.lbl_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_meta = QLabel("0 moves | 0 issues")
        self.lbl_meta.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        # Fragmento de livro que parte de um diagrama: montar a posicao no
        # tabuleiro e um caminho muito mais curto do que escrever a FEN a mao.
        self.btn_start_fen = QPushButton("Posição inicial")
        self.btn_start_fen.setToolTip("Grava a posição do tabuleiro como [FEN] inicial desta partida")
        self.btn_start_fen.clicked.connect(self.start_fen_requested_signal.emit)

        # O botao direito ja tem dono (entrar em variante). Anotar visualmente e
        # um modo a parte, e explicito, em vez de mais um significado escondido
        # no mesmo clique.
        self.btn_annotate = QPushButton("Setas")
        self.btn_annotate.setCheckable(True)
        self.btn_annotate.setToolTip(
            "Modo anotação: arrastar com o botão direito desenha seta, clicar marca a casa. "
            "Alt vermelho, Ctrl amarelo, Shift azul. Sai como [%cal] e [%csl] no comentário."
        )
        self.btn_annotate.toggled.connect(self._on_annotate_toggled)

        controls.addWidget(self.btn_prev)
        controls.addWidget(self.lbl_status, 1)
        controls.addWidget(self.lbl_meta)
        controls.addWidget(self.btn_annotate)
        controls.addWidget(self.btn_start_fen)
        controls.addWidget(self.btn_next)
        layout.addLayout(controls)

        self.content_splitter = QSplitter(Qt.Orientation.Vertical)
        layout.addWidget(self.content_splitter, 1)

        self.board_view = InteractiveBoardView()
        self.board_view.setMinimumHeight(380)
        self.board_view.square_pressed_signal.connect(self._on_board_square_pressed)
        self.board_view.square_released_signal.connect(self._on_board_square_released)
        self.board_view.drag_finished_signal.connect(self._on_board_drag_finished)
        self.content_splitter.addWidget(self.board_view)

        preview_container = QWidget()
        preview_layout = QVBoxLayout(preview_container)
        preview_layout.setContentsMargins(0, 0, 0, 0)

        self.lbl_preview = QLabel("PGN Preview")
        self.lbl_preview.setStyleSheet("font-weight: bold; padding: 4px 0;")
        preview_layout.addWidget(self.lbl_preview)

        self.pgn_view = QTextBrowser()
        self.pgn_view.setOpenLinks(False)
        self.pgn_view.anchorClicked.connect(self._on_pgn_anchor_clicked)
        self.pgn_view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.pgn_view.customContextMenuRequested.connect(self._show_copy_menu)

        # O preview le a partida como ela sai; a arvore le como ela se
        # ramifica. Sao a mesma informacao e nenhuma das duas substitui a
        # outra -- por isso duas abas, e nao dois paineis disputando altura.
        self.outline_panel = OutlinePanel()
        self.structure_tabs = QTabWidget()
        self.structure_tabs.addTab(self.pgn_view, "Texto")
        self.structure_tabs.addTab(self.outline_panel, "Árvore")
        preview_layout.addWidget(self.structure_tabs, 1)

        self.variant_builder = VariantBuilderPanel()
        self.variant_builder.anchor_current_requested_signal.connect(self._anchor_variant_builder_to_current)
        self.variant_builder.anchor_previous_requested_signal.connect(self._anchor_variant_builder_to_previous)

        self.content_splitter.addWidget(preview_container)
        # O construtor pede uns 460 px, e empilhado aqui levava a altura minima
        # da janela a 1299, mais do que uma tela de 1080 linhas mostra.
        self.variant_builder_scroll = QScrollArea()
        self.variant_builder_scroll.setWidgetResizable(True)
        self.variant_builder_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.variant_builder_scroll.setMinimumHeight(BUILDER_MIN_VISIBLE_HEIGHT)
        self.variant_builder_scroll.setWidget(self.variant_builder)
        self.content_splitter.addWidget(self.variant_builder_scroll)
        self.content_splitter.setStretchFactor(0, 2)
        self.content_splitter.setStretchFactor(1, 1)
        self.content_splitter.setStretchFactor(2, 1)

        self.render_board()
        self._refresh_preview()
        self._update_controls()

    def resizeEvent(self, event: QResizeEvent | None):
        super().resizeEvent(event)
        self.render_board(self.current_last_move)

    def _board_svg_size(self) -> int:
        width = max(self.board_view.width(), 420)
        height = max(self.board_view.height(), 420)
        return max(280, min(width - 24, height - 24, 560))

    def flip_board(self):
        self.board_flipped = not self.board_flipped
        self.render_board(self.current_last_move)

    def render_board(self, last_move=None):
        self.current_last_move = last_move
        board_size = self._board_svg_size()
        self.board_view.set_board_geometry(board_size, flipped=self.board_flipped)
        svg = chess.svg.board(
            self.board,
            size=board_size,
            lastmove=last_move,
            orientation=chess.BLACK if self.board_flipped else chess.WHITE,
            coordinates=True,
            borders=False,
            fill=self._board_fill(),
            arrows=self._board_arrows(),
        ).encode("utf-8")
        self.board_view.set_svg(svg.decode("utf-8"))

    def _board_fill(self) -> dict[chess.Square, str]:
        fill: dict[chess.Square, str] = {}
        # As casas marcadas pelo livro entram primeiro: a selecao em curso e
        # mais importante e pode cobri-las.
        for mark in self.annotations.squares:
            fill[mark.square] = ANNOTATION_COLORS.get(mark.color, ANNOTATION_COLORS["G"]) + "88"

        if self.selected_square is not None:
            fill[self.selected_square] = "#f1c75b88"
            for target in legal_targets(self.board, self.selected_square):
                fill[target] = "#6ecf8b88"
        return fill

    def _board_arrows(self) -> list[chess.svg.Arrow]:
        return [
            chess.svg.Arrow(
                arrow.tail,
                arrow.head,
                color=ANNOTATION_COLORS.get(arrow.color, ANNOTATION_COLORS["G"]),
            )
            for arrow in self.annotations.arrows
        ]

    def _current_entry(self) -> MoveEntry | None:
        if 0 <= self.current_entry_index < len(self.entries):
            return self.entries[self.current_entry_index]
        return None

    def current_entry(self) -> MoveEntry | None:
        return self._current_entry()

    def go_first(self):
        """Home: volta a posicao inicial da partida."""
        self._reset_board_position()

    def go_last(self):
        """End: vai ao ultimo lance da linha que esta sendo percorrida."""
        if self.entries:
            self._apply_entry(self.entries[-1], focus_editor=True)

    def variation_owner_of(self, entry: MoveEntry):
        """(lance dono, indice da variante) do lance selecionado, ou (None, -1).

        O `node_id` alterna indice de lance e indice de variante -- `2.0.1` e o
        lance 1 da variante 0 do lance 2 da linha principal.
        """
        parts = [int(part) for part in entry.node_id.split(".")]
        if len(parts) < 3:
            return (None, -1)

        moves = self.game_ast.moves
        owner = None
        index = 0
        while index + 2 < len(parts):
            owner = moves[parts[index]]
            variation_index = parts[index + 1]
            moves = owner.variations[variation_index]
            index += 2

        return (owner, parts[-2])

    def _show_loose_position(self, fen: str):
        """Mostra `fen` como posicao solta: nenhum lance do texto fica selecionado.

        Sai a selecao, sai o modo de entrada e saem as anotacoes visuais -- elas
        pertencem ao lance que estava selecionado, e manter qualquer uma delas
        deixa seta de um lance apontando para outra posicao. Quem chama diz
        depois o que vai na barra de estado.

        A posicao vem de fora e e conhecida, entao nao ha lance ilegivel
        pendente: o aviso de que o tabuleiro parou antes de um deles sai junto.
        """
        self.current_entry_index = -1
        self.current_selection_key = None
        self.selected_square = None
        self.input_mode = None
        self.input_origin_label = None
        self.unreadable_move = None
        self.annotations = VisualAnnotations([], [])
        self.board.set_fen(fen)
        self.render_board(None)

    def _reset_board_position(self):
        self._show_loose_position(self.start_fen)
        self._restore_status_label()
        self._refresh_preview()
        self._update_controls()
        self.current_move_span_signal.emit(-1, -1)

    def show_fen_position(self, fen: str):
        """Mostra uma posição externa (por exemplo, um diagrama do PDF)."""
        self._show_loose_position(fen)
        self.lbl_status.setText("Posição do diagrama PDF")
        self._refresh_preview()
        self._update_controls()

    def _update_controls(self):
        self.btn_prev.setEnabled(self.current_entry_index >= 0)
        self.btn_next.setEnabled(self.current_entry_index < len(self.entries) - 1)

        issue_count = len(self.game_ast.issues)
        self.lbl_meta.setText(f"{len(self.entries)} moves | {issue_count} issues")
        self.lbl_preview.setText("PGN Preview" if issue_count == 0 else f"PGN Preview | {issue_count} issue(s)")

    def show_outline(self):
        """Traz a arvore para a frente -- o `F7` do menu."""
        self.structure_tabs.setCurrentWidget(self.outline_panel)

    def _refresh_preview(self):
        current_entry = self._current_entry()
        current_node_id = current_entry.node_id if current_entry else None
        self.pgn_view.setHtml(render_game_html(self.game_ast, self.entries, current_node_id))
        if current_node_id:
            # Com dono: se o painel morrer antes do disparo, o timer morre
            # junto e ninguem chama `scrollToAnchor` num objeto destruido.
            single_shot(self, 0, lambda node_id=current_node_id: self.pgn_view.scrollToAnchor(node_id))

    def _turn_marker(self) -> str:
        return (
            f"{self.board.fullmove_number}..." if self.board.turn == chess.BLACK else f"{self.board.fullmove_number}."
        )

    def _printed_move(self, node: MoveNode) -> str:
        """O lance como a pagina o imprime: `16. Bxf6`, `16... Bd8`, ou so a SAN.

        O numero vem do texto quando ele o traz. Quando nao, a posicao de antes
        do lance diz se e lance de pretas, e so ai ele ganha o `16...`.
        """
        number = node.number or ""
        if not number and node.parent_fen:
            parent_board = chess.Board(node.parent_fen)
            if parent_board.turn == chess.BLACK:
                number = f"{parent_board.fullmove_number}..."
        return f"{number} {node.display_san}".strip()

    def _move_label(self, node: MoveNode) -> str:
        label = self._printed_move(node)
        return label if node.is_valid else f"{label} [INVALID]"

    def _unreadable_label(self, node: MoveNode) -> str:
        """`Lance ilegível (16. Qz9)`; quem chama completa a frase com o que isso impede.

        Sem o `[INVALID]` de `_move_label`: a frase inteira ja diz que o lance
        nao foi lido, e repetir isso dentro dos parenteses so atrapalha quem le
        dali o lance que tem de procurar na pagina.
        """
        return f"Lance ilegível ({self._printed_move(node)})"

    def _current_position_label(self, entry: MoveEntry) -> str:
        return f"após {self._move_label(entry.node)}"

    def _restore_status_label(self):
        if self.unreadable_move is not None:
            # Antes de qualquer outro rotulo: de que lance e a posicao desenhada
            # importa mais do que qual lance esta selecionado, e os outros
            # rotulos todos -- o do lance, a vez de jogar da variante --
            # afirmariam que o tabuleiro esta onde ele nao esta (C1).
            self.lbl_status.setText(
                f"{self._unreadable_label(self.unreadable_move)}: o tabuleiro mostra a posição antes dele"
            )
            return

        if self.input_mode == "variation":
            origin = self.input_origin_label or "lance atual"
            self.lbl_status.setText(f"Variante de {origin} | {self._turn_marker()}")
            return

        if self.input_mode == "current":
            self.lbl_status.setText(f"Digitacao pelo tabuleiro | {self._turn_marker()}")
            return

        current_entry = self._current_entry()
        if current_entry is None:
            self.lbl_status.setText("Start Position")
            return

        self.lbl_status.setText(self._move_label(current_entry.node))

    def _replay(self, path) -> tuple[chess.Board, chess.Move | None, MoveNode | None]:
        """Rejoga `path` desde `start_fen`: (tabuleiro, ultimo lance, lance em que parou).

        Para no primeiro lance invalido ou ilegal e devolve **esse lance**: ali o
        tabuleiro deixou de acompanhar o texto, e dali em diante nao ha posicao
        nenhuma a oferecer -- ninguem sabe o que o livro jogou. Caminho lido
        inteiro devolve `None` no lugar do lance.
        """
        board = chess.Board(self.start_fen)
        last_move = None
        for move in path:
            if not move.is_valid:
                return board, last_move, move
            try:
                last_move = board.push_san(move.display_san)
            except ValueError:
                return board, last_move, move
        return board, last_move, None

    def _anchor_variant_builder_to_current(self):
        current_entry = self._current_entry()
        if current_entry is None:
            self.variant_builder.set_anchor(self.start_fen, "posição inicial")
            return

        self._set_variant_anchor(current_entry.path, self._current_position_label(current_entry))

    def _anchor_variant_builder_to_previous(self):
        current_entry = self._current_entry()
        if current_entry is None:
            self.variant_builder.set_anchor(self.start_fen, "posição inicial")
            return

        self._set_variant_anchor(current_entry.path[:-1], f"antes de {self._move_label(current_entry.node)}")

    def _set_variant_anchor(self, path, label: str):
        """Ancora o construtor na posicao ao fim de `path`, ou diz por que nao ha onde.

        Antes o replay parava no lance torto e a posicao de **antes** dele ia
        como se fosse a pedida: a variante montada ali saia escrita como
        alternativa de um lance que nunca esteve naquela posicao (C1). A posicao
        antes do lance ilegivel continua valendo -- e dela que se corrige o
        livro --, e so a de depois e que nao existe.
        """
        board, _last_move, unreadable = self._replay(path)
        if unreadable is not None:
            self.lbl_status.setText(
                f"{self._unreadable_label(unreadable)}: não se sabe a posição para ancorar a variante"
            )
            return

        self.variant_builder.set_anchor(board.fen(), label)

    def _set_board_from_path(self, path) -> chess.Move | None:
        board, last_move, unreadable = self._replay(path)
        self.board = board
        self.unreadable_move = unreadable
        self.selected_square = None
        self.render_board(last_move)
        return last_move

    def _restore_synced_board(self):
        self.input_mode = None
        self.input_origin_label = None
        restored_entry = resolve_selection_key(self.entries, self.current_selection_key)
        if restored_entry:
            self._apply_entry(restored_entry, focus_editor=False)
        else:
            # Sem lance para voltar a selecionar, o que sobra e a posicao
            # inicial sem selecao nenhuma -- que e `_reset_board_position` por
            # inteiro. Em copia, cada estado novo do painel (o aviso de lance
            # ilegivel inclusive) precisava ser lembrado nos dois lugares.
            self._reset_board_position()

    def _begin_variation_input_mode(self) -> bool:
        current_entry = self._current_entry()
        if current_entry is None:
            self.lbl_status.setText("Selecione um lance antes de iniciar uma variante")
            return False

        self.input_mode = "variation"
        self.input_origin_label = self._move_label(current_entry.node)
        self._set_board_from_path(current_entry.path[:-1])
        self._restore_status_label()
        return True

    def _ensure_current_input_mode(self):
        if self.input_mode is None:
            self.input_mode = "current"
            self.input_origin_label = None
            self._restore_status_label()

    def _apply_entry(self, entry: MoveEntry, focus_editor: bool = False):
        self.current_entry_index = self.entries.index(entry)
        self.current_selection_key = entry.selection_key
        self.input_mode = None
        self.input_origin_label = None
        self._load_annotations_of(entry)
        self._set_board_from_path(entry.path)
        self._restore_status_label()
        self._refresh_preview()
        self._update_controls()
        self.current_move_span_signal.emit(entry.start_index, entry.end_index)

        if focus_editor:
            self.move_focused_signal.emit(entry.start_index, entry.end_index)

    def go_prev(self):
        if self.current_entry_index < 0:
            if self.entries:
                self._apply_entry(self.entries[0], focus_editor=False)
            return

        new_index = max(-1, self.current_entry_index - 1)
        if new_index == -1:
            self._reset_board_position()
            return

        self._apply_entry(self.entries[new_index], focus_editor=True)

    def go_next(self):
        if not self.entries:
            return

        new_index = 0 if self.current_entry_index < 0 else self.current_entry_index + 1
        if new_index < len(self.entries):
            self._apply_entry(self.entries[new_index], focus_editor=True)

    def _show_copy_menu(self, point):
        """Menu de contexto na arvore de lances: recortar trechos da partida."""
        menu = QMenu(self)
        entry = self._current_entry()

        for copy_format in COPY_FORMATS:
            action = menu.addAction(copy_format.label)
            action.setEnabled(entry is not None or not copy_format.needs_entry)
            action.triggered.connect(lambda _checked=False, key=copy_format.key: self.copy_excerpt(key))

        menu.exec(self.pgn_view.mapToGlobal(point))
        # Filho do painel: sem isto, um menu a mais na memoria por clique (U-13).
        menu.deleteLater()

    def copy_excerpt(self, key: str) -> str:
        text = copy_text(
            key,
            self.game_ast,
            self._current_entry(),
            self.start_fen,
            dict(self.game_ast.headers),
        )
        if not text:
            self.lbl_status.setText("Não há o que copiar nesta posição.")
            return ""

        clipboard = QGuiApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(text)
        self.excerpt_copied_signal.emit(text)
        return text

    def _on_pgn_anchor_clicked(self, url):
        node_id = url.toString()
        if node_id.startswith("move:"):
            node_id = node_id[len("move:") :]
        entry = self.entry_by_node_id.get(node_id)
        if entry:
            self._apply_entry(entry, focus_editor=True)

    def _select_square(self, square: chess.Square | None):
        self.selected_square = square
        self.render_board(self.current_last_move)

    def _resolve_candidate_move(self, moves: Sequence[chess.Move], force_queen: bool = False) -> chess.Move | None:
        """Um so lance possivel: e ele. Varios: e promocao, e quem decide e o usuario.

        `force_queen` (soltar com Shift) atalha a pergunta -- e a resposta em
        quase toda partida, e ninguem quer um dialogo a cada peao que chega.
        Devolve `None` se o usuario fechou o dialogo sem escolher.
        """
        if len(moves) == 1:
            return moves[0]

        def with_promotion(piece_type: int) -> chess.Move | None:
            return next((move for move in moves if move.promotion == piece_type), None)

        if force_queen:
            return with_promotion(chess.QUEEN) or moves[0]

        chosen = PromotionDialog.ask(self.board.turn, self)
        if chosen is None:
            return None
        return with_promotion(chosen) or moves[0]

    def _commit_board_move(self, move: chess.Move):
        san = self.board.san(move)
        is_white_turn = self.board.turn == chess.WHITE
        fullmove_number = self.board.fullmove_number
        last_move = self.board.push(move)
        self.selected_square = None
        self.render_board(last_move)
        self._ensure_current_input_mode()
        self._restore_status_label()
        self._suppress_next_editor_sync = True
        self.move_insert_requested_signal.emit(san, is_white_turn, fullmove_number)

    def _apply_board_action(self, action: BoardAction, force_queen: bool = False):
        match action:
            case Select(square):
                self._select_square(square)
                self.lbl_status.setText(f"Selecionado {chess.square_name(square)}")
            case Deselect():
                self._select_square(None)
                self._restore_status_label()
            case Play() if self.unreadable_move is not None:
                # O tabuleiro nao esta na posicao do lance selecionado, e o
                # texto escreve o lance digitado logo depois dele: o que o
                # usuario jogasse aqui entraria no livro como continuacao de um
                # lance que ninguem leu, em outra posicao (C1). Selecionar e ver
                # as casas legais da posicao conhecida continua valendo.
                self.lbl_status.setText(
                    f"{self._unreadable_label(self.unreadable_move)}: corrija-o antes de jogar pelo tabuleiro"
                )
            case Play(moves):
                move = self._resolve_candidate_move(moves, force_queen)
                if move is not None:
                    self._commit_board_move(move)
                    return
                # Promocao cancelada: a peca volta para onde estava.
                self._select_square(None)
                self._restore_status_label()
            case Illegal():
                self.lbl_status.setText("Destino ilegal para a peça selecionada")

    def _on_board_square_pressed(self, square: chess.Square, button_value: int):
        button = Qt.MouseButton(button_value)

        if button == Qt.MouseButton.RightButton:
            if self.annotate_mode:
                self._toggle_square_mark(SquareMark(square, DEFAULT_COLOR))
                return
            if self.input_mode is None:
                self._begin_variation_input_mode()
            else:
                self._restore_synced_board()
            return

        # A peca fantasma so aparece se o arrasto realmente comecar.
        self.board_view.set_ghost_piece(movable_piece(self.board, square))
        self._apply_board_action(press(self.board, self.selected_square, square, button_value))

    def _on_board_square_released(self, square: chess.Square, button_value: int):
        self._apply_board_action(release(self.board, self.selected_square, square, button_value))

    def _on_board_drag_finished(self, origin: int, target: int, button_value: int, modifiers: int):
        """Arrastar da origem ao destino: lance com o botao esquerdo, seta com o direito."""
        button = Qt.MouseButton(button_value)

        if button == Qt.MouseButton.RightButton:
            if self.annotate_mode:
                self._toggle_arrow(Arrow(origin, target, self._annotation_color(modifiers)))
            return

        if self.selected_square != origin:
            self._select_square(origin)
        self._apply_board_action(
            release(self.board, self.selected_square, target, button_value),
            force_queen=wants_default_promotion(Qt.KeyboardModifier(modifiers)),
        )

    # ------------------------------------------------------------------
    # Setas e casas coloridas (SPEC 4.4)
    # ------------------------------------------------------------------

    @staticmethod
    def _annotation_color(modifiers: int) -> str:
        """Verde e o padrao; Alt vermelho, Ctrl amarelo, Shift azul."""
        flags = Qt.KeyboardModifier(modifiers)
        if flags & Qt.KeyboardModifier.AltModifier:
            return "R"
        if flags & Qt.KeyboardModifier.ControlModifier:
            return "Y"
        if flags & Qt.KeyboardModifier.ShiftModifier:
            return "B"
        return DEFAULT_COLOR

    def _on_annotate_toggled(self, enabled: bool):
        self.annotate_mode = enabled
        if enabled:
            self.lbl_status.setText("Modo anotação: direito arrasta seta, direito clica marca casa")
        else:
            self._restore_status_label()

    def current_annotations(self) -> VisualAnnotations:
        return self.annotations

    def _toggle_arrow(self, arrow: Arrow):
        self.annotations = self.annotations.toggled_arrow(arrow)
        self.render_board(self.current_last_move)
        self._emit_annotations()

    def _toggle_square_mark(self, mark: SquareMark):
        self.annotations = self.annotations.toggled_square(mark)
        self.render_board(self.current_last_move)
        self._emit_annotations()

    def _emit_annotations(self):
        """Quem grava no texto bruto e a janela: aqui so se desenha."""
        entry = self._current_entry()
        if entry is not None:
            self.annotations_changed_signal.emit(entry.node_id, self.annotations)

    def _load_annotations_of(self, entry):
        """As anotacoes vem do comentario do lance -- e onde o PGN as guarda."""
        comments = list(entry.node.comments_after) + list(entry.node.comments_before) if entry else []
        self.annotations = parse_annotations(" ".join(comments))

    @Slot(int)
    def on_editor_cursor_moved(self, position: int):
        if self._suppress_next_editor_sync:
            self._suppress_next_editor_sync = False
            return

        if self.input_mode is not None:
            self.input_mode = None
            self.input_origin_label = None

        entry = find_entry_for_insertion_position(self.entries, position)
        if not entry:
            if self.current_entry_index >= 0 or self.selected_square is not None:
                self._reset_board_position()
            return

        current_entry = self._current_entry()
        if current_entry and current_entry.node_id == entry.node_id:
            return

        self._apply_entry(entry, focus_editor=False)

    @Slot(object)
    def on_game_parsed(self, ast: GameAST):
        self.game_ast = ast
        self.entries = build_move_entries(ast)
        self.entry_by_node_id, _by_move_identity = build_entry_maps(self.entries)
        self.outline_panel.set_game(ast)

        if self.input_mode is not None:
            restored_entry = resolve_selection_key(self.entries, self.current_selection_key)
            if restored_entry:
                self.current_entry_index = self.entries.index(restored_entry)
                self.current_selection_key = restored_entry.selection_key
            else:
                self.current_entry_index = -1
                self.current_selection_key = None

            self._refresh_preview()
            self._update_controls()
            self._restore_status_label()
            return

        restored_entry = resolve_selection_key(self.entries, self.current_selection_key)
        if restored_entry:
            self._apply_entry(restored_entry, focus_editor=False)
        else:
            self._reset_board_position()
