"""O diagrama que a propria partida confirma nao a corta mais em duas.

O reconhecimento do PDF inteiro escreve cada diagrama como bloco de cabecalho PGN, e todo
bloco depois de movetext abre partida nova. O diagrama impresso no meio de uma partida a
cortava, e a segunda metade partia da FEN do bloco -- com o lado a jogar chutado, porque o
leitor de diagrama supoe brancas. No Hansen eram 278 segmentos para 146 partidas.

Aqui a colocacao de pecas do bloco e comparada com a posicao a que a partida chegou.
Confere: o bloco vira `{[#]}` depois do lance que leva a posicao. Nao confere: o bloco fica
e continua abrindo partida. As partidas e as frases sao inventadas; os blocos sao os que
`diagram_text.diagram_header_block` escreve de verdade.
"""

from __future__ import annotations

import unittest

import _isolation  # noqa: F401
import chess

from pgn_live_editor.core.book_import import BookImportOptions, convert_book_text
from pgn_live_editor.core.diagram_merge import (
    MERGE_LOOKBACK_PLIES,
    MERGED,
    MISMATCH,
    NO_MOVES,
    SEPARATED,
    UNREADABLE_FEN,
    merge_confirmed_diagrams,
)
from pgn_live_editor.core.diagram_text import (
    diagram_block,
    diagram_comment,
    diagram_header_block,
    mark_comment,
    place_in_text,
)
from pgn_live_editor.core.fen_tools import DIAGRAM_MARK, start_fen_of
from pgn_live_editor.core.game_splitter import split_games
from pgn_live_editor.core.normalizer import LiveTextNormalizer
from pgn_live_editor.core.parser import TolerantParser
from pgn_live_editor.core.tokenizer import PGNTokenizer

# 1.e4 e5 2.Nf3 Nc6 3.Bb5, a posicao mais citada que existe: e dela que partem os blocos.
OPENING = "1.e4 e5 2.Nf3 Nc6 3.Bb5"
AFTER_FIVE = "r1bqkbnr/pppp1ppp/2n5/1B2p3/4P3/5N2/PPPP1PPP/RNBQK2R"
#: Nove meio-lances depois de `3.Bb5`, nenhum deles reversivel: a janela alcanca `3.Bb5`
#: daqui e nao de um lance mais adiante, e nenhuma posicao se repete para confundi-la.
NINE_MORE_PLIES = "3...a6 4.Ba4 b5 5.Bb3 Nf6 6.d3 Bc5 7.Nc3 d6"

READ = {
    "pdf_path": "C:/livros/exemplo.pdf",
    "page": 7,
    "diagram": 0,
    "fen": f"{AFTER_FIVE} w - - 0 1",
    "min_confidence": 0.71,
    "review": "pending",
    "problems": [],
}


def block(**changes) -> str:
    """O bloco de um diagrama como a leitura de uma pagina o insere: comentario e cabecalho."""
    return diagram_block({**READ, **changes})


def block_with_the_comment_below(**changes) -> str:
    """O bloco como o reconhecimento do PDF inteiro o escreve: cabecalho e, abaixo, o comentario.

    O bloco abre partida nova, entao o comentario acima dele ficava no fim da partida anterior,
    descrevendo uma `[FEN]` que nao era a dela (`ui/controllers/full_pdf.full_pdf_document`).
    Sem os problemas, como ali.
    """
    record = {**READ, **changes}
    return diagram_header_block(record) + "\n" + diagram_comment(record, problems=False)


def mark(**changes) -> str:
    """O que a juncao deixa no lugar do bloco: a marca e, com ela, o comentario do diagrama.

    Longe do bloco, o comentario ganha o nome do PDF na origem: ele passa a ser a unica ancora
    deste diagrama no texto (`diagram_text.with_pdf_in_origin`).
    """
    return f"{DIAGRAM_MARK} {mark_comment({**READ, **changes}, problems=True)}"


def mark_without_problems(**changes) -> str:
    """A marca do bloco do PDF inteiro: o comentario de la nao lista problemas."""
    return f"{DIAGRAM_MARK} {mark_comment({**READ, **changes}, problems=False)}"


def document(*parts: str) -> str:
    return "\n".join(parts)


