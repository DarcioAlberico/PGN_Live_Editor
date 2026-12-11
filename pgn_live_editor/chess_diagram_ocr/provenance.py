"""De onde saiu cada parte do FEN de um diagrama lido (R-504, SPEC v3 6.3), e a politica
que decide se ele precisa de olho humano (R-505, SPEC v3 6.4).

O servico monta um registro destes por diagrama e ele viaja sem reconstrucao ate o
projeto: o adaptador nao recompoe o FEN (O-03) e o `.plez` grava estes mesmos campos.
Sem numpy nem torch, para o editor ler e gravar o registro sem o extra do OCR.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal, cast

from .config import (
    ACCEPT_MIN_CONFIDENCE,
    MAX_ARMY_EXCESS,
    MAX_UNREADABLE_SQUARES,
    UNREADABLE_SQUARE_CONFIDENCE,
)
from .fen_utils import army_excess, check_position
from .record_fields import as_float, as_optional_float, as_sequence

SIDE_SOURCE_MANUAL = "manual"
"""A pessoa declarou a vez na revisao (`core/diagram_review.apply_manual_fen`)."""

SIDE_SOURCE_MOVES = "moves"
"""Os lances da propria partida levam a esta posicao, e a vez e a deles.

So a conversao de livro o escreve (`core/diagram_merge.apply_diagram_verdicts`), e por isso
nao esta no `semantics.SideSource`: aquele vocabulario e o da leitura do PDF, e este lado
nao foi lido de pagina nenhuma -- veio de a partida chegar a colocacao de pecas do diagrama.
"""

CONFIRMED_SOURCES: frozenset[str] = frozenset((SIDE_SOURCE_MANUAL, SIDE_SOURCE_MOVES))
"""As procedencias em que o FEN do registro nao e mais a leitura da maquina.

O que se mediu da leitura -- confianca, margem de orientacao, roque inferido, casas
reparadas -- descreve a leitura, e nao a posicao que a substituiu. Ver `review_reasons`.
"""

CastlingSource = Literal["text", "inferred", "none"]
"""`text`: o livro declarou o roque. `inferred`: so a posicao o permite. `none`: nenhum roque
cabe nesta posicao.

