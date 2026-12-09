"""O texto que pertence a cada diagrama da pagina (S-16; R-701, portado do ChessVisionOFF).

Legenda acima ou abaixo, uma ou duas colunas, cabecalho corrente, tabuleiro desenhado
com fonte de xadrez, numero de pagina impresso: cada caso aqui e um livro do acervo, e o
que se confere e o `DiagramContext` que o servico recebe. As paginas sao PDFs gerados na
hora com o PyMuPDF; as legendas soltas passam por `context_from_lines`, que e o que
`contexts_for_page` chama depois de repartir as linhas.
"""

from __future__ import annotations

from typing import get_args

import _isolation  # noqa: F401
import chess
import pytest

from pgn_live_editor.core.nag_table import NAG_TABLE

pymupdf = pytest.importorskip("pymupdf")

from pgn_live_editor.chess_diagram_ocr.pdf_text import (  # noqa: E402
    DEFAULT_RADIUS_PT,
    DiagramContext,
    NearbyLine,
    SideOrigin,
    TextLine,
    assign_lines_to_diagrams,
    context_from_lines,
    contexts_for_page,
    contexts_for_pdf_page,
    is_diagram_font,
    page_text_lines,
    running_page_number,
)
from pgn_live_editor.chess_diagram_ocr.semantics import infer_side_to_move  # noqa: E402

PAGE_HEIGHT = 842.0


def _caption(text: str, *, page_number: int | None = None):
    """O contexto de uma legenda curta deste diagrama, uma linha por `\\n`."""
    nearby = [
        NearbyLine(
            line=TextLine(text=line, bbox=(0.0, 0.0, 1.0, 1.0), block_words=4),
            distance=float(order),
            placement="below",
            primary=True,
        )
        for order, line in enumerate(text.split("\n"))
        if line.strip()
    ]
    return context_from_lines(nearby, page_number=page_number)


def _line(text: str, x0: float, y0: float, x1: float, y1: float, *, block_words: int = 4, group: int = 0):
    return TextLine(text=text, bbox=(x0, y0, x1, y1), block_words=block_words, group_id=group)


def _pdf(pages: list[list[tuple[str, float, float]]], *, fontname: str = "helv"):
    """Um PDF com o texto dado em cada pagina, cada item em `(texto, x, y da linha de base)`.

    `china-s` e a fonte embutida do MuPDF que tem `□`: na Helvetica ele sai como `·`.
    """
    doc = pymupdf.open()
    for lines in pages:
        page = doc.new_page(width=595, height=PAGE_HEIGHT)
        for text, x, y in lines:
            page.insert_text((x, y), text, fontsize=11, fontname=fontname)
    return doc


def _write_in_font(page, font: str, items: list[tuple[str, float, float]]) -> None:
    """Escreve `items` declarando `font` como nome da fonte, sem embutir programa de fonte.

    Sem programa embutido o `get_text("dict")` devolve o `/BaseFont` que o PDF declara --
    que e o nome que o filtro de fonte de diagrama le. Nao versionar uma `ChessMerida.ttf`
    so para o teste e deliberado.
    """
    doc = page.parent
    font_xref = doc.get_new_xref()
    doc.update_object(
        font_xref,
        f"<< /Type /Font /Subtype /TrueType /BaseFont /{font} /FirstChar 32 /LastChar 255 /Encoding /WinAnsiEncoding >>",
    )
    resources = int(doc.xref_get_key(page.xref, "Resources")[1].split()[0])
    alias = f"Diagram{font_xref}"
    doc.xref_set_key(resources, f"Font/{alias}", f"{font_xref} 0 R")
    contents = page.get_contents()[0]
    operators = "\n".join(f"BT /{alias} 24 Tf {x} {PAGE_HEIGHT - y} Td ({text}) Tj ET" for text, x, y in items)
    doc.update_stream(contents, doc.xref_stream(contents) + b"\n" + operators.encode("latin-1"))


def _texts(doc, index: int = 0) -> list[str]:
    return [line.text for line in page_text_lines(doc[index])]


# -------------------------------------------------------------------- lado a jogar


