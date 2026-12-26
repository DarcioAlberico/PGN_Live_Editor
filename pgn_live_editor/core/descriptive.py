"""Notacao descritiva resolvida **pela posicao**, em portugues, espanhol e ingles.

A notacao descritiva nao nomeia casas absolutas: `P4R` e "peao para a quarta
casa do rei" do ponto de vista de quem joga, `C3BR` e "cavalo para a terceira do
bispo do rei", e `PxP` nem diz qual peao nem onde. Por isso nada aqui tenta
traduzir o token para SAN. O token vira um conjunto de **restricoes** (qual
peca, de que coluna, para que fileira, capturando o que) e os lances legais da
posicao sao filtrados por elas. Sobrou um: e o lance. Sobraram varios: a
ambiguidade e real e vai para o painel, nunca e resolvida as cegas.

As tres familias de livro que o programa encontra:

| Idioma | Exemplo | Casa | Colunas |
|---|---|---|---|
| portugues | `P4R C3BR T1D PBDxP` | fileira e depois coluna | TD CD BD D R BR CR TR |
| espanhol | `P4R C3AR A5C PADxP` | fileira e depois coluna | TD CD AD D R AR CR TR |
| ingles | `P-K4 N-KB3 B-N5 QPxB` | coluna e depois fileira | QR QN QB Q K KB KN KR |

Uma coluna sem ala (`B`, `C`, `T` / `B`, `N`, `R`) vale pelas duas colunas
daquela peca; a posicao desempata.
"""

from __future__ import annotations

import itertools
import re
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache

import chess

from .issues import Candidate
from .patterns import alternation

KING_SIDE = frozenset(range(4, 8))
QUEEN_SIDE = frozenset(range(0, 4))

#: A confianca do token que so um lance legal satisfaz, no idioma tentado primeiro.
UNIQUE_READING = 0.97


def _files(*names: str) -> frozenset[int]:
    return frozenset(chess.FILE_NAMES.index(name) for name in names)


@dataclass(frozen=True)
class DescriptiveLanguage:
    """Vocabulario de uma familia de livros."""

    code: str
    label: str
    pieces: dict[str, int]
    files: dict[str, frozenset[int]]
    #: `4R` (portugues, espanhol) ou `K4` (ingles).
    rank_first: bool
    #: Letra que qualifica a peca pela ala: `CR`/`TD` ou `KN`/`QR`.
    wings: dict[str, frozenset[int]]

    @property
    def piece_pattern(self) -> str:
        return alternation(self.pieces)

    @property
    def file_pattern(self) -> str:
        return alternation(self.files)


PORTUGUESE = DescriptiveLanguage(
    code="pt",
    label="portuguesa",
    pieces={"P": chess.PAWN, "C": chess.KNIGHT, "B": chess.BISHOP, "T": chess.ROOK, "D": chess.QUEEN, "R": chess.KING},
    files={
        "TD": _files("a"),
        "CD": _files("b"),
        "BD": _files("c"),
        "D": _files("d"),
        "R": _files("e"),
        "BR": _files("f"),
        "CR": _files("g"),
        "TR": _files("h"),
        "T": _files("a", "h"),
        "C": _files("b", "g"),
        "B": _files("c", "f"),
    },
    rank_first=True,
    wings={"R": KING_SIDE, "D": QUEEN_SIDE},
)

SPANISH = DescriptiveLanguage(
    code="es",
    label="espanhola",
    pieces={"P": chess.PAWN, "C": chess.KNIGHT, "A": chess.BISHOP, "T": chess.ROOK, "D": chess.QUEEN, "R": chess.KING},
    files={
        "TD": _files("a"),
        "CD": _files("b"),
        "AD": _files("c"),
        "D": _files("d"),
        "R": _files("e"),
        "AR": _files("f"),
        "CR": _files("g"),
        "TR": _files("h"),
        "T": _files("a", "h"),
        "C": _files("b", "g"),
        "A": _files("c", "f"),
    },
    rank_first=True,
    wings={"R": KING_SIDE, "D": QUEEN_SIDE},
)