class MergeTests(unittest.TestCase):
    def test_diagram_at_the_end_of_the_main_line_becomes_a_mark_in_one_game(self):
        text = document(OPENING, block(), "3...a6 4.Ba4 Nf6 1-0")

        result = merge_confirmed_diagrams(text)

        self.assertEqual([MERGED], [verdict.reason for verdict in result.verdicts])
        self.assertEqual([0], [verdict.plies_back for verdict in result.merged])
        self.assertNotIn("[FEN", result.text)
        self.assertNotIn("[DiagramOCR", result.text)
        self.assertIn("3.Bb5 {[#]}", result.text)
        self.assertEqual(1, len(split_games(result.text)))

    def test_the_comment_of_the_diagram_goes_with_the_mark(self):
        """Sem o bloco, o comentario e o unico lugar do texto que diz de que diagrama a marca e."""
        text = document(OPENING, block(), "3...a6 1-0")

        result = merge_confirmed_diagrams(text)

        self.assertIn(f"3.Bb5 {mark()}", result.text)
        self.assertEqual(1, result.text.count("Diagrama OCR 0:"), f"o comentario e um so:\n{result.text}")

    def test_the_joined_diagram_is_found_in_the_text_as_confirmed_by_the_moves(self):
        """Quem revisa reconhece o diagrama juntado: a posicao dele ja tem lugar no texto."""
        text = document(OPENING, block(), "3...a6 1-0")

        place = place_in_text(merge_confirmed_diagrams(text).text, READ)

        self.assertIsNotNone(place)
        assert place is not None
        self.assertTrue(place.merged)

    def test_a_diagram_that_does_not_match_is_still_found_by_its_block(self):
        text = document("1.e4 e5 2.Nf3 Nc6 3.Bc4", block(), "3...Bc5 1-0")

        place = place_in_text(merge_confirmed_diagrams(text).text, READ)

        self.assertIsNotNone(place)
        assert place is not None
        self.assertFalse(place.merged)

    def test_the_moves_of_both_halves_end_up_in_one_game(self):
        text = document(OPENING, block(), "3...a6 4.Ba4 Nf6 1-0")

        segments = split_games(merge_confirmed_diagrams(text).text)

        self.assertEqual(1, len(segments))
        self.assertIn("1.e4", segments[0].body)
        self.assertIn("4.Ba4", segments[0].body)
        self.assertIn("1-0", segments[0].body)

    def test_the_mark_goes_after_the_move_that_reaches_the_position(self):
        """O texto correu dois meio-lances alem do diagrama; a marca volta para o lance dele."""
        text = document("1.e4 e5 2.Nf3 Nc6 3.Bb5 a6 4.Ba4", block(), "4...Nf6 1-0")

        result = merge_confirmed_diagrams(text)

        self.assertEqual([2], [verdict.plies_back for verdict in result.merged])
        self.assertIn(f"3.Bb5 {mark()} a6 4.Ba4", result.text)

    def test_a_diagram_that_does_not_match_keeps_opening_a_game(self):
        text = document("1.e4 e5 2.Nf3 Nc6 3.Bc4", block(), "3...Bc5 1-0")

        result = merge_confirmed_diagrams(text)

        self.assertEqual([MISMATCH], [verdict.reason for verdict in result.verdicts])
        self.assertEqual(text, result.text)
        self.assertEqual(2, len(split_games(result.text)))

    def test_the_position_the_block_reads_is_compared_only_by_its_placement(self):
        """O lado a jogar e o roque do bloco sao chute do leitor; a colocacao e o que ele viu."""
        text = document(OPENING, block(fen=f"{AFTER_FIVE} w KQkq - 0 1"), "3...a6 1-0")

        self.assertEqual([MERGED], [verdict.reason for verdict in merge_confirmed_diagrams(text).verdicts])

    def test_the_side_to_move_of_the_joined_game_comes_from_the_moves(self):
        """O bloco dizia brancas no lance 1; depois de 3.Bb5 e a vez das pretas no lance 3."""
        text = document(OPENING, block(), "3...a6 1-0")

        body = split_games(merge_confirmed_diagrams(text).text)[0].body
        board = chess.Board()
        for move in ("e4", "e5", "Nf3", "Nc6", "Bb5"):
            board.push_san(move)

        self.assertIn("3...a6", body)
        self.assertEqual(chess.BLACK, board.turn)
        self.assertEqual(3, board.fullmove_number)

    def test_a_chain_of_diagrams_joins_into_a_single_game(self):
        text = document(
            OPENING,
            block(),
            "3...a6 4.Ba4",
            block(diagram=1, page=8, fen="r1bqkbnr/1ppp1ppp/p1n5/4p3/B3P3/5N2/PPPP1PPP/RNBQK2R b - - 0 4"),
            "4...Nf6 1-0",
        )

        result = merge_confirmed_diagrams(text)

        self.assertEqual([MERGED, MERGED], [verdict.reason for verdict in result.verdicts])
        self.assertEqual(1, len(split_games(result.text)))
        self.assertEqual(2, result.text.count("{[#]}"))

    def test_a_diagram_whose_position_is_only_in_a_variation_keeps_opening_a_game(self):
        """`4.Bc4` esta numa variante. A evidencia de uma linha lateral nao junta duas partidas."""
        text = document(
            "1.e4 e5 2.Nf3 Nc6 3.Bb5 a6 ( 3...Nf6 4.Bc4 ) 4.Ba4",
            block(fen="r1bqkbnr/pppp1ppp/2n2n2/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R b - - 0 4"),
            "4...Nf6 1-0",
        )

        result = merge_confirmed_diagrams(text)

        self.assertEqual([MISMATCH], [verdict.reason for verdict in result.verdicts])

    def test_a_diagram_at_the_far_edge_of_the_window_still_becomes_a_mark(self):
        text = document(f"{OPENING} {NINE_MORE_PLIES}", block(), "8.Bg5 1-0")

        result = merge_confirmed_diagrams(text)

        self.assertEqual([MERGE_LOOKBACK_PLIES - 1], [verdict.plies_back for verdict in result.merged])
        self.assertIn(f"3.Bb5 {mark()} 3...a6", result.text)

    def test_a_diagram_one_ply_past_the_window_keeps_opening_a_game(self):
        text = document(f"{OPENING} {NINE_MORE_PLIES} 8.Bg5", block(), "8...h6 1-0")

        result = merge_confirmed_diagrams(text)

        self.assertEqual([MISMATCH], [verdict.reason for verdict in result.verdicts])

    def test_a_diagram_with_no_moves_before_it_keeps_opening_a_game(self):
        text = document("{ Prosa do capítulo, sem lance nenhum. }", block(), "1.e4 1-0")

        result = merge_confirmed_diagrams(text)

        self.assertEqual([NO_MOVES], [verdict.reason for verdict in result.verdicts])
        self.assertEqual(text, result.text)

    def test_a_diagram_that_opens_the_document_keeps_opening_it(self):
        """Nada antes dele: o diagrama e a posicao inicial da partida, e nao confirmacao de lance."""
        text = document(block(), "1.e4 e5 1-0")

        result = merge_confirmed_diagrams(text)

        self.assertEqual([NO_MOVES], [verdict.reason for verdict in result.verdicts])
        self.assertEqual(text, result.text)

    def test_a_separator_line_before_the_block_keeps_the_games_apart(self):
        """Quem escreveu `=== Partida 2 ===` disse que ali comeca outra partida."""
        text = document(OPENING, "=== Partida 2 ===", diagram_header_block(READ), "3...a6 1-0")

        result = merge_confirmed_diagrams(text)

        self.assertEqual([SEPARATED], [verdict.reason for verdict in result.verdicts])
        self.assertIn("=== Partida 2 ===", result.text)

    def test_an_unreadable_fen_is_said_and_not_compared(self):
        text = document(OPENING, block(fen="nao e posicao"), "3...a6 1-0")

        result = merge_confirmed_diagrams(text)

        self.assertEqual([UNREADABLE_FEN], [verdict.reason for verdict in result.verdicts])
        self.assertEqual(text, result.text)

    def test_a_header_block_without_the_diagram_tag_is_left_alone(self):
        """Um `[FEN]` posto a mao numa partida qualquer nao e diagrama lido de PDF."""
        text = document(OPENING, f'[SetUp "1"]\n[FEN "{AFTER_FIVE} b - - 0 3"]', "3...a6 1-0")

        result = merge_confirmed_diagrams(text)

        self.assertEqual((), result.verdicts)
        self.assertEqual(text, result.text)

    def test_text_without_any_diagram_block_is_returned_as_it_is(self):
        text = "1.e4 e5 2.Nf3 Nc6 3.Bb5 a6 1-0"

        self.assertEqual(text, merge_confirmed_diagrams(text).text)