@pytest.mark.parametrize(
    ("caption", "expected"),
    [
        # as formas que o `400 Quebra-cabecas` usa de verdade
        ("11: Brancas jogam *", chess.WHITE),
        ("31: Jogada das pretas **", chess.BLACK),
        ("22: Jogada de pretas *", chess.BLACK),
        ("40: Jogar de pretas **", chess.BLACK),
        ("91: Pretas jogam ****", chess.BLACK),
        ("77: Jogam as pretas", chess.BLACK),
        ("As negras jogam e ganham", chess.BLACK),
        ("É a vez das brancas", chess.WHITE),
        ("White to move", chess.WHITE),
        ("Black to move and win", chess.BLACK),
        ("White to play and win", chess.WHITE),
        ("Black plays", chess.BLACK),
        # o ß precisa sobreviver a normalizacao
        ("Weiß am Zug", chess.WHITE),
        ("Schwarz am Zug", chess.BLACK),
        ("Weiss zieht und gewinnt", chess.WHITE),
        ("Juegan las blancas", chess.WHITE),
        ("Juegan las negras", chess.BLACK),
        ("Les noirs jouent", chess.BLACK),
        ("Trait aux blancs", chess.WHITE),
        # O-01: o `□` e o lance unico, quem decide e a frase
        ("Black to move □", chess.BLACK),
    ],
)
def test_a_caption_declaring_the_side_is_understood(caption, expected):
    context = _caption(caption)

    assert (context.side_to_move, context.side_to_move_origin) == (expected, "text")
    assert context.side_to_move_evidence


@pytest.mark.parametrize(("caption", "expected"), [("□ 1.?", chess.WHITE), ("■ 1...?", chess.BLACK)])
def test_the_exercise_prompt_decides_by_its_square(caption, expected):
    context = _caption(caption)

    assert (context.side_to_move, context.side_to_move_origin) == (expected, "symbol")


def test_a_phrase_in_the_caption_beats_the_exercise_square():
    context = _caption("□ 1.?\nBlack to move")

    assert (context.side_to_move, context.side_to_move_origin) == (chess.BLACK, "text")


def _nag_glyphs() -> list[str]:
    return sorted({glyph for nag in NAG_TABLE for glyph in (nag.glyph, *nag.aliases)})


@pytest.mark.parametrize("glyph", _nag_glyphs())
def test_no_annotation_glyph_in_a_caption_decides_the_side(glyph):
    """O-01, cruzado com a `nag_table`: `23...Rxe5□` nao e "brancas jogam"."""
    for caption in (f"23...Rxe5{glyph}", f"{glyph} 12", glyph):
        assert _caption(caption).side_to_move is None, caption


@pytest.mark.parametrize(
    "caption",
    [
        "White won the game after a long endgame",
        "Black lost on time",
        # condicional: fala de uma variante imaginaria (`Melhores Finais de Capablanca`)
        "Se as brancas jogarem 32 f2xg2, elas perdem",
        "If White plays 20.Nd3 the position collapses",
        "White - Blackburne, Londres 1883",
        "Bremen 1998",
        # pagina de solucoes: duas respostas sao o mesmo que nenhuma
        "11: Brancas jogam\n12: Pretas jogam",
        # quadrado fora da pergunta de exercicio: lance unico, ornamento ou peca (O-01)
        "◻ 12",
        "◼ 13",
    ],
)
def test_text_that_does_not_declare_the_side_decides_nothing(caption):
    assert _caption(caption).side_to_move is None


# --------------------------------------------------------------- dados da legenda


def test_schiller_caption_gives_number_players_event_and_year():
    context = _caption("5\nMorphy-De Riviere\nParis, 1858")

    assert (context.exercise_number, context.players, context.event, context.year) == (
        5,
        ("Morphy", "De Riviere"),
        "Paris",
        1858,
    )


def test_aagaard_caption_gives_players_and_event_without_number():
    context = _caption("Hickl - Yusupov\nBremen 1998")

    assert (context.exercise_number, context.players, context.event, context.year) == (
        None,
        ("Hickl", "Yusupov"),
        "Bremen",
        1998,
    )


