"""Regras do parser tolerante vistas de fora: texto entra, lances e alertas saem.

Cada teste trava uma regra que `core/parser.py` documenta -- citacao de outra
linha, lance que a frase so cita, pontuacao do livro entre lances, numeracao que
nao bate com a posicao, prova da notacao do idioma, ancora de variante, cascata
de erro e desempate pela continuacao -- sempre pela interface publica do modulo:
`TolerantParser.parse` e a arvore/alertas que ela devolve.

A lista nasceu da medicao de mutantes da R-704b: as mutacoes que a suite nao
matava apontavam exatamente estas regras.
"""

from __future__ import annotations

import unittest

import _isolation  # noqa: F401
import chess

from pgn_live_editor.core.issues import (
    AMBIGUOUS_MOVE,
    AUTO_CORRECTED,
    CITATION_COLLECTED,
    CITED_MOVE,
    DIAGRAM_SIDE_DEDUCED,
    GAME_RESUMED,
    MOVE_NUMBER_MISMATCH,
    ORPHAN_VARIATION,
    PROSE_WITHOUT_MOVES,
    REPLACED_LOST_MOVE,
    UNBALANCED_PAREN,
    UNRECOGNIZED_MOVE,
)
from pgn_live_editor.core.normalizer import LiveTextNormalizer
from pgn_live_editor.core.parser import MoveNode, TolerantParser, Variation
from pgn_live_editor.core.tokenizer import PGNTokenizer, Token

# Final de torre: `Rc7` e legal como torre (c1-c7) **e** como rei (d6-c7), que e
# o que a leitura `R` -> Rei do portugues disputa.
ROOK_ENDGAME_FEN = "k7/8/3K4/8/8/8/8/2R5 w - - 0 1"
# Bispo preto em g4: `BxN` so existe se o cavalo for para f3.
BISHOP_ON_G4_FEN = "r2qkbnr/pppppppp/8/8/6b1/8/PPPPPPPP/RNBQKBNR w KQkq - 0 3"


def parse(text: str, locale: str = "en", start_fen: str = chess.STARTING_FEN):
    normalized = LiveTextNormalizer(locale=locale).normalize_with_mapping(text)
    return TolerantParser(locale=locale).parse(PGNTokenizer().tokenize(normalized), start_fen=start_fen)


def sans(moves) -> list[str]:
    return [move.display_san for move in moves]


def codes(ast, code: str) -> list:
    return [issue for issue in ast.issues if issue.code == code]


def comments_after(ast) -> list[list[str]]:
    return [move.comments_after for move in ast.moves]


class MoveNodePositionTests(unittest.TestCase):
    """A posicao de antes do lance: dela saem o tabuleiro do painel e o FEN do PGN."""

    @staticmethod
    def node(san: str = "e4", number: str | None = None) -> MoveNode:
        san_token = Token(type="SAN_MOVE", value=san, start_index=3, end_index=3 + len(san))
        number_token = Token(type="MOVE_NUMBER", value=number, start_index=0, end_index=2) if number else None
        return MoveNode(san=san_token, number=number_token)

    def test_a_node_without_a_remembered_position_has_no_parent(self):
        # Nada guardado: o painel precisa de `None`, nao de uma excecao nem de um
        # tabuleiro inventado.
        node = self.node()

        self.assertIsNone(node.parent_fen)
        self.assertIsNone(node.parent_board())
        self.assertIsNone(node.parent_move_identity())

    def test_a_fen_given_to_the_node_is_the_position_before_the_move(self):
        # Quem recebe a posicao pronta (linha colada, linha do motor) escreve o
        # FEN; o tabuleiro e a identidade do lance tem de sair dele.
        fen = "r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R b kq - 3 24"
        node = self.node("Nf6")

        node.parent_fen = fen

        self.assertEqual(fen, node.parent_fen)
        self.assertEqual(fen, node.parent_board().fen())
        # Lance 24 com as pretas na vez: e o que o FEN diz.
        self.assertEqual((24, True), node.parent_move_identity())

    def test_the_node_prints_the_printed_number_with_the_move(self):
        self.assertEqual("1. e4", repr(self.node("e4", "1.")))
        self.assertEqual("e5", repr(self.node("e5")))


