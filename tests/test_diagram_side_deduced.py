"""A vez de jogar que o reconhecimento adivinhou e o primeiro lance do livro desmente.

Um diagrama cujo PDF nao diz de quem e a vez sai da leitura com as brancas jogando
(`side_source == "default"`). Quando a pagina seguia com `12...Nd4`, o lance era ilegal para
as brancas, nao era reconhecido e levava os seguintes com ele -- a partida inteira do bloco.

O bloco de cabecalho passou a dizer de onde a vez veio (`[DiagramOCRSide]`), e so com ela em
`default` o parser troca a vez pela que o comeco do livro mostra, sempre com aviso.

Posicoes e frases inventadas aqui: nada de texto de livro no repositorio.
"""

from __future__ import annotations

import unittest

import _isolation  # noqa: F401

from pgn_live_editor.core.diagram_text import (
    diagram_comment,
    diagram_header_block,
    parse_flags,
    side_was_guessed,
    sync_reviewed_blocks,
)
from pgn_live_editor.core.issues import DIAGRAM_SIDE_DEDUCED, UNRECOGNIZED_MOVE
from pgn_live_editor.core.parser import TolerantParser
from pgn_live_editor.core.text_ops import apply_edits
from pgn_live_editor.core.tokenizer import PGNTokenizer
from pgn_live_editor.services.parse_worker import ParseConfig, ParsePipeline

#: Rei e cavalo pretos, rei e torre brancas. `Nd4` so as pretas jogam, e as duas vezes sao
#: legais -- que e exatamente quando a leitura adivinha (`semantics.infer_side_to_move`).
PLACEMENT = "4k3/8/4n3/8/8/8/3R4/4K3"
READ_FEN = f"{PLACEMENT} w - - 0 1"

#: A pagina continua do diagrama, numerada como o livro numera.
CONTINUES = "12...Nd4 13.Rd3 Nf5 14.Rf3 *"

#: O registro que o reconhecimento integral grava para esse diagrama.
GUESSED = {
    "pdf_path": "C:/livros/inventado.pdf",
    "page": 42,
    "diagram": 0,
    "fen": READ_FEN,
    "side_to_move": "w",
    "side_source": "default",
    "min_confidence": 0.99,
    "review": "pending",
    "problems": [],
}

#: Depois da fila de revisao: a pessoa disse que jogam as pretas (`apply_manual_fen`).
DECIDED = {
    **GUESSED,
    "fen": f"{PLACEMENT} b - - 0 1",
    "side_to_move": "b",
    "side_source": "manual",
    "review": "accepted",
}


def parse(body: str, fen: str = READ_FEN, *, guessed: bool = True):
    """A FEN de um diagrama de PDF, que e a unica que chega aqui: `start_fen_from_diagram`
    acompanha toda `[FEN]` de bloco de diagrama, adivinhada a vez ou nao (Fase 45)."""
    tokens = PGNTokenizer().tokenize(body)
    return TolerantParser(locale="en").parse(
        tokens, start_fen=fen, start_side_guessed=guessed, start_fen_from_diagram=True
    )


def codes(ast) -> list[str]:
    return [issue.code for issue in ast.issues]


