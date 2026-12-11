"""O diagrama entra no ponto da pagina em que ele esta, e nao no fim dela.

No livro o diagrama vem **antes** dos lances que partem dele, no meio da pagina. O
reconhecimento integral escrevia a pagina inteira e so depois os blocos `[FEN ...]` dos
diagramas dela; cada bloco abre uma partida nova, e os lances da pagina N acabavam lidos a
partir do diagrama da pagina N-1. Nos quatro livros do `testes-livros/`, 19.377 dos 32.495
lances lidos davam `UNRECOGNIZED_MOVE`; com cada diagrama no ponto dele, 15.628.

Aqui estao as duas metades: a regra que decide o ponto pela geometria da pagina, com blocos
sinteticos e sem PyMuPDF, e a montagem do texto do PDF inteiro com e sem o campo. As caixas
e os tamanhos de folha vem do formato real dos quatro livros -- uma e duas colunas,
cabecalho corrente e numero de pagina fora da ordem de leitura; o texto e inventado.
"""

from __future__ import annotations

import unittest

import _isolation  # noqa: F401

from pgn_live_editor.chess_diagram_ocr.provenance import divided_board_part, divided_board_warning
from pgn_live_editor.core.diagram_text import sync_reviewed_blocks
from pgn_live_editor.core.game_splitter import split_games
from pgn_live_editor.core.page_order import PageText, TextBlock, diagram_text_offset, page_segments
from pgn_live_editor.core.text_ops import apply_edits
from pgn_live_editor.ui.controllers.full_pdf import full_pdf_document

Item = tuple[tuple[float, float, float, float], str]

# Uma coluna, como no `Hansen`: folha carta, paragrafo de 72 a 540 pt, diagrama de 130 pt
# encostado a esquerda.
LETTER = (0.0, 0.0, 612.0, 792.0)
DIAGRAM_ONE_COLUMN = (72.0, 99.6, 201.6, 229.2)
ONE_COLUMN: list[Item] = [
    ((72.0, 70.7, 341.6, 86.4), "8.O-O-O Qa5 9.Kb1 b5\n"),
    ((72.0, 242.0, 232.6, 257.4), "Como as pretas seguem?\n"),
    ((72.0, 269.6, 456.8, 285.0), "As brancas ja estao em apuros aqui.\n"),
]

# Folha A4 com o diagrama largo e centrado do `100 Finais` e do `Stonewall`, e o numero de
# pagina do pe da folha como *primeiro* bloco -- a ordem em que esses dois PDFs os entregam.
# O numero cai dentro da coluna do diagrama, e e ele que a faixa de margem tira da conta.
A4 = (0.0, 0.0, 595.0, 841.0)
DIAGRAM_CENTERED = (142.5, 99.0, 443.5, 363.9)
PAGE_NUMBER_FIRST: list[Item] = [
    ((287.0, 797.4, 299.0, 810.7), "51\n"),
    ((86.0, 71.9, 497.2, 86.6), "Vejamos o que aconteceria. 4.Nd5??\n"),
    ((237.9, 378.7, 348.1, 403.5), "Posicao 1.20 (diagrama de analise)\n"),
    ((68.0, 415.5, 518.0, 469.3), "Depois que o cavalo se afastar do rei.\n"),
]

# Pagina 56 do `Stonewall`: o paragrafo que comenta o diagrama e estreito e desencontrado
# dele -- cobre 48% da propria largura --, e um limiar de meia largura o deixava de fora.
DIAGRAM_WIDE = (171.3, 139.8, 441.4, 409.9)
OFFSET_PARAGRAPH: list[Item] = [
    ((299.2, 769.5, 312.8, 784.4), "55\n"),
    ((280.1, 122.6, 331.8, 138.2), "C) 3.Nc3\n"),
    ((41.2, 410.6, 293.7, 425.6), "Este e o lance mais natural de desenvolvimento.\n"),
    ((30.0, 433.3, 69.3, 448.9), "3...Nf6\n"),
]