ENGLISH = DescriptiveLanguage(
    code="en",
    label="inglesa",
    # `Kt` e o cavalo dos livros ingleses anteriores a 1950.
    pieces={
        "P": chess.PAWN,
        "N": chess.KNIGHT,
        "KT": chess.KNIGHT,
        "B": chess.BISHOP,
        "R": chess.ROOK,
        "Q": chess.QUEEN,
        "K": chess.KING,
    },
    files={
        "QR": _files("a"),
        "QN": _files("b"),
        "QKT": _files("b"),
        "QB": _files("c"),
        "Q": _files("d"),
        "K": _files("e"),
        "KB": _files("f"),
        "KN": _files("g"),
        "KKT": _files("g"),
        "KR": _files("h"),
        "R": _files("a", "h"),
        "N": _files("b", "g"),
        "KT": _files("b", "g"),
        "B": _files("c", "f"),
    },
    rank_first=False,
    wings={"K": KING_SIDE, "Q": QUEEN_SIDE},
)

LANGUAGES: dict[str, DescriptiveLanguage] = {lang.code: lang for lang in (PORTUGUESE, SPANISH, ENGLISH)}

#: Ordem de tentativa quando o token nao casa no idioma configurado. Um livro
#: espanhol aberto com o programa em portugues ainda tem que funcionar.
FALLBACK_ORDER = ("pt", "es", "en")

#: Casa inicial de cada peca qualificada pela ala (`CR` = cavalo do rei = g1).
HOME_FILE = {
    (chess.KNIGHT, True): 6,
    (chess.KNIGHT, False): 1,
    (chess.BISHOP, True): 5,
    (chess.BISHOP, False): 2,
    (chess.ROOK, True): 7,
    (chess.ROOK, False): 0,
}

# Sufixos que nao mudam o lance: xeque, mate, en passant, avaliacao.
_CHECK_SUFFIX_RE = re.compile(r"(?:\+{1,2}|#|CH|DIS\.?CH|DBL\.?CH|MATE|MAT|JAQUE|XEQUE)$")
_EN_PASSANT_RE = re.compile(r"(?:E\.?P\.?|A\.?P\.?)$")
_ANNOTATION_RE = re.compile(r"(?:[!?]{1,2}|[∞±∓⩱⩲□])+$")
# Sufixos que o livro escreve em minusculas: xeque (`ch`, `dis.ch`) e en passant.
_MIXED_CASE_TAIL_RE = re.compile(r"(?:(?:dis|dbl)\.?\s*ch|ch|e\.?\s*p)\.?\+?$", re.IGNORECASE)

# Confusoes de OCR que so fazem sentido na posicao de fileira (`P-KS` = `P-K5`,
# `K-Kl` = `K-K1`). Cada troca gera uma hipotese; a posicao decide.
_RANK_OCR = {"S": "53", "L": "1", "I": "1", "|": "1", "Z": "2", "G": "6"}


@dataclass(frozen=True)
class DescriptiveQuery:
    """Restricoes extraidas de um token, antes de olhar o tabuleiro."""

    language: DescriptiveLanguage
    piece: int
    #: Pecas: ala da identidade (`CR`); peoes: coluna atual (`PBD`).
    mover_files: frozenset[int] | None = None
    mover_is_wing: bool = False
    origin_rank: int | None = None  # relativa a quem joga, 1..8
    origin_files: frozenset[int] | None = None
    dest_rank: int | None = None
    dest_files: frozenset[int] | None = None
    capture: bool = False
    victim: int | None = None
    victim_files: frozenset[int] | None = None
    victim_is_wing: bool = False
    victim_rank: int | None = None
    victim_square_files: frozenset[int] | None = None
    promotion: int | None = None

    @property
    def fully_located(self) -> bool:
        """A casa de destino foi dada inteira (fileira **e** coluna unica)?"""
        return self.dest_rank is not None and self.dest_files is not None and len(self.dest_files) == 1


