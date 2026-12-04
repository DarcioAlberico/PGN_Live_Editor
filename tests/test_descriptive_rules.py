"""Regras da notacao descritiva vistas pelo painel: token -> candidatos.

Os testes de descritiva que ja existiam passam pelo parser inteiro
(`test_descriptive_notation.py`, `test_descriptive_languages.py`) e so olham o
SAN escolhido. O painel de revisao mostra mais do que isso: **quantas** leituras
sobraram, **quanto** vale cada uma e **por que** -- e e por esses tres que o
usuario decide se aceita o lance. Aqui cada teste fixa uma dessas regras pela
porta publica do modulo, `descriptive_candidates(token, tabuleiro, idioma)`.

As regras cobertas, todas documentadas em `core/descriptive.py`:

- ambiguidade real vai inteira para o painel, com a confianca que o modulo
  promete (0.97 sozinho, 0.82 com a casa dada inteira, 0.72 sem a coluna);
- a ala (`TD`, `CR`, `KB`) identifica a peca pela historia quando a partida
  comecou da posicao inicial, e pela proximidade da casa de nascenca quando
  comecou de um diagrama -- e nesse caso o painel diz isso na explicacao;
- um idioma que nao e o configurado custa 0.02 de confianca;
- token que o programa nao sabe ler nao vira lance nenhum: errar calado e o
  pior resultado possivel;
- fileira mal lida pelo OCR (`P-KS`, `K-Kl`, `C1-38`, `P-Q84`) e corrigida pela
  posicao, vale 0.85 sozinha e 0.60 quando sobra mais de uma leitura.
"""

from __future__ import annotations

import unittest

import _isolation  # noqa: F401
import chess

from pgn_live_editor.core.descriptive import (
    PORTUGUESE,
    DescriptiveQuery,
    descriptive_candidates,
    origin_file_by_square,
)
from pgn_live_editor.core.issues import Candidate

#: Rei preto fora do caminho: os diagramas abaixo falam de pecas brancas.
DIAGRAM_KNIGHTS = "4k3/8/8/8/8/8/3N4/4K1N1 w - - 0 1"
DIAGRAM_ROOKS = "6k1/8/8/8/8/8/8/R3R2K w - - 0 1"
DIAGRAM_BISHOPS = "4k3/8/8/8/8/8/4B1B1/4K3 w - - 0 1"


def read(token: str, fen: str = chess.STARTING_FEN, locale: str = "pt", *moves: str) -> list[Candidate]:
    """Candidatos para `token` na posicao `fen` depois de `moves`, como o painel os recebe."""
    board = chess.Board(fen)
    for san in moves:
        board.push_san(san)
    return descriptive_candidates(token, board, locale)


def sans(candidates: list[Candidate]) -> list[str]:
    return sorted(candidate.san for candidate in candidates)


def board_after(*sans_: str) -> chess.Board:
    board = chess.Board()
    for san in sans_:
        board.push_san(san)
    return board


class AmbiguityTests(unittest.TestCase):
    """Sobrou mais de um lance: o painel recebe todos, e a confianca diz quanto o token localizou."""

    def test_two_knights_reaching_the_named_square_are_both_offered(self):
        # `C3BR` = cavalo para a terceira do bispo do rei (f3). Dois cavalos chegam:
        # a ambiguidade e do livro, nao do programa, e o painel decide.
        found = read("C3BR", DIAGRAM_KNIGHTS)

        self.assertEqual(["Ndf3", "Ngf3"], sans(found))
        for candidate in found:
            self.assertAlmostEqual(0.82, candidate.confidence, places=6)
            self.assertEqual("descritiva", candidate.source)
            self.assertNotIn("preferência", candidate.rationale)

    def test_a_rank_without_a_file_is_worth_less_than_a_full_square(self):
        # `T-5` da a fileira e cala a coluna: menos localizado que `C3BR`, logo 0.72.
        found = read("T-5", DIAGRAM_ROOKS)

        self.assertEqual(["Ra5", "Re5"], sans(found))
        for candidate in found:
            self.assertAlmostEqual(0.72, candidate.confidence, places=6)

    def test_a_wing_qualifier_without_a_home_square_does_not_filter_anything(self):
        # `DR` fala da ala do rei, mas dama nao tem casa de nascenca na ala: nao ha
        # como preferir uma das duas damas, e nenhuma vale 0.96.
        found = read("DR4R", "8/8/k7/4Q3/8/8/8/4QK2 w - - 0 1")

        self.assertEqual(["Q1e4", "Q5e4"], sans(found))
        for candidate in found:
            self.assertAlmostEqual(0.82, candidate.confidence, places=6)
            self.assertNotIn("preferência", candidate.rationale)

    def test_the_origin_square_the_token_gives_is_honoured(self):
        # `T1R-1CD` = torre da primeira do rei (e1) para a primeira do cavalo da
        # dama (b1). A torre de a1 tambem chega a b1, mas nao estava em `1R`.
        found = read("T1R-1CD", DIAGRAM_ROOKS)

        self.assertEqual(["Reb1"], sans(found))
        self.assertAlmostEqual(0.97, found[0].confidence, places=6)