# Duas colunas, como no `Meu Sistema`: esquerda 36..203, direita 215..389, cabecalho
# corrente no topo e numero de pagina no pe -- os dois no fim da lista, fora da ordem de
# leitura, que e o que o PDF entrega.
SMALL_PAGE = (0.0, 0.0, 425.1, 643.6)
DIAGRAM_LEFT_COLUMN = (50.0, 407.9, 189.8, 547.7)
TWO_COLUMNS: list[Item] = [
    ((35.8, 63.9, 203.2, 269.2), "Quando uma pessoa escolhe a carreira.\n"),
    ((35.8, 366.3, 203.1, 402.3), "Vejamos na sequencia o diagrama 23.\n"),
    ((40.3, 551.3, 198.7, 563.0), "Diagrama 23 - O trampolim.\n"),
    ((215.1, 51.8, 382.5, 284.5), "E possivel que exista quem negue o valor.\n"),
    ((215.1, 349.5, 382.4, 503.3), "Observando o diagrama 24, a partida esta igualada.\n"),
    ((36.8, 23.1, 158.6, 32.8), "Meu Sistema - A. Nimzovitsch\n"),
    ((36.8, 605.3, 49.5, 617.4), "30\n"),
]

# Pagina 57 do `100 Finais`, a pagina de exercicio: o diagrama e largo e centrado, a
# legenda que o descreve e estreita e encostada na margem esquerda, e o cabecalho
# `Exercicio` tambem. Nenhum dos tres cobre um quarto da largura do diagrama, entao a
# coluna dele fica sem bloco nenhum -- e a altura e a unica informacao que sobra.
EXERCISE_PAGE: list[Item] = [
    ((287.0, 797.4, 299.0, 810.7), "58\n"),
    ((68.0, 71.5, 138.1, 90.2), "Exercicio\n"),
    ((69.8, 381.7, 168.5, 395.0), "2.02 Brancas jogam.\n"),
    ((96.1, 395.2, 164.8, 408.5), "E um empate?\n"),
]

# Pagina 223 do `Stonewall`, a pagina de sumario do capitulo: o diagrama da posicao que
# o capitulo estuda mora no canto superior direito, de 438 a 551 pt, e a lista de linhas
# ocupa a metade de baixo da folha, de 30 a 370 pt. Nenhum bloco cobre a coluna dele.
SUMMARY_PAGE: list[Item] = [
    ((295.9, 769.5, 316.1, 784.4), "222\n"),
    ((30.0, 349.9, 148.1, 381.3), "A) 8.a4 Game 16 120\n"),
    ((30.0, 391.3, 125.8, 406.8), "B) 8.Bb2 0-0 123\n"),
    ((67.5, 417.5, 177.1, 433.1), "B1) 9.Qc1 b5!? 124\n"),
]

# Diagrama no topo da coluna da direita, como na pagina 28 do `Meu Sistema`: nenhum bloco da
# coluna dele esta acima dele, e a coluna da esquerda inteira vem antes dele na leitura.
DIAGRAM_RIGHT_COLUMN = (228.5, 55.5, 368.3, 195.3)
RIGHT_COLUMN_AT_THE_TOP: list[Item] = [
    ((35.8, 51.9, 203.1, 91.2), "Incomodo peao em h6, nao defendido.\n"),
    ((35.8, 92.7, 203.2, 131.9), "2...Bf8 3.Nf5 Ra6 agora esta equilibrado.\n"),
    ((35.8, 364.3, 203.1, 403.2), "Na posicao, a partida podera seguir:\n"),
    ((221.5, 196.3, 376.0, 208.6), "Diagrama 20 - Invasao atraves de h7\n"),
    ((215.1, 210.1, 382.5, 405.7), "Uma manobra diferente vem no diagrama 21.\n"),
    ((36.8, 23.1, 158.6, 32.8), "Meu Sistema - A. Nimzovitsch\n"),
    ((36.8, 605.3, 49.5, 617.4), "28\n"),
]


def laid_out(items: list[Item], box: tuple[float, float, float, float]) -> tuple[PageText, str]:
    """A pagina e o texto que os blocos dela formam, emendados na ordem em que vem."""
    text = "".join(piece for _bbox, piece in items)
    blocks = tuple(TextBlock(bbox, len(piece)) for bbox, piece in items)
    return PageText(blocks, box, len(text)), text


def offset_of(
    items: list[Item], bbox: tuple[float, float, float, float], box: tuple[float, float, float, float] = LETTER
) -> int | None:
    page_text, _text = laid_out(items, box)
    return diagram_text_offset(page_text, bbox)


