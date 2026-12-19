import re

from .issues import INVALID_DATE, INVALID_RESULT, Issue

STANDARD_PGN_HEADERS = (
    ("Event", "PGN Live Editor Export"),
    ("Site", "?"),
    ("Date", "????.??.??"),
    ("Round", "?"),
    ("White", "?"),
    ("Black", "?"),
)

SEVEN_TAG_ROSTER = tuple(tag for tag, _default in STANDARD_PGN_HEADERS) + ("Result",)

# O valor que cada tag obrigatoria recebe quando ninguem informou um. Fica aqui
# para que "qual e o padrao desta tag" seja decidido num lugar so.
_ROSTER_DEFAULTS = dict(STANDARD_PGN_HEADERS) | {"Result": "*"}

VALID_RESULTS = ("1-0", "0-1", "1/2-1/2", "*")

#: Codigo do alerta de FEN que nao e uma posicao. Os outros codigos moram em
#: `core/issues.py`, com o resto do modelo de alerta; este nasceu junto da unica
#: regra que o levanta. Leve-o para la na proxima vez que `issues.py` for mexido,
#: para que a lista de codigos volte a ser uma so.
INVALID_FEN = "INVALID_FEN"

#: Codigo do aviso de valor de tag que nao esta escapado como o padrao manda.
#: Mora aqui pelo mesmo motivo que `INVALID_FEN`: nasceu junto da regra que o
#: levanta, e vai para `core/issues.py` na proxima vez que aquele arquivo abrir.
UNESCAPED_TAG_VALUE = "UNESCAPED_TAG_VALUE"

#: Marca de ordem de byte (U+FEFF). Ela nao e texto nem espaco -- o
#: `str.strip()` do Python nao a tira --, e por isso `\ufeff[Event "..."]`
#: deixava de ser linha de cabecalho e fazia o estrago inteiro do C2 descrito
#: abaixo: o bloco da primeira partida morria e a tag seguinte abria outra
#: partida. Quem grava `.pgn` em UTF-8 no Windows poe essa marca no comeco do
#: arquivo, e PGN concatenado a mao a traz no meio dele. Fica aqui, na unica
#: expressao que diz o que e uma linha de cabecalho, para que os quatro
#: leitores que a usam concordem -- era essa concordancia que o R-201 pediu.
#:
#: Escrita com a sequencia de escape de proposito, como em `core/font_diagram.py`:
#: o caractere nao tem largura, e no codigo-fonte era indistinguivel de nada.
_BYTE_ORDER_MARK = r"\ufeff?"

#: Linha de cabecalho, lida como todo leitor de PGN a le: o valor vai ate a
#: **ultima** aspa da linha. Aspa ou contrabarra sem escape dentro do valor e
#: PGN malformado -- o padrao exige `\"` e `\\`, e e assim que este programa
#: escreve (`escape_tag_value`) --, mas livro de OCR, arquivo editado a mao e
#: arquivo de outro programa trazem o valor cru. Recusar a linha era pior do que
#: le-la: a tag morria, e `game_splitter`, vendo movetext onde havia cabecalho,
#: partia a partida em duas na primeira tag seguinte (C2). `validate_headers`
#: avisa do valor torto; o `python-chess` le igual a isto, e calado.
HEADER_LINE_RE = re.compile(rf'^{_BYTE_ORDER_MARK}\[(?P<tag>[A-Za-z0-9_]+)\s+"(?P<value>.*)"\]\s*$')

#: A mesma linha exigida como o padrao a escreve. E o unico lugar que separa
#: "esta escapado" de "deu para ler", e so o aviso precisa dessa diferenca.
_ESCAPED_HEADER_LINE_RE = re.compile(rf'^{_BYTE_ORDER_MARK}\[[A-Za-z0-9_]+\s+"(?:[^"\\]|\\.)*"\]\s*$')

_PGN_DATE_RE = re.compile(r"^[\d?]{4}\.[\d?]{2}\.[\d?]{2}$")
_YEAR_ONLY_RE = re.compile(r"^(\d{4})$")
_YEAR_MONTH_RE = re.compile(r"^(\d{4})[.\-/](\d{1,2})$")
_ISO_RE = re.compile(r"^(\d{4})[.\-/](\d{1,2})[.\-/](\d{1,2})$")
_DMY_RE = re.compile(r"^(\d{1,2})[.\-/](\d{1,2})[.\-/](\d{4})$")


