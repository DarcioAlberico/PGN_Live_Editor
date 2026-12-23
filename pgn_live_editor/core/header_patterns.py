"""O padrao de cabecalho de um livro: as linhas que abrem cada partida, ditas pela pessoa.

`book_games` reconhece as formas medidas em quatro livros (`Game # 9`, `GAME 3`,
`Partida 17`, `FINAL 4`). Cada livro novo imprime o cabecalho do seu jeito:

    12
    Kasparov,G – Karpov,A
    World Championship, Moscow 1985 (16)
    Sicilian Defence [B44]

e la a regra fixa nao acha nada: os jogadores viram comentario. Aqui a pessoa
escreve o padrao do livro, uma linha do padrao por linha impressa, com o lugar
de cada tag entre chaves:

    {Round}
    {White} – {Black}
    {Event}, {Site} {Date} ({Round})
    {Opening} [{ECO}]

O que esta fora das chaves e literal, com tres folgas que a pagina impressa
pede: qualquer espaco casa com qualquer espaco, a pontuacao aceita espaco dos
dois lados, e qualquer traco (`-`, `–`, `—`) casa com qualquer outro. Letras
casam sem olhar maiuscula. `{_}` le um trecho e o descarta.

Cada tag conhecida le so o que ela pode ser: `{Date}` le uma data ou um ano,
`{WhiteElo}` tres ou quatro digitos, `{ECO}` o codigo, `{Round}` um numero,
`{White}`/`{Black}` texto que comeca por letra. E isso que deixa
`{Event} {Date}` ler `World Championship Moscow 1985` sem cortar o evento na
primeira palavra. Tag desconhecida le qualquer texto.

A linha do padrao marcada como opcional pode faltar na pagina. Entre duas
linhas do padrao pode haver enfeite -- linha em branco, marcador de pagina
(`{ PDF página 17 }`), numero de pagina --, como em `book_games`.

O padrao mora no projeto (`ProjectState.header_patterns`) e num `.json` que a
linha de comando le; o formato e o de `pattern_from_json`.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import PureWindowsPath

from .pgn_headers import SEVEN_TAG_ROSTER, normalize_pgn_date, normalize_pgn_result, tag_block


class HeaderPatternError(ValueError):
    """Padrao que nao da para ler; a mensagem diz o que esta errado, para a pessoa."""


# ----------------------------------------------------------------------
# O que cada tag le
# ----------------------------------------------------------------------

#: Texto que comeca por algo que nao e espaco, o mais curto possivel: quem
#: decide onde ele acaba e o literal que vem depois, ou o fim da linha.
_TEXT = r"\S.*?"
#: Nome de jogador: comeca por letra. E o que impede `{White}` de ler `128`.
_NAME = r"[^\W\d_].*?"
#: `1985`, `1985.03.12`, `12.03.1985`, `1971/72`.
_DATE = r"\d{1,2}[./-]\d{1,2}[./-]\d{4}|\d{4}(?:[./-]\d{1,2}(?:[./-]\d{1,2})?|/\d{2,4})?"
#: `16`, `3.2`.
_ROUND = r"\d{1,4}(?:\.\d{1,3})*"
#: `1-0`, `½–½`, `1/2-1/2`, `0:1`.
_RESULT = r"(?:1/2|½|1|0)\s*[-–—−:]\s*(?:1/2|½|1|0)"

#: O que cada tag conhecida le. A chave e o nome em minusculas; o nome que vai
#: para o PGN e o de `_CANONICAL`.
_SLOT_PATTERNS = {
    "white": _NAME,
    "black": _NAME,
    "whiteelo": r"\d{3,4}",
    "blackelo": r"\d{3,4}",
    "eco": r"[A-Ea-e]\d\d",
    "date": _DATE,
    "eventdate": _DATE,
    "round": _ROUND,
    "result": _RESULT,
}

#: As tags que o PGN escreve com maiuscula no meio: `{whiteelo}` sai `WhiteElo`.
_CANONICAL = {
    tag.lower(): tag
    for tag in (
        *SEVEN_TAG_ROSTER,
        "WhiteElo",
        "BlackElo",
        "WhiteTitle",
        "BlackTitle",
        "WhiteTeam",
        "BlackTeam",
        "ECO",
        "Opening",
        "Variation",
        "Annotator",
        "EventDate",
        "TimeControl",
    )
}

#: O trecho que se le e se joga fora. Sozinho numa linha, e "qualquer linha
#: aqui": a linha impressa que muda de partida para partida e nao vira tag.
IGNORE = "_"
_IGNORED = r"\S.*?"

#: Nome de tag que o PGN aceita.
_TAG_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
_SLOT_RE = re.compile(r"\{([^{}]*)\}")
_DASHES = "-–—−"
#: A pontuacao que aceita espaco dos dois lados. O resto (letras, digitos,
#: `#`) e literal exato, sem folga.
_PUNCTUATION = set(",.;:()[]/<>«»\"'!?*+=&|") | set(_DASHES)

#: O lance numerado (`1.e4`, `12...Cf6`, `5.O-O`, `3.Nxd5`), com as letras de peca
#: dos seis idiomas da notacao. A linha que o traz e de lances, nao de cabecalho.
MOVE_LINE_RE = re.compile(r"(?<![\w.])\d{1,3}\s*\.{1,3}\s*(?:[KQRBNDTCALSF]?[a-h]?[1-8]?x?[a-h][1-8]|O-O|0-0)")

#: Linha que nao interrompe o padrao: o marcador de pagina que o leitor de PDF
#: escreve (`{ PDF página 17 }`) e o numero de pagina impresso. A mesma de
#: `book_games`, que a importa daqui.
FILLER_LINE_RE = re.compile(r"^(?:\{[^{}]*\}|\d{1,4})$")
#: O marcador que o leitor de PDF escreve antes de cada pagina: `{ PDF livro.pdf - página 48 }`,
#: ou `{ PDF página 48 }` no texto de antes da Fase 89. Quem o escreve e `page_mark`.
PAGE_MARK_RE = re.compile(r"\{\s*PDF (?:(?P<book>[^{}\n]+?) - (?=página \d+\s*[:}]))?página (?P<page>\d+)")
_BRACES = str.maketrans("{}", "()")
#: Quantas linhas de enfeite se pulam entre duas linhas do padrao.
FILLER_LIMIT = 4

#: A ordem do bloco: as sete do roster primeiro, como o padrao PGN pede; as
#: outras na ordem em que o padrao as escreveu.
_ROSTER_ORDER = {tag: index for index, tag in enumerate(SEVEN_TAG_ROSTER)}


def page_mark(page: int, book: object = None, note: str = "") -> str:
    """O marcador da pagina, com o nome do livro -- so o nome: a pasta e da maquina de quem leu.

    O numero fica no fim: e pelo algarismo que `comment_joins` e a retomada do
    `book_import` sabem que o marcador nao e frase do livro.
    """
    name = book_name(book)
    return f"{{ PDF {f'{name} - ' if name else ''}página {page}{f': {note}' if note else ''} }}"


def book_name(book: object) -> str:
    """O nome do arquivo do livro como o marcador o escreve: chave fecharia o comentario."""
    # `PureWindowsPath` separa `/` e `\\`: o projeto pode ter vindo de outra maquina.
    return PureWindowsPath(str(book or "")).name.translate(_BRACES)


def canonical_tag(name: str) -> str:
    """`white` -> `White`, `eco` -> `ECO`; tag desconhecida fica como foi escrita."""
    return _CANONICAL.get(name.lower(), name)


# ----------------------------------------------------------------------
# O padrao
# ----------------------------------------------------------------------


@dataclass(frozen=True)
class PatternLine:
    """Uma linha do padrao: o texto como a pessoa o escreveu, e se pode faltar."""

    text: str
    optional: bool = False
    regex: re.Pattern[str] = field(init=False, repr=False, compare=False)
    #: As tags na ordem dos grupos da expressao; `_` nos trechos descartados.
    tags: tuple[str, ...] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        regex, tags = compile_line(self.text)
        object.__setattr__(self, "regex", regex)
        object.__setattr__(self, "tags", tags)

    @property
    def anchors(self) -> bool:
        """A linha le alguma tag ou tem texto fixo: nao casa com qualquer linha."""
        return any(tag != IGNORE for tag in self.tags) or _has_fixed_word(self.text)

    def read(self, line: str) -> dict[str, str] | None:
        """As tags que esta linha do padrao le em `line`, ou None se ela nao casa.

        Linha com lance numerado nunca e cabecalho: sem isso, `{Opening}` opcional
        lia `1.e4 c5 2.Nf3` como nome de abertura e a partida perdia os lances.
        """
        if MOVE_LINE_RE.search(line):
            return None
        match = self.regex.match(line.strip())
        if match is None:
            return None
        values: dict[str, str] = {}
        for tag, raw in zip(self.tags, match.groups(), strict=True):
            if tag == IGNORE or raw is None:
                continue
            value = _tag_value(tag, raw)
            if value:
                values[tag] = value
        return values


@dataclass(frozen=True)
class HeaderPattern:
    """As linhas que abrem uma partida do livro, na ordem em que a pagina as imprime."""

    lines: tuple[PatternLine, ...]
    name: str = ""

    def __post_init__(self) -> None:
        if not self.lines:
            raise HeaderPatternError("O padrão não tem nenhuma linha.")
        if self.lines[0].optional:
            raise HeaderPatternError("A primeira linha do padrão não pode ser opcional: é ela que abre a partida.")
        if not self.lines[0].anchors:
            raise HeaderPatternError(
                "A primeira linha do padrão não pode ser só {_}: ela casaria com qualquer linha do livro."
            )
        seen: set[str] = set()
        for line in self.lines:
            for tag in line.tags:
                if tag == IGNORE:
                    continue
                if tag in seen:
                    raise HeaderPatternError(f"A tag {{{tag}}} aparece duas vezes no padrão.")
                seen.add(tag)
        if not seen:
            raise HeaderPatternError("O padrão não lê nenhuma tag: escreva ao menos uma, como {White}.")

    @property
    def label(self) -> str:
        return self.name or " / ".join(line.text for line in self.lines)

    def match_at(self, lines: Sequence[str], index: int) -> PatternMatch | PatternMiss | None:
        """O bloco que comeca em `lines[index]`.

        None quando a primeira linha do padrao nao casa ali; `PatternMiss` quando ela
        casa mas uma linha obrigatoria de baixo nao -- e o "quase" da previa, que mostra
        a pessoa onde o padrao precisa de folga.
        """
        first = self.lines[0].read(lines[index]) if index < len(lines) else None
        if first is None:
            return None
        headers = dict(first)
        filler: list[str] = []
        cursor = index + 1
        matched = 1
        for number, pattern_line in enumerate(self.lines[1:], start=2):
            found = _find_line(pattern_line, lines, cursor)
            if found is None:
                if pattern_line.optional:
                    continue
                return PatternMiss(
                    start=index,
                    failed_line=min(_next_content(lines, cursor), len(lines) - 1),
                    pattern_line=number,
                    matched_lines=matched,
                )
            at, values, skipped = found
            headers |= values
            filler += skipped
            cursor = at + 1
            matched += 1
        return PatternMatch(start=index, end=cursor, headers=_ordered(headers, self), filler=filler)


@dataclass(frozen=True)
class PatternMatch:
    """Um bloco de cabecalho que o padrao leu: as linhas `start` ate `end` (exclusive)."""

    start: int
    end: int
    headers: dict[str, str]
    #: O enfeite que estava entre as linhas do bloco; volta ao texto depois dele.
    filler: list[str] = field(default_factory=list)

    def header_lines(self) -> list[str]:
        """O bloco `[Tag "valor"]`, com a linha em branco que o fecha."""
        return tag_block(self.headers)


@dataclass(frozen=True)
class PatternMiss:
    """A primeira linha do padrao casou, mas a linha `pattern_line` do padrao nao."""

    start: int
    #: A linha do texto onde a linha do padrao era esperada.
    failed_line: int
    #: O numero (contado de 1) da linha do padrao que nao casou.
    pattern_line: int
    #: Quantas linhas do padrao casaram antes dela.
    matched_lines: int


def _find_line(
    pattern_line: PatternLine, lines: Sequence[str], start: int
) -> tuple[int, dict[str, str], list[str]] | None:
    """A proxima linha que `pattern_line` le, pulando enfeite; e o enfeite pulado.

    A linha e tentada **antes** de ser pulada como enfeite: `{Round}` sozinho numa
    linha tem a forma de numero de pagina, e e a linha do padrao que decide.
    """
    skipped: list[str] = []
    cursor = start
    while cursor < len(lines) and len(skipped) <= FILLER_LIMIT:
        values = pattern_line.read(lines[cursor])
        if values is not None:
            return cursor, values, skipped
        if not is_filler(lines[cursor]):
            return None
        skipped.append(lines[cursor])
        cursor += 1
    return None


def _next_content(lines: Sequence[str], start: int) -> int:
    """A primeira linha com texto a partir de `start` (o lugar a mostrar num "quase")."""
    cursor = start
    while cursor < len(lines) and not lines[cursor].strip():
        cursor += 1
    return cursor


def is_filler(line: str) -> bool:
    """Linha em branco, marcador de pagina ou numero de pagina."""
    stripped = line.strip()
    return not stripped or FILLER_LINE_RE.match(stripped) is not None


def _ordered(headers: dict[str, str], pattern: HeaderPattern) -> dict[str, str]:
    written = [tag for line in pattern.lines for tag in line.tags if tag in headers]
    order = sorted(written, key=lambda tag: (_ROSTER_ORDER.get(tag, len(_ROSTER_ORDER)), written.index(tag)))
    return {tag: headers[tag] for tag in order}


def _tag_value(tag: str, raw: str) -> str:
    """O valor da tag como o PGN o escreve: data e resultado normalizados, o resto limpo."""
    value = raw.strip().strip(",;:").strip()
    if tag in ("Date", "EventDate"):
        # `1985/86` e a temporada, nao o mes 86: vale o ano em que ela comeca.
        season = re.fullmatch(r"(\d{4})/\d{2,4}", value)
        normalized = normalize_pgn_date(season[1] if season else value)
        if normalized.startswith("????"):
            year = re.search(r"\d{4}", value)
            return f"{year[0]}.??.??" if year else ""
        return normalized
    if tag == "Result":
        return normalize_pgn_result(re.sub(f"[{_DASHES}:]", "-", re.sub(r"\s+", "", value)))
    if tag == "ECO":
        return value.upper()
    return value


# ----------------------------------------------------------------------
# Do texto do padrao a expressao
# ----------------------------------------------------------------------


def compile_line(text: str) -> tuple[re.Pattern[str], tuple[str, ...]]:
    """A expressao que le uma linha do padrao, e as tags na ordem dos grupos dela."""
    if not text.strip():
        raise HeaderPatternError("Linha do padrão vazia.")
    parts: list[str] = []
    tags: list[str] = []
    position = 0
    for slot in _SLOT_RE.finditer(text):
        parts.append(_literal(text[position : slot.start()]))
        name = slot[1].strip()
        if name != IGNORE and not _TAG_NAME_RE.match(name):
            raise HeaderPatternError(
                f"'{{{slot[1]}}}' não é nome de tag: use letras, dígitos e _ (como {{White}}), ou {{_}} para descartar."
            )
        tag = name if name == IGNORE else canonical_tag(name)
        parts.append(f"({_IGNORED if tag == IGNORE else _SLOT_PATTERNS.get(tag.lower(), _TEXT)})")
        tags.append(tag)
        position = slot.end()
    parts.append(_literal(text[position:]))
    if not tags and not _has_fixed_word(text):
        raise HeaderPatternError(f"A linha '{text}' não lê tag nenhuma nem tem texto fixo para reconhecer.")
    return re.compile(r"\s*".join(["^", "".join(parts), "$"]), re.DOTALL), tuple(tags)


def _has_fixed_word(text: str) -> bool:
    return re.search(r"\w", _SLOT_RE.sub("", text)) is not None


def _literal(text: str) -> str:
    """O texto fixo da linha, com as folgas da pagina impressa."""
    if "{" in text or "}" in text:
        raise HeaderPatternError(f"Chave solta no padrão: '{text.strip()}'. Cada tag é {{Nome}}, com as duas chaves.")
    pieces: list[str] = []
    for token in re.findall(r"\s+|[^\s]", text):
        if token.isspace():
            pieces.append(" ")
        elif token in _DASHES:
            pieces.append(f"P[{_DASHES}]")
        elif token in _PUNCTUATION:
            pieces.append("P" + re.escape(token))
        else:
            pieces.append("W" + (f"[{token.lower()}{token.upper()}]" if token.isalpha() else re.escape(token)))
    return _join_literal(pieces)


def _join_literal(pieces: list[str]) -> str:
    """Espaco vira `\\s+`; pontuacao absorve o espaco dos lados (`\\s*`)."""
    out: list[str] = []
    for index, piece in enumerate(pieces):
        if piece == " ":
            neighbours = pieces[index - 1 : index] + pieces[index + 1 : index + 2]
            if not any(neighbour.startswith("P") for neighbour in neighbours):
                out.append(r"\s+")
            continue
        kind, body = piece[0], piece[1:]
        out.append(rf"\s*{body}\s*" if kind == "P" else body)
    return "".join(out)


# ----------------------------------------------------------------------
# JSON
# ----------------------------------------------------------------------


def pattern_from_json(payload: object) -> HeaderPattern:
    """O padrao de um objeto JSON.

    ``{"nome": "Livro X", "linhas": ["{Round}", "{White} – {Black}",
    {"padrao": "{Opening} [{ECO}]", "opcional": true}]}``: cada linha e o texto do
    padrao, ou um objeto com ele e a marca de opcional.
    """
    if not isinstance(payload, dict):
        raise HeaderPatternError('O padrão é um objeto com "linhas".')
    raw_lines = payload.get("linhas")
    if not isinstance(raw_lines, list):
        raise HeaderPatternError('O padrão precisa de "linhas": uma lista com o texto de cada linha.')
    lines: list[PatternLine] = []
    for number, entry in enumerate(raw_lines, start=1):
        if isinstance(entry, str):
            lines.append(PatternLine(entry))
        elif isinstance(entry, dict) and isinstance(entry.get("padrao"), str):
            lines.append(PatternLine(entry["padrao"], optional=bool(entry.get("opcional", False))))
        else:
            raise HeaderPatternError(f'A linha {number} do padrão não é texto nem {{"padrao": ...}}.')
    name = payload.get("nome", "")
    return HeaderPattern(lines=tuple(lines), name=name if isinstance(name, str) else "")


def pattern_to_json(pattern: HeaderPattern) -> dict[str, object]:
    """O inverso de `pattern_from_json`: o que o projeto e o `.json` gravam."""
    lines: list[object] = [
        {"padrao": line.text, "opcional": True} if line.optional else line.text for line in pattern.lines
    ]
    payload: dict[str, object] = {"linhas": lines}
    if pattern.name:
        payload = {"nome": pattern.name} | payload
    return payload


def patterns_from_json(payload: object) -> list[HeaderPattern]:
    """Um padrao ou uma lista deles (o livro que muda de formato no meio)."""
    if isinstance(payload, list):
        return [pattern_from_json(entry) for entry in payload]
    return [pattern_from_json(payload)]


# ----------------------------------------------------------------------
# No texto inteiro
# ----------------------------------------------------------------------


def match_patterns(
    patterns: Sequence[HeaderPattern], lines: Sequence[str], index: int
) -> tuple[PatternMatch | None, list[PatternMiss]]:
    """O primeiro padrao que le um bloco em `lines[index]`, e os "quase" dos anteriores."""
    misses: list[PatternMiss] = []
    for pattern in patterns:
        result = pattern.match_at(lines, index)
        if isinstance(result, PatternMatch):
            return result, misses
        if isinstance(result, PatternMiss):
            misses.append(result)
    return None, misses


def apply_to_block(
    patterns: Sequence[HeaderPattern], lines: Sequence[str], start: int = 0
) -> tuple[list[str], int] | None:
    """O bloco selecionado com o cabecalho que o padrao le no lugar das linhas impressas.

    Devolve as linhas novas e quantas tags entraram, ou None quando nenhum padrao le o
    bloco. `start` e a linha do bloco onde o padrao comeca: as de cima (`***`, linha em
    branco) a pessoa deixou fora dele, e elas ficam no texto. Como na conversao de livro,
    vale o primeiro cabecalho de cima para baixo: outro padrao do projeto pode ler desde
    uma delas. Tambem como la, o enfeite que estava entre as linhas do cabecalho e o que
    vinha depois dele na selecao ficam. Sem o separador `=== ===` da conversao: o bloco
    `[Tag "valor"]` sozinho ja abre a partida no editor.
    """
    for index in range(start + 1):
        match, _misses = match_patterns(patterns, lines, index)
        if match is not None:
            new_lines = [*lines[:index], *match.header_lines(), *match.filler, *lines[match.end :]]
            return new_lines, len(match.headers)
    return None


def document_lines(text: str) -> list[str]:
    """As linhas do documento, contadas como o editor as conta: so o `\n` quebra.

    `splitlines` tambem quebra no `\x0c` que o extrator de PDF deixa, e a linha 40 da
    previa deixaria de ser a linha 40 do editor.
    """
    # O `\r` do arquivo gravado no Windows sai junto: o editor nao o tem, mas a linha de
    # comando le o arquivo como ele esta no disco.
    return [line.removesuffix("\r") for line in text.split("\n")]


def selected_lines(text: str, start: int, end: int) -> tuple[int, list[str]]:
    """As linhas inteiras que a selecao `start:end` toca, e o indice da primeira.

    A selecao que termina logo depois de um `\n` -- a linha inteira marcada com o
    mouse -- nao leva a linha de baixo.
    """
    if end > start and text[end - 1 : end] == "\n":
        end -= 1
    first = text.count("\n", 0, start)
    last = text.count("\n", 0, end)
    return first, document_lines(text)[first : last + 1]


def line_span(text: str, index: int) -> tuple[int, int]:
    """Onde comeca e onde acaba (sem o `\n`) a linha `index` do documento."""
    start = 0
    for _ in range(index):
        found = text.find("\n", start)
        if found < 0:
            return len(text), len(text)
        start = found + 1
    end = text.find("\n", start)
    return start, len(text) if end < 0 else end


@dataclass
class PatternScan:
    """Os blocos que os padroes leem num texto, e os que quase casaram."""

    matches: list[PatternMatch] = field(default_factory=list)
    misses: list[PatternMiss] = field(default_factory=list)


def scan_text(text: str, patterns: Iterable[HeaderPattern]) -> PatternScan:
    """A previa: onde os padroes abririam partida, sem mexer no texto.

    Um "quase" so conta quando ao menos duas linhas do padrao casaram: so a
    primeira, quando ela e `{Round}`, casa com todo numero solto do livro.
    """
    chosen = list(patterns)
    lines = document_lines(text)
    scan = PatternScan()
    index = 0
    while index < len(lines):
        match, misses = match_patterns(chosen, lines, index)
        if match is None:
            # O "quase" de um padrao nao conta quando outro padrao leu o bloco.
            scan.misses += [miss for miss in misses if miss.matched_lines >= 2]
        if match is not None:
            scan.matches.append(match)
            index = match.end
        else:
            index += 1
    return scan


# ----------------------------------------------------------------------
# A sugestao a partir do exemplo
# ----------------------------------------------------------------------

#: `12`: o numero sozinho na linha.
_SUGGEST_NUMBER_RE = re.compile(r"^\d{1,4}\.?$")
#: A marca de numero entre a palavra e o numero: `#`, `N.º`, `Nº`, `N°` (o grau que o OCR
#: troca pelo ordinal), `No.`, `Nr.`, `Núm.`.
_SUGGEST_NUMBER_MARK = r"(?:#|(?i:n\s*\.?\s*[º°o]\.?|nr\.?|n[úu]m\.?|n\.))"
#: `Game # 9`, `PARTIDA 17`, `Jogo 3.`, `Partida N.º 61`: a palavra que nomeia a partida e o
#: numero dela. A marca impressa fica no padrao, como texto fixo.
_SUGGEST_TITLE_RE = re.compile(
    rf"^(?P<word>[^\W\d_]+)(?P<gap>\s*(?:{_SUGGEST_NUMBER_MARK}\s*)?)(?P<number>\d{{1,4}})\.?$"
)
#: Um lado da linha de jogadores: comeca por letra, sem digito nem parentese.
_SUGGEST_SIDE = r"[^\W\d_][^()\d]*?"
_SUGGEST_ELO = r"(?:\s*\((?P<{side}>\d{{3,4}})\))?"
#: A rodada antes dos jogadores: `(23) `, `[23] `, `23. `, `23 `. A pontuacao impressa fica no padrao.
_SUGGEST_ROUND_LEAD = r"(?:(?:(?P<open>[(\[])\s*)?(?P<round>\d{1,4})\s*(?P<close>(?(open)[)\]]|\.?))\s+)?"
#: `Kasparov,G – Karpov,A`, `A.Shirov (2740) – V.Anand (2770) C42`, `(23) Ferraz, G. - Quintela, A.`,
#: `E. GELLER x V. SMYSLOV`. O separador e o traco ou o `x`, com espaco dos dois lados: sem
#: ele, `Znosko-Borovsky` seria dois jogadores, e `Alex` teria um `x` no meio.
_SUGGEST_PLAYERS_RE = re.compile(
    rf"^{_SUGGEST_ROUND_LEAD}(?P<white>{_SUGGEST_SIDE}){_SUGGEST_ELO.format(side='welo')}\s+(?P<sep>[{_DASHES}xX])\s+"
    rf"(?P<black>{_SUGGEST_SIDE}){_SUGGEST_ELO.format(side='belo')}(?:\s+(?P<eco>[A-E]\d\d))?\.?$"
)
#: `Moscow 1985`, `Vilnius, 1912`, `World Championship, Moscow 1985 (16)`.
_SUGGEST_EVENT_RE = re.compile(
    rf"^(?P<head>.*?[^\W\d_].*?)(?P<sep>\s*,\s*|\s+)(?:{_DATE})(?P<round>\s*\(\s*\d{{1,3}}(?:\.\d{{1,3}})?\s*\))?\.?$"
)
#: `Sicilian Defence [B44]`, `Defesa Francesa (C00)`, `Ruy Lopez C60`.
_SUGGEST_OPENING_RE = re.compile(
    r"^(?P<name>[^\W\d_][^\[\]()\d]*?)\s*(?P<eco>\[[A-E]\d\d\]|\([A-E]\d\d\)|[A-E]\d\d)\.?$"
)
#: `Notes by G.Kasparov`, `Notas de Fulano`: o comentarista, depois das palavras que o anunciam.
_SUGGEST_ANNOTATOR_RE = re.compile(
    r"^(?P<lead>(?:notes?|annotated|annotations?|comments?)\s+by|notas?\s+(?:de|por)|comentários?\s+(?:de|por)"
    r"|anotad[ao]s?\s+por)\s+(?P<name>\S.*)$",
    re.IGNORECASE,
)
#: `[D61]`, `(D61)`, `D61`: o ECO sozinho na linha.
_SUGGEST_ECO_RE = re.compile(r"^(?P<eco>\[[A-E]\d\d\]|\([A-E]\d\d\)|[A-E]\d\d)\.?$")
#: `1921`: o ano sozinho. Tem a forma de numero de pagina, mas no cabecalho e a data da
#: partida; a pagina de verdade (`45`) segue enfeite, porque `{Date}` pede quatro digitos.
_SUGGEST_YEAR_RE = re.compile(r"^(?:1[5-9]|20)\d\d$")
#: As palavras que dizem que a linha e o nome de uma abertura, e nao uma cidade.
_SUGGEST_OPENING_WORD_RE = re.compile(
    r"\b(?:defesa|defen[cs]e|d[ée]fense|defensa|verteidigung|gambit[oe]?|abertura|opening|apertura|"
    r"ataque|attack|angriff|variante|variation|varia[çc][ãa]o|sistema|system)\b",
    re.IGNORECASE,
)
#: As palavras que dizem que a linha nomeia um torneio, e nao so a cidade: `Ptuj zonal 1995`.
_SUGGEST_EVENT_WORD_RE = re.compile(
    r"\b(?:torneio|torneo|tournoi|tournament|turnier|tourney|campeonato|championships?|meisterschaft|"
    r"championnat|ch\.?|cup|copa|coupe|pokal|taça|open|aberto|abierto|memorial|match|olymp\w*|olimp\w*|"
    r"zonal|interzonal|candidat\w*|kandidat\w*|festival|congress\w*|congresso|liga|league|bundesliga|team|"
    r"equipes|equipas|mundial|world|national|nacional|junior|júnior|juniores|women|feminino|rapid|rápido|"
    r"blitz|simul\w*|masters?|invitational|jubilee|grand\s+prix|gp)\b",
    re.IGNORECASE,
)
#: Quantas palavras a cidade sozinha pode ter: `Havana`, `Rio de Janeiro`, `Wijk aan Zee`.
_SUGGEST_CITY_WORDS = 4
#: Texto sem digito: o nome da abertura que o livro imprime abaixo do evento.
_SUGGEST_WORDS_RE = re.compile(r"^[^\W\d_][^\d]*$")


@dataclass(frozen=True)
class SuggestedLine:
    """O padrao que a sugestao propoe para uma linha impressa do exemplo."""

    printed: str
    #: O texto da linha do padrao; vazio quando a linha impressa nao entra no padrao
    #: (linha em branco, enfeite de pagina, simbolos antes da primeira linha).
    text: str
    optional: bool = False
    #: A regra nao reconheceu a forma da linha e chutou: o texto impresso na primeira, `{Opening}`
    #: opcional, `{_}`, ou fora do padrao um numero sozinho (pagina ou ano?). E onde a IA pode ajudar.
    guess: bool = False


def suggest_pattern(printed_lines: Sequence[str]) -> list[SuggestedLine]:
    """Um primeiro padrao para o bloco de exemplo, uma linha do padrao por linha impressa.

    E so o ponto de partida do dialogo: a pessoa corrige o que a sugestao errou, e a
    previa no livro inteiro decide. Cada forma reconhecida vira a linha do padrao com as
    tags dela; tag ja usada numa linha de cima vira `{_}`, porque o padrao nao le a mesma
    tag duas vezes. Linha que nao tem forma conhecida vira `{_}` -- "qualquer linha
    aqui" --, menos a primeira, que fica com o texto impresso: e ela que abre a partida.
    Linha so de simbolos (`***`) antes dela e enfeite e fica fora do padrao.
    """
    used: set[str] = set()
    suggested: list[SuggestedLine] = []
    in_moves = False
    for index, printed in enumerate(printed_lines):
        stripped = printed.strip()
        first = not any(line.text for line in suggested)
        # O cabecalho acaba no primeiro lance: dali em diante e a partida.
        in_moves = in_moves or MOVE_LINE_RE.search(stripped) is not None
        if in_moves or _left_out(stripped, used, first=first):
            # So o numero sozinho e chute: `1921` pode ser o ano, e nao a pagina. Linha em
            # branco e marcador de pagina sao enfeite de certeza.
            suggested.append(SuggestedLine(printed, "", guess=not in_moves and stripped.isdigit()))
            continue
        line = _suggested(printed_lines, index, used, suggested, first=first)
        used |= _tags_read(line.text)
        suggested.append(line)
    return suggested


def _left_out(line: str, used: set[str], *, first: bool) -> bool:
    """Enfeite de pagina que fica fora do padrao: nem o ano sozinho, nem o numero que abre o bloco."""
    if first and not _has_fixed_word(_literal_text(line)):
        # `***`, `———`: sem letra nem digito nao ha texto fixo que abra a partida; quem abre e a linha de baixo.
        return True
    year = not first and "Date" not in used and _SUGGEST_YEAR_RE.match(line) is not None
    return is_filler(line) and not year and not (first and _SUGGEST_NUMBER_RE.match(line))


def _suggested(
    printed_lines: Sequence[str], index: int, used: set[str], suggested: Sequence[SuggestedLine], *, first: bool
) -> SuggestedLine:
    """A linha do padrao para `printed_lines[index]`, com a cidade que o ano ao lado revela."""
    printed = printed_lines[index]
    stripped = printed.strip()
    text, optional = _suggest_line(stripped, used, first=first)
    unknown = text in ("{Opening}", "{" + IGNORE + "}")
    if unknown and _is_city(stripped, used) and _beside_year(printed_lines, index, suggested):
        text, optional = "{Site}", False
    tags = compile_line(text)[1]
    guess = not tags or text == "{" + IGNORE + "}" or (text, optional) == ("{Opening}", True)
    return SuggestedLine(printed, text, optional, guess)


def _tags_read(text: str) -> set[str]:
    """As tags que a linha do padrao le, sem o `{_}` que descarta."""
    return set(compile_line(text)[1]) - {IGNORE}


def _is_city(line: str, used: set[str]) -> bool:
    """Palavras sem digito, poucas e sem palavra de abertura, com a cidade ainda por ler."""
    return (
        "Site" not in used
        and _SUGGEST_WORDS_RE.match(line) is not None
        and len(line.split()) <= _SUGGEST_CITY_WORDS
        and _SUGGEST_OPENING_WORD_RE.search(line) is None
    )


def _beside_year(printed_lines: Sequence[str], index: int, suggested: Sequence[SuggestedLine]) -> bool:
    """A linha de cima ou de baixo (sem contar linha em branco) e o ano sozinho, lido como data.

    E o vizinho que diz que `Havana` e a cidade: sozinha, a palavra tanto pode ser cidade
    quanto o nome da abertura que o livro imprime abaixo dos jogadores.
    """
    return _year_above(suggested) or _year_below(printed_lines, index, suggested)


def _year_above(suggested: Sequence[SuggestedLine]) -> bool:
    """A linha de cima, sem contar linha em branco, e o ano sozinho que virou `{Date}`."""
    above = next((line for line in reversed(suggested) if line.printed.strip()), None)
    return above is not None and above.text == "{Date}" and _SUGGEST_YEAR_RE.match(above.printed.strip()) is not None


def _year_below(printed_lines: Sequence[str], index: int, suggested: Sequence[SuggestedLine]) -> bool:
    """A linha de baixo, sem contar linha em branco, e o ano sozinho, e a data ainda nao foi lida."""
    below = next((line.strip() for line in printed_lines[index + 1 :] if line.strip()), "")
    return _SUGGEST_YEAR_RE.match(below) is not None and not any("{Date}" in line.text for line in suggested)


def _slot(tag: str, used: set[str]) -> str:
    return "{_}" if tag in used else "{" + tag + "}"


def _wrapped(code: str, slot: str) -> str:
    """O ECO com os colchetes ou parenteses que a pagina imprimiu em volta: `[D61]` vira `[{ECO}]`."""
    return f"{code[0]}{slot}{code[-1]}" if code[0] in "[(" else slot


#: Escreve a linha do padrao com o que a expressao leu na linha impressa e as tags ja usadas.
_Writer = Callable[[re.Match[str], set[str]], str]


def _slot_after(printed: str, tag: str) -> _Writer:
    """A linha que e um texto impresso e uma tag: `printed` usa os grupos da expressao, como `{word}{gap}`."""
    return lambda match, used: printed.format(**match.groupdict()) + _slot(tag, used)


def _write_eco(match: re.Match[str], used: set[str]) -> str:
    """`[D61]`, `(C00)`, `B44`: o ECO sozinho."""
    return _wrapped(match["eco"], _slot("ECO", used))


def _write_event(match: re.Match[str], used: set[str]) -> str:
    """`World Championship, Moscow 1985 (16)`, `Havana 1921`: o lugar com o ano."""
    text = _event_head(match["head"], used)
    text += ", " if "," in match["sep"] else " "
    text += _slot("Date", used)
    text += f" ({_slot('Round', used)})" if match["round"] else ""
    return text


def _event_head(head: str, used: set[str]) -> str:
    """O que vem antes do ano: o evento e a cidade, a cidade sozinha, ou o evento."""
    if "," in head:
        return f"{_slot('Event', used)}, {_slot('Site', used)}"
    if _is_city(head, used) and _SUGGEST_EVENT_WORD_RE.search(head) is None:
        # `Havana 1921`, `Vilnius, 1912`: a cidade e o ano. Com palavra de torneio, e o evento.
        return _slot("Site", used)
    return _slot("Event", used)


def _write_players(match: re.Match[str], used: set[str]) -> str:
    """`Kasparov,G – Karpov,A`, `E. GELLER x V. SMYSLOV`, com a rodada, o Elo e o ECO impressos."""
    lead = f"{match['open'] or ''}{_slot('Round', used)}{match['close']}"
    text = f"{lead} " if match["round"] else ""
    text += _slot("White", used)
    text += f" ({_slot('WhiteElo', used)})" if match["welo"] else ""
    # O separador impresso: o traco que a pagina usou, ou o `x`.
    text += f" {match['sep']} " + _slot("Black", used)
    text += f" ({_slot('BlackElo', used)})" if match["belo"] else ""
    text += f" {_slot('ECO', used)}" if match["eco"] else ""
    return text


def _write_opening(match: re.Match[str], used: set[str]) -> str:
    """`Sicilian Defence [B44]`: o nome da abertura com o ECO."""
    return f"{_slot('Opening', used)} {_wrapped(match['eco'], _slot('ECO', used))}"


def _always(line: str, used: set[str], first: bool) -> bool:
    return True


def _date_missing(line: str, used: set[str], first: bool) -> bool:
    """O ano sozinho so e a data abaixo da primeira linha, e com a data ainda por ler."""
    return not first and "Date" not in used


def _not_an_opening(line: str, used: set[str], first: bool) -> bool:
    """`Peão Dama — Defesa Nimzovitch` tem traco com espaco dos dois lados, mas e a abertura."""
    return _SUGGEST_OPENING_WORD_RE.search(line) is None


@dataclass(frozen=True)
class _Form:
    """Uma forma conhecida de linha impressa: a expressao que a le e quem escreve a linha do padrao."""

    regex: re.Pattern[str]
    write: _Writer
    #: A linha pode faltar na pagina; a que abre o bloco nunca e opcional.
    optional: bool = False
    #: O ponto final impresso fica no padrao, que sem ele nao leria a propria linha.
    keeps_dot: bool = False
    #: O que a expressao sozinha nao decide: a linha, as tags ja usadas, e se ela abre o bloco.
    fits: Callable[[str, set[str], bool], bool] = _always


#: As formas conhecidas, na ordem em que sao tentadas. A ordem decide quem le a linha que
#: tem duas formas: o ano, o ECO e o evento vem antes do titulo (`D61` e `Moscow 1960` tem a
#: forma de `Partida 17`), e o titulo antes dos jogadores.
_FORMS = (
    # `1921`
    _Form(_SUGGEST_YEAR_RE, _slot_after("", "Date"), fits=_date_missing),
    # `12`, `12.`
    _Form(_SUGGEST_NUMBER_RE, _slot_after("", "Round"), keeps_dot=True),
    _Form(_SUGGEST_ECO_RE, _write_eco, optional=True, keeps_dot=True),
    _Form(_SUGGEST_EVENT_RE, _write_event),
    # `Game # 9`, `Partida N.º 61`, `Jogo 3.`
    _Form(_SUGGEST_TITLE_RE, _slot_after("{word}{gap}", "Round"), keeps_dot=True),
    _Form(_SUGGEST_PLAYERS_RE, _write_players, fits=_not_an_opening),
    _Form(_SUGGEST_OPENING_RE, _write_opening, optional=True),
    # `Notas de Fulano`
    _Form(_SUGGEST_ANNOTATOR_RE, _slot_after("{lead} ", "Annotator"), optional=True),
)


def _suggest_line(line: str, used: set[str], *, first: bool) -> tuple[str, bool]:
    """O texto da linha do padrao e se ela e opcional: a primeira forma que le a linha, ou o chute."""
    for form in _FORMS:
        match = form.regex.match(line) if form.fits(line, used, first) else None
        if match is not None:
            dot = "." if form.keeps_dot and line.endswith(".") else ""
            return form.write(match, used) + dot, form.optional and not first
    return _guess_line(line, used, first=first)


def _guess_line(line: str, used: set[str], *, first: bool) -> tuple[str, bool]:
    """A linha que nenhuma forma leu: a primeira fica como esta, e as outras sao chute."""
    if first:
        return _literal_text(line), False
    words = _SUGGEST_WORDS_RE.match(line) is not None
    tournament = _SUGGEST_EVENT_WORD_RE.search(line) and not _SUGGEST_OPENING_WORD_RE.search(line)
    if words and tournament and "Event" not in used:
        # `Torneio dos Candidatos`: a palavra de torneio diz que e o evento, sem ano ao lado.
        return "{Event}", False
    if words and "Opening" not in used:
        return "{Opening}", True
    return "{_}", False


def _literal_text(line: str) -> str:
    """A linha impressa como texto fixo: as chaves dela nao podem virar tag."""
    return line.replace("{", "(").replace("}", ")")
