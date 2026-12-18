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
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from .pgn_headers import SEVEN_TAG_ROSTER, escape_tag_value, normalize_pgn_date, normalize_pgn_result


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

#: O trecho que se le e se joga fora.
IGNORE = "_"
_IGNORED = r".*?"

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
#: Quantas linhas de enfeite se pulam entre duas linhas do padrao.
FILLER_LIMIT = 4

#: A ordem do bloco: as sete do roster primeiro, como o padrao PGN pede; as
#: outras na ordem em que o padrao as escreveu.
_ROSTER_ORDER = {tag: index for index, tag in enumerate(SEVEN_TAG_ROSTER)}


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
        lines = [f'[{tag} "{escape_tag_value(value)}"]' for tag, value in self.headers.items()]
        return lines + [""] if lines else []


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
    reads_a_tag = any(tag != IGNORE for tag in tags)
    if not reads_a_tag and not re.search(r"\w", _SLOT_RE.sub("", text)):
        raise HeaderPatternError(f"A linha '{text}' não lê tag nenhuma nem tem texto fixo para reconhecer.")
    return re.compile(r"\s*".join(["^", "".join(parts), "$"]), re.DOTALL), tuple(tags)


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
    lines = text.splitlines()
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