class HeaderTagTests(unittest.TestCase):
    def test_the_block_says_where_the_side_to_move_came_from(self):
        self.assertIn('[DiagramOCRSide "default"]', diagram_header_block(GUESSED))
        self.assertIn('[DiagramOCRSide "manual"]', diagram_header_block(DECIDED))

    def test_a_record_without_the_field_says_so(self):
        """Projeto gravado antes da R-504 nao tem a origem; `?` e "nao sei", nao "sem origem"."""
        older = {key: value for key, value in GUESSED.items() if key != "side_source"}

        self.assertIn('[DiagramOCRSide "?"]', diagram_header_block(older))

    def test_only_the_guess_authorizes_deducing(self):
        self.assertTrue(side_was_guessed({"DiagramOCRSide": "default"}))
        for value in ("manual", "text", "question", "legality", "impossible", "moves", "?", ""):
            with self.subTest(value=value):
                self.assertFalse(side_was_guessed({"DiagramOCRSide": value}))

    def test_the_caption_move_is_a_guess_too(self):
        """A legenda que traz o lance que levou ao diagrama da a vez trocada (Fase 66)."""
        self.assertTrue(side_was_guessed({"DiagramOCRSide": "caption-move"}))

    def test_a_caption_move_side_is_turned_by_the_first_move_of_the_book(self):
        """O cabecalho inteiro: `caption-move` chega ao parser como vez adivinhada e e trocada."""
        headers = {"FEN": READ_FEN, "SetUp": "1", "DiagramOCRSide": "caption-move"}
        flags = parse_flags(headers)
        tokens = PGNTokenizer().tokenize(CONTINUES)

        ast = TolerantParser(locale="en").parse(tokens, start_fen=READ_FEN, **flags)

        self.assertIn(DIAGRAM_SIDE_DEDUCED, codes(ast))
        self.assertNotIn(UNRECOGNIZED_MOVE, codes(ast))

    def test_a_side_the_text_declares_is_not_turned(self):
        """`text` e o livro dizendo a vez: o primeiro lance contra ela fica recusado."""
        headers = {"FEN": READ_FEN, "SetUp": "1", "DiagramOCRSide": "text"}
        tokens = PGNTokenizer().tokenize(CONTINUES)

        ast = TolerantParser(locale="en").parse(tokens, start_fen=READ_FEN, **parse_flags(headers))

        self.assertNotIn(DIAGRAM_SIDE_DEDUCED, codes(ast))
        self.assertIn(UNRECOGNIZED_MOVE, codes(ast))

    def test_a_header_without_the_tag_does_not_authorize_deducing(self):
        """Bloco de uma versao anterior, ou `[FEN]` posto a mao pela pessoa."""
        self.assertFalse(side_was_guessed({"FEN": READ_FEN, "SetUp": "1"}))


class ReviewFollowsTheTagTests(unittest.TestCase):
    """A revisao a mao tem de apagar o `default` do texto, senao o parser deduz por cima dela."""

    def text(self, record) -> str:
        return diagram_comment(record, problems=False) + "\n" + diagram_header_block(record) + "\n"

    def test_deciding_the_side_by_hand_rewrites_the_tag(self):
        text = self.text(GUESSED)

        result = apply_edits(text, sync_reviewed_blocks(text, [(GUESSED, DECIDED)]).edits)

        self.assertIn('[DiagramOCRSide "manual"]', result)
        self.assertNotIn('[DiagramOCRSide "default"]', result)
        self.assertEqual(self.text(DECIDED), result)

    def test_a_block_written_without_the_tag_still_follows_the_review(self):
        """Texto de um projeto antigo: a revisao continua chegando ao FEN e a marca."""
        older = self.text(GUESSED).replace('[DiagramOCRSide "default"]\n', "")

        sync = sync_reviewed_blocks(older, [(GUESSED, DECIDED)])

        self.assertEqual([], sync.left_alone)
        self.assertIn(f'[FEN "{DECIDED["fen"]}"]', apply_edits(older, sync.edits))

    def test_a_tag_changed_by_hand_leaves_the_whole_block_alone(self):
        changed = self.text(GUESSED).replace('[DiagramOCRSide "default"]', '[DiagramOCRSide "eu conferi"]')

        sync = sync_reviewed_blocks(changed, [(GUESSED, DECIDED)])

        self.assertEqual(([], [DECIDED]), (sync.edits, sync.left_alone))


class DeducedFromTheBookTests(unittest.TestCase):
    def test_a_black_numbered_first_move_turns_the_side_and_the_move_number(self):
        ast = parse(CONTINUES)

        self.assertEqual(f"{PLACEMENT} b - - 0 12", ast.start_fen)
        self.assertEqual([DIAGRAM_SIDE_DEDUCED], codes(ast))
        self.assertEqual(["Nd4", "Rd3", "Nf5", "Rf3"], [move.display_san for move in ast.moves])

    def test_the_warning_names_the_move_that_decided_and_both_sides(self):
        issue = parse(CONTINUES).issues[0]

        self.assertEqual("warning", issue.severity)
        self.assertIn("'Nd4'", issue.message)
        self.assertIn("jogam as pretas", issue.message)
        self.assertIn("supôs as brancas", issue.message)
        self.assertIn("de 1 a 12", issue.message)

    def test_without_a_printed_number_the_legality_alone_turns_the_side(self):
        ast = parse("{Quem joga agora?} Nd4 Rd3 *")

        self.assertEqual(f"{PLACEMENT} b - - 0 1", ast.start_fen)
        self.assertEqual([DIAGRAM_SIDE_DEDUCED], codes(ast))

    def test_the_printed_number_alone_renumbers_without_turning_the_side(self):
        """`13.Rd3` concorda com a vez lida: a vez fica, e o numero do livro entra (Fase 45)."""
        ast = parse("13.Rd3 Kd8 14.Rf3 *")

        self.assertEqual(f"{PLACEMENT} w - - 0 13", ast.start_fen)
        self.assertNotIn(DIAGRAM_SIDE_DEDUCED, codes(ast))