@cache
def _grammar(code: str) -> re.Pattern[str]:
    lang = LANGUAGES[code]
    piece = lang.piece_pattern
    file_ = lang.file_pattern
    if lang.rank_first:
        # P4R, C3BR, TD1B, PBDxP, T1R-1CD, C/4D-5C, T3BxT, DxC3C, P8D=D
        pattern = (
            rf"(?P<piece>{piece})(?P<mq>{file_})?"
            rf"(?:/?(?P<orank>[1-8])(?P<ofile>{file_})?(?:-|(?=X)))?"
            rf"(?:-?(?P<drank>[1-8])(?P<dfile>{file_})?)?"
            rf"(?:X(?P<victim>{piece})(?P<vq>{file_})?(?:/?(?P<vrank>[1-8])(?P<vfile>{file_})?)?)?"
            rf"(?:[=/(]?(?P<promo>{piece})\)?)?"
        )
    else:
        # P-K4, N-KB3, QN-Q2, KBP-B4, N/Q2-B3, QPxB, RxNP, BxN/B6, P-K8=Q
        qualifier = r"(?:[KQ](?:KT|[RNB])?|KT|[RNB])"
        pattern = (
            rf"(?P<mq>{qualifier}(?=KT|[PNBRQK]))?(?P<piece>{piece})"
            rf"(?:/(?P<ofile>{file_})?(?P<orank>[1-8])?)?"
            rf"(?:-?(?P<dfile>{file_})(?P<drank>[1-8]))?"
            rf"(?:X(?P<vq>{qualifier}(?=KT|[PNBRQK]))?(?P<victim>{piece})(?:/(?P<vfile>{file_})?(?P<vrank>[1-8]))?)?"
            rf"(?:[=/(]?(?P<promo>{piece})\)?)?"
        )
    return re.compile(pattern)


def prepare_token(token: str) -> str:
    """Tira do token tudo o que nao escolhe o lance: avaliacao, xeque, pontuacao."""
    text = _ANNOTATION_RE.sub("", token.strip())
    text = text.upper().replace("×", "X").replace(":", "X")
    # `Q.-R7` e `P-Q.B3`: ponto de OCR ou de abreviatura no meio do token.
    text = re.sub(r"(?<=[A-Z])\.(?=[A-Z0-9\-])", "", text)
    text = text.rstrip(".")
    # `P--Q4`: o traco dobrado e do OCR, nao da notacao.
    text = re.sub(r"-{2,}", "-", text)
    text = _EN_PASSANT_RE.sub("", text)
    previous = None
    while previous != text:
        previous = text
        text = _CHECK_SUFFIX_RE.sub("", text)
        text = _ANNOTATION_RE.sub("", text)
    # `C(4D)5C` pode chegar sem o normalizador ter passado (colagem direta).
    text = re.sub(r"\(([^()]*)\)-?(?=[A-Z0-9])", r"/\1-", text)
    return text


def _relative_rank(rank: int, color: chess.Color) -> int:
    """Fileira descritiva (1..8, de quem joga) -> indice absoluto (0..7)."""
    return rank - 1 if color == chess.WHITE else 8 - rank


def parse_descriptive(token: str, language: DescriptiveLanguage) -> DescriptiveQuery | None:
    # A gramatica comeca por letra de peca: token vazio ou que comeca por outra
    # coisa nao casa.
    match = _grammar(language.code).fullmatch(prepare_token(token))
    if not match or not (match.group("drank") or match.group("dfile") or match.group("victim")):
        # `P`, `N`, `R` soltos nao sao lance.
        return None
    groups = match.groupdict()
    piece = language.pieces[groups["piece"]]
    victim = language.pieces.get(groups["victim"])
    promotion = language.pieces.get(groups["promo"])
    mover = _qualifier(language, piece, groups["mq"])
    if mover is None or promotion in (chess.PAWN, chess.KING):
        return None
    victim_files, victim_is_wing = _qualifier(language, victim, groups["vq"]) or _UNQUALIFIED

    return DescriptiveQuery(
        language=language,
        piece=piece,
        mover_files=mover[0],
        mover_is_wing=mover[1],
        origin_rank=_rank_number(groups["orank"]),
        origin_files=language.files.get(groups["ofile"]),
        dest_rank=_rank_number(groups["drank"]),
        dest_files=language.files.get(groups["dfile"]),
        capture=bool(groups["victim"]),
        victim=victim,
        victim_files=victim_files,
        victim_is_wing=victim_is_wing,
        victim_rank=_rank_number(groups["vrank"]),
        victim_square_files=language.files.get(groups["vfile"]),
        promotion=promotion,
    )


_UNQUALIFIED: tuple[frozenset[int] | None, bool] = (None, False)


def _qualifier(
    language: DescriptiveLanguage, piece: int | None, name: str | None
) -> tuple[frozenset[int] | None, bool] | None:
    """(colunas, e_ala) do que qualifica a peca: a coluna do peao (`PBD`) ou a ala da peca (`CR`, `QN`).

    None quando a ala nao existe: `TR` como qualificador de torre nao existe; `KB`
    em ingles e o bispo do rei, que e a mesma ala que `K`.
    """
    if not name:
        return _UNQUALIFIED
    if piece == chess.PAWN:
        return language.files.get(name), False
    wing = name[:1]
    return (language.wings[wing], True) if wing in language.wings else None