class VariationShapeTests(unittest.TestCase):
    def test_the_variation_lists_its_own_moves(self):
        # `variation.moves` e o que a arvore de lances e o sumario percorrem.
        ast = parse("1. e4 e5 2. Nf3 (2. Bc4 Bc5) Nc6")

        (variation,) = ast.moves[1].variations

        self.assertEqual(["Bc4", "Bc5"], sans(variation.moves))


class CitationBoundaryTests(unittest.TestCase):
    """Numero de lance que anda para tras abre citacao; ela termina onde a partida volta."""

    def test_the_same_numbered_half_move_twice_opens_a_citation(self):
        # O livro repete `3.` para comentar o proprio lance: o trecho repetido e
        # citacao, nao continuacao -- senao `Bc4` seria jogado depois de `Bb5`.
        ast = parse("1. e4 e5 2. Nf3 Nc6 3. Bb5 Compare 3. Bc4 Bc5 here")

        self.assertEqual(["e4", "e5", "Nf3", "Nc6", "Bb5"], sans(ast.moves))
        self.assertEqual(["Compare 3. Bc4 Bc5 here"], ast.moves[4].comments_after)
        self.assertEqual(1, len(codes(ast, CITATION_COLLECTED)))

    def test_a_citation_right_after_a_numbered_move_is_recognized(self):
        # A citacao vem depois de `2. Nf3`, cujo numero esta impresso: e por ele
        # que o `1.` da citacao e reconhecido como passado.
        ast = parse("1. e4 e5 2. Nf3 compare 1. d4 d5 later 2... Nc6 3. Bb5")

        self.assertEqual(["e4", "e5", "Nf3", "Nc6", "Bb5"], sans(ast.moves))
        self.assertEqual(["compare 1. d4 d5 later"], ast.moves[2].comments_after)

    def test_the_game_resumes_at_a_black_move_number(self):
        # `3...` depois de `3. Bb5` e o proximo meio-lance: a citacao acaba ali.
        ast = parse("1. e4 e5 2. Nf3 Nc6 3. Bb5 as in 1. d4 d5 3... a6 4. Ba4")

        self.assertEqual(["e4", "e5", "Nf3", "Nc6", "Bb5", "a6", "Ba4"], sans(ast.moves))
        self.assertEqual(["as in 1. d4 d5"], ast.moves[4].comments_after)

    def test_a_number_without_a_move_after_it_does_not_end_the_citation(self):
        # So o numero nao prova que a partida voltou: sem lance legal depois
        # dele, o trecho inteiro continua sendo comentario.
        ast = parse("1. e4 e5 2. Nf3 Nc6 3. Bb5 as in 1. d4 d5 3...")

        self.assertEqual(["e4", "e5", "Nf3", "Nc6", "Bb5"], sans(ast.moves))
        self.assertEqual(["as in 1. d4 d5 3..."], ast.moves[4].comments_after)

    def test_braces_inside_the_citation_become_text(self):
        # Chaves dentro do comentario o quebrariam; o conteudo nao pode ganhar
        # parenteses de enfeite tampouco.
        ast = parse("1. e4 e5 2. Nf3 Nc6 cf 1. d4 {good} d5")

        self.assertEqual(["cf 1. d4 good d5"], ast.moves[3].comments_after)


