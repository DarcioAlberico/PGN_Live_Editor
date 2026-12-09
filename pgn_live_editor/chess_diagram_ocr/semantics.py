"""Lado a jogar e direitos de roque: o que a posição responde sozinha (S-17).

A S-16 resolve os livros que declaram de quem é a vez. Medido, são **3 dos 27** do acervo:
12 não têm camada de texto nenhuma e 12 têm texto sem declarar o lado. Para os outros 24 a
única fonte que resta é a própria posição -- e ela responde com mais frequência do que
parece, porque uma regra do xadrez é decisiva aqui: *o lado que não está na vez não pode
estar em xeque*.

Então um diagrama que sai ilegal com `w` e legal com `b` não é um erro de leitura: é a vez
das pretas, e o palpite padrão é que estava errado. É a assinatura dos 51 rótulos
`OPPOSITE_CHECK` que a Fase 1 corrigiu à mão no `labels.csv`.

A cascata, com a fonte sempre registrada -- `[SideToMoveSource]` no PGN existe para que
"pretas jogam" possa ser conferido, e não só acreditado:

    1. texto (S-16)      declaração da legenda
    2. lance da legenda  `64...Kd7?` legal nesta posição: as pretas jogam o lance 64
    3. legalidade (S-17) prova pela posição
    4. impossível        nenhuma vez é legal (os dois reis em xeque): a leitura errou (O-08)
    5. padrão            brancas, e assumido como tal

A heurística de "quem tem ameaça costuma ser quem joga" fica de fora: precisa de motor, é
da S-33, e um palpite de motor registrado como inferência valeria menos que o padrão
honesto.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, cast

import chess

from .fen_utils import check_position

if TYPE_CHECKING:
    from .pdf_text import DiagramContext

logger = logging.getLogger(__name__)

SideSource = Literal[
    "text",
    "symbol",
    "question",
    "text-page-scope",
    "caption-move",
    "legality",
    "database",
    "manual",
    "impossible",
    "default",
]

RecordedSideSource = SideSource | Literal["moves"]
"""Tudo que o `side_source` de um registro pode dizer, e portanto tudo que a fila pode mostrar.

`moves` fica fora da `SideSource` de propósito -- aquele vocabulário é o da leitura do PDF, e
esta vez veio de a partida do livro chegar à colocação de peças do diagrama
(`provenance.SIDE_SOURCE_MOVES`). Mas ela precisa de rótulo como as outras, e medido nos
quatro livros de teste é o valor mais comum da fila: 105 dos 126 registros do Hansen.
"""

_SOURCE_LABELS: dict[RecordedSideSource, str] = {
    "text": "declarado no texto do PDF",
    "symbol": "pergunta de exercício na legenda (□ 1.? / ■ 1...?)",
    "question": "da pergunta do livro",
    "text-page-scope": "declarado no cabeçalho da página",
    "caption-move": "lance numerado da legenda, legal nesta posição",
    "legality": "deduzido da legalidade da posição",
    "database": "da partida que a base casou",
    "manual": "declarado à mão na galeria",
    "moves": "confirmado pelos lances da partida do livro",
    "impossible": "nenhuma das vezes é legal: a posição lida é impossível",
    "default": "assumido (nada no PDF diz de quem é a vez)",
}


_TEXT_SOURCES: frozenset[str] = frozenset({"text", "symbol", "question", "text-page-scope"})
"""As procedências que vêm do texto do PDF. A cascata as trata igual -- o que muda é só o
que fica registrado.