def page(number: int, text: str, diagrams: list[dict]) -> dict[str, object]:
    return {"page": number, "text": text, "text_method": "text-layer", "diagrams": diagrams, "ocr_error": ""}


def diagram(index: int, **extra: object) -> dict[str, object]:
    record = {
        "diagram": index,
        "page": 7,
        "pdf_path": r"C:\livros\livro.pdf",
        "fen": "8/8/8/8/8/8/8/K6k w - - 0 1",
        "review": "accepted",
        "min_confidence": 0.9,
        "source_id": f"id-{index}",
    }
    record.update(extra)
    return record


class ReadingOrderTests(unittest.TestCase):
    """A regra de posicao: na coluna do diagrama, o que comeca abaixo do topo dele vem depois."""

    def assert_lands_between(self, offset: int | None, text: str, above: str, below: str) -> None:
        self.assertIsNotNone(offset, "o diagrama ficou sem posicao")
        assert offset is not None
        self.assertTrue(text[:offset].endswith(above), f"antes do diagrama: {text[:offset]!r}")
        self.assertTrue(text[offset:].startswith(below), f"depois do diagrama: {text[offset:]!r}")

    def test_the_diagram_goes_between_the_moves_above_it_and_the_question_below(self):
        page_text, text = laid_out(ONE_COLUMN, LETTER)

        offset = diagram_text_offset(page_text, DIAGRAM_ONE_COLUMN)

        self.assert_lands_between(offset, text, "9.Kb1 b5\n", "Como as pretas seguem?")

    def test_a_diagram_at_the_top_of_the_page_comes_before_every_block(self):
        self.assertEqual(0, offset_of(ONE_COLUMN, (72.0, 40.0, 201.6, 69.0)))

    def test_a_diagram_at_the_foot_of_the_page_comes_after_every_block(self):
        _page_text, text = laid_out(ONE_COLUMN, LETTER)

        self.assertEqual(len(text), offset_of(ONE_COLUMN, (72.0, 600.0, 201.6, 729.0)))

    def test_the_other_column_does_not_decide_where_a_diagram_goes(self):
        page_text, text = laid_out(TWO_COLUMNS, SMALL_PAGE)

        offset = diagram_text_offset(page_text, DIAGRAM_LEFT_COLUMN)

        self.assert_lands_between(offset, text, "diagrama 23.\n", "Diagrama 23 - O trampolim.")

    def test_a_diagram_at_the_top_of_the_right_column_comes_after_the_left_column(self):
        """A ordem em que o PDF entrega os blocos e coluna a coluna, e e a ordem de leitura.

        Na pagina 28 do `Meu Sistema` nenhum bloco da coluna da direita esta acima do
        diagrama, e contar so os dois lados da coluna dele levava o diagrama para o inicio
        da pagina -- antes da coluna da esquerda inteira.
        """
        page_text, text = laid_out(RIGHT_COLUMN_AT_THE_TOP, SMALL_PAGE)

        offset = diagram_text_offset(page_text, DIAGRAM_RIGHT_COLUMN)

        self.assert_lands_between(offset, text, "podera seguir:\n", "Diagrama 20 - Invasao")

    def test_the_page_number_at_the_foot_does_not_pull_the_diagram_up(self):
        """O `100 Finais` e o `Stonewall` entregam o numero de pagina como primeiro bloco.

        Ele mora no pe da folha e cai na coluna do diagrama, entao contado como texto ele e
        o primeiro bloco abaixo de todo diagrama da pagina -- e levava cada um deles para
        antes do texto todo. Na pagina 50 do `100 Finais` isso punha o diagrama antes do
        `4.Nd5??` que cria a posicao dele.
        """
        page_text, text = laid_out(PAGE_NUMBER_FIRST, A4)

        offset = diagram_text_offset(page_text, DIAGRAM_CENTERED)

        self.assert_lands_between(offset, text, "4.Nd5??\n", "Posicao 1.20")

    def test_a_narrow_paragraph_offset_from_the_diagram_is_still_its_column(self):
        """Pagina 56 do `Stonewall`: o paragrafo que comenta o diagrama cobre 48% de si mesmo."""
        page_text, text = laid_out(OFFSET_PARAGRAPH, LETTER)

        offset = diagram_text_offset(page_text, DIAGRAM_WIDE)

        self.assert_lands_between(offset, text, "C) 3.Nc3\n", "Este e o lance mais natural")

    def test_the_running_header_does_not_push_the_diagram_down(self):
        """No `Meu Sistema` o cabecalho e o penultimo bloco da lista e mora no topo da folha."""
        page_text, text = laid_out(TWO_COLUMNS, SMALL_PAGE)

        offset = diagram_text_offset(page_text, DIAGRAM_LEFT_COLUMN)

        assert offset is not None
        self.assertNotIn("Nimzovitsch", text[:offset])

    def test_a_page_with_no_text_block_gives_no_position(self):
        """So o diagrama na folha: nao ha texto que diga onde ele entra."""
        self.assertIsNone(offset_of([], DIAGRAM_ONE_COLUMN))

    def test_a_box_that_is_not_a_box_has_no_position(self):
        self.assertIsNone(offset_of(ONE_COLUMN, (72.0, 99.6, 201.6)))  # type: ignore[arg-type]

    def test_blocks_that_do_not_add_up_to_the_page_text_give_no_position(self):
        """O indice so quer dizer algo se os blocos **sao** o texto da pagina."""
        page_text, _text = laid_out(ONE_COLUMN, LETTER)
        shortened = PageText(page_text.blocks, page_text.box, page_text.length + 1)

        self.assertIsNone(diagram_text_offset(shortened, DIAGRAM_ONE_COLUMN))