@pytest.mark.parametrize(
    ("caption", "number", "players"),
    [
        ("N!!79. Steinitz - Bird", 79, ("Steinitz", "Bird")),  # `Karpov`, como a camada de texto sai
        ("1 19 Bartrina - Ghitescu", 119, ("Bartrina", "Ghitescu")),  # `AAGAARD`, numero partido pelo OCR
    ],
)
def test_the_exercise_number_is_found_in_the_formats_the_books_use(caption, number, players):
    context = _caption(caption)

    assert (context.exercise_number, context.players) == (number, players)


def test_the_printed_page_number_is_not_an_exercise_number():
    assert _caption("10", page_number=10).exercise_number is None
    assert _caption("10", page_number=37).exercise_number == 10


def test_a_line_of_moves_is_not_players_nor_event():
    context = _caption("14.ILl5 bxa4 15.Ylrh5!")

    assert (context.players, context.event) == (None, None)


def test_fields_the_caption_does_not_state_stay_empty():
    context = _caption("Brancas jogam")

    assert context.side_to_move == chess.WHITE
    assert (context.players, context.event, context.year, context.exercise_number) == (None, None, None, None)
    assert _caption("   \n  ").is_empty


# ------------------------------------------------------------ prosa contra legenda

DIAGRAM = (10.0, 40.0, 200.0, 230.0)


def _context_for(*lines: TextLine):
    return context_from_lines(assign_lines_to_diagrams(list(lines), [DIAGRAM])[0])


def test_a_side_pattern_in_the_middle_of_a_paragraph_does_not_count():
    paragraph = _line("it was possible for White to play 20.Nd3", 10, 10, 200, 22, block_words=90)

    assert _context_for(paragraph).side_to_move is None


def test_a_paragraph_that_opens_with_the_statement_counts():
    paragraph = _line("White to play - Do you like having pieces", 10, 10, 200, 22, block_words=90)

    assert _context_for(paragraph).side_to_move == chess.WHITE


def test_a_short_caption_counts_wherever_the_pattern_is():
    assert _context_for(_line("31: Jogada das pretas **", 10, 240, 200, 252)).side_to_move == chess.BLACK


# --------------------------------------------------------------------- geometria


def test_the_caption_of_the_neighbouring_column_is_not_adopted():
    """`Karpov`: as legendas das duas colunas, em x disjuntos."""
    lines = [
        _line("N!!79. Steinitz - Bird", 82, 45, 181, 56, group=0),
        _line("N!!80. Steinitz - Mortimer", 278, 45, 402, 56, group=1),
    ]

    buckets = assign_lines_to_diagrams(lines, [(56.0, 66.0, 203.0, 225.0), (264.0, 66.0, 411.0, 207.0)])

    assert [[item.text for item in bucket] for bucket in buckets] == [
        ["N!!79. Steinitz - Bird"],
        ["N!!80. Steinitz - Mortimer"],
    ]


def test_a_caption_above_is_not_stolen_by_the_diagram_above_it():
    """O deslocamento de um exercicio medido no `Karpov`: o vao acima (10 pt) e maior que o abaixo (7 pt)."""
    lines = [
        _line("N!!79. Steinitz - Bird", 82, 45, 181, 56, group=0),
        _line("N!!81. Steinitz - Elson", 82, 232, 181, 243, group=1),
        _line("N!!83. Steinitz - Zukertort", 82, 418, 181, 429, group=2),
    ]
    diagrams = [(56.0, 66.0, 203.0, 225.0), (56.0, 252.0, 203.0, 410.0), (56.0, 440.0, 203.0, 594.0)]

    buckets = assign_lines_to_diagrams(lines, diagrams)

    assert [context_from_lines(bucket).exercise_number for bucket in buckets] == [79, 81, 83]


def test_a_caption_block_moves_together():
    """`Schiller`: numero, jogadores e evento sao um bloco, e o numero anda com eles."""
    lines = [
        _line("5", 57, 33, 63, 44, group=0),
        _line("Morphy-De Riviere", 57, 45, 147, 56, group=0),
        _line("Paris, 1858", 57, 60, 120, 72, group=0),
        _line("6", 53, 200, 59, 211, group=1),
        _line("Morphy-Mongredien", 53, 212, 151, 223, group=1),
        _line("Paris, 1859", 53, 228, 116, 239, group=1),
    ]

    buckets = assign_lines_to_diagrams(lines, [(46.0, 76.0, 156.0, 185.0), (45.0, 243.0, 155.0, 352.0)])
    contexts = [context_from_lines(bucket) for bucket in buckets]

    assert [(c.exercise_number, c.players, c.year) for c in contexts] == [
        (5, ("Morphy", "De Riviere"), 1858),
        (6, ("Morphy", "Mongredien"), 1859),
    ]


