"""O padrao de cabecalho do livro (`core/header_patterns.py`, Fase 82).

Nomes e eventos inventados; nada de livro de verdade. O que se confere aqui e o
que a pessoa ve: as tags que cada linha do padrao le, o bloco que o conversor
escreve com elas, e o "quase" que mostra onde o padrao precisa de folga.
"""

from __future__ import annotations

import unittest

import _isolation  # noqa: F401

from pgn_live_editor.core.book_import import BookImportOptions, convert_book_text
from pgn_live_editor.core.game_splitter import split_games
from pgn_live_editor.core.header_patterns import (
    HeaderPattern,
    HeaderPatternError,
    PatternLine,
    PatternMatch,
    PatternMiss,
    apply_to_block,
    line_span,
    pattern_from_json,
    pattern_to_json,
    patterns_from_json,
    scan_text,
    selected_lines,
    suggest_pattern,
)
from pgn_live_editor.services.project_service import (
    Project,
    ProjectState,
    header_patterns_of,
    load_project,
    save_project,
)

#: O padrao do livro de exemplo: rodada sozinha, jogadores, evento com rodada
#: entre parenteses, e a abertura com o ECO que pode faltar.
BOOK_PATTERN = HeaderPattern(
    lines=(
        PatternLine("{Round}"),
        PatternLine("{White} – {Black}"),
        PatternLine("{Event}, {Site} {Date} ({_})"),
        PatternLine("{Opening} [{ECO}]", optional=True),
    )
)

PAGE = """Capitulo 3

12
Ferraz,G – Quintela,A
Torneio Inventado, Lisboa 1985 (16)
Defesa Siciliana [B44]
1.e4 c5 2.Nf3 e6 3.d4 cxd4 1-0

13
Quintela,A – Ferraz,G
Torneio Inventado, Lisboa 1985 (17)
1.d4 Nf6 2.c4 e6 1/2-1/2
"""


def read(line: str, text: str) -> dict[str, str] | None:
    return PatternLine(line).read(text)


class LineTests(unittest.TestCase):
    def test_each_slot_reads_its_tag_and_the_literal_text_is_left_out(self):
        self.assertEqual(
            {"White": "A.Varandas", "WhiteElo": "2480", "Black": "P.Negreiros", "BlackElo": "2550"},
            read("{White} ({WhiteElo}) – {Black} ({BlackElo})", "A.Varandas (2480) – P.Negreiros (2550)"),
        )

    def test_any_dash_reads_any_dash(self):
        for printed in ("A – B", "A - B", "A — B", "A-B"):
            with self.subTest(printed=printed):
                self.assertEqual({"White": "A", "Black": "B"}, read("{White} – {Black}", printed))

    def test_punctuation_takes_spaces_on_either_side(self):
        self.assertEqual({"Event": "Aberto", "Site": "Porto"}, read("{Event}, {Site}", "Aberto ,Porto"))

    def test_letters_ignore_case(self):
        self.assertEqual({"Round": "3"}, read("Game {Round}", "GAME 3"))

    def test_the_date_slot_lets_a_long_event_keep_all_its_words(self):
        """Sem o tipo da data, o evento pararia na primeira palavra."""
        self.assertEqual(
            {"Event": "Campeonato Mundial Inventado", "Date": "1985.??.??"},
            read("{Event} {Date}", "Campeonato Mundial Inventado 1985"),
        )

    def test_dates_are_written_as_pgn_dates(self):
        cases = {
            "1985": "1985.??.??",
            "12.03.1985": "1985.03.12",
            "1985.03.12": "1985.03.12",
            "1971/72": "1971.??.??",
        }
        for printed, expected in cases.items():
            with self.subTest(printed=printed):
                self.assertEqual({"Date": expected}, read("{Date}", printed))

    def test_the_result_is_normalized(self):
        self.assertEqual({"Result": "1/2-1/2"}, read("{Result}", "½–½"))
        self.assertEqual({"Result": "0-1"}, read("{Result}", "0 : 1"))

    def test_eco_is_upper_case(self):
        self.assertEqual({"ECO": "B44"}, read("[{ECO}]", "[b44]"))

    def test_a_player_slot_does_not_read_a_page_number(self):
        self.assertIsNone(read("{White}", "128"))

    def test_an_elo_slot_reads_only_digits(self):
        self.assertIsNone(read("{White} ({WhiteElo})", "Fulano (GM)"))

    def test_the_ignored_slot_reads_and_drops(self):
        self.assertEqual({"Event": "Aberto"}, read("{Event} ({_})", "Aberto (rodada final)"))

    def test_tag_names_are_written_the_pgn_way(self):
        self.assertEqual({"WhiteElo": "2400", "ECO": "A00"}, read("{whiteelo} {eco}", "2400 A00"))

    def test_an_unknown_tag_reads_any_text(self):
        self.assertEqual(
            {"Annotator": "Fulano", "Fonte": "Revista X"}, read("{Annotator}; {Fonte}", "Fulano; Revista X")
        )

    def test_the_line_must_be_read_whole(self):
        self.assertIsNone(read("{Round}", "12 Kasparov"))

    def test_a_line_of_moves_is_never_a_header(self):
        """Sem isso, `{Opening}` opcional lia os lances como nome de abertura."""
        for moves in ("1.e4 c5 2.Nf3", "1. d4 Cf6 2. c4", "12...Nxd5 13.O-O", "5.O-O Be7"):
            with self.subTest(moves=moves):
                self.assertIsNone(read("{Opening}", moves))

    def test_a_numbered_name_is_not_a_move(self):
        self.assertEqual({"Event": "1. Kasparov Memorial"}, read("{Event}", "1. Kasparov Memorial"))

    def test_the_optional_free_text_line_leaves_the_moves_alone(self):
        pattern = HeaderPattern(lines=(PatternLine("{White} – {Black}"), PatternLine("{Opening}", optional=True)))
        match = pattern.match_at(["A – B", "1.e4 c5 1-0"], 0)
        assert isinstance(match, PatternMatch)
        self.assertEqual((0, 1), (match.start, match.end))
        self.assertNotIn("Opening", match.headers)


