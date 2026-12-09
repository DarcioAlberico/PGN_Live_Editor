"""O texto que o editor escreve para cada diagrama OCR, e a revisao levada a ele depois.

Cada diagrama lido vira um comentario `{ Diagrama OCR ... }` e, na linha seguinte, um
cabecalho PGN com `[FEN]`, `[DiagramOCRSide]` (de onde saiu a vez de jogar, que e o que
permite ao parser deduzi-la quando ninguem a leu) e `[DiagramOCRReview]`. A revisao muda o registro depois;
`sync_reviewed_blocks` leva a mudanca ao texto, mas so onde o texto ainda diz o que foi gerado.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import PureWindowsPath
from typing import Any

from ..chess_diagram_ocr.record_fields import as_float, as_int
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
    diagram = headers.get("DiagramOCR")
    return None if diagram is None else BlockDiagram(headers.get("Site", ""), diagram)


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
#: (`chess_diagram_ocr/semantics.infer_side_to_move`). E o unico que autoriza o parser a
#: deduzir o lado do primeiro lance.
SIDE_SOURCE_DEFAULT = "default"


def side_was_guessed(headers: Mapping[str, str]) -> bool:
    """Este cabecalho de partida diz que o lado a jogar da `[FEN]` dele foi adivinhado.

    Cabecalho sem a tag -- bloco escrito por uma versao anterior, ou `[FEN]` posto a mao --
    responde `False`: sem saber de onde veio o lado, trocar a vez seria adivinhar duas vezes.
    O valor nao precisa de `unescape_tag_value`: `default` nao tem o que escapar, e qualquer
    outra coisa ja nao autoriza deducao nenhuma.
    """
    return headers.get(DIAGRAM_SIDE_TAG) == SIDE_SOURCE_DEFAULT


def _side_source(record: Record) -> str:
    # Registro gravado antes da R-504 nao tem o campo. `?` em vez de vazio pela mesma razao
    # que o numero do diagrama: a tag diz "nao sei", e nao "lado sem origem".
    return str(record.get("side_source", "")).strip() or "?"


def _site(record: Record) -> str:
    # `PureWindowsPath` separa nos dois: o registro gravado no Windows traz `C:\livros\x.pdf`,
    # e `Path` no Linux devolveria o caminho inteiro como nome -- o `Site` mudaria de maquina
    # para maquina e a ancora do bloco nao casaria mais.
    pdf_name = PureWindowsPath(str(record.get("pdf_path", ""))).name or "PDF"
    return f"{pdf_name} - página {_page(record)}"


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
    fen = escape_tag_value(str(record.get("fen", "")))
    diagram = escape_tag_value(str(record.get("diagram", "?")))
    side_source = escape_tag_value(_side_source(record))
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
            f'[DiagramOCR "{diagram}"]',
            f'[{DIAGRAM_SIDE_TAG} "{side_source}"]',
            f'[DiagramOCRConfidence "{_confidence(record):.4f}"]',
            f'[DiagramOCRReview "{_review_flag(record)}"]',
        ]
    )


def diagram_comment(record: Record, *, problems: bool) -> str:
    """O comentario da linha de cima do cabecalho; a leitura de uma pagina lista tambem os problemas."""
    confidence = f"confiança {_confidence(record):.1%}"
    review = " revisão necessária" if needs_review(record) else ""
    parts = [f"{_diagram_label(record)}{confidence}{review}"]
    if problems:
        parts.append(f"problemas: {', '.join(_comment_safe(item) for item in record.get('problems', [])) or 'nenhum'}")
    parts.append(f"origem: página {_page(record)} }}")
    return " | ".join(parts)


def diagram_block(record: Record) -> str:
    """O diagrama como o editor o escreve no texto: o comentario e, abaixo, o cabecalho.

    Termina em nova linha: inserido no meio do texto, o `[DiagramOCRReview]` nao pode colar
    na linha seguinte -- um cabecalho emendado em lances nao e mais o bloco deste diagrama.
    """
    return diagram_comment(record, problems=True) + "\n" + diagram_header_block(record) + "\n"


def has_block(text: str, record: Record) -> bool:
    """O texto ja tem o bloco deste diagrama, achado pela ancora de `sync_reviewed_blocks`.

    E o que decide se o FEN de um diagrama ja tem onde morar no texto. Sem isto, o duplo
    clique gravava a posicao na partida sob o cursor -- outra partida, e sem a ancora que
    liga o FEN ao diagrama, entao nenhuma revisao depois chegava nele.
    """
    anchor = (_site(record), str(record.get("diagram", "?")))
    return any(found[0] == anchor for block in _HEADER_BLOCK_RE.finditer(text) if (found := _block_anchor(text, block)))


@dataclass(frozen=True)
class _Generated:
    """O que a revisao pode mudar no bloco que um registro gerou."""

    fen: str
    flag: str
    side_source: str
    """De onde veio o lado a jogar. A revisao a mao o torna `manual`, e e por esta tag que o
    parser para de deduzir a vez de um bloco que a pessoa ja conferiu."""
    comments: tuple[str, str]
    """O comentario sem e com a lista de problemas (PDF inteiro, leitura de uma pagina)."""

    @classmethod
    def of(cls, record: Record) -> _Generated:
        return cls(
            str(record.get("fen", "")),
            _review_flag(record),
            _side_source(record),
            (diagram_comment(record, problems=False), diagram_comment(record, problems=True)),
        )


@dataclass(frozen=True)
class BlockSync:
    """O que levar a revisao ao texto pede: uma edicao por bloco, e os blocos que ficam como estao."""

    edits: list[TextEdit]
    left_alone: list[Record]
    """O registro revisado de cada bloco deixado como estava."""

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
    """
    by_anchor = _changed_by_anchor(changes)
    edits: list[TextEdit] = []
    left_alone: list[Record] = []
    if not by_anchor:
        return BlockSync(edits, left_alone)

    for block in _HEADER_BLOCK_RE.finditer(text):
        found = _block_reviews(text, block, by_anchor)
        if found is None:
            continue
        tags, reviews = found
        # Dois registros com o mesmo cabecalho (o mesmo nome de PDF em pastas diferentes):
        # nada no texto diz de qual deles e o bloco.
        replacement = _rewrite(text, block.start(), tags, *reviews[0]) if len(reviews) == 1 else None
        if replacement is None:
            left_alone.append(reviews[0][2])
        elif replacement.replacement != text[replacement.start : replacement.end]:
            edits.append(replacement)
    return BlockSync(edits, left_alone)