def test_a_caption_below_is_found_when_that_is_where_the_book_puts_it():
    buckets = assign_lines_to_diagrams(
        [_line("11: Brancas jogam *", 233, 308, 363, 325)], [(103.0, 72.0, 493.0, 297.0)]
    )

    assert buckets[0][0].placement == "below"
    assert context_from_lines(buckets[0]).exercise_number == 11


def test_a_line_beyond_the_search_radius_is_ignored():
    far = (10.0, 10.0 + DEFAULT_RADIUS_PT + 40.0, 200.0, 300.0)

    assert assign_lines_to_diagrams([_line("Bremen 1998", 10, 10, 90, 22)], [far]) == [[]]


# ---------------------------------------------- o enunciado interrogativo do exercicio


def test_the_question_printed_below_the_diagram_decides_its_side():
    """A forma dos livros de exercicio: o enunciado abre o paragrafo sob o diagrama."""
    context = _context_for(_line("How should Black best continue?", 10, 243, 150, 255))

    assert (context.side_to_move, context.side_to_move_origin) == (chess.BLACK, "question")


def test_a_question_broken_across_two_lines_is_read_as_one():
    """Sozinha, a segunda linha e uma pergunta cujo sujeito aparente e o outro lado."""
    lines = [
        _line("The pieces are loose. How can Black take", 10, 243, 190, 255, group=7),
        _line("advantage before White attacks the king?", 10, 256, 190, 268, group=7),
    ]

    assert _context_for(*lines).side_to_move == chess.BLACK


def test_a_question_in_a_group_above_is_read_in_reading_order():
    """Acima do diagrama a ordem de distancia inverte as linhas, e a oracao se desmontaria."""
    lines = [
        _line("The pieces are loose. How can Black take", 10, 10, 190, 22, group=7),
        _line("advantage before White attacks the king?", 10, 23, 190, 35, group=7),
    ]

    assert _context_for(*lines).side_to_move == chess.BLACK


def test_each_diagram_keeps_its_own_question():
    lines = [
        _line("How should Black best continue?", 10, 243, 150, 255, group=0),
        _line("What is White's best move?", 10, 480, 150, 492, group=1),
    ]
    diagrams = [DIAGRAM, (10.0, 280.0, 200.0, 470.0)]

    buckets = assign_lines_to_diagrams(lines, diagrams)

    assert [context_from_lines(bucket).side_to_move for bucket in buckets] == [chess.BLACK, chess.WHITE]


def test_a_question_in_a_paragraph_decides_nothing():
    """Enunciado mora em bloco curto. Em prosa, `?` e quase sempre sinal de lance ruim."""
    paragraph = _line("Of course Black should avoid 16.dxe5? Bxe5", 10, 243, 190, 255, block_words=90)

    assert _context_for(paragraph).side_to_move is None


def test_the_question_does_not_contradict_the_numbered_move_of_the_caption():
    """Medido no `Hansen`: a pergunta nomeia quem joga em segundo em 2 das 9 legendas assim."""
    caption = _line("Here White played 15.Qb3; how should Black meet that idea?", 10, 243, 190, 255)

    context = _context_for(caption)

    assert context.side_to_move is None
    assert context.caption_move.text == "15.Qb3"


def test_the_question_still_decides_when_the_caption_move_agrees():
    caption = _line("How should Black continue, 15...Nc4 or 15...Rc8?", 10, 243, 190, 255)

    assert _context_for(caption).side_to_move == chess.BLACK


# ------------------------------------------------------------ texto da pagina real


def test_running_header_and_footer_are_dropped():
    doc = _pdf([[("The Defensive Thinking Frame", 150, 14), ("Hickl - Yusupov", 40, 400), ("20", 300, 820)]])

    assert _texts(doc) == ["Hickl - Yusupov"]