def normalize_pgn_date(value: str) -> str:
    """Converte o que os livros trazem para o formato `AAAA.MM.DD` do PGN.

    `1945` -> `1945.??.??` -- exatamente o caso que passou batido nos arquivos
    ja exportados, onde `[Date "1945"]` nao e uma data PGN valida.
    """
    value = (value or "").strip()
    if not value or value in {"?", "??"}:
        return "????.??.??"
    if _PGN_DATE_RE.match(value):
        return value

    match = _YEAR_ONLY_RE.match(value)
    if match:
        return f"{match.group(1)}.??.??"

    match = _YEAR_MONTH_RE.match(value)
    if match:
        return f"{match.group(1)}.{int(match.group(2)):02d}.??"

    match = _ISO_RE.match(value)
    if match:
        return f"{match.group(1)}.{int(match.group(2)):02d}.{int(match.group(3)):02d}"

    match = _DMY_RE.match(value)
    if match:
        return f"{match.group(3)}.{int(match.group(2)):02d}.{int(match.group(1)):02d}"

    return "????.??.??"


def normalize_pgn_result(value: str) -> str:
    value = (value or "").strip()
    if value in VALID_RESULTS:
        return value
    collapsed = value.replace(" ", "").replace("½", "1/2")
    if collapsed in VALID_RESULTS:
        return collapsed
    if collapsed in {"1/2", "0.5-0.5", "="}:
        return "1/2-1/2"
    return "*"


def _header_span(raw_text: str, tag: str, region_start: int = 0, region_end: int | None = None) -> tuple[int, int]:
    """Posicao de um cabecalho **dentro da regiao pedida**.

    A regiao importa desde que um documento passou a poder conter varias
    partidas: sem ela, o alerta de `Date` da partida 7 apontaria para o `Date`
    da partida 1.
    """
    region_end = len(raw_text) if region_end is None else region_end
    match = re.compile(rf'^\[{re.escape(tag)}\s+"[^"]*"\]', re.MULTILINE).search(raw_text, region_start, region_end)
    return (match.start(), match.end()) if match else (region_start, region_start)


def _unescaped_tag_issues(raw_text: str, region_start: int, region_end: int | None) -> list[Issue]:
    """Um aviso por linha do bloco cujo valor nao esta escapado como o padrao exige.

    O valor foi lido ate a ultima aspa da linha (`HEADER_LINE_RE`), que e o que
    o resto do mundo faz com ele. O aviso existe porque esse valor nao volta
    igual de todo leitor: quem parte no primeiro `"` fica com um pedaco dele e
    perde as tags escritas abaixo. Gravar pelo dialogo de cabecalhos conserta a
    linha, porque quem escreve escapa (`escape_tag_value`).
    """
    region_end = len(raw_text) if region_end is None else region_end
    chunk = raw_text[region_start:region_end]
    _headers, _body, consumed = extract_pgn_headers(chunk)

    issues: list[Issue] = []
    offset = region_start
    for line in chunk[:consumed].splitlines(keepends=True):
        stripped = line.strip()
        match = HEADER_LINE_RE.match(stripped)
        if match and not _ESCAPED_HEADER_LINE_RE.match(stripped):
            start = offset + line.index(stripped)
            issues.append(
                Issue(
                    severity="warning",
                    code=UNESCAPED_TAG_VALUE,
                    message=(
                        f"O valor de [{match.group('tag')}] tem aspa ou contrabarra sem escape; "
                        'foi lido até a última aspa da linha. O padrão PGN pede \\" e \\\\, '
                        "e é assim que a exportação o grava."
                    ),
                    raw_start=start,
                    raw_end=start + len(stripped),
                    raw_text=stripped,
                )
            )
        offset += len(line)
    return issues


