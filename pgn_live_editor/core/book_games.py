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
   o guarda num comentario em vez de inventar uma tag. A excecao e a unidade
   intitulada (`FINAL N`, veja `TITLED_SECTION_WORDS`): ali a linha de baixo nao
   e de jogadores, e o titulo de capitulo que ela traz entra no nome da partida
   -- `FINAL 4 — O peão da torre. Defendendo o rei na frente do peão`.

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
from collections.abc import Sequence
from dataclasses import dataclass, field

from .candidates import looks_like_move
from .header_patterns import FILLER_LINE_RE, HeaderPattern, match_patterns
from .pgn_headers import HEADER_LINE_RE, VALID_RESULTS, escape_tag_value, normalize_pgn_date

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

#: Das palavras acima, as que nomeiam uma unidade **intitulada**: a que traz o
#: nome do capitulo na linha de baixo, onde uma partida traria os jogadores.
#: Medido nos quatro livros: dos 275 `Game # N`/`GAME N`/`Partida N`, 272 tem
#: linha de jogadores legivel e os outros tres **tambem sao** linha de jogadores
#: -- uma com caractere de controle no meio do nome (`Schurig\x12\x03Laue -
#: Nimzovitsch`), uma com o travessao no fim da linha e a terceira com os nomes
#: separados por barra. Nenhum dos tres e titulo de capitulo, entao a regra do
#: subtitulo levaria nome de jogador para o `Event`. Os 100 `FINAL N` do `100
#: Finais`, ao contrario, trazem titulo de capitulo nos 100 -- ali a unidade e
#: um estudo de final, e o livro a intitula.
TITLED_SECTION_WORDS = ("final",)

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
#: e seguido de `{ PDF página 129 }` e de `128` antes do nome dos jogadores. A
#: mesma linha que o padrao de cabecalho do livro pula (`header_patterns`).
_FILLER_RE = FILLER_LINE_RE

#: O marcador que o leitor de PDF escreve antes de cada pagina: `{ PDF página 48 }`.
_PAGE_MARK_RE = re.compile(r"^\{\s*PDF página \d+")

#: O primeiro lance numerado de um trecho: `33.Bxd5`, `29...Qd1`, `1.0-0`.
_NUMBERED_MOVE_RE = re.compile(r"(?<![\w.])(\d{1,3})\s*\.{1,3}\s*(?:[KQRBN]?[a-h]|O-O|0-0)")

#: A linha que abre uma partida pelo primeiro lance: `1.d4 Nf6 2.c4`.
_FIRST_MOVE_LINE_RE = re.compile(r"^\s*1\s*\.\s*(?:[KQRBN]?[a-h]|O-O|0-0)")

#: Quantas linhas o bloco do titulo ainda traz depois do evento e antes da virada de pagina:
#: o nome da abertura (`Abertura do Peão da Dama`), e folga para uma quebra de coluna nele.
_TRAILING_TITLE_LIMIT = 2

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
    #: A pagina trazia, embaixo do titulo, uma linha de jogadores legivel? E o que
    #: o relatorio conta -- `Event` escrito com o titulo do capitulo nao e jogador
    #: nenhum, e a partida continua sem saber quem jogou.
    names_players: bool = False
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
    #: Das abertas, quantas ficaram sem jogadores porque a pagina nao trazia
    #: uma linha de jogadores legivel embaixo do titulo.
    titles_without_headers: int = 0
    #: Das abertas, quantas o padrao de cabecalho do livro leu.
    by_pattern: int = 0


def mark_games(text: str, patterns: Sequence[HeaderPattern] = ()) -> GameMarks:
    """Escreve, no texto de um livro, o separador e os cabecalhos de cada partida.

    Os `patterns` sao o padrao de cabecalho que a pessoa deu para este livro
    (`header_patterns`). Eles vem antes das formas medidas (`Game # 9`, ...): quem
    disse como o livro imprime o cabecalho foi quem o leu.
    """
    lines = text.splitlines()
    out: list[str] = []
    marks = GameMarks(text="")

    index = 0
    while index < len(lines):
        if patterns:
            match, _misses = match_patterns(patterns, lines, index)
            if match is not None:
                out += ["", _CLOSING_SEPARATOR, *match.header_lines(), *match.filler]
                marks.opened += 1
                marks.by_pattern += 1
                index = match.end
                continue
        opening = _read_opening(lines, index)
        if opening is not None:
            block = ["", f"=== {opening.title} ===", *opening.headers]
            page_turn = _closes_its_page(lines, opening.next_index)
            begun = _game_begun_on_this_page(out) if page_turn is not None else None
            if page_turn is not None and begun is not None:
                # O titulo e da partida que comecou nesta pagina: vai para o comeco dela, com o
                # nome da abertura que veio junto, e o texto da pagina seguinte a continua.
                at, replaces = begun
                out[at : at + int(replaces)] = block + lines[opening.next_index : page_turn]
                out += opening.filler
                index = page_turn
            else:
                out += block + opening.filler
                index = opening.next_index
            marks.opened += 1
            marks.titles_without_headers += int(not opening.names_players)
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