class CitedMoveTests(unittest.TestCase):
    """ "amenaza T1T", "with the idea of N-B6": lance que a frase cita, nao joga."""

    def test_a_move_right_after_the_citation_word_stays_in_the_prose(self):
        # A palavra de citacao e o primeiro token do texto: o lance depois dela
        # continua sendo parte da frase.
        ast = parse("amenaza Nf3 in that line", "es")

        self.assertEqual([], sans(ast.moves))
        self.assertEqual(1, len(codes(ast, CITED_MOVE)))

    def test_the_citation_word_is_looked_for_behind_the_connector(self):
        # "with the idea of Nf3": entre a palavra e o lance cabe uma preposicao,
        # com ou sem palavra nenhuma antes dela.
        for text in ("with the idea of Nf3 in that line", "idea of Nf3 in that line"):
            with self.subTest(text=text):
                ast = parse(text)

                self.assertEqual([], sans(ast.moves))
                self.assertEqual(1, len(codes(ast, CITED_MOVE)))

    def test_a_connector_alone_before_the_move_is_not_a_citation(self):
        # "of" sem palavra de citacao atras dele nao cita nada: `Nf3` e lance.
        ast = parse("of Nf3 there")

        self.assertEqual(["Nf3"], sans(ast.moves))
        self.assertEqual([], codes(ast, CITED_MOVE))

    def test_the_citation_word_is_looked_for_before_the_move_only(self):
        # A palavra esta no fim do texto, depois do lance: o lance foi jogado.
        ast = parse("Nf3 wins material with the idea")

        self.assertEqual(["Nf3"], sans(ast.moves))
        self.assertEqual([], codes(ast, CITED_MOVE))


class BookPunctuationTests(unittest.TestCase):
    """`,` e `;` entre lances sao pontuacao do livro, nao comentario (estilo espanhol)."""

    def test_a_comma_between_two_moves_disappears(self):
        ast = parse("e4, e5 2. Nf3")

        self.assertEqual(["e4", "e5", "Nf3"], sans(ast.moves))
        self.assertEqual([[], [], []], comments_after(ast))

    def test_a_comma_that_closes_a_move_before_prose_disappears(self):
        ast = parse("1. e4 e5 2. Nf3 Nc6, winning a piece")

        self.assertEqual(["winning a piece"], ast.moves[3].comments_after)

    def test_a_comma_before_any_move_is_prose(self):
        # Sem lance antes dela a virgula nao separa nada: e texto do livro.
        ast = parse(", 1. e4 e5")

        self.assertEqual([","], ast.moves[0].comments_before)


class MoveNumberMismatchTests(unittest.TestCase):
    """O numero impresso contra a vez de jogar: o unico sinal de um lance que sumiu."""

    def test_a_missing_white_move_is_reported_with_the_move_that_fits(self):
        # O livro pula `2. exd5` (a palavra morreu no OCR) e imprime `2...`.
        # So exd5 torna legal a continuacao impressa, entao ele vai no alerta.
        ast = parse("1. e4 d5 2... Qxd5 3. Nc3 Qa5")

        (issue,) = codes(ast, MOVE_NUMBER_MISMATCH)
        self.assertEqual("warning", issue.severity)
        self.assertEqual(["exd5"], [candidate.san for candidate in issue.candidates])
        self.assertIn("exd5", issue.message)
        self.assertEqual("exd5 2...", issue.candidates[0].replacement)

    def test_the_desync_is_warned_about_once(self):
        # `2...` e `3.` erram os dois; o segundo herda o problema do primeiro e
        # nao merece alerta proprio.
        ast = parse("1. e4 e5 2... Nc6 3. Bb5")

        self.assertEqual(1, len(codes(ast, MOVE_NUMBER_MISMATCH)))

    def test_a_number_that_matches_the_position_is_not_warned_about(self):
        ast = parse("1. e4 e5 2. Nf3 Nc6 3. Bb5 a6")

        self.assertEqual([], codes(ast, MOVE_NUMBER_MISMATCH))