def test_a_board_typeset_with_a_chess_font_is_not_a_caption():
    """`Polgar 5334`: o tabuleiro e texto, uma fila por linha."""
    doc = _pdf([[("31", 90, 100), ("0Z0Z0mkZ", 40, 130), ("Z0Z0Z0a0", 40, 160), ("0Z0Z0Z0Z", 40, 190)]])

    assert _texts(doc) == ["31"]


def test_rows_in_a_diagram_font_drop_and_the_caption_stays():
    """`1001 Sacrificios` p.169: a fila em `ChessMerida` (`+` e casa vazia) nao ocupa a legenda."""
    doc = _pdf([[("158", 200, 100), ("Pretas jogam", 200, 480)]])
    _write_in_font(doc[0], "ChessMerida", [("t+v+t+l+", 200, 140), ("OoO", 200, 180), ("Kb+r", 200, 260)])

    assert _texts(doc) == ["158", "Pretas jogam"]


def test_a_black_to_move_marker_survives_the_bishop_of_the_board():
    """`Dvoretsky` p.172: um `B` e o bispo do tabuleiro, o outro e *Black to move*."""
    doc = _pdf([[("B", 300, 350), ("Golberg - Zhuk", 300, 400)]])
    _write_in_font(doc[0], "Chess-Merida", [("B", 200, 120), ("*", 200, 160), ("+", 200, 200)])

    texts = _texts(doc)
    assert texts.count("B") == 1
    assert "Golberg - Zhuk" in texts


def test_rank_digits_each_in_its_own_block_are_the_board_edge():
    """`Polgar` p.178: os oito digitos de fila, alinhados e distintos."""
    doc = _pdf([[("962", 90, 100)] + [(str(rank), 60, 140 + 30 * i) for i, rank in enumerate(range(8, 0, -1))]])

    assert _texts(doc) == ["962"]


def test_a_column_of_tournament_results_is_not_a_board_edge():
    """`1937 Kemeri`: a tabela de cruzamento tem `1` alinhados, mas repetidos."""
    doc = _pdf([[("Flohr", 200, 120)] + [("1", 60, 140 + 24 * i) for i in range(9)]])

    texts = _texts(doc)
    assert texts.count("1") == 9
    assert "Flohr" in texts


@pytest.mark.parametrize("name", ["SkakNew-Diagram", "ChessMerida", "Chess-Merida", "ABCDEF+ChessMerida"])
def test_board_font_names_are_recognised(name):
    assert is_diagram_font(name)


@pytest.mark.parametrize(
    "name", ["SkakNew-Figurine", "SemFigBold", "TimesNewRomanPSMT", "Cambria", "GlyphLessFont", "Helvetica"]
)
def test_figurine_and_prose_fonts_are_not_board_fonts(name):
    assert not is_diagram_font(name)


# -------------------------------------------------------- numero de pagina impresso


def test_a_number_that_counts_with_the_neighbouring_pages_is_the_page_number():
    doc = _pdf([[("10", 300, 120)], [("11", 300, 120)], [("12", 300, 120)]])

    assert [running_page_number(doc, index) for index in (0, 1)] == [10, 11]


def test_the_page_offset_may_drift_along_the_book():
    """O `Reinfeld` vai de -10 na pagina 46 a -29 na 1012: nao ha constante."""
    doc = _pdf([[("40", 300, 120)], [("41", 300, 120)], [("41", 300, 120)], [("42", 300, 120)]])

    assert [running_page_number(doc, index) for index in (2, 3)] == [41, 42]


def test_an_exercise_number_in_another_column_is_not_the_page_number():
    doc = _pdf([[("11", 60, 300), ("20", 300, 780)], [("12", 60, 300), ("21", 300, 780)]])

    assert running_page_number(doc, 0) == 20


def test_a_book_without_readable_page_numbers_has_none():
    assert running_page_number(_pdf([[("z_o", 300, 120)], [("ZI", 300, 120)]]), 0) is None


# --------------------------------------------------------------- um contexto por diagrama