class WingWithoutHistoryTests(unittest.TestCase):
    """Partida que comeca de um diagrama: a identidade da peca nao esta provada.

    Fica a peca mais perto da casa de nascenca da ala, e a explicacao diz isso.
    """

    RATIONALE = "notação descritiva portuguesa {token} convertida pela posição legal"
    PREFERENCE = "; preferência pela peça mais próxima da ala indicada"

    def test_the_queens_rook_is_the_one_on_the_queens_wing(self):
        # Torres em a1 e e1: so a de a1 esta na ala da dama (colunas a-d), e por
        # ser a unica leitura o painel nao precisa falar de preferencia.
        found = read("TD1D", DIAGRAM_ROOKS)

        self.assertEqual(["Rad1"], sans(found))
        self.assertAlmostEqual(0.97, found[0].confidence, places=6)
        self.assertEqual(self.RATIONALE.format(token="TD1D"), found[0].rationale)

    def test_the_kings_rook_is_the_one_nearest_to_h1(self):
        # Torres em e1 e h1, ambas na ala do rei: vence a de h1, casa de nascenca
        # da torre do rei, e a explicacao registra a preferencia.
        found = read("TR1CR", "2k5/8/8/8/8/8/8/K3R2R w - - 0 1")

        self.assertEqual(["Rhg1"], sans(found))
        self.assertAlmostEqual(0.97, found[0].confidence, places=6)
        self.assertEqual(self.RATIONALE.format(token="TR1CR") + self.PREFERENCE, found[0].rationale)

    def test_two_bishops_equally_near_the_kings_wing_stay_both(self):
        # Bispos em e2 e g2 estao a mesma distancia de f1 (casa do bispo do rei):
        # o desempate nao desempata, e as duas leituras valem 0.96.
        found = read("BR3BR", DIAGRAM_BISHOPS)

        self.assertEqual(["Bef3", "Bgf3"], sans(found))
        for candidate in found:
            self.assertAlmostEqual(0.96, candidate.confidence, places=6)
            self.assertIn(self.PREFERENCE.lstrip("; "), candidate.rationale)

    def test_two_bishops_equally_near_the_queens_wing_stay_both(self):
        # Mesma regra na outra ala: c1 e a casa do bispo da dama, e b1/d1 empatam.
        found = read("BD2BD", "4k3/8/8/8/8/8/8/1B1B2K1 w - - 0 1")

        self.assertEqual(["Bbc2", "Bdc2"], sans(found))
        for candidate in found:
            self.assertAlmostEqual(0.96, candidate.confidence, places=6)

    def test_a_game_started_from_a_diagram_never_claims_proven_identity(self):
        # Ha historico (dois lances), mas a raiz e um diagrama: as torres de b1 e
        # d1 nao nasceram ali, entao vale a proximidade da ala, nao a nascenca.
        found = read("TD1B", "4k3/8/8/8/8/8/P7/1R1R2K1 w - - 0 1", "pt", "a3", "Ke7")

        self.assertEqual(["Rbc1"], sans(found))
        self.assertAlmostEqual(0.97, found[0].confidence, places=6)
        self.assertEqual(self.RATIONALE.format(token="TD1B") + self.PREFERENCE, found[0].rationale)