def validate_headers(
    headers: dict[str, str],
    raw_text: str = "",
    region_start: int = 0,
    region_end: int | None = None,
) -> list[Issue]:
    """Alertas sobre cabecalhos que sairiam invalidos no PGN.

    `Date` e `Result` sao avisos porque a exportacao os conserta sozinha. A
    `FEN` nao tem conserto: o programa nao sabe de que diagrama era o estudo, e
    conferir os lances a partir da posicao inicial acusa de errado todo lance
    que estava certo. Dai ser erro, e dai vir antes deles na lista do painel.

    O valor de tag sem escape tambem e aviso, e sai do texto bruto e nao de
    `headers`: depois de lido, o valor torto e um valor como outro qualquer --
    quem sabe que ele estava torto e a linha de onde ele veio.
    """
    # `fen_tools` importa deste modulo, entao a volta nao cabe no topo. A
    # pergunta "esta FEN e uma posicao" tem uma resposta so no programa.
    from .fen_tools import is_valid_fen

    issues: list[Issue] = _unescaped_tag_issues(raw_text, region_start, region_end)

    raw_date = headers.get("Date")
    if raw_date is not None:
        normalized = normalize_pgn_date(raw_date)
        if normalized != raw_date.strip():
            start, end = _header_span(raw_text, "Date", region_start, region_end)
            issues.append(
                Issue(
                    severity="warning",
                    code=INVALID_DATE,
                    message=f"Data '{raw_date}' não esta no formato PGN; será exportada como '{normalized}'.",
                    raw_start=start,
                    raw_end=end,
                    raw_text=raw_date,
                )
            )

    raw_result = headers.get("Result")
    if raw_result is not None and raw_result.strip() not in VALID_RESULTS:
        normalized = normalize_pgn_result(raw_result)
        start, end = _header_span(raw_text, "Result", region_start, region_end)
        issues.append(
            Issue(
                severity="warning",
                code=INVALID_RESULT,
                message=f"Resultado '{raw_result}' não e válido; será exportado como '{normalized}'.",
                raw_start=start,
                raw_end=end,
                raw_text=raw_result,
            )
        )

    raw_fen = headers.get("FEN")
    if raw_fen is not None and raw_fen.strip() and not is_valid_fen(raw_fen.strip()):
        start, end = _header_span(raw_text, "FEN", region_start, region_end)
        issues.append(
            Issue(
                severity="error",
                code=INVALID_FEN,
                message=f"FEN '{raw_fen}' não é uma posição; os lances serão conferidos a partir da posição inicial.",
                raw_start=start,
                raw_end=end,
                raw_text=raw_fen,
            )
        )

    return issues


def extract_pgn_headers(raw_text: str) -> tuple[dict[str, str], str, int]:
    """Cabecalhos do inicio do texto, o corpo depois deles e onde o corpo comeca.

    O bloco vai ate a primeira linha que nao e cabecalho nem esta em branco, e
    leva as linhas em branco que o seguem. Linha em branco no meio do bloco e
    PGN malformado, mas aparece o tempo todo em texto de OCR: se ela encerrasse
    o bloco, `[White "..."]` iria parar no corpo da partida, virando prosa.
    """
    headers: dict[str, str] = {}
    consumed = 0
    for line in raw_text.splitlines(keepends=True):
        stripped = line.strip()
        match = HEADER_LINE_RE.match(stripped)
        if stripped and not match:
            break
        if match:
            headers[match.group("tag")] = unescape_tag_value(match.group("value"))
        consumed += len(line)
    if not headers:
        return ({}, raw_text, 0)
    return (headers, raw_text[consumed:], consumed)


def build_header_text(headers: dict[str, str] | None = None, result: str = "*") -> str:
    merged = {tag: value for tag, value in STANDARD_PGN_HEADERS}
    extras: dict[str, str] = {}

    for tag, value in (headers or {}).items():
        if tag in merged:
            merged[tag] = value
        elif tag != "Result":
            extras[tag] = value

    lines = [f'[{tag} "{escape_tag_value(merged[tag])}"]' for tag, _default in STANDARD_PGN_HEADERS]
    lines.extend(f'[{tag} "{escape_tag_value(value)}"]' for tag, value in extras.items())
    lines.append(f'[Result "{escape_tag_value((headers or {}).get("Result", result))}"]')
    return "\n".join(lines) + "\n\n"


