"""Diagrama em fonte de xadrez colado como texto.

Livro digital feito com fonte de diagrama (a familia da Chess Merida) traz o
tabuleiro como dez linhas de texto quando se copia a pagina:

    !\"\"\"\"\"\"\"\"#
    $tM WlV T%
    $O + O Oo%
    ...
    /(((((((()
    Analisar no Lichess

Cada caractere e uma casa. Minuscula e casa clara, maiuscula e casa escura;
as brancas sao `p n b r q k`, as pretas `o m v t w l`; casa vazia e espaco
(clara) ou `+` (escura). A linha "Analisar no Lichess" e o botao que o livro
digital poe embaixo de cada diagrama.

Antes deste modulo o bloco entrava no parser como texto: `/(((((((()` sao oito
`(` -- oito variantes orfas por diagrama -- e a posicao, que e a informacao mais
valiosa da pagina, se perdia. Aqui o bloco vira uma posicao: antes do primeiro
lance ela e a posicao inicial da partida; depois, um ponto de conferencia da
linha principal.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import chess

WHITE_PIECES = {"p": "P", "n": "N", "b": "B", "r": "R", "q": "Q", "k": "K"}
BLACK_PIECES = {"o": "p", "m": "n", "v": "b", "t": "r", "w": "q", "l": "k"}
#: Casa clara vazia: espaco, ou o espaco rigido que o PDF/HTML copia no
#: lugar dele. Escrito com a sequencia de escape de proposito -- os dois
#: eram indistinguiveis no codigo-fonte.
_LIGHT_EMPTY = " \u00a0"
_DARK_EMPTY = "+"
_PIECE_CHARS = "".join(WHITE_PIECES) + "".join(BLACK_PIECES)
_CELL = "[" + re.escape(_LIGHT_EMPTY + _DARK_EMPTY + _PIECE_CHARS + _PIECE_CHARS.upper()) + "]"

#: O botao do livro digital, que o PDF/HTML copia junto com o diagrama.
_ANALYSE_LINE = r"(?:Analisar no Lichess|Analizar en Lichess|Analy[sz]e on Lichess)"

#: Fim de linha de dentro do bloco. O `\r?` e a regra: o texto do editor vem em
#: CRLF quando a pagina foi copiada no Windows, e sem isto o diagrama inteiro
#: passava batido -- oito variantes orfas de volta (L-17).
_LINE_END = r"[ \t]*\r?\n"

FONT_DIAGRAM_RE = re.compile(
    rf'^[ \t]*!"{{8}}#{_LINE_END}'
    rf"(?P<rows>(?:[ \t]*\${_CELL}{{8}}%{_LINE_END}){{8}})"
    r"[ \t]*/\({8}\)[ \t]*"
    rf"(?:\r?\n[ \t]*{_ANALYSE_LINE}[ \t]*)?\r?$",
    re.MULTILINE,
)
_ROW_RE = re.compile(rf"\$({_CELL}{{8}})%")


@dataclass(frozen=True)
class FontDiagram:
    """Um diagrama achado no texto: onde esta e a posicao que ele mostra."""

    start: int
    end: int
    #: Parte das pecas de uma FEN (`rnbqkbnr/pppppppp/...`).
    placement: str
    #: Casas cuja letra contradiz a cor da casa (minuscula em casa escura...):
    #: sinal de linha deslocada na extracao, nao de posicao errada.
    color_mismatches: tuple[str, ...] = ()


def _square_is_light(file_index: int, rank: int) -> bool:
    # a1 e escura; (coluna + fileira) impar e casa clara.
    return (file_index + 1 + rank) % 2 == 1


def decode_rows(rows: list[str]) -> tuple[str, tuple[str, ...]]:
    """As oito fileiras (da 8 para a 1) -> `(placement, casas com cor trocada)`."""
    fen_rows: list[str] = []
    mismatches: list[str] = []
    for row_offset, cells in enumerate(rows):
        rank = 8 - row_offset
        out = ""
        empty = 0
        for file_index, char in enumerate(cells):
            light = _square_is_light(file_index, rank)
            if char in _LIGHT_EMPTY or char == _DARK_EMPTY:
                drawn_light = char in _LIGHT_EMPTY
                empty += 1
            else:
                drawn_light = char.islower()
                lower = char.lower()
                piece = WHITE_PIECES.get(lower) or BLACK_PIECES[lower]
                if empty:
                    out += str(empty)
                    empty = 0
                out += piece
            if drawn_light != light:
                mismatches.append(chess.square_name(chess.square(file_index, rank - 1)))
        if empty:
            out += str(empty)
        fen_rows.append(out)
    return "/".join(fen_rows), tuple(mismatches)


def find_font_diagrams(text: str) -> list[FontDiagram]:
    diagrams = []
    for match in FONT_DIAGRAM_RE.finditer(text):
        rows = _ROW_RE.findall(match.group("rows"))
        placement, mismatches = decode_rows(rows)
        diagrams.append(FontDiagram(match.start(), match.end(), placement, mismatches))
    return diagrams


def mask_font_diagrams(text: str, base_offset: int = 0) -> tuple[str, tuple[FontDiagram, ...]]:
    """Troca cada diagrama por espacos do mesmo tamanho e devolve onde estavam.

    O tamanho igual e o que mantem os deslocamentos do texto bruto valendo para
    tudo que vem depois; as quebras de linha ficam, para a estrutura de linhas
    (comentario que vale ate o fim da linha, por exemplo) nao mudar.
    """
    diagrams = find_font_diagrams(text)
    if not diagrams:
        return text, ()
    pieces: list[str] = []
    cursor = 0
    for diagram in diagrams:
        pieces.append(text[cursor : diagram.start])
        pieces.append(re.sub(r"[^\r\n]", " ", text[diagram.start : diagram.end]))
        cursor = diagram.end
    pieces.append(text[cursor:])
    shifted = tuple(
        FontDiagram(d.start + base_offset, d.end + base_offset, d.placement, d.color_mismatches) for d in diagrams
    )
    return "".join(pieces), shifted


#: Cada direito de roque, na ordem da FEN, com o rei e a torre que o sustentam.
_CASTLING_ORIGINS = (
    ("K", chess.E1, chess.H1, chess.WHITE),
    ("Q", chess.E1, chess.A1, chess.WHITE),
    ("k", chess.E8, chess.H8, chess.BLACK),
    ("q", chess.E8, chess.A8, chess.BLACK),
)


def deduced_castling(placement: str) -> str:
    """O roque que o diagrama permite supor: `KQkq` de quem tem rei e torre em casa.

    O bloco e uma posicao sem historia: nada nele diz se o rei ja andou e
    voltou. Supor pelas casas de origem e o mais que se pode tirar dele, e por
    isso o parser avisa (`DIAGRAM_CASTLING_DEDUCED`) em vez de deduzir calado.

    Tem nome proprio para o aviso poder dizer **quais** direitos deduziu sem
    desmontar a FEN de volta: a FEN montada e saida do programa, e nao a
    pergunta que o aviso precisa fazer.
    """
    board = chess.BaseBoard(placement)
    rights = ""
    for letter, king_square, rook_square, color in _CASTLING_ORIGINS:
        king_home = board.piece_at(king_square) == chess.Piece(chess.KING, color)
        rook_home = board.piece_at(rook_square) == chess.Piece(chess.ROOK, color)
        if king_home and rook_home:
            rights += letter
    return rights


def start_fen_from_placement(placement: str, white_to_move: bool, fullmove: int) -> str:
    """FEN completa a partir do diagrama: roque so onde rei e torre estao em casa."""
    board = chess.Board(None)
    board.set_board_fen(placement)
    board.turn = chess.WHITE if white_to_move else chess.BLACK
    board.fullmove_number = max(1, fullmove)
    board.set_castling_fen(deduced_castling(placement) or "-")
    return board.fen()


def placement_differences(expected: str, actual: str) -> list[str]:
    """Casas em que o diagrama e o tabuleiro discordam: `c4: diagrama p, partida P`."""
    diagram = chess.BaseBoard(expected)
    board = chess.BaseBoard(actual)
    differences = []
    for square in chess.SQUARES:
        drawn, played = diagram.piece_at(square), board.piece_at(square)
        if drawn != played:
            differences.append(
                f"{chess.square_name(square)}: diagrama {_piece_label(drawn)}, partida {_piece_label(played)}"
            )
    return differences


_PIECE_NAMES = {
    chess.PAWN: "peão",
    chess.KNIGHT: "cavalo",
    chess.BISHOP: "bispo",
    chess.ROOK: "torre",
    chess.QUEEN: "dama",
    chess.KING: "rei",
}


def _piece_label(piece: chess.Piece | None) -> str:
    if piece is None:
        return "vazia"
    color = "branco" if piece.color == chess.WHITE else "preto"
    if piece.piece_type in (chess.ROOK, chess.QUEEN):
        color = "branca" if piece.color == chess.WHITE else "preta"
    return f"{_PIECE_NAMES[piece.piece_type]} {color}"