class HeightFallbackTests(unittest.TestCase):
    """Sem bloco na coluna do diagrama, vale so a altura dele na folha.

    Nos quatro livros, 15 dos 1.525 diagramas nao tinham posicao: a coluna deles nao
    pegava bloco nenhum, e ir para o fim da pagina punha a legenda **antes** do diagrama
    que ela descreve. Doze deles ganham posicao por esta regra; os outros tres sao pagina
    sem texto, e la nao ha informacao nenhuma.
    """

    def assert_lands_between(self, offset: int | None, text: str, above: str, below: str) -> None:
        self.assertIsNotNone(offset, "o diagrama ficou sem posicao")
        assert offset is not None
        self.assertTrue(text[:offset].endswith(above), f"antes do diagrama: {text[:offset]!r}")
        self.assertTrue(text[offset:].startswith(below), f"depois do diagrama: {text[offset:]!r}")

    def test_the_caption_of_an_exercise_comes_after_the_diagram_it_describes(self):
        """Pagina de exercicio do `100 Finais`: legenda estreita sob um diagrama largo."""
        page_text, text = laid_out(EXERCISE_PAGE, A4)

        offset = diagram_text_offset(page_text, (162.8, 102.8, 423.2, 366.9))

        self.assert_lands_between(offset, text, "Exercicio\n", "2.02 Brancas jogam.")

    def test_a_diagram_above_every_block_comes_before_all_of_them(self):
        """Pagina de sumario do `Stonewall`: o diagrama do capitulo abre a lista de linhas.

        Ele mora acima de todos os blocos de corpo, entao o primeiro que comeca abaixo do
        topo dele e o primeiro da lista -- e a lista inteira vem depois do diagrama que a
        gerou, em vez de antes dele.
        """
        page_text, text = laid_out(SUMMARY_PAGE, LETTER)

        offset = diagram_text_offset(page_text, (438.5, 52.7, 550.8, 164.9))

        self.assert_lands_between(offset, text, "222\n", "A) 8.a4 Game 16 120")

    def test_a_diagram_in_the_gutter_between_the_columns_goes_by_its_height(self):
        """Nenhuma das duas colunas cobre a calha, e a altura e o que resta."""
        page_text, text = laid_out(TWO_COLUMNS, SMALL_PAGE)

        offset = diagram_text_offset(page_text, (203.6, 300.0, 214.6, 340.0))

        self.assert_lands_between(offset, text, "escolhe a carreira.\n", "Vejamos na sequencia")

    def test_a_known_column_with_nothing_below_is_still_the_end_of_the_page(self):
        """A reserva nao atropela a coluna.

        O diagrama esta no pe da coluna da direita, que nao tem bloco abaixo dele; a
        coluna da esquerda tem (a legenda do diagrama 23, no pe da folha). A coluna dele
        ja respondeu, e a resposta e o fim da pagina.
        """
        page_text, text = laid_out(TWO_COLUMNS, SMALL_PAGE)

        self.assertEqual(len(text), diagram_text_offset(page_text, (228.5, 520.0, 368.3, 560.0)))

    def test_a_page_with_only_the_printed_number_gives_no_position(self):
        """Paginas 17 e 447 do `100 Finais`: o diagrama cobre a folha e o texto e `18`.

        O numero de pagina esta fora da ordem de leitura (`MARGIN_BAND`), entao nao sobra
        bloco nenhum de corpo -- nem coluna, nem altura. O campo nao e gravado.
        """
        self.assertIsNone(offset_of([((287.0, 797.4, 299.0, 810.7), "18\n")], (68.3, 72.0, 517.7, 589.8), A4))