class WingWithHistoryTests(unittest.TestCase):
    """Partida que comeca da posicao inicial: a identidade vem da historia."""

    def test_the_kings_rook_is_the_rook_born_on_h1(self):
        found = read("TR3TR", chess.STARTING_FEN, "pt", "h4", "a5")

        self.assertEqual(["Rh3"], sans(found))
        self.assertAlmostEqual(0.97, found[0].confidence, places=6)

    def test_castling_moves_the_rook_and_keeps_its_birth_file(self):
        # Roque curto: o rei nascido em e1 fica em g1 e a torre de h1 em f1.
        origins = origin_file_by_square(board_after("e4", "e5", "Nf3", "Nc6", "Bc4", "Bc5", "O-O", "Nf6"))

        self.assertEqual(7, origins[chess.F1])
        self.assertEqual(4, origins[chess.G1])

    def test_queenside_castling_keeps_the_a1_rook_identity_on_d1(self):
        origins = origin_file_by_square(
            board_after("d4", "d5", "Nc3", "Nc6", "Bf4", "Bf5", "Qd2", "Qd7", "O-O-O", "Nf6")
        )

        self.assertEqual(0, origins[chess.D1])
        self.assertEqual(4, origins[chess.C1])

    def test_a_pawn_captured_en_passant_leaves_no_identity_behind(self):
        # O peao preto estava em d5 e saiu do tabuleiro; quem fica em d6 e o peao
        # branco nascido em e2. Um d5 sobrando faria o programa atribuir essa
        # identidade a qualquer peca que pisasse ali depois.
        origins = origin_file_by_square(board_after("e4", "Nf6", "e5", "d5", "exd6"))

        self.assertEqual(4, origins[chess.D6])
        self.assertNotIn(chess.D5, origins)

    def test_the_same_holds_when_black_captures_en_passant(self):
        origins = origin_file_by_square(board_after("a4", "e5", "a5", "e4", "f4", "exf3"))

        self.assertEqual(4, origins[chess.F3])
        self.assertNotIn(chess.F4, origins)


class PromotionTests(unittest.TestCase):
    """`P8D` nao diz a peca: o livro quis a dama."""

    PAWN_ON_D7 = "8/3P4/8/7k/8/8/8/4K3 w - - 0 1"

    def test_a_promotion_without_a_piece_is_read_as_a_queen(self):
        found = read("P8D", self.PAWN_ON_D7)

        self.assertEqual(["d8=Q"], sans(found))
        self.assertAlmostEqual(0.97, found[0].confidence, places=6)

    def test_a_promotion_that_names_the_queen_is_read_the_same_way(self):
        found = read("P8D=D", self.PAWN_ON_D7)

        self.assertEqual(["d8=Q"], sans(found))
        self.assertAlmostEqual(0.97, found[0].confidence, places=6)

    def test_a_promotion_to_pawn_or_king_is_not_a_move(self):
        for token in ("P8D=P", "P8D=R"):
            with self.subTest(token=token):
                self.assertEqual([], read(token, self.PAWN_ON_D7))


class CaptureTests(unittest.TestCase):
    def test_capturing_the_piece_that_just_moved_is_the_preferred_reading(self):
        # `NxP` com dois cavalos e dois peoes capturaveis: o livro escreveu a
        # recaptura do peao que acabou de chegar. Em ingles, com o programa em
        # portugues, a leitura ainda custa os 0.02 do idioma.
        found = read("NXP", "4k3/3p4/8/4p3/8/2N2N2/8/4K3 b - - 0 1", "pt", "d5")

        self.assertEqual(["Nxd5"], sans(found))
        self.assertAlmostEqual(0.92, found[0].confidence, places=6)
        self.assertIn("captura da peça recém-movida", found[0].rationale)

    def test_en_passant_by_black_finds_the_pawn_beside_the_destination(self):
        # `PxP` em que a vitima nao esta na casa de destino: o peao capturado
        # continua em f4 enquanto o preto vai para f3.
        found = read("PxP", chess.STARTING_FEN, "pt", "a4", "e5", "a5", "e4", "f4")

        self.assertEqual(["exf3"], sans(found))