def _rank_number(digit: str | None) -> int | None:
    return int(digit) if digit else None


def origin_file_by_square(board: chess.Board) -> dict[int, int]:
    """Coluna de origem de cada peca, seguida ao longo da partida.

    `CR` e o cavalo que **nasceu** em g1, ainda que hoje esteja em d4. So da
    para saber isso com a historia da partida desde a posicao inicial.
    """
    root = board.root()
    origins = {square: chess.square_file(square) for square in root.piece_map()}
    replay = root.copy(stack=False)
    for move in board.move_stack:
        castling_rook: tuple[int, int, int] | None = None
        if replay.is_castling(move):
            rank = chess.square_rank(move.from_square)
            kingside = chess.square_file(move.to_square) > chess.square_file(move.from_square)
            rook_from = chess.square(7 if kingside else 0, rank)
            rook_to = chess.square(5 if kingside else 3, rank)
            rook_origin = origins.pop(rook_from, chess.square_file(rook_from))
            origins.pop(rook_to, None)
            castling_rook = (rook_from, rook_to, rook_origin)
        origin_file = origins.pop(move.from_square, chess.square_file(move.from_square))
        origins.pop(move.to_square, None)
        if replay.is_en_passant(move):
            captured_square = move.to_square - 8 if replay.turn == chess.WHITE else move.to_square + 8
            origins.pop(captured_square, None)
        origins[move.to_square] = origin_file
        if castling_rook is not None:
            _rook_from, rook_to, rook_origin = castling_rook
            origins[rook_to] = rook_origin
        replay.push(move)
    return origins


def _history_proves_identity(board: chess.Board) -> bool:
    """A partida comecou da posicao inicial? So entao a identidade e conhecida."""
    root = board.root()
    return bool(board.move_stack) and root.board_fen() == chess.STARTING_BOARD_FEN


def _victim_square(board: chess.Board, move: chess.Move) -> int:
    if board.is_en_passant(move):
        return move.to_square + (-8 if board.turn == chess.WHITE else 8)
    return move.to_square


def _matches(query: DescriptiveQuery, board: chess.Board, move: chess.Move, origins: dict[int, int] | None) -> bool:
    piece = board.piece_at(move.from_square)
    return (
        piece is not None
        and piece.piece_type == query.piece
        and _identity_matches(query.piece, query.mover_files, query.mover_is_wing, move.from_square, origins)
        and _square_matches(move.from_square, query.origin_rank, query.origin_files, board.turn)
        and _square_matches(move.to_square, query.dest_rank, query.dest_files, board.turn)
        and (query.promotion is None or move.promotion == query.promotion)
        and _capture_matches(query, board, move, origins)
    )


def _identity_matches(
    piece: int | None, files: frozenset[int] | None, is_wing: bool, square: int, origins: dict[int, int] | None
) -> bool:
    """A peca em `square` e a qualificada: pela coluna (`PBD`) ou, com a historia, pela ala de nascenca (`CR`)."""
    if files is None:
        return True
    if is_wing and origins is not None and piece is not None:
        home = HOME_FILE.get((piece, files == KING_SIDE))
        return home is None or origins.get(square) == home
    return chess.square_file(square) in files


def _square_matches(square: int, rank: int | None, files: frozenset[int] | None, color: chess.Color) -> bool:
    """A casa esta na fileira (vista de `color`) e numa das colunas pedidas; o que o token nao diz vale qualquer."""
    return (rank is None or chess.square_rank(square) == _relative_rank(rank, color)) and (
        files is None or chess.square_file(square) in files
    )


def _capture_matches(
    query: DescriptiveQuery, board: chess.Board, move: chess.Move, origins: dict[int, int] | None
) -> bool:
    if board.is_capture(move) != query.capture:
        return False
    if not query.capture:
        return True
    victim_square = _victim_square(board, move)
    victim = board.piece_at(victim_square)
    if query.victim is not None and (victim is None or victim.piece_type != query.victim):
        return False
    # O livro nomeia a casa da vitima ora do lado de quem captura, ora do lado
    # da vitima (`DxC3C` para o cavalo branco em b3). Vale qualquer um.
    return _identity_matches(query.victim, query.victim_files, query.victim_is_wing, victim_square, origins) and any(
        _square_matches(victim_square, query.victim_rank, query.victim_square_files, color) for color in chess.COLORS
    )