class ReplacedLostMoveTests(unittest.TestCase):
    """Depois de um lance ilegivel o tabuleiro fica atras do texto, e isso tem de ser dito."""

    def test_the_move_that_takes_the_lost_move_s_place_is_reported(self):
        # `Zz9` nao foi lido, entao o tabuleiro ficou um meio-lance atras do
        # livro: o `d5` impresso para as pretas e legal para as brancas (d4-d5)
        # e era jogado no lugar do lance perdido sem alerta nenhum.
        text = "1. d4 Nf6 2. Zz9 d5"
        ast = parse(text)

        (swapped,) = codes(ast, REPLACED_LOST_MOVE)
        self.assertEqual("warning", swapped.severity)
        self.assertEqual("d5", text[swapped.raw_start : swapped.raw_end])
        self.assertIn("d5", swapped.message)
        self.assertTrue(swapped.is_cascade)
        self.assertEqual(["d4", "Nf6", "Zz9", "d5"], sans(ast.moves))

    def test_only_the_first_move_after_the_lost_one_is_reported(self):
        # O tabuleiro volta a andar com o texto depois de um lance aceito: os
        # seguintes herdam o problema e nao merecem alerta proprio.
        ast = parse("1. d4 Nf6 2. Zz9 d5 Ne4 3. f3")

        self.assertEqual(1, len(codes(ast, REPLACED_LOST_MOVE)))

    def test_a_move_read_in_its_own_turn_is_not_reported(self):
        ast = parse("1. d4 Nf6 2. c4 e6 3. Nf3")

        self.assertEqual([], codes(ast, REPLACED_LOST_MOVE))

    def test_a_variation_gives_the_line_back_in_turn_so_nothing_is_reported(self):
        # A variante parte de uma posicao conhecida e o `)` devolve o tabuleiro
        # da linha de fora: o lance de dentro dela nao esta no lugar de ninguem.
        ast = parse("1. e4 e5 2. Nf3 (2. Zz9 Bc5) Nc6")

        self.assertEqual([], codes(ast, REPLACED_LOST_MOVE))


class NotationProofTests(unittest.TestCase):
    """Sem prova de que o livro esta noutra notacao, `Rc7` continua sendo a torre."""

    def test_a_candidate_in_the_middle_of_prose_proves_nothing(self):
        # `Cf3` cercado de palavras e prosa, nao notacao: ele nao autoriza
        # reler `Rc7` como lance de rei.
        ast = parse("o lance Cf3 parece forte 1. Rc7", "pt", ROOK_ENDGAME_FEN)

        self.assertEqual(["Rc7"], sans(ast.moves))
        self.assertEqual(1.0, ast.moves[0].confidence)
        self.assertEqual([], ast.issues)

    def test_a_two_letter_candidate_proves_nothing(self):
        # `D4` tem letra de peca do portugues, mas e curto demais para ser lance
        # (nao tem casa): continua sendo so um token sem leitura.
        ast = parse("1. Rc7 D4", "pt", ROOK_ENDGAME_FEN)

        self.assertEqual("Rc7", ast.moves[0].display_san)
        self.assertEqual(1.0, ast.moves[0].confidence)
        self.assertIsNone(ast.moves[0].corrected_san)
        self.assertEqual(1, len(codes(ast, UNRECOGNIZED_MOVE)))

    def test_a_portuguese_move_in_notation_context_does_prove_it(self):
        # O contraste: `Cf3` entre notacao prova o idioma e vira `Nf3`.
        ast = parse("1. Cf3", "pt")

        self.assertEqual(["Nf3"], sans(ast.moves))
        self.assertEqual(1, len(codes(ast, AUTO_CORRECTED)))


class ProseWithoutMovesTests(unittest.TestCase):
    def test_a_lone_move_number_is_not_prose(self):
        # Nada a exportar, mas tambem nada de prosa perdida: sem texto, sem aviso.
        ast = parse("1.")

        self.assertEqual([], sans(ast.moves))
        self.assertEqual([], codes(ast, PROSE_WITHOUT_MOVES))

    def test_prose_alone_is_reported(self):
        ast = parse("a long remark about the position")

        self.assertEqual(1, len(codes(ast, PROSE_WITHOUT_MOVES)))