class AnnouncedCheckTests(unittest.TestCase):
    def test_a_single_reading_is_not_credited_to_the_announced_check(self):
        # O sinal de xeque so serve para separar leituras. Com uma leitura unica
        # ele nao explica nada, e a explicacao do painel nao deve inventar isso.
        found = read("T8TD+", "4k3/8/8/8/8/8/8/R3K3 w - - 0 1")

        self.assertEqual(["Ra8+"], sans(found))
        self.assertEqual(
            "notação descritiva portuguesa T8TD+ convertida pela posição legal",
            found[0].rationale,
        )


class LanguageFallbackTests(unittest.TestCase):
    """Um livro noutro idioma continua legivel, e o painel diz em que notacao leu."""

    def test_the_configured_language_costs_nothing(self):
        found = read("P4R")

        self.assertEqual(["e4"], sans(found))
        self.assertAlmostEqual(0.97, found[0].confidence, places=6)
        self.assertIn("portuguesa", found[0].rationale)

    def test_an_english_token_read_by_a_portuguese_setup_costs_0_02(self):
        found = read("P-K4")

        self.assertEqual(["e4"], sans(found))
        self.assertAlmostEqual(0.95, found[0].confidence, places=6)
        self.assertIn("inglesa", found[0].rationale)

    def test_the_penalty_also_applies_to_an_ambiguous_english_token(self):
        found = read("N-KB3", DIAGRAM_KNIGHTS)

        self.assertEqual(["Ndf3", "Ngf3"], sans(found))
        for candidate in found:
            self.assertAlmostEqual(0.80, candidate.confidence, places=6)

    def test_the_penalty_also_applies_to_an_english_wing_tie(self):
        found = read("KB-B3", DIAGRAM_BISHOPS)

        self.assertEqual(["Bef3", "Bgf3"], sans(found))
        for candidate in found:
            self.assertAlmostEqual(0.94, candidate.confidence, places=6)


class NotDescriptiveTests(unittest.TestCase):
    """O que o programa nao sabe ler nao vira lance: errar calado e o pior resultado."""

    QUEEN_ON_D1 = "4k3/8/8/8/8/8/8/3QK3 w - - 0 1"

    def test_san_is_not_read_as_descriptive(self):
        # `d4` em SAN viraria `D4` (dama para a quarta) se a caixa fosse ignorada.
        self.assertEqual([], read("d4", self.QUEEN_ON_D1))

    def test_a_token_with_lowercase_letters_is_not_descriptive(self):
        for token in ("P4r", "Pa4", "p4R"):
            with self.subTest(token=token):
                self.assertEqual([], read(token))

    def test_words_are_not_moves(self):
        # `Ali`, `Bil`, `Al`: o `l`/`i` tolerado no lugar do `1` nao pode abrir a
        # porta para palavra do texto do livro. O tabuleiro e escolhido para que
        # a leitura errada tenha o que oferecer: em espanhol `A` e o bispo, e
        # `Al` lido como `A1` seria "bispo para a primeira" -- dois lances legais
        # aqui. O painel tem que receber zero.
        bishop_on_e3 = "2k5/8/8/8/8/4B3/8/K7 w - - 0 1"
        for locale in ("pt", "es", "en"):
            for token in ("Ali", "Bil", "Al", "Il", "Ai"):
                with self.subTest(locale=locale, token=token):
                    self.assertEqual([], read(token, bishop_on_e3, locale))

    def test_a_wing_qualifier_that_does_not_exist_is_not_a_move(self):
        # Nao existe "cavalo do bispo do rei": a ala e `R` ou `D`, nunca `BR`.
        self.assertEqual([], read("CBR3D"))

    def test_unreadable_tokens_produce_nothing(self):
        # Nenhum destes tem leitura: o `S` depois da fileira nao e coluna, o `8`
        # depois de `-` nao e coluna lida como oito, e `CSL` nao casa em idioma
        # nenhum nem em variante de OCR.
        for token, locale in (("P4S", "pt"), ("P-84", "en"), ("CSL", "pt"), ("P", "pt"), ("T", "en")):
            with self.subTest(token=token):
                self.assertEqual([], read(token, chess.STARTING_FEN, locale))