def _rank_ocr_variants(token: str) -> list[str]:
    """`P-KS` -> `P-K5`, `P-K3`; `K-Kl` -> `K-K1`. So troca onde cabe uma fileira."""
    text = token.upper()
    variants: list[str] = []
    # A primeira letra e sempre a peca, nunca uma fileira.
    for index, char in enumerate(text[1:], start=1):
        if char == "8" and _b_read_as_eight(text, index):
            variants.append(text[:index] + "B" + text[index + 1 :])
        elif _rank_fits(text, index):
            variants += [text[:index] + option + text[index + 1 :] for option in _RANK_OCR.get(char, "")]
    return variants


def _b_read_as_eight(text: str, index: int) -> bool:
    """O `B` de coluna lido como `8`: logo depois da fileira (`C1-38`) ou, no ingles, entre a ala e a fileira (`P-Q84`)."""
    before = text[index - 1]
    return before.isdigit() or (before in "KQ" and text[index + 1 : index + 2].isdigit())


def _rank_fits(text: str, index: int) -> bool:
    """Uma fileira fica depois de letra de coluna (`KS`, `BS`) no ingles, ou antes dela (`SR`) no portugues/espanhol."""
    before = text[index - 1]
    return before.isalpha() or before == "-" or text[index + 1 : index + 2].isalpha()


def _origin_mask(query: DescriptiveQuery, board: chess.Board) -> chess.Bitboard:
    """So as casas das pecas do tipo certo: `N-B3` nao precisa olhar lance de peao."""
    return board.pieces_mask(query.piece, board.turn)


def _destination_mask(query: DescriptiveQuery, board: chess.Board) -> chess.Bitboard:
    """Casas de destino possiveis, quando o token as diz (`4R`, `KB3`).

    Captura fica de fora: a casa dada pode ser a da vitima vista de qualquer
    lado, e o en passant cai noutra casa. Ali `_matches` decide.
    """
    if query.capture or query.dest_rank is None:
        return chess.BB_ALL
    rank = _relative_rank(query.dest_rank, board.turn)
    files = query.dest_files if query.dest_files is not None else range(8)
    mask = 0
    for file in files:
        mask |= chess.BB_SQUARES[chess.square(file, rank)]
    return mask


def _resolve_query(query: DescriptiveQuery, board: chess.Board, token: str) -> list[tuple[chess.Move, str]]:
    origins = _known_origins(query, board)
    note = f"notação descritiva {query.language.label} {token} convertida pela posição legal"
    moves = board.generate_legal_moves(_origin_mask(query, board), _destination_mask(query, board))
    notes = [(move, note) for move in moves if _matches(query, board, move, origins)]
    if query.promotion is None:
        notes = _prefer_queen(notes)
    if query.mover_is_wing and origins is None:
        notes = _prefer_nearest_to_wing(query, notes)
    return notes


def _known_origins(query: DescriptiveQuery, board: chess.Board) -> dict[int, int] | None:
    """A coluna de nascenca de cada peca, quando o token fala de ala e a partida veio da posicao inicial."""
    if (query.mover_is_wing or query.victim_is_wing) and _history_proves_identity(board):
        return origin_file_by_square(board)
    return None


def _prefer_queen(notes: list[tuple[chess.Move, str]]) -> list[tuple[chess.Move, str]]:
    """`P8D` sem dizer a peca: o livro quis a dama."""
    if len(notes) <= 1:
        return notes
    queens = [(move, note) for move, note in notes if move.promotion in (None, chess.QUEEN)]
    return queens if queens and len(queens) < len(notes) else notes


def _prefer_nearest_to_wing(
    query: DescriptiveQuery, notes: list[tuple[chess.Move, str]]
) -> list[tuple[chess.Move, str]]:
    """Sem historia (partida a partir de diagrama) a identidade nao e provavel.

    Fica a peca mais perto da casa de origem da ala (`TD1B` com torres em b1 e
    d1 e a de b1).
    """
    home = HOME_FILE.get((query.piece, query.mover_files == KING_SIDE))
    if home is None or len(notes) <= 1:
        return notes
    distances = [abs(chess.square_file(move.from_square) - home) for move, _note in notes]
    best = min(distances)
    return [
        (move, note + "; preferência pela peça mais próxima da ala indicada")
        for (move, note), distance in zip(notes, distances, strict=True)
        if distance == best
    ]