def test_each_diagram_gets_its_own_context():
    doc = _pdf([[("11: Brancas jogam", 120, 320)]])

    contexts = contexts_for_page(doc[0], [(100.0, 100.0, 400.0, 300.0), (100.0, 500.0, 400.0, 700.0)])

    assert contexts[0].side_to_move == chess.WHITE
    assert contexts[1].is_empty
    assert contexts_for_page(doc[0], []) == []


def test_a_header_declaring_the_side_covers_the_diagrams_whose_caption_is_silent():
    """`Reinfeld` p.40: `LAS BLANCAS JUEGAN PRIMERO` no topo vale para a pagina toda."""
    doc = _pdf([[("LAS BLANCAS JUEGAN PRIMERO", 150, 30), ("12", 120, 320), ("Juegan las negras", 120, 720)]])

    contexts = contexts_for_page(doc[0], [(100.0, 100.0, 400.0, 300.0), (100.0, 500.0, 400.0, 700.0)])

    assert [(c.side_to_move, c.side_to_move_origin) for c in contexts] == [
        (chess.WHITE, "text-page-scope"),
        (chess.BLACK, "text"),
    ]


def test_the_only_move_sign_read_from_the_page_is_not_white_to_move():
    """O-01 com o texto saindo do PDF: `□` lido da página, ao lado de lance e de frase."""
    doc = _pdf([[("23...Rxe5□", 120, 320), ("Black to move □", 120, 720)]], fontname="china-s")

    contexts = contexts_for_page(doc[0], [(100.0, 100.0, 400.0, 300.0), (100.0, 500.0, 400.0, 700.0)])

    assert [(c.side_to_move, c.side_to_move_origin) for c in contexts] == [(None, None), (chess.BLACK, "text")]


def test_a_margin_that_says_both_sides_covers_nothing():
    doc = _pdf([[("White to Move", 150, 30), ("Black to Move", 150, 820), ("12", 120, 320)]])

    (context,) = contexts_for_page(doc[0], [(100.0, 100.0, 400.0, 300.0)])

    assert context.side_to_move is None


def test_the_key_to_symbols_in_the_margin_is_not_a_page_scope():
    """`Modern Endgame Manual` vol. 6 p.3: `□ only move` na chave de símbolos."""
    doc = _pdf([[("□ only move", 150, 30), ("12", 120, 320)]], fontname="china-s")
    assert "□ only move" in doc[0].get_text()

    (context,) = contexts_for_page(doc[0], [(100.0, 100.0, 400.0, 300.0)])

    assert context.side_to_move is None


def test_the_pdf_page_is_read_by_path_and_the_page_number_is_not_an_exercise(tmp_path):
    pages = [[("40", 300, 130)], [("41", 300, 130), ("Black to move", 120, 320)], [("42", 300, 130)]]
    path = tmp_path / "livro.pdf"
    _pdf(pages).save(path)

    (context,) = contexts_for_pdf_page(path, 1, [(100.0, 140.0, 400.0, 300.0)])

    assert (context.side_to_move, context.exercise_number) == (chess.BLACK, None)
    with pytest.raises(ValueError):
        contexts_for_pdf_page(path, 5, [(100.0, 140.0, 400.0, 300.0)])


# ---------------------------------------------- o vocabulario das origens, nas duas pontas


@pytest.mark.parametrize("origin", get_args(SideOrigin))
def test_every_declared_origin_keeps_its_own_name(origin):
    """A origem que o texto declarou chega ao registro por nome, e com rotulo proprio.

    A Fase 45 acrescentou `question` a `SideOrigin` sem acrescenta-la a
    `semantics._TEXT_SOURCES`, e a vez lida da pergunta saiu gravada como `text`: o registro
    passou a dizer que o livro declarou a vez num livro que so a perguntou. O defeito nao e
    de uma origem, e da lista repetida nas duas pontas -- entao o que se confere aqui e a
    lista inteira, e nao mais um caso.
    """
    # As duas vezes sao legais: so a declaracao do texto decide, e e ela que se mede.
    side = infer_side_to_move(
        "4k3/8/8/8/8/8/8/4K3", DiagramContext(side_to_move=chess.BLACK, side_to_move_origin=origin)
    )

    assert side.source == origin
    # Origem sem rotulo proprio sai da `side_source_label` como ela entrou, com o nome cru.
    assert side.source_label != origin