class LocaleTests(unittest.TestCase):
    def test_a_book_in_portuguese_notation_confirms_its_diagram(self):
        text = document("1.e4 e5 2.Cf3 Cc6 3.Bb5", block(), "3...a6 4.Ba4 1-0")

        self.assertEqual([MERGED], [v.reason for v in merge_confirmed_diagrams(text, locale="pt").verdicts])

    def test_the_wrong_locale_does_not_read_the_moves_and_keeps_the_game_apart(self):
        text = document("1.e4 e5 2.Cf3 Cc6 3.Bb5", block(), "3...a6 4.Ba4 1-0")

        self.assertEqual([MISMATCH], [v.reason for v in merge_confirmed_diagrams(text, locale="en").verdicts])


class ConversionTests(unittest.TestCase):
    """A juncao entra no fim de `convert_book_text`, que e onde os lances ficam legiveis."""

    def test_converting_a_book_page_joins_the_diagram_into_the_game(self):
        text = document(
            "{ PDF página 7 }",
            OPENING,
            block(),
            "Como as pretas seguem? 3...a6 4.Ba4 Nf6 1-0",
        )

        report = convert_book_text(text, BookImportOptions(locale="en"))

        self.assertEqual(1, report.stats["merged_diagrams"])
        self.assertEqual(1, len(split_games(report.text)))
        self.assertIn("3.Bb5 {[#]}", report.text)
        self.assertIn("{Como as pretas seguem?}", report.text)

    def test_the_summary_says_how_many_diagrams_the_moves_confirmed(self):
        text = document(OPENING, block(), "3...a6 1-0")

        summary = convert_book_text(text, BookImportOptions(locale="en")).summary()

        self.assertIn("1 diagrama(s) confirmado(s) pelos lances da própria partida", summary)

    def test_a_book_without_diagram_blocks_says_nothing_about_them(self):
        report = convert_book_text("1.e4 e5 2.Nf3 Nc6 3.Bb5 a6 1-0", BookImportOptions(locale="en"))

        self.assertEqual(0, report.stats["merged_diagrams"])
        self.assertNotIn("confirmado", report.summary())