def descriptive_candidates(token: str, board: chess.Board, locale: str) -> list[Candidate]:
    """Lances legais que o token descritivo pode significar, do mais provavel ao menos.

    Tenta primeiro o idioma configurado e so depois os outros: um livro em
    espanhol aberto com o programa em portugues continua legivel, e o painel diz
    em que notacao o lance foi lido.
    """
    if not _written_like_descriptive(token):
        return []

    # O idioma configurado primeiro, os outros depois (um idioma desconhecido fica de fora).
    order = [code for code in dict.fromkeys((locale, *FALLBACK_ORDER)) if code in LANGUAGES]
    for attempt, code in enumerate(order):
        found = _candidates_for(token, board, LANGUAGES[code], 0.0 if attempt == 0 else 0.02)
        if found:
            return found

    # Ultima tentativa: fileira mal lida pelo OCR (`P-KS`, `K-Kl`), no idioma
    # configurado apenas. Vale menos e sempre passa pela revisao.
    primary = LANGUAGES.get(locale)
    return _misread_rank_candidates(token, board, primary) if primary is not None else []


def _written_like_descriptive(token: str) -> bool:
    """Livros descritivos escrevem a peca em maiuscula.

    Manter essa exigencia impede que `d4` (SAN) vire `D4` (dama em portugues).
    Minusculas toleradas: o `x` de captura (`PxP`) e o `l`/`i` que o OCR poe no
    lugar do `1` (`K-Kl`). A guarda olha o token **sem** os sufixos que sao
    minusculos por natureza (`ch`, `dis.ch`, `e.p.`) e com o `Kt` do ingles
    antigo -- antes ela recusava `Kt-KB3`, `Q-R5ch` e `PxPe.p.`, que o modulo
    entende (L-01).
    """
    stripped = _ANNOTATION_RE.sub("", token.strip())
    guarded = _MIXED_CASE_TAIL_RE.sub("", stripped).replace("Kt", "KT")
    if not guarded[:1].isupper() or re.search(r"[a-z]", re.sub(r"[xli]", "", guarded[1:])):
        return False
    # `Ali`, `Bil`: palavra, nao lance.
    return not (re.search(r"[li]", stripped[1:]) and not re.search(r"[A-Z]", stripped[1:]))


def _misread_rank_candidates(token: str, board: chess.Board, language: DescriptiveLanguage) -> list[Candidate]:
    stripped = _ANNOTATION_RE.sub("", token.strip())
    moves: dict[str, Candidate] = {}
    for variant in _rank_ocr_variants(stripped):
        for candidate in _candidates_for(variant, board, language, 0.0):
            if candidate.san not in moves:
                moves[candidate.san] = Candidate(
                    candidate.san,
                    0.0,
                    "descritiva+ocr",
                    f"leitura do OCR corrigida: {token} -> {variant}",
                )
    confidence = 0.85 if len(moves) == 1 else 0.60
    return [Candidate(c.san, confidence, c.source, c.rationale) for c in moves.values()]


_ANNOUNCES_MATE_RE = re.compile(r"(?:#|\+\+|MATE|MAT)$")
_ANNOUNCES_CHECK_RE = re.compile(r"(?:\+|CH|JAQUE|XEQUE)$")


def _prefer_announced_check(
    found: list[tuple[chess.Move, str]], board: chess.Board, token: str
) -> list[tuple[chess.Move, str]]:
    """`AxP+` com dois peoes capturaveis: o livro disse qual deles da xeque.

    So filtra quando o sinal existe **e** separa as leituras. Sinal de xeque
    esquecido pelo livro (ou pelo OCR) nao elimina nada.
    """
    text = _ANNOTATION_RE.sub("", token.strip().upper())
    if _ANNOUNCES_MATE_RE.search(text):
        wanted = board.is_checkmate
    elif _ANNOUNCES_CHECK_RE.search(text):
        wanted = board.is_check
    else:
        return found

    kept: list[tuple[chess.Move, str]] = []
    for move, note in found:
        board.push(move)
        try:
            if wanted():
                kept.append((move, note + "; único que dá o xeque anunciado"))
        finally:
            board.pop()
    return kept or found