class BadPatternTests(unittest.TestCase):
    def test_messages_say_what_is_wrong(self):
        cases = {
            "{Branco Preto}": "não é nome de tag",
            "{White} – {Black": "Chave solta",
            "   ": "vazia",
            "( )": "não lê tag nenhuma",
        }
        for text, message in cases.items():
            with self.subTest(text=text), self.assertRaisesRegex(HeaderPatternError, message):
                PatternLine(text)

    def test_the_first_line_cannot_be_optional(self):
        with self.assertRaisesRegex(HeaderPatternError, "primeira linha"):
            HeaderPattern(lines=(PatternLine("{Round}", optional=True), PatternLine("{White}")))

    def test_a_tag_read_twice_is_refused(self):
        with self.assertRaisesRegex(HeaderPatternError, "duas vezes"):
            HeaderPattern(lines=(PatternLine("{Round}"), PatternLine("{Event} ({Round})")))

    def test_a_pattern_must_read_some_tag(self):
        with self.assertRaisesRegex(HeaderPatternError, "nenhuma tag"):
            HeaderPattern(lines=(PatternLine("Partida"),))

    def test_a_literal_only_line_is_allowed_next_to_tags(self):
        pattern = HeaderPattern(lines=(PatternLine("PARTIDA"), PatternLine("{White} – {Black}")))
        self.assertIsInstance(pattern.match_at(["Partida", "A – B"], 0), PatternMatch)


