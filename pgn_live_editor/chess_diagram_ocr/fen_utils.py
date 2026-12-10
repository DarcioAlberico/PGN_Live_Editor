from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

import chess

from .config import IDX_TO_CLASS, PIECE_TO_IDX

# --------------------------------------------------------------------------------------
# Classificacao de legalidade
#
# O criterio nao e uma lista arbitraria de status, e sim: a violacao depende do lado a
# jogar ou nao?
#
# Um diagrama de livro nao carrega o lado a jogar. O pipeline preenche "w" por padrao
# (ver _normalize_fen), entao qualquer violacao que dependa de quem joga pode ser apenas
# um artefato desse preenchimento -- e nao um erro de reconhecimento.
#
#   FATAL  = viola uma regra independente do lado a jogar (material, contagem de reis,
#            peoes em fila impossivel). E erro de reconhecimento de verdade.
#   XEQUE  = depende de quem joga. Frequentemente indica apenas que o lado a jogar e o
#            oposto do assumido; S-17 usa exatamente esse sinal para inferi-lo.
#
# Statuses ignorados (BAD_CASTLING_RIGHTS, INVALID_EP_SQUARE) sao artefatos do sufixo
# "w - - 0 1" adicionado automaticamente e nao dizem nada sobre a posicao reconhecida.
# --------------------------------------------------------------------------------------

FATAL_STATUSES: tuple[chess.Status, ...] = (
    chess.STATUS_NO_WHITE_KING,
    chess.STATUS_NO_BLACK_KING,
    chess.STATUS_TOO_MANY_KINGS,
    chess.STATUS_TOO_MANY_WHITE_PAWNS,
    chess.STATUS_TOO_MANY_BLACK_PAWNS,
    chess.STATUS_TOO_MANY_WHITE_PIECES,
    chess.STATUS_TOO_MANY_BLACK_PIECES,
    chess.STATUS_PAWNS_ON_BACKRANK,
    chess.STATUS_EMPTY,
)

IGNORED_STATUSES: tuple[chess.Status, ...] = (
    chess.STATUS_BAD_CASTLING_RIGHTS,
    chess.STATUS_INVALID_EP_SQUARE,
)

_STATUS_DESCRIPTIONS: dict[chess.Status, str] = {
    chess.STATUS_NO_WHITE_KING: "falta o rei branco",
    chess.STATUS_NO_BLACK_KING: "falta o rei preto",
    chess.STATUS_TOO_MANY_KINGS: "mais de um rei da mesma cor",
    chess.STATUS_TOO_MANY_WHITE_PAWNS: "peões brancos demais",
    chess.STATUS_TOO_MANY_BLACK_PAWNS: "peões pretos demais",
    chess.STATUS_TOO_MANY_WHITE_PIECES: "peças brancas demais",
    chess.STATUS_TOO_MANY_BLACK_PIECES: "peças pretas demais",
    chess.STATUS_PAWNS_ON_BACKRANK: "peão na primeira ou na oitava fila",
    chess.STATUS_EMPTY: "tabuleiro vazio",
    chess.STATUS_OPPOSITE_CHECK: "o lado que não joga está em xeque",
    chess.STATUS_IMPOSSIBLE_CHECK: "configuração de xeque impossível",
    chess.STATUS_TOO_MANY_CHECKERS: "peças demais dando xeque",
    chess.STATUS_BAD_CASTLING_RIGHTS: "direitos de roque incompatíveis com a posição",
    chess.STATUS_INVALID_EP_SQUARE: "casa de en passant inválida",
}