class PageSegmentTests(unittest.TestCase):
    """O texto fatiado nos pontos dos diagramas, sem perder um caractere."""

    def test_the_pieces_put_back_together_are_the_page_text(self):
        segments = page_segments("um dois tres", [diagram(0, text_offset=3), diagram(1, text_offset=8)])

        self.assertEqual(["um", "dois", "tres"], [piece for piece, _found in segments if piece])
        self.assertEqual([[0], [1], []], [[d["diagram"] for d in found] for _piece, found in segments])

    def test_two_diagrams_at_the_same_point_keep_the_order_they_were_detected_in(self):
        segments = page_segments("um dois", [diagram(0, text_offset=2), diagram(1, text_offset=2)])

        self.assertEqual([[0, 1], []], [[d["diagram"] for d in found] for _piece, found in segments])

    def test_a_diagram_without_a_position_goes_to_the_end_of_the_page(self):
        segments = page_segments("um dois", [diagram(0), diagram(1, text_offset=2)])

        self.assertEqual(["um", "dois"], [piece for piece, _found in segments if piece])
        self.assertEqual([[1], [0], []], [[d["diagram"] for d in found] for _piece, found in segments])


def half(index: int, label: str) -> dict[str, object]:
    """Uma parte de tabuleiro dividido no mesmo ponto do texto que as outras (Fase 63)."""
    return diagram(index, text_offset=0, detection_warnings=[divided_board_warning(label)])


def last_part(body: str, *labels: str) -> str | None:
    """A parte que fica por ultimo -- a que recebe o trecho de lances seguinte."""
    records = [half(index, label) for index, label in enumerate(labels)]
    found = page_segments(body, records)[0][1]
    return divided_board_part(found[-1].get("detection_warnings"))


class DividedBoardBodyTests(unittest.TestCase):
    """O trecho de lances vai a parte que o texto nomeia por ultimo antes do primeiro lance."""

    def test_the_named_half_takes_the_moves(self):
        body = "Levaremos a manobra a uma posicao (diagrama 58 à esquerda). 1.Kb4 Ka6 2.Kc5"

        self.assertEqual("da esquerda", last_part(body, "da esquerda", "da direita"))

    def test_the_last_half_named_before_the_first_move_wins(self):
        body = "À direita segue Rh1, ...g6 e g4. À esquerda não é tão imediato: 1.Rxa5 bxa5 2.b6"

        self.assertEqual("da esquerda", last_part(body, "da esquerda", "da direita"))

    def test_a_half_named_after_the_first_move_does_not_count(self):
        body = "1.f5 Kf7 2.Ke5, e à esquerda nada muda"

        self.assertEqual("da direita", last_part(body, "da esquerda", "da direita"))

    def test_without_a_name_the_order_stays(self):
        self.assertEqual("da direita", last_part("1.Bh7+ Kh8", "da esquerda", "da direita"))

    def test_a_name_that_points_at_two_quarters_changes_nothing(self):
        quarters = ("de cima a esquerda", "de cima a direita", "de baixo a esquerda", "de baixo a direita")

        self.assertEqual("de baixo a direita", last_part("Veja à esquerda: 1.e4", *quarters))


