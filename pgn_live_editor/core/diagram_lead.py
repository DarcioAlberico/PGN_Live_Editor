"""O lance impresso logo acima do diagrama e o primeiro lance da partida do diagrama.

No *Playing the Stonewall Dutch* o lance da linha principal sai sozinho numa linha, e o
diagrama vem logo embaixo, mostrando a posicao **antes** dele:

    20.Nxc6 dxc6= The tactical sequence results in a balanced endgame.
    11...Ng4!
    [Event "PDF Diagram OCR"]
    ...
    [FEN "rn1q1rk1/pb1p2bp/1p2pnp1/2pP4/2P1P3/2NB4/PP2N1PP/R1BQ1RK1 w - - 0 1"]
    { Diagrama OCR 1: ... }
    Black launches his counterplay on the dark squares.
    12.Rxf8+ Qxf8 ...

Deixada acima do bloco, a linha `11...Ng4!` fica com a partida de cima, onde volta ao lance 11
no fim de uma variante e vira a variante falsa `( 11...Ng4! )`. E a partida do diagrama perde
o lance que diz de quem e a vez: sem ele o lado fica no chute das brancas, e o `12.Rxf8+` de
baixo sai da posicao errada. Medido no *Stonewall*: 333 das 813 linhas acima de um diagrama sao
assim, e passa-las para baixo leva os lances nao reconhecidos do livro de 3 606 a 2 044. Nos
outros tres livros nenhuma linha joga da posicao do diagrama, e nada muda.

A prova de que a linha e da partida de baixo e o tabuleiro: os lances dela tem de sair da
posicao do diagrama, na vez que o numero do primeiro diz. A linha que nao joga ali fica onde
estava.

O caso do outro lado e a partida que recomeca do lance 1 logo depois do diagrama. No *Meu
Sistema* o diagrama vem antes do texto que o apresenta, e esse texto da os lances desde o
comeco:

    { Diagrama OCR 1: ... }
    O diagrama mostra uma posicao
    que surge apos os lances:
    1.e4 e5 2.Nf3 Nc6 3.Bc4 Be7 4.d4
    d6 5.d5 Nb8

Lidos a partir da posicao do diagrama, nenhum desses lances e legal, e a partida inteira e
recusada. Quando o primeiro lance numerado depois do bloco e o `1.` das brancas, os dois
primeiros lances saem da posicao inicial e o primeiro nao sai do diagrama, a partida nova
comeca ali (`restart_games_after_diagrams`): o separador `=== ===` entra antes do `1.`, e o
diagrama fica com a prosa que o apresenta. Medido no *Meu Sistema*: 11 partidas, e os lances
nao reconhecidos caem de 2 424 para 2 261.

Entre o diagrama e o `1.` a pagina pode trazer numeros que nao sao lance de partida nenhuma, e a
busca passa por eles: o sumario do capitulo do *Stonewall* (`A) 8.a4 Game 16 120`) e o lance da
legenda (`Posição após 15.Nh4`). Depois do sumario o `1.` tem de abrir a linha, como a do
capitulo abre: no meio da frase (`the main lines involving 1.d4 e6 2.c4 f5`) e citacao. E a
coluna estreita parte a linha depois do `1.e4`, com a resposta `e5` na de baixo: a prova le as
duas linhas.
"""

from __future__ import annotations

import re

import chess

from .diagram_text import DIAGRAM_TAG, side_was_guessed
from .pgn_headers import HEADER_LINE_RE
from .position_caption import ends_in_a_position_caption

#: A primeira linha do bloco que o leitor de PDF escreve para cada diagrama.
_DIAGRAM_EVENT = '[Event "PDF Diagram OCR"]'

#: O comentario que fecha o bloco: a partida do diagrama comeca na linha de baixo dele.
_DIAGRAM_COMMENT = "{ Diagrama OCR "

#: `11...Ng4!`, `21.Nh1`, `13...Nxe5 14.dxe5 Rf7!`: so lances, cada um com o numero ou sem.
_NUMBER_RE = re.compile(r"^(\d{1,3})(\.\.\.|…|\.)(.*)$")

#: O que o livro escreve depois do lance e nao faz parte dele: avaliacao, xeque, novidade.
_GLYPHS_RE = re.compile(r"[!?†‡+#=⩲⩱±∓µ³²∞⇆–-]+$")
_NOVELTY_RE = re.compile(r"(?<=[1-8])N$")


def move_leads_into_diagrams(text: str) -> tuple[str, int]:
    """Passa para baixo do bloco do diagrama a linha de lances que a posicao dele joga.

    Devolve o texto e quantas linhas passaram.
    """
    lines = text.split("\n")
    moved = 0
    for index in range(len(lines) - 1, -1, -1):
        if lines[index].strip() != _DIAGRAM_EVENT:
            continue
        lead = _lead_line(lines, index)
        block = _read_block(lines, index)
        if lead is None or block is None:
            continue
        start, headers = block
        if not _opens_the_diagram(lines[lead], headers):
            continue
        line = lines.pop(lead)
        lines.insert(start - 1, line)
        moved += 1
    return "\n".join(lines), moved


def _lead_line(lines: list[str], index: int) -> int | None:
    """A linha de texto logo acima do bloco, pulando as vazias."""
    for cursor in range(index - 1, -1, -1):
        if lines[cursor].strip(" \t\xa0"):
            return cursor
    return None


def _read_block(lines: list[str], index: int) -> tuple[int, dict[str, str]] | None:
    """Onde a partida do diagrama comeca (a linha depois do bloco) e os cabecalhos dele."""
    headers: dict[str, str] = {}
    cursor = index
    while cursor < len(lines) and (header := HEADER_LINE_RE.match(lines[cursor].strip())) is not None:
        headers[header["tag"]] = header["value"]
        cursor += 1
    if DIAGRAM_TAG not in headers or "FEN" not in headers:
        return None
    if cursor < len(lines) and lines[cursor].startswith(_DIAGRAM_COMMENT):
        cursor += 1
    return cursor, headers