@dataclass(frozen=True)
class PositionCheck:
    """Resultado da checagem de legalidade de uma posição reconhecida."""

    fen: str
    status: chess.Status
    is_legal: bool
    """A posição é legal exatamente como foi informada (incluindo o lado a jogar)."""

    is_fatal: bool
    """Viola uma regra independente do lado a jogar: erro real de reconhecimento."""

    legal_turn: chess.Color | None
    """Cor para a qual a posição é legal, se existir alguma.

    Quando `is_legal` é False mas `legal_turn` não é None, a posição está correta e
    apenas o lado a jogar foi assumido errado -- é o sinal que S-17 usa para inferi-lo.
    """

    problems: tuple[str, ...]
    """Descrições em pt-BR dos problemas encontrados, prontas para exibição."""

    @property
    def needs_side_to_move_flip(self) -> bool:
        """A posição só é ilegal por causa do lado a jogar assumido."""
        return not self.is_legal and not self.is_fatal and self.legal_turn is not None

    @property
    def missing_king(self) -> bool:
        """Falta o rei de alguma cor: a leitura perdeu a peca que todo diagrama tem."""
        return bool(self.status & (chess.STATUS_NO_WHITE_KING | chess.STATUS_NO_BLACK_KING))

    @property
    def impossible(self) -> bool:
        """Nenhuma das duas vezes e legal sem que uma regra fixa caia, como os dois reis em xeque (O-08)."""
        return not self.is_legal and not self.is_fatal and self.legal_turn is None


def describe_status(status: chess.Status, *, ignore: Sequence[chess.Status] = IGNORED_STATUSES) -> tuple[str, ...]:
    """Traduz um `chess.Status` em descrições legíveis, sem os flags de `ignore`.

    Os dois lados querem coisas diferentes do mesmo mapa, e por isso `ignore` é argumento em
    vez de regra fixa. Na leitura de um diagrama, roque e en passant são artefato do sufixo
    `w - - 0 1` que o pipeline acrescenta e não dizem nada sobre a posição reconhecida. No
    editor de posição a pessoa escolheu os dois à mão, e calar sobre eles esconderia o motivo
    de o OK estar desligado (`core/position_draft.py`).
    """
    problems = [text for flag, text in _STATUS_DESCRIPTIONS.items() if status & flag and flag not in ignore]
    return tuple(problems)


def _status_for_turn(board: chess.Board, turn: chess.Color) -> chess.Status:
    probe = board.copy(stack=False)
    probe.turn = turn
    return probe.status()


def check_position(fen: str) -> PositionCheck:
    """Avalia a legalidade de uma posição pelas regras do xadrez: contagem de reis e de
    peças, peões em filas impossíveis e configurações de xeque.
    """
    normalized = _normalize_fen(fen)
    try:
        board = chess.Board(normalized)
    except (ValueError, AttributeError, TypeError):
        return PositionCheck(
            fen=normalized,
            status=chess.STATUS_EMPTY,
            is_legal=False,
            is_fatal=True,
            legal_turn=None,
            problems=("FEN não pôde ser interpretada",),
        )

    status = board.status()
    relevant = _relevant_status(status)
    is_fatal = any(relevant & flag for flag in FATAL_STATUSES)

    legal_turn: chess.Color | None = None
    if not is_fatal:
        for turn in (board.turn, not board.turn):
            if _relevant_status(_status_for_turn(board, turn)) == chess.STATUS_VALID:
                legal_turn = turn
                break

    return PositionCheck(
        fen=normalized,
        status=status,
        is_legal=relevant == chess.STATUS_VALID,
        is_fatal=is_fatal,
        legal_turn=legal_turn,
        problems=describe_status(status),
    )


def _relevant_status(status: chess.Status) -> chess.Status:
    """Remove do status os flags que são artefato do preenchimento padrão da FEN."""
    for flag in IGNORED_STATUSES:
        status &= ~flag
    return status


def _normalize_fen(fen: str) -> str:
    fen = str(fen).strip()
    if " " not in fen:
        return f"{fen} w - - 0 1"
    return fen


_INITIAL_COUNTS: tuple[tuple[chess.PieceType, int], ...] = (
    (chess.KNIGHT, 2),
    (chess.ROOK, 2),
    (chess.QUEEN, 1),
)