class GuessedSideOfTheGameAboveTests(unittest.TestCase):
    """A partida de cima parte de um diagrama cuja vez foi chutada: a comparacao le a vez certa.

    O bloco que **abre** a partida traz a vez que o reconhecimento supos (`default` = brancas)
    e o editor a troca pelos lances impressos (`parser._deduce_start_side`). A comparacao daqui
    lia a mesma partida sem essa troca: todo lance preto impresso era ilegal, a linha principal
    nao existia, e o diagrama de baixo saia `NO_MOVES` contra uma linha que ninguem ve.

    Posicoes inventadas: rei e cavalo pretos contra rei e torre brancas, em que `Nd4` so as
    pretas jogam e as duas vezes sao legais -- que e quando a leitura adivinha.
    """

    PLACEMENT = "4k3/8/4n3/8/8/8/3R4/4K3"
    #: Depois de `12...Nd4 13.Rd3`, a posicao do segundo diagrama.
    AFTER_RD3 = "4k3/8/8/8/3n4/3R4/8/4K3"

    def document(self, side_source: str) -> str:
        above = diagram_block({**READ, "page": 42, "fen": f"{self.PLACEMENT} w - - 0 1", "side_source": side_source})
        below = diagram_block({**READ, "page": 43, "fen": f"{self.AFTER_RD3} w - - 0 1", "side_source": side_source})
        return document(above, "12...Nd4 13.Rd3", below, "13...Nf5 14.Rf3 *")

    def test_the_diagram_below_joins_a_game_that_starts_from_a_guessed_side(self):
        result = merge_confirmed_diagrams(self.document("default"))

        # O primeiro bloco nao tem partida acima para continuar: ele abre uma, como sempre.
        self.assertEqual([NO_MOVES, MERGED], [verdict.reason for verdict in result.verdicts])
        self.assertEqual(0, result.verdicts[1].plies_back)
        self.assertIn(f"13.Rd3 {DIAGRAM_MARK}", result.text)

    def test_the_joined_game_keeps_every_move_the_page_printed(self):
        result = merge_confirmed_diagrams(self.document("default"))

        for san in ("12...Nd4", "13.Rd3", "13...Nf5", "14.Rf3"):
            with self.subTest(san=san):
                self.assertIn(san, result.text)

    def test_a_side_that_the_page_stated_is_not_second_guessed(self):
        """Lida, a vez da `[FEN]` manda, mesmo contra os lances: quem avisa e o lado da
        contradicao (`side_contradicted`), e nao uma troca por baixo da leitura."""
        result = merge_confirmed_diagrams(self.document("text"))

        # `Nd4` nao e lance das brancas: a linha de cima para no primeiro lance impresso, chega
        # ao diagrama de baixo numa posicao que nao e a dele, e os dois blocos ficam no texto.
        self.assertEqual([NO_MOVES, MISMATCH], [verdict.reason for verdict in result.verdicts])
        self.assertNotIn(DIAGRAM_MARK, result.text)


