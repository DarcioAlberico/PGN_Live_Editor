"""Regras do resolvedor de candidatos: token -> hipoteses legais, com preco.

`CandidateResolver.resolve` e o que separa "lance recuperado" de "lance perdido
em silencio". Cada hipotese que ele devolve carrega tres coisas que o painel
mostra ao usuario: a confianca, a fonte e a explicacao. Os testes que ja
existiam olham sobretudo o SAN; aqui ficam fixadas as regras que decidem
**quanto** vale cada leitura e **por que caminho** ela foi obtida, porque e isso
que o usuario usa para aceitar ou recusar:

- a leitura exata vale 1.0, e so cede para 0.80 quando o documento **provou**
  estar noutra notacao (sem a prova, `Rc7` continua sendo a torre);
- as etapas sao cumulativas e a confianca e o produto dos fatores: anotacao,
  novidade (0.98), sufixo (0.97), OCR de prefixo (0.92), substituicao livre
  (0.88), caixa (0.96) e idioma (0.95);
- `Nf3N` e novidade teorica, `e8=N` e promocao: o `N` final nao significa a
  mesma coisa nos dois;
- o palpite por distancia (Levenshtein) e o ultimo recurso, vale menos, e
  quando empata o painel nomeia os empates;
- posicao sem lance legal nao gera candidato nenhum, nem quebra.
"""

from __future__ import annotations

import unittest

import _isolation  # noqa: F401
import chess

from pgn_live_editor.core.candidates import CandidateResolver
from pgn_live_editor.core.issues import Candidate
from pgn_live_editor.core.substitutions import SCOPE_FREE, SCOPE_PREFIX, Dictionary, Substitution

#: Torre branca em c1 (logo `Rc7` e um lance de torre legal) e rei preto longe.
ROOK_ON_C1 = "4k3/8/8/8/8/8/8/2R1K3 w - - 0 1"
#: Torre branca em a1: muitos lances `Ra*` a mesma distancia de um token errado.
ROOK_ON_A1 = "4k3/8/8/8/8/8/8/R3K3 w - - 0 1"
#: Peao branco em e7 pronto para promover em e8.
PAWN_ON_E7 = "k7/4P3/8/8/8/8/8/4K3 w - - 0 1"
#: Mate: o preto nao tem lance nenhum.
BLACK_IS_MATED = "7k/5Q2/6K1/8/8/8/8/8 b - - 0 1"


def resolve(
    token: str,
    fen: str = chess.STARTING_FEN,
    *,
    locale: str = "pt",
    moves: tuple[str, ...] = (),
    dictionary=None,
    confirmed: bool = False,
) -> list[Candidate]:
    board = chess.Board(fen)
    for san in moves:
        board.push_san(san)
    resolver = CandidateResolver(locale=locale, dictionary=dictionary)
    if confirmed:
        resolver.set_notation_confirmed(True)
    return resolver.resolve(token, board)


def only(candidates: list[Candidate]) -> Candidate:
    assert len(candidates) == 1, [f"{c.san} {c.confidence} {c.source}" for c in candidates]
    return candidates[0]


class ExactReadingTests(unittest.TestCase):
    """`R` e Rei em portugues e Torre em ingles: o desempate e a legalidade, nao a letra."""

    def test_without_proof_the_english_reading_of_R_keeps_full_confidence(self):
        # PGN ingles importado num programa em portugues: `Rc7` e a torre, vale 1.0.
        candidate = only(resolve("Rc7", ROOK_ON_C1))

        self.assertEqual("Rc7", candidate.san)
        self.assertEqual(1.0, candidate.confidence)
        self.assertEqual("exato", candidate.source)
        self.assertEqual("lance legal", candidate.rationale)

    def test_once_the_document_proved_its_notation_the_collision_costs_confidence(self):
        # So depois da prova (um `Cf3` legal, p.ex.) a leitura inglesa cede, e o
        # painel diz ao usuario de onde vem a duvida.
        candidate = only(resolve("Rc7", ROOK_ON_C1, confirmed=True))

        self.assertEqual("Rc7", candidate.san)
        self.assertAlmostEqual(0.80, candidate.confidence, places=6)
        self.assertEqual("leitura inglesa de 'Rc7'; o documento usa notação pt", candidate.rationale)


