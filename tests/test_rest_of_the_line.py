"""Um lance errado no texto, e o resto da partida que prova qual era o certo (`parser._san_the_rest_needs`)."""

from __future__ import annotations

import unittest
from unittest import mock

import _isolation  # noqa: F401
from test_parser_rules import codes, parse, sans

from pgn_live_editor.core.issues import AUTO_CORRECTED, UNRECOGNIZED_MOVE
from pgn_live_editor.core.parser import TolerantParser, is_inferred

#: `3. d4` é o lance; `exd4` só joga depois dele.
REST = "exd4 4. Nxd4 Nf6 5. Nc3 Bb4 6. Nxc6 bxc6 7. Bd3 d5"
PLAYED = "e4 e5 Nf3 Nc6 d4 exd4 Nxd4 Nf6 Nc3 Bb4 Nxc6 bxc6 Bd3 d5".split()


def game(third: str, rest: str = REST):
    return parse(f"1. e4 e5 2. Nf3 Nc6 3. {third} {rest}")


def read(ast) -> list[str]:
    return [move.display_san for move in ast.moves if move.is_valid]


class ImpossibleMoveTests(unittest.TestCase):
    def test_the_only_move_that_plays_the_rest_takes_its_place(self):
        ast = game("d5")
        self.assertEqual(PLAYED, read(ast))
        self.assertEqual([], codes(ast, UNRECOGNIZED_MOVE))

    def test_the_wrong_letter_may_be_the_file_of_the_pawn(self):
        self.assertEqual(PLAYED, read(game("e4")))

    def test_it_is_a_deduction_and_the_alert_says_from_what(self):
        ast = game("d5")
        (issue,) = codes(ast, AUTO_CORRECTED)
        self.assertEqual("warning", issue.severity)
        self.assertIn("'d5' foi lido como 'd4'", issue.message)
        self.assertIn("único lance com que os 9 lances seguintes jogam", issue.message)
        self.assertTrue(is_inferred(issue.candidates[0]))
        self.assertEqual("d5", ast.moves[4].raw_text)

    def test_the_rest_goes_on_over_comments_and_variations(self):
        ast = game("d5 {O centro.}", "(3. Bb5 a6) " + REST.replace("Nf6", "Nf6 {Desenvolve.}"))
        self.assertEqual(PLAYED, read(ast))

    def test_two_moves_that_play_the_rest_decide_nothing(self):
        # O bispo chega a b3 tanto de a4 como de c4.
        ast = parse("1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba5 Nf6 5. O-O Be7 6. Re1 b5 7. Bb3 d6 8. c3 O-O")
        self.assertEqual(["Ba5"], [issue.raw_text for issue in codes(ast, UNRECOGNIZED_MOVE)][:1])

    def test_the_second_best_may_play_half_of_the_rest_and_no_more(self):
        # Todo lance deixa jogar até `O-O`, o quinto; `dxe5`, o sexto, só depois de `d4`.
        nine = "Nf6 4. Nc3 Bb4 5. Bd2 O-O 6. dxe5 Nxe5 7. Nxe5 Re8"
        self.assertEqual("d5", codes(game("d5", nine), UNRECOGNIZED_MOVE)[0].raw_text)
        self.assertEqual("d4", read(game("d5", nine + " 8. f4"))[4])

    def test_the_check_sign_is_not_a_slip(self):
        ast = parse("1. d4 Nf6 2. c4 e6 3. Nf3 Bb5 4. Bd2 Bxd2+ 5. Nbxd2 d5 6. e3 O-O 7. Bd3 c5 8. O-O")
        self.assertEqual("Bb4+", read(ast)[5])

    def test_after_a_refused_move_nothing_is_deduced(self):
        # O tabuleiro já não é o do livro: o que joga daqui em diante não prova nada.
        self.assertEqual(["Qa1", "d5"], [i.raw_text for i in codes(game("Qa1 d5"), UNRECOGNIZED_MOVE)][:2])
        self.assertIn("d3", read(game("Qa1 d3 {O centro.}")))

    def test_the_refused_move_may_be_many_moves_before(self):
        ast = parse(f"1. e4 Qa1 e5 2. Nf3 Nc6 3. d5 {REST}")
        self.assertEqual(["Qa1", "d5"], [i.raw_text for i in codes(ast, UNRECOGNIZED_MOVE)][:2])

    def test_the_refused_move_of_the_game_counts_in_its_variations(self):
        ast = parse(f"1. e4 Qa1 e5 2. Nf3 Nc6 3. Bb5 (3. d5 {REST}) a6")
        self.assertEqual("d5", codes(ast, UNRECOGNIZED_MOVE)[1].raw_text)

    def test_a_move_that_is_not_a_slip_of_the_printed_one_stays_refused(self):
        # Só `d4` joga o resto, mas ninguém escreve `Kd5` por engano: falta um lance antes daqui.
        for printed in ("Kd5", "Bd6", "a5"):
            with self.subTest(printed):
                self.assertEqual(printed, codes(game(printed), UNRECOGNIZED_MOVE)[0].raw_text)

    def test_a_move_of_another_piece_never_takes_its_place(self):
        # Só `Bb5` joga o resto, a uma letra de `Nb5`; mas o livro imprimiu um lance de cavalo.
        ast = game("Nb5", "a6 4. Bxc6 dxc6 5. O-O Nf6 6. d3 Bd6 7. Nbd2 O-O")
        self.assertEqual("Nb5", codes(ast, UNRECOGNIZED_MOVE)[0].raw_text)

    def test_a_short_rest_proves_nothing(self):
        seven = "exd4 4. Nxd4 Nf6 5. Nc3 Bb4 6. Nxc6 bxc6"
        self.assertEqual(1, len([i for i in codes(game("d5", seven), UNRECOGNIZED_MOVE) if i.raw_text == "d5"]))
        self.assertEqual(PLAYED[:13], read(game("d5", seven + " 7. Bd3")))

    def test_eight_moves_are_enough(self):
        ast = game("d5", "exd4 4. Nxd4 Nf6 5. Nc3 Bb4 6. Nxc6 bxc6 7. Bd3")
        self.assertEqual(PLAYED[:13], read(ast))

    def test_the_rest_that_stops_before_the_end_proves_nothing(self):
        # A troca joga nove lances e para no décimo: o tabuleiro pode ser outro.
        ast = game("d5", REST + " 8. Qa8")
        self.assertEqual("d5", codes(ast, UNRECOGNIZED_MOVE)[0].raw_text)

    def test_the_wrong_move_of_a_variation_is_proved_by_the_variation(self):
        ast = parse(f"1. e4 e5 2. Nf3 Nc6 3. Bb5 (3. d5 {REST}) a6")
        self.assertEqual(PLAYED[4:], [move.display_san for move in ast.moves[3].variations[0]])
        self.assertEqual("a6", sans(ast.moves)[-1])