def read_moves(text: str) -> tuple[list[str], list[str]]:
    """Os SAN de todos os lances que o editor le na primeira partida deste texto, e os alertas.

    A pergunta das `AbsorbedBodyTests` e se os lances que a pagina imprimiu continuam sendo
    lances depois da juncao, e isso so o parser responde: ele e quem recusa um lance que a
    posicao nao joga (`UNRECOGNIZED_MOVE`), e e a exportacao que depois deixa esse lance de
    fora.
    """
    segment = split_games(text)[0]
    normalized = LiveTextNormalizer().normalize_with_mapping(segment.body, segment.raw_offset)
    ast = TolerantParser(locale="en").parse(
        PGNTokenizer().tokenize(normalized), start_fen=start_fen_of(segment.headers)
    )

    def every(moves):
        for move in moves:
            yield move.display_san
            for variation in move.variations:
                yield from every(variation)

    return list(every(ast.moves)), [issue.code for issue in ast.issues]


class AbsorbedBodyTests(unittest.TestCase):
    """O que o livro imprimiu **abaixo** do bloco parte da posicao do diagrama, e nao do fim da linha.

    A pagina extraida as vezes traz o bloco alguns meio-lances depois do lance que leva a
    posicao (`MERGE_LOOKBACK_PLIES`), e dai as duas posicoes sao diferentes. Enfiado no fim da
    linha, o corpo que era alternativa ao lance impresso acima do bloco ficava com todo lance
    ilegal, e a `[FEN]` do bloco, que era o que o ancorava, saiu do texto com a juncao: eram 25
    dos 30 lances de uma partida do *Stonewall* (pagina 296) que a juncao apagava.

    Alternativa vira variante na marca; continuacao segue no fim da linha, como sempre.
    """

    #: A linha de cima corre um meio-lance alem do diagrama: a marca cai em `3.Bb5` e `3...a6`
    #: fica depois dela. Depois de `3...a6` jogam as brancas, e `Nf6` so as pretas jogam.
    ONE_PLY_PAST = "1.e4 e5 2.Nf3 Nc6 3.Bb5 3...a6"

    def test_an_alternative_printed_below_the_block_becomes_a_variation_at_the_mark(self):
        text = document(self.ONE_PLY_PAST, block(), "3...Nf6 4.Nc3")

        result = merge_confirmed_diagrams(text)
        sans, codes = read_moves(result.text)

        self.assertEqual([1], [verdict.plies_back for verdict in result.merged])
        self.assertIn("( 3...Nf6 4.Nc3 ) 3...a6", result.text)
        self.assertEqual(1, len(split_games(result.text)))
        self.assertEqual(["e4", "e5", "Nf3", "Nc6", "Bb5", "Nf6", "Nc3", "a6"], sans)
        self.assertNotIn("UNRECOGNIZED_MOVE", codes)

    def test_a_continuation_printed_below_the_block_stays_in_the_main_line(self):
        """`4.Ba4` nao e lance das pretas: ele continua de onde a linha parou, e fica no fim."""
        text = document(self.ONE_PLY_PAST, block(), "4.Ba4 Nf6")

        result = merge_confirmed_diagrams(text)
        sans, codes = read_moves(result.text)

        self.assertEqual([1], [verdict.plies_back for verdict in result.merged])
        self.assertNotIn("(", result.text)
        self.assertEqual(["e4", "e5", "Nf3", "Nc6", "Bb5", "a6", "Ba4", "Nf6"], sans)
        self.assertNotIn("UNRECOGNIZED_MOVE", codes)

    def test_a_body_legal_in_both_places_goes_by_the_printed_number(self):
        """`3...Nf6` e legal na marca e no fim da linha; `3...` e o numero do lance de depois da marca."""
        text = document("1.e4 e5 2.Nf3 Nc6 3.Bb5 3...a6 4.Ba4", block(), "3...Nf6 4.Nc3")

        result = merge_confirmed_diagrams(text)

        self.assertEqual([2], [verdict.plies_back for verdict in result.merged])
        self.assertIn("( 3...Nf6 4.Nc3 ) 3...a6 4.Ba4", result.text)

    def test_a_body_whose_printed_number_is_the_next_one_continues_the_line(self):
        """Mesma posicao, numero do lance seguinte: `4...Nf6` continua a linha, e fica no fim."""
        text = document("1.e4 e5 2.Nf3 Nc6 3.Bb5 3...a6 4.Ba4", block(), "4...Nf6 5.Nc3")

        result = merge_confirmed_diagrams(text)

        self.assertEqual([2], [verdict.plies_back for verdict in result.merged])
        self.assertNotIn("(", result.text)
        self.assertTrue(result.text.rstrip().endswith("4...Nf6 5.Nc3"), result.text)

    def test_a_block_followed_only_by_prose_is_not_moved(self):
        """Sem lance abaixo dele nao ha o que ressincronizar, e a marca entra como sempre."""
        text = document(self.ONE_PLY_PAST, block(), "{ A posição fala por si. }")

        result = merge_confirmed_diagrams(text)

        self.assertEqual([1], [verdict.plies_back for verdict in result.merged])
        self.assertNotIn("(", result.text)


