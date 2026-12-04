"""Lado a jogar pelo lance numerado da legenda do diagrama.

`64...Kd7?` sob o diagrama diz que as pretas jogam o lance 64. Medido no `Modern Endgame
Manual` vol. 6, a legenda abre assim em 2 de cada 3 diagramas, e o pipeline saía com
brancas por padrão. As posições abaixo são leituras reais desse livro.
"""

from types import SimpleNamespace

import _isolation  # noqa: F401
import chess
import pytest

from pgn_live_editor.chess_diagram_ocr.semantics import infer_side_to_move, parse_caption_move

# Rei preto em e6, torre preta em d6: `64...Kd7?` é lance das pretas daqui.
KD7_POSITION = "8/8/3rk3/P7/8/1K6/8/R7"


def _context(caption: str, *, side: chess.Color | None = None, evidence: str = ""):
    """O que `pdf_text` entrega ao serviço: o lado declarado e o lance da legenda."""
    return SimpleNamespace(
        side_to_move=side,
        side_to_move_evidence=evidence,
        side_to_move_origin=None if side is None else "text",
        caption_move=parse_caption_move(caption),
    )


def test_black_move_in_the_caption_makes_it_black_to_move_at_that_move_number():
    side = infer_side_to_move(KD7_POSITION, _context("64...Kd7?"))

    assert (side.color, side.source, side.fullmove) == (chess.BLACK, "caption-move", 64)


def test_white_move_in_the_caption_makes_it_white_to_move():
    side = infer_side_to_move("8/R7/5k2/P1K5/8/8/8/7r", _context("61.Rb7??"))

    assert (side.color, side.source, side.fullmove) == (chess.WHITE, "caption-move", 61)


def test_unicode_ellipsis_also_means_black():
    side = infer_side_to_move(KD7_POSITION, _context("64…Kd7"))

    assert (side.color, side.fullmove) == (chess.BLACK, 64)


def test_a_move_that_is_not_legal_here_decides_nothing():
    # A torre preta já está em c1: a legenda conta o lance que levou ao diagrama.
    side = infer_side_to_move("8/6R1/1K2k3/P7/8/8/8/2r5", _context("62...Rc1+ 63.Kb6"))

    assert (side.color, side.source, side.fullmove) == (chess.WHITE, "default", 1)


def test_explicit_text_beats_the_caption_move():
    context = _context("64...Kd7?", side=chess.WHITE, evidence="white to move")

    side = infer_side_to_move(KD7_POSITION, context)

    assert (side.color, side.source, side.fullmove) == (chess.WHITE, "text", 1)


def test_explicit_text_that_agrees_keeps_the_move_number():
    context = _context("64...Kd7?", side=chess.BLACK, evidence="black to move")

    side = infer_side_to_move(KD7_POSITION, context)

    assert (side.color, side.source, side.fullmove) == (chess.BLACK, "text", 64)


def test_a_position_legal_only_for_the_other_side_overrides_the_caption_move():
    # O rei branco está em xeque pela torre de e8: só pode ser a vez das brancas.
    side = infer_side_to_move("k3r3/8/8/8/8/8/8/4K2R", _context("30...Kb8"))

    assert (side.color, side.source, side.conflicting) == (chess.WHITE, "legality", True)
    assert side.fullmove == 1


def test_no_caption_keeps_the_old_answer():
    assert infer_side_to_move(KD7_POSITION).source == "default"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("64...Kd7?", (64, chess.BLACK, "Kd7")),
        ("12.Na4! - forte", (12, chess.WHITE, "Na4")),
        ("Kd7 58.Ra8", (58, chess.WHITE, "Ra8")),
        ("23. exd6 e.p.", (23, chess.WHITE, "exd6")),
        ("17...O-O-O", (17, chess.BLACK, "O-O-O")),
        ("1 19 Bartrina - Ghitescu", None),
        ("Paris, 1858", None),
        ("№79. Steinitz - Bird", None),
        ("12.e2-e4", None),
    ],
)
def test_parse_caption_move(text, expected):
    move = parse_caption_move(text)

    assert (None if move is None else (move.number, move.color, move.san)) == expected


def _read_caption(*lines: tuple[str, int, bool]):
    """O contexto que `pdf_text` monta de linhas já associadas ao diagrama.

    Cada linha é `(texto, palavras do bloco, é a legenda deste diagrama)`. Precisa do PyMuPDF,
    que `pdf_text` importa no topo: roda com o extra `diagram-ocr` instalado.
    """
    pdf_text = pytest.importorskip("pgn_live_editor.chess_diagram_ocr.pdf_text", exc_type=ImportError)
    nearby = [
        pdf_text.NearbyLine(
            line=pdf_text.TextLine(text=text, bbox=(0.0, 0.0, 1.0, 1.0), block_words=words),
            distance=float(order),
            placement="below",
            primary=primary,
        )
        for order, (text, words, primary) in enumerate(lines)
    ]
    return pdf_text.context_from_lines(nearby)


def test_the_diagram_caption_read_from_the_pdf_decides_the_side():
    context = _read_caption(("64...Kd7?", 1, True))

    side = infer_side_to_move(KD7_POSITION, context)

    assert (side.color, side.source, side.fullmove) == (chess.BLACK, "caption-move", 64)


def test_a_move_from_the_neighbouring_comment_is_not_this_diagram_caption():
    context = _read_caption(("The Vancura Method", 3, True), ("64...Kd7?", 1, False))

    assert infer_side_to_move(KD7_POSITION, context).source == "default"


def test_a_move_inside_a_paragraph_is_not_a_caption():
    # Parágrafo quebra a linha onde calha, e a linha pode abrir com o lance de uma variante.
    context = _read_caption(("64...Kd7 and the rook is lost", 80, True))

    assert infer_side_to_move(KD7_POSITION, context).source == "default"


# Torre preta em e8 e cavalo branco em e5: `23...Rxe5` é lance das pretas daqui.
RXE5_POSITION = "4r1k1/8/8/4N3/8/8/8/6K1"


def test_the_only_move_sign_after_a_caption_move_leaves_the_move_to_decide():
    """O-01: o `□` de `23...Rxe5□` é lance único, não "brancas jogam"."""
    side = infer_side_to_move(RXE5_POSITION, _read_caption(("23...Rxe5□", 1, True)))

    assert (side.color, side.source, side.fullmove) == (chess.BLACK, "caption-move", 23)


def test_the_only_move_sign_alone_decides_nothing():
    # Aqui nenhuma peça preta alcança e5: sem lance legal, sem frase, sem exercício.
    side = infer_side_to_move(KD7_POSITION, _read_caption(("23...Rxe5□", 1, True)))

    assert (side.color, side.source) == (chess.WHITE, "default")


def test_black_to_move_beside_the_only_move_sign_is_black():
    side = infer_side_to_move(KD7_POSITION, _read_caption(("Black to move □", 3, True)))

    assert (side.color, side.source) == (chess.BLACK, "text")