class NoveltyMarkTests(unittest.TestCase):
    """`N` no fim e novidade teorica -- e nao a peca da promocao."""

    def test_a_novelty_mark_is_dropped_and_costs_0_02(self):
        candidate = only(resolve("Nf3N"))

        self.assertEqual("Nf3", candidate.san)
        self.assertAlmostEqual(0.98, candidate.confidence, places=6)
        self.assertEqual("novidade", candidate.source)
        self.assertEqual("marca de novidade: Nf3N -> Nf3", candidate.rationale)

    def test_a_pawn_move_with_a_novelty_mark_is_read_the_same_way(self):
        candidate = only(resolve("e4N"))

        self.assertEqual("e4", candidate.san)
        self.assertAlmostEqual(0.98, candidate.confidence, places=6)
        self.assertEqual("marca de novidade: e4N -> e4", candidate.rationale)

    def test_a_promotion_to_knight_is_not_a_novelty_mark(self):
        # `e8=N` tem que continuar sendo promocao em cavalo, lida como esta.
        candidate = only(resolve("e8=N", PAWN_ON_E7))

        self.assertEqual("e8=N", candidate.san)
        self.assertEqual(1.0, candidate.confidence)
        self.assertEqual("exato", candidate.source)

    def test_a_doubled_digit_is_not_a_novelty_mark(self):
        # `e44` nao e `e4` + marca: sobra o palpite por distancia, que vale muito
        # menos e vai para revisao.
        candidate = only(resolve("e44"))

        self.assertEqual("e4", candidate.san)
        self.assertEqual("levenshtein", candidate.source)
        self.assertAlmostEqual(0.70, candidate.confidence, places=6)
        self.assertEqual("lance legal mais próximo (1 caractere(s) de diferenca)", candidate.rationale)


class StageChainTests(unittest.TestCase):
    """As etapas se acumulam, e a confianca e o produto dos fatores."""

    def test_a_lowercase_piece_letter_is_fixed_and_then_translated(self):
        # `cf3` passa por caixa (0.96) e idioma (0.95): 0.912, com a cadeia inteira
        # na explicacao.
        candidate = only(resolve("cf3"))

        self.assertEqual("Nf3", candidate.san)
        self.assertAlmostEqual(0.912, candidate.confidence, places=6)
        self.assertEqual("caixa+idioma", candidate.source)
        self.assertEqual(
            "letra de peça minuscula: cf3 -> Cf3; notação pt: Cf3 -> Nf3",
            candidate.rationale,
        )

    def test_three_stages_multiply_their_factors(self):
        # `Dh5chN` = novidade (0.98) + sufixo (0.97) + idioma (0.95) = 0.903.
        candidate = only(resolve("Dh5chN", moves=("e4", "e5")))

        self.assertEqual("Qh5", candidate.san)
        self.assertAlmostEqual(0.903, candidate.confidence, places=6)
        self.assertEqual("novidade+sufixo+idioma", candidate.source)

    def test_the_check_word_of_old_books_becomes_a_plus(self):
        # `c4ch`: quatro caracteres, o minimo para `ch` ser sufixo e nao o lance todo.
        candidate = only(resolve("c4ch", "8/8/8/3k4/8/8/2P5/4K3 w - - 0 1"))

        self.assertEqual("c4+", candidate.san)
        self.assertAlmostEqual(0.97, candidate.confidence, places=6)
        self.assertEqual("sufixo", candidate.source)
        self.assertEqual("c4ch -> c4+", candidate.rationale)

    def test_the_promotion_piece_also_comes_in_the_book_language(self):
        candidate = only(resolve("e8=D", PAWN_ON_E7))

        self.assertEqual("e8=Q+", candidate.san)
        self.assertAlmostEqual(0.95, candidate.confidence, places=6)
        self.assertEqual("idioma", candidate.source)
        self.assertEqual("notação pt: e8=D -> e8=Q", candidate.rationale)

    def test_the_promotion_piece_is_translated_without_the_equal_sign_too(self):
        """`e8D` -- a pagina impressa omite o `=`, e a traducao tem de ve-la assim.

        Era o buraco: com o `=` a peca era traduzida, sem ele o token inteiro
        ficava sem leitura. Sai com o `=`, que e a forma do padrao PGN.
        """
        candidate = only(resolve("e8D", PAWN_ON_E7))

        self.assertEqual("e8=Q+", candidate.san)
        self.assertAlmostEqual(0.95, candidate.confidence, places=6)
        self.assertEqual("idioma", candidate.source)
        self.assertEqual("notação pt: e8D -> e8=Q", candidate.rationale)

    def test_the_novelty_mark_of_a_piece_move_is_not_a_promoted_piece(self):
        """`Re8N` tem letra de peca na frente, e torre nao promove.

        A ancora do peao e o que separa as duas leituras da mesma letra colada:
        em `e8N` ela e a peca promovida, em `Re8N` e a marca de novidade. Sem
        ela, a traducao produziria `Re8=N` e o lance sairia da partida.
        """
        candidate = only(resolve("Re8N", "4r1k1/8/8/8/8/8/8/4R1K1 w - - 0 1"))

        self.assertEqual("Rxe8+", candidate.san)
        self.assertEqual("novidade", candidate.source)