def _candidates_for(token: str, board: chess.Board, language: DescriptiveLanguage, penalty: float) -> list[Candidate]:
    query = parse_descriptive(token, language)
    if query is None:
        return []
    found = _resolve_query(query, board, token)
    if len(found) > 1:
        found = _prefer_announced_check(found, board, token)

    candidates = [Candidate(board.san(move), UNIQUE_READING - penalty, "descritiva", note) for move, note in found]
    if len(candidates) <= 1:
        return candidates

    recaptures = _recaptures(query, board, candidates, found, penalty)
    if recaptures:
        return recaptures
    confidence = _shared_confidence(query, found, penalty)
    return [Candidate(c.san, confidence, c.source, c.rationale) for c in candidates]


def _recaptures(
    query: DescriptiveQuery,
    board: chess.Board,
    candidates: list[Candidate],
    found: list[tuple[chess.Move, str]],
    penalty: float,
) -> list[Candidate]:
    """`PxP` logo depois de `P4R`: capturar a peca que acabou de se mover e a leitura que o livro quis.

    As outras continuam visiveis quando nao ha captura assim.
    """
    if not (query.capture and board.move_stack and query.mover_files is None and query.victim_files is None):
        return []
    last_square = board.move_stack[-1].to_square
    recaptures = [c for c, (move, _note) in zip(candidates, found, strict=True) if move.to_square == last_square]
    confidence = (0.94 if len(recaptures) == 1 else 0.82) - penalty
    return [Candidate(c.san, confidence, c.source, c.rationale + "; captura da peça recém-movida") for c in recaptures]


def _shared_confidence(query: DescriptiveQuery, found: list[tuple[chess.Move, str]], penalty: float) -> float:
    """Quanto vale cada leitura quando sobram varias; a ala desempatada pela proximidade vale quase como unica."""
    if query.mover_is_wing and all("preferência" in note for _move, note in found):
        return 0.96 - penalty
    return (0.82 if query.fully_located else 0.72) - penalty


# ----------------------------------------------------------------------
# Escrever o lance de volta em descritiva
# ----------------------------------------------------------------------

# O que o livro escreveu depois do lance e nao escolhe o lance: xeque, mate, avaliacao.
_WRITTEN_TAIL_RE = re.compile(r"(?:\+{1,2}|#|[!?]{1,2})*$")


def write_descriptive(token: str, move: chess.Move, board: chess.Board, locale: str) -> str | None:
    """`move` escrito em descritiva no idioma de `token`, de um jeito que so ele satisfaz.

    `P4C` com os dois peoes podendo ir vira `P4CR`; `CXP` com duas capturas vira `CXPB`. O
    "Aceitar" grava isto no lugar do token, para o comentario em descritiva continuar em
    descritiva (antes ganhava o SAN, `g5`). O xeque e a avaliacao do livro ficam, e o `x` tem a
    caixa que o livro usou. `None` quando o token nao e descritiva deste lance, ou quando
    nenhuma escrita tira a duvida: quem chama grava o SAN.
    """
    san = board.san(move)
    language = _language_of(token, board, san, locale)
    if language is None:
        return None
    match = _WRITTEN_TAIL_RE.search(token.strip())
    tail = match.group() if match else ""
    capture = "X" if "X" in token else "x"
    for body in _writings(board, move, language, capture):
        found = descriptive_candidates(body, board, language.code)
        if len(found) == 1 and found[0].san == san and found[0].confidence >= UNIQUE_READING:
            return body + tail
    return None


def _language_of(token: str, board: chess.Board, san: str, locale: str) -> DescriptiveLanguage | None:
    """O idioma em que o token le `san`: o da linha primeiro, como na leitura."""
    order = [code for code in dict.fromkeys((locale, *FALLBACK_ORDER)) if code in LANGUAGES]
    for code in order:
        if any(candidate.san == san for candidate in _candidates_for(token, board, LANGUAGES[code], 0.0)):
            return LANGUAGES[code]
    primary = LANGUAGES.get(locale)
    if primary is not None and any(c.san == san for c in _misread_rank_candidates(token, board, primary)):
        return primary
    return None