class CascadeFlagTests(unittest.TestCase):
    """`is_cascade` separa o erro de verdade dos que vieram atras dele."""

    def test_a_variation_starts_from_a_known_position_so_its_error_is_its_own(self):
        # A variante parte da posicao da ancora, nao do estrago da linha de
        # fora: o erro de dentro dela nao e cascata.
        ast = parse("1. e4 e5 2. Xq9 (2. Zz8) 3. d4")

        (inside,) = [issue for issue in ast.issues if issue.raw_text == "Zz8"]
        self.assertEqual("error", inside.severity)
        self.assertFalse(inside.is_cascade)

    def test_closing_a_variation_gives_the_main_line_back_in_order(self):
        # O lance ruim morreu dentro da variante; o erro seguinte da linha
        # principal nao e cascata dele.
        ast = parse("1. e4 e5 2. Nf3 (2. Zz9) Xq8")

        (outside,) = [issue for issue in ast.issues if issue.raw_text == "Xq8"]
        self.assertEqual("error", outside.severity)
        self.assertFalse(outside.is_cascade)


class VariationAnchorTests(unittest.TestCase):
    """De onde a variante parte: o numero e os lances da previa decidem."""

    def test_an_ignored_opening_excuses_one_closing_only(self):
        # O `(` antes do primeiro lance ja foi avisado, e o `)` dele nao e avisado de novo;
        # o segundo `)` sobra de verdade.
        for text, unbalanced in (("(1. e4 e5) 2. Nf3", 0), ("(1. e4 e5) 2. Nf3) Nc6", 1)):
            with self.subTest(text=text):
                ast = parse(text)

                self.assertEqual(1, len(codes(ast, ORPHAN_VARIATION)))
                self.assertEqual(unbalanced, len(codes(ast, UNBALANCED_PAREN)))

    def test_a_variation_that_restarts_the_number_hangs_on_the_move_before(self):
        # `(2. Bc4 ...)` e alternativa a `2. Nf3`: ela parte da posicao depois
        # de `1... e5`, e e nesse lance que fica pendurada.
        ast = parse("1. e4 e5 2. Nf3 (2. Bc4 Bc5) Nc6")

        self.assertEqual([0, 1, 0, 0], [len(move.variations) for move in ast.moves])
        (variation,) = ast.moves[1].variations
        self.assertTrue(variation.anchor_after)
        self.assertEqual(["Bc4", "Bc5"], sans(variation))

    def test_a_variation_that_continues_the_line_hangs_on_the_last_move(self):
        # `(2... Nc6 ...)` continua depois de `2. Nf3`: a ancora e o proprio
        # ultimo lance, e nada e transferido para dentro dela.
        ast = parse("1. e4 e5 2. Nf3 (2... Nc6 3. Bb5) Nf6")

        (variation,) = ast.moves[2].variations
        self.assertTrue(variation.anchor_after)
        self.assertEqual(["Nc6", "Bb5"], sans(variation))

    def test_a_variation_without_number_or_move_in_the_preview_follows_the_last_move(self):
        # Previa so com lance nulo: nada pontua, e a variante segue de onde a
        # linha estava -- depois de `2. Nf3`, nao antes dele.
        after_nf3 = chess.Board()
        for san in ("e4", "e5", "Nf3"):
            after_nf3.push_san(san)
        ast = parse("1. e4 e5 2. Nf3 (--) Nc6")

        (variation,) = ast.moves[2].variations
        self.assertTrue(variation.anchor_after)
        self.assertEqual(after_nf3.fen(), variation[0].parent_fen)

    def test_a_variation_after_a_null_move_starts_from_the_position_after_it(self):
        # O lance nulo so passa a vez: `2. Nf3` da variante e legal depois dele,
        # e nao pode virar erro.
        ast = parse("1. e4 -- 2. d4 (2. Nf3) Nc6")

        (variation,) = ast.moves[1].variations
        self.assertEqual(["Nf3"], sans(variation))
        self.assertEqual([], ast.issues)

    def test_prose_after_the_last_move_opens_the_variation_it_belongs_to(self):
        # `{hmm}` esta depois de `2. Nf3` mas comenta a alternativa que vem
        # dentro dos parenteses: ela entra na variante (a previa dela abre com
        # lance, nao com anotacao propria). O segundo caso e o mesmo com a
        # alternativa escrita em portugues, onde ela e candidato, nao SAN.
        cases = {
            "1. e4 e5 2. Nf3 {hmm} (2. Bc4 {sharp} Bc5) Nc6": "en",
            "1. e4 e5 2. Nf3 {hmm} (Cc3) Nc6": "pt",
        }
        for text, locale in cases.items():
            with self.subTest(text=text):
                ast = parse(text, locale)

                (variation,) = ast.moves[1].variations
                self.assertEqual(["hmm"], variation[0].comments_before)
                self.assertEqual([], ast.moves[2].comments_after)

    def test_unreadable_tokens_at_the_head_of_the_variation_do_not_blind_the_preview(self):
        # O OCR estragou os primeiros tokens da variante. Eles nao dizem nada
        # sobre de onde ela parte -- quem diz sao os lances legiveis depois
        # deles, e a previa tem de alcanca-los.
        for head in ("Zz8", "Zz1 Zz2 Zz3 Zz4 Zz5 Zz6 Zz7"):
            with self.subTest(head=head):
                ast = parse(f"1. e4 e5 2. Nf3 ({head} Bc4 Bc5) Nc6")

                (variation,) = ast.moves[1].variations
                self.assertEqual(["Bc4", "Bc5"], sans(variation)[-2:])
                self.assertTrue(all(move.is_valid for move in variation[-2:]))

    def test_the_preview_looks_past_the_prose_that_opens_the_variation(self):
        # A variante abre com uma frase inteira e so depois vem a alternativa:
        # a previa tem de alcancar `Bc4`, senao a variante e ancorada depois de
        # `2. Nf3` e os dois lances dela viram erro.
        ast = parse("1. e4 e5 2. Nf3 (one two three four five six seven eight nine Bc4 Bc5) Nc6")

        (variation,) = ast.moves[1].variations
        self.assertEqual(["Bc4", "Bc5"], sans(variation))
        self.assertEqual([], ast.issues)