def insert_or_replace_headers(raw_text: str) -> str:
    headers, body_text, _body_offset = extract_pgn_headers(raw_text)
    header_block = build_header_text(headers)
    return header_block + body_text.lstrip("\r\n")


def render_header_block(headers: dict[str, str]) -> str:
    """O bloco de cabecalhos como ele fica no texto bruto, com a linha em branco."""
    return "".join(f"{line}\n" for line in tag_block(headers))


def merge_headers(existing: dict[str, str], updates: dict[str, str | None]) -> dict[str, str]:
    """Aplica alteracoes preservando a ordem em que os cabecalhos ja estavam.

    Valor `None` remove o cabecalho -- e assim que `SetUp` sai quando o `FEN`
    sai, sem que ninguem precise lembrar de apaga-lo a mao.

    Nas sete tags obrigatorias do PGN, `None` nao remove: a tag volta ao padrao.
    O dialogo de cabecalhos nao devolve campo vazio, e quem chama transforma o
    que faltou em `None`; sem esta excecao, apagar ali o `Event` que o titulo do
    separador preencheu gravava um bloco sem `[Event]`.
    """
    source = existing or _ROSTER_DEFAULTS
    wanted = {
        tag: _ROSTER_DEFAULTS[tag] if value is None and tag in _ROSTER_DEFAULTS else value
        for tag, value in updates.items()
    }
    # `|` deixa cada cabecalho existente onde estava e poe os novos no fim, na
    # ordem de `updates`.
    merged = {tag: value for tag, value in (source | wanted).items() if value is not None}
    # O padrao PGN exige os sete cabecalhos obrigatorios primeiro e nesta ordem;
    # o que vier depois (FEN, SetUp, ECO, Annotator) mantem a ordem que tinha.
    roster = {tag: merged[tag] for tag in SEVEN_TAG_ROSTER if tag in merged}
    return roster | merged


def upsert_headers(
    raw_text: str,
    updates: dict[str, str | None],
    region_start: int = 0,
    region_end: int | None = None,
) -> tuple[int, int, str] | None:
    """Trecho a substituir e novo bloco de cabecalhos, ou `None` se nada muda.

    Devolve posicoes em vez de texto pronto para que quem chama aplique a
    mudanca num unico bloco de desfazer, como todos os gestos da fase 3.
    """
    region_end = len(raw_text) if region_end is None else region_end
    chunk = raw_text[region_start:region_end]
    existing, _body, consumed = extract_pgn_headers(chunk)

    merged = merge_headers(existing, updates)
    block = render_header_block(merged)
    if block == chunk[:consumed]:
        return None

    return (region_start, region_start + consumed, block)


def escape_tag_value(value: str) -> str:
    """Um valor pronto para morar entre as aspas de `[Tag "..."]`.

    O padrao PGN exige `"` e `\\` escapados, e e assim que `extract_pgn_headers`
    le de volta. Quem escrever linha de cabecalho passa por aqui: sem o escape,
    a linha deixa de ser cabecalho para o leitor e o bloco acaba ali.
    """
    return value.replace("\\", "\\\\").replace('"', '\\"')


def tag_block(headers: dict[str, str]) -> list[str]:
    """As linhas `[Tag "valor"]`, com a linha em branco que fecha o bloco; sem tag, nada."""
    lines = [f'[{tag} "{escape_tag_value(value)}"]' for tag, value in headers.items()]
    return lines + [""] if lines else []


def tags_on_one_line(headers: dict[str, str], separator: str) -> str:
    """`White=Fulano | Black=Beltrano`: os cabecalhos para a pessoa ler, e nao para o arquivo."""
    return separator.join(f"{tag}={value}" for tag, value in headers.items())


def unescape_tag_value(value: str) -> str:
    """O valor que `escape_tag_value` escreveu, de volta como ele era.

    Publica porque comparar um valor lido do texto com o valor que gerou a
    linha pede desfazer o escape antes: `diagram_text` acha o bloco de um
    diagrama pelo `Site` e pelo `DiagramOCR` que ele mesmo escreveu.
    """
    return value.replace('\\"', '"').replace("\\\\", "\\")