Tem de listar **toda** a `pdf_text.SideOrigin`: a origem que falta aqui não deixa de decidir
a vez, ela sai registrada como `text` e o registro passa a mentir de onde a vez veio. Foi o
que a Fase 45 custou ao acrescentar a pergunta (`question`) só de um lado -- e o que o teste
`test_every_declared_origin_keeps_its_own_name` impede de voltar a acontecer."""


def side_source_label(source: str) -> str:
    """O rótulo em português desta procedência, para quem lê a fila e o diálogo de revisão.

    O vocabulário tem um lugar só, que é este, e quem o mostra chama esta função em vez de
    repetir as palavras. O que a tag `[DiagramOCRSide]` escreve no texto continua sendo o
    valor cru, que é dado e não frase.

    Procedência que não está no vocabulário sai como ela está escrita: registro gravado por
    uma versão anterior, ou campo que alguém editou à mão, aparece na fila do mesmo jeito.
    Traduzir o que não se conhece seria inventar, e esconder a linha seria pior.
    """
    return _SOURCE_LABELS.get(cast("RecordedSideSource", source), source)


@dataclass(frozen=True)
class SideToMove:
    """De quem é a vez, de onde saiu essa resposta e o quanto ela vale."""

    color: chess.Color
    source: SideSource
    reason: str = ""

    conflicting: bool = False
    """Texto e posição discordaram. A posição venceu, mas isto vai para revisão.

    Não é preciosismo: a discordância significa que ou o OCR leu uma peça errada, ou a
    legenda foi associada ao diagrama vizinho. Nos dois casos há algo para um humano olhar,
    e nos dois casos o que sai é uma FEN legal -- só não necessariamente a certa.
    """

    fullmove: int = 1
    """Número do lance da legenda, quando ele é desta vez. A FEN não admite lance zero."""

    @property
    def is_assumed(self) -> bool:
        return self.source == "default"

    @property
    def label(self) -> str:
        return "brancas" if self.color == chess.WHITE else "pretas"

    @property
    def source_label(self) -> str:
        return side_source_label(self.source)


@dataclass(frozen=True)
class CaptionMove:
    """O primeiro lance numerado de uma legenda: `64...Kd7?` é o lance 64 das pretas, `Kd7`."""

    number: int
    color: chess.Color
    san: str

    @property
    def text(self) -> str:
        return f"{self.number}{'.' if self.color == chess.WHITE else '...'}{self.san}"


_NUMBERED_MOVE = re.compile(
    r"(?<![\w.])(\d{1,3})\s*(\.\.\.|…|\.)\s*"
    r"([KQRBN]?[a-h]?[1-8]?x?[a-h][1-8](?:=?[QRBN])?|O-O(?:-O)?|0-0(?:-0)?)(?![\w-])"
)
"""`N.` é lance das brancas, `N...` (ou `N…`) das pretas. Só SAN inglês: a letra `R` é rei em
português, espanhol, francês e italiano e torre em inglês, e o OCR não sabe o idioma do livro."""


def parse_caption_move(text: str) -> CaptionMove | None:
    """O primeiro lance numerado de `text`, ou `None`. Não confere legalidade."""
    match = _NUMBERED_MOVE.search(text)
    if match is None:
        return None
    color = chess.WHITE if match.group(2) == "." else chess.BLACK
    return CaptionMove(number=int(match.group(1)), color=color, san=match.group(3))


def board_placement(fen: str) -> str:
    """Só o campo de peças da FEN, aceitando tanto `8/8/...` quanto a FEN completa."""
    return str(fen).strip().split(" ")[0]


def infer_side_to_move(placement: str, context: DiagramContext | None = None) -> SideToMove:
    """Cascata texto → lance da legenda → legalidade → impossível → padrão. Nunca devolve `None`.

    A ordem não é hierarquia de confiança, é ordem de aplicação. O texto e o lance da
    legenda respondem primeiro por serem as únicas fontes capazes de dizer o lado numa
    posição em que as duas vezes são legais -- que é a maioria. Mas se eles levarem a uma
    posição ilegal e a outra vez for legal, quem manda é a legalidade: emitir FEN que se sabe
    ilegal seria pior de todos os jeitos, e é justamente o que o gate da S-15 rejeitaria.

    O lance da legenda só vale se for legal com a vez que a numeração dá: `64...Kd7?` sob um
    diagrama em que o rei preto pode ir a d7 é a vez das pretas no lance 64. Medido no `Modern
    Endgame Manual` vol. 6, a legenda abre assim em 2 de cada 3 diagramas.
    """
    placement = board_placement(placement)
    proven = _turn_proven_by_legality(placement)
    move = _legal_caption_move(placement, context)

    declared: chess.Color | None = None
    if context is not None and context.side_to_move is not None:
        declared, source, evidence = context.side_to_move, _declared_source(context), context.side_to_move_evidence
    elif move is not None:
        declared, source, evidence = move.color, "caption-move", move.text

    if declared is not None:
        if proven is None or proven == declared:
            reason = f"{_SOURCE_LABELS[source]}: {evidence!r}" if evidence else _SOURCE_LABELS[source]
            fullmove = move.number if move is not None and move.color == declared else 1
            return SideToMove(color=declared, source=source, reason=reason, fullmove=fullmove)

        logger.info(
            "texto diz %s mas a posição só é legal com %s; a legalidade decide",
            "brancas" if declared == chess.WHITE else "pretas",
            "brancas" if proven == chess.WHITE else "pretas",
        )
        return SideToMove(
            color=proven,
            source="legality",
            reason="o texto do PDF dizia o contrário, mas a posição só fecha assim",
            conflicting=True,
            fullmove=move.number if move is not None and move.color == proven else 1,
        )

    if proven is not None:
        return SideToMove(
            color=proven,
            source="legality",
            reason="o lado que não joga não pode estar em xeque",
        )

    # Os dois reis em xeque nao e falta de evidencia sobre a vez: e a prova de que a leitura
    # errou (O-08). O FEN precisa de uma vez, mas a fonte diz que nenhuma serve.
    if check_position(_with_turn(placement, chess.WHITE)).impossible:
        return SideToMove(color=chess.WHITE, source="impossible", reason=_SOURCE_LABELS["impossible"])

    return SideToMove(color=chess.WHITE, source="default", reason="nada no PDF diz de quem é a vez")


def _legal_caption_move(placement: str, context: DiagramContext | None) -> CaptionMove | None:
    """O lance da legenda, se ele for legal com a vez que a numeração dá."""
    move = context.caption_move if context is not None else None
    if move is None:
        return None
    turn = "w" if move.color == chess.WHITE else "b"
    try:
        chess.Board(f"{placement} {turn} {infer_castling_rights(placement)} - 0 1").parse_san(move.san)
    except ValueError:
        return None
    return move


def _declared_source(context: DiagramContext | None) -> SideSource:
    """Qual fonte textual declarou: a frase da legenda, o símbolo do exercício, a pergunta
    impressa ao lado do diagrama ou o cabeçalho da página (`_TEXT_SOURCES`)."""
    origin = getattr(context, "side_to_move_origin", None)
    return origin if origin in _TEXT_SOURCES else "text"  # type: ignore[return-value]


def _turn_proven_by_legality(placement: str) -> chess.Color | None:
    """A vez que a posição impõe, quando só uma das duas é legal. `None` se ambas são.

    `None` também quando nenhuma das duas fecha: aí o problema não é o lado a jogar, é a
    leitura -- e inventar uma vez para uma posição impossível não ajudaria ninguém.
    """
    legal = [turn for turn in (chess.WHITE, chess.BLACK) if check_position(_with_turn(placement, turn)).is_legal]
    if len(legal) != 1:
        return None
    return legal[0]


def _with_turn(placement: str, turn: chess.Color) -> str:
    return f"{placement} {'w' if turn == chess.WHITE else 'b'} - - 0 1"


def infer_castling_rights(placement: str) -> str:
    """Direitos de roque compatíveis com onde as peças estão. `-` quando nenhum é possível.

    Conservador por natureza e por construção: a posição não diz se o rei já se moveu, só
    diz que ele *poderia* não ter se movido. Vale mesmo assim porque o erro tem lado -- num
    meio-jogo com o rei ainda em e1 e as torres nos cantos, `KQkq` é quase sempre certo, e
    num final onde isso seria falso a informação é irrelevante para a solução. Um `-` fixo,
    ao contrário, erraria em todas as posições iniciais de abertura.

    Registrado como `castling_source="inferred"`: derivado, nao lido. Entra no FEN com aviso,
    como o diagrama de fonte da Fase 42 -- ver `provenance.CastlingSource` para o que isso
    custa e o que economiza.
    """
    try:
        board = chess.Board(_with_turn(board_placement(placement), chess.WHITE))
    except (ValueError, AttributeError, TypeError):
        return "-"

    rights = ""
    for color, king_square, symbol in (
        (chess.WHITE, chess.E1, "KQ"),
        (chess.BLACK, chess.E8, "kq"),
    ):
        if board.piece_at(king_square) != chess.Piece(chess.KING, color):
            continue
        king_side, queen_side = (chess.H1, chess.A1) if color == chess.WHITE else (chess.H8, chess.A8)
        rook = chess.Piece(chess.ROOK, color)
        if board.piece_at(king_side) == rook:
            rights += symbol[0]
        if board.piece_at(queen_side) == rook:
            rights += symbol[1]
    return rights or "-"


def compose_fen(
    placement: str,
    side: SideToMove | chess.Color,
    *,
    castling: str = "-",
    fullmove: int = 1,
) -> str:
    """FEN completa a partir do campo de peças e do lado a jogar decidido.

    Substitui o `f"{fen} w - - 0 1"` espalhado pelo pipeline, que era o ponto exato onde a
    informação de lado a jogar se perdia (`fen_utils._normalize_fen`).

    O roque so entra quando quem chama o passa, e quem o passa e `service.RecognizedDiagram`:
    o inferido pela posicao vai no FEN, com aviso (`provenance.castling_deduced`).

    `fullmove` é o número do lance, que o diagrama de livro não carrega e a pessoa pode
    declarar na galeria (S-67). O padrão continua 1, que é o que o PGN tinha antes -- e
    valores abaixo de 1 viram 1, porque a FEN não admite lance zero e recusar a exportação
    inteira por causa de um campo digitado errado seria desproporcional.
    """
    placement = board_placement(placement)
    color = side.color if isinstance(side, SideToMove) else side
    return f"{placement} {'w' if color == chess.WHITE else 'b'} {castling} - 0 {max(1, int(fullmove))}"