class OcrMisreadTests(unittest.TestCase):
    """Fileira mal lida: cada troca possivel e uma hipotese, e a posicao decide."""

    def test_a_rank_read_as_a_letter_is_corrected_by_the_position(self):
        # `PSR` = `P5R` ou `P3R`; da posicao inicial so `P3R` (e3) e legal.
        found = read("PSR")

        self.assertEqual(["e3"], sans(found))
        self.assertAlmostEqual(0.85, found[0].confidence, places=6)
        self.assertEqual("descritiva+ocr", found[0].source)
        self.assertEqual("leitura do OCR corrigida: PSR -> P3R", found[0].rationale)

    def test_the_lowercase_l_of_the_ocr_stands_for_one(self):
        found = read("K-Kl", "4k3/8/8/8/8/8/4K3/8 w - - 0 1", "en")

        self.assertEqual(["Ke1"], sans(found))
        self.assertAlmostEqual(0.85, found[0].confidence, places=6)
        self.assertEqual("leitura do OCR corrigida: K-Kl -> K-K1", found[0].rationale)

    def test_two_surviving_readings_are_worth_less_than_one(self):
        # `T-S` = `T-5` ou `T-3`, e as duas sao legais: o painel recebe as duas
        # por 0.60, nunca uma delas por 0.85.
        found = read("T-S", "4k3/8/8/8/8/8/8/R3K3 w - - 0 1")

        self.assertEqual(["Ra3", "Ra5"], sans(found))
        for candidate in found:
            self.assertAlmostEqual(0.60, candidate.confidence, places=6)

    def test_a_rank_before_the_file_is_corrected_too(self):
        # `C/SD-4CD`: a fileira de origem, entre a barra e a coluna, lida como S.
        found = read("C/SD-4CD", "4k3/8/8/8/8/3N4/8/4K3 w - - 0 1")

        self.assertEqual(["Nb4"], sans(found))
        self.assertEqual("leitura do OCR corrigida: C/SD-4CD -> C/3D-4CD", found[0].rationale)

    def test_a_file_b_read_as_eight_after_the_rank(self):
        found = read("C1-38", "4k3/8/8/8/8/8/8/4K1N1 w - - 0 1")

        self.assertEqual(["Nf3"], sans(found))
        self.assertEqual("leitura do OCR corrigida: C1-38 -> C1-3B", found[0].rationale)

    def test_a_file_b_read_as_eight_between_the_wing_and_the_rank(self):
        # Forma inglesa: `P-QB4` sai do OCR como `P-Q84`, com e sem o `ch` do livro.
        for token in ("P-Q84", "P-Q84ch"):
            with self.subTest(token=token):
                found = read(token, chess.STARTING_FEN, "en")

                self.assertEqual(["c4"], sans(found))
                self.assertAlmostEqual(0.85, found[0].confidence, places=6)

    def test_an_l_inside_a_wing_qualified_token_is_still_a_one(self):
        found = read("DRl", "2k5/8/8/8/8/8/8/K2N1R1Q w - - 0 1")

        self.assertEqual(["Qg1"], sans(found))
        self.assertEqual("leitura do OCR corrigida: DRl -> DR1", found[0].rationale)


class ImmutableVocabularyTests(unittest.TestCase):
    """O vocabulario e a consulta sao valores: ninguem os altera por acidente.

    `LANGUAGES` e global; um idioma que pudesse ser alterado estragaria toda
    leitura seguinte do programa, nao so a do momento.
    """

    def test_a_language_cannot_be_rewritten(self):
        with self.assertRaises(Exception) as caught:
            PORTUGUESE.rank_first = False  # type: ignore[misc]
        self.assertIsInstance(caught.exception, AttributeError)
        self.assertTrue(PORTUGUESE.rank_first)

    def test_a_parsed_query_cannot_be_rewritten(self):
        query = DescriptiveQuery(language=PORTUGUESE, piece=chess.ROOK)

        with self.assertRaises(Exception) as caught:
            query.piece = chess.QUEEN  # type: ignore[misc]
        self.assertIsInstance(caught.exception, AttributeError)
        self.assertEqual(chess.ROOK, query.piece)

    def test_the_vocabulary_of_a_language_cannot_be_swapped(self):
        with self.assertRaises(AttributeError):
            PORTUGUESE.files = {}  # type: ignore[misc]
        self.assertEqual(frozenset({0}), PORTUGUESE.files["TD"])


if __name__ == "__main__":
    unittest.main()
