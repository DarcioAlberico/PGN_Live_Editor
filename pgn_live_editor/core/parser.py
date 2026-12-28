"""Parser tolerante: tokens -> arvore anotada da partida.

Mudanca central da Fase 2: nenhum token com cara de lance pode mais desaparecer
em silencio, e nenhuma correcao automatica acontece sem virar um `Issue`
visivel com o grau de confianca que a motivou.
"""

from __future__ import annotations

import itertools
import re
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import ClassVar

import chess

from .candidates import (
    CONFIDENCE_AUTO_APPLY,
    CONFIDENCE_PROVISIONAL,
    MISREAD_RANK_WORD_RE,
    CandidateResolver,
    as_dictionary,
    standard_promotion,
)
from .descriptive import write_descriptive
from .font_diagram import deduced_castling, placement_differences, start_fen_from_placement
from .issues import (
    ACTION_ACCEPT,
    ACTION_IGNORE,
    ACTION_LEARN,
    ACTION_TO_COMMENT,
    AMBIGUOUS_MOVE,
    AUTO_CORRECTED,
    CITATION_COLLECTED,
    CITED_MOVE,
    DANGLING_NAG,
    DIAGRAM_CASTLING_DEDUCED,
    DIAGRAM_COLORS_SWAPPED,
    DIAGRAM_CONFIRMED,
    DIAGRAM_INVALID,
    DIAGRAM_MISMATCH,
    DIAGRAM_SIDE_DEDUCED,
    DIAGRAM_START,
    EMPTY_VARIATION,
    GAME_RESUMED,
    INVALID_CHARACTER,
    MOVE_NUMBER_MISMATCH,
    ORPHAN_VARIATION,
    PROSE_WITHOUT_MOVES,
    REPLACED_LOST_MOVE,
    UNBALANCED_PAREN,
    UNCLOSED_BRACE,
    UNCLOSED_VARIATION,
    UNRECOGNIZED_MOVE,
    Candidate,
    Issue,
    Severity,
)
from .move_validator import MoveValidator
from .positions import board_from_snapshot, position_snapshot
from .substitutions import Dictionary
from .text_hygiene import REPLACEMENT_CHARACTER
from .tokenizer import Token, comment_is_unclosed

MOVE_TOKEN_TYPES = {"SAN_MOVE", "MOVE_CANDIDATE"}
# O que diz algo sobre de onde uma variante parte: numeros e lances.
INFORMATIVE_TYPES = MOVE_TOKEN_TYPES | {"MOVE_NUMBER"}

# Palavras que anunciam um lance **citado**, nao jogado: "con la amenaza T1T",
# "threatening N-B6", "com a ideia de Cf3". Sem numero de lance na frente, o
# lance depois delas e parte da frase.
CITATION_WORDS = frozenset(
    {
        "amenaza", "amenazas", "amenazando", "amenazar",
        "ameaça", "ameaças", "ameaçando", "ameaçar", "ameaca", "ameacando",
        "threat", "threats", "threatening", "threatens", "threaten",
        "idea", "ideia", "idéia", "intending", "menace", "menaçant", "drohung",
    }
)  # fmt: skip

# Vizinhos que fazem de `,` e `;` pontuacao entre lances, e nao prosa.
SEPARATOR_NEIGHBOURS = {"SAN_MOVE", "MOVE_CANDIDATE", "MOVE_NUMBER", "NAG", "NULL_MOVE", "VARIANT_CLOSE"}

# Quantos lances seguintes o desempate olha. Dois bastam para `PxP PxP` e para
# `N-B3 ... N-Q2`; mais que isso encarece a analise sem ganho visivel.
LOOKAHEAD_PLIES = 2
# Abaixo de `CONFIDENCE_AUTO_APPLY` de proposito? Nao: a continuacao e evidencia
# forte, mas continua sendo inferencia -- o alerta mostra de onde veio, e e aviso.
CONTINUATION_CONFIDENCE = 0.93
#: Como o parser marca a leitura que ele **inferiu** da partida, em vez de le-la do que
#: esta escrito: o conserto pela continuacao (`_apply_contextual_reading`) e o desempate
#: entre leituras igualmente provaveis (`_break_tie_by_continuation`).
INFERRED_READING_MARKS = ("contexto", "continuação")
_TWO_PLIES_NEED_IT = "único lance da mesma peça que permite os dois lances seguintes"


def is_inferred(candidate: Candidate) -> bool:
    """A leitura saiu dos lances seguintes, e nao do que esta escrito.

    O alerta dela e aviso, como o da correcao abaixo do limiar: antes era nota, nao contava
    nas suspeitas e o lance ficava amarelo so no editor (Fase 99).
    """
    return any(mark in candidate.source for mark in INFERRED_READING_MARKS)


def _one_slip_apart(printed: str, san: str) -> bool:
    """Os dois lances sao da mesma peca e diferem numa letra ou num numero so (`c5` e `c4`)?

    Quando o lance que falta e outro (`h4` onde esta impresso `Kd5`, `Bxe5` onde esta `Nxe5`), o texto
    esta certo e quem esta errado e o tabuleiro: um lance de antes sumiu.
    """
    written, read = (re.sub(r"[+#x]", "", move) for move in (printed, san))
    if written[0] != read[0] and (written[0].isupper() or read[0].isupper()):
        return False
    return len(written) == len(read) and sum(a != b for a, b in zip(written, read, strict=True)) == 1


def _rest_needs_it(played: int) -> str:
    return f"único lance com que os {played} lances seguintes jogam"


# Janela maior para achar o lance que o OCR engoliu (ver `_missing_move_candidates`).
MISSING_MOVE_LOOKAHEAD = 14
#: Quantos lances do resto da linha a troca de um lance tem de fazer jogar para valer
#: (`_san_the_rest_needs`). Medido na partida 35 do dono: a troca certa joga 75, a segunda, 21.
REST_OF_LINE_PLIES = 8


class ASTNode:
    """Base class for parsed objects in the text."""

    def __init__(self, token: Token):
        self.start_index = token.start_index
        self.end_index = token.end_index
        self.raw_text = token.value
        self.is_valid = True


class _TextRun(list):
    """Partes de um comentario de prosa ainda sendo juntadas (ver `_append_comment`)."""

    def text(self) -> str:
        return " ".join(self).strip()


class Variation(list):
    """Uma variante: os lances (a propria lista), de onde ela parte e onde esta no texto.

    Antes eram tres listas paralelas no `MoveNode` (`variations`,
    `variation_anchor_after`, `variation_spans`), casadas pelo indice -- e
    quatro lugares do programa supunham padroes diferentes para o
    `anchor_after` ausente (R-213 do docs/ROADMAP_V3.md). Herdar de `list`
    mantem os usos que so percorrem os lances.

    `anchor_after`: a variante parte da posicao **depois** do lance dono (e
    alternativa ao lance seguinte), e nao da posicao antes dele.
    `span`: do `(` ao `)` inclusive, no texto bruto.
    """

    def __init__(self, moves=(), *, anchor_after: bool = False, span: tuple[int, int] = (0, 0)):
        super().__init__(moves)
        self.anchor_after = anchor_after
        self.span = span

    @property
    def moves(self) -> list[MoveNode]:
        return self


class MoveNode(ASTNode):
    def __init__(self, san: Token, number: Token | None = None):
        super().__init__(san)
        self.number = number.value if number else None
        self.san = san.value

        # O span do SAN e guardado a parte porque `start_index` passa a apontar
        # para o numero de lance. A regiao [start_index, san_start_index) e
        # exatamente o que a renumeracao reescreve.
        self.san_start_index = san.start_index
        self.san_end_index = san.end_index
        # Span so do numero impresso (`12.`), quando ha um: renumerar reescreve
        # isto e nada mais -- entre o numero e o lance pode haver prosa (N-05).
        self.number_start: int | None = number.start_index if number else None
        self.number_end: int | None = number.end_index if number else None
        # Fim do ultimo NAG do lance (`e5!`, `e5 $1`); sem NAG, o fim da SAN.
        self.nag_end = san.end_index

        if number:
            self.start_index = number.start_index

        self.comments_before: list[str] = []
        self.comments_after: list[str] = []
        # Cada variante carrega de onde parte e o span dos parenteses: e o que
        # permite promover, rebaixar e copiar uma linha sem reescrever o texto.
        self.variations: list[Variation] = []
        self.nags: list[str] = []
        self.corrected_san: str | None = None
        # A posicao antes do lance. Guardada como instantaneo e virada FEN so
        # quando alguem pede: a analise quase nunca le, e um `fen()` por lance
        # era o maior custo de abrir um livro (R-401).
        self._parent_fen: str | None = None
        self._parent_snapshot: tuple | None = None

        # Fase 2: rastreio de confianca.
        self.confidence: float = 1.0
        self.needs_review: bool = False
        self.candidates: list[Candidate] = []
        self.is_null_move: bool = False

    @property
    def display_san(self) -> str:
        return self.corrected_san or self.san

    @property
    def parent_fen(self) -> str | None:
        if self._parent_fen is None and self._parent_snapshot is not None:
            self._parent_fen = board_from_snapshot(self._parent_snapshot).fen()
        return self._parent_fen

    @parent_fen.setter
    def parent_fen(self, value: str | None) -> None:
        self._parent_fen = value
        self._parent_snapshot = None

    def remember_parent(self, board: chess.Board) -> None:
        self._parent_snapshot = position_snapshot(board)
        self._parent_fen = None

    def parent_board(self) -> chess.Board | None:
        """Um tabuleiro novo na posicao antes do lance (sem historico), ou `None`."""
        if self._parent_snapshot is not None:
            return board_from_snapshot(self._parent_snapshot)
        return chess.Board(self._parent_fen) if self._parent_fen else None

    def parent_move_identity(self) -> tuple[int, bool] | None:
        """(numero do lance, vez das pretas?) antes do lance, sem montar tabuleiro."""
        if self._parent_snapshot is not None:
            return (self._parent_snapshot[14], self._parent_snapshot[10] == chess.BLACK)
        if not self._parent_fen:
            return None
        fields = self._parent_fen.split()
        return (int(fields[5]), fields[1] == "b")

    def __repr__(self):
        return f"{self.number or ''} {self.display_san}".strip()


class GameAST:
    def __init__(self):
        self.moves: list[MoveNode] = []
        self.result: str | None = None
        self.headers: list[tuple[str, str]] = []
        self.issues: list[Issue] = []
        #: Posicao inicial lida de um diagrama antes do primeiro lance, quando
        #: o cabecalho nao trazia `FEN`. `None`: a partida parte de onde o
        #: chamador mandou.
        self.start_fen: str | None = None
        #: A prosa de antes do primeiro lance quando nao ha primeiro lance: a
        #: legenda da posicao de um diagrama. Com lances ela e
        #: `moves[0].comments_before`; sem nenhum, nao havia onde guarda-la e
        #: ela se perdia (ver `_keep_unclaimed_comments`). Vai ao movetext
        #: antes do resultado.
        self.comments: list[str] = []


def iter_moves(moves: list[MoveNode]) -> Iterable[MoveNode]:
    for move in moves:
        yield move
        for variation in move.variations:
            yield from iter_moves(variation)


def _lines_within(line: Variation) -> Iterator[Variation]:
    """A linha e as variantes dentro dela, em qualquer profundidade; as vazias ficam de fora."""
    if line:
        yield line
    for move in line:
        for variation in move.variations:
            yield from _lines_within(variation)


def _append_comment(comments: list[str], value: str, token_type: str, floor: int = 0) -> None:
    """Acrescenta um comentario; prosa solta se junta ao anterior **depois de `floor`**.

    `floor` e a fronteira do que veio depois do ultimo lance ou da ultima
    variante: a prosa nunca se cola num comentario de antes dela. Antes
    havia uma segunda lista (`comments_since_last_move`) que divergia desta
    quando a prosa se colava, e o `del [-n:]` da transferencia para a
    variante apagava o comentario errado (N-03).

    A juncao acumula partes (`_TextRun`) e so vira texto em
    `_finish_comments`: juntar string a string era quadratico numa prosa
    longa (N-16).
    """
    if not value:
        return

    if token_type == "TEXT" and len(comments) > floor:
        last = comments[-1]
        if isinstance(last, _TextRun):
            last.append(value)
        else:
            comments[-1] = _TextRun([last, value])  # type: ignore[call-overload]
        return

    comments.append(value)


def _citation_part(token: Token) -> str:
    """O pedaco de uma citacao que vai para o comentario: chaves dentro dele o quebrariam."""
    part = token.value.strip("{}").strip() if token.type == "COMMENT" else token.value
    return part.replace("{", "(").replace("}", ")")


def _is_notation_move(token: Token) -> bool:
    """Lance escrito como lance: SAN, ou candidato cercado de notacao."""
    return token.type == "SAN_MOVE" or (token.type == "MOVE_CANDIDATE" and token.in_notation_context)


def _ply_index(identity: tuple[int, bool]) -> int:
    """O meio-lance (0 = brancas no lance 1) de (numero do lance, vez das pretas?)."""
    number, is_black = identity
    return 2 * (number - 1) + int(is_black)


def _same_line(tokens: list[Token], start: int) -> Iterator[Token]:
    """Os tokens da linha que comeca em `start`, sem as variantes aninhadas; para no `)` que a fecha."""
    depth = 0
    for token in itertools.islice(tokens, start, None):
        if token.type == "VARIANT_OPEN":
            depth += 1
        elif token.type == "VARIANT_CLOSE":
            if depth == 0:
                return
            depth -= 1
        elif depth == 0:
            yield token


def _span_token(value: str, first: Token, last: Token) -> Token:
    """Um `TEXT` que cobre de `first` a `last`: o trecho que o alerta realca no texto."""
    return Token(
        type="TEXT",
        value=value,
        start_index=first.start_index,
        end_index=last.end_index,
        normalized_start_index=first.normalized_start_index,
        normalized_end_index=last.normalized_end_index,
    )


