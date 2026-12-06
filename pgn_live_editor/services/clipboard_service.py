"""Copiar trechos da partida em formatos uteis.

O fluxo de transcricao de livro e feito de recortes: pegar uma variante inteira
para colar noutro ponto, tirar a FEN de um diagrama, exportar so a linha
principal para conferir contra o texto impresso.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import chess

from ..core.move_tree import MoveEntry
from ..core.parser import GameAST, MoveNode
from ..core.pgn_headers import render_header_block
from ..core.tree_walk import move_label


@dataclass
class CopyFormat:
    key: str
    label: str
    needs_entry: bool = True


COPY_FORMATS: tuple[CopyFormat, ...] = (
    # "Esta linha" e a variante quando o lance esta dentro de uma; na linha
    # principal, e a propria linha principal.
    CopyFormat("variation", "Copiar esta linha (entre parênteses)"),
    CopyFormat("from_here", "Copiar daqui até o fim"),
    CopyFormat("no_comments", "Copiar sem comentários"),
    CopyFormat("fen", "Copiar FEN"),
    CopyFormat("game_from_here", "Copiar como partida (com FEN)"),
    CopyFormat("mainline", "Copiar linha principal", needs_entry=False),
)


def _line_containing(ast: GameAST, node: MoveNode) -> list[MoveNode] | None:
    """A lista de lances (principal ou variante) a que este lance pertence."""

    def search(moves: list[MoveNode]) -> list[MoveNode] | None:
        if any(move is node for move in moves):
            return moves
        for move in moves:
            for variation in move.variations:
                found = search(variation)
                if found is not None:
                    return found
        return None

    return search(ast.moves)


def _as_comment(comment: str) -> str:
    """Um comentario pronto para morar entre chaves, sem fechar-se no meio.

    O PGN nao tem escape para `}`: a chave fecha o comentario ali mesmo, e o
    `python-chess` engole o resto sem acusar erro nenhum -- `{ataque } duplo}`
    volta como `ataque`. Trocar a chave por parentese e o menos destrutivo: o
    texto continua legivel e inteiro, enquanto apagar o caractere (o que o
    proprio `python-chess` faz ao exportar) perde a pontuacao da frase. E a
    mesma troca que o parser, o importador de livro e `text_ops` ja aplicam na
    entrada, entao chave em comentario tem uma regra so em todo o programa.
    """
    return comment.replace("{", "(").replace("}", ")")


def _unreadable_move(move: MoveNode) -> str:
    """O lance que o leitor de PGN nao reconhece, dentro de um comentario.

    E a politica do escritor de PGN (`move_tree._unrecognized_move`), de
    proposito: numero, SAN e NAGs num bloco so, e a linha segue. Vai como prosa
    porque um SAN impossivel desalinha a pilha de tabuleiros de quem le o trecho
    colado, e o alerta do editor ja disse que o lance esta torto.

    Os NAGs entram no bloco mesmo numa copia sem comentarios: `{16. Qz9!}` e um
    pedaco so do que o livro imprimiu, e um `!` solto fora das chaves seria NAG
    sem lance antes dele para quem le.
    """
    label = " ".join(part for part in (move.number, move.display_san, *move.nags) if part)
    return f"{{{_as_comment(label)}}}"


def _format_line(moves: Sequence[MoveNode], include_comments: bool = True) -> str:
    """Os lances da linha como o PGN os escreve, sem as variantes.

    Nao ha tabuleiro andando aqui: o numero de cada lance sai do proprio no
    (`move_label`), que e de onde o escritor de PGN e as outras tres vistas da
    partida o tiram. Com tabuleiro, um lance que ele nao conseguia jogar
    encerrava a copia ali mesmo, calada -- a linha principal do gabarito
    Smyslov-Rudakovsky com um `16. Bxf6` torto saia com 47 dos 86 lances (C1).
    """

    def between_braces(comments: Sequence[str]) -> list[str]:
        if not include_comments:
            return []
        return [f"{{{_as_comment(comment)}}}" for comment in comments if comment]

    parts: list[str] = []
    # O numero volta a ser escrito no primeiro lance do trecho e depois de um
    # lance que virou comentario: `Bd8` sozinho nao diz onde o trecho comeca nem
    # onde ele retoma. Mesma regra do escritor de PGN.
    force_number = True

    for move in moves:
        before = between_braces(move.comments_before)
        parts.extend(before)

        if move.is_valid:
            parts.append(move_label(move, force_number=force_number or bool(before)))
            if include_comments:
                parts.extend(move.nags)
        else:
            parts.append(_unreadable_move(move))

        parts.extend(between_braces(move.comments_after))
        force_number = not move.is_valid

    return " ".join(parts)


def board_at(entry: MoveEntry, start_fen: str, *, before_move: bool = False) -> chess.Board | None:
    """Tabuleiro na posicao do lance selecionado, ou `None` quando nao se sabe qual e.

    A posicao sai de rejogar os lances do caminho, como o painel do tabuleiro a
    desenha. Depois de um lance que o programa nao conseguiu ler, posicao nao
    ha: ninguem sabe o que o livro jogou ali. Antes, o replay parava no lance
    torto e devolvia a posicao de **antes** dele como se fosse a pedida -- a FEN
    copiada era de outro lance, e o `[FEN]` do trecho exportado abria a partida
    numa posicao que nunca esteve no livro (C1). Dizer "nao sei" deixa a decisao
    com quem chama: a copia nao copia nada e a barra de estado conta.
    """
    board = chess.Board(start_fen)
    for move in entry.path[:-1] if before_move else entry.path:
        if not move.is_valid:
            return None
        try:
            board.push(chess.Move.null() if move.is_null_move else board.parse_san(move.display_san))
        except ValueError:
            return None
    return board


def copy_text(
    key: str,
    ast: GameAST,
    entry: MoveEntry | None,
    start_fen: str = chess.STARTING_FEN,
    headers: dict[str, str] | None = None,
) -> str:
    if key == "mainline":
        return _format_line(ast.moves, include_comments=False)

    if entry is None:
        return ""

    line = _line_containing(ast, entry.node)
    if line is None:
        return ""

    position = next(index for index, move in enumerate(line) if move is entry.node)

    if key == "variation":
        return f"( {_format_line(line)} )"

    if key == "from_here":
        return _format_line(line[position:])

    if key == "no_comments":
        return _format_line(line[position:], include_comments=False)

    if key == "fen":
        board = board_at(entry, start_fen)
        return board.fen() if board is not None else ""

    if key == "game_from_here":
        board = board_at(entry, start_fen, before_move=True)
        if board is None:
            # Sem a posicao de partida nao ha partida: o `[FEN]` e a unica coisa
            # que diz de onde os lances saem, e um palpite ali sai do arquivo
            # como se fosse leitura do livro.
            return ""
        tags = dict(headers or {})
        # Os valores chegam sem escape (`extract_pgn_headers` desfaz o escape ao
        # ler o documento), e um apelido entre aspas e nome de livro comum. Quem
        # escreve a linha e quem sabe escapa-la: `render_header_block` poe os
        # `\"` e `\\` que o padrao exige e que o leitor daqui espera de volta --
        # sem eles o bloco de cabecalhos morria na primeira aspa, e os
        # cabecalhos seguintes voltavam como prosa da partida (R-806).
        block = render_header_block(
            {
                "Event": tags.get("Event", "Trecho do PGN Live Editor"),
                "Site": tags.get("Site", "?"),
                "Date": tags.get("Date", "????.??.??"),
                "Round": tags.get("Round", "?"),
                "White": tags.get("White", "?"),
                "Black": tags.get("Black", "?"),
                "Result": "*",
                "SetUp": "1",
                "FEN": board.fen(),
            }
        )
        return f"{block}{_format_line(line[position:])} *"

    return ""