class BlockTests(unittest.TestCase):
    def test_the_block_reads_every_line_and_orders_the_tags_the_pgn_way(self):
        lines = PAGE.splitlines()
        match = BOOK_PATTERN.match_at(lines, 2)
        assert isinstance(match, PatternMatch)
        self.assertEqual(["Event", "Site", "Date", "Round", "White", "Black", "Opening", "ECO"], list(match.headers))
        self.assertEqual("Ferraz,G", match.headers["White"])
        self.assertEqual((2, 6), (match.start, match.end))

    def test_the_optional_line_may_be_missing(self):
        lines = PAGE.splitlines()
        match = BOOK_PATTERN.match_at(lines, 8)
        assert isinstance(match, PatternMatch)
        self.assertNotIn("ECO", match.headers)
        self.assertEqual("1.d4 Nf6 2.c4 e6 1/2-1/2", lines[match.end])

    def test_page_furniture_between_the_lines_is_skipped_and_kept(self):
        lines = ["12", "A – B", "", "{ PDF página 44 }", "44", "Aberto, Porto 1990 (3)", "1.e4"]
        match = BOOK_PATTERN.match_at(lines, 0)
        assert isinstance(match, PatternMatch)
        self.assertEqual("Aberto", match.headers["Event"])
        self.assertEqual(["", "{ PDF página 44 }", "44"], match.filler)

    def test_a_line_shaped_like_a_page_number_is_tried_before_it_is_skipped(self):
        pattern = HeaderPattern(lines=(PatternLine("{White} – {Black}"), PatternLine("{Round}")))
        match = pattern.match_at(["A – B", "7", "1.e4"], 0)
        assert isinstance(match, PatternMatch)
        self.assertEqual("7", match.headers["Round"])

    def test_a_missing_required_line_is_a_miss_that_says_where(self):
        lines = ["14", "A – B", "Lisboa 1960", "1.e4 c6"]
        miss = BOOK_PATTERN.match_at(lines, 0)
        self.assertEqual(PatternMiss(start=0, failed_line=2, pattern_line=3, matched_lines=2), miss)

    def test_nothing_at_a_line_the_first_pattern_line_does_not_read(self):
        self.assertIsNone(BOOK_PATTERN.match_at(["Capitulo 3"], 0))

    def test_the_block_becomes_its_header_and_keeps_the_furniture_and_what_follows(self):
        lines = ["12", "A – B", "", "{ PDF página 44 }", "Aberto, Porto 1990 (3)", "1.e4"]
        new_lines, tags = apply_to_block([BOOK_PATTERN], lines)
        self.assertEqual(
            [
                '[Event "Aberto"]',
                '[Site "Porto"]',
                '[Date "1990.??.??"]',
                '[Round "12"]',
                '[White "A"]',
                '[Black "B"]',
                "",
                "",
                "{ PDF página 44 }",
                "1.e4",
            ],
            new_lines,
        )
        self.assertEqual(6, tags)

    def test_a_block_the_patterns_do_not_read_from_its_first_line_stays(self):
        self.assertIsNone(apply_to_block([BOOK_PATTERN], ["Capitulo 3", "12", "A – B", "Lisboa 1960"]))

    def test_the_lines_above_the_start_of_the_pattern_stay_where_they_are(self):
        players = HeaderPattern(lines=(PatternLine("{White} – {Black}"),))
        header = ['[White "A"]', '[Black "B"]', ""]
        self.assertEqual(
            (["", "***", *header, "1.e4"], 2), apply_to_block([players], ["", "***", "A – B", "1.e4"], start=2)
        )
        # Abaixo de `start` nao se procura: o padrao que nao le a linha dele nao le o bloco.
        self.assertIsNone(apply_to_block([players], ["***", "Capitulo 3", "A – B"], start=1))

    def test_another_pattern_may_read_from_a_line_above_the_start(self):
        players = HeaderPattern(lines=(PatternLine("{White} – {Black}"),))
        numbered = HeaderPattern(lines=(PatternLine("Jogo {Round}"), PatternLine("{White} – {Black}")))
        self.assertEqual(
            (['[Round "3"]', '[White "A"]', '[Black "B"]', "", "1.e4"], 3),
            apply_to_block([numbered, players], ["Jogo 3", "A – B", "1.e4"], start=1),
        )


class AnyLineTests(unittest.TestCase):
    """`{_}` sozinho numa linha: a linha impressa que muda de partida para partida."""

    def test_a_lone_ignored_slot_reads_any_line_with_text(self):
        pattern = HeaderPattern(lines=(PatternLine("{White} – {Black}"), PatternLine("{_}"), PatternLine("{Date}")))
        match = pattern.match_at(["A – B", "Torneio qualquer", "1990"], 0)
        assert isinstance(match, PatternMatch)
        self.assertEqual({"Date": "1990.??.??", "White": "A", "Black": "B"}, match.headers)

    def test_it_cannot_open_the_pattern(self):
        with self.assertRaisesRegex(HeaderPatternError, "só {_}"):
            HeaderPattern(lines=(PatternLine("{_}"), PatternLine("{White} – {Black}")))


def suggested(*printed: str) -> list[tuple[str, bool]]:
    return [(line.text, line.optional) for line in suggest_pattern(printed)]