def _next_reprinted_move(tokens: list[Token], index: int, *, through_prose: bool = False) -> int | None:
    """O indice do proximo lance, passando por numeros e NAGs; `None` se vier outra coisa.

    O que termina a busca e o que nao faz parte de uma sequencia de lances
    reimpressa: `(`, `)`, resultado, diagrama -- e a prosa, salvo em
    `through_prose`, que procura a continuacao depois da repeticao.
    """
    skipped = {"MOVE_NUMBER", "NAG"} | ({"TEXT", "COMMENT"} if through_prose else set())
    while index < len(tokens):
        if tokens[index].type in MOVE_TOKEN_TYPES:
            return index
        if tokens[index].type not in skipped:
            return None
        index += 1
    return None


INITIAL_LINE_MIN_PLIES = 4
"""Meios-lances que a variante tem de jogar da posicao inicial para ser lida como linha desde o
lance 1 (`TolerantParser._initial_position_citation_end`)."""


def _variation_pair_end(tokens: list[Token], open_index: int) -> int | None:
    """O indice depois do `)` que fecha o `(` de `open_index`; `None` se ele nao fecha."""
    depth = 0
    for index in range(open_index, len(tokens)):
        if tokens[index].type == "VARIANT_OPEN":
            depth += 1
        elif tokens[index].type == "VARIANT_CLOSE":
            depth -= 1
            if depth == 0:
                return index + 1
    return None


#: Quanto vale cada lance da previa que joga, na escolha da ancora de uma variante. O numero
#: impresso vale de +30 a -70: dois lances a mais pagam um numero que
#: erra por um, e tres pagam qualquer numero errado. Medido contra o PGN original de um curso
#: em nove volumes, com a numeracao estragada de proposito (Fase 101): com 10, 327 de 1 767
#: variantes saiam do lance errado; com 30, 223; com 45, 183. Muito acima disso o numero deixa
#: de decidir e a poda de `_choose_variation_anchor` deixa de podar.
LEGAL_MOVE_SCORE = 45

#: Entre dois numeros impressos errados, o mais perto vale ate 20 pontos a mais (`_number_score`):
#: diferenca que nao basta para tirar uma variante da linha de fora.
WRONG_NUMBER_SPREAD = 20


@dataclass
class Frame:
    """A linha de fora, guardada enquanto uma variante dela esta aberta.

    Era uma tupla desempacotada a mao na abertura e no fechamento (R-603).
    O tabuleiro leva o historico junto (R-207): sair da variante devolve a
    linha principal com o `move_stack` intacto.
    """

    moves: list[MoveNode]
    board: chess.Board
    pending: list[str]
    number: Token | None
    owner: MoveNode
    variation: Variation
    closed: list[Variation]


@dataclass
class _ParseState:
    """Onde a leitura esta: a linha ativa e o que ainda espera um lance.

    `pending`: comentarios antes do primeiro lance da linha. `floor`: onde
    comecam, em `moves[-1].comments_after`, os comentarios vindos depois do
    ultimo lance ou da ultima variante fechada. `number`: o numero de lance
    lido e ainda sem lance.
    """

    tokens: list[Token]
    moves: list[MoveNode]
    index: int = 0
    pending: list[str] = field(default_factory=list)
    floor: int = 0
    #: O mesmo que `floor`, para `pending` (antes do primeiro lance da linha).
    pending_floor: int = 0
    number: Token | None = None
    stack: list[Frame] = field(default_factory=list)
    #: Quantos `(` a leitura ignorou por nao haver lance a que ancorar a
    #: variante. O `)` de cada um ainda vem, e nao e `)` sem par.
    ignored_opens: int = 0
    #: As variantes fechadas depois do ultimo lance da linha: a seguinte pode sair de dentro
    #: de uma delas (`TolerantParser._anchor_in_closed_variations`).
    closed: list[Variation] = field(default_factory=list)

    def add_comment(self, value: str, token_type: str) -> None:
        if self.moves:
            _append_comment(self.moves[-1].comments_after, value, token_type, self.floor)
        else:
            _append_comment(self.pending, value, token_type, self.pending_floor)

    def add_mark(self, value: str) -> tuple[list[str], int]:
        """Comentario que fica sozinho: a prosa seguinte nao se cola nele.

        Devolve a lista e a posicao onde entrou, para poder muda-lo de lugar.
        """
        target = self.moves[-1].comments_after if self.moves else self.pending
        target.append(value)
        if self.moves:
            self.floor = len(target)
        else:
            self.pending_floor = len(target)
        return target, len(target) - 1

    def add_move(self, node: MoveNode) -> None:
        if self.pending:
            # A lista passa inteira ao lance, sem copia: o `[#]` de um diagrama
            # que ainda espera conferir guarda a lista em que entrou
            # (`add_mark`). Numa copia, `_move_diagram_mark` apagava a marca de
            # uma lista que ninguem mais le, e a partida saia com duas.
            node.comments_before = self.pending
            self.pending = []
        self.pending_floor = 0
        self.moves.append(node)
        self.number = None
        self.floor = 0
        self.closed = []

    def enter(self, frame: Frame, pending: list[str]) -> None:
        self.stack.append(frame)
        self.moves = frame.variation
        self.pending = pending
        self.pending_floor = 0
        self.floor = 0
        self.number = None

    def leave(self) -> Frame:
        frame = self.stack.pop()
        self.moves = frame.moves
        self.pending = frame.pending
        self.pending_floor = 0
        self.number = frame.number
        self.closed = [*frame.closed, frame.variation]
        # Depois do `)`, prosa nova nao se cola no que veio antes dele. A linha
        # de fora sempre tem lance: sem lance, a variante nem abre.
        self.floor = len(self.moves[-1].comments_after)
        return frame


#: O texto do comentario `{[#]}` (fen_tools.DIAGRAM_MARK sem as chaves).
DIAGRAM_MARK_TEXT = "[#]"

#: Comentario que substitui o `[#]` do diagrama que nao forma posicao jogavel.
#: `[#]` diz "mostre o tabuleiro aqui", e aqui o tabuleiro nao e o do bloco:
#: a posicao vai escrita por extenso, que e tudo o que o bloco carrega.
UNPLAYABLE_DIAGRAM_PREFIX = "Diagrama não jogável: "

#: Quantos meio-lances adiante um diagrama ainda pode estar no texto. O livro
#: costuma imprimi-lo ao lado do lance que leva a ele, e a extracao da pagina o
#: poe antes do paragrafo desses lances (partida 28: o diagrama de 27...Kh7 vem
#: depois de 24...Ne6).
DIAGRAM_LOOKAHEAD_PLIES = 10

#: Cada letra de roque da FEN por extenso: o aviso diz `KQkq` e tambem o que
#: isso quer dizer, que e o que o leitor precisa conferir no livro.
CASTLING_LABELS = {
    "K": "brancas do lado do rei",
    "Q": "brancas do lado da dama",
    "k": "pretas do lado do rei",
    "q": "pretas do lado da dama",
}

#: Quantas casas um alerta de diagrama lista antes de resumir o resto: um bloco
#: todo torto tem 64 casas para contar, e nenhum painel cabe essa lista.
DIAGRAM_SQUARES_SHOWN = 6


def _squares_summary(squares: Sequence[str]) -> str:
    """As primeiras casas e quantas ficaram de fora."""
    extra = len(squares) - DIAGRAM_SQUARES_SHOWN
    shown = "; ".join(squares[:DIAGRAM_SQUARES_SHOWN])
    return f"{shown}; e mais {extra}" if extra > 0 else shown


@dataclass
class _PendingDiagram:
    """Diagrama que nao conferiu onde esta; espera o proximo lance da mesma linha.

    Cada diagrama espera o seu: dois seguidos no texto procuram cada um, nos
    lances a frente, onde confere (Fase 42). Antes o segundo obrigava o
    primeiro a decidir na hora, sem olhar lance nenhum, e o primeiro saia como
    `DIAGRAM_MISMATCH` mesmo conferindo dois meio-lances depois.
    """

    token: Token
    line: list[MoveNode]
    length: int
    moment: str
    differences: list[str]
    #: Onde o `[#]` entrou: muda de lugar se o diagrama conferir adiante.
    mark: tuple[list[str], int]


def _unclosed_brace_message(value: str) -> str:
    """Ate onde foi o comentario cuja `{` nao achou a `}` dela.

    Sao dois fins diferentes (ver `comment_is_unclosed`): sem `}` nenhuma, o
    comentario para no fim da linha; com a `}` de outro comentario, ele vai ate
    la -- e o aviso dizia "fim da linha" tambem nesse caso, que nao era verdade.
    O valor do token chega sem espaco nas pontas, entao a `}` final, se existe,
    e o ultimo caractere.
    """
    if value.endswith("}"):
        return (
            "Comentário sem '}' de fechamento: terminou na '}' de outro comentário, "
            "e engoliu o que havia entre as duas."
        )
    return "Comentário sem '}' de fechamento: vale até o fim da linha."


#: Casa algebrica (`f3`, `xd5`): o que separa `Cf3` (algebrica) de `C3BR`
#: (descritiva), que so escreve casas com maiusculas.
_ALGEBRAIC_SQUARE_RE = re.compile(r"[a-h][1-8]")