class DictionaryTests(unittest.TestCase):
    """O que o usuario ensinou vale mais que qualquer palpite do programa."""

    def test_the_old_token_map_format_is_still_accepted(self):
        candidate = only(resolve("Tg5", "4k3/8/8/8/8/8/8/2B1K3 w - - 0 1", dictionary={"Tg5": "Bg5"}))

        self.assertEqual("Bg5", candidate.san)
        self.assertAlmostEqual(0.99, candidate.confidence, places=6)
        self.assertEqual("dicionário", candidate.source)
        self.assertEqual("Tg5 -> Bg5 (dicionário)", candidate.rationale)

    def test_a_free_scope_entry_is_applied_anywhere_in_the_token(self):
        # Escopo livre: o `ll` do OCR vira `1` no meio do token, e a hipotese vale
        # 0.88 -- o escopo que mais produz lance legal errado.
        dictionary = Dictionary([Substitution(pattern="ll", replacement="1", scope=SCOPE_FREE)])

        candidate = only(resolve("Rall", "r3k3/8/8/8/8/8/8/4K3 b - - 0 1", dictionary=dictionary))

        self.assertEqual("Ra1+", candidate.san)
        self.assertAlmostEqual(0.88, candidate.confidence, places=6)
        self.assertEqual("livre", candidate.source)
        self.assertEqual("substituição livre: Rall -> Ra1", candidate.rationale)

    def test_prefix_noise_of_the_ocr_is_repaired_at_0_92(self):
        # `lD` e o `D` que o OCR partiu em duas letras.
        candidate = only(resolve("lDh5", moves=("e4", "e5")))

        self.assertEqual("Qh5", candidate.san)
        self.assertAlmostEqual(0.92, candidate.confidence, places=6)
        self.assertEqual("ocr", candidate.source)
        self.assertEqual("ruido de OCR: lDh5 -> Qh5", candidate.rationale)

    def test_the_longest_prefix_wins_whatever_the_order_it_was_taught(self):
        # `ii` e `i` casam os dois com `iic4`; pelo mais curto sobraria `Nic4`, que nao e lance.
        dictionary = Dictionary(
            [
                Substitution(pattern="i", replacement="N", scope=SCOPE_PREFIX),
                Substitution(pattern="ii", replacement="B", scope=SCOPE_PREFIX),
            ]
        )

        candidate = only(resolve("iic4", moves=("e4", "e5"), dictionary=dictionary))

        self.assertEqual("Bc4", candidate.san)
        self.assertEqual("ruido de OCR: iic4 -> Bc4", candidate.rationale)

    def test_what_is_taught_during_the_work_counts_at_once(self):
        """As camadas do dicionario ficam guardadas entre um lance e outro; trocar uma tem de refaze-las."""
        board = chess.Board("4k3/8/8/8/8/8/8/2B1K3 w - - 0 1")
        resolver = CandidateResolver(locale="pt")
        self.assertNotIn("dicionário", [candidate.source for candidate in resolver.resolve("Tg5", board)])

        resolver.dictionary = Dictionary([Substitution(pattern="Tg5", replacement="Bg5")])

        self.assertEqual("dicionário", only(resolver.resolve("Tg5", board)).source)