class ContinuationTieTests(unittest.TestCase):
    """Leituras igualmente provaveis: so a continuacao desempata, e so se for unica."""

    def test_the_only_reading_that_keeps_the_next_move_legal_wins(self):
        # `N-B3` e c3 ou f3; `BxN` (bispo de g4) so existe com o cavalo em f3.
        ast = parse("3. N-B3 BxN", "en", BISHOP_ON_G4_FEN)

        self.assertEqual(["Nf3", "Bxf3"], sans(ast.moves))
        (best, *_) = ast.moves[0].candidates
        self.assertEqual("Nf3", best.san)
        self.assertIn("continuação", best.source)
        self.assertIn("1 lance(s)", best.rationale)
        # A leitura perdedora continua na lista: e dela que sai o "Aceitar" do painel.
        self.assertEqual(["Nf3", "Nc3"], [candidate.san for candidate in ast.moves[0].candidates])
        (first, *_) = codes(ast, AUTO_CORRECTED)
        self.assertEqual("N-B3", first.raw_text)
        # So o aviso da propria leitura: ela saiu do lance seguinte (Fase 99).
        self.assertEqual([(AUTO_CORRECTED, "N-B3")], [(i.code, i.raw_text) for i in ast.issues if i.severity != "info"])

    def test_two_readings_at_the_confidence_floor_still_dispute_the_tie(self):
        # `N-KBS` e fileira ilegivel: `N-KB5` e `N-KB3` sao as duas leituras, e
        # valem o piso de confianca. Mesmo no piso elas disputam -- `PxN` so
        # existe com o cavalo em f5.
        knight_on_d4 = "6k1/8/6p1/8/3N4/8/8/4K3 w - - 0 30"
        ast = parse("30. N-KBS PxN", "en", knight_on_d4)

        self.assertEqual(["Nf5", "gxf5"], sans(ast.moves))
        self.assertIn("continuação", ast.moves[0].candidates[0].source)
        # So o aviso da propria leitura: ela saiu do lance seguinte (Fase 99).
        self.assertEqual(
            [(AUTO_CORRECTED, "N-KBS")], [(i.code, i.raw_text) for i in ast.issues if i.severity != "info"]
        )

    def test_a_continuation_that_fits_both_readings_does_not_decide(self):
        # `P-Q3` e legal com o cavalo em c3 e em f3: a duvida continua, e o
        # lance fica pendente de revisao em vez de virar correcao.
        ast = parse("1 P-K4 P-K4 2 N-B3 P-Q3", "en")

        (issue,) = codes(ast, AMBIGUOUS_MOVE)
        self.assertEqual({"Nf3", "Nc3"}, {candidate.san for candidate in issue.candidates})
        self.assertTrue(ast.moves[2].needs_review)
        self.assertTrue(ast.moves[2].is_valid)
        self.assertEqual([], [i for i in ast.issues if i.severity == "error"])

    def test_a_reading_by_resemblance_is_offered_not_played(self):
        # `Qxd5` sem dama que possa tomar: o lance legal mais parecido (`exd5`) nao e o que
        # o livro imprimiu. Ele fica como hipotese do erro, a um "Aceitar", e nao entra na
        # partida (Fase 69): quando o lance impresso nao joga, o errado e o tabuleiro.
        ast = parse("1. e4 d5 Qxd5")

        self.assertFalse(ast.moves[2].is_valid)
        self.assertEqual("exd5", ast.moves[2].candidates[0].san)
        (issue,) = codes(ast, UNRECOGNIZED_MOVE)
        self.assertIn("exd5", issue.message)
        self.assertEqual([], codes(ast, AMBIGUOUS_MOVE))