class TolerantParser:
    """Consome tokens, valida contra o tabuleiro e monta a arvore da partida."""

    def __init__(
        self,
        locale: str = "pt",
        dictionary: Dictionary | Mapping[str, str] | None = None,
        main_line_locale: str | None = None,
    ):
        self.validator = MoveValidator()
        self.resolver = CandidateResolver(locale=locale, dictionary=dictionary)
        # Idioma do texto (variantes e citacoes) e, se o usuario escolheu outro,
        # o da linha principal: a partida colada de um PGN ingles com os
        # comentarios do livro em descritiva portuguesa (ver `_use_line_locale`).
        self._text_locale = locale
        self._main_line_locale = main_line_locale or None
        # A prova de notacao (`_detect_notation_language`) de cada linha:
        # (linha principal, variantes).
        self._line_confirmed = (False, False)
        self.ast = GameAST()
        self.issues: list[Issue] = []
        self._desynchronized = False
        # A linha em leitura e as que a contem: um lance recusado em qualquer delas tira a
        # prova do tabuleiro (ver `_rest_of_the_line`).
        self._open_lines: list[list[MoveNode]] = []
        self._ignored_tokens: set[str] = set()
        # Posicao depois de cada lance, por analise (ver `_fen_after_move`).
        self._fen_after_cache: dict[tuple, str | None] = {}
        # Diferenca entre o numero impresso no livro e o do tabuleiro (ver
        # `_check_move_number`), e se o desencontro atual ja foi avisado.
        self._number_offset: int | None = None
        self._number_warned = False

    # ------------------------------------------------------------------
    # Configuracao
    # ------------------------------------------------------------------

    def set_locale(self, locale: str) -> None:
        self._text_locale = locale
        self.resolver.set_locale(locale)

    def set_main_line_locale(self, locale: str | None) -> None:
        """Idioma so da linha principal; `None` (ou vazio) e o mesmo do texto."""
        self._main_line_locale = locale or None

    def set_dictionary(self, dictionary: Dictionary | Mapping[str, str] | None) -> None:
        self.resolver.dictionary = as_dictionary(dictionary)

    def set_ignored_tokens(self, tokens: Iterable[str]) -> None:
        self._ignored_tokens = set(tokens)

    # ------------------------------------------------------------------
    # Alertas
    # ------------------------------------------------------------------

    def _add_issue(
        self,
        severity: Severity,
        code: str,
        message: str,
        token: Token,
        candidates: list[Candidate] | None = None,
        actions: list[str] | None = None,
    ) -> None:
        self.issues.append(
            Issue(
                severity=severity,
                code=code,
                message=message,
                raw_start=token.start_index,
                raw_end=token.end_index,
                raw_text=token.value,
                candidates=list(candidates or []),
                actions=list(actions or []),
                is_cascade=self._desynchronized,
                locale=self.resolver.locale,
            )
        )

    # ------------------------------------------------------------------
    # Heuristicas de variante
    # ------------------------------------------------------------------

    def _fen_after_move(self, move: MoveNode) -> str | None:
        # Cada variante perguntava isto para **todos** os lances da linha
        # (tabuleiro novo + push + fen): ~7 ms por variante num jogo de 40
        # lances (N-16, R-403). A resposta so muda se o lance mudar -- a chave
        # leva o que ela le, e o cache vive uma analise.
        key = (id(move), move._parent_snapshot or move._parent_fen, move.display_san, move.is_valid, move.is_null_move)
        if key not in self._fen_after_cache:
            self._fen_after_cache[key] = self._compute_fen_after_move(move)
        return self._fen_after_cache[key]

    def _compute_fen_after_move(self, move: MoveNode) -> str | None:
        board = move.parent_board() if move.is_valid else None
        if board is None:
            return None

        if move.is_null_move:
            board.push(chess.Move.null())
            return board.fen()

        try:
            board.push_san(move.display_san)
        except ValueError:
            return None
        return board.fen()

    def _collect_variant_preview_tokens(
        self, tokens: list[Token], start_index: int, max_san_tokens: int = 8
    ) -> list[Token]:
        preview_tokens: list[Token] = []
        san_count = 0

        for token in _same_line(tokens, start_index):
            preview_tokens.append(token)
            if token.type in MOVE_TOKEN_TYPES:
                san_count += 1
                if san_count >= max_san_tokens:
                    break

        return preview_tokens

    def _variation_has_leading_annotation(self, preview_tokens: list[Token]) -> bool:
        for token in preview_tokens:
            if token.type in {"COMMENT", "TEXT"}:
                return True
            if token.type in {"MOVE_NUMBER", "SAN_MOVE", "RESULT"}:
                return False
        return False

    def _preview_move_san(self, token: Token, board: chess.Board) -> str | None:
        """O lance que este token representa nesta posicao, se houver um so claro.

        Num livro em portugues **nenhum** lance chega aqui como `SAN_MOVE`:
        `Cf3` e `Dxc2` sao candidatos. Sem resolve-los, o tabuleiro nao avancava
        durante a pontuacao e a ancora da variante era escolhida as cegas -- o
        numero de lance seguinte era comparado com uma posicao parada.
        """
        if token.type == "SAN_MOVE":
            return token.value

        candidates = self.resolver.resolve(token.value, board, fuzzy=False)
        if candidates and candidates[0].confidence >= CONFIDENCE_AUTO_APPLY:
            return candidates[0].san
        return None

    def _score_variant_candidate(
        self, fen: str | None, preview_tokens: list[Token], number_offset: int = 0
    ) -> tuple[int, int]:
        """(pontos, lances que jogam) da previa a partir de `fen`.

        So conta o primeiro numero impresso: os seguintes repetem o acerto ou o erro dele, e
        cobrar cada um tirava pontos de quem joga mais lances do livro. O primeiro pode vir
        depois de um lance, quando a variante abre com prosa que cita uma casa ("o bastião em
        e5 ... 11... d5").

        `number_offset`: quanto o numero impresso passa do numero do tabuleiro
        (`_printed_number_offset`). Zero para uma posicao que nao e da partida.
        """
        if not fen:
            return (-10_000, 0)

        board = chess.Board(fen)
        score = 0
        legal_san_count = 0
        first_number = self._first_number(preview_tokens)

        for token in preview_tokens:
            if token is first_number:
                score += self._number_score(token, board.fullmove_number + number_offset, board.turn == chess.BLACK)
            elif token.type in MOVE_TOKEN_TYPES:
                step = self._preview_move_score(token, board)
                score += step
                if step < 0:
                    break
                if step > 0:
                    legal_san_count += 1

        return (score, legal_san_count)

    @staticmethod
    def _first_number(preview_tokens: list[Token]) -> Token | None:
        return next((token for token in preview_tokens if token.type == "MOVE_NUMBER"), None)

    def _printed_number_offset(self) -> int:
        """Quanto o numero impresso no livro passa do numero do tabuleiro, nesta partida.

        A FEN de um diagrama costuma contar do lance 1 enquanto o livro esta no 62. Comparar
        `62...` com o tabuleiro sem descontar isso reprovava todas as ancoras por igual, e
        o numero deixava de dizer de qual lance a variante sai.
        """
        return self._number_offset or 0

    def _number_score(self, token: Token, fullmove_number: int, black_to_move: bool) -> int:
        """Quanto um numero de lance da previa combina com a posicao (0 se nao for numero)."""
        parsed = self._parse_move_number_value(token.value)
        if not parsed:
            return 0
        number, is_black = parsed
        if number != fullmove_number:
            return -50 - min(20, abs(number - fullmove_number) * 5)
        return 30 if is_black == black_to_move else -50

    def _preview_move_score(self, token: Token, board: chess.Board) -> int:
        """`LEGAL_MOVE_SCORE` se o lance foi jogado no `board`; -10 se ele quebra a linha (a pontuacao para)."""
        san = self._preview_move_san(token, board)
        if san is None:
            # Candidato que nao resolve nao diz nada sobre a ancora -- pode ser
            # prosa. Nao pontua nem para bem nem para mal.
            return -10 if token.type == "SAN_MOVE" else 0
        try:
            board.push_san(san)
        except ValueError:
            return -10
        return LEGAL_MOVE_SCORE

    def _choose_variation_anchor(
        self, active_list: list[MoveNode], preview_tokens: list[Token]
    ) -> tuple[MoveNode, bool, str | None]:
        # Sem numero nem lance na previa, nenhum candidato pontua: fica o ultimo.
        if not any(token.type in INFORMATIVE_TYPES for token in preview_tokens):
            last_move = active_list[-1]
            return (last_move, True, self._fen_after_move(last_move))

        candidates = self._anchor_candidates(active_list)
        best_candidate = candidates[-1]
        best_key = (-10_000, -1, -1)

        # Poda: o teto da pontuacao de cada candidato sai da vez e do numero do
        # lance, sem montar tabuleiro. Do maior teto para o menor, para no
        # primeiro que nao pode mais vencer -- o resultado e o mesmo de pontuar
        # todos (R-403).
        ceilings = sorted(
            (
                (*self._score_ceiling(self._candidate_identity(move, anchor_after), preview_tokens), position),
                (move, anchor_after, position),
            )
            for move, anchor_after, position in candidates
        )
        for ceiling, candidate in reversed(ceilings):
            if ceiling <= best_key:
                break
            score, legal_san_count = self._score_variant_candidate(
                self._anchor_fen(*candidate[:2]), preview_tokens, self._printed_number_offset()
            )
            key = (score, legal_san_count, candidate[2])
            if key > best_key:
                best_key = key
                best_candidate = candidate

        return (best_candidate[0], best_candidate[1], self._anchor_fen(*best_candidate[:2]))

    def _anchor_in_closed_variations(
        self, closed: list[Variation], anchor_fen: str | None, preview_tokens: list[Token]
    ) -> tuple[MoveNode, bool, str | None] | None:
        """A ancora dentro de uma variante que acabou de fechar, se a nova claramente sai de la.

        O livro escreve lado a lado duas variantes em que a segunda e alternativa a um lance
        **de dentro** da primeira: `( 28...b5 29.a4 a6 30.Ng3? ) ( 30.axb5 axb5 )`. A linha de
        fora nao tem a posicao do 30, e cada lance da segunda virava `UNRECOGNIZED_MOVE`.

        A linha de fora continua sendo o normal. A de dentro nao pode jogar menos lances, e tem de
        ganhar por mais que `WRONG_NUMBER_SPREAD`: ou joga mais, ou e a unica com o numero certo.
        Partindo de zero, um lance so com o numero errado e coincidencia e nao conta. E o numero
        so decide sozinho se a variante de dentro tambem abre com o numero certo: numa partida em
        que a numeracao desandou, o acerto dele e que seria coincidencia.
        """
        offset = self._printed_number_offset()
        best_key = max(self._score_variant_candidate(anchor_fen, preview_tokens, offset), (0, 0))
        if best_key[0] >= LEGAL_MOVE_SCORE * sum(token.type in MOVE_TOKEN_TYPES for token in preview_tokens):
            return None
        needed = best_key[0] + WRONG_NUMBER_SPREAD
        best = None
        for move, anchor_after, extra_moves in self._candidates_within(closed):
            fen = self._anchor_fen(move, anchor_after)
            key = self._score_variant_candidate(fen, preview_tokens, offset)
            if key > best_key and key[0] > needed and key[1] >= best_key[1] + extra_moves:
                best_key = key
                best = (move, anchor_after, fen)
        return best

    def _candidates_within(self, closed: list[Variation]) -> Iterator[tuple[MoveNode, bool, int]]:
        """(lance, ancora depois dele?, lances que ela tem de jogar a mais que a de fora)."""
        for variation in closed:
            extra_moves = 0 if self._opens_with_the_right_number(variation) else 1
            for line in _lines_within(variation):
                for move, anchor_after, _position in self._anchor_candidates(line):
                    yield move, anchor_after, extra_moves

    def _opens_with_the_right_number(self, line: Variation) -> bool:
        """O numero impresso no primeiro lance da linha e o da posicao dele? Sem numero, vale que sim."""
        first = line[0] if line else None
        printed = self._parse_move_number_value(first.number) if first else None
        position = first.parent_move_identity() if first else None
        if printed is None or position is None:
            return True
        return printed[0] == position[0] + self._printed_number_offset()

    @staticmethod
    def _anchor_candidates(active_list: list[MoveNode]) -> list[tuple[MoveNode, bool, int]]:
        """(lance, ancora depois dele?, posicao na linha): antes do primeiro lance e depois de cada um.

        O FEN de cada um so e calculado se ele chegar a ser pontuado (R-401).
        """
        first_move = active_list[0]
        before_first = [(first_move, False, 0)] if first_move.parent_move_identity() is not None else []
        return before_first + [(move, True, position) for position, move in enumerate(active_list, start=1)]

    def _anchor_fen(self, move: MoveNode, anchor_after: bool) -> str | None:
        return self._fen_after_move(move) if anchor_after else move.parent_fen

    @staticmethod
    def _candidate_identity(move: MoveNode, anchor_after: bool) -> tuple[int, bool] | None:
        """(numero do lance, vez das pretas?) da posicao de onde a variante sairia."""
        identity = move.parent_move_identity()
        if not anchor_after or identity is None:
            return identity
        if not move.is_valid:
            return None
        number, is_black = identity
        return (number + 1, False) if is_black else (number, True)

    def _score_ceiling(self, identity: tuple[int, bool] | None, preview_tokens: list[Token]) -> tuple[int, int]:
        """Um teto de `_score_variant_candidate`: nunca menor que ela.

        O primeiro numero, se vem antes de qualquer lance, e pontuado de verdade
        (a posicao ainda e a do candidato); depois de um lance vale o maximo (+30).
        Cada lance vale o maximo, como se todos fossem legais.
        """
        if identity is None:
            return (-10_000, 0)
        fullmove_number, is_black_to_move = identity
        fullmove_number += self._printed_number_offset()
        score = 0
        moves = 0
        first_number = self._first_number(preview_tokens)
        for token in preview_tokens:
            if token.type in MOVE_TOKEN_TYPES:
                score += LEGAL_MOVE_SCORE
                moves += 1
            elif token is first_number:
                score += 30 if moves else self._number_score(token, fullmove_number, is_black_to_move)
        return (score, moves)

    def _parse_move_number_value(self, value: str | None) -> tuple[int, bool] | None:
        if not value:
            return None

        digits = "".join(char for char in value if char.isdigit())
        if not digits:
            return None

        return (int(digits), "..." in value)

    def _move_identity(self, move: MoveNode) -> tuple[int, bool] | None:
        parsed_number = self._parse_move_number_value(move.number)
        if parsed_number:
            return parsed_number

        # Sem montar tabuleiro: era um `set_fen` por numero de lance visto
        # numa citacao.
        return move.parent_move_identity()

    def _is_backward_reference(self, active_list: list[MoveNode], token: Token) -> bool:
        token_identity = self._parse_move_number_value(token.value)
        if not token_identity or not active_list:
            return False

        last_move_identity = self._move_identity(active_list[-1])
        if not last_move_identity:
            return False

        token_number, token_is_black = token_identity
        last_number, last_is_black = last_move_identity

        if token_number < last_number:
            return True
        if token_number == last_number and token_is_black == last_is_black:
            return True
        return False

    def _collect_backward_reference_comment(
        self, tokens: list[Token], start_index: int, active_list: list[MoveNode]
    ) -> tuple[str, int]:
        """O trecho citado ("Compare 1. d4 d5 ...") como comentario, e onde ele termina (R-204).

        A citacao termina no primeiro destes: `)`, resultado, ou um numero de
        lance que **retoma a partida** -- vem depois do ultimo lance jogado e o
        lance seguinte a ele e legal na posicao atual. Antes ela so parava no
        `)` ou no resultado e engolia os lances de verdade que viessem depois
        (N-02). O numero reimpresso com os lances que a linha ja tem nao chega
        aqui: ele e retomada, e quem o le e `_reprint_end`.
        """
        end = self._citation_end(tokens, start_index, active_list)
        comment = self._collect_as_comment(
            tokens,
            start_index,
            end,
            CITATION_COLLECTED,
            "Trecho com lances de outra linha guardado como comentário; confira se não é a partida.",
        )
        return (comment, end)

    def _collect_as_comment(self, tokens: list[Token], start_index: int, end: int, code: str, message: str) -> str:
        """O trecho `[start_index, end)` como comentario, num alerta `info` para o usuario conferir.

        Chaves no trecho viram parenteses: dentro do comentario elas o quebrariam.
        """
        comment = " ".join(part for part in map(_citation_part, tokens[start_index:end]) if part).strip()
        if comment:
            self._add_issue("info", code, message, _span_token(comment, tokens[start_index], tokens[end - 1]))
        return comment

    def _citation_end(self, tokens: list[Token], start_index: int, active_list: list[MoveNode]) -> int:
        """Onde a citacao que comeca em `start_index` termina (exclusivo).

        Um `(` dentro da citacao entra inteiro, com o `)` dele. Antes a varredura
        era plana: ela engolia o `(` e parava no `)`, que chegava ao leitor sem
        variante aberta e virava `UNBALANCED_PAREN` -- ou, pior, fechava calado
        uma variante de verdade, e os lances seguintes saiam do tabuleiro errado.
        Um `(` que nunca fecha termina a citacao antes dele: a alternativa seria
        engolir o resto do texto.
        """
        index = start_index
        while index < len(tokens):
            token = tokens[index]
            if token.type == "VARIANT_OPEN":
                after_pair = _variation_pair_end(tokens, index)
                if after_pair is None:
                    return index
                index = after_pair
                continue
            # O diagrama tambem fecha: ele e da partida, nao da linha citada.
            if token.type in {"VARIANT_CLOSE", "RESULT", "DIAGRAM"}:
                return index
            if index > start_index and token.type == "MOVE_NUMBER" and self._resumes_game(active_list, tokens, index):
                return index
            index += 1
        return len(tokens)

    def _resumes_game(self, active_list: list[MoveNode], tokens: list[Token], index: int) -> bool:
        """O numero em `tokens[index]` e a partida voltando depois de uma citacao?

        So se for o **proximo meio-lance** da partida (`2...` depois de `2.`;
        `3.` depois de `2...`) e o lance seguinte a ele for legal agora. Um
        `2. c4` da linha citada depois de `2...Nc6` vem depois no texto, mas e
        anterior na partida.
        """
        if not active_list:
            return False
        identity = self._parse_move_number_value(tokens[index].value)
        last = self._move_identity(active_list[-1])
        if not identity or not last:
            return False
        token_ply = 2 * (identity[0] - 1) + int(identity[1])
        last_ply = 2 * (last[0] - 1) + int(last[1])
        if token_ply != last_ply + 1:
            return False
        following = next((t for t in itertools.islice(tokens, index + 1, None) if t.type in MOVE_TOKEN_TYPES), None)
        if following is None:
            return False
        # Lido no idioma do livro: `3. Cg5` em portugues tambem e a partida voltando.
        return bool(self._legal_readings(following.value, self.validator.board))

    def _reprint_end(self, tokens: list[Token], start_index: int, active_list: list[MoveNode]) -> int | None:
        """Onde a leitura continua quando o numero reimpresso e a partida se retomando.

        Depois de um comentario longo o livro reimprime o numero **e os lances
        que ja estao na linha** para o leitor achar o lugar ("18.Bg2 and Black
        can resign", Hansen partida 8). O numero e menor que o atual, entao a
        citacao o pegava e levava consigo a continuacao -- lances de partida
        viravam comentario.

        E retomada, e nao citacao, quando o trecho repete a linha do numero
        reimpresso **ate o ultimo lance jogado** e o lance seguinte e legal na
        posicao atual. Repetir so parte dela e alternativa a partir dali
        (`3. Bb5 a6 ... 3. Bb5 Nf6`), e nao a partida voltando; a continuacao
        ilegal diz que o trecho fala de outro tabuleiro. `None`: nao e retomada.

        Devolve o indice do token logo depois do ultimo lance repetido, NAGs
        dele inclusive: os lances ja estao na linha, e le-los de novo seria o
        lance jogado duas vezes e o `!` dele contado duas vezes.
        """
        at = self._line_position(active_list, tokens[start_index].value)
        if at is None:
            return None
        end = self._repetition_end(tokens, start_index + 1, active_list[at:])
        if end is None:
            return None
        following = _next_reprinted_move(tokens, end, through_prose=True)
        if following is None:
            return None
        return end if self._legal_readings(tokens[following].value, self.validator.board) else None

    def _line_position(self, active_list: list[MoveNode], printed_number: str) -> int | None:
        """Onde na linha esta o meio-lance que o numero impresso nomeia; `None`: em nenhum.

        O numero ja passou por `_is_backward_reference`, que recusa o que nao
        tem digitos: aqui ele sempre tem identidade.
        """
        identity = self._parse_move_number_value(printed_number)
        positions = (position for position, node in enumerate(active_list) if self._move_identity(node) == identity)
        return next(positions, None)

    def _repetition_end(self, tokens: list[Token], index: int, nodes: list[MoveNode]) -> int | None:
        """Onde acaba a repeticao de `nodes` que comeca em `index`; `None` se o trecho nao os repete.

        Os NAGs do ultimo lance repetido entram no trecho: o `!` dele ja esta no no.
        """
        for node in nodes:
            repeated = _next_reprinted_move(tokens, index)
            if repeated is None or not self._reads_as_move(tokens[repeated], node):
                return None
            index = repeated + 1
        while index < len(tokens) and tokens[index].type == "NAG":
            index += 1
        return index

    def _reads_as_move(self, token: Token, node: MoveNode) -> bool:
        """O token e o lance que `node` jogou, lido na posicao de onde ele partiu?

        Pelas leituras legais, e nao pelo texto: o livro em portugues reimprime
        `3. Cg5` para o `Ng5` que a linha tem.
        """
        board = node.parent_board()
        if board is None or not node.is_valid:
            return False
        return node.display_san in self._legal_readings(token.value, board)

    # ------------------------------------------------------------------
    # Resolucao de um token de lance
    # ------------------------------------------------------------------

    def _reading_is_disputed(self, token: Token) -> bool:
        """O token e legal como esta, mas a letra muda de sentido entre idiomas.

        `Rc7` num final de torre e legal como Torre **e** como Rei. Ser legal
        nao basta para decidir: se o documento provou estar em portugues, quem
        decide e o resolvedor, com o desconto da leitura inglesa.
        """
        return self.resolver.notation_confirmed and self.resolver.collides_with_english(token.value)

    def _build_move_node(
        self,
        token: Token,
        number_token: Token | None,
        contextual_san: str | None,
        lookahead: tuple[list[Token], int],
    ) -> MoveNode:
        node = MoveNode(san=token, number=number_token)
        node.remember_parent(self.validator.board)

        refuted, played = (None, 0) if contextual_san else self._legal_move_the_rest_refutes(token, *lookahead)
        if contextual_san is not None:
            self._apply_contextual_reading(node, token, contextual_san, _TWO_PLIES_NEED_IT)
        elif refuted is not None:
            self._apply_contextual_reading(node, token, refuted, _rest_needs_it(played))
        elif self.validator.is_legal(token.value) and not self._reading_is_disputed(token):
            # Legal e sem leitura em disputa era o unico caminho calado do
            # parser -- e e justamente ele que o lance perdido atravessa.
            if self._desynchronized:
                self._warn_replaced_lost_move(token)
            # E tambem o unico caminho que fica com o lance **como esta escrito**:
            # os outros dois (`_apply_contextual_reading`, `_resolve_reading`)
            # recebem o seu de `board.san()`, que escreve a promocao com o `=` do
            # padrao PGN. Por aqui o `f8Q` da pagina impressa chegava inteiro ao
            # PGN exportado -- forma que o padrao nao tem e que outro programa
            # pode recusar, embora o python-chess a leia. So o `=` entra: pedir
            # o SAN inteiro ao tabuleiro trocaria tambem a desambiguacao e o
            # xeque que o autor escreveu, que e outra decisao. O texto do livro
            # continua em `raw_text`, de onde os alertas o citam.
            node.san = standard_promotion(token.value)
            self.validator.push_san(token.value)
            node.confidence = 1.0
        else:
            self._resolve_reading(node, token, lookahead)
        # So a leitura rejeitada deixa o tabuleiro para tras: o que vem depois e cascata.
        self._desynchronized = not node.is_valid
        return node

    def _apply_contextual_reading(self, node: MoveNode, token: Token, contextual_san: str, rationale: str) -> None:
        node.corrected_san = contextual_san
        node.confidence = 0.93
        self.validator.push_san(contextual_san)
        candidate = Candidate(
            contextual_san,
            node.confidence,
            "contexto",
            rationale,
        )
        node.candidates = [candidate]
        self._add_issue(
            "warning",
            AUTO_CORRECTED,
            f"'{token.value}' foi lido como '{contextual_san}' para manter a continuação legal da partida "
            f"({rationale}).",
            token,
            [candidate],
            [ACTION_ACCEPT, ACTION_IGNORE, ACTION_LEARN],
        )

    def _warn_replaced_lost_move(self, token: Token) -> None:
        """Este lance e legal, mas no lugar do lance anterior, que nao foi lido.

        O lance rejeitado nao anda com o tabuleiro, entao a posicao fica um
        meio-lance atras do livro e o lance seguinte e conferido contra a vez
        errada. Sendo legal ali, ele era aceito com confianca 1.0 e sem alerta:
        o parser trocava o lance perdido por outro legal e seguia calado,
        contra a regra do projeto de que nenhuma correcao automatica acontece
        em silencio.

        Nao e `AUTO_CORRECTED`, porque a leitura do token esta certa; errada
        esta a vez em que ele foi jogado. E tambem nao e rejeitado: rejeitar
        levaria a linha inteira a erro em cascata, o oposto do que o parser
        tolerante existe para fazer. O alerta herda `is_cascade` do lance
        perdido, para o painel mostra-lo embaixo do erro que o causou.
        """
        self._add_issue(
            "warning",
            REPLACED_LOST_MOVE,
            f"O lance antes de '{token.value}' não foi lido, então '{token.value}' entrou no lugar dele: "
            "daqui em diante a partida anda um meio-lance atrás do livro. Confira o lance que falta.",
            token,
            actions=[ACTION_IGNORE, ACTION_TO_COMMENT],
        )

    def _resolve_reading(self, node: MoveNode, token: Token, lookahead: tuple[list[Token], int]) -> None:
        """O token nao e legal como esta: o resolvedor propoe leituras, e a melhor decide.

        A leitura por semelhanca (`levenshtein`, o lance legal mais parecido com o impresso)
        nunca e jogada: vira recusa, com ela como hipotese no "Aceitar" (Fase 69). Medido nos
        quatro livros de teste, eram 1 834 lances jogados assim, e so 198 eram confirmados
        pelos dois lances impressos seguintes; contra o PGN oficial do *Najdorf*, nenhuma das
        374 era o lance do livro. O livro imprime o lance certo, e quando ele nao joga quem
        esta errado e o tabuleiro: o lance parecido punha na partida um lance que o livro nao
        imprimiu, e a recusa aparecia mais adiante, longe de onde a linha quebrou.
        """
        candidates = self.resolver.resolve(token.value, self.validator.board)
        if len(candidates) > 1 and candidates[0].confidence < CONFIDENCE_AUTO_APPLY:
            candidates = self._break_tie_by_continuation(candidates, self._following_move_tokens(*lookahead))
        candidates = self._written_in_descriptive(token, candidates)
        node.candidates = candidates
        best = candidates[0] if candidates else None
        if best is None or best.confidence < CONFIDENCE_PROVISIONAL or best.source == "levenshtein":
            self._read_as_the_rest_needs(node, token, best, lookahead)
            return

        node.corrected_san = best.san
        node.confidence = best.confidence
        self.validator.push_san(best.san)
        if best.confidence >= CONFIDENCE_AUTO_APPLY:
            self._add_issue(
                "warning" if is_inferred(best) else "info",
                AUTO_CORRECTED,
                f"'{token.value}' foi lido como '{best.san}' ({best.rationale}).",
                token,
                candidates,
                [ACTION_ACCEPT, ACTION_IGNORE, ACTION_LEARN],
            )
            return

        # Aplicado em carater provisorio: sem isso, toda a linha depois daqui
        # viraria erro em cascata. Fica amarelo e pendente de revisao.
        node.needs_review = True
        self._add_issue(
            "warning",
            AMBIGUOUS_MOVE,
            f"'{token.value}' provavelmente e '{best.san}', mas não ha certeza ({best.rationale}). Confira.",
            token,
            candidates,
            [ACTION_ACCEPT, ACTION_IGNORE, ACTION_LEARN, ACTION_TO_COMMENT],
        )

    def _written_in_descriptive(self, token: Token, candidates: list[Candidate]) -> list[Candidate]:
        """O texto que "Aceitar" grava em cada leitura de descritiva: descritiva, e nao o SAN (Fase 102).

        A leitura que o token ja diz com certeza fica como esta escrita. As outras, e a que saiu
        dos lances seguintes, ganham a escrita que so elas satisfazem (`P4C` -> `P4CR`). Sem
        escrita assim, o SAN, como antes.
        """
        board = self.validator.board
        written: list[Candidate] = []
        for index, candidate in enumerate(candidates):
            if candidate.replacement is None and candidate.source.startswith("descritiva"):
                if index == 0 and candidate.confidence >= CONFIDENCE_AUTO_APPLY and not is_inferred(candidate):
                    text: str | None = token.value
                else:
                    move = board.parse_san(candidate.san)
                    text = write_descriptive(token.value, move, board, self.resolver.locale)
                if text is not None:
                    candidate = replace(candidate, replacement=text)
            written.append(candidate)
        return written

    def _reject_reading(self, node: MoveNode, token: Token, best: Candidate | None) -> None:
        node.is_valid = False
        node.confidence = best.confidence if best else 0.0
        if best is not None:
            message = f"'{token.value}' não foi reconhecido. Hipotese fraca: {best.san} ({best.confidence:.0%})."
        else:
            message = f"'{token.value}' não e um lance legal nesta posição e não foi possível adivinhar."
        self._add_issue(
            "error",
            UNRECOGNIZED_MOVE,
            message,
            token,
            node.candidates,
            [ACTION_ACCEPT, ACTION_IGNORE, ACTION_TO_COMMENT] if best else [ACTION_IGNORE, ACTION_TO_COMMENT],
        )

    # ------------------------------------------------------------------
    # Desempate pela continuacao
    # ------------------------------------------------------------------

    def _check_move_number(self, number_token: Token, tokens: list[Token], index: int) -> None:
        """O numero impresso bate com a vez de jogar?

        E o unico sinal de um lance que sumiu **antes** de virar token: o OCR
        leu `P-K'` ou `B-IH`, a palavra foi para a prosa, e dali em diante as
        brancas jogam os lances das pretas. Um aviso por desencontro -- os
        lances seguintes herdam o mesmo problema e nao precisam repeti-lo.

        O numero e comparado **relativo** ao primeiro lance numerado: um FEN de
        diagrama costuma trazer `1` como numero de lance enquanto o livro esta
        no lance 24.
        """
        if self._desynchronized:
            return
        identity = self._parse_move_number_value(number_token.value)
        if identity is None:
            return
        number, is_black = identity
        board = self.validator.board
        board_is_black = board.turn == chess.BLACK
        if self._number_offset is None:
            if is_black == board_is_black:
                self._number_offset = number - board.fullmove_number
            return
        expected = board.fullmove_number + self._number_offset
        if number == expected and is_black == board_is_black:
            self._number_warned = False
        elif not self._number_warned:
            self._number_warned = True
            self._warn_move_number(number_token, identity, expected, tokens, index)

    def _warn_move_number(
        self, number_token: Token, identity: tuple[int, bool], expected: int, tokens: list[Token], index: int
    ) -> None:
        number, is_black = identity
        board_is_black = self.validator.board.turn == chess.BLACK
        side = "pretas" if board_is_black else "brancas"
        printed = f"{number}..." if is_black else f"{number}."
        message = (
            f"O livro numera '{printed}', mas pela posição é a vez das {side} no lance {expected}: "
            "provavelmente falta (ou sobra) um lance antes daqui."
        )
        candidates: list[Candidate] = []
        printed_ply = 2 * number + int(is_black)
        board_ply = 2 * expected + int(board_is_black)
        if printed_ply - board_ply == 1:
            candidates = self._missing_move_candidates(tokens, index, number_token.value.strip())
            if candidates:
                message += f" O lance que falta parece ser '{candidates[0].san}'."
        self._add_issue(
            "warning",
            MOVE_NUMBER_MISMATCH,
            message,
            number_token,
            candidates,
            [ACTION_ACCEPT, ACTION_IGNORE] if candidates else [ACTION_IGNORE],
        )

    def _missing_move_candidates(self, tokens: list[Token], index: int, printed_number: str) -> list[Candidate]:
        """O unico lance que, jogado antes daqui, torna legais os lances seguintes do livro.

        Nunca e aplicado sozinho: vai para o alerta como candidato, e "Aceitar"
        insere o lance no texto antes do numero impresso.
        """
        # Dois lances bastam para desempatar uma leitura, mas nao para achar um
        # lance que sumiu: quase tudo cabe no buraco. Oito lances ja exigem que o
        # lance perdido seja o que o livro usa depois (`P-K4` antes de `P-K5`).
        following = [tokens[index], *self._following_move_tokens(tokens, index, limit=MISSING_MOVE_LOOKAHEAD)]
        board = self.validator.board
        scores = self._continuation_scores([board.san(move) for move in board.legal_moves], following)
        if not scores:
            return []
        san, best = self._unique_winner(scores)
        if san is None or best < min(4, len(following)):
            return []
        return [
            Candidate(
                san,
                0.75,
                "lance-que-falta",
                f"único lance que torna legais os {best} lance(s) seguinte(s) do livro",
                replacement=f"{san} {printed_number}",
            )
        ]

    @staticmethod
    def _is_cited_move(tokens: list[Token], index: int) -> bool:
        """O lance vem logo depois de "amenaza", "threatening", "ideia de"...?"""
        previous = index - 1
        words: list[str] = []
        while previous >= 0 and len(words) < 3:
            token = tokens[previous]
            if token.type != "TEXT":
                break
            words.append(token.value.strip(".,;:()").lower())
            previous -= 1
        if not words:
            return False
        if words[0] in CITATION_WORDS:
            return True
        # "ameaça de Cf3", "idea de T1T", "threat of N-B6"
        return words[0] in {"de", "of", "do", "da"} and len(words) > 1 and words[1] in CITATION_WORDS

    def _is_move_separator(self, tokens: list[Token], index: int) -> bool:
        """`,` ou `;` solto entre dois lances (estilo dos livros espanhois)."""
        if tokens[index].value not in {",", ";"}:
            return False
        previous = tokens[index - 1].type if index > 0 else None
        # Colada num lance, a virgula e do lance mesmo quando a prosa vem depois
        # (`8. AxC, ganando una pieza`): sem isso o comentario nascia `{, ganando...}`.
        return previous in SEPARATOR_NEIGHBOURS

    @staticmethod
    def _following_move_tokens(tokens: list[Token], index: int, limit: int = LOOKAHEAD_PLIES) -> list[Token]:
        """Os proximos lances da **mesma linha**, pulando variantes e comentarios."""
        found: list[Token] = []
        for following in _same_line(tokens, index + 1):
            if following.type in {"MOVE_NUMBER", "NAG", "COMMENT"} or (
                following.type == "TEXT" and following.value in {",", ";"}
            ):
                continue
            if not _is_notation_move(following):
                break
            found.append(following)
            if len(found) == limit:
                break
        return found

    def _legal_readings(self, value: str, board: chess.Board) -> list[str]:
        try:
            return [board.san(board.parse_san(value))]
        except (ValueError, AssertionError):
            pass
        return [
            candidate.san
            for candidate in self.resolver.resolve(value, board, fuzzy=False)
            if candidate.confidence >= CONFIDENCE_PROVISIONAL
        ]

    def _continuation_depth(self, board: chess.Board, following: list[Token]) -> int:
        """Quantos dos lances seguintes continuam legais depois deste."""
        if not following:
            return 0
        best = 0
        for san in self._legal_readings(following[0].value, board)[:3]:
            board.push_san(san)
            try:
                best = max(best, 1 + self._continuation_depth(board, following[1:]))
            finally:
                board.pop()
            if best == len(following):
                break
        return best

    def _break_tie_by_continuation(self, candidates: list[Candidate], following: list[Token]) -> list[Candidate]:
        """Entre leituras igualmente provaveis, fica a unica que nao quebra a partida.

        `N-B3` com os dois cavalos podendo ir, ou `PxP` com dois peoes capturando:
        a notacao descritiva e ambigua por natureza e o livro conta com o leitor
        para desempatar pelo que vem depois. O programa faz o mesmo -- e so
        decide quando **uma unica** leitura deixa os lances seguintes legais.
        """
        contenders = self._tie_contenders(candidates)
        if not following or len(contenders) < 2:
            return candidates

        sans = [candidate.san for candidate in contenders]
        winner_san, best = self._unique_winner(self._continuation_scores(sans, following))
        if winner_san is None or best == 0:
            return candidates

        winner = contenders[sans.index(winner_san)]
        chosen = Candidate(
            winner.san,
            CONTINUATION_CONFIDENCE,
            f"{winner.source}+continuação",
            f"{winner.rationale}; única leitura que mantém legal(is) o(s) {best} lance(s) seguinte(s)",
        )
        return [chosen] + [candidate for candidate in candidates if candidate.san != winner.san]

    @staticmethod
    def _tie_contenders(candidates: list[Candidate]) -> list[Candidate]:
        """As leituras que podem disputar o desempate: plausiveis e nao inventadas por distancia."""
        return [
            candidate
            for candidate in candidates
            if candidate.confidence >= CONFIDENCE_PROVISIONAL and candidate.source != "levenshtein"
        ]

    def _continuation_scores(self, sans: Iterable[str], following: list[Token]) -> dict[str, int]:
        """Para cada lance jogado agora, quantos dos lances seguintes continuam legais."""
        board = self.validator.board.copy()
        scores: dict[str, int] = {}
        for san in sans:
            board.push_san(san)
            try:
                scores[san] = self._continuation_depth(board, following)
            finally:
                board.pop()
        return scores

    @staticmethod
    def _unique_winner(scores: dict[str, int]) -> tuple[str | None, int]:
        """O lance de maior pontuacao e a pontuacao; `None` no lugar do lance se houver empate."""
        best = max(scores.values())
        winners = [san for san, score in scores.items() if score == best]
        return (winners[0] if len(winners) == 1 else None, best)

    def _contextual_san_alternative(self, token: Token, tokens: list[Token], index: int) -> str | None:
        """Repair one legal-but-inconsistent SAN typo using two-ply evidence.

        Old book transcriptions occasionally contain a legal capture on the
        wrong square, which makes the following recapture impossible. Only a
        unique alternative by the same piece and with the same capture status
        is accepted, and only when it makes the next two SAN moves legal.
        """
        original_move = self._printed_move(token)
        continuation = self._english_continuation(tokens, index) if original_move else []
        return self._repair_by_continuation(original_move, continuation) if original_move and continuation else None

    def _printed_move(self, token: Token) -> chess.Move | None:
        """O lance como esta impresso, quando e legal e a letra dele nao muda de sentido entre idiomas."""
        if token.type != "SAN_MOVE" or self._reading_is_disputed(token):
            return None
        return self.validator.legal_move(token.value)

    def _read_as_the_rest_needs(
        self, node: MoveNode, token: Token, best: Candidate | None, lookahead: tuple[list[Token], int]
    ) -> None:
        """Le o lance impossivel como o unico que joga o resto da linha, se for um deslize do impresso; senao, recusa."""
        following = self._rest_of_the_line(*lookahead)
        needed, played = self._san_the_rest_needs(list(self.validator.board.legal_moves), following)
        if needed is None or not _one_slip_apart(token.value, needed):
            self._reject_reading(node, token, best)
            return
        self._apply_contextual_reading(node, token, needed, _rest_needs_it(played))

    def _legal_move_the_rest_refutes(self, token: Token, tokens: list[Token], index: int) -> tuple[str | None, int]:
        """O lance e legal, mas a linha para logo depois dele, e um so lance da mesma peca joga o resto.

        `_contextual_san_alternative` para no primeiro comentario, porque dois lances depois da prosa
        provam pouco. Aqui a prova e o resto da linha (`_san_the_rest_needs`), que passa por cima dele.
        """
        printed = self._printed_move(token)
        if printed is None:
            return None, 0
        nearby = self._following_move_tokens(tokens, index)
        if len(nearby) < LOOKAHEAD_PLIES:
            return None, 0
        board = self.validator.board
        # Primeiro pelo cache de posicoes, com os lances como estao impressos: e o caso de quase todo
        # lance, e `_plays_on`, que copia o tabuleiro, dobrava o tempo da analise de um livro em SAN.
        as_printed = [following.value for following in nearby]
        if self._continuation_length(position_snapshot(board), printed, as_printed) == len(nearby):
            return None, 0
        if self._plays_on(printed, nearby) == len(nearby):
            return None, 0
        piece = board.piece_type_at(printed.from_square)
        assert piece is not None
        siblings = list(self._sibling_moves(board, printed, piece))
        return self._san_the_rest_needs(siblings, self._rest_of_the_line(tokens, index))

    def _rest_of_the_line(self, tokens: list[Token], index: int) -> list[Token]:
        """Os lances que ainda vem na linha; nenhum se ja houve lance recusado: o tabuleiro nao e mais o do livro."""
        if any(not move.is_valid for line in self._open_lines for move in line):
            return []
        return self._following_move_tokens(tokens, index, limit=len(tokens))

    def _san_the_rest_needs(self, moves: list[chess.Move], following: list[Token]) -> tuple[str | None, int]:
        """O lance que, no lugar do impresso, faz o resto inteiro da linha jogar, e quantos lances sao; `None` se nenhum.

        Uma letra errada (`5. c5` por `5. c4`) derruba a partida inteira, e os lances que ela derruba
        sao a prova de qual era o certo. O resto tem de ter `REST_OF_LINE_PLIES` lances e jogar ate o
        fim, e o segundo melhor nao pode passar da metade. Quando a troca joga so um pedaco, quem esta
        errado e o tabuleiro: nos livros de teste, as que paravam no meio eram todas enganos.
        """
        if len(following) < REST_OF_LINE_PLIES or not moves:
            return None, 0
        reach = [self._plays_on(move, following) for move in moves]
        best = max(reach)
        winner = reach.index(best)
        second = max([*reach[:winner], *reach[winner + 1 :]], default=0)
        if best < len(following) or 2 * second > best:
            return None, 0
        return self.validator.board.san(moves[winner]), best

    def _plays_on(self, first: chess.Move, following: list[Token]) -> int:
        """Quantos dos lances seguintes jogam depois de `first`, cada um na leitura mais provavel."""
        board = self.validator.board.copy(stack=False)
        board.push(first)
        for played, token in enumerate(following):
            readings = self._legal_readings(token.value, board)
            if not readings:
                return played
            board.push_san(readings[0])
        return len(following)

    def _english_continuation(self, tokens: list[Token], index: int) -> list[str]:
        """Os dois lances seguintes da linha, a prova do conserto; vazio se nao houver prova."""
        continuation: list[str] = []
        for following in itertools.islice(tokens, index + 1, None):
            if following.type in {"VARIANT_OPEN", "VARIANT_CLOSE", "RESULT", "COMMENT", "TEXT"}:
                break
            if not _is_notation_move(following):
                continue
            # A continuacao so serve de prova lida como SAN ingles. `Cf3`, ou
            # `Re6` num livro em portugues (rei, nao torre), nao provam nada:
            # "consertar" o lance por eles trocava um lance certo.
            if following.type == "MOVE_CANDIDATE" or self._reading_is_disputed(following):
                return []
            continuation.append(following.value)
            if len(continuation) == 2:
                return continuation
        return []

    def _repair_by_continuation(self, original_move: chess.Move, continuation: list[str]) -> str | None:
        """O unico lance da mesma peca, com a mesma captura, que deixa a continuacao legal."""
        board = self.validator.board  # so leitura: a continuacao anda pelo cache de posicoes
        moving_piece = board.piece_at(original_move.from_square)
        if moving_piece is None:
            return None
        start = position_snapshot(board)
        if self._continuation_length(start, original_move, continuation) == len(continuation):
            return None
        alternatives = [
            board.san(move)
            for move in self._sibling_moves(board, original_move, moving_piece.piece_type)
            if self._continuation_length(start, move, continuation) == len(continuation)
        ]
        return alternatives[0] if len(alternatives) == 1 else None

    def _continuation_length(self, start: tuple, first_move: chess.Move, continuation: list[str]) -> int:
        """Quantos lances de `continuation` seguem legais depois de `first_move` jogado em `start`.

        Pelo cache de posicoes do validador: a checagem do lance seguinte anda
        pelas mesmas posicoes, entao cada lance e interpretado e jogado uma vez
        so -- antes eram tres copias e seis push/pop por lance da partida (R-401).
        """
        position = self.validator.position_after(start, first_move)
        matched = 0
        for san in continuation:
            move = self.validator.legal_move_from(position, san)
            if move is None:
                break
            position = self.validator.position_after(position, move)
            matched += 1
        return matched

    @staticmethod
    def _sibling_moves(
        board: chess.Board, original_move: chess.Move, piece_type: chess.PieceType
    ) -> Iterator[chess.Move]:
        """Os outros lances legais da mesma peca, capturando se o original captura."""
        was_capture = board.is_capture(original_move)
        for move in board.legal_moves:
            if (
                move != original_move
                and board.is_capture(move) == was_capture
                and board.piece_type_at(move.from_square) == piece_type
            ):
                yield move

    def _build_null_move_node(self, token: Token, number_token: Token | None) -> MoveNode:
        node = MoveNode(san=token, number=number_token)
        node.remember_parent(self.validator.board)
        node.is_null_move = True
        node.corrected_san = "--"
        self.validator.push_null()
        return node

    # ------------------------------------------------------------------
    # Parse
    # ------------------------------------------------------------------

    def _detect_notation_language(self, tokens: list[Token]) -> bool:
        """O documento prova estar escrito na notacao do idioma configurado?

        Basta um lance comecando por uma letra que **nao existe** no SAN ingles
        (`Cf3`, `Dc7`, `Tf1`, `Ld3`). Achando um, `Rc7` passa a ser lido como
        Rei; nao achando nenhum -- um PGN ingles importado, por exemplo -- `Rc7`
        continua sendo a torre, como o padrao PGN manda.

        So prova o lance **algebrico**. A descritiva (`C3BR`, `CxC`, `PxP`) diz
        como o livro escreve a descritiva, nao como le `Rf1`: num livro de
        comentarios descritivos, a algebrica e a que o usuario escreveu ou
        converteu (`Converter selecao para algebrica` grava SAN ingles), e a
        torre convertida voltava como Rei na releitura.
        """
        letters = self.resolver.proof_letters()
        if not letters:
            return False

        for token in tokens:
            if token.type != "MOVE_CANDIDATE" or not token.in_notation_context:
                continue
            value = token.value
            if value[:1] in letters and len(value) > 2 and _ALGEBRAIC_SQUARE_RE.search(value):
                return True
        return False

    def _line_locale(self, in_variation: bool) -> str:
        if in_variation or self._main_line_locale is None:
            return self._text_locale
        return self._main_line_locale

    def _confirm_line_locales(self, tokens: list[Token]) -> tuple[bool, bool]:
        """A prova de notacao da linha principal e a das variantes.

        Com um idioma proprio, a linha principal nao precisa provar nada: o
        usuario disse em que lingua ela esta. E e isso que desfaz o conflito
        de `Rc7` -- num livro em descritiva portuguesa (`C3BR`, `PxD`) a prova
        aparece nos comentarios e fazia o `Rc7` da partida inglesa virar Rei.
        """
        self.resolver.set_locale(self._text_locale)
        variations = self._detect_notation_language(tokens)
        if self._main_line_locale is None:
            return (variations, variations)
        self.resolver.set_locale(self._main_line_locale)
        return (bool(self.resolver.proof_letters()), variations)

    def _use_line_locale(self, *, in_variation: bool) -> None:
        """Le os lances seguintes no idioma da linha em que a leitura esta."""
        self.resolver.set_locale(self._line_locale(in_variation))
        self.resolver.set_notation_confirmed(self._line_confirmed[int(in_variation)])

    def parse(
        self,
        tokens: list[Token],
        start_fen: str = chess.STARTING_FEN,
        *,
        start_side_guessed: bool = False,
        start_castling_deduced: bool = False,
        start_fen_from_diagram: bool = False,
    ) -> GameAST:
        """A arvore da partida que parte de `start_fen`.

        `start_side_guessed` diz que a vez de jogar de `start_fen` foi adivinhada, e nao lida:
        e o `[DiagramOCRSide "default"]` de um diagrama de PDF (`diagram_text.side_was_guessed`).
        So com ela o primeiro lance pode trocar a vez (ver `_deduce_start_side`).

        `start_castling_deduced` diz que o roque de `start_fen` saiu de rei e torre nas casas
        de origem, e nao do livro nem de pessoa (`diagram_text.castling_was_deduced`). So com
        ela sai o aviso, que e o mesmo do diagrama de fonte.

        `start_fen_from_diagram` diz que `start_fen` e a de um diagrama lido do PDF
        (`diagram_text.fen_came_from_diagram`). So com ela a partida comeca no numero de lance
        que o livro imprime (ver `_adopt_printed_start_number`).
        """
        self._fen_after_cache = {}
        self.validator.forget_parsed_moves()
        self.validator.set_board_fen(start_fen)
        self._start_fen = start_fen
        self._pending_diagrams: list[_PendingDiagram] = []
        self.ast = GameAST()
        self.issues = []
        self._desynchronized = False
        self._number_offset = None
        self._number_warned = False
        self._line_confirmed = self._confirm_line_locales(tokens)
        self._use_line_locale(in_variation=False)
        if start_side_guessed:
            self._deduce_start_side(tokens)
        if start_fen_from_diagram:
            # Depois da vez: o numero so e adotado se concordar com ela, e quem a troca e a
            # linha de cima.
            self._adopt_printed_start_number(tokens)
        if start_castling_deduced and tokens:
            # Depois da troca do lado: o aviso fala do roque, que a troca nao muda, e sair
            # depois dela deixa os dois avisos do bloco na ordem em que a FEN foi decidida.
            self._warn_deduced_castling(self.validator.board.castling_xfen(), tokens[0])

        state = _ParseState(tokens, self.ast.moves)
        while state.index < len(tokens):
            token = tokens[state.index]
            handler = self._HANDLERS.get(token.type)
            resume_at = handler(self, state, token) if handler else None
            state.index = state.index + 1 if resume_at is None else resume_at
            if self._pending_diagrams:
                self._settle_pending_diagrams(state, final=False)

        self._settle_pending_diagrams(state, final=True)
        self._flag_unclosed_variations(state.stack)
        self._keep_unclaimed_comments(state)
        self._flag_prose_without_moves(tokens)
        self._finish_comments(self.ast.moves)
        self._flag_invalid_characters(tokens)
        self.ast.issues = list(self.issues)
        return self.ast

    # Um manipulador por tipo de token. Devolve onde a leitura continua quando
    # consome mais que o proprio token; `None` e o token seguinte.

    def _open_variation(self, state: _ParseState, token: Token) -> int | None:
        if not state.moves:
            self._add_issue(
                "warning",
                ORPHAN_VARIATION,
                "Variante ignorada: não ha lance anterior para ancora-la.",
                token,
            )
            # O `(` ignorado nao abre quadro, e o `)` dele chegava a
            # `_close_variation` com a pilha vazia: um segundo aviso
            # (`UNBALANCED_PAREN`) para um par que o livro escreveu casado. Eram
            # os 44 `)` acusados nos quatro livros da Fase 45, um por `(`
            # ignorado. Contado aqui, o `)` e consumido calado e nada mais muda:
            # os lances de dentro do par seguem na linha, como ja seguiam.
            state.ignored_opens += 1
            return None

        # A previa da variante ja e lida no idioma das variantes.
        self._use_line_locale(in_variation=True)
        preview_tokens = self._collect_variant_preview_tokens(state.tokens, state.index + 1)
        anchor_move, anchor_after, anchor_fen = self._choose_variation_anchor(state.moves, preview_tokens)
        inside = self._anchor_in_closed_variations(state.closed, anchor_fen, preview_tokens)
        if inside is not None:
            anchor_move, anchor_after, anchor_fen = inside
        cited_end = self._initial_position_citation_end(state, anchor_fen, preview_tokens)
        if cited_end is not None:
            self._use_line_locale(in_variation=bool(state.stack))
            state.add_comment(self._keep_initial_position_line(state.tokens, state.index, cited_end), "TEXT")
            return cited_end
        variation = Variation(anchor_after=anchor_after, span=(token.start_index, token.end_index))
        anchor_move.variations.append(variation)
        # Vinda de dentro da variante anterior, a prosa entre as duas so pode apresentar esta.
        reopens_current = inside is not None or self._variation_reopens_the_current_move(
            state.moves, anchor_move, anchor_after
        )
        transferred = self._comments_into_variation(state, reopens_current, preview_tokens)
        frame = Frame(
            state.moves,
            self.validator.board.copy(stack=True),
            state.pending,
            state.number,
            anchor_move,
            variation,
            state.closed,
        )
        state.enter(frame, transferred)

        if anchor_fen:
            self.validator.set_board(self.validator.board_at(anchor_fen))
            self._desynchronized = False
        return None

    def _initial_position_citation_end(
        self, state: _ParseState, anchor_fen: str | None, preview_tokens: list[Token]
    ) -> int | None:
        """Onde termina a variante, se ela e uma linha desde o lance 1 numa partida de outra posicao.

        O livro cita a abertura inteira ("1.Nf3 Nc6 2.e3...") dentro de uma partida que comeca
        num diagrama, e o conversor a fecha entre parenteses. Nenhuma posicao da partida joga
        aqueles lances: a variante saia pendurada no melhor candidato e cada lance dela virava
        `UNRECOGNIZED_MOVE` (Fase 64: 445 dos 7 533 dos quatro livros de teste; e 13 lances da
        linha principal eram o primeiro lance de uma citacao, "1.d4 **d5**"). Pendura-la na
        posicao inicial jogaria os lances, mas o PGN fica invalido: variante tem de sair da
        posicao do lance a que se prende. Decisao do dono (2026-12-11): fica como comentario,
        com o alerta de citacao, e sem erro.

        Linha desde o lance 1 e a previa que joga **melhor** da posicao inicial do que da ancora
        escolhida e joga dali pelo menos 4 meios-lances. Os 4 separam a abertura citada do estudo
        de final que por acaso joga um lance de la; e a mesma guarda que a medicao provou nos
        quatro livros. Variante que nao fecha fica como estava: a alternativa seria engolir o
        resto do texto.
        """
        if anchor_fen == chess.STARTING_FEN:
            return None
        start = self._score_variant_candidate(chess.STARTING_FEN, preview_tokens)
        anchored = self._score_variant_candidate(anchor_fen, preview_tokens, self._printed_number_offset())
        if start[1] < INITIAL_LINE_MIN_PLIES or start <= anchored:
            return None
        return _variation_pair_end(state.tokens, state.index)

    def _keep_initial_position_line(self, tokens: list[Token], start_index: int, end: int) -> str:
        """A linha desde o lance 1 como comentario, com o alerta `info` de citacao."""
        return self._collect_as_comment(
            tokens,
            start_index,
            end,
            CITATION_COLLECTED,
            "Linha desde o lance 1 numa partida que começa em outra posição: guardada como comentário.",
        )

    def _variation_reopens_the_current_move(
        self, active_list: list[MoveNode], anchor_move: MoveNode, anchor_after: bool
    ) -> bool:
        """A variante reabre o lance numerado em que o livro esta?

        E a unica situacao em que o comentario logo antes do `(` pode estar
        apresentando a variante, porque o livro ainda discute o mesmo lance:
        `2. Nf3 {hmm} (2. Bc4 ...)` reabre o 2 das brancas e
        `5. Nxe4 d5 {ou} (5. Bxf7+ ...)` reabre o 5 inteiro.

        Partindo de **depois** do ultimo meio-lance lido, a variante e
        alternativa ao lance seguinte, que ainda nao foi lido. Reancorando
        meio-lances atras (`3... b6 {o fianchetto} (1... d5 ...)`), ela nada
        tem a ver com o comentario.

        A conta sai da posicao de cada lance, nao do numero impresso: o numero
        pode faltar, vir errado do OCR, ou estar deslocado por um `[FEN]` de
        diagrama -- e o deslocamento, igual nos dois lados, se cancela.
        """
        anchor = self._candidate_identity(anchor_move, anchor_after)
        last = active_list[-1].parent_move_identity()
        if anchor is None or last is None:
            return False
        return _ply_index(anchor) <= _ply_index(last) and anchor[0] == last[0]

    def _comments_into_variation(
        self, state: _ParseState, reopens_current: bool, preview_tokens: list[Token]
    ) -> list[str]:
        """Os comentarios depois do ultimo lance que passam a abrir a variante.

        So quando a variante reabre o lance em que o livro esta e nao abre com
        anotacao propria. Depois que a primeira variante irma abre, estes
        comentarios seguem colados ao lance pai, salvo transferencia explicita.

        Nao basta a variante nao continuar a linha: a que reancorava
        meio-lances atras levava consigo o comentario de um lance que ela nem
        discute, e ele chegava ao PGN pendurado noutro no.
        """
        if not reopens_current or self._variation_has_leading_annotation(preview_tokens):
            return []
        comments = state.moves[-1].comments_after
        transferred = comments[state.floor :]
        del comments[state.floor :]
        return transferred

    def _close_variation(self, state: _ParseState, token: Token) -> None:
        if not state.stack:
            if state.ignored_opens:
                # Fecha o `(` que `_open_variation` ignorou: ja avisado uma vez.
                state.ignored_opens -= 1
                return
            self._add_issue(
                "warning",
                UNBALANCED_PAREN,
                "Encontrado ')' sem variante aberta.",
                token,
            )
            return

        inner_comments = state.pending
        frame = state.leave()
        if not state.stack:
            self._use_line_locale(in_variation=False)
        variation = frame.variation
        variation.span = (variation.span[0], token.end_index)
        if not variation:
            self._absorb_empty_variation(frame.owner, variation, inner_comments, state.moves[-1].comments_after)
        self.validator.set_board(frame.board)
        self._desynchronized = False

    def _read_move_number(self, state: _ParseState, token: Token) -> int | None:
        """Um numero menor que o atual: a partida se retomando, ou citacao.

        Nesta ordem: a retomada e exigente (ver `_reprint_end`) e a citacao e o
        que resta, que continua sendo o caso comum.
        """
        if not self._is_backward_reference(state.moves, token):
            state.number = token
            return None
        reprint = self._reprint_end(state.tokens, state.index, state.moves)
        if reprint is not None:
            state.add_comment(self._keep_reprint(state.tokens, state.index, reprint), "TEXT")
            return reprint
        comment, end = self._collect_backward_reference_comment(state.tokens, state.index, state.moves)
        state.add_comment(comment, "TEXT")
        return end

    def _keep_reprint(self, tokens: list[Token], start_index: int, end: int) -> str:
        """A repeticao como comentario, com o alerta de que a partida segue dela.

        O texto fica porque ele costuma ser uma frase ("Posição depois de
        17.Ncd1", "O lance 3...Nc6 provém de Alapin"): jogar os lances de novo
        e que estava errado, nao imprimi-los. E a decisao aparece, que e a regra
        do parser -- nada que ele resolve sai calado (SPEC 0).
        """
        repeated = sum(1 for token in tokens[start_index:end] if token.type in MOVE_TOKEN_TYPES)
        return self._collect_as_comment(
            tokens,
            start_index,
            end,
            GAME_RESUMED,
            f"O livro reimprimiu {repeated} lance(s) que já estavam na linha; a partida segue daqui.",
        )

    def _read_text(self, state: _ParseState, token: Token) -> None:
        # `3. P5R, C4D; 4. C3A`: a pontuacao do livro entre lances nao e
        # comentario. Antes ela ia para o PGN como `{,}` e `{;}`.
        if not self._is_move_separator(state.tokens, state.index):
            state.add_comment(token.value.strip("{}").strip(), "TEXT")

    def _read_comment(self, state: _ParseState, token: Token) -> None:
        if comment_is_unclosed(token.value):
            self._add_issue("warning", UNCLOSED_BRACE, _unclosed_brace_message(token.value), token)
        state.add_comment(token.value.strip("{}").strip(), "COMMENT")

    def _read_diagram(self, state: _ParseState, token: Token) -> None:
        """Diagrama de fonte: posicao inicial antes do primeiro lance, conferencia depois.

        Fica no PGN como `{[#]}`, o marcador que todo programa le como "mostrar
        o tabuleiro aqui" -- menos quando o bloco nao forma posicao jogavel, e o
        tabuleiro deste ponto nao seria o dele (ver `_start_from_diagram`).

        Um diagrama que chega com outro ainda esperando nao o faz decidir: cada
        um procura sozinho onde confere, nos lances a frente.
        """
        self._warn_swapped_colors(token)
        placement = token.value
        at_start = not state.stack and not self.ast.moves
        if at_start and self._start_fen == chess.STARTING_FEN and placement != chess.STARTING_BOARD_FEN:
            self._start_from_diagram(state, token)
            return

        mark = state.add_mark(DIAGRAM_MARK_TEXT)

        actual = self.validator.board.board_fen()
        if actual == placement:
            where = self._diagram_moment(state)
            self._add_issue("info", DIAGRAM_CONFIRMED, f"Diagrama confere com a posição {where}.", token)
            return

        # O livro imprime o diagrama ao lado do lance que leva a ele, e a
        # extracao da pagina as vezes o poe **antes** desse lance no texto
        # (partida 25: o diagrama de 12.Qg4 vem logo depois de 11...fxe6).
        # A decisao espera o proximo lance desta mesma linha.
        differences = placement_differences(placement, actual)
        self._pending_diagrams.append(
            _PendingDiagram(token, state.moves, len(state.moves), self._diagram_moment(state), differences, mark)
        )

    def _settle_pending_diagrams(self, state: _ParseState, *, final: bool) -> None:
        """Cada diagrama que esperava: confere agora, espera mais, ou vira aviso.

        Vai na ordem do texto, entao dois que conferem no mesmo lance deixam os
        `[#]` nessa mesma ordem. `final` fecha todos de uma vez, no fim da
        partida -- o resultado e o ultimo token do texto. Antes dele cada um
        fecha por si, quando a linha dele acaba ou os `DIAGRAM_LOOKAHEAD_PLIES`
        passam (`_diagram_may_wait`).
        """
        waiting: list[_PendingDiagram] = []
        for pending in self._pending_diagrams:
            if state.moves is pending.line and self._diagram_matches_now(state, pending):
                self._move_diagram_mark(state, pending.mark)
                self._confirm_diagram_ahead(state, pending)
            elif not final and self._diagram_may_wait(state, pending):
                waiting.append(pending)
            else:
                self._warn_diagram_mismatch(pending)
        self._pending_diagrams = waiting

    def _diagram_matches_now(self, state: _ParseState, pending: _PendingDiagram) -> bool:
        """O tabuleiro de agora e o do diagrama, e ele andou desde que o diagrama entrou."""
        return len(state.moves) > pending.length and self.validator.board.board_fen() == pending.token.value

    def _diagram_may_wait(self, state: _ParseState, pending: _PendingDiagram) -> bool:
        """Ainda ha lance na linha do diagrama que pode conferir com ele."""
        if state.moves is not pending.line:
            # Uma variante abriu; a linha do diagrama continua depois dela.
            return any(frame.moves is pending.line for frame in state.stack)
        return len(state.moves) - pending.length < DIAGRAM_LOOKAHEAD_PLIES

    def _confirm_diagram_ahead(self, state: _ParseState, pending: _PendingDiagram) -> None:
        played = len(state.moves) - pending.length
        self._add_issue(
            "info",
            DIAGRAM_CONFIRMED,
            f"Diagrama confere com a posição {self._diagram_moment(state)} "
            f"(no texto ele aparece {played} meio-lance(s) antes).",
            pending.token,
        )

    def _warn_diagram_mismatch(self, pending: _PendingDiagram) -> None:
        differences = pending.differences
        self._add_issue(
            "warning",
            DIAGRAM_MISMATCH,
            f"O diagrama não confere com a posição {pending.moment} "
            f"({len(differences)} casa(s)): {_squares_summary(differences)}. Confira os lances até aqui -- "
            "prosa lida como lance também desloca a partida -- ou o próprio diagrama.",
            pending.token,
        )

    def _warn_swapped_colors(self, token: Token) -> None:
        """Letras que contradizem a cor da casa: o bloco e suspeito, a posicao nao muda.

        A caixa da letra so diz a cor da casa, e a casa a peca ja ocupa: trocada,
        ela nao muda peca nenhuma. Mexer na posicao por causa disto seria adivinhar;
        o aviso diz onde olhar e deixa a posicao como o bloco a escreveu.
        """
        squares = token.diagram_color_mismatches
        if not squares:
            return
        self._add_issue(
            "warning",
            DIAGRAM_COLORS_SWAPPED,
            f"As casas claras e escuras do diagrama vieram trocadas ({len(squares)} casa(s)): "
            f"{_squares_summary(squares)}. Sinal de bloco colado torto ou de outra fonte de diagrama; "
            "a posição foi lida como está.",
            token,
        )

    def _move_diagram_mark(self, state: _ParseState, mark: tuple[list[str], int]) -> None:
        """Leva o `[#]` para depois do lance cuja posicao o diagrama mostra.

        No PGN, `{[#]}` e "mostre o tabuleiro aqui"; deixado onde o texto o
        trouxe, o programa de xadrez mostraria a posicao de lances antes.

        Tirar um `[#]` do meio da lista desloca o que vem depois dele, e o
        `[#]` de outro diagrama ainda esperando pode ser um desses: o indice
        guardado por ele e corrigido aqui, senao o proximo a conferir apagaria
        o comentario errado.
        """
        target, index = mark
        if index < len(target) and target[index] == DIAGRAM_MARK_TEXT:
            del target[index]
        elif DIAGRAM_MARK_TEXT in target:
            index = target.index(DIAGRAM_MARK_TEXT)
            del target[index]
        else:
            return  # foi parar dentro de uma variante; fica onde esta
        for pending in self._pending_diagrams:
            marked, position = pending.mark
            if marked is target and position > index:
                pending.mark = (target, position - 1)
        state.add_mark(DIAGRAM_MARK_TEXT)

    def _start_from_diagram(self, state: _ParseState, token: Token) -> None:
        number = self._first_move_number_after(state.tokens, state.index)
        white_to_move, fullmove = (True, 1) if number is None else (not number[1], number[0])
        fen = start_fen_from_placement(token.value, white_to_move, fullmove)
        board = chess.Board(fen)
        if not board.is_valid():
            # Sem posicao jogavel nao ha o que o `[#]` possa mostrar: o
            # tabuleiro daqui e a posicao inicial padrao, nao a do bloco. A
            # posicao do bloco vai para o PGN escrita por extenso, para o que
            # estava na pagina nao se perder.
            state.add_mark(f"{UNPLAYABLE_DIAGRAM_PREFIX}{token.value}")
            self._add_issue(
                "warning",
                DIAGRAM_INVALID,
                "O diagrama não é uma posição jogável (falta rei, ou o rei de quem não joga está em xeque); "
                "a partida continua da posição inicial e o bloco vira comentário de texto no PGN.",
                token,
            )
            return
        state.add_mark(DIAGRAM_MARK_TEXT)
        self.validator.set_board_fen(fen)
        self.ast.start_fen = fen
        # A partida passa a comecar aqui: um segundo diagrama antes do primeiro
        # lance e conferencia desta posicao, e nao outra posicao inicial.
        self._start_fen = fen
        side = "brancas" if white_to_move else "pretas"
        origin = "" if number is not None else " (nenhum número de lance depois dele; supondo brancas no lance 1)"
        self._add_issue(
            "info",
            DIAGRAM_START,
            f"Posição inicial lida do diagrama: jogam as {side}, lance {fullmove}{origin}.",
            token,
        )
        self._warn_deduced_castling(deduced_castling(token.value), token)

    def _warn_deduced_castling(self, rights: str, token: Token) -> None:
        """A partida parte de um diagrama e o roque dele foi deduzido: o aviso diz quais.

        O direito saiu de rei e torre nas casas de origem, que e tudo o que um
        diagrama permite supor. A suposicao erra sempre que uma das duas pecas
        andou e voltou antes da pagina, e um roque a mais no PGN e lance que a
        partida nao tinha. Sem direito deduzido, sem aviso.

        Serve aos dois diagramas, porque a deducao e a mesma nos dois: o de
        fonte, que traz as letras de `font_diagram.deduced_castling` e aponta o
        aviso para o proprio bloco; e o lido de PDF, que as traz do campo de
        roque da `[FEN]` do cabecalho, onde `infer_castling_rights` as pos, e
        aponta para o comeco da partida, porque o bloco nao esta no movetext.
        """
        if not rights or rights == "-":
            return
        spelled = ", ".join(CASTLING_LABELS[letter] for letter in rights)
        self._add_issue(
            "warning",
            DIAGRAM_CASTLING_DEDUCED,
            f"Roque deduzido do diagrama ({rights}): {spelled}. O bloco não diz quem ainda pode "
            "fazer roque; o direito foi dado a quem tem rei e torre nas casas de origem, e pode "
            "estar errado -- basta uma dessas peças ter saído e voltado antes da página. Confira "
            "no livro e corrija a FEN.",
            token,
        )

    def _deduce_start_side(self, tokens: list[Token]) -> None:
        """A vez de jogar da FEN inicial foi adivinhada: o comeco do livro diz qual era.

        O reconhecimento de um diagrama que nao acha quem joga supoe as brancas e marca o
        bloco (`[DiagramOCRSide "default"]`). Quando a pagina seguia com `12...Nd5`, o lance
        era ilegal para as brancas, nao era reconhecido e levava os seguintes com ele. A troca
        acontece em 28 das 61 leituras supostas do Hansen e em 345 das 697 do Stonewall.

        A escolha e entre a posicao como esta, ela com a vez trocada e, quando o livro imprime
        um numero da outra cor, ela com a vez **e** o numero do livro -- numero e vez andam
        juntos porque sao a mesma evidencia, e separa-los deixaria a FEN dizendo lance 1 onde
        o livro diz 12. Ganha a que joga mais lances do comeco do livro (`_start_side_key`);
        a vez deduzida tem de jogar ao menos um.

        Erra quando o livro, em vez de continuar do diagrama, repete ali os lances que levaram
        a ele (`3...Nf6 4.Bg2 d5` sob o diagrama que ja os mostra jogados) ou oferece uma
        alternativa ao lance que o diagrama ja mostra jogado (`12.Qa4 e5?? ... 12...Nxb5`, que
        continua tao legal quanto a partida). No primeiro caso nenhum lance repetido e legal
        para a cor que a numeracao aponta e a posicao fica como esta; o segundo e legal dos
        dois lados e sai no aviso, para a pessoa conferir na pagina.
        """
        preview = self._collect_variant_preview_tokens(tokens, 0)
        decided = next((token for token in preview if token.type in MOVE_TOKEN_TYPES), None)
        if decided is None:
            return
        board = self.validator.board
        best, best_key = None, self._start_side_key(board, preview)
        for candidate in self._other_side_starts(board, preview):
            key = self._start_side_key(candidate, preview)
            if key > best_key and key[0] > 0:
                best, best_key = candidate, key
        if best is None:
            return

        # O aviso conta o que a leitura dizia, e `set_board_fen` reescreve este mesmo
        # tabuleiro: o aviso sai antes de a troca apagar a vez adivinhada.
        self._warn_deduced_side(decided, board, best)
        fen = best.fen()
        self.validator.set_board_fen(fen)
        self.ast.start_fen = fen
        self._start_fen = fen

    def _start_side_key(self, board: chess.Board, preview: list[Token]) -> tuple[int, int]:
        """Quanto o comeco do livro combina com esta posicao inicial: lances legais na frente.

        A pontuacao de `_score_variant_candidate` compara ancoras **da mesma partida**; entre
        duas posicoes iniciais o numero impresso, que pode errar por muito, nao pode passar na
        frente dos lances. `11.e5 Nd7 12.Bxh7+ ...` sob um diagrama de brancas (pagina 30
        do Hansen) joga sete lances pagando quatro numeros tortos; com a vez trocada joga um so
        e paga um -- pontuava melhor e virava uma troca errada. Quantos lances do livro a
        posicao joga decide, e a pontuacao desempata.
        """
        score, legal_san_count = self._score_variant_candidate(board.fen(), preview)
        return (legal_san_count, score)

    def _other_side_starts(self, board: chess.Board, preview: list[Token]) -> Iterator[chess.Board]:
        """A posicao inicial com a vez trocada, e tambem com o numero de lance que o livro imprime.

        Nada e oferecido se a vez trocada nao formar posicao jogavel. Um diagrama que chegou
        aqui com `side_source == "default"` sempre forma (o reconhecimento so adivinha quando
        as duas vezes sao legais), mas um `[DiagramOCRSide]` escrito a mao nao promete nada.
        """
        flipped = board.copy(stack=False)
        flipped.turn = not board.turn
        if not flipped.is_valid():
            return
        yield flipped
        numbered = self._renumbered_start(flipped, preview)
        if numbered is not None:
            yield numbered

    def _adopt_printed_start_number(self, tokens: list[Token]) -> None:
        """A partida que parte de um diagrama comeca no numero de lance que o livro imprime.

        O numero da FEN de um diagrama nao e o do livro: sai de `1`, ou da legenda quando ela
        traz um lance desta mesma vez (`chess_diagram_ocr.semantics.infer_side_to_move`). O
        livro imprime o numero de verdade no primeiro lance depois do diagrama, e e dele que a
        partida passa a partir -- `13...Ba6` sob o diagrama faz a FEN dizer lance 13.

        Numerar a partida como o livro nao e enfeite. A numeracao da partida e o que distingue
        um trecho citado ("compare com 9.Nf3") de uma continuacao (`_is_backward_reference`):
        parada no lance 1 enquanto o livro esta no 13, a partida lia as citacoes seguintes como
        continuacao e os lances delas vinham ilegais. A troca da vez da Fase 44 ja carregava o
        numero junto, mas so quando a vez tinha sido adivinhada; lida a vez na pagina, a
        partida ficava no lance 1.

        A vez manda: `13...` so e adotado se forem as pretas a jogar. Vez e numero impresso que
        se contradizem sao dois sinais de coisas diferentes, e so o numero muda aqui.

        A posicao inicial padrao fica de fora: ali o lance 1 nao e chute nenhum, e o numero
        impresso ao lado dela e de outra coisa -- no *Stonewall* e um numero de linha de
        sumario, ao lado de um diagrama lido como tabuleiro intocado. Deixa-la de fora tambem
        e o que mantem `self._start_fen` dizendo "ninguem declarou posicao inicial", que e como
        um diagrama de fonte no texto ainda a assume (`_start_from_diagram`).
        """
        if self._start_fen == chess.STARTING_FEN:
            return
        renumbered = self._renumbered_start(self.validator.board, self._collect_variant_preview_tokens(tokens, 0))
        if renumbered is None:
            return
        fen = renumbered.fen()
        self.validator.set_board_fen(fen)
        self.ast.start_fen = fen
        self._start_fen = fen

    def _renumbered_start(self, board: chess.Board, preview: list[Token]) -> chess.Board | None:
        """`board` com o numero de lance que o livro imprime; None se nao ha numero a adotar.

        Nao ha quando o livro nao imprime numero nenhum antes do primeiro lance, quando o
        numero impresso e de outra vez (`13...` sobre uma posicao de brancas) e quando ele ja e
        o do tabuleiro.
        """
        printed = self._printed_start_number(preview)
        if printed is None:
            return None
        number, is_black = printed
        if is_black != (board.turn == chess.BLACK) or number == board.fullmove_number:
            return None
        renumbered = board.copy(stack=False)
        renumbered.fullmove_number = number
        return renumbered

    def _printed_start_number(self, preview: list[Token]) -> tuple[int, bool] | None:
        """O numero impresso antes do primeiro lance da previa: `(numero, vez das pretas?)`."""
        printed: tuple[int, bool] | None = None
        for token in preview:
            if token.type in MOVE_TOKEN_TYPES:
                return printed
            if token.type == "MOVE_NUMBER":
                printed = self._parse_move_number_value(token.value)
        return None

    def _warn_deduced_side(self, decided: Token, before: chess.Board, after: chess.Board) -> None:
        """O aviso da troca: o lance que decidiu, a vez nova e a que a leitura tinha posto.

        O numero do lance sai do tabuleiro, nunca remontado como se fosse citacao do livro: a
        troca pela legalidade acontece sem numero impresso nenhum, e um `1...` inventado no
        aviso mandaria a pessoa procurar na pagina um texto que nao esta la.
        """
        guessed = "brancas" if before.turn == chess.WHITE else "pretas"
        side = "brancas" if after.turn == chess.WHITE else "pretas"
        renumbered = (
            f", e o lance passou de {before.fullmove_number} a {after.fullmove_number}"
            if after.fullmove_number != before.fullmove_number
            else f", no lance {after.fullmove_number}"
        )
        self._add_issue(
            "warning",
            DIAGRAM_SIDE_DEDUCED,
            f"Vez de jogar deduzida do primeiro lance ('{decided.value}'): jogam as {side}{renumbered}. "
            f"O diagrama não diz de quem é a vez e a leitura supôs as {guessed}; o começo do livro diz "
            "outra. Erra se o livro, em vez de continuar do diagrama, repetir os lances que levaram a "
            "ele ou oferecer uma alternativa ao lance que o diagrama já mostra jogado. Confira na "
            "página e corrija a FEN.",
            decided,
        )

    def _first_move_number_after(self, tokens: list[Token], index: int) -> tuple[int, bool] | None:
        """O numero do primeiro lance depois do diagrama: diz de quem e a vez."""
        for token in itertools.islice(tokens, index + 1, None):
            if token.type == "MOVE_NUMBER":
                return self._parse_move_number_value(token.value)
            if token.type in {"SAN_MOVE", "DIAGRAM"}:
                return None
        return None

    def _diagram_moment(self, state: _ParseState) -> str:
        if not state.moves:
            return "inicial" if not state.stack else "do início da variante"
        board = self.validator.board
        move = state.moves[-1]
        if board.turn == chess.WHITE:
            label = f"{board.fullmove_number - 1}...{move.display_san}"
        else:
            label = f"{board.fullmove_number}.{move.display_san}"
        return f"depois de {label}"

    def _read_nag(self, state: _ParseState, token: Token) -> None:
        if state.moves:
            last = state.moves[-1]
            last.nags.append(token.value)
            last.nag_end = max(last.nag_end, token.end_index)
            return
        # Sem lance antes dele nao ha a quem o simbolo pertencer; antes ele era
        # descartado (N-12). Fica como comentario, e o painel avisa.
        _append_comment(state.pending, token.value, "COMMENT")
        self._add_issue(
            "warning",
            DANGLING_NAG,
            f"'{token.value}' não tem lance antes dele; ficou como comentário.",
            token,
        )

    def _read_result(self, state: _ParseState, token: Token) -> None:
        self.ast.result = token.value

    def _read_candidate(self, state: _ParseState, token: Token) -> None:
        # Candidato solto no meio da prosa, ou silenciado pelo usuario: segue
        # como texto, sem virar alerta.
        if not token.in_notation_context or token.value in self._ignored_tokens or self._is_a_word_after_all(token):
            state.add_comment(token.value.strip(), "TEXT")
        else:
            self._read_move(state, token)

    def _is_a_word_after_all(self, token: Token) -> bool:
        """O `Tal` de `1. Tal`: tem a forma de Ta1 mal lido, mas aqui nao e lance."""
        return MISREAD_RANK_WORD_RE.fullmatch(token.value) is not None and not self.resolver.resolve(
            token.value, self.validator.board, fuzzy=False
        )

    def _read_move(self, state: _ParseState, token: Token) -> None:
        if state.number is None and self._is_cited_move(state.tokens, state.index):
            state.add_comment(token.value.strip(), "TEXT")
            self._add_issue(
                "info",
                CITED_MOVE,
                f"'{token.value}' foi mantido no comentário: a frase o cita (ameaça, ideia), "
                "não é um lance jogado. Se for, ponha o número do lance na frente.",
                token,
            )
            return

        if state.number is not None:
            self._check_move_number(state.number, state.tokens, state.index)
        self._open_lines = [state.moves, *(frame.moves for frame in state.stack)]
        contextual_san = self._contextual_san_alternative(token, state.tokens, state.index)
        state.add_move(self._build_move_node(token, state.number, contextual_san, (state.tokens, state.index)))

    def _read_null_move(self, state: _ParseState, token: Token) -> None:
        state.add_move(self._build_null_move_node(token, state.number))

    _HANDLERS: ClassVar[dict[str, Callable[[TolerantParser, _ParseState, Token], int | None]]] = {
        "VARIANT_OPEN": _open_variation,
        "VARIANT_CLOSE": _close_variation,
        "MOVE_NUMBER": _read_move_number,
        "TEXT": _read_text,
        "COMMENT": _read_comment,
        "NAG": _read_nag,
        "RESULT": _read_result,
        "SAN_MOVE": _read_move,
        "MOVE_CANDIDATE": _read_candidate,
        "NULL_MOVE": _read_null_move,
        "DIAGRAM": _read_diagram,
    }

    def _absorb_empty_variation(
        self,
        owner: MoveNode,
        variation: Variation,
        inner_comments: list[str],
        target: list[str],
    ) -> None:
        """Parenteses sem lance: o texto de dentro vira comentario do lance de antes (R-209).

        Antes `1. e4 (just a remark) e5` perdia o "(just a remark)" inteiro: a
        variante vazia nao renderiza, e a prosa dela morria com ela.
        """
        owner.variations.remove(variation)
        start, end = variation.span
        body = " ".join(str(part) if not isinstance(part, _TextRun) else part.text() for part in inner_comments).strip()
        if body:
            target.append(f"({body})")
        self._add_issue(
            "info",
            EMPTY_VARIATION,
            "Parênteses sem lance nenhum: o texto deles ficou como comentário.",
            Token(type="TEXT", value=f"({body})", start_index=start, end_index=end),
        )

    def _flag_unclosed_variations(self, stack: list[Frame]) -> None:
        """`(` sem `)` ate o fim do texto: a variante foi fechada aqui, e o painel diz onde abriu."""
        for frame in stack:
            start = frame.variation.span[0]
            self._add_issue(
                "error",
                UNCLOSED_VARIATION,
                "Variante aberta com '(' e nunca fechada; foi fechada no fim do texto.",
                Token(type="VARIANT_OPEN", value="(", start_index=start, end_index=start + 1),
            )

    def _start_position(self) -> str:
        """A posicao que a partida afirma, ou `""` quando ela parte da inicial implicita.

        `ast.headers` ainda esta vazia aqui: quem a preenche e `parse_worker.analyze_segment`,
        depois do parse. A posicao do cabecalho chega como o parametro `start_fen`, e a do
        diagrama lido no meio do texto fica em `ast.start_fen`.
        """
        if self.ast.start_fen:
            return self.ast.start_fen
        return "" if self._start_fen == chess.STARTING_FEN else self._start_fen

    def _keep_unclaimed_comments(self, state: _ParseState) -> None:
        """A prosa que nenhum lance reclamou, numa POSICAO sem lance nenhum.

        `_ParseState.pending` guarda o que vem antes do primeiro lance, e `add_move` o
        entrega ao primeiro lance que aparece. Sem lance nenhum nao havia quem recebesse, e
        a prosa morria aqui: a posicao de um diagrama ia ao PGN com `[FEN]` e `*`, sem a
        legenda que era a unica coisa que ela dizia (116 legendas nos quatro livros).

        Tres condicoes, e cada uma barra um caso medido:

        - `ast.moves` vazia. Havendo lances, um `pending` que sobrou veio de variante aberta
          e nunca fechada e pertence ao FIM da partida; `ast.comments` o poria no comeco.
        - uma posicao (`_start_position`). Sem `[FEN]` o trecho e prosa -- titulo de
          capitulo, marcador de pagina --, e guardar a prosa dele levava o livro inteiro ao
          PGN: medido nos quatro livros, +149 KB de prosa em 213 partidas, nenhuma delas
          uma posicao. A decisao do dono e exportar a POSICAO com a legenda dela.
        - algo em `pending`. O bloco de diagrama sem legenda nenhuma sai como ja saia.
        """
        if self.ast.moves or not state.pending or not self._start_position():
            return
        self.ast.comments.extend(state.pending)
        state.pending = []

    def _flag_prose_without_moves(self, tokens: list[Token]) -> None:
        """Trecho so de prosa: nada vai para o PGN, e isso precisa ser dito (R-209)."""
        if self.ast.moves:
            return
        if self._start_position():
            # Uma posicao e partida: `[FEN]`, `[SetUp "1"]`, a legenda em `ast.comments` e
            # `*` vao ao arquivo (Fase 57). Nada se perde, logo nao ha perda a avisar.
            return
        prose = [token for token in tokens if token.type in {"TEXT", "COMMENT"} and token.value.strip("{} ")]
        if not prose:
            return
        self._add_issue(
            "info",
            PROSE_WITHOUT_MOVES,
            "Trecho sem nenhum lance: o texto fica no editor, mas não há partida para exportar.",
            Token(type="TEXT", value="", start_index=prose[0].start_index, end_index=prose[-1].end_index),
        )

    def _finish_comments(self, moves: list[MoveNode]) -> None:
        """Junta, uma vez so, a prosa acumulada em `_TextRun` (ver `_append_comment`)."""
        lists = [self.ast.comments]
        for move in iter_moves(moves):
            lists.extend((move.comments_before, move.comments_after))
        for comments in lists:
            for position, comment in enumerate(comments):
                if isinstance(comment, _TextRun):
                    comments[position] = comment.text()

    def _flag_invalid_characters(self, tokens: list[Token]) -> None:
        """U+FFFD no texto e um caractere que nao era texto ao entrar (R-107)."""
        for token in tokens:
            if REPLACEMENT_CHARACTER in token.value:
                self._add_issue(
                    "warning",
                    INVALID_CHARACTER,
                    "Caractere inválido trocado por '�' ao entrar no editor; confira o original.",
                    token,
                )
