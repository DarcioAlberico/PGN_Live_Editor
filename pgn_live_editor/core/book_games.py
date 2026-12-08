"""Onde comeca e onde acaba cada partida, no texto de um livro impresso.

O corte de partidas (`game_splitter`) ja sabe cortar em dois sinais: a linha
`[Tag "valor"]` depois de movetext e o separador `=== titulo ===`. O que faltava
era **escrever** esses sinais onde a pagina impressa diz a mesma coisa com
outras palavras:

    Game # 9
    P.Enders (2480) – T.Luther (2550) C00
    Ptuj zonal 1995
    1.e4 e6 2.Nc3 d5 ...
    ... Black resigned.
    1–0
    Game # 10

Sem eles o livro inteiro vira **uma** partida -- 4 889 lances numa so, no
`Catastrophes & Tactics 9` -- e o `1–0` de uma partida cai dentro da variante da
seguinte.

Duas regras, e as duas foram medidas nos quatro livros do teste (Hansen,
`Playing the Stonewall Dutch`, `100 Finais de la Villa`, `Meu Sistema`):

1. **A linha que e so o nome de uma unidade de jogo e o numero dela abre uma
   partida**: `Game # 9`, `GAME 3`, `Partida 17`, `FINAL 4`. Juntas, as quatro
   formas aparecem 325 vezes nos quatro livros e nenhuma vez fora de um comeco
   de partida. As linhas seguintes preenchem **so** os cabecalhos que elas
   disserem com seguranca; o que nao casar fica no texto, onde a regra da prosa
   o guarda num comentario em vez de inventar uma tag.

2. **O resultado que fecha uma linha encerra a partida**: `1-0`, `0-1`,
   `1/2-1/2`, com o travessao e o `½` que a pagina escreve. Fim de linha e a
   condicao inteira, e e ela que separa o termino da citacao: `and draw agreed,
   ½–½, Sax-P.Nikolic, Banja Luka 1981)` e uma partida citada dentro de uma
   variante, e nos quatro livros as 13 citacoes de resultado estao **todas** no
   meio da linha, contra 273 resultados que fecham uma.

Este modulo roda **antes** de `_split_regions`, no texto como a pagina o
trouxe. Dai duas consequencias que valem lembrar: os cabecalhos que ele escreve
passam pelo caminho verbatim do conversor, em vez de virarem prosa; e os glifos
ainda sao os do livro, entao e aqui que o travessao e o `½` tem de ser lidos --
o `_repair_glyphs` do conversor so os troca depois.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .pgn_headers import VALID_RESULTS, escape_tag_value, normalize_pgn_date

# ----------------------------------------------------------------------
# Regra 1 -- o titulo que abre a partida
# ----------------------------------------------------------------------

#: As palavras com que um livro numera uma unidade de jogo. `game` e `partida`
#: nomeiam uma partida; `final` nomeia um estudo de final, que no `100 Finais`
#: e a unidade que tem titulo, numero e analise propria -- a mesma coisa que o
#: `=== Exercício 3 ===` que o conversor ja escreve para o exercicio com
#: diagrama. Medido: 141 `Game # N` no Hansen, 34 `GAME N` no Stonewall, 50
#: `Partida N` no Meu Sistema e 100 `FINAL N` no 100 Finais, sem um falso
#: positivo em nenhum dos quatro.
SECTION_WORDS = ("game", "partida", "final")

#: `Game # 9`, `Game #66`, `GAME 3`, `Partida 17`, `FINAL 4`. O `#` e opcional
#: porque so o Hansen o escreve, e a linha tem de ser **so** isso: `ver Final
#: 100.` termina em ponto e nao abre partida nenhuma. Os dois grupos sao o
#: titulo que o separador leva -- a palavra na caixa que o livro usou, porque e
#: por ela que o leitor acha a partida folheando o livro ao lado do editor.
_OPENER_RE = re.compile(rf"^(?P<word>{'|'.join(SECTION_WORDS)})\s*#?\s*(?P<number>\d{{1,4}})$", re.IGNORECASE)

#: Uma palavra de nome proprio, sem digito, com o ponto, o apostrofo e o hifen
#: que a pagina escreve dentro dela: `B.Zlatanovic`, `Znosko-Borovsky`,
#: `O'Kelly`. Minuscula entra porque a particula nobiliaria e minuscula --
#: `van Kooten`, `von Freymann`, `Duque de Brunswick`, e sao seis das 225
#: partidas tituladas dos livros. Quem exige maiuscula e `_names_a_player`, um
#: lado por vez: e ela que recusa o `chave` de `Casas-chave`, titulo de capitulo
#: que de resto tem a forma de uma linha de jogadores.
_NAME_WORD = r"[^\W\d_](?:[^\W\d_]|[.'’-])*"
#: Ate quatro palavras por lado: `Valentin Dimitrov Iotov`, `Tu Hoang Thong`.
_NAME = rf"{_NAME_WORD}(?:[ \t]+{_NAME_WORD}){{0,3}}"
#: O Elo entre parenteses, como o Hansen o imprime: `A.Shirov (2740)`.
_ELO = r"(?:\s*\((\d{3,4})\))?"
#: O travessao que separa os dois jogadores. O hifen comum entra porque o Meu
#: Sistema o usa nas 50 partidas dele (`Nimzovitsch - Alapin`); o que impede um
#: cabecalho corrente de ser lido como jogadores nao e o travessao, e a linha
#: ter vindo logo depois de um titulo de partida.
_PLAYERS_DASH = r"\s*[-–—]\s*"
#: `B.Zlatanovic (2405) – A.Abolianin (2367) C00`: jogadores, Elo e o codigo ECO
#: que o Hansen cola no fim da linha.
_PLAYERS_RE = re.compile(
    rf"^(?P<white>{_NAME}){_ELO}{_PLAYERS_DASH}(?P<black>{_NAME}){_ELO}(?:\s+(?P<eco>[A-E]\d\d))?$"
)
#: `Novi Sad 2013`, `Vilnius, 1912`, `Sarajevo (4) 1991`, `Hastings, 1971/72`.
#: O ano e o fim da linha; o que vem antes dele e o evento, como a pagina o
#: escreveu. Sem ano a linha nao e de evento -- `Defesa Siciliana` e o nome da
#: abertura, que o livro imprime logo abaixo e que nao e cabecalho nenhum.
_EVENT_RE = re.compile(r"^(?P<event>\S.*?)[,\s]\s*(?P<year>\d{4})(?:[/-]\d{2,4})?\.?$")
_HAS_LETTER_RE = re.compile(r"[^\W\d_]")

#: Linha que nao interrompe a leitura do cabecalho: o marcador de pagina que o
#: leitor de PDF escreve (`{ PDF página 17 }`) e o numero de pagina impresso.
#: Nos dois livros ingleses eles caem entre o titulo e os jogadores -- `GAME 9`
#: e seguido de `{ PDF página 129 }` e de `128` antes do nome dos jogadores.
_FILLER_RE = re.compile(r"^(?:\{[^{}]*\}|\d{1,4})$")

#: Quantas linhas de enfeite se pula antes de desistir de achar o cabecalho. Em
#: tres caberia o pior caso medido (marcador de pagina + numero de pagina);
#: quatro deixa folga para o marcador que o leitor de PDF escreve duas vezes na
#: virada de pagina.
_FILLER_LIMIT = 4


# ----------------------------------------------------------------------
# Regra 2 -- o resultado que fecha a partida
# ----------------------------------------------------------------------


def _printed_form(result: str) -> str:
    """Um resultado do PGN como a pagina impressa o escreve.

    O hifen virou travessao na tipografia (`1–0`) e o `1/2` virou a fracao
    tipografica (`½–½`). A tabela de resultados continua sendo a de
    `pgn_headers` -- aqui so se diz **como ela aparece impressa**.
    """
    halves = [r"(?:1/2|½)" if half == "1/2" else re.escape(half) for half in result.split("-")]
    return r"[-–—−]".join(halves)


#: Do ramo mais longo ao mais curto, pela razao de `patterns.alternation`: uma
#: alternancia do `re` para no primeiro ramo que casa.
_PRINTED_RESULTS = "|".join(
    sorted((_printed_form(result) for result in VALID_RESULTS if result != "*"), key=len, reverse=True)
)

#: O resultado que **fecha** a linha, com o ponto final que o livro em portugues
#: cola nele (`90.Kg8 1-0.`). As bordas sao as do `_RESULT` do conversor, com os
#: travessoes somados: sem elas o `1-0` de `1-0-1` seria resultado.
_RESULT_ENDS_LINE_RE = re.compile(rf"(?<![\w/.–—−-])(?:{_PRINTED_RESULTS})\s*\.?$")

#: O separador que fecha a partida sem nomear a seguinte. O texto que vem depois
#: do resultado -- o rotulo de variante do capitulo, a prosa que comenta a
#: partida -- fica num segmento proprio, que e o que a decisao do dono pede: ele
#: nao pertence a partida que acabou, e ninguem sabe ainda a que partida
#: pertence. O enfeite e o de `game_splitter.DEFAULT_SEPARATOR_PATTERN`, e sem
#: titulo dentro ele nao preenche `Event` de ninguem.
_CLOSING_SEPARATOR = "=== ==="


# ----------------------------------------------------------------------
# A leitura
# ----------------------------------------------------------------------


@dataclass(frozen=True)
class _Opening:
    """O comeco de partida que uma linha de titulo abriu."""

    #: `Game 9` -- o titulo como a pagina o escreveu, sem o `#` nem os espacos
    #: soltos dele.
    title: str
    #: A primeira linha que ainda nao foi lida.
    next_index: int
    #: As linhas `[Tag "valor"]` que as linhas seguintes disseram; vazio quando
    #: elas nao disseram nada com seguranca.
    headers: list[str] = field(default_factory=list)
    #: O enfeite que estava entre o titulo e o cabecalho (marcador de pagina,
    #: numero de pagina). Volta depois do bloco de cabecalhos em vez de ser
    #: descartado: quem confere o livro acha a pagina por ele.
    filler: list[str] = field(default_factory=list)


@dataclass
class GameMarks:
    """O texto com os sinais de corte escritos, e quantos deles sao de cada regra."""

    text: str
    #: Partidas abertas por uma linha de titulo.
    opened: int = 0
    #: Partidas encerradas por um resultado no fim de linha.
    closed: int = 0
    #: Das abertas, quantas ficaram so com o titulo porque a pagina nao trazia
    #: uma linha de jogadores legivel.
    titles_without_headers: int = 0


def mark_games(text: str) -> GameMarks:
    """Escreve, no texto de um livro, o separador e os cabecalhos de cada partida."""
    lines = text.splitlines()
    out: list[str] = []
    marks = GameMarks(text="")

    index = 0
    while index < len(lines):
        opening = _read_opening(lines, index)
        if opening is not None:
            out += ["", f"=== {opening.title} ==="]
            out += opening.headers
            out += opening.filler
            marks.opened += 1
            marks.titles_without_headers += int(not opening.headers)
            index = opening.next_index
            continue

        line = lines[index]
        out.append(line)
        index += 1
        if _RESULT_ENDS_LINE_RE.search(line.strip()):
            out.append(_CLOSING_SEPARATOR)
            marks.closed += 1

    marks.closed -= _drop_trailing_closer(out)
    marks.text = "\n".join(out)
    return marks


def _drop_trailing_closer(out: list[str]) -> int:
    """Tira o separador que fecharia a ultima partida do texto; devolve 1 se tirou um.

    O resultado na ultima linha do livro nao precisa de separador: o fim do
    texto ja fecha a partida. Deixa-lo escrito custava um segmento vazio no fim
    da lista de partidas, sem lance, sem resultado e sem cabecalho -- e a conta
    do relatorio prometia um corte que nao cortou nada.
    """
    dropped = 0
    while out and (not out[-1].strip() or out[-1] == _CLOSING_SEPARATOR):
        dropped += int(out.pop() == _CLOSING_SEPARATOR)
    return dropped


def _read_opening(lines: list[str], index: int) -> _Opening | None:
    """O comeco de partida que comeca em `lines[index]`, ou None se nao comeca um."""
    opener = _OPENER_RE.match(lines[index].strip())
    if opener is None:
        return None

    title = f"{opener['word']} {opener['number']}"
    cursor, filler = _skip_filler(lines, index + 1)
    players = _PLAYERS_RE.match(lines[cursor].strip()) if cursor < len(lines) else None
    if players is None or not _names_two_players(players):
        # Titulo sem jogadores embaixo: o `FINAL 4` do 100 Finais traz o titulo
        # do capitulo ali, e inventar `White` com ele seria pior do que nao ter
        # cabecalho. O separador sozinho ja abre a partida e a nomeia.
        return _Opening(title=title, next_index=index + 1)

    headers = _player_headers(players)
    cursor, event_filler = _skip_filler(lines, cursor + 1)
    event = _EVENT_RE.match(lines[cursor].strip()) if cursor < len(lines) else None
    if event is not None and _HAS_LETTER_RE.search(event["event"]):
        headers |= {"Event": event["event"].strip().rstrip(","), "Date": normalize_pgn_date(event["year"])}
        filler += event_filler
        cursor += 1
    else:
        # A linha nao e de evento: ela volta ao texto, e `cursor` para antes dela.
        filler += event_filler

    return _Opening(
        title=title,
        headers=_header_lines(headers),
        filler=filler,
        next_index=cursor,
    )


def _skip_filler(lines: list[str], index: int) -> tuple[int, list[str]]:
    """Pula o enfeite a partir de `index`; devolve onde parou e o que pulou."""
    filler: list[str] = []
    cursor = index
    while cursor < len(lines) and len(filler) <= _FILLER_LIMIT:
        stripped = lines[cursor].strip()
        if stripped and not _FILLER_RE.match(stripped):
            break
        filler.append(lines[cursor])
        cursor += 1
    return cursor, filler


def _names_two_players(players: re.Match[str]) -> bool:
    """Os dois lados tem nome de gente -- ou seja, ao menos uma palavra em maiuscula?

    `Casas-chave`, titulo de capitulo do 100 Finais, tem a forma exata de uma
    linha de jogadores; o que ele nao tem e maiuscula no segundo lado. Pedir
    maiuscula em alguma palavra, e nao na primeira, e o que deixa passar
    `van Kooten` e `von Freymann`.
    """
    return all(_names_a_player(players.group(side)) for side in ("white", "black"))


def _names_a_player(value: str) -> bool:
    return any(word[:1].isupper() for word in re.split(r"[\s.'’-]+", value) if word)


def _player_headers(players: re.Match[str]) -> dict[str, str]:
    """Os cabecalhos que a linha de jogadores diz, e so eles.

    Os grupos de Elo nao tem nome porque sao o mesmo `_ELO` escrito duas vezes
    na mesma expressao, e `re` recusa dois grupos nomeados iguais. A ordem deles
    e a da linha impressa: o Elo das brancas vem antes do das pretas.
    """
    white_elo, black_elo = players.groups()[1], players.groups()[3]
    headers = {"White": players["white"].strip(), "Black": players["black"].strip()}
    for tag, value in (("WhiteElo", white_elo), ("BlackElo", black_elo), ("ECO", players["eco"])):
        if value:
            headers[tag] = value
    return headers


#: A ordem em que as tags entram no bloco: as quatro do roster que esta leitura
#: conhece primeiro, na ordem do padrao PGN, e as outras depois. `render_game_pgn`
#: reordena de novo na exportacao; aqui a ordem vale para quem le o texto bruto.
_HEADER_ORDER = ("Event", "Date", "White", "Black", "WhiteElo", "BlackElo", "ECO")


def _header_lines(headers: dict[str, str]) -> list[str]:
    """O bloco `[Tag "valor"]`, com a linha em branco que fecha o bloco.

    A linha em branco nao e enfeite: sem ela, a primeira linha de lances ficaria
    colada no bloco, e `extract_pgn_headers` para na primeira linha que nao e
    cabecalho de qualquer modo -- mas um `.pgn` sem a linha em branco nao e o que
    o padrao escreve, e este texto e o que o usuario le e edita.
    """
    lines = [f'[{tag} "{escape_tag_value(headers[tag])}"]' for tag in _HEADER_ORDER if headers.get(tag)]
    return lines + [""] if lines else []