class SuggestionTests(unittest.TestCase):
    def test_round_players_event_and_opening(self):
        self.assertEqual(
            [
                ("{Round}", False),
                ("{White} – {Black}", False),
                ("{Event}, {Site} {Date} ({_})", False),
                ("{Opening} [{ECO}]", True),
            ],
            suggested("12", "Ferraz,G – Quintela,A", "Torneio Inventado, Lisboa 1985 (16)", "Defesa Siciliana [B44]"),
        )

    def test_titled_game_with_elo_and_eco(self):
        self.assertEqual(
            [
                ("Game # {Round}", False),
                ("{White} ({WhiteElo}) – {Black} ({BlackElo}) {ECO}", False),
                ("{Event} {Date}", False),
            ],
            suggested("Game # 9", "T.Vendrell (2480) – M.Quaresma (2550) C00", "Ptuj zonal 1995"),
        )

    def test_the_dash_and_the_comma_before_the_year_follow_the_page(self):
        self.assertEqual(
            [("PARTIDA {Round}", False), ("{White} - {Black}", False), ("{Site}, {Date}", False)],
            suggested("PARTIDA 7", "A.Varandas - P.Negreiros", "Vilnius, 1912"),
        )

    def test_the_number_mark_of_the_title_stays_as_printed(self):
        for printed, expected in (
            ("Partida N.º 61", "Partida N.º {Round}"),
            ("Partida Nº 61", "Partida Nº {Round}"),
            ("Partida N° 61", "Partida N° {Round}"),
            ("Partida n.º 61.", "Partida n.º {Round}."),
            ("Jogo 3.", "Jogo {Round}."),
            ("Game No. 12", "Game No. {Round}"),
            ("Partie Nr. 3", "Partie Nr. {Round}"),
            ("Partida Núm. 4", "Partida Núm. {Round}"),
        ):
            with self.subTest(printed=printed):
                self.assertEqual([(expected, False), ("{White} – {Black}", False)], suggested(printed, "A – B"))
                self.assertEqual({"Round": printed.rstrip(".").split()[-1]}, PatternLine(expected).read(printed))

    def test_the_x_between_the_players_is_the_separator(self):
        for printed, expected in (
            ("E. GELLER x V. SMYSLOV", "{White} x {Black}"),
            ("Geller X Smyslov", "{White} X {Black}"),
            ("Alex Smith", "{Opening}"),
        ):
            with self.subTest(printed=printed):
                self.assertEqual(expected, suggested("1", printed)[1][0])

    def test_an_opening_with_a_spaced_dash_is_not_the_players(self):
        self.assertEqual(
            [("{White} – {Black}", False), ("{Opening}", True)], suggested("A – B", "Peão Dama — Defesa Nimzovitch")
        )

    def test_words_with_a_tournament_word_are_the_event(self):
        self.assertEqual(
            [("{White} – {Black}", False), ("{Event}", False)], suggested("A – B", "Torneio dos Candidatos")
        )

    def test_the_numbered_book_block_with_x_between_the_players(self):
        printed = ["Partida N.º 61", "Peão Dama — Defesa Nimzovitch", "E. GELLER x V. SMYSLOV"]
        printed += ["Torneio dos Candidatos", "Amsterdã, 1956"]
        self.assertEqual(
            [
                ("Partida N.º {Round}", False),
                ("{Opening}", True),
                ("{White} x {Black}", False),
                ("{Event}", False),
                ("{Site}, {Date}", False),
            ],
            suggested(*printed),
        )
        lines = tuple(PatternLine(text, optional) for text, optional in suggested(*printed))
        self.assertEqual(
            {
                "Event": "Torneio dos Candidatos",
                "Site": "Amsterdã",
                "Date": "1956.??.??",
                "Round": "61",
                "White": "E. GELLER",
                "Black": "V. SMYSLOV",
                "Opening": "Peão Dama — Defesa Nimzovitch",
            },
            HeaderPattern(lines).match_at(printed, 0).headers,
        )

    def test_the_round_before_the_players_keeps_its_printed_marks(self):
        for printed, expected in (
            ("(23) Ferraz, G. - Quintela, A.", "({Round}) {White} - {Black}"),
            ("[23] Ferraz,G – Quintela,A", "[{Round}] {White} – {Black}"),
            ("23. Ferraz,G – Quintela,A", "{Round}. {White} – {Black}"),
            ("23 Ferraz,G – Quintela,A", "{Round} {White} – {Black}"),
            ("( 23 ) Ferraz - Quintela", "({Round}) {White} - {Black}"),
            (
                "(23) T.Vendrell (2480) – M.Quaresma (2550) C00",
                "({Round}) {White} ({WhiteElo}) – {Black} ({BlackElo}) {ECO}",
            ),
        ):
            with self.subTest(printed=printed):
                [line] = suggest_pattern([printed])
                self.assertEqual(expected, line.text)
                self.assertFalse(line.guess)
                values = PatternLine(line.text).read(printed)
                self.assertEqual("23", values["Round"])
                self.assertIn(values["White"], ("Ferraz, G.", "Ferraz,G", "Ferraz", "T.Vendrell"))

    def test_the_round_before_the_players_reads_every_game_not_only_the_example(self):
        printed = ["(23) Ferraz, G. - Quintela, A.", "Lisboa 1921"]
        lines = tuple(PatternLine(line.text, line.optional) for line in suggest_pattern(printed) if line.text)
        pattern = HeaderPattern(lines=lines)

        match = pattern.match_at(["(24) Quintela, A. - Ferraz, G.", "Porto 1922"], 0)

        self.assertIsInstance(match, PatternMatch)
        self.assertEqual(
            ("24", "Quintela, A.", "Porto"), (match.headers["Round"], match.headers["White"], match.headers["Site"])
        )

    def test_a_broken_round_mark_stays_a_guess(self):
        for printed in ("(23 Ferraz - Quintela", "23) Ferraz - Quintela"):
            with self.subTest(printed=printed):
                [line] = suggest_pattern([printed])
                self.assertEqual(printed, line.text)
                self.assertTrue(line.guess)

    def test_a_round_already_read_above_is_ignored_before_the_players(self):
        self.assertEqual(
            [("{Round}", False), ("({_}) {White} - {Black}", False)],
            suggested("12", "(23) Ferraz - Quintela"),
        )

    def test_the_eco_alone_keeps_its_printed_marks(self):
        for printed, expected in (("[D61]", "[{ECO}]"), ("(C00)", "({ECO})"), ("B44", "{ECO}"), ("B44.", "{ECO}.")):
            with self.subTest(printed=printed):
                self.assertEqual([("{White} – {Black}", False), (expected, True)], suggested("A – B", printed))
                self.assertEqual({"ECO": printed.strip("[]().")}, PatternLine(expected).read(printed))

    def test_the_eco_alone_is_not_a_numbered_title(self):
        # `D61` tem a forma de `Partida 17`: sem a vez do ECO, viraria `D{Round}`.
        self.assertEqual([("{ECO}", False), ("{White} – {Black}", False)], suggested("D61", "A – B"))

    def test_the_year_alone_under_the_first_line_is_the_date(self):
        self.assertEqual(
            [("({Round}) {White} - {Black}", False), ("{Site}", False), ("{Date}", False), ("[{ECO}]", True)],
            suggested("(23) Ferraz, G. - Quintela, A.", "Lisboa", "1921", "[D61]"),
        )

    def test_the_city_alone_beside_the_year_is_the_site(self):
        for printed, expected in (
            (("A – B", "Lisboa", "1921"), [("{White} – {Black}", False), ("{Site}", False), ("{Date}", False)]),
            (("A – B", "1921", "Rio de Janeiro"), [("{White} – {Black}", False), ("{Date}", False), ("{Site}", False)]),
            (
                ("A – B", "Lisboa", "", "1921"),
                [("{White} – {Black}", False), ("{Site}", False), ("", False), ("{Date}", False)],
            ),
        ):
            with self.subTest(printed=printed):
                self.assertEqual(expected, suggested(*printed))
                self.assertFalse(any(line.guess for line in suggest_pattern(printed)))

    def test_without_the_year_beside_it_the_words_stay_the_optional_opening(self):
        for printed in (("A – B", "Lisboa", "Defesa Francesa"), ("A – B", "Lisboa", "45")):
            with self.subTest(printed=printed):
                [_players, words, _rest] = suggest_pattern(printed)
                self.assertEqual(("{Opening}", True, True), (words.text, words.optional, words.guess))

    def test_an_opening_name_beside_the_year_is_still_the_opening(self):
        self.assertEqual(
            [("{White} – {Black}", False), ("{Opening}", True), ("{Date}", False)],
            suggested("A – B", "Defesa Francesa", "1921"),
        )
        self.assertEqual(
            [("{White} – {Black}", False), ("{Opening}", True), ("{Date}", False)],
            suggested("A – B", "Gambito da Dama", "1921"),
        )

    def test_a_line_the_rule_knows_is_not_taken_for_the_city(self):
        self.assertEqual(
            [("{White} – {Black}", False), ("Notas de {Annotator}", True), ("{Date}", False)],
            suggested("A – B", "Notas de Fulano", "1921"),
        )

    def test_with_the_site_and_date_already_read_a_city_beside_a_second_year_stays_a_guess(self):
        self.assertEqual(
            [("{Site} {Date}", False), ("{White} – {Black}", False), ("{Opening}", True), ("", False)],
            suggested("Lisboa 1921", "A – B", "Porto", "1922"),
        )

    def test_a_page_number_stays_furniture(self):
        self.assertEqual(
            [("{White} – {Black}", False), ("", False), ("", False), ("{Date}", False)],
            suggested("A – B", "45", "{ PDF página 3 }", "1985"),
        )

    def test_symbols_above_the_first_line_stay_out_and_the_next_line_opens_the_game(self):
        for ornament in ("***", "* * *", "———", "**{*}**", "♔"):
            with self.subTest(ornament=ornament):
                self.assertEqual(
                    [("", False), ("{White} – {Black}", False), ("{Site} {Date}", False)],
                    suggested(ornament, "A – B", "Lisboa 1921"),
                )
                self.assertFalse(suggest_pattern([ornament])[0].guess)

    def test_symbols_below_the_first_line_are_any_line_and_a_letter_among_them_is_fixed_text(self):
        self.assertEqual([("{White} – {Black}", False), ("{_}", False)], suggested("A – B", "***"))
        self.assertEqual([("**(x)**", False), ("{White} – {Black}", False)], suggested("**{x}**", "A – B"))

    def test_the_year_alone_first_is_still_the_round_and_a_second_date_stays_out(self):
        self.assertEqual([("{Round}", False), ("{White} – {Black}", False)], suggested("1921", "A – B"))
        self.assertEqual(
            [("{Site} {Date}", False), ("{White} – {Black}", False), ("", False)],
            suggested("Lisboa 1921", "A – B", "1922"),
        )

    def test_the_year_line_reads_every_game_even_after_a_page_number(self):
        printed = ["(23) Ferraz, G. - Quintela, A.", "Lisboa", "1921", "[D61]"]
        lines = tuple(PatternLine(line.text, line.optional) for line in suggest_pattern(printed) if line.text)
        pattern = HeaderPattern(lines=lines)

        match = pattern.match_at(["(24) Quintela, A. - Ferraz, G.", "Porto", "88", "1922", "[C00]"], 0)

        self.assertIsInstance(match, PatternMatch)
        self.assertEqual(
            ("24", "Porto", "1922.??.??", "C00", ["88"]),
            (match.headers["Round"], match.headers["Site"], match.headers["Date"], match.headers["ECO"], match.filler),
        )

    def test_a_city_and_year_on_one_line_is_the_site_and_the_date(self):
        for printed, expected in (
            ("Havana 1921", "{Site} {Date}"),
            ("Vilnius, 1912", "{Site}, {Date}"),
            ("Rio de Janeiro 1979", "{Site} {Date}"),
            ("Hastings 1895/96", "{Site} {Date}"),
            ("Lisboa 1960 (3)", "{Site} {Date} ({Round})"),
        ):
            with self.subTest(printed=printed):
                self.assertEqual([("{White} – {Black}", False), (expected, False)], suggested("A – B", printed))
                values = PatternLine(expected).read(printed)
                self.assertNotIn("Event", values)
                self.assertTrue(values["Site"][0].isupper())

    def test_a_tournament_word_keeps_the_event(self):
        for printed in ("Ptuj zonal 1995", "Torneio Inventado 1921", "Moscow ch 1985", "Aberto do Porto 1990"):
            with self.subTest(printed=printed):
                self.assertEqual([("{White} – {Black}", False), ("{Event} {Date}", False)], suggested("A – B", printed))

    def test_the_event_before_the_comma_and_the_city_after_it_stay(self):
        self.assertEqual(
            [("{White} – {Black}", False), ("{Event}, {Site} {Date} ({Round})", False)],
            suggested("A – B", "World Championship, Moscow 1985 (16)"),
        )

    def test_a_place_and_year_is_the_site_not_a_numbered_title(self):
        self.assertEqual([("{Site} {Date}", False)], suggested("Lisboa 1960"))

    def test_words_under_the_players_are_the_optional_opening_and_the_annotator(self):
        self.assertEqual(
            [("{White} – {Black}", False), ("{Opening}", True), ("Notas de {Annotator}", True)],
            suggested("A – B", "Defesa Francesa", "Notas de Fulano"),
        )

    def test_unknown_lines_become_any_line_except_the_first(self):
        self.assertEqual(
            [("Capítulo X", False), ("{White} – {Black}", False), ("{_}", False)],
            suggested("Capítulo X", "A – B", "*** 12 ***"),
        )

    def test_the_header_ends_at_the_first_move_and_furniture_stays_out(self):
        self.assertEqual(
            [("{White} – {Black}", False), ("", False), ("", False), ("", False)],
            suggested("A – B", "{ PDF página 3 }", "1.e4 c5", "Lisboa 1960"),
        )

    def test_a_tag_already_read_above_is_not_read_twice(self):
        self.assertEqual(
            [("{Round}", False), ("{White} – {Black}", False), ("{Site} {Date} ({_})", False)],
            suggested("3", "A – B", "Lisboa 1960 (3)"),
        )

    def test_the_suggestion_reads_its_own_example(self):
        printed = ["Game # 9", "T.Vendrell (2480) – M.Quaresma (2550) C00", "Ptuj zonal 1995", "Ruy Lopez C60"]
        lines = tuple(PatternLine(line.text, line.optional) for line in suggest_pattern(printed) if line.text)
        self.assertIsInstance(HeaderPattern(lines=lines).match_at(printed, 0), PatternMatch)