def _closes_its_page(lines: list[str], index: int) -> int | None:
    """O bloco do titulo e o fim do texto da pagina, e a pagina seguinte continua uma partida?

    Devolve o indice do marcador da pagina seguinte, ou None. No *Meu Sistema* o quadro com o
    titulo (`Partida 4 / Lee - Nimzovitsch / Ostende, 1907 / Abertura do Peão da Dama`) sai no
    fim do texto da pagina em que a partida comeca, depois do rodape -- e a pagina seguinte
    continua essa partida no lance 33. Aberta ali, a partida nova cortava a outra ao meio, e
    a metade de baixo ficava sem posicao: 29 partidas assim, 268 lances nao reconhecidos.

    A pagina seguinte tem de seguir no meio de uma partida: o titulo no pe da pagina, com a
    partida comecando no `1.` da pagina de baixo, e o titulo dela mesma.
    """
    trailing = 0
    for cursor in range(index, len(lines)):
        line = lines[cursor].strip()
        if _PAGE_MARK_RE.match(line):
            return cursor if _continues_a_game(lines, cursor + 1) else None
        if not line:
            continue
        trailing += 1
        if trailing > _TRAILING_TITLE_LIMIT or any(looks_like_move(word) for word in line.split()):
            return None
    return None


def _continues_a_game(lines: list[str], index: int) -> bool:
    """O primeiro lance numerado dali em diante e de uma partida ja em andamento (nao o `1.`)?"""
    for line in lines[index:]:
        move = _NUMBERED_MOVE_RE.search(line)
        if move is not None:
            return move[1] != "1"
    return False


def _game_begun_on_this_page(out: list[str]) -> tuple[int, bool] | None:
    """Onde comecou a partida em andamento, se foi nesta pagina; e se o titulo substitui o que esta la.

    O melhor sinal e o separador que o resultado da partida anterior escreveu depois do ultimo
    marcador de pagina: o titulo toma o lugar dele, e a prosa que apresenta a partida
    (`Partida ilustrativa do posto avançado...`) fica com ela. Sem resultado impresso, a
    partida comeca na ultima linha da pagina que abre no `1.`, e o titulo entra antes dela. No
    *Meu Sistema* e essa linha que acha o comeco de mais 5 partidas, e e ela que leva a linha
    principal do livro de 2 976 a 3 521 lances.
    Sem nenhum dos dois, a partida veio de antes, e o titulo nao tem para onde ir.

    O separador perde para a linha do `1.` quando entre os dois ha lance numerado: sao as notas
    finais da partida que acabou (`_notes_after_the_result`). No *Meu Sistema* elas punham a
    partida Johner - Nimzovitsch inteira a comecar no lance 25, com 147 lances recusados.
    """
    first_move = None
    for cursor in range(len(out) - 1, -1, -1):
        line = out[cursor].strip()
        if line == _CLOSING_SEPARATOR:
            if first_move is not None and _notes_after_the_result(out[cursor + 1 : first_move]):
                return first_move, False
            return cursor, True
        if _PAGE_MARK_RE.match(line):
            break
        if first_move is None and _FIRST_MOVE_LINE_RE.match(line):
            first_move = cursor
    return None if first_move is None else (first_move, False)


def _notes_after_the_result(lines: list[str]) -> bool:
    """Entre o resultado e o `1.` da partida nova ha lance numerado: as notas finais da anterior.

    `25.hxg5 1–0 / Após 25...Bg7 26.Ne5+ Bxe5 / ... / Esta partida ilustra... / 1.d4 Nf6`: o
    titulo no lugar do resultado poria as notas da partida que acabou no comeco da nova, e a
    partida nova comecaria no lance 25, sem posicao.
    """
    return any(_NUMBERED_MOVE_RE.search(line) for line in lines)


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
        return _opening_without_players(lines, index, title=title, word=opener["word"])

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
        names_players=True,
        filler=filler,
        next_index=cursor,
    )