def army_excess(placement: str) -> int:
    """Quantos homens esta colocação tem além do exército com que uma partida começa.

    Pelo lado que tem mais. Um lado começa com oito peões, dois cavalos, duas torres, uma
    dama e dois bispos -- um de casa clara e um de casa escura --, e conta cada homem fora
    disso:

    - peça além do conjunto inicial, pela cor da casa no caso do bispo: três bispos de casa
      escura são dois a mais, por mais que "três bispos" soe como um;
    - peão além do oitavo, e peão parado na primeira ou na oitava fila, que promoção
      nenhuma explica.

    **Não é a legalidade**, que `check_position` já diz. Uma posição com três damas é legal
    -- dois peões promoveram -- e o número aqui é 2. O que ele mede é a distância entre o
    exército que a leitura descreve e o de um diagrama de livro, e é por isso que ele serve
    à política de revisão (R-505): a estrela impressa sobre a casa, no *100 Finais*, sai do
    classificador como bispo preto, e um diagrama de oito estrelas vira oito bispos que
    nenhuma partida produziria.

    Zero quando a colocação não se lê -- aí não há exército a medir, e quem reporta isso é
    `check_position`, que devolve `is_fatal` para o FEN que não se interpreta (R-903).
    """
    board = chess.Board(None)
    try:
        board.set_board_fen(str(placement).split(" ")[0])
    except (ValueError, AttributeError, TypeError):
        return 0
    excess = []
    for color in (chess.WHITE, chess.BLACK):
        extra = sum(max(0, len(board.pieces(piece, color)) - initial) for piece, initial in _INITIAL_COUNTS)
        bishops = board.pieces(chess.BISHOP, color)
        extra += max(0, len(bishops & chess.BB_LIGHT_SQUARES) - 1)
        extra += max(0, len(bishops & chess.BB_DARK_SQUARES) - 1)
        pawns = board.pieces(chess.PAWN, color)
        extra += max(0, len(pawns) - 8)
        extra += len(pawns & (chess.BB_RANK_1 | chess.BB_RANK_8))
        excess.append(extra)
    return max(excess)


def square_name(index: int) -> str:
    """Nome algébrico da casa a partir do índice em ordem de leitura (0 = a8, 63 = h1).

    É a ordem da saída do modelo. Existe para que mensagens
    e a fila de revisão falem "e4" em vez de "casa 36".
    """
    if not 0 <= index < 64:
        raise ValueError(f"Índice de casa fora do intervalo 0..63: {index}")
    return f"{'abcdefgh'[index % 8]}{8 - index // 8}"


def pawn_direction_score(class_indices: Sequence[int]) -> float | None:
    """Quão "de pé" a posição parece, pela fila média dos peões (S-13).

    Peão anda para frente e nunca volta: os brancos ficam nas filas baixas e os pretos nas
    altas. A diferença entre as médias é ~+2 a +4 numa posição de verdade e mede o mesmo
    valor com sinal trocado se o tabuleiro estiver de cabeça para baixo.

    Devolve `None` quando falta peão de alguma cor -- aí o sinal não tem o que dizer, e
    fingir um número seria pior que admitir isso.

    Existe porque o `min_confidence` decide a orientação muito bem quando a leitura é boa e
    **para de decidir** quando não é: medido no `1937 Kemeri.pdf`, dois diagramas cuja
    leitura de pé era claramente correta tinham margem de confiança de 0,001 e 0,019 --
    ruído. Este prior, ao contrário, olha a estrutura da posição e continua informativo
    justamente aí (+3,8 contra -4,2 nos mesmos dois casos).
    """
    if len(class_indices) != 64:
        raise ValueError("Esperadas exatamente 64 casas.")

    white = [8 - index // 8 for index, value in enumerate(class_indices) if value == PIECE_TO_IDX["P"]]
    black = [8 - index // 8 for index, value in enumerate(class_indices) if value == PIECE_TO_IDX["p"]]
    if not white or not black:
        return None
    return sum(black) / len(black) - sum(white) / len(white)


def fen_from_class_indices(class_indices: Iterable[int]) -> str:
    classes = [IDX_TO_CLASS[int(idx)] for idx in class_indices]
    if len(classes) != 64:
        raise ValueError("Esperadas exatamente 64 casas.")

    rows: list[str] = []
    for row_start in range(0, 64, 8):
        row = classes[row_start : row_start + 8]
        chunks: list[str] = []
        empty_count = 0
        for item in row:
            if item == "empty":
                empty_count += 1
                continue
            if empty_count > 0:
                chunks.append(str(empty_count))
                empty_count = 0
            chunks.append(item)
        if empty_count > 0:
            chunks.append(str(empty_count))
        rows.append("".join(chunks))
    return "/".join(rows)