class CommentBelowTheBlockTests(unittest.TestCase):
    """O comentario escrito **abaixo** do bloco tambem viaja com a marca.

    O reconhecimento do PDF inteiro o escreve ali desde a Fase 56, porque o bloco abre partida
    nova e acima dele e movetext da partida anterior. A juncao o procurava so no fim da partida
    de cima, que e onde a leitura de uma pagina o insere: nos 226 blocos que juntam nos quatro
    livros de teste ele nao viajava, ficava onde o bloco estava, uma linha adiante da marca.
    """

    def test_the_comment_below_the_block_goes_with_the_mark(self):
        text = document(OPENING, block_with_the_comment_below(), "3...a6 1-0")

        result = merge_confirmed_diagrams(text)

        self.assertEqual([MERGED], [verdict.reason for verdict in result.verdicts])
        self.assertIn(f"3.Bb5 {mark_without_problems()}", result.text)
        self.assertEqual(1, result.text.count("Diagrama OCR 0:"), f"o comentario e um so:\n{result.text}")
        self.assertEqual(["e4", "e5", "Nf3", "Nc6", "Bb5", "a6"], read_moves(result.text)[0])

    def test_the_mark_with_the_comment_is_where_the_review_finds_this_diagram(self):
        """Sem o comentario ao lado dela, a marca nao diz de que diagrama e, e o duplo clique
        escrevia uma segunda copia do bloco no meio da partida (`diagram_text.place_in_text`)."""
        text = document(OPENING, block_with_the_comment_below(), "3...a6 1-0")

        place = place_in_text(merge_confirmed_diagrams(text).text, READ)

        self.assertIsNotNone(place)
        assert place is not None
        self.assertTrue(place.merged)

    def test_a_comment_above_the_block_still_goes_with_the_mark(self):
        """Todo projeto gravado antes da Fase 56 o tem acima, e e de la que ele tem de sair."""
        text = document(OPENING, block(), "3...a6 1-0")

        result = merge_confirmed_diagrams(text)

        self.assertIn(f"3.Bb5 {mark()}", result.text)
        self.assertEqual(["e4", "e5", "Nf3", "Nc6", "Bb5", "a6"], read_moves(result.text)[0])


if __name__ == "__main__":
    unittest.main()