class LeftAsReadTests(unittest.TestCase):
    def test_a_side_that_was_read_is_not_turned_by_the_book(self):
        """`side_source` de legenda contrariado pelo lance: a leitura manda, o lance nao."""
        ast = parse(CONTINUES, guessed=False)

        self.assertIsNone(ast.start_fen)
        self.assertNotIn(DIAGRAM_SIDE_DEDUCED, codes(ast))
        # O que a Fase 44 veio consertar, e que fica como esta quando alguem leu a vez: o
        # primeiro lance do livro nao entra na partida, e os seguintes caem com ele.
        self.assertFalse(ast.moves[0].is_valid)
        self.assertEqual([UNRECOGNIZED_MOVE] * 3, [code for code in codes(ast) if code == UNRECOGNIZED_MOVE])

    def test_moves_the_diagram_already_shows_played_do_not_turn_the_side(self):
        """O livro repete ali os lances que levaram ao diagrama: nenhum e legal para as pretas."""
        played = "4k3/8/8/8/3n4/8/3R4/4K3"

        ast = parse("12...Nd4 13.Rd3 *", fen=f"{played} w - - 0 1")

        self.assertIsNone(ast.start_fen)
        self.assertNotIn(DIAGRAM_SIDE_DEDUCED, codes(ast))

    def test_the_side_that_plays_more_of_the_book_wins(self):
        """A vez lida joga tres lances e a trocada so um: fica a lida.

        Com a pontuacao sozinha a trocada vencia (-70 contra -110): cada numero que nao bate
        custa pontos e a contagem para no primeiro lance ilegal, entao a que para mais cedo
        paga menos. Aqui as duas jogam o primeiro lance, e so a contagem separa as duas.
        """
        shared = "3rk3/8/4n3/8/8/8/3R4/4K3"

        ast = parse("11.Rd4 Nf4 12.Rxd8+ *", fen=f"{shared} w - - 0 1")

        # A vez continua sendo a lida; o numero do livro entra por conta propria (Fase 45).
        self.assertEqual(f"{shared} w - - 0 11", ast.start_fen)
        self.assertEqual([], codes(ast))

    def test_a_turn_that_is_not_a_playable_position_is_not_offered(self):
        """Torre branca dando xeque na coluna do rei preto: so com as pretas a posicao fecha."""
        check = "4k3/8/8/8/8/8/4R3/4K3"

        ast = parse("Kd8 Re8 *", fen=f"{check} b - - 0 1")

        self.assertIsNone(ast.start_fen)
        self.assertNotIn(DIAGRAM_SIDE_DEDUCED, codes(ast))


class ThroughThePipelineTests(unittest.TestCase):
    """O cabecalho do bloco e o parser ligados como o livro os liga (`ParsePipeline`)."""

    def analyse(self, record):
        text = (
            "{ PDF página 42 }\nTexto inventado da página.\n"
            + diagram_comment(record, problems=False)
            + "\n"
            + diagram_header_block(record)
            + f"\n\n{CONTINUES}\n"
        )
        analyses = ParsePipeline(ParseConfig.build(locale="en")).analyze_all(text)
        return next(analysis for analysis in analyses if "DiagramOCR" in analysis.segment.headers)

    def test_the_exported_fen_carries_the_deduced_side(self):
        analysis = self.analyse(GUESSED)

        self.assertEqual(f"{PLACEMENT} b - - 0 12", analysis.start_fen)
        self.assertEqual(f"{PLACEMENT} b - - 0 12", dict(analysis.ast.headers)["FEN"])
        self.assertEqual(4, analysis.move_count)
        self.assertEqual([DIAGRAM_SIDE_DEDUCED], codes(analysis.ast))

    def test_a_reviewed_block_keeps_the_side_the_person_decided(self):
        analysis = self.analyse(DECIDED)

        # A vez e a dela; o numero continua saindo do livro, porque a revisao decide a posicao
        # e nao o lance em que o livro esta (Fase 45).
        self.assertEqual(f"{PLACEMENT} b - - 0 12", analysis.start_fen)
        self.assertNotIn(DIAGRAM_SIDE_DEDUCED, codes(analysis.ast))


if __name__ == "__main__":
    unittest.main()