class EditorLineTests(unittest.TestCase):
    TEXT = "um\ndois\x0ctres\nquatro"

    def test_lines_break_only_at_newline(self):
        """O `\\x0c` do PDF nao conta linha: a linha 2 da previa e a linha 2 do editor."""
        self.assertEqual((1, ["dois\x0ctres"]), selected_lines(self.TEXT, 4, 6))

    def test_the_selection_takes_the_whole_lines_it_touches(self):
        self.assertEqual((0, ["um", "dois\x0ctres"]), selected_lines(self.TEXT, 1, 5))

    def test_a_selection_ending_after_a_newline_leaves_the_next_line_out(self):
        self.assertEqual((0, ["um"]), selected_lines(self.TEXT, 0, 3))

    def test_line_span(self):
        self.assertEqual((3, 12), line_span(self.TEXT, 1))
        self.assertEqual((13, 19), line_span(self.TEXT, 2))
        self.assertEqual((19, 19), line_span(self.TEXT, 9))


class ScanTests(unittest.TestCase):
    def test_the_preview_lists_the_blocks_and_the_near_misses(self):
        text = PAGE + "\n14\nA – B\nLisboa 1960\n1.e4 c6 0-1\n"
        scan = scan_text(text, [BOOK_PATTERN])
        self.assertEqual([2, 8], [match.start for match in scan.matches])
        self.assertEqual([13], [miss.start for miss in scan.misses])

    def test_a_lone_first_line_is_not_a_near_miss(self):
        """`{Round}` sozinho casa com todo numero solto do livro; isso nao e "quase"."""
        scan = scan_text("Ver a partida\n7\nadiante.\n", [BOOK_PATTERN])
        self.assertEqual([], scan.misses)

    def test_the_second_pattern_reads_what_the_first_does_not(self):
        other = HeaderPattern(
            lines=(PatternLine("{Round}"), PatternLine("{White} – {Black}"), PatternLine("{Site} {Date}"))
        )
        text = PAGE + "\n14\nA – B\nLisboa 1960\n1.e4 c6 0-1\n"
        scan = scan_text(text, [BOOK_PATTERN, other])
        self.assertEqual([2, 8, 13], [match.start for match in scan.matches])
        self.assertEqual("Lisboa", scan.matches[-1].headers["Site"])


