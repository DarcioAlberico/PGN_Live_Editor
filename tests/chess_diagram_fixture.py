"""Entradas sinteticas para os testes do OCR de diagramas (R-701).

Tudo e gerado na hora, pelo mesmo motivo de `pdf_fixture.py`: um PDF ou uma imagem
binaria no repositorio ninguem confere nem altera. O tabuleiro vem do `chess.svg` do
python-chess, rasterizado pelo PyMuPDF. O classificador embutido le essas pecas com
confianca minima >= 0,99, entao um teste que falha aponta o pipeline, nao o desenho.

`class_indices` e `probabilities` sao a saida do modelo escrita a mao: servem para
testar as decisoes (reparo, orientacao) sem rodar o modelo. So `probabilities` e as
funcoes de imagem precisam dos extras, e por isso importam numpy/PyMuPDF por dentro --
os testes que usam so `class_indices` rodam tambem no ambiente sem o extra.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import chess
import chess.svg

from pgn_live_editor.chess_diagram_ocr.config import PIECE_CLASSES, PIECE_TO_IDX

if TYPE_CHECKING:
    import numpy as np
    import pymupdf

# Casas claras brancas e escuras cinza, como num livro impresso.
BOOK_COLOURS = {"square light": "#ffffff", "square dark": "#c8c8c8"}


def class_indices(placement: str) -> list[int]:
    """As 64 classes em ordem de leitura (a8, b8, ..., h1), que e a ordem do modelo."""
    board = chess.BaseBoard(placement)
    return [
        PIECE_TO_IDX[piece.symbol()] if (piece := board.piece_at(chess.square(file, rank))) else PIECE_TO_IDX["empty"]
        for rank in range(7, -1, -1)
        for file in range(8)
    ]


def turned(placement: str) -> str:
    """O que sai ao ler a mesma imagem girada 180 graus: a ultima casa vira a primeira."""
    return chess.BaseBoard(placement).transform(chess.flip_vertical).transform(chess.flip_horizontal).board_fen()


def probabilities(placement: str, confidence: float = 0.99) -> np.ndarray:
    """Matriz (64, 13) cujo argmax e `placement`, com o resto da massa espalhado por igual."""
    import numpy as np

    rest = (1.0 - confidence) / (len(PIECE_CLASSES) - 1)
    probs = np.full((64, len(PIECE_CLASSES)), rest, dtype=np.float64)
    for square, label in enumerate(class_indices(placement)):
        probs[square, label] = confidence
    return probs


def square(name: str) -> int:
    """Indice em ordem de leitura de uma casa algebrica: `a8` e 0, `h1` e 63."""
    return (8 - int(name[1])) * 8 + "abcdefgh".index(name[0])


def _board_svg(placement: str, size: int) -> bytes:
    board = chess.Board(f"{placement} w - - 0 1")
    return chess.svg.board(board, size=size, coordinates=False, colors=BOOK_COLOURS).encode()


def board_png(placement: str, *, size: int = 240) -> bytes:
    """O diagrama como PNG, para virar imagem embutida numa pagina."""
    import pymupdf

    return pymupdf.open(stream=_board_svg(placement, size), filetype="svg")[0].get_pixmap(alpha=False).tobytes("png")


def board_rgb(placement: str, *, size: int = 240) -> np.ndarray:
    """O diagrama como matriz RGB (H, W, 3), como o recorte de uma foto da pagina."""
    import numpy as np
    import pymupdf

    pixmap = pymupdf.open(stream=_board_svg(placement, size), filetype="svg")[0].get_pixmap(alpha=False)
    return np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(pixmap.height, pixmap.width, 3).copy()


def png_from_rgb(image: np.ndarray) -> bytes:
    import pymupdf

    height, width = image.shape[:2]
    return pymupdf.Pixmap(pymupdf.csRGB, width, height, image.tobytes(), False).tobytes("png")


def new_page(doc: pymupdf.Document) -> pymupdf.Page:
    """Pagina A4 em pontos."""
    return doc.new_page(width=595, height=842)


def draw_vector_board(page: pymupdf.Page, rect: pymupdf.Rect, placement: str) -> None:
    """Diagrama vetorial com moldura, como os livros compostos em PDF: nao ha imagem para extrair."""
    import pymupdf

    svg = pymupdf.open(stream=_board_svg(placement, 240), filetype="svg")
    page.show_pdf_page(rect, pymupdf.open("pdf", svg.convert_to_pdf()), 0)
    page.draw_rect(rect + (-2, -2, 2, 2), color=(0, 0, 0), width=1.5)