class NearestMoveTests(unittest.TestCase):
    """O palpite por distancia e o ultimo recurso, e o painel ve os empates."""

    def test_a_tie_is_named_and_capped_at_two_names(self):
        # `Ra9` esta a um caractere de Ra2, Ra3, Ra4... O alerta nomeia dois
        # empates: a lista inteira nao ajudaria a decidir.
        candidate = only(resolve("Ra9", ROOK_ON_A1))

        self.assertEqual("Ra2", candidate.san)
        self.assertAlmostEqual(0.40, candidate.confidence, places=6)
        self.assertEqual("levenshtein", candidate.source)
        self.assertEqual(
            "lance legal mais próximo (1 caractere(s) de diferenca); empatado com Ra3, Ra4",
            candidate.rationale,
        )

    def test_the_evaluation_sign_does_not_count_as_a_difference(self):
        # `Cf3!` em notacao inglesa: o `!` e sinal de avaliacao, nao erro de leitura.
        # Medir a distancia com ele dentro afastaria o lance (`Cf3!?` sairia da
        # distancia maxima e o lance se perderia sem candidato nenhum).
        expected = "lance legal mais próximo (1 caractere(s) de diferenca); empatado com f3"
        for token in ("Cf3", "Cf3!", "Cf3!?"):
            with self.subTest(token=token):
                candidate = only(resolve(token, locale="en"))

                self.assertEqual("Nf3", candidate.san)
                self.assertAlmostEqual(0.40, candidate.confidence, places=6)
                self.assertEqual(expected, candidate.rationale)

    def test_a_position_without_a_legal_move_yields_nothing(self):
        self.assertEqual([], resolve("Cf3", BLACK_IS_MATED))
        self.assertEqual([], resolve("qualquer", BLACK_IS_MATED))


class DisambiguationTests(unittest.TestCase):
    """Duas pecas iguais chegam a casa: a sugestao vem com a coluna ou a fila que o SAN pede.

    A Fase 83 deixou anotado que, para `Rte1`, o programa sugeria `Re1` com as duas
    torres chegando a e1. Nao se reproduziu: a sugestao sai de `board.san`, que ja
    desambigua. Estes testes fixam isso, e a cravada, que nao conta como segunda peca.
    """

    def _sans(self, token: str, fen: str) -> list[str]:
        return [candidate.san for candidate in CandidateResolver(locale="en").resolve(token, chess.Board(fen))]

    def _legal_as_written(self, sans: list[str], fen: str) -> None:
        board = chess.Board(fen)
        self.assertTrue(sans)
        for san in sans:
            self.assertEqual(san, board.san(board.parse_san(san)))

    def test_two_rooks_reaching_e1(self):
        fen = "4k3/8/8/8/8/8/6K1/R6R w - - 0 1"
        sans = self._sans("Rte1+", fen)
        self._legal_as_written(sans, fen)
        self.assertNotIn("Re1+", sans)

    def test_the_book_printed_without_the_file(self):
        fen = "4k3/8/8/8/8/8/6K1/R6R w - - 0 1"
        sans = self._sans("Re1+", fen)
        self._legal_as_written(sans, fen)
        self.assertNotIn("Re1+", sans)

    def test_two_knights_reaching_d2(self):
        fen = "rnbqkbnr/pppppppp/8/8/8/5N2/PPP1PPPP/RNBQKB1R w KQkq - 0 1"
        self._legal_as_written(self._sans("Ntd2", fen), fen)

    def test_a_pinned_rook_does_not_count(self):
        fen = "4k3/8/8/4b3/8/2R5/8/K4R2 w - - 0 1"
        sans = self._sans("Rtc1", fen)
        self.assertEqual("Rc1", sans[0])
        self._legal_as_written(sans, fen)


if __name__ == "__main__":
    unittest.main()