class ConverterTests(unittest.TestCase):
    def convert(self, text: str, *patterns: HeaderPattern):
        return convert_book_text(text, BookImportOptions(locale="en", header_patterns=patterns))

    def test_each_block_opens_a_game_with_its_headers(self):
        report = self.convert(PAGE, BOOK_PATTERN)
        games = [segment for segment in split_games(report.text) if "1." in segment.body]
        self.assertEqual(2, len(games))
        self.assertEqual("Ferraz,G", games[0].headers["White"])
        self.assertEqual("Defesa Siciliana", games[0].headers["Opening"])
        self.assertEqual("13", games[1].headers["Round"])
        self.assertEqual(2, report.stats["header_pattern_games"])
        self.assertIn("2 partida(s) abertas pelo padrão de cabeçalho do livro.", report.notes)

    def test_without_a_pattern_the_players_stay_in_the_text(self):
        report = self.convert(PAGE)
        self.assertNotIn('[White "Ferraz,G"]', report.text)
        self.assertEqual(0, report.stats["header_pattern_games"])

    def test_the_measured_forms_still_work_next_to_a_pattern(self):
        page = "Game # 9\nT.Vendrell (2480) – M.Quaresma (2550) C00\nPtuj zonal 1995\n1.e4 e6 1-0\n\n" + PAGE
        games = [segment for segment in split_games(self.convert(page, BOOK_PATTERN).text) if "1." in segment.body]
        self.assertEqual(["T.Vendrell", "Ferraz,G", "Quintela,A"], [game.headers["White"] for game in games])

    def test_the_pattern_comes_before_the_measured_forms(self):
        pattern = HeaderPattern(
            lines=(PatternLine("Game # {Round}"), PatternLine("{White} ({WhiteElo}) – {Black} ({BlackElo}) {ECO}"))
        )
        page = "Game # 9\nT.Vendrell (2480) – M.Quaresma (2550) C00\nPtuj zonal 1995\n1.e4 e6 1-0\n"
        games = [segment for segment in split_games(self.convert(page, pattern).text) if "1." in segment.body]
        self.assertEqual("9", games[0].headers["Round"])
        self.assertNotIn("Event", games[0].headers)