class PossibleMoveTests(unittest.TestCase):
    def test_the_legal_move_the_rest_refutes_is_replaced_over_a_comment(self):
        ast = game("d3 {O centro.}")
        self.assertEqual(PLAYED, read(ast))
        self.assertIn("os 9 lances seguintes jogam", codes(ast, AUTO_CORRECTED)[0].message)

    def test_the_line_may_stop_only_at_the_second_move_after_it(self):
        # `Nf6` joga depois de `d3`; quem prova que era `d4` é o `dxe5` seguinte.
        ast = game("d3 {O centro.}", "Nf6 4. dxe5 Nxe4 5. Bd3 d5 6. exd6 Nxd6 7. O-O Be7")
        self.assertEqual("d4", read(ast)[4])
        self.assertEqual([], codes(ast, UNRECOGNIZED_MOVE))

    def test_only_a_move_of_the_same_piece_replaces_it(self):
        # `d4` jogaria o resto, mas o livro imprimiu um lance de cavalo.
        self.assertEqual("Nc3", read(game("Nc3 {Desenvolve.}"))[4])

    def test_the_legal_move_with_two_moves_after_it_stays(self):
        # `Nf6` e `c3` jogam depois de `d3`; quem não joga é `exd4`, e o alerta é nele.
        ast = game("d3 {Calmo.}", "Nf6 4. c3 exd4 5. cxd4 Bb4+ 6. Nc3 d5 7. e5 Ne4 8. Bd2")
        self.assertEqual("d3", read(ast)[4])
        self.assertEqual("exd4", codes(ast, UNRECOGNIZED_MOVE)[0].raw_text)

    def test_the_letter_that_two_languages_read_differently_is_never_replaced(self):
        # `Rc7` pode ser o rei, e o `Cf3` prova que o livro é em português. Só `Rc4` permitiria `bxc4`.
        ast = parse("1. Rc7 bxc4 2. bxc4 Kg7 3. Cf3", "pt", "7k/8/3K4/1p6/8/1P6/8/2R3N1 w - - 0 1")
        self.assertEqual([], [i.message for i in codes(ast, AUTO_CORRECTED) if "Rc4" in i.message])

    def test_a_line_that_plays_as_printed_never_copies_the_board(self):
        # `_plays_on` copia o tabuleiro: chamado a cada lance, dobrava o tempo de um livro inteiro.
        with mock.patch.object(TolerantParser, "_plays_on", side_effect=AssertionError("copiou o tabuleiro")):
            ast = game("d4 {O centro.}", "(3. Bb5 a6 4. Ba4 Nf6) " + REST.replace("Nf6", "Nf6 {Desenvolve.}"))
        self.assertEqual(PLAYED, read(ast))

    def test_the_legal_move_that_goes_on_is_never_touched(self):
        ast = parse("1. e4 e5 2. Nf3 Nc6 3. d3 {Calmo.} Nf6 4. Nxd4 exd4 5. Nc3 Bb4 6. Bd2 O-O 7. Be2 d6 8. O-O")
        self.assertEqual("d3", read(ast)[4])


if __name__ == "__main__":
    unittest.main()