O inferido **entra** no FEN, com aviso (`castling_deduced`). O O-04 o deixava de fora "ate
alguem confirmar", e o preco disso era alto e certo: nos quatro livros de teste, 270 dos
roques que os livros jogam logo depois de um diagrama saiam ilegais, porque o `-` nega um
direito que a posicao sustenta. Deduzir erra na direcao oposta -- rei e torre em casa nao
provam que nenhum dos dois andou e voltou --, mas erra menos e erra onde se mede: dos 93
diagramas que a propria partida do livro confirma, a deducao acerta 91. E a mesma troca que
a Fase 42 fez no diagrama de fonte (`core/font_diagram.deduced_castling`)."""

_CASTLING_SOURCES: frozenset[str] = frozenset(("text", "inferred", "none"))


@dataclass(frozen=True)
class DiagramProvenance:
    """Um diagrama lido e a origem de cada decisao que levou ao FEN dele."""

    fen: str
    """O FEN canonico do servico, o unico. Quem precisa de lado ou pecas le daqui."""

    side_source: str
    """Procedencia da vez no vocabulario de `semantics.SideSource` ("text", "symbol" -- a pergunta
    de exercicio "□ 1.?" --, "caption-move", "legality", "impossible", "default"...), ou
    "manual" depois da revisao, ou "moves" depois de a partida confirmar a posicao. Vazia em
    registro antigo. So "default" e chute."""

    side_conflicting: bool
    """O texto disse um lado e a legalidade impos o outro."""

    castling: str
    """Os direitos de roque que a leitura sustenta, e que o `fen` dela leva.

    Depois de a revisao ou os lances substituirem o FEN (`CONFIRMED_SOURCES`) este campo
    descreve a leitura antiga, e nao o roque do `fen`: ver `castling_deduced`."""

    castling_source: CastlingSource

    repaired_squares: tuple[str, ...]
    """Casas que a decodificacao com restricoes trocou em relacao ao argmax ("e1", ...)."""

    square_confidence: Mapping[str, float]
    """Confianca da classe escolhida em cada uma das 64 casas, pelo nome da casa."""

    model_sha256: str
    """sha256 dos bytes do modelo que o torch carregou. Vazio quando o carregador nao diz."""

    model_arch: str

    orientation_margin: float | None
    """Confianca minima da orientacao escolhida menos a da descartada. Negativa quando uma
    regra (legalidade, peoes) escolheu a menos confiante (O-09). `None` quando nao houve
    escolha a medir: orientacao imposta, ou registro gravado antes da R-504."""

    detection_warnings: tuple[str, ...]
    """O que degradou a deteccao desta pagina, como a queda para o contorno (O-12)."""

    @property
    def placement(self) -> str:
        return self.fen.split()[0]

    @property
    def side_to_move(self) -> str:
        return self.fen.split()[1]

    def to_record(self) -> dict[str, object]:
        """Os campos no formato plano do registro de diagrama do projeto."""
        return {
            "fen": self.fen,
            "side_source": self.side_source,
            "side_conflicting": self.side_conflicting,
            "castling": self.castling,
            "castling_source": self.castling_source,
            "repaired_squares": list(self.repaired_squares),
            "square_confidence": dict(self.square_confidence),
            "model_sha256": self.model_sha256,
            "model_arch": self.model_arch,
            "orientation_margin": self.orientation_margin,
            "detection_warnings": list(self.detection_warnings),
        }

    @classmethod
    def from_record(cls, record: Mapping[str, object]) -> DiagramProvenance:
        """Le o registro plano. Campo ausente e registro gravado antes da R-504."""
        castling_source = str(record.get("castling_source", "none"))
        if castling_source not in _CASTLING_SOURCES:
            raise ValueError(f"Origem de roque desconhecida: {castling_source!r}")
        if "fen" not in record:
            # Sem FEN nao ha diagrama. `record_fen` devolveria um branco, que so adiaria a
            # falha: descartar o registro e politica da carga do `.plez`, nao deste leitor.
            raise KeyError("fen")
        confidences = record.get("square_confidence")
        if not isinstance(confidences, Mapping):
            confidences = {}
        return cls(
            fen=record_fen(record),
            side_source=str(record.get("side_source", "")),
            side_conflicting=bool(record.get("side_conflicting", False)),
            castling=str(record.get("castling", "-")),
            castling_source=cast(CastlingSource, castling_source),
            repaired_squares=tuple(str(square) for square in as_sequence(record.get("repaired_squares"))),
            # A casa continua listada mesmo com a confianca ilegivel: ela foi lida.
            square_confidence={str(square): as_float(value) for square, value in confidences.items()},
            model_sha256=str(record.get("model_sha256", "")),
            model_arch=str(record.get("model_arch", "")),
            orientation_margin=as_optional_float(record.get("orientation_margin")),
            detection_warnings=tuple(str(warning) for warning in as_sequence(record.get("detection_warnings"))),
        )


_DIVIDED_HEAD = "Tabuleiro dividido: esta leitura e a parte "
_DIVIDED_TAIL = ", com as outras casas vazias."


def divided_board_warning(label: str) -> str:
    """O aviso que a parte de um tabuleiro dividido leva em `detection_warnings` (Fase 63).

    Mora aqui, e nao em `board_split`, porque quem o le de volta (`divided_board_part`, a
    ordem das partes no texto da pagina) e o nucleo do editor, que nao carrega o OpenCV.
    """
    return f"{_DIVIDED_HEAD}{label}{_DIVIDED_TAIL}"


def divided_board_part(warnings: object) -> str | None:
    """Que parte de um tabuleiro dividido este registro e ("da esquerda", "de cima"...), ou None."""
    for warning in as_sequence(warnings):
        text = str(warning)
        if text.startswith(_DIVIDED_HEAD) and text.endswith(_DIVIDED_TAIL):
            return text[len(_DIVIDED_HEAD) : -len(_DIVIDED_TAIL)]
    return None


def record_fen(record: Mapping[str, object]) -> str:
    """O FEN que este registro de diagrama representa, com o roque que a leitura deduziu.

    Um registro gravado antes desta fase tem o roque deduzido no campo `castling` e um `-` no
    campo de roque do `fen`: era o O-04, que deixava o direito fora do FEN. Os dois campos
    sempre estiveram ali, entao o FEN inteiro se remonta do proprio registro -- e e por isso
    que o projeto e o `.jsonl` que o dono ja tem ganham o direito sem uma segunda passada de
    OCR, que custa uma hora por livro.

    Uma resposta so para "que posicao e esta", porque sao nove os leitores do campo (o bloco
    do texto, a politica de revisao, a fila, o dialogo, a area de transferencia) e um FEN com
    roque no bloco e sem roque na galeria seria a mesma leitura dizendo duas coisas (R-504).

    Idempotente: leitura de hoje, que ja grava o roque no `fen`, e posicao que a pessoa ou os
    lances confirmaram passam por aqui sem mudar. Nunca levanta: o registro viaja em JSON e
    nada no caminho garante o tipo de um campo (R-903).
    """
    fen = str(record.get("fen", ""))
    castling = str(record.get("castling", "-"))
    if castling == "-" or not castling:
        return fen
    if not castling_deduced(
        castling_source=str(record.get("castling_source", "")),
        side_source=str(record.get("side_source", "")),
    ):
        return fen
    fields = fen.split(" ")
    if len(fields) != 6 or fields[2] != "-":
        return fen
    fields[2] = castling
    return " ".join(fields)


def castling_deduced(*, castling_source: str, side_source: str) -> bool:
    """O roque do FEN deste diagrama saiu da posicao, e ninguem o confirmou depois.

    A pergunta tem dois leitores e uma resposta so: a fila de revisao, que mostra "roque
    inferido" (`ReviewReason.CASTLING_INFERRED`), e o bloco do diagrama no texto, que leva a
    resposta ao parser em `[DiagramOCRCastling]` para o aviso sair na partida que parte dali
    (`core/diagram_text`). Duas copias dela divergiriam justamente no caso que importa: o
    diagrama revisado a mao, cujo `castling` e `castling_source` continuam descrevendo a
    leitura enquanto o `fen` ja e o da pessoa (`CONFIRMED_SOURCES`).

    Recebe os dois campos crus, e nao um `DiagramProvenance`, porque quem escreve o bloco le
    um registro em JSON que nada no caminho valida: montar a proveniencia ali levantaria num
    campo torto e levaria consigo a entrega de todas as paginas do PDF (R-903).
    """
    return castling_source == "inferred" and side_source not in CONFIRMED_SOURCES


class ReviewReason(StrEnum):
    """Por que um diagrama lido vai para a fila de revisao (SPEC v3 6.4)."""

    INVALID_READING = "INVALID_READING"
    LOW_CONFIDENCE = "LOW_CONFIDENCE"
    ILLEGAL = "ILLEGAL"
    MISSING_KING = "MISSING_KING"
    IMPOSSIBLE = "IMPOSSIBLE"
    AMBIGUOUS_ORIENTATION = "AMBIGUOUS_ORIENTATION"
    SIDE_UNKNOWN = "SIDE_UNKNOWN"
    SIDE_CONTRADICTED = "SIDE_CONTRADICTED"
    CASTLING_INFERRED = "CASTLING_INFERRED"
    REPAIRED = "REPAIRED"

    @property
    def label(self) -> str:
        """O motivo como a fila o mostra."""
        return _REASON_LABELS[self]


_REASON_LABELS: dict[ReviewReason, str] = {
    ReviewReason.INVALID_READING: "leitura inválida",
    ReviewReason.LOW_CONFIDENCE: "confiança baixa",
    ReviewReason.ILLEGAL: "posição ilegal",
    ReviewReason.MISSING_KING: "falta um rei",
    ReviewReason.IMPOSSIBLE: "posição impossível",
    ReviewReason.AMBIGUOUS_ORIENTATION: "orientação duvidosa",
    ReviewReason.SIDE_UNKNOWN: "lado a jogar incerto",
    # "o lance seguinte contraria o lado lido", na largura de coluna que a fila tem.
    ReviewReason.SIDE_CONTRADICTED: "lance contraria o lado",
    ReviewReason.CASTLING_INFERRED: "roque inferido",
    ReviewReason.REPAIRED: "casas reparadas",
}


def reading_is_not_a_position(provenance: DiagramProvenance) -> bool:
    """Esta leitura não é a posição de um tabuleiro, e corrigi-la casa a casa não cabe.

    A fila e o editor de posição existem para o diagrama que a rede leu mal. Nem tudo que
    chega até eles é diagrama: o detector de imagem embutida aceita uma tabela de
    estatísticas pelo tamanho e pelo aspecto, o livro imprime figuras que são a grade 8×8 com
    um algarismo em cada casa, e marca o tabuleiro de verdade com estrelas, pontos e setas
    por cima das casas. Nos três casos sai um FEN, e hoje ele abre uma partida como qualquer
    outro. Duas medidas, nenhuma delas um campo novo no registro, separam esses casos:

    - **Exército longe demais do inicial** (`fen_utils.army_excess`). A estrela do livro sai
      como bispo preto, e oito estrelas viram oito bispos: legal pelas regras, porque sobra
      peão para promover, e impossível num diagrama impresso. A figura de "valor das casas"
      do *100 Finais*, com um número em cada uma das 64 casas, sai com 63 peões brancos.
    - **Casas ilegíveis demais**. A rede classifica 64 células em 13 classes, e um algarismo
      ou o traço de uma seta não é nenhuma delas. Quando a classe escolhida fica abaixo de
      `UNREADABLE_SQUARE_CONFIDENCE` em mais de `MAX_UNREADABLE_SQUARES` casas, o que foi
      recortado não se leu como um tabuleiro de 64 símbolos conhecidos.
    - **O tabuleiro vazio** (R-601). Livro nenhum imprime um diagrama de 64 casas vazias: a
      figura que sai assim é a grade que o autor desenha para falar de casas, não de peças --
      no *Meu Sistema* a p. 11 é literalmente um tabuleiro vazio cortado ao meio por um traço.
      Esta medida nasceu com o classificador novo, e é a que o antigo tornava impossível: ele
      lia a estrela impressa como bispo preto, e o decodificador punha dois reis onde não havia
      nenhum, então o tabuleiro vazio nunca chegava aqui vazio. Sem ela a figura cai em
      `MISSING_KING`, que é o convite errado: não há rei a acrescentar, não há posição.

    **A legalidade fica de fora de propósito.** Falta um rei, há um peão na primeira fila:
    é uma casa lida errado, e é exatamente o que o editor de posição conserta num clique
    (`ILLEGAL`, `MISSING_KING`, `IMPOSSIBLE` já dizem isso). A pergunta aqui é outra, e os
    dois limiares são de grau: não "esta posição é ilegal", e sim "não há posição aqui".

    **Os dois limiares continuam onde estavam, e foi medido** (R-601). Nos 1 522 diagramas
    relidos com o classificador novo, o exército excedente vale 0 em 1 513 leituras, 1 em 6,
    2 em 2 e 15 em uma: `> 1` marca as 3 de cima, e as 3 são figura e não posição (olhadas no
    recorte: a grade de algarismos da p. 21, a figura de quatro quartos de tabuleiro da p. 24
    e o recorte duplo da p. 111 do *Meu Sistema*). Descer para `> 0` levaria junto a p. 50 do
    Hansen e a p. 112 do *Meu Sistema*, que são diagramas de verdade lidos errado -- ali **há**
    posição, e o editor conserta. As casas ilegíveis valem 0 em 1 514, 1 em 4, 2 em 2, 4 em uma
    e 13 em uma: o vão de 4 para 13 cai em cima do 5.

    **O que mudou foi o alcance, e por que.** Com o modelo antigo a regra marcava 34 leituras;
    com o novo marca 3. A estrela deixou de virar bispo, então o exército parou de estourar --
    a figura que antes saía com 8 bispos pretos agora sai vazia, e é a medida nova que a pega.
    Olhando os recortes das 3 marcadas, nenhuma é posição: precisão 3 de 3.

    O que ela não pega: o tabuleiro com uma ou duas marcas só, e o meio-diagrama. A p. 291 do
    *100 Finais*, com `1` e `2` impressos em quatro casas, fica em exército 0 e duas casas
    ilegíveis, e continua na fila como "confiança baixa"; a p. 27 e a p. 111 d0 do *Meu
    Sistema*, dois meio-diagramas num recorte só, saem como posição plausível e caem em
    `MISSING_KING`. Baixar os limiares custaria as posições de promoção de verdade, que num
    livro de finais são o assunto.

    Lê só o que o registro já grava (`fen` e `square_confidence`), e por isso vale para o
    projeto que o dono já tem, sem uma segunda passada de OCR.
    """
    unreadable = sum(1 for value in provenance.square_confidence.values() if value < UNREADABLE_SQUARE_CONFIDENCE)
    vazio = not any(character.isalpha() for character in provenance.placement)
    return vazio or army_excess(provenance.placement) > MAX_ARMY_EXCESS or unreadable > MAX_UNREADABLE_SQUARES


def review_reasons(
    provenance: DiagramProvenance,
    *,
    confidence: float,
    orientation_ambiguous: bool,
    side_contradicted: bool = False,
) -> list[ReviewReason]:
    """Os motivos para revisar o diagrama; vazia, ele sai aceito. Uma linha por regra.

    `confidence` e a confianca minima por casa. A legalidade e a do proprio `provenance.fen`, e
    nao uma passada ao lado.

    `INVALID_READING` vem primeiro porque responde antes das outras: dizer "confianca baixa" de
    uma tabela de estatisticas convida a corrigi-la casa a casa, e nao ha o que corrigir. Ver
    `reading_is_not_a_position`.

    A orientacao se julga pelo **veredito da cascata** (`orientation_ambiguous`), e nao pela
    margem de confianca. Era o contrario, e o R-601 tirou o chao de baixo disso: a margem era um
    procurador de "a cascata ficou em duvida", e com o classificador novo ela deixou de ser
    sinal. Medido nos 1 522 diagramas dos quatro livros: das 1 505 leituras com confianca >= 0,80,
    a margem vai de -0,0003 em diante **sem vao nenhum** (o maior salto entre valores observados
    e de 0,016, contra o vao de 0,111 em que o 0,10 foi calibrado), porque o modelo novo le o
    tabuleiro girado com quase a mesma confianca do de pe. Com o limiar de margem, 106 leituras
    ficavam marcadas e 10 delas **saiam de "aceita" sendo certas** -- colocacao e rotacao
    identicas a de antes, confianca 1,0000, posicao de pe com peoes dos dois lados. Pelo veredito
    da cascata ficam 14, e nenhuma leitura errada escapa: as 9 que saem de cabeca para baixo e as
    19 que trocaram de rotacao estao todas na fila por `MISSING_KING`, `LOW_CONFIDENCE` ou
    `SIDE_UNKNOWN`. O veredito tambem marca o que a margem perdia -- a cascata diz `ambiguous`
    quando uma regra escolhe **contra** a confianca, com margem de qualquer tamanho (p. 20 d1 do
    *100 Finais*, margem +0,1657; p. 369, +0,1898).

    `ORIENTATION_MIN_MARGIN` continua no `config.py` porque a margem continua gravada e e
    diagnostico util; o que ela nao e mais e criterio de fila.

    Revisado a mao (`side_source == "manual"`), o FEN e decisao da pessoa: o que se mediu da
    leitura (confianca, orientacao, roque inferido, reparo) nao descreve mais aquela posicao, e
    so a legalidade continua valendo. Confirmado pelos lances (`"moves"`), vale o mesmo por
    outro caminho: a posicao e a da partida naquele lance, e nao a que a rede leu
    (`CONFIRMED_SOURCES`). O roque le isso por `castling_deduced`, que e a mesma pergunta que
    o bloco do diagrama leva ao parser.

    `side_contradicted` e o primeiro lance que o livro imprime depois deste diagrama ser um
    lance que so o outro lado poderia estar fazendo: jogavel com a vez trocada, e numerado do
    outro lado ou ilegal como a vez foi lida.
    Quem o escreve no registro e a conversao de livro, que e onde os lances existem
    (`core/diagram_merge`), e so para o diagrama cuja vez foi **lida** da pagina -- chutada
    (`default`), o parser ja a troca sozinho, e confirmada depois ja nao e leitura. Aqui ele
    pesa como as outras medidas da leitura, pela mesma razao: a posicao que a pessoa ou os
    lances confirmaram nao e mais a que o livro contradisse.
    """
    position = check_position(provenance.fen)
    machine = provenance.side_source not in CONFIRMED_SOURCES
    rules = (
        (ReviewReason.INVALID_READING, machine and reading_is_not_a_position(provenance)),
        (ReviewReason.LOW_CONFIDENCE, machine and confidence < ACCEPT_MIN_CONFIDENCE),
        (ReviewReason.ILLEGAL, not position.is_legal and not position.missing_king and not position.impossible),
        (ReviewReason.MISSING_KING, position.missing_king),
        (ReviewReason.IMPOSSIBLE, position.impossible),
        (ReviewReason.AMBIGUOUS_ORIENTATION, machine and orientation_ambiguous),
        (ReviewReason.SIDE_UNKNOWN, provenance.side_source == "default" or provenance.side_conflicting),
        (ReviewReason.SIDE_CONTRADICTED, machine and side_contradicted),
        (
            ReviewReason.CASTLING_INFERRED,
            castling_deduced(castling_source=provenance.castling_source, side_source=provenance.side_source),
        ),
        (ReviewReason.REPAIRED, machine and bool(provenance.repaired_squares)),
    )
    return [reason for reason, applies in rules if applies]