#: O que separa o numero da unidade do titulo dela no `Event`:
#: `FINAL 4 — O peão da torre`. Travessao, e nao hifen, para nao se confundir com
#: o hifen que mora dentro de um titulo (`Casas-chave`).
_SUBTITLE_DASH = " — "


def _opening_without_players(lines: list[str], index: int, *, title: str, word: str) -> _Opening:
    """O comeco de partida cuja linha de baixo nao e de jogadores.

    O `FINAL 4` do `100 Finais` traz ali o titulo do capitulo, e inventar `White` com ele
    seria pior do que nao ter cabecalho: o separador abre a partida e o `Event` a nomeia
    com o titulo, que e o nome por onde o leitor a acha folheando o livro.

    O titulo vai no `Event` **escrito**, e nao dentro do separador. Escrito, ele passa pelo
    caminho verbatim de `_split_regions` e chega inteiro; dentro do separador, a linha
    `=== ... ===` com um titulo de 90 caracteres bate na margem direita da coluna, e
    `join_wrapped_lines` cola nela a linha de baixo -- o `===` se desfaz, o separador vira
    prosa e a partida perde o nome e o corte (medido: 2 dos 100 titulos do `100 Finais`).
    """
    if word.lower() not in TITLED_SECTION_WORDS:
        return _Opening(title=title, next_index=index + 1)
    subtitle, next_index = _read_subtitle(lines, index)
    headers = {"Event": f"{title}{_SUBTITLE_DASH}{subtitle}"} if subtitle else {}
    return _Opening(title=title, headers=_header_lines(headers), next_index=next_index)


def _read_subtitle(lines: list[str], index: int) -> tuple[str, int]:
    """O titulo do capitulo escrito embaixo de `lines[index]`: o texto e a linha seguinte.

    Duas linhas no maximo, porque e o maior titulo quebrado que os livros do teste
    trazem: no `100 Finais`, 14 dos 100 titulos ocupam duas linhas e nenhum ocupa
    tres. Ler mais do que isso nao ganharia titulo nenhum e arriscaria levar prosa
    para o `Event`, que e o que a terceira linha quase sempre e.
    """
    first = _title_line(lines, index + 1)
    if first is None:
        return "", index + 1
    second = _title_line(lines, index + 2)
    if second is None or not _continues_title(first, second):
        return first, index + 2
    return _joined_title(first, second), index + 3


def _title_line(lines: list[str], index: int) -> str | None:
    """A linha de `index` quando ela pode ser titulo de capitulo; None quando nao pode.

    O que ela nao pode ser: enfeite (`{ PDF página 44 }`, numero de pagina), linha
    de cabecalho, resultado, e **linha com lance** -- a legenda `1.Kd5!` e a linha de
    lances que abre o estudo nao sao titulo. Quem decide se um token tem cara de lance
    e o `looks_like_move` do tokenizador, para que o programa tenha uma resposta so.
    """
    if index >= len(lines):
        return None
    line = lines[index].strip()
    if not line or _FILLER_RE.match(line) or HEADER_LINE_RE.match(line):
        return None
    if _RESULT_ENDS_LINE_RE.search(line):
        return None
    return None if any(looks_like_move(word) for word in line.split()) else line


def _continues_title(first: str, second: str) -> bool:
    """A segunda linha e o resto da primeira, e nao uma linha nova?

    Tres sinais, e os tres sao do fim da linha de cima ou do comeco da de baixo,
    nunca do conteudo: hifen no fim da primeira (palavra partida pela largura da
    coluna), minuscula no comeco da segunda e digito no comeco da segunda. Nem
    paragrafo nem subtitulo comeca assim -- medido no `100 Finais`, as 14
    continuacoes casam e as 86 linhas que vem depois de um titulo completo
    (`Infelizmente para o lado forte...`, `DT: Xeques distantes`) comecam todas em
    maiuscula. O digito existe por `Torre atacante presa na frente do peão na` /
    `7ª fila`, o unico titulo do acervo cuja continuacao comeca por numero.
    """
    return first.endswith("-") or second[:1].islower() or second[:1].isdigit()


def _joined_title(first: str, second: str) -> str:
    """As duas linhas do titulo numa, com o hifen do fim da linha desfazendo a palavra."""
    return f"{first[:-1]}{second}" if first.endswith("-") else f"{first} {second}"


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