class FullPdfDocumentTests(unittest.TestCase):
    """O texto do PDF inteiro, com o campo e sem ele."""

    def document(self, *diagrams: dict[str, object]) -> str:
        text, _records, _summary = full_pdf_document([page(7, "1.e4 e5\nAgora as brancas ganham.\n", list(diagrams))])
        return text

    def test_the_header_block_of_the_diagram_lands_where_the_diagram_is(self):
        lines = self.document(diagram(0, text_offset=8)).splitlines()

        self.assertEqual("1.e4 e5", lines[1])
        self.assertEqual('[Event "PDF Diagram OCR"]', lines[2])
        self.assertEqual("Agora as brancas ganham.", lines[-1])

    def test_without_the_field_the_diagram_stays_at_the_end_of_the_page(self):
        lines = self.document(diagram(0)).splitlines()

        self.assertEqual(["1.e4 e5", "Agora as brancas ganham."], lines[1:3])
        self.assertEqual('[Event "PDF Diagram OCR"]', lines[3])

    def test_a_crooked_field_is_the_same_as_no_field(self):
        for value in ("meio da pagina", -1, 10**9, None, [9], float("nan")):
            with self.subTest(value=value):
                lines = self.document(diagram(0, text_offset=value)).splitlines()

                self.assertEqual(["1.e4 e5", "Agora as brancas ganham."], lines[1:3])
                self.assertEqual('[Event "PDF Diagram OCR"]', lines[3])

    def test_each_diagram_of_the_page_lands_at_its_own_point(self):
        lines = self.document(diagram(0, text_offset=0), diagram(1, text_offset=8)).splitlines()

        self.assertEqual('[Event "PDF Diagram OCR"]', lines[1])
        # Pela posicao do texto da pagina, e nao por um numero de linha: uma tag nova no
        # bloco de cabecalho empurra tudo o que vem depois dele e nao muda nada disto.
        page_text = lines.index("1.e4 e5")
        self.assertTrue(lines[page_text - 1].startswith("{ Diagrama OCR 0:"), lines[page_text - 1])
        self.assertEqual('[Event "PDF Diagram OCR"]', lines[page_text + 1])
        self.assertEqual("Agora as brancas ganham.", lines[-1])

    def test_the_comment_of_the_diagram_lands_in_the_game_its_fen_opens(self):
        """Acima do bloco ele e movetext da partida anterior, e descreve a `[FEN]` dela.

        Medido nos quatro livros de teste pelo fluxo do PDF inteiro: dos 1.525 comentarios,
        1.525 ficavam na partida do diagrama anterior e 0 na do proprio `[FEN]`.
        """
        text = self.document(diagram(0, text_offset=8))
        segments = split_games(text)

        self.assertEqual(["", "0"], [segment.headers.get("DiagramOCR", "") for segment in segments])
        self.assertNotIn("Diagrama OCR 0:", segments[0].body)
        self.assertIn("Diagrama OCR 0:", segments[1].body)
        self.assertIn("Agora as brancas ganham.", segments[1].body)

    def test_a_fen_corrected_in_the_queue_reaches_the_comment_below_the_block(self):
        """O elo inteiro no texto do PDF inteiro: o bloco, o comentario e os lances da pagina.

        O comentario e a unica parte do bloco que a revisao procura pelo texto em volta, e nao
        por uma tag: escrito abaixo do cabecalho, ele precisa ser achado ali
        (`diagram_text._block_comment`), senao a correcao muda o `[FEN]` e deixa no texto um
        "revisão necessária" sobre uma posicao que a pessoa acabou de conferir. E tambem o que
        prova que ele esta encostado no bloco: longe dele, a revisao nao o procura.
        """
        read = diagram(0, text_offset=8, review="pending", min_confidence=0.3)
        reviewed = {**read, "fen": "8/8/8/8/8/8/8/K5kr w - - 0 1", "review": "accepted", "min_confidence": 0.3}
        text, _records, _summary = full_pdf_document([page(7, "1.e4 e5\nAgora as brancas ganham.\n", [read])])

        result = apply_edits(text, sync_reviewed_blocks(text, [(read, reviewed)]).edits)
        game = split_games(result)[1]

        self.assertEqual("8/8/8/8/8/8/8/K5kr w - - 0 1", game.headers["FEN"])
        self.assertEqual("0", game.headers["DiagramOCRReview"])
        self.assertIn("{ Diagrama OCR 0: confiança 30.0% | origem: página 7 }", game.body)
        self.assertNotIn("revisão necessária", result)

    def test_the_page_text_survives_whole(self):
        document = self.document(diagram(0, text_offset=8))

        self.assertIn("1.e4 e5", document)
        self.assertIn("Agora as brancas ganham.", document)


if __name__ == "__main__":
    unittest.main()