def _opens_the_diagram(line: str, headers: dict[str, str]) -> bool:
    """Os lances da linha saem da posicao do diagrama, na vez que o primeiro numero diz?"""
    words = _words(line)
    first = _NUMBER_RE.match(words[0]) if words else None
    if first is None:
        return False
    board = _diagram_board(headers, chess.WHITE if first[2] == "." else chess.BLACK)
    return board is not None and _plays(board, words)


def _words(line: str) -> list[str]:
    """As palavras da linha, com o numero colado ao lance: `11. Ng4` -> `11.Ng4`."""
    return re.sub(r"(\d)\s*(\.\.\.|…|\.)\s+", r"\1\2", line.strip()).split()


def _diagram_board(headers: dict[str, str], turn: chess.Color) -> chess.Board | None:
    """A posicao do diagrama na vez do lance; None se a vez que a pagina disse e a outra."""
    try:
        board = chess.Board(headers["FEN"])
    except ValueError:
        return None
    if board.turn != turn and not side_was_guessed(headers):
        return None
    board.turn = turn
    return board


def _plays(board: chess.Board, words: list[str]) -> bool:
    """Todos os lances da linha, em ordem, sao legais a partir de `board`?"""
    for word in words:
        try:
            board.push_san(_san(word))
        except ValueError:
            return False
    return True


def _san(word: str) -> str:
    """O lance como o python-chess le: sem o numero, sem os sinais do livro, roque com `O`."""
    number = _NUMBER_RE.match(word)
    return _NOVELTY_RE.sub("", _GLYPHS_RE.sub("", number[3] if number else word)).replace("0", "O")


#: O primeiro lance numerado de uma linha, em qualquer ponto dela: `que surge apos: 1.e4`.
_NUMBERED_MOVE_RE = re.compile(r"(?<![\d.\w])(\d{1,3})(\.\.\.|…|\.)\s*(?=[A-Za-z0-9])")

#: O rotulo de linha do livro (`A)`, `B1)`), o mesmo de `book_import.LABEL_RE`. A entrada do
#: indice `A) 1.d4 e6 2.Nf3 f5 252` recomeca do lance 1, mas e indice: partida-la tirava o
#: rotulo da linha, e a linha deixava de ser lida como indice.
_LABEL_RE = re.compile(r"[A-Z]\d*(?:\.\d+)*\)")

#: A entrada do sumario: rotulo, lances e o numero da pagina no fim (`book_import._is_index_entry`).
_INDEX_ENTRY_RE = re.compile(rf"{_LABEL_RE.pattern}\s.*\s\d{{1,4}}")

#: O separador que fecha uma partida e abre outra sem titulo (`book_games._CLOSING_SEPARATOR`).
_SEPARATOR = "=== ==="


def restart_games_after_diagrams(text: str) -> tuple[str, int]:
    """Abre partida nova no `1.` que, logo depois do diagrama, sai da posicao inicial.

    Devolve o texto e quantas partidas foram abertas.
    """
    lines = text.split("\n")
    restarted = 0
    for index in range(len(lines) - 1, -1, -1):
        if lines[index].strip() != _DIAGRAM_EVENT:
            continue
        block = _read_block(lines, index)
        found = _first_numbered_move(lines, block[0]) if block else None
        if block is None or found is None:
            continue
        cursor, move = found
        if not _restarts(move, "".join(lines[cursor + 1 : cursor + 2]), block[1]):
            continue
        head = move.string[: move.start()].rstrip()
        lines[cursor : cursor + 1] = [*([head] if head else []), _SEPARATOR, move.string[move.start() :]]
        restarted += 1
    return "\n".join(lines), restarted


def _first_numbered_move(lines: list[str], start: int) -> tuple[int, re.Match[str]] | None:
    """A linha e o primeiro lance numerado da partida do diagrama; None se ela acaba antes.

    O comentario, a entrada do sumario e o lance da legenda nao contam. A partida acaba no
    cabecalho ou no separador seguinte, com titulo ou sem (`=== Partida 2 ===`).
    """
    indexed = False
    for cursor in range(start, len(lines)):
        line = lines[cursor]
        if line.startswith(("[", "===")):
            return None
        if _INDEX_ENTRY_RE.fullmatch(line.strip()):
            indexed = True
        elif not line.startswith("{"):
            for move in _NUMBERED_MOVE_RE.finditer(line):
                head = line[: move.start()]
                if not ends_in_a_position_caption(head):
                    return None if indexed and head.strip() else (cursor, move)
    return None


def _restarts(move: re.Match[str], below: str, headers: dict[str, str]) -> bool:
    """O lance e o `1.` das brancas de uma partida desde o comeco, e nao um lance do diagrama?

    `below` e a linha de baixo, onde esta a resposta quando a coluna acaba no `1.e4`.
    O `1...` das pretas cai sozinho: nenhum lance delas e legal na vez das brancas.
    """
    if move[1] != "1" or _LABEL_RE.fullmatch(move.string[: move.start()].strip()):
        return False
    words = _words(f"{move.string[move.start() :]} {below}")
    return len(words) >= 2 and _plays(chess.Board(), words[:2]) and not _fits_the_diagram(headers, words[0])


def _fits_the_diagram(headers: dict[str, str], word: str) -> bool:
    """O lance sai da posicao do diagrama, numa das vezes que a leitura admite?"""
    boards = (_diagram_board(headers, turn) for turn in chess.COLORS)
    return any(board is not None and _plays(board, [word]) for board in boards)
