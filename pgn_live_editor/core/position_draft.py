"""A posicao que se esta montando no editor de posicao (Fase 54).

O editor casa a casa que existia antes tinha uma caixa de pecas e um clique: dava para
trocar uma peca, e nada mais. Os diagramas que o reconhecedor reprova precisam de mais que
isso -- sao paginas com algarismo impresso na casa, em que metade do tabuleiro sai errada --,
e quem corrige precisa dizer tambem de quem e a vez, que roque ainda existe e qual casa esta
em en passant, senao a posicao corrigida continua ilegal por um motivo que nao esta no
tabuleiro.

**Por que um rascunho, e nao o `chess.Board` cru.** Tres perguntas da interface nao sao do
tabuleiro: que direito de roque *pode* ser marcado (rei e torre na casa de origem), que casa
*pode* estar em en passant (a regra do `Board.status()`, e nao qualquer casa da fila) e por
que a posicao e ilegal, em portugues. Sem um lugar para elas, cada uma virava um `if` no meio
do desenho da caixa, e o motivo de o OK estar desligado nao tinha teste sem Qt.

Nada aqui levanta por FEN torta: `set_fen` devolve o motivo como texto, que e o que a linha
do FEN mostra enquanto a pessoa digita.
"""

from __future__ import annotations

from dataclasses import dataclass

import chess

from ..chess_diagram_ocr.fen_utils import describe_status
from .fen_tools import fen_error

#: As duas entradas da paleta que nao poem peca nenhuma.
TOOL_MOVE = "mover"
TOOL_ERASE = "apagar"


@dataclass(frozen=True)
class Tool:
    """Uma entrada da paleta: o que o clique no tabuleiro faz.

    `piece` None e a ferramenta que nao poe peca: `TOOL_ERASE` apaga a casa e `TOOL_MOVE`
    nao toca nela -- com ela o gesto e arrastar uma peca de uma casa para outra.
    """

    key: str
    label: str
    piece: chess.Piece | None = None

    @property
    def paints(self) -> bool:
        """Um clique nesta ferramenta escreve na casa (poe uma peca ou a apaga)."""
        return self.key != TOOL_MOVE


#: A ordem da paleta, do rei ao peao, como num editor de posicao impresso.
PIECE_NAMES: tuple[tuple[int, str], ...] = (
    (chess.KING, "rei"),
    (chess.QUEEN, "dama"),
    (chess.ROOK, "torre"),
    (chess.BISHOP, "bispo"),
    (chess.KNIGHT, "cavalo"),
    (chess.PAWN, "peão"),
)

COLOR_NAMES: tuple[tuple[chess.Color, str], ...] = ((chess.WHITE, "Brancas"), (chess.BLACK, "Pretas"))


def _piece_tools() -> tuple[Tool, ...]:
    """As doze pecas da paleta; a chave e o simbolo FEN delas."""
    return tuple(
        Tool(chess.Piece(kind, color).symbol(), f"{color_name}: {name}", chess.Piece(kind, color))
        for color, color_name in COLOR_NAMES
        for kind, name in PIECE_NAMES
    )


#: Mover, as doze pecas, apagar.
PALETTE: tuple[Tool, ...] = (Tool(TOOL_MOVE, "Mover peças"), *_piece_tools(), Tool(TOOL_ERASE, "Apagar"))


@dataclass(frozen=True)
class CastlingRight:
    """Um direito de roque e as duas casas sem as quais ele nao existe."""

    letter: str
    label: str
    king_square: int
    rook_square: int

    @property
    def color(self) -> chess.Color:
        return chess.WHITE if self.letter.isupper() else chess.BLACK


CASTLING_RIGHTS: tuple[CastlingRight, ...] = (
    CastlingRight("K", "Brancas O-O", chess.E1, chess.H1),
    CastlingRight("Q", "Brancas O-O-O", chess.E1, chess.A1),
    CastlingRight("k", "Pretas O-O", chess.E8, chess.H8),
    CastlingRight("q", "Pretas O-O-O", chess.E8, chess.A8),
)


