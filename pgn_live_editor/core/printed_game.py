"""A pagina que imprime a partida em paragrafos so de lances, e o comentario entre eles.

    9. Qe2

    As brancas mantem a tensao. Tivessem jogado 9. cxd5 exd5 10. dxc5 bxc5, as negras ...

    9... Nc6 10. Rd1 cxd4

    11... Bb7 parece mais logico.

O conversor decide pelo numero de onde cada lance e, e o comentario tambem numera os dele: o
`10. dxc5` da frase fazia a linha andar, e o `9... Nc6` da partida entrava na variante. Na pior das
partidas medidas sobravam 10 lances de 101 na linha principal.

Aqui quem diz qual e a partida e o paragrafo. Os que so tem lances, cada um seguindo o numero do
anterior desde o lance 1, sao ela. O lance citado na frase vira variante quando a linha dele joga
inteira, do numero que o livro imprimiu; senao fica no comentario, com as palavras da frase.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field

import chess

from .candidates import EN_PASSANT_MARK_RE
from .diagram_text import parse_flags
from .parser import MOVE_TOKEN_TYPES
from .text_block import BlockReader, BlockReading, TextBlock, plays_where_the_book_says, ply_of
from .tokenizer import Token

#: O meio-lance de `1.`, na conta de `ply_of`.
_FIRST_PLY = 2
#: Com menos paragrafos do que isto a pagina ainda nao mostrou que separa a partida do comentario.
_MIN_PARAGRAPHS = 4
#: O buraco que a pagina pode ter: o lance das brancas e o das pretas de um numero.
_MAX_MISSING_PLIES = 2
#: Uma linha de um ou dois lances joga em qualquer posicao por acaso: a do trecho que na verdade
#: parte de um diagrama tambem comeca do lance 1.
_MIN_PLIES = 8
_LINE_TYPES = MOVE_TOKEN_TYPES | {"MOVE_NUMBER", "NAG"}
_GAME_TYPES = _LINE_TYPES | {"RESULT"}
#: O que passa como a pagina escreveu quando o paragrafo so tem isto.
_READY_TYPES = {"RESULT", "COMMENT"}
_HAS_WORD_RE = re.compile(r"[^\W_]")


@dataclass(frozen=True)
class _Stretch:
    """Lances seguidos na ordem da numeracao, do meio-lance `first` ao `last`."""

    text: str
    first: int
    last: int


#: O que um paragrafo de comentario tem: frases e trechos de lances.
_Part = str | _Stretch


@dataclass
class _Citation:
    """Uma linha citada: os trechos que se seguem, e as frases entre eles. Vira variante se jogar."""

    parts: list[_Part] = field(default_factory=list)
    plays: bool = True

    @property
    def movetext(self) -> str:
        return " ".join(part.text if isinstance(part, _Stretch) else _comment(part) for part in self.parts)


@dataclass
class _Note:
    """Um paragrafo de comentario."""

    printed: str
    parts: list[str | _Citation]


_Game = list[str | _Note]


def printed_game(paragraphs: Iterable[str], reader: BlockReader, notes: list[str] | None = None) -> str | None:
    """A partida dos paragrafos so de lances, com o comentario entre eles; `None` se eles nao a formam.

    `notes` recebe um aviso por numero de lance corrigido.
    """
    pages = [(text, reader.tokens_of(text)) for text in paragraphs]
    openings = [_opening_ply(tokens) for _text, tokens in pages]
    game: _Game = []
    expected = _FIRST_PLY
    lines = 0
    for index, (text, tokens) in enumerate(pages):
        expected = _past_the_missing_move(openings[index], expected, openings[index + 1 :])
        line = _line_of_the_game(tokens, openings[index], expected, openings[index + 1 :])
        if line:
            end = line[-1].end_index
            game.append(_renumbered(text[:end], line, expected, [] if notes is None else notes))
            text = text[end:].lstrip(" ,.;")
            expected += _moves(line)
            lines += 1
        if text.strip():
            game.append(_note_or_result(text, reader))
    if lines < _MIN_PARAGRAPHS:
        return None
    _keep_what_plays(game, reader)
    return _write(game)[0]


def _note_or_result(text: str, reader: BlockReader) -> str | _Note:
    """O paragrafo que nao e lance da partida: o comentario, ou o que ja vem pronto (o resultado, `{...}`)."""
    if all(token.type in _READY_TYPES for token in reader.tokens_of(text)):
        return text
    return _Note(text, _with_citations(_parts_of(text, reader)))


def _past_the_missing_move(opening: int | None, expected: int, later: Sequence[int | None]) -> int:
    """De onde a partida segue: `opening`, se o livro nao imprime o lance `expected` em paragrafo nenhum.

    Os lances de depois do buraco sao da partida do mesmo jeito, e posto o que falta eles jogam. Quem
    avisa do buraco e o analisador, pelo numero que nao segue.
    """
    if opening is None or not expected < opening <= expected + _MAX_MISSING_PLIES or expected in later:
        return expected
    return opening


def _line_of_the_game(
    tokens: Sequence[Token], opening: int | None, expected: int, later: Sequence[int | None]
) -> Sequence[Token]:
    """Os lances do paragrafo que sao da partida, que esta no meio-lance `expected`; vazio se nenhum e.

    `later` sao os paragrafos de baixo: se um deles joga `expected`, este so o cita.
    """
    if opening == expected:
        return tokens
    if expected in later:
        return []
    if _lost_its_number(tokens, expected, later):
        return tokens
    return _line_before_the_prose(tokens, expected)


def _renumbered(text: str, line: Sequence[Token], first: int, notes: list[str]) -> str:
    """O trecho da partida com o numero certo onde o impresso perdeu ou ganhou um digito (`9. Bd1 Kf6 40. Rc3`).

    Quem diz o certo e a contagem dos lances desde `first`, que os outros numeros do trecho confirmam.
    """
    pieces: list[str] = []
    done = 0
    for at, token in enumerate(line):
        ply = first + _moves(line[:at])
        if token.type != "MOVE_NUMBER" or ply_of(token) == ply or (ply_of(token) - ply) % 2:
            continue
        printed = text[token.start_index : token.end_index]
        right = re.sub(r"\d+", str(ply // 2), printed, count=1)
        pieces += [text[done : token.start_index], right]
        done = token.end_index
        notes.append(f"O número {printed} foi lido como {right}, pela contagem dos lances da partida.")
    return "".join(pieces) + text[done:]


def _opening_ply(tokens: Sequence[Token]) -> int | None:
    """O meio-lance em que comeca o paragrafo so de lances, contado do ultimo numero dele; `None` se tem prosa.

    Do ultimo, e nao do primeiro: a pagina omite o numero do lance que continua a linha de cima
    (`Nxg4 18. Bg1`), e o digito a mais do reconhecimento (`118. Qxc4 Bg7 19. Qxb4`) cai em qualquer um.
    """
    if not _only_moves(tokens):
        return None
    numbers = [at for at, token in enumerate(tokens) if token.type == "MOVE_NUMBER"]
    if not numbers or not _moves(tokens[numbers[-1] :]):
        return None
    return ply_of(tokens[numbers[-1]]) - _moves(tokens[: numbers[-1]])


def _only_moves(tokens: Sequence[Token]) -> bool:
    return all(token.type in _GAME_TYPES or _separates_moves(tokens, at) for at, token in enumerate(tokens))


def _lost_its_number(tokens: Sequence[Token], expected: int, later: Sequence[int | None]) -> bool:
    """O paragrafo e um lance sem numero (`Bxf5!`), e a pagina retoma logo depois do meio-lance que falta?"""
    if not _only_moves(tokens) or any(token.type == "MOVE_NUMBER" for token in tokens):
        return False
    return _moves(tokens) > 0 and expected + _moves(tokens) in later


def _line_before_the_prose(tokens: Sequence[Token], expected: int) -> list[Token]:
    """Os lances da partida com que o paragrafo abre, quando ele segue em prosa (`42. Rg4, e as pretas abandonam`)."""
    line = next(_runs(tokens), [])
    return line if line and line[0] is tokens[0] and ply_of(line[0]) == expected else []


def _moves(tokens: Iterable[Token]) -> int:
    return sum(token.type in MOVE_TOKEN_TYPES for token in tokens)


def reads_better(new: str, old: str, reader: BlockReader) -> bool:
    """A linha principal de `new` ganha mais lances do que o texto dele ganha de recusas?"""
    after, before = _read(new, reader), _read(old, reader)
    played = _main_line(after)
    gained = played - _main_line(before)
    return played >= _MIN_PLIES and gained > max(0, len(after.refused) - len(before.refused))


def _main_line(reading: BlockReading) -> int:
    return sum(move.is_valid for move in reading.game.moves)


def _read(body: str, reader: BlockReader) -> BlockReading:
    return reader.read(TextBlock("", body, chess.STARTING_FEN, parse_flags({}), False))


def _parts_of(text: str, reader: BlockReader) -> list[_Part]:
    """O paragrafo em frases e trechos de lances, na ordem da pagina."""
    parts: list[_Part] = []
    end = 0
    for run in _runs(reader.tokens_of(text)):
        start = run[0].start_index
        _add_prose(parts, text[end:start])
        end = run[-1].end_index
        plies = _plies(run)
        parts.append(_Stretch(text[start:end], plies[0], plies[-1]))
    _add_prose(parts, text[end:])
    return parts


def _add_prose(parts: list[_Part], text: str) -> None:
    prose = " ".join(text.replace("{", " ").replace("}", " ").split())
    if prose:
        parts.append(prose)


def _runs(tokens: Sequence[Token]) -> Iterator[list[Token]]:
    """Os lances seguidos que comecam por numero, cortados onde o numero impresso nao segue."""
    run: list[Token] = []
    for index, token in enumerate(tokens):
        if token.type == "MOVE_NUMBER" and not _follows(run, token):
            yield from _closed(run)
            run = [token]
        elif run and (token.type in _LINE_TYPES or _separates_moves(tokens, index)):
            run.append(token)
        else:
            yield from _closed(run)
            run = []
    yield from _closed(run)


def _follows(run: Sequence[Token], number: Token) -> bool:
    plies = _plies(run)
    return bool(plies) and ply_of(number) == plies[-1] + 1


def _separates_moves(tokens: Sequence[Token], index: int) -> bool:
    """A virgula entre os lances do par, como o livro brasileiro escreve (`14. CXC, CXC`), ou o `e.p.` de um deles."""
    if EN_PASSANT_MARK_RE.fullmatch(tokens[index].value):
        return index > 0 and tokens[index - 1].type in MOVE_TOKEN_TYPES
    after = tokens[index + 1 : index + 2]
    return tokens[index].value in {",", ";"} and bool(after) and after[0].type in _LINE_TYPES


def _closed(run: list[Token]) -> Iterator[list[Token]]:
    """O trecho sem o numero que sobrou no fim dele; nada, se ele nao tem lance."""
    while run and run[-1].type not in MOVE_TOKEN_TYPES | {"NAG"}:
        run.pop()
    if _plies(run):
        yield run


def _plies(run: Sequence[Token]) -> list[int]:
    """O meio-lance de cada lance do trecho."""
    plies: list[int] = []
    following = 0
    for token in run:
        if token.type == "MOVE_NUMBER":
            following = ply_of(token)
        elif token.type in MOVE_TOKEN_TYPES:
            plies.append(following)
            following += 1
    return plies


def _with_citations(parts: Iterable[_Part]) -> list[str | _Citation]:
    """Os trechos que continuam um ao outro por cima de uma frase sao uma linha citada so."""
    found: list[str | _Citation] = []
    line: _Citation | None = None
    last = 0
    for part in parts:
        if isinstance(part, str):
            found.append(part)
            continue
        if line is not None and part.first == last + 1:
            between = found[-1]
            if isinstance(between, str):
                found.pop()
                line.parts.append(between)
            line.parts.append(part)
        else:
            line = _Citation([part])
            found.append(line)
        last = part.last
    return found


def _keep_what_plays(game: _Game, reader: BlockReader) -> None:
    """Devolve a frase as linhas citadas que nao jogam inteiras de onde o livro as numera."""
    while True:
        text, starts = _write(game)
        reading = _read(text, reader)
        wrong = [line for start, line in starts if not plays_where_the_book_says(reading.variation_at(start))]
        if not wrong:
            return
        for line in wrong:
            line.plays = False


def _write(game: _Game) -> tuple[str, list[tuple[int, _Citation]]]:
    """O movetext, e onde nele comeca cada variante."""
    pieces: list[str] = []
    starts: list[tuple[int, _Citation]] = []
    size = 0
    for piece, line in _pieces(game):
        if line is not None:
            starts.append((size, line))
        pieces.append(piece)
        size += len(piece) + 1
    return " ".join(pieces), starts


def _pieces(game: _Game) -> Iterator[tuple[str, _Citation | None]]:
    for entry in game:
        if isinstance(entry, str):
            yield entry, None
        elif any(isinstance(part, _Citation) and part.plays for part in entry.parts):
            yield from _note_pieces(entry)
        else:
            yield _comment(entry.printed), None


def _note_pieces(note: _Note) -> Iterator[tuple[str, _Citation | None]]:
    """As frases e as variantes do comentario; a linha que nao joga segue na frase onde estava."""
    prose: list[str] = []
    for part in note.parts:
        if isinstance(part, str):
            prose.append(part)
        elif part.plays:
            yield from _prose_piece(prose)
            prose = []
            yield f"( {part.movetext} )", part
        else:
            prose += [piece if isinstance(piece, str) else piece.text for piece in part.parts]
    yield from _prose_piece(prose)


def _prose_piece(prose: Iterable[str]) -> Iterator[tuple[str, None]]:
    """A pontuacao que sobra entre dois lances nao merece um comentario so dela."""
    body = " ".join(prose)
    if _HAS_WORD_RE.search(body):
        yield _comment(body), None


def _comment(prose: str) -> str:
    return "{" + re.sub(r"\s+([,.;:!?)])(?!\.)", r"\1", prose.replace("{", "(").replace("}", ")")) + "}"