class ContinuationLookaheadTests(unittest.TestCase):
    """O desempate olha os lances seguintes da mesma linha -- e so eles."""

    def test_the_punctuation_between_moves_does_not_hide_the_next_move(self):
        # `8. AxC, ganando` e estilo de livro espanhol: a virgula entre lances
        # nao interrompe a prova da continuacao.
        ast = parse("3. N-B3, BxN", "en", BISHOP_ON_G4_FEN)

        self.assertEqual(["Nf3", "Bxf3"], sans(ast.moves))
        self.assertIn("continuação", ast.moves[0].candidates[0].source)

    def test_prose_between_the_moves_ends_the_lookahead(self):
        # Entre o lance duvidoso e o seguinte entrou uma frase: o que vem depois
        # dela nao e mais a continuacao imediata, e nao decide a leitura.
        ast = parse("3. N-B3 see 4. BxN", "en", BISHOP_ON_G4_FEN)

        (issue,) = codes(ast, AMBIGUOUS_MOVE)
        self.assertEqual({"Nf3", "Nc3"}, {candidate.san for candidate in issue.candidates})
        self.assertTrue(ast.moves[0].needs_review)

    def test_a_variation_between_the_moves_is_skipped_by_the_lookahead(self):
        # A variante entre o lance duvidoso e `BxN` nao faz parte desta linha:
        # a prova da continuacao passa por cima dela.
        ast = parse("3. N-B3 (3... Bxf3) BxN", "en", BISHOP_ON_G4_FEN)

        self.assertEqual(["Nf3", "Bxf3"], sans(ast.moves))
        self.assertIn("continuação", ast.moves[0].candidates[0].source)
        # So o aviso da propria leitura: ela saiu do lance seguinte (Fase 99).
        self.assertEqual([(AUTO_CORRECTED, "N-B3")], [(i.code, i.raw_text) for i in ast.issues if i.severity != "info"])

    def test_a_reading_that_only_the_third_move_would_decide_stays_in_doubt(self):
        # `BxN` so vem no terceiro lance seguinte. A prova olha dois: o lance
        # fica em revisao, que e o que a SPEC manda -- duvidar em vez de
        # adivinhar.
        ast = parse("3. N-B3 P-K3 4. P-Q4 BxN", "en", BISHOP_ON_G4_FEN)

        (issue,) = codes(ast, AMBIGUOUS_MOVE)
        self.assertEqual("N-B3", issue.raw_text)
        self.assertTrue(ast.moves[0].needs_review)

    def test_a_move_shaped_word_outside_notation_is_prose_and_does_not_decide(self):
        # `BxN` esta entre um NAG e prosa: fora de contexto de notacao ele e
        # frase, e frase nao desempata leitura nenhuma.
        ast = parse("3. N-B3 !? BxN here", "en", BISHOP_ON_G4_FEN)

        self.assertEqual(["Nf3"], sans(ast.moves))
        self.assertEqual(["BxN here"], ast.moves[0].comments_after)
        self.assertEqual(1, len(codes(ast, AMBIGUOUS_MOVE)))


