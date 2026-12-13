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
"""

from __future__ import annotations

import re

import chess

from .diagram_text import DIAGRAM_TAG, side_was_guessed
from .pgn_headers import HEADER_LINE_RE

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
    words = re.sub(r"(\d)\s*(\.\.\.|…|\.)\s+", r"\1\2", line.strip()).split()
    first = _NUMBER_RE.match(words[0]) if words else None
    if first is None:
        return False
    board = _diagram_board(headers, chess.WHITE if first[2] == "." else chess.BLACK)
    return board is not None and _plays(board, words)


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