def _writings(board: chess.Board, move: chess.Move, language: DescriptiveLanguage, capture: str) -> list[str]:
    """Toda escrita do lance que a gramatica le, da mais curta para a mais longa: a peca e o que a
    qualifica (`P`, `CD`, `T2B`, `QN`, `R/B2`), depois o destino ou a captura (`4R`, `XP`, `-KB3`)."""
    promotion = f"={_names(language.pieces, move.promotion)[0]}" if move.promotion else ""
    forms = (
        lead + tail + promotion
        for lead, tail in itertools.product(_leads(language, board, move), _tails(language, board, move, capture))
    )
    return sorted(dict.fromkeys(forms), key=len)


def _leads(language: DescriptiveLanguage, board: chess.Board, move: chess.Move) -> list[str]:
    """A peca com o que a separa das iguais: a ala ou a coluna antes (`KN`) e a casa de saida depois."""
    piece = board.piece_type_at(move.from_square)
    if piece is None:
        return []
    qualifiers = _qualifiers(language, piece, chess.square_file(move.from_square))
    origins = _origins(language, board, move.from_square)
    leads: list[str] = []
    for letter in _names(language.pieces, piece):
        if language.rank_first:
            leads += [letter + more for more in ["", *qualifiers, *origins]]
        else:
            leads += [qualifier + letter for qualifier in ["", *qualifiers]] + [letter + more for more in origins]
    return leads


def _tails(language: DescriptiveLanguage, board: chess.Board, move: chess.Move, capture: str) -> list[str]:
    """O destino (`4R`, `-KB3`), ou a vitima com o que a separa das outras (`XPB`, `XC6C`, `xKP`)."""
    to_file = chess.square_file(move.to_square)
    rank = _written_rank(move.to_square, board.turn)
    files = _names(language.files, to_file)
    victim = chess.PAWN if board.is_en_passant(move) else board.piece_type_at(move.to_square)
    if victim is None:
        return _arrivals(language, rank, files)
    qualifiers = ["", *_qualifiers(language, victim, to_file)]
    return [
        tail
        for letter in _names(language.pieces, victim)
        for tail in _captures(language, capture + letter, qualifiers, rank, files)
    ]


def _arrivals(language: DescriptiveLanguage, rank: int, files: list[str]) -> list[str]:
    if language.rank_first:
        # O traco so e preciso depois da casa de saida (`T2B-1B`).
        return [f"{dash}{rank}{name}" for dash in ("", "-") for name in files]
    return [f"-{name}{rank}" for name in files]


def _captures(
    language: DescriptiveLanguage, takes: str, qualifiers: list[str], rank: int, files: list[str]
) -> list[str]:
    """`takes` e o `x` com a letra da vitima: `XP` ganha a coluna (`XPB`) ou a casa (`XP5B`, `xP/B5`)."""
    if language.rank_first:
        return [takes + q for q in qualifiers] + [f"{takes}{rank}{name}" for name in files]
    x, victim = takes[0], takes[1:]
    return [f"{x}{q}{victim}" for q in qualifiers] + [f"{takes}/{name}{rank}" for name in files]


def _written_rank(square: chess.Square, color: chess.Color) -> int:
    """A fileira da casa contada do lado de quem joga, 1..8 (o inverso de `_relative_rank`)."""
    return chess.square_rank(chess.square_mirror(square) if color == chess.BLACK else square) + 1


def _names(table: Mapping[str, object], value: object) -> list[str]:
    """Os nomes que o idioma da a uma peca ou coluna, do mais curto (`N` antes de `KT`)."""
    return sorted((name for name, meaning in table.items() if _means(meaning, value)), key=len)


def _means(meaning: object, value: object) -> bool:
    return value in meaning if isinstance(meaning, frozenset) else meaning == value


def _qualifiers(language: DescriptiveLanguage, piece: int, file: int) -> list[str]:
    """O que separa a peca das iguais: a coluna do peao (`PBD`), a ala das outras (`CR`, `QN`)."""
    if piece == chess.PAWN:
        return _names(language.files, file)
    return [wing for wing, files in language.wings.items() if file in files]


def _origins(language: DescriptiveLanguage, board: chess.Board, square: chess.Square) -> list[str]:
    """A casa de saida (`T2B-1B`, `R/B2-B1`), o ultimo recurso entre pecas iguais."""
    rank = _written_rank(square, board.turn)
    names = _names(language.files, chess.square_file(square))
    return [f"{rank}{name}" if language.rank_first else f"/{name}{rank}" for name in names]