# (o que o registro de antes gerou, o que o de depois gera, o registro de depois)
_Review = tuple[_Generated, _Generated, Record]
_Tags = dict[str, list[re.Match[str]]]


def _changed_by_anchor(changes: Iterable[tuple[Record, Record]]) -> dict[tuple[str, str], list[_Review]]:
    """As revisoes que mudam o texto gerado, pelo cabecalho (`Site`, `DiagramOCR`) do bloco."""
    by_anchor: dict[tuple[str, str], list[_Review]] = {}
    for before, after in changes:
        old, new = _Generated.of(before), _Generated.of(after)
        if old != new:
            by_anchor.setdefault((_site(after), str(after.get("diagram", "?"))), []).append((old, new, after))
    return by_anchor


def _block_anchor(text: str, block: re.Match[str]) -> tuple[tuple[str, str], _Tags] | None:
    """A ancora (`Site`, `DiagramOCR`) do bloco e os cabecalhos dele; None se ele nao e de um diagrama."""
    if '[DiagramOCR "' not in block.group():
        return None
    tags: _Tags = {}
    for line in _TAG_LINE_RE.finditer(text, block.start(), block.end()):
        tags.setdefault(line["tag"], []).append(line)
    sites, diagrams = tags.get("Site", []), tags.get("DiagramOCR", [])
    if len(sites) != 1 or len(diagrams) != 1:
        return None
    # O valor chega do texto com o escape que `diagram_header_block` escreveu; a
    # ancora que o registro monta nao tem escape nenhum.
    return (unescape_tag_value(sites[0]["value"]), unescape_tag_value(diagrams[0]["value"])), tags


