"""Um documento e um livro, nao uma partida (SPEC 2.5 -- corrige D6).

O editor mantem **um** texto bruto e **uma lista** de segmentos. O tabuleiro, o
preview e o painel de alertas seguem o segmento que contem o cursor; a
exportacao em lote percorre todos.

Regra de corte: o inicio do documento, toda linha `[Tag "..."]` que venha depois
de movetext ou que repita uma tag do bloco de cabecalhos ainda aberto, e uma
linha separadora configuravel. O separador existe porque, em texto recem-colado de
PDF, os cabecalhos ainda nao foram escritos: `=== Partida 2 ===` e a forma mais
curta de dizer onde uma partida acaba e a outra comeca.

Os segmentos **ladrilham** o documento: todo caractere pertence a exatamente um
segmento. E isso que permite descobrir a partida sob o cursor com uma unica
comparacao de posicao.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import NamedTuple

from .pgn_headers import HEADER_LINE_RE, extract_pgn_headers

# `=== Partida 2 ===`, `----- 2 -----` nao; so a forma com `=`, que nao aparece
# em notacao (um `=` solto e simbolo de igualdade, nunca dois seguidos).
DEFAULT_SEPARATOR_PATTERN = r"^\s*={2,}[^=\n]*={2,}\s*$"

_YEAR_RE = re.compile(r"^(\d{4})")

# O enfeite de uma linha separadora: `=== Partida 2 ===` deixa `Partida 2`. O
# padrao e configuravel, entao a regra vale para qualquer enfeite -- `--- 2 ---`
# tambem deixa `2`.
_SEPARATOR_DECORATION_RE = re.compile(r"^\W+|\W+$")


@dataclass
class GameSegment:
    """Uma partida dentro do texto bruto do livro."""

    index: int
    headers: dict[str, str] = field(default_factory=dict)
    body: str = ""
    # Onde `body` comeca no texto bruto completo -- e o `base_offset` que o
    # normalizador precisa para que todo span da AST seja absoluto.
    raw_offset: int = 0
    # Limites do segmento inteiro, cabecalho e separador incluidos.
    start_offset: int = 0
    end_offset: int = 0
    # Onde comeca o texto da partida propriamente dita: depois da linha
    # separadora, antes do bloco de cabecalhos. E aqui que um cabecalho novo
    # entra -- inseri-lo em `start_offset` o poria **antes** do separador.
    content_offset: int = 0
    title: str = ""

    @property
    def body_end_offset(self) -> int:
        return self.raw_offset + len(self.body)

    def contains(self, position: int) -> bool:
        return self.start_offset <= position < self.end_offset


def _iter_lines(text: str):
    offset = 0
    for line in text.splitlines(keepends=True):
        yield offset, line
        offset += len(line)


class _Boundary(NamedTuple):
    """Onde um segmento comeca, onde o texto dele comeca, e como se chama.

    `start` e `content` so diferem quando o segmento comeca por linhas
    separadoras: elas delimitam, mas nao fazem parte do texto da partida --
    deixa-las no corpo faria o tokenizador ler `===` como tres simbolos de
    avaliacao. `title` e o que estava escrito dentro da ultima delas.
    """

    start: int
    content: int
    title: str


def _cut_at_separator(boundaries: list[_Boundary], offset: int, line: str, *, saw_content: bool) -> None:
    """O que uma linha separadora faz com a lista de limites.

    Separador antes de qualquer conteudo nao abre partida nenhuma: ele so empurra
    o comeco do conteudo e nomeia a partida que ja estava aberta. Sem isso, a
    linha em branco que vem colada de um PDF, ou um segundo separador seguido,
    abriam uma partida sem lance nenhum na lista (R-804).
    """
    title = _SEPARATOR_DECORATION_RE.sub("", line.strip())
    if saw_content:
        boundaries.append(_Boundary(offset, offset + len(line), title))
        return
    open_segment = boundaries[-1]
    boundaries[-1] = _Boundary(
        open_segment.start,
        offset + len(line),
        title or open_segment.title,
    )


def _boundaries(raw_text: str, separator_pattern: str | None) -> list[_Boundary]:
    separator_re = re.compile(separator_pattern) if separator_pattern else None

    boundaries = [_Boundary(0, 0, "")]
    saw_body = False
    saw_content = False
    open_tags: set[str] = set()

    for offset, line in _iter_lines(raw_text):
        stripped = line.strip()
        if not stripped:
            continue
        if separator_re is not None and separator_re.match(stripped):
            _cut_at_separator(boundaries, offset, line, saw_content=saw_content)
            saw_body = False
            saw_content = False
            open_tags = set()
            continue
        # Um cabecalho corta por dois motivos, e nenhum deles e "veio depois de
        # linha em branco". O padrao PGN exige a linha em branco entre partidas,
        # mas arquivo concatenado a mao e texto de OCR nem sempre a trazem -- e
        # ali, fundir as duas partidas produz lance ilegal, que e pior do que
        # qualquer corte errado.
        #
        # `saw_body`: cabecalho depois de movetext e a partida seguinte.
        #
        # `open_tags`: cabecalho que repete uma tag do bloco aberto tambem. O
        # padrao exige nome de tag unico dentro de um bloco, entao o segundo
        # `[Event]` nao e deste bloco -- e e assim que um bloco de diagrama com
        # outro colado embaixo, sem movetext em nenhum dos dois, volta a ser
        # duas partidas. Fundidos, `extract_pgn_headers` ficava com o `[Event]`
        # de um e o `[FEN]` do outro, e a quarentena da exportacao tirava do
        # arquivo, calada, a partida legitima que o diagrama rejeitado levava
        # consigo. Tag que o bloco ainda nao tem nao corta nada: e por isso que
        # a linha em branco no meio de um bloco de tags de OCR continua sem
        # partir a partida ao meio.
        header = HEADER_LINE_RE.match(stripped)
        if header is None:
            saw_body = True
        elif saw_body or header["tag"] in open_tags:
            boundaries.append(_Boundary(offset, offset, ""))
            saw_body = False
            open_tags = {header["tag"]}
        else:
            open_tags.add(header["tag"])
        # Cabecalho tambem e conteudo, e e por isso que `saw_content` existe
        # separado de `saw_body`: um separador depois de um bloco de tags abre
        # partida nova, em vez de empurrar o conteudo para depois dele e apagar
        # essas tags do modelo.
        saw_content = True

    return boundaries


def _titled_headers(headers: dict[str, str], separator_title: str) -> dict[str, str]:
    """O titulo do separador entra como `Event` quando a partida nao tem um.

    `Event` e o rotulo que a lista de partidas, o titulo da exportacao e o nome
    do arquivo ja usam quando faltam os jogadores, entao e onde um nome de
    partida pertence. `White` nao serve: faria do separador um nome de jogador.
    Cabecalho escrito no texto sempre ganha -- o separador nomeia o que ainda
    nao tem nome.
    """
    title = _clean(separator_title)
    if not title or _clean(headers.get("Event")):
        return headers
    return headers | {"Event": title}


def split_games(
    raw_text: str,
    separator_pattern: str | None = DEFAULT_SEPARATOR_PATTERN,
) -> list[GameSegment]:
    """Divide o texto bruto em segmentos. Sempre devolve pelo menos um."""
    boundaries = _boundaries(raw_text, separator_pattern)

    segments: list[GameSegment] = []
    for index, boundary in enumerate(boundaries):
        end_offset = boundaries[index + 1].start if index + 1 < len(boundaries) else len(raw_text)
        chunk = raw_text[boundary.content : end_offset]
        headers, body, consumed = extract_pgn_headers(chunk)
        headers = _titled_headers(headers, boundary.title)

        segments.append(
            GameSegment(
                index=index,
                headers=headers,
                body=body,
                raw_offset=boundary.content + consumed,
                start_offset=boundary.start,
                end_offset=end_offset,
                content_offset=boundary.content,
                title=build_segment_title(index, headers, body),
            )
        )

    return segments


def find_segment_at(segments: list[GameSegment], position: int) -> GameSegment | None:
    """O segmento que contem a posicao. Fora dos limites, o mais proximo."""
    if not segments:
        return None
    if position < segments[0].start_offset:
        return segments[0]
    for segment in segments:
        if segment.contains(position):
            return segment
    return segments[-1]


def index_at(segments: list[GameSegment], position: int) -> int:
    segment = find_segment_at(segments, position)
    return segment.index if segment else 0


# ---------------------------------------------------------------------------
# Titulo automatico
# ---------------------------------------------------------------------------


def _year_of(date_value: str | None) -> str:
    match = _YEAR_RE.match((date_value or "").strip())
    return match.group(1) if match else ""


def _clean(value: str | None) -> str:
    cleaned = (value or "").strip()
    return "" if cleaned in {"", "?", "??"} else cleaned


def _body_snippet(body: str, limit: int = 46) -> str:
    """Primeira linha util do corpo -- serve de titulo enquanto não há cabecalho."""
    for line in body.splitlines():
        text = line.strip().strip("{}").strip()
        if text:
            return text[:limit] + ("..." if len(text) > limit else "")
    return ""


def build_segment_title(index: int, headers: dict[str, str], body: str) -> str:
    """`13. Smyslov - Rudakovsky, Moscou 1945`, com o que houver disponivel."""
    number = index + 1
    label = _players_label(headers) or _clean(headers.get("Event")) or _body_snippet(body)
    return f"{number}. {label}" if label else f"Partida {number}"


def _players_label(headers: dict[str, str]) -> str:
    white = _clean(headers.get("White"))
    black = _clean(headers.get("Black"))
    if not (white or black):
        return ""
    players = f"{white or '?'} - {black or '?'}"
    tail = " ".join(part for part in (_clean(headers.get("Site")), _year_of(headers.get("Date"))) if part)
    return f"{players}, {tail}" if tail else players