class JsonTests(unittest.TestCase):
    def test_round_trip(self):
        payload = pattern_to_json(BOOK_PATTERN)
        self.assertEqual(
            {
                "linhas": [
                    "{Round}",
                    "{White} – {Black}",
                    "{Event}, {Site} {Date} ({_})",
                    {"padrao": "{Opening} [{ECO}]", "opcional": True},
                ]
            },
            payload,
        )
        self.assertEqual(BOOK_PATTERN, pattern_from_json(payload))

    def test_the_name_goes_along(self):
        named = HeaderPattern(lines=BOOK_PATTERN.lines, name="Livro X")
        self.assertEqual("Livro X", pattern_from_json(pattern_to_json(named)).name)

    def test_a_list_holds_several_patterns(self):
        self.assertEqual(2, len(patterns_from_json([pattern_to_json(BOOK_PATTERN)] * 2)))

    def test_bad_json_shapes_are_refused_with_a_message(self):
        for payload in ([1], {"linhas": "x"}, {"linhas": [3]}, "texto"):
            with self.subTest(payload=payload), self.assertRaises(HeaderPatternError):
                patterns_from_json(payload)


class ProjectTests(unittest.TestCase):
    def test_the_project_keeps_the_pattern(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory(prefix="pgn-pattern-") as scratch:
            project = Project(raw_text="1. e4 *")
            project.state.header_patterns = [pattern_to_json(BOOK_PATTERN)]
            path = save_project(project, Path(scratch) / "livro.plez")
            patterns, problems = header_patterns_of(load_project(path).state)
        self.assertEqual([BOOK_PATTERN], patterns)
        self.assertEqual([], problems)

    def test_an_unreadable_pattern_is_reported_and_the_rest_is_kept(self):
        state = ProjectState(header_patterns=[{"linhas": ["{Branco Preto}"]}, pattern_to_json(BOOK_PATTERN)])
        patterns, problems = header_patterns_of(state)
        self.assertEqual([BOOK_PATTERN], patterns)
        self.assertEqual(1, len(problems))
        self.assertIn("Padrão de cabeçalho 1 do projeto", problems[0])


if __name__ == "__main__":
    unittest.main()