class PositionDraft:
    """O tabuleiro em edicao, mais o que o FEN carrega ao redor dele.

    Nenhuma escrita devolve nada: quem edita redesenha a caixa inteira depois do gesto, e
    perguntar "mudou?" a cada escrita so teria valor para quem quisesse redesenhar menos.
    """

    def __init__(self, fen: str = chess.STARTING_FEN):
        self.board = chess.Board(fen)
        self._clean_rights()

    # ------------------------------------------------------------------
    # Leitura
    # ------------------------------------------------------------------

    @property
    def fen(self) -> str:
        """O FEN da posicao, com a casa de en passant que a pessoa escolheu.

        `en_passant="fen"` e deliberado: o padrao do python-chess so escreve a casa quando a
        captura e possivel de verdade, e a casa escolhida sumiria do FEN sem um aviso.
        """
        return self.board.fen(en_passant="fen")

    @property
    def is_legal(self) -> bool:
        return self.board.status() == chess.STATUS_VALID

    def problems(self) -> tuple[str, ...]:
        """Por que a posicao e ilegal, em portugues; vazio quando ela e legal.

        Roque e en passant contam aqui, ao contrario da leitura de um diagrama: ali eles sao
        artefato do sufixo que o reconhecedor poe no FEN, e aqui a pessoa acabou de escolher
        os dois.
        """
        return describe_status(self.board.status(), ignore=())

    def available_rights(self) -> frozenset[str]:
        """Os direitos de roque que a colocacao de pecas permite marcar."""
        return frozenset(right.letter for right in CASTLING_RIGHTS if self._right_stands(right))

    def rights(self) -> frozenset[str]:
        """Os direitos de roque marcados agora."""
        return frozenset(self.board.castling_xfen()) - {"-"}

    def ep_candidates(self) -> tuple[int, ...]:
        """As casas que podem estar em en passant, pela regra do `Board.status()`.

        O peao que avancou duas casas tem de estar atras da casa, e a casa e a que ele
        atravessou tem de estar vazias. Uma casa fora dessa lista deixa a posicao ilegal, e e
        por isso que a lista existe: a escolha vira uma entre tres, em vez de uma entre 64.
        """
        rank, step = (5, -8) if self.board.turn == chess.WHITE else (2, 8)
        pawn = chess.Piece(chess.PAWN, not self.board.turn)
        candidates = []
        for file in range(8):
            square = chess.square(file, rank)
            if self.board.piece_at(square) or self.board.piece_at(square - step):
                continue
            if self.board.piece_at(square + step) == pawn:
                candidates.append(square)
        return tuple(candidates)

    # ------------------------------------------------------------------
    # Escrita
    # ------------------------------------------------------------------

    def set_fen(self, text: str) -> str | None:
        """Le um FEN colado; devolve o motivo de ele nao ser uma posicao, ou `None`.

        O motivo vem de `fen_tools.fen_error`, a resposta unica do programa para "este texto
        e uma posicao?" -- a caixa nao tem um `try` proprio.
        """
        problem = fen_error(text)
        if problem is None:
            self.reset(text.strip())
        return problem

    def put(self, square: int, piece: chess.Piece | None) -> None:
        """Poe (ou apaga, com `None`) uma peca na casa."""
        self.board.set_piece_at(square, piece)
        self._drop_impossible()

    def use(self, tool: Tool, square: int) -> None:
        """Aplica a ferramenta da paleta na casa. `TOOL_MOVE` nao escreve nada."""
        if tool.paints:
            self.put(square, tool.piece)

    def move(self, origin: int, destination: int) -> None:
        """Leva a peca de uma casa para outra, sem perguntar se o lance e legal.

        Montar uma posicao nao e jogar: o rei vai para o meio do tabuleiro se for ali que o
        livro o imprime. Casa vazia nao leva nada, e o destino recebe por cima.
        """
        piece = self.board.piece_at(origin)
        if piece is None or origin == destination:
            return
        for square, content in ((origin, None), (destination, piece)):
            self.put(square, content)

    def set_turn(self, white: bool) -> None:
        self.board.turn = white
        # A casa de en passant e do lado que acabou de avancar o peao: trocar a vez a invalida.
        self._drop_impossible()

    def set_rights(self, letters: frozenset[str]) -> None:
        """Marca os direitos de roque pedidos que a colocacao de pecas sustenta."""
        wanted = letters & self.available_rights()
        self.board.set_castling_fen("".join(sorted(wanted, key=_RIGHT_ORDER.index)) or "-")

    def set_ep(self, square: int | None) -> None:
        self.board.ep_square = square

    def set_clocks(self, halfmove: int, fullmove: int) -> None:
        # Quem limita os dois numeros e a faixa das caixas de giro que os escrevem; aqui eles
        # entram como vem, do mesmo modo que `chess.Board` os guarda.
        self.board.halfmove_clock = halfmove
        self.board.fullmove_number = fullmove

    def reset(self, fen: str) -> None:
        """Volta a posicao a `fen` -- a inicial ou o tabuleiro vazio, pelos botoes."""
        self.board.set_fen(fen)
        self._clean_rights()

    # ------------------------------------------------------------------

    def _right_stands(self, right: CastlingRight) -> bool:
        return self.board.piece_at(right.king_square) == chess.Piece(chess.KING, right.color) and self.board.piece_at(
            right.rook_square
        ) == chess.Piece(chess.ROOK, right.color)

    def _clean_rights(self) -> None:
        """Tira os direitos cujo rei ou torre nao esta na casa de origem.

        O FEN de `castling_xfen()` ja nao os escreve, mas os bits continuam no tabuleiro e o
        `status()` acusa "direitos de roque incompatíveis" sobre um FEN que mostra `-`. Isso
        desligaria o OK por um motivo que a pessoa nao consegue ver em lugar nenhum.
        """
        self.board.castling_rights = self.board.clean_castling_rights()

    def _drop_impossible(self) -> None:
        """A casa de en passant que a posicao nova nao sustenta mais sai junto com ela.

        Mexer numa peca ou na vez pode tirar o peao de tras da casa. Mante-la seria deixar a
        posicao ilegal por causa de uma escolha que a pessoa fez noutra posicao.
        """
        if self.board.ep_square is not None and self.board.ep_square not in self.ep_candidates():
            self.board.ep_square = None
        self._clean_rights()


#: A ordem em que o FEN escreve os direitos de roque.
_RIGHT_ORDER = [right.letter for right in CASTLING_RIGHTS]