def _block_reviews(
    text: str, block: re.Match[str], by_anchor: dict[tuple[str, str], list[_Review]]
) -> tuple[_Tags, list[_Review]] | None:
    """Os cabecalhos do bloco e as revisoes do diagrama dele; None se o bloco nao e de um diagrama revisado."""
    found = _block_anchor(text, block)
    if found is None:
        return None
    anchor, tags = found
    reviews = by_anchor.get(anchor)
    return None if reviews is None else (tags, reviews)


def _rewrite(
    text: str, block_start: int, tags: _Tags, old: _Generated, new: _Generated, after: Record
) -> TextEdit | None:
    """O bloco com o FEN, a marca e o comentario do registro revisado; None se a pessoa os mudou."""
    fens, flags = tags.get("FEN", []), tags.get("DiagramOCRReview", [])
    if len(fens) != 1 or len(flags) != 1:
        return None
    fen, flag = fens[0], flags[0]
    # O FEN esta escapado no texto e cru no registro, nos dois sentidos. A marca
    # de revisao sai de `_REVIEW_FLAGS` e nao tem o que escapar.
    if unescape_tag_value(fen["value"]) not in (old.fen, new.fen) or flag["value"] not in (old.flag, new.flag):
        return None
    swaps = [(*fen.span("value"), escape_tag_value(new.fen)), (*flag.span("value"), new.flag)]
    # A origem do lado anda junto do FEN: a revisao a mao troca os dois de uma vez
    # (`diagram_review.apply_manual_fen`), e deixada em `default` ela faria o parser deduzir a
    # vez de um bloco ja conferido. Bloco sem a tag -- escrito por uma versao anterior -- segue
    # valendo como esta: exigi-la aqui tiraria a revisao de todo projeto antigo.
    sides = tags.get(DIAGRAM_SIDE_TAG, [])
    if len(sides) == 1:
        side = sides[0]
        if unescape_tag_value(side["value"]) not in (old.side_source, new.side_source):
            return None
        swaps.append((*side.span("value"), escape_tag_value(new.side_source)))
    comment = _comment_above(text, block_start, after)
    if comment is not None:
        start, end = comment
        variant = 1 if " | problemas: " in text[start:end] else 0
        if text[start:end] not in (old.comments[variant], new.comments[variant]):
            return None
        swaps.append((start, end, new.comments[variant]))
    # Uma edicao so, do primeiro trecho trocado ao ultimo: o que fica entre eles vai como esta.
    swaps.sort()
    first, last = swaps[0][0], swaps[-1][1]
    pieces: list[str] = []
    cursor = first
    for start, end, value in swaps:
        pieces += [text[cursor:start], value]
        cursor = end
    return TextEdit(first, last, "".join(pieces))


def _comment_above(text: str, block_start: int, record: Record) -> tuple[int, int] | None:
    """O comentario deste diagrama no fim da linha de cima do cabecalho, que e onde o editor o escreve.

    A leitura de uma pagina insere no cursor, entao o comentario pode vir colado a lances. Movido
    para longe do cabecalho, ele nao e procurado: o numero do diagrama e a pagina, sem o PDF, nao
    dizem de quem ele e.
    """
    if block_start == 0:
        return None
    end = block_start - 1
    line_start = text.rfind("\n", 0, end) + 1
    start = text.rfind(_diagram_label(record), line_start, end)
    origin = f"| origem: página {_page(record)} }}"
    return (start, end) if start >= 0 and text.endswith(origin, start, end) else None
