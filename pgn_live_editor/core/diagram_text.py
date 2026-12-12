"""O texto que o editor escreve para cada diagrama OCR, e a revisao levada a ele depois.

Cada diagrama lido vira um comentario `{ Diagrama OCR ... }` e, na linha seguinte, um
cabecalho PGN com `[FEN]`, `[DiagramOCRSide]` (de onde saiu a vez de jogar, que e o que
permite ao parser deduzi-la quando ninguem a leu), `[DiagramOCRCastling]` (se o roque da FEN
saiu da posicao, que e o que faz o parser avisar) e `[DiagramOCRReview]`. A revisao muda o registro depois;
`sync_reviewed_blocks` leva a mudanca ao texto, mas so onde o texto ainda diz o que foi gerado.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import PureWindowsPath
from typing import Any, TypedDict

from ..chess_diagram_ocr.provenance import CONFIRMED_SOURCES, castling_deduced, record_fen
from ..chess_diagram_ocr.record_fields import as_float, as_int
from .diagram_review import pending_only_for_side
from .pgn_headers import escape_tag_value, unescape_tag_value
from .text_ops import TextEdit

Record = Mapping[str, Any]

# Linhas de tag seguidas; linha em branco entre elas nao parte o cabecalho, como no
# `game_splitter`.
_HEADER_BLOCK_RE = re.compile(
    r'(?:^\[[A-Za-z0-9_]+[ \t]+"(?:[^"\\\n]|\\.)*"\][ \t]*(?:\n|\Z)(?:[ \t]*\n)*)+', re.MULTILINE
)
_TAG_LINE_RE = re.compile(r'^\[(?P<tag>[A-Za-z0-9_]+)[ \t]+"(?P<value>(?:[^"\\\n]|\\.)*)"\]', re.MULTILINE)
_COMMENT_PREFIX = "{ Diagrama OCR "
#: O comentario de um diagrama qualquer, para quem o procura sem ter o registro em maos
#: (`diagram_merge`). O miolo nao tem chave -- `_comment_safe` troca as duas --, entao a
#: primeira depois do rotulo e a que fecha o comentario.
#: O nome do PDF entre `origem:` e a pagina e opcional: as versoes anteriores nao o escreviam.
_COMMENT_RE = re.compile(re.escape(_COMMENT_PREFIX) + r"[^{}]*\| origem: [^{}]*página \d+ \}")

#: A tag que faz de um bloco de cabecalho o bloco de um diagrama lido do PDF. Sem ela o
#: bloco e de uma partida qualquer, e um `[FEN]` posto a mao nao e disto que se trata
#: (`rejected_diagram`, `diagram_merge`).
DIAGRAM_TAG = "DiagramOCR"

# O que cada decisao da fila escreve em `[DiagramOCRReview]`. "1" e "0" sao a pergunta
# binaria de sempre -- pede olho humano ou nao. Rejeitar e ignorar nao sao nenhuma das duas:
# com "0" a leitura recusada passava por conferida e em ordem, e a decisao sumia do texto e
# do PGN exportado. Estado desconhecido (projeto de outra versao) volta a pedir revisao.
_REVIEW_FLAGS = {
    "pending": "1",
    "accepted": "0",
    "commented": "0",
    "rejected": "rejected",
    "ignored": "ignored",
}


def _review_flag(record: Record) -> str:
    return _REVIEW_FLAGS.get(str(record.get("review", "pending")), "1")


def needs_review(record: Record) -> bool:
    """Este diagrama pede olho humano, pela mesma tabela que escreve `[DiagramOCRReview]`.

    "1" e exatamente isso, e nao ha segunda resposta: o contador de pendentes do
    reconhecimento integral tinha a sua (`review == "pending"`), e dizia "0
    pendente(s)" ao lado de um texto que pedia revisao.
    """
    return _review_flag(record) == "1"


@dataclass(frozen=True)
class BlockDiagram:
    """O diagrama que o cabecalho de uma partida diz ser, pela ancora que o editor escreveu."""

    site: str
    diagram: str

    @property
    def label(self) -> str:
        """Como um laudo nomeia este diagrama: o livro e a pagina, que estao no `Site`, e o numero dele."""
        return f"{self.site}/d.{self.diagram}"


def rejected_diagram(headers: Mapping[str, str]) -> BlockDiagram | None:
    """O diagrama que a revisao rejeitou e que este cabecalho de partida declara; None se nao e um.

    A decisao e lida do texto, e nao do registro do projeto, porque e o texto que vai ao PGN:
    `sync_reviewed_blocks` e quem mantem os dois em dia, e o bloco mudado a mao fica como esta
    com a pessoa avisada ali. Sem `[DiagramOCR]` o cabecalho nao e de um diagrama -- um `[FEN]`
    posto a mao numa partida qualquer nao tem ancora nenhuma, e nao e disto que se trata.
    """
    if headers.get("DiagramOCRReview") != _REVIEW_FLAGS["rejected"]:
        return None
    diagram = headers.get(DIAGRAM_TAG)
    return None if diagram is None else BlockDiagram(headers.get("Site", ""), diagram)


def fen_came_from_diagram(headers: Mapping[str, str]) -> bool:
    """Este cabecalho de partida diz que a `[FEN]` dele e a de um diagrama lido do PDF.

    E o que autoriza o parser a comecar a partida no numero de lance que o livro imprime
    (`parser._adopt_printed_start_number`): o numero da FEN de um diagrama nao e do livro --
    sai de `1`, ou da legenda do proprio diagrama.

    A tag sozinha responde, sem olhar o valor: ela e a ancora que o editor escreve em todo
    diagrama lido (`Site` + `DiagramOCR`), e esta aqui exatamente quando a FEN veio de um.
    Um `[FEN]` posto a mao nao a tem, e o numero dele e o que a pessoa escreveu: mexer nele
    seria desfazer o que ela decidiu, como em `side_was_guessed` e `castling_was_deduced`.
    """
    return DIAGRAM_TAG in headers


# Os dois numeros que este modulo escreve, pelos leitores comuns da R-903. O registro e um
# dicionario plano que viaja em JSON, e nada no caminho garante o tipo de um campo: aqui eles
# chegavam a `int()` e `float()` crus, e um campo torto levantava ao escrever o bloco -- a
# entrega de todas as paginas do PDF perdida, depois de ate uma hora de OCR.
def _page(record: Record) -> int:
    return as_int(record.get("page"))


def _confidence(record: Record) -> float:
    return as_float(record.get("min_confidence"))


#: Tag que leva ao texto de onde saiu o lado a jogar da `[FEN]` deste diagrama -- o
#: `side_source` do registro, cru. Sem ela o parser so via a FEN, e uma vez adivinhada
#: era indistinguivel de uma lida na legenda.
DIAGRAM_SIDE_TAG = "DiagramOCRSide"

#: O valor de `side_source` que diz "nada no PDF diz de quem e a vez; supondo brancas"
#: (`chess_diagram_ocr/semantics.infer_side_to_move`).
SIDE_SOURCE_DEFAULT = "default"

#: As origens que nao sao palavra do livro sobre a vez, e que por isso deixam o parser deduzi-la
#: do primeiro lance: o chute (`default`) e o primeiro lance numerado da legenda
#: (`caption-move`, D-14). O lance da legenda acerta onde a legenda abre com o lance que se vai
#: jogar (`64...Kd7?`), mas no *Stonewall* ela costuma trazer o lance que levou ao diagrama, e a
#: vez sai trocada: 11 partidas comecavam com o primeiro lance recusado. Texto, pergunta e
#: legalidade ficam de fora -- `Mas e a vez das brancas: 1.Kc1!` depois de `1...Kb2` e o livro
#: dizendo a vez contra o primeiro lance impresso.
_DEDUCIBLE_SIDE_SOURCES = frozenset({SIDE_SOURCE_DEFAULT, "caption-move"})


def side_was_guessed(headers: Mapping[str, str]) -> bool:
    """Este cabecalho de partida diz que o lado a jogar da `[FEN]` dele foi adivinhado.

    Adivinhado e chutado (`default`) ou tirado do lance da legenda (`caption-move`): nos dois
    o livro nao disse a vez com palavras (`_DEDUCIBLE_SIDE_SOURCES`).

    Cabecalho sem a tag -- bloco escrito por uma versao anterior, ou `[FEN]` posto a mao --
    responde `False`: sem saber de onde veio o lado, trocar a vez seria adivinhar duas vezes.
    O valor nao precisa de `unescape_tag_value`: as duas origens nao tem o que escapar, e
    qualquer outra coisa ja nao autoriza deducao nenhuma.
    """
    return headers.get(DIAGRAM_SIDE_TAG) in _DEDUCIBLE_SIDE_SOURCES


def side_was_read(headers: Mapping[str, str]) -> bool:
    """Este cabecalho de partida diz que o lado a jogar da `[FEN]` dele saiu da pagina.

    Lido, e nao chutado (`side_was_guessed`) nem confirmado depois pela pessoa ou pelos lances
    (`provenance.CONFIRMED_SOURCES`): e o unico caso em que o primeiro lance do livro ser do
    outro lado e evidencia contra a leitura, e nao contra o lance (`diagram_merge`, R-505).
    Chutado, quem decide e o parser, que troca a vez pelos lances e avisa; confirmado, a
    posicao ja nao e a que a rede leu.

    Cabecalho sem a tag -- bloco de uma versao anterior, ou `[FEN]` posto a mao -- responde
    `False`, como `side_was_guessed`: sem saber de onde veio o lado, nao ha leitura a
    contradizer.
    """
    source = headers.get(DIAGRAM_SIDE_TAG, "")
    return bool(source) and source != SIDE_SOURCE_DEFAULT and source not in CONFIRMED_SOURCES


def _side_source(record: Record) -> str:
    # Registro gravado antes da R-504 nao tem o campo. `?` em vez de vazio pela mesma razao
    # que o numero do diagrama: a tag diz "nao sei", e nao "lado sem origem".
    return str(record.get("side_source", "")).strip() or "?"


#: Tag que diz se o roque da `[FEN]` deste diagrama saiu da posicao em vez de ter sido lido ou
#: conferido. Sem ela o parser so via `KQkq` na FEN, e um direito deduzido de rei e torre nas
#: casas de origem era indistinguivel de um que a pessoa escreveu na revisao.
DIAGRAM_CASTLING_TAG = "DiagramOCRCastling"

#: "1" e "0" como em `[DiagramOCRReview]`: a pergunta binaria de sempre, aqui "este roque pede
#: olho humano". So "1" autoriza o parser a avisar.
_CASTLING_DEDUCED_FLAG = "1"
_CASTLING_READ_FLAG = "0"


def castling_was_deduced(headers: Mapping[str, str]) -> bool:
    """Este cabecalho de partida diz que o roque da `[FEN]` dele foi deduzido da posicao.

    Cabecalho sem a tag -- bloco escrito por uma versao anterior, ou `[FEN]` posto a mao --
    responde `False`, como `side_was_guessed`: aquele bloco traz o roque que a versao dele
    gravou (`-` em todo diagrama lido antes desta fase), e avisar de uma deducao que nao esta
    na FEN mandaria a pessoa conferir no livro um direito que o PGN nao da a ninguem.
    """
    return headers.get(DIAGRAM_CASTLING_TAG) == _CASTLING_DEDUCED_FLAG


class ParseFlags(TypedDict):
    """As tres bandeiras de `parser.TolerantParser.parse` que o cabecalho da partida decide.

    Um tipo, e nao tres argumentos soltos: nomeadas uma a uma em cada chamada, duas delas
    faltavam em dois dos tres lugares que montavam a chamada (ver `parse_flags`). Como
    `TypedDict`, faltar uma e erro de tipo, e nao um silencio.
    """

    start_side_guessed: bool
    start_castling_deduced: bool
    start_fen_from_diagram: bool


def parse_flags(headers: Mapping[str, str]) -> ParseFlags:
    """O que este cabecalho de partida diz ao parser sobre a `[FEN]` de onde a partida parte.

    **O lugar unico da conta.** Tres lugares a faziam por conta propria --
    `services.parse_worker.analyze_segment`, `diagram_merge._Reader.main_line` e as sondas das
    Fases 53 e 55 --, e dois deles esqueceram `start_side_guessed`. E a bandeira que autoriza
    o parser a trocar a vez chutada do bloco pela que os lances impressos provam
    (`parser._deduce_start_side`): no *Stonewall* 697 dos 813 blocos trazem
    `[DiagramOCRSide "default"]`, e sem ela a partida que parte de um diagrama era lida com as
    brancas e morria no primeiro lance preto impresso. A sonda errou a medicao da Fase 53 por
    isso, e a juncao de diagramas recusava 42 blocos por isso.

    Quem chama `parse` a partir de um cabecalho de partida passa `**parse_flags(headers)`, e
    nao as bandeiras uma a uma. Quem parte de uma FEN sem cabecalho -- a mao da pessoa, um
    `.pgn` de fora -- nao passa nenhuma, que e o padrao de `parse`.
    """
    return ParseFlags(
        start_side_guessed=side_was_guessed(headers),
        start_castling_deduced=castling_was_deduced(headers),
        start_fen_from_diagram=fen_came_from_diagram(headers),
    )


def _castling_flag(record: Record) -> str:
    """O valor da tag do roque: a mesma pergunta que a fila mostra como "roque inferido".

    O lado vem de `_side_source`, que e o que a tag dele escreve, e nao de uma segunda leitura
    do campo: o `?` que ele devolve para o registro antigo nao e procedencia confirmada, que e
    tudo o que a pergunta precisa saber dele.
    """
    deduced = castling_deduced(castling_source=str(record.get("castling_source", "")), side_source=_side_source(record))
    return _CASTLING_DEDUCED_FLAG if deduced else _CASTLING_READ_FLAG


def _site(record: Record) -> str:
    # `PureWindowsPath` separa nos dois: o registro gravado no Windows traz `C:\livros\x.pdf`,
    # e `Path` no Linux devolveria o caminho inteiro como nome -- o `Site` mudaria de maquina
    # para maquina e a ancora do bloco nao casaria mais.
    pdf_name = PureWindowsPath(str(record.get("pdf_path", ""))).name or "PDF"
    return f"{pdf_name} - página {_page(record)}"


def record_anchor(record: Record) -> tuple[str, str]:
    """A ancora com que o texto nomeia este diagrama: o `Site` do bloco e o numero dele.

    Publica porque e tambem a ancora que `diagram_merge.DiagramVerdict` traz: e por ela que
    o veredito de um diagrama juntado encontra o registro dele no projeto.
    """
    return (_site(record), str(record.get("diagram", "?")))


def _comment_safe(value: object) -> str:
    """Um valor do OCR pronto para morar dentro de `{...}`.

    O PGN nao tem escape para chave: ela abre ou fecha comentario. Um `}` vindo
    do OCR fechava o comentario no meio, e o resto da linha virava prosa da
    partida. Trocar por parentese e o que o resto do programa faz (`parser`,
    `book_import`, `text_ops`, `clipboard_service`).
    """
    return str(value).replace("{", "(").replace("}", ")")


def _diagram_label(record: Record) -> str:
    """O inicio do comentario deste diagrama, que e tambem a ancora de `_comment_above`."""
    return f"{_COMMENT_PREFIX}{_comment_safe(record.get('diagram', '?'))}: "


def diagram_header_block(record: Record) -> str:
    """O diagrama como partida PGN completa, que parte da posicao do registro.

    Quem escreve a linha de cabecalho e quem a escapa (R-806). O nome do PDF e a
    leitura do OCR vem do registro, e aspa em titulo de livro e comum
    (`Kasparov - "Predecessores".pdf`): sem o `\\"` a linha deixa de ser
    cabecalho para `extract_pgn_headers`, o bloco morre ali e o `[FEN]` do
    diagrama vai com ele -- a partida volta a comecar da posicao inicial, e o
    `Site` que ancora a revisao neste bloco deixa de ser achado.
    """
    # Os tres valores que vem do registro. A confianca e um float formatado e a
    # marca de revisao sai de `_REVIEW_FLAGS`: nenhum dos dois tem o que escapar.
    site = escape_tag_value(_site(record))
    fen = escape_tag_value(record_fen(record))
    diagram = escape_tag_value(str(record.get("diagram", "?")))
    side_source = escape_tag_value(_side_source(record))
    castling = _castling_flag(record)
    return "\n".join(
        [
            '[Event "PDF Diagram OCR"]',
            f'[Site "{site}"]',
            '[Date "????.??.??"]',
            '[Round "?"]',
            '[White "?"]',
            '[Black "?"]',
            '[Result "*"]',
            '[SetUp "1"]',
            f'[FEN "{fen}"]',
            f'[{DIAGRAM_TAG} "{diagram}"]',
            f'[{DIAGRAM_SIDE_TAG} "{side_source}"]',
            f'[{DIAGRAM_CASTLING_TAG} "{castling}"]',
            f'[DiagramOCRConfidence "{_confidence(record):.4f}"]',
            f'[DiagramOCRReview "{_review_flag(record)}"]',
        ]
    )


#: A origem com que todo comentario termina, e o numero de pagina dentro dela. O nome do PDF
#: entre `origem:` e `página` e o que distingue a marca `{[#]}` de um livro da de outro; acima
#: de um bloco ele nao esta la (`with_pdf_in_origin`).
_ORIGIN_RE = re.compile(r"\| origem: [^{}]*página (?P<page>\d+) \}\Z")


def _origin(record: Record, *, named: bool) -> str:
    """O fim do comentario, que e por onde ele diz de que diagrama e: a pagina, com o PDF ou sem."""
    where = _comment_safe(_site(record)) if named else f"página {_page(record)}"
    return f"origem: {where} }}"


def diagram_comment(record: Record, *, problems: bool) -> str:
    """O comentario da linha de cima do cabecalho; a leitura de uma pagina lista tambem os problemas.

    Sem o nome do PDF: o `[Site]` da linha de baixo ja o traz, e `with_pdf_in_origin` diz o que
    custa escreve-lo aqui.
    """
    return _comment(record, problems=problems, named=False)


def mark_comment(record: Record, *, problems: bool) -> str:
    """O comentario da marca `{[#]}`: o do bloco com o nome do PDF na origem.

    O mesmo que `with_pdf_in_origin` escreve a partir do `Site` do bloco que saiu do texto, e e
    por essa igualdade que `_comment_end` reconhece a marca como a deste registro.
    """
    return _comment(record, problems=problems, named=True)


def with_pdf_in_origin(comment: str, site: str) -> str:
    """Este comentario com o nome do PDF na origem, tirado do `Site` do bloco que sai do texto.

    `diagram_merge` leva o comentario junto da marca `{[#]}`, e ali ele e a unica coisa que diz
    de que diagrama ela e (`place_in_text`): sem o nome do PDF, dois livros com a mesma pagina e
    o mesmo numero de diagrama deixavam no texto comentarios **iguais**, os dois registros
    reclamavam a mesma marca, e as duas reescritas em cima dela comiam os lances que vinham
    depois (medido: 19 caracteres de movetext).

    Acima de um bloco o comentario nao leva o PDF, e nao e so por redundancia com o `[Site]`
    logo abaixo: essa linha e uma das que o leitor de PDF entrega ao conversor de livro, e e do
    comprimento da **linha mais longa** que ele tira a largura da coluna impressa
    (`book_import.join_wrapped_lines`). Medido nos quatro livros de teste com o nome do PDF
    tambem ali: no Hansen 3 dos 108 diagramas deixavam de juntar e os pendentes iam de 18 a 21,
    no Stonewall 2 dos 41, e os lances nao reconhecidos mudavam nos quatro (de la Villa 1246 ->
    1359). A marca e escrita **depois** da conversao (`book_import._merge_diagrams`), e por isso
    o nome dela nao chega a essa conta.

    O `Site` tem de dizer a mesma pagina que a origem do comentario, senao o comentario fica
    como esta: um bloco com o `[Site]` mexido a mao nao e ancora de nada (`_merged_place`), e a
    marca dele continua ancorada na pagina com o numero, como antes desta fase.
    """
    match = _ORIGIN_RE.search(comment)
    where = unescape_tag_value(site)
    if match is None or not where.endswith(f"- página {match['page']}"):
        return comment
    return f"{comment[: match.start()]}| origem: {_comment_safe(where)} }}"


#: O que o comentario dizia de todo diagrama pendente ate a Fase 61, e ainda diz do que nao se
#: le. Projeto gravado antes dela tem esta nota tambem no diagrama pendente so pelo lado.
_REVIEW_NOTE = " revisão necessária"
_SIDE_NOTE = " lado a jogar incerto"


def _review_note(record: Record) -> str:
    """O aviso do comentario: o lado a jogar a parte de "nao sei ler isto" (Fase 61).

    O diagrama pendente so porque o livro nao diz de quem e a vez nao pede que se confira a
    leitura, e era a maior parte dos avisos (956 de 1 379 nos quatro livros de teste).
    """
    if not needs_review(record):
        return ""
    return _SIDE_NOTE if pending_only_for_side(record) else _REVIEW_NOTE


def _comment(record: Record, *, problems: bool, named: bool, note: str | None = None) -> str:
    """O comentario deste registro, com o nome do PDF na origem (`named`) ou so com a pagina.

    `note` troca o aviso que o registro gera: e como se escreve a grafia de antes da Fase 61.
    """
    confidence = f"confiança {_confidence(record):.1%}"
    review = _review_note(record) if note is None else note
    parts = [f"{_diagram_label(record)}{confidence}{review}"]
    if problems:
        parts.append(f"problemas: {', '.join(_comment_safe(item) for item in record.get('problems', [])) or 'nenhum'}")
    parts.append(_origin(record, named=named))
    return " | ".join(parts)


def diagram_block(record: Record) -> str:
    """O diagrama como o editor o escreve no texto: o comentario e, abaixo, o cabecalho.

    Termina em nova linha: inserido no meio do texto, o `[DiagramOCRReview]` nao pode colar
    na linha seguinte -- um cabecalho emendado em lances nao e mais o bloco deste diagrama.
    """
    return diagram_comment(record, problems=True) + "\n" + diagram_header_block(record) + "\n"


def trailing_comment(text: str) -> tuple[int, int] | None:
    """O comentario de diagrama com que este texto termina, se ele termina num.

    `diagram_merge` o leva junto com a marca `{[#]}` ao juntar a partida. Separados, nenhum
    dos dois e ancora: a marca nao diz de que diagrama e, e o comentario, que ficava onde o
    bloco estava, nao diz onde esta a posicao.
    """
    stripped = text.rstrip()
    start = stripped.rfind(_COMMENT_PREFIX)
    if start < 0:
        return None
    match = _COMMENT_RE.match(stripped, start)
    return (start, match.end()) if match is not None and match.end() == len(stripped) else None


def leading_comment(text: str) -> tuple[int, int] | None:
    """O comentario de diagrama com que este texto comeca, se ele comeca num.

    O outro lado de `trailing_comment`, e pela mesma razao. Os dois sao os dois lugares em que
    o programa escreve o comentario de um bloco (`_block_comment`): o reconhecimento do PDF
    inteiro o poe **abaixo** do cabecalho, que e onde ele cai dentro da partida que a `[FEN]`
    dele abre, e e dali que `diagram_merge` tem de o tirar para leva-lo junto da marca.
    """
    start = len(text) - len(text.lstrip())
    match = _COMMENT_RE.match(text, start)
    return None if match is None else (start, match.end())


@dataclass(frozen=True)
class DiagramPlace:
    """Onde a posicao de um diagrama mora no texto, e o que ela e ali.

    Dois lugares, e so dois. O bloco de cabecalho, com o `[FEN]` que a revisao reescreve. E
    a marca `{[#]}` que `diagram_merge` poe no lugar do bloco quando os lances da propria
    partida confirmam a posicao: ali nao ha FEN nenhum -- a posicao sai dos lances -- e quem
    diz de que diagrama e a marca e o comentario que veio com ela, que e este trecho.
    """

    start: int
    end: int
    merged: bool


def place_in_text(text: str, record: Record) -> DiagramPlace | None:
    """Onde este diagrama ja esta no texto; `None` quando a posicao dele nao esta la.

    E o que decide se o FEN de um diagrama ja tem onde morar. Sem isto, o duplo clique
    gravava a posicao na partida sob o cursor -- outra partida, e sem a ancora que liga o FEN
    ao diagrama, entao nenhuma revisao depois chegava nele. Perguntar so pelo bloco devolvia
    essa resposta de novo para o diagrama que a partida confirma: o bloco dele nao existe
    mais, e o clique escrevia uma segunda copia que cortava em duas a partida sendo editada.
    """
    blocks = _diagram_blocks(text)
    anchor = record_anchor(record)
    for block, tags in blocks:
        if _anchor_of(tags) == anchor:
            return DiagramPlace(block.start(), block.end(), merged=False)
    return _merged_place(text, record, blocks)


def _merged_place(text: str, record: Record, blocks: list[_Block]) -> DiagramPlace | None:
    """O comentario deste diagrama sem bloco dele embaixo: o que `diagram_merge` deixa no texto.

    Sem bloco **deste** diagrama, e nao sem bloco nenhum: o bloco com o `[Site]` apagado a
    mao continua sendo o bloco dele -- nao ha ancora para levar o FEN, e e por isso que o
    clique ainda tem de escrever o bloco ali (o livro de finais do dono tem desses).
    """
    number = str(record.get("diagram", "?"))
    attached = [block for block, tags in blocks if number in _declared_diagrams(tags)]
    # Os dois lados em que um comentario fica junto de um bloco (`_block_comment`): a linha
    # de cima dele e a linha de baixo. Junto de um bloco ele nao e marca de nada, e e o bloco
    # que diz onde a posicao esta.
    above = {block.start() for block in attached}
    below = {block.end() for block in attached}
    for start, end in _comment_spans(text, record):
        if end + 1 not in above and start not in below:
            return DiagramPlace(start, end, merged=True)
    return None


@dataclass(frozen=True)
class _Generated:
    """O que a revisao pode mudar no bloco que um registro gerou."""

    fen: str
    flag: str
    side_source: str
    """De onde veio o lado a jogar. A revisao a mao o torna `manual`, e e por esta tag que o
    parser para de deduzir a vez de um bloco que a pessoa ja conferiu."""
    castling_flag: str
    """Se o roque da FEN foi deduzido da posicao. Anda com o lado pela mesma razao: a revisao
    a mao torna a FEN decisao da pessoa, e deixado em "1" o aviso de roque deduzido sairia
    sobre um direito que ela escreveu."""
    comments: tuple[str, str]
    """O comentario do bloco, sem e com a lista de problemas (PDF inteiro, leitura de uma pagina)."""
    mark_comments: tuple[str, str]
    """Os mesmos dois com o nome do PDF na origem: e o comentario da marca `{[#]}`.

    Duas grafias do mesmo comentario, aceitas as duas onde o texto e comparado, e cada uma
    escrita no lugar dela (`_comment_swaps`). Nao mudam a igualdade de `_Generated`: o que muda
    nelas muda tambem em `comments`.
    """

    legacy: tuple[tuple[str, str], ...] = ()
    """O comentario do bloco e o da marca, como o escrevia a versao anterior a Fase 61.

    So o diagrama pendente so pelo lado os tem: ate ali o comentario dele dizia "revisão
    necessária", e um projeto gravado assim tem de continuar recebendo a revisao. Sem esta
    grafia, decidir a vez na fila deixava o bloco inteiro como estava -- o FEN junto.
    """

    @classmethod
    def of(cls, record: Record) -> _Generated:
        return cls(
            record_fen(record),
            _review_flag(record),
            _side_source(record),
            _castling_flag(record),
            (diagram_comment(record, problems=False), diagram_comment(record, problems=True)),
            (mark_comment(record, problems=False), mark_comment(record, problems=True)),
            _legacy_spellings(record),
        )

    def spellings(self, variant: int) -> tuple[str, ...]:
        """Este comentario nas grafias aceitas: a do bloco, a da marca `{[#]}` e as de antes."""
        old = self.legacy[variant] if self.legacy else ()
        return (self.comments[variant], self.mark_comments[variant], *old)


def _legacy_spellings(record: Record) -> tuple[tuple[str, str], ...]:
    """As duas grafias (sem e com problemas) que o comentario deste registro tinha antes da Fase 61."""
    if _review_note(record) != _SIDE_NOTE:
        return ()
    return tuple(
        (
            _comment(record, problems=problems, named=False, note=_REVIEW_NOTE),
            _comment(record, problems=problems, named=True, note=_REVIEW_NOTE),
        )
        for problems in (False, True)
    )


@dataclass(frozen=True)
class BlockSync:
    """O que levar a revisao ao texto pede: uma edicao por bloco, e os blocos que nao recebem uma."""

    edits: list[TextEdit]
    left_alone: list[Record]
    """O registro revisado de cada bloco deixado como estava."""
    merged: list[Record]
    """O registro revisado de cada diagrama que virou marca `{[#]}`: ali so ha o comentario.

    Eram o silencio desta passada. No Hansen, 104 dos 126 diagramas nao tinham bloco nenhum
    no texto depois de `diagram_merge`, e a revisao de todos eles saia daqui sem edicao, sem
    aviso e sem contagem -- a barra dizia "19 diagrama(s) atualizado(s)" e mais nada.

    O comentario deles entra em `edits` como o de qualquer bloco: e o unico lugar do texto
    que ainda fala deste diagrama, e e ele que dizia "revisão necessária" ao lado de uma
    posicao que a propria partida ja tinha confirmado.
    """

    @property
    def updated(self) -> int:
        return len(self.edits)


def sync_reviewed_blocks(text: str, changes: Iterable[tuple[Record, Record]]) -> BlockSync:
    """Reescreve o bloco gerado de cada diagrama revisado, numa passada so pelo texto.

    `changes` sao pares (antes, depois) do registro. O bloco e achado pelo cabecalho que o
    gerou -- o `Site` (nome do PDF e pagina) com o `DiagramOCR` -- e o comentario dele e o
    fim da linha logo acima, quando for o deste diagrama. O FEN, o `DiagramOCRReview` e o comentario
    so mudam se cada um ainda diz o que o registro de antes gerou (ou ja diz o de depois); se
    a pessoa mexeu num deles, o bloco inteiro fica como esta e volta em `left_alone`. Os
    outros cabecalhos e os lances do bloco nunca sao tocados. Rodar de novo nao muda nada.

    O diagrama que a partida confirmou nao tem bloco: dele se reescreve o comentario da marca,
    pela mesma regra, e ele volta em `merged` para ser dito tambem. O que nao esta no texto de
    jeito nenhum nao volta em lista alguma -- nao ha o que dizer sobre um diagrama que o texto
    nunca recebeu.
    """
    by_anchor = _changed_by_anchor(changes)
    if not by_anchor:
        return BlockSync([], [], [])
    blocks = _diagram_blocks(text)
    edits, left_alone = _block_sync(text, blocks, by_anchor)
    mark_edits, merged = _mark_sync(text, blocks, _reviews_without_block(by_anchor, blocks))
    return BlockSync(edits + mark_edits, left_alone, merged)


def _block_sync(
    text: str, blocks: list[_Block], by_anchor: dict[tuple[str, str], list[_Review]]
) -> tuple[list[TextEdit], list[Record]]:
    """A edicao de cada bloco revisado, e o registro de cada bloco deixado como estava.

    Uma passada pelos blocos que o texto ja tem: o bloco cuja ancora nenhuma revisao desta
    passada nomeia nao e tocado nem contado.
    """
    edits: list[TextEdit] = []
    left_alone: list[Record] = []
    for block, tags in blocks:
        anchor = _anchor_of(tags)
        reviews = by_anchor.get(anchor) if anchor is not None else None
        if reviews is None:
            continue
        # Dois registros com o mesmo cabecalho (o mesmo nome de PDF em pastas diferentes):
        # nada no texto diz de qual deles e o bloco.
        replacement = _rewrite(text, block, tags, *reviews[0]) if len(reviews) == 1 else None
        if replacement is None:
            left_alone.append(reviews[0][2])
        elif replacement.replacement != text[replacement.start : replacement.end]:
            edits.append(replacement)
    return edits, left_alone


def _reviews_without_block(by_anchor: dict[tuple[str, str], list[_Review]], blocks: list[_Block]) -> list[_Review]:
    """As revisoes cuja ancora nenhum bloco do texto declara: delas so restou a marca `{[#]}`."""
    # O bloco que nao diz de que diagrama e entra como `None`, que ancora nenhuma iguala.
    with_block = {_anchor_of(tags) for _block, tags in blocks}
    return [review for anchor, reviews in by_anchor.items() if anchor not in with_block for review in reviews]


def _mark_sync(text: str, blocks: list[_Block], without_block: list[_Review]) -> tuple[list[TextEdit], list[Record]]:
    """A edicao do comentario da marca `{[#]}` de cada diagrama revisado sem bloco, e o registro dele.

    O registro volta mesmo sem edicao nenhuma: o que nao esta no texto de jeito algum e que nao
    volta em lista nenhuma.
    """
    found: list[tuple[DiagramPlace, _Review]] = []
    for review in without_block:
        place = _merged_place(text, review[2], blocks)
        if place is not None:
            found.append((place, review))
    claims = Counter(place.start for place, _review in found)
    edits: list[TextEdit] = []
    for place, (old, new, _after) in found:
        # Dois registros reclamando o mesmo comentario: nada no texto diz de qual deles e a
        # marca, como no bloco. Duas edicoes no mesmo trecho nao seriam uma escolha as cegas --
        # seriam as duas, e `apply_edits` as aplica uma em cima da outra. E o caso da mesma
        # ancora e o do comentario antigo, que nao traz o nome do PDF (`_origin`).
        comment = _rewrite_comment(text, place, old, new) if claims[place.start] == 1 else None
        if comment is not None:
            edits.append(comment)
    return edits, [review[2] for _place, review in found]


# (o que o registro de antes gerou, o que o de depois gera, o registro de depois)
_Review = tuple[_Generated, _Generated, Record]
_Tags = dict[str, list[re.Match[str]]]
#: Um bloco de cabecalho de diagrama do texto, com as linhas de cabecalho dele ja lidas.
_Block = tuple[re.Match[str], _Tags]
#: Um trecho do texto a trocar pelo que o registro revisado gera: do `start` ao `end`, este valor.
_Swap = tuple[int, int, str]


def _diagram_blocks(text: str) -> list[_Block]:
    """Os blocos de cabecalho de diagrama do texto, com os cabecalhos de cada um, numa passada so.

    Uma passada: quem revisa pergunta pelo lugar de cada um de 126 diagramas, e varrer o
    documento inteiro por pergunta e o custo que isso tem.
    """
    blocks: list[_Block] = []
    for block in _HEADER_BLOCK_RE.finditer(text):
        if f'[{DIAGRAM_TAG} "' not in block.group():
            continue
        tags: _Tags = {}
        for line in _TAG_LINE_RE.finditer(text, block.start(), block.end()):
            tags.setdefault(line["tag"], []).append(line)
        blocks.append((block, tags))
    return blocks


def _anchor_of(tags: _Tags) -> tuple[str, str] | None:
    """A ancora (`Site`, `DiagramOCR`) deste bloco; None se ele nao diz de que diagrama e."""
    sites, diagrams = tags.get("Site", []), tags.get(DIAGRAM_TAG, [])
    if len(sites) != 1 or len(diagrams) != 1:
        return None
    # O valor chega do texto com o escape que `diagram_header_block` escreveu; a
    # ancora que o registro monta nao tem escape nenhum.
    return unescape_tag_value(sites[0]["value"]), unescape_tag_value(diagrams[0]["value"])


def _declared_diagrams(tags: _Tags) -> set[str]:
    """Os numeros de diagrama que este bloco declara -- mesmo o que perdeu o `Site` a mao."""
    return {unescape_tag_value(line["value"]) for line in tags.get(DIAGRAM_TAG, [])}


def _comment_spans(text: str, record: Record) -> list[tuple[int, int]]:
    """Cada comentario deste diagrama no texto, do `{` ao `}`."""
    label = _diagram_label(record)
    spans: list[tuple[int, int]] = []
    start = text.find(label)
    while start >= 0:
        end = _comment_end(text, record, start)
        if end is not None:
            spans.append((start, end))
        start = text.find(label, start + len(label))
    return spans


def _comment_end(text: str, record: Record, start: int) -> int | None:
    """O fim do comentario deste diagrama que comeca em `start`, se e que comeca um ali.

    As duas origens: a do bloco, so com a pagina, e a da marca `{[#]}`, com o nome do PDF. O
    comentario gravado antes desta fase so tem a primeira, mesmo numa marca, e continua casando.
    """
    close = text.find("}", start)
    if close < 0:
        return None
    origins = (f"| {_origin(record, named=False)}", f"| {_origin(record, named=True)}")
    return close + 1 if any(text.endswith(origin, start, close + 1) for origin in origins) else None


def _changed_by_anchor(changes: Iterable[tuple[Record, Record]]) -> dict[tuple[str, str], list[_Review]]:
    """As revisoes que mudam o texto gerado, pelo cabecalho (`Site`, `DiagramOCR`) do bloco."""
    by_anchor: dict[tuple[str, str], list[_Review]] = {}
    for before, after in changes:
        old, new = _Generated.of(before), _Generated.of(after)
        if old != new:
            by_anchor.setdefault(record_anchor(after), []).append((old, new, after))
    return by_anchor


def _rewrite(
    text: str, block: re.Match[str], tags: _Tags, old: _Generated, new: _Generated, after: Record
) -> TextEdit | None:
    """O bloco com o FEN, a marca e o comentario do registro revisado; None se a pessoa os mudou.

    FEN e marca de revisao tem de estar ali uma vez so: sem uma delas este nao e mais o bloco
    que o registro gerou, e nao ha o que reescrever.
    """
    fens, flags = tags.get("FEN", []), tags.get("DiagramOCRReview", [])
    if len(fens) != 1 or len(flags) != 1:
        return None
    swaps: list[_Swap] = []
    for part in (
        _tag_swaps(fens, old.fen, new.fen),
        _tag_swaps(flags, old.flag, new.flag),
        # A origem do lado anda junto do FEN: a revisao a mao troca os dois de uma vez
        # (`diagram_review.apply_manual_fen`), e deixada em `default` ela faria o parser deduzir a
        # vez de um bloco ja conferido. Bloco sem a tag -- escrito por uma versao anterior -- segue
        # valendo como esta: exigi-la aqui tiraria a revisao de todo projeto antigo.
        _tag_swaps(tags.get(DIAGRAM_SIDE_TAG, []), old.side_source, new.side_source),
        _tag_swaps(tags.get(DIAGRAM_CASTLING_TAG, []), old.castling_flag, new.castling_flag),
        _comment_swaps(text, _block_comment(text, block, after), old, new, mark=False),
    ):
        if part is None:
            return None
        swaps += part
    # Uma edicao so, do primeiro trecho trocado ao ultimo: o que fica entre eles vai como esta.
    swaps.sort()
    first, last = swaps[0][0], swaps[-1][1]
    pieces: list[str] = []
    cursor = first
    for start, end, value in swaps:
        pieces += [text[cursor:start], value]
        cursor = end
    return TextEdit(first, last, "".join(pieces))


def _tag_swaps(lines: list[re.Match[str]], old: str, new: str) -> list[_Swap] | None:
    """A troca do valor desta tag por `new`; None se a pessoa o mudou (nao e nem `old` nem `new`).

    Nenhuma troca -- e nada que impeca a reescrita do resto do bloco -- quando a tag nao esta
    ali uma vez so: e o caso da tag do lado, que bloco de versao anterior nao traz.

    O valor esta escapado no texto e cru no registro, nos dois sentidos. A marca de revisao sai
    de `_REVIEW_FLAGS` e nao tem o que escapar: passa pelos dois sem mudar.
    """
    if len(lines) != 1:
        return []
    line = lines[0]
    if unescape_tag_value(line["value"]) not in (old, new):
        return None
    return [(*line.span("value"), escape_tag_value(new))]


def _comment_swaps(
    text: str, span: tuple[int, int] | None, old: _Generated, new: _Generated, *, mark: bool
) -> list[_Swap] | None:
    """A troca do comentario que mora em `span` pelo do registro revisado; None se a pessoa o mudou.

    Nenhuma troca quando `span` e None: nao ha comentario deste diagrama onde se o procura, e o
    resto do bloco segue valendo. A lista de problemas esta nele ou nao, e o que o editor escreveu
    diz qual dos dois comentarios o registro gerou.

    As duas grafias da origem contam como geradas (`_Generated.spellings`), e o que se escreve e
    a do lugar: a da marca `{[#]}` leva o nome do PDF, a de cima de um bloco nao. O comentario de
    uma marca gravada antes desta fase ganha o nome ao ser reescrito.
    """
    if span is None:
        return []
    start, end = span
    current = text[start:end]
    variant = 1 if " | problemas: " in current else 0
    if current not in (*old.spellings(variant), *new.spellings(variant)):
        return None
    return [(start, end, (new.mark_comments if mark else new.comments)[variant])]


def _rewrite_comment(text: str, place: DiagramPlace, old: _Generated, new: _Generated) -> TextEdit | None:
    """O comentario da marca `{[#]}` com o que o registro revisado gera; None se nao ha o que trocar.

    Sem FEN e sem marca de revisao: `diagram_merge` tirou o bloco do texto, e o comentario e
    tudo o que restou deste diagrama ali. A regra e a do bloco -- so se reescreve o que ainda
    diz o que o registro de antes gerou (ou ja diz o de depois) --, e por isso o comentario
    mudado a mao fica como esta.
    """
    swaps = _comment_swaps(text, (place.start, place.end), old, new, mark=True)
    if not swaps:
        return None
    start, end, value = swaps[0]
    return None if value == text[start:end] else TextEdit(start, end, value)


def _block_comment(text: str, block: re.Match[str], record: Record) -> tuple[int, int] | None:
    """O comentario deste diagrama junto do bloco dele: na linha abaixo, ou na linha de cima.

    Os dois lugares em que o programa o escreve, e so eles. O reconhecimento do PDF inteiro o
    poe **abaixo** do bloco, que e onde ele cai dentro da partida que o `[FEN]` dele abre
    (`ui/controllers/full_pdf.py`). A leitura de uma pagina insere no cursor e o poe acima
    (`diagram_block`), e e ali que ele esta em todo projeto gravado antes desta fase.

    Movido para longe do bloco, ele nao e procurado: o mesmo diagrama pode ter comentario em
    mais de um lugar do texto -- a marca `{[#]}` de uma conversao anterior e um deles --, e
    nada diz que o de longe e o deste bloco.
    """
    return _comment_below(text, block.end(), record) or _comment_above(text, block.start(), record)


def _comment_below(text: str, block_end: int, record: Record) -> tuple[int, int] | None:
    """O comentario deste diagrama no inicio da linha logo abaixo do cabecalho.

    No inicio da linha, e nao em qualquer lugar dela: o bloco termina em nova linha, e o que o
    reconhecimento integral escreve ali e o comentario e mais nada.
    """
    if not text.startswith(_diagram_label(record), block_end):
        return None
    end = _comment_end(text, record, block_end)
    return None if end is None else (block_end, end)


def _comment_above(text: str, block_start: int, record: Record) -> tuple[int, int] | None:
    """O comentario deste diagrama no fim da linha de cima do cabecalho.

    A leitura de uma pagina insere no cursor, entao o comentario pode vir colado a lances.
    """
    if block_start == 0:
        return None
    end = block_start - 1
    line_start = text.rfind("\n", 0, end) + 1
    start = text.rfind(_diagram_label(record), line_start, end)
    return (start, end) if start >= 0 and _comment_end(text, record, start) == end else None