class ReprintBoundaryTests(unittest.TestCase):
    """Retomada e so a linha repetida lance a lance; o resto e citacao (`_reprint_end`)."""

    LINE = "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 "

    def test_the_line_reprinted_move_by_move_is_the_game_resuming(self):
        ast = parse(self.LINE + "After 2. Nf3 Nc6 3. Bb5 a6 4. Ba4")

        self.assertIn(GAME_RESUMED, [issue.code for issue in ast.issues])
        self.assertNotIn(CITATION_COLLECTED, [issue.code for issue in ast.issues])

    def test_prose_between_the_reprinted_moves_makes_it_a_citation(self):
        ast = parse(self.LINE + "After 2. Nf3 or Nc6 3. Bb5 a6 4. Ba4")

        self.assertIn(CITATION_COLLECTED, [issue.code for issue in ast.issues])
        self.assertNotIn(GAME_RESUMED, [issue.code for issue in ast.issues])

    def test_a_refused_move_of_the_line_matches_no_reprinted_token(self):
        # `Ke3` e `d4` foram recusados: nao ha lance jogado que o trecho possa repetir.
        ast = parse("1. e4 e5 2. Nf3 Ke3 3. d4 After 2. Nf3 d6 3. d4 d5")

        self.assertIn(CITATION_COLLECTED, [issue.code for issue in ast.issues])
        self.assertNotIn(GAME_RESUMED, [issue.code for issue in ast.issues])


class VariationAndNumberTests(unittest.TestCase):
    def test_a_variation_starts_anchored_before_its_owner_and_without_a_span(self):
        variation = Variation()

        self.assertEqual((False, (0, 0), []), (variation.anchor_after, variation.span, variation.moves))

    def test_a_printed_number_is_worth_from_plus_30_to_minus_70(self):
        parser = TolerantParser()
        score = {
            text: parser._number_score(Token("MOVE_NUMBER", text, 0, len(text)), 12, False)
            for text in ("12.", "12...", "13.", "40.")
        }

        self.assertEqual({"12.": 30, "12...": -50, "13.": -55, "40.": -70}, score)


class StartSideTests(unittest.TestCase):
    def parse_guessed(self, text: str):
        tokens = PGNTokenizer().tokenize(text)
        return TolerantParser(locale="en").parse(
            tokens, start_fen="4k3/8/4n3/8/8/8/3R4/4K3 w - - 0 1", start_side_guessed=True, start_fen_from_diagram=True
        )

    def test_a_single_move_of_the_other_side_turns_a_guessed_start(self):
        ast = self.parse_guessed("Nd4 *")

        self.assertIn(DIAGRAM_SIDE_DEDUCED, [issue.code for issue in ast.issues])
        self.assertEqual(["Nd4"], sans(ast.moves))

    def test_the_moves_the_position_plays_decide_even_against_the_printed_number(self):
        # `12.` e numero de brancas e `Nd4` so as pretas jogam: a pontuacao fica negativa,
        # e quem decide a vez e o lance que joga.
        ast = self.parse_guessed("12. Nd4 *")

        self.assertIn(DIAGRAM_SIDE_DEDUCED, [issue.code for issue in ast.issues])
        self.assertEqual(["Nd4"], sans(ast.moves))


if __name__ == "__main__":
    unittest.main()
