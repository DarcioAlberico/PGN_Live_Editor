"""Fase 4: o documento e um livro, nao uma partida.

Cobre a divisao em partidas (D6), a posicao inicial por fragmento (D10), a
analise incremental por segmento e a exportacao em lote.
"""

from __future__ import annotations

import io
import json
import os
import unittest
from dataclasses import replace
from typing import NamedTuple
from unittest import mock

import _isolation  # noqa: F401
import chess
import chess.pgn

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtGui import QFont  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from pgn_live_editor.core.fen_tools import (  # noqa: E402
    DIAGRAM_MARK,
    clear_start_fen,
    fen_error,
    find_diagram_marks,
    is_valid_fen,
    normalize_diagram_marks,
    set_start_fen,
)
from pgn_live_editor.core.game_splitter import (  # noqa: E402
    build_segment_title,
    find_segment_at,
    split_games,
)
from pgn_live_editor.core.issues import sort_issues  # noqa: E402
from pgn_live_editor.core.text_ops import apply_edits  # noqa: E402
from pgn_live_editor.services.export_service import (  # noqa: E402
    build_book_pgn,
    build_normalized_text,
    build_structural_json,
    game_file_name,
)
from pgn_live_editor.services.parse_worker import (  # noqa: E402
    AsyncParser,
    ParseConfig,
    ParsePipeline,
    SegmentSummary,
    build_games_for_export,
)
from pgn_live_editor.ui.games_panel import GamesPanel  # noqa: E402

_app = QApplication.instance() or QApplication([])

#: O codigo do alerta como literal, na forma que o alerta de Date usa aqui.
_INVALID_FEN = "INVALID_FEN"

GAME_ONE = (
    '[Event "Torneio de Moscou"]\n'
    '[Site "Moscou"]\n'
    '[Date "1945"]\n'
    '[White "Smyslov"]\n'
    '[Black "Rudakovsky"]\n'
    '[Result "1-0"]\n'
    "\n"
    "1.e4 c5 2.Nf3 e6 1-0\n"
)

GAME_TWO = (
    '[Event "Torneio de Moscou"]\n'
    '[Site "Moscou"]\n'
    '[Date "1945.10.02"]\n'
    '[White "Botvinnik"]\n'
    '[Black "Keres"]\n'
    '[Result "1/2-1/2"]\n'
    "\n"
    "1.d4 Nf6 2.c4 e6 (2... g6 3.Nc3) 1/2-1/2\n"
)

FRAGMENT = '=== Estudo 3 ===\n[FEN "8/8/8/4k3/8/8/4P3/4K3 w - - 0 1"]\n[SetUp "1"]\n\n1.e4 Kf6 2.e5+ Kf5 *\n'

BOOK = f"{GAME_ONE}\n{GAME_TWO}\n{FRAGMENT}"


class GameSplitterTests(unittest.TestCase):
    def test_a_document_without_headers_is_a_single_game(self):
        segments = split_games("1.e4 e5 2.Nf3 Nc6")

        self.assertEqual(1, len(segments))
        self.assertEqual("1.e4 e5 2.Nf3 Nc6", segments[0].body)
        self.assertEqual(0, segments[0].raw_offset)

    def test_empty_text_still_yields_one_segment(self):
        segments = split_games("")

        self.assertEqual(1, len(segments))
        self.assertEqual("", segments[0].body.strip())
        self.assertFalse(segments[0].headers)

    def test_headers_after_a_blank_line_start_a_new_game(self):
        segments = split_games(f"{GAME_ONE}\n{GAME_TWO}")

        self.assertEqual(2, len(segments))
        self.assertEqual("Smyslov", segments[0].headers["White"])
        self.assertEqual("Botvinnik", segments[1].headers["White"])

    def test_a_missing_blank_line_between_games_still_splits(self):
        """Dois `.pgn` colados a mao nao trazem a linha em branco do padrao.

        Fundir as duas partidas produziria lance ilegal na primeira -- o pior
        desfecho possivel para este programa.
        """
        glued = "1.e4 c5 2.Nf3 e6 1-0\n" + GAME_TWO

        segments = split_games(glued)

        self.assertEqual(2, len(segments))
        self.assertEqual("Botvinnik", segments[1].headers["White"])

    def test_a_blank_line_inside_the_header_block_does_not_split_the_game(self):
        """PGN malformado de OCR: a partida nao pode ser partida ao meio."""
        malformed = '[Event "x"]\n\n[White "A"]\n[Black "B"]\n\n1.e4 e5\n'

        segments = split_games(malformed)

        self.assertEqual(1, len(segments))
        self.assertEqual("A", segments[0].headers["White"])

    def test_the_separator_splits_text_that_has_no_headers_yet(self):
        segments = split_games("1.e4 e5\n\n=== Partida 2 ===\n\n1.d4 d5")

        self.assertEqual(2, len(segments))
        self.assertEqual("1.d4 d5", segments[1].body.strip())

    def test_the_separator_line_stays_out_of_the_body(self):
        """`===` no corpo viraria tres simbolos de avaliacao no tokenizador."""
        segments = split_games("1.e4 e5\n\n=== Partida 2 ===\n\n1.d4 d5")

        self.assertNotIn("=", segments[1].body)

    def test_a_separator_on_the_first_line_does_not_open_an_empty_game(self):
        segments = split_games("=== Partida 1 ===\n1.e4 e5\n=== Partida 2 ===\n1.d4 d5")

        self.assertEqual(2, len(segments))
        self.assertEqual((0, len("=== Partida 1 ===\n")), (segments[0].start_offset, segments[0].content_offset))
        self.assertEqual("1.e4 e5\n", segments[0].body)

    def test_segments_tile_the_whole_document(self):
        segments = split_games(BOOK)

        self.assertEqual(0, segments[0].start_offset)
        self.assertEqual(len(BOOK), segments[-1].end_offset)
        for current, following in zip(segments, segments[1:], strict=False):
            self.assertEqual(current.end_offset, following.start_offset)

    def test_raw_offset_points_exactly_at_the_body(self):
        for segment in split_games(BOOK):
            with self.subTest(partida=segment.index):
                self.assertEqual(segment.body, BOOK[segment.raw_offset : segment.body_end_offset])

    def test_content_offset_skips_the_separator_but_keeps_the_headers(self):
        fragment = split_games(BOOK)[2]

        self.assertTrue(BOOK[fragment.content_offset :].startswith("[FEN "))

    def test_title_comes_from_the_headers(self):
        self.assertEqual(
            "13. Smyslov - Rudakovsky, Moscou 1945",
            build_segment_title(
                12, {"White": "Smyslov", "Black": "Rudakovsky", "Site": "Moscou", "Date": "1945.??.??"}, ""
            ),
        )

    def test_title_ignores_placeholder_headers(self):
        self.assertEqual(
            "1. Evento", build_segment_title(0, {"Event": "Evento", "Site": "?", "Date": "????.??.??"}, "")
        )

    def test_title_falls_back_to_the_first_line_of_the_body(self):
        self.assertEqual("1. Defesa Siciliana", build_segment_title(0, {}, "{Defesa Siciliana}\n1.e4 c5"))

    def test_find_segment_at_locates_the_game_under_the_cursor(self):
        segments = split_games(BOOK)

        self.assertEqual(0, find_segment_at(segments, BOOK.index("Smyslov")).index)
        self.assertEqual(1, find_segment_at(segments, BOOK.index("Keres")).index)
        self.assertEqual(2, find_segment_at(segments, BOOK.index("Kf6")).index)
        # Fora dos limites, o segmento mais proximo -- nunca `None`.
        self.assertEqual(2, find_segment_at(segments, len(BOOK) + 50).index)


class DiagramMarkTests(unittest.TestCase):
    def test_book_diagram_markers_are_recognized(self):
        text = "1.e4 e5 [D] 2.Nf3 (diagrama) Nc6 {[#]} 3.Bb5 [Diagram] a6"

        self.assertEqual(["[D]", "(diagrama)", "{[#]}", "[Diagram]"], [mark.raw for mark in find_diagram_marks(text)])

    def test_markers_converge_on_the_chessbase_form(self):
        text = "1.e4 e5 [D] 2.Nf3 (diagrama) Nc6"

        result = normalize_diagram_marks(text)

        self.assertEqual(f"1.e4 e5 {DIAGRAM_MARK} 2.Nf3 {DIAGRAM_MARK} Nc6", apply_edits(text, result.edits))

    def test_a_canonical_marker_is_left_alone(self):
        self.assertFalse(normalize_diagram_marks(f"1.e4 {DIAGRAM_MARK} e5").ok)

    def test_a_pgn_header_is_not_a_diagram(self):
        self.assertEqual([], find_diagram_marks('[Event "Torneio D"]\n[Site "?"]'))


class FenValidityTests(unittest.TestCase):
    """A pergunta "esta FEN e uma posicao" e a razao de nao ser, num lugar so.

    `export_service` repetia o `chess.Board(...)` num `try` proprio porque
    precisava da razao para a mensagem, e `is_valid_fen` so devolvia sim ou nao:
    a mesma pergunta respondida em dois lugares, e so um deles aplicava
    `.strip()`. `fen_error` da a razao, e `is_valid_fen` passa a ser ela.
    """

    BOA = "8/8/8/4k3/8/8/4P3/4K3 w - - 0 1"
    TORTA = "8/8/8/4k3/8/8/4P3/4Kl w - - 0 1"

    def test_a_position_has_no_error(self):
        self.assertIsNone(fen_error(self.BOA))

    def test_a_broken_fen_gives_the_reason(self):
        razao = fen_error(self.TORTA)

        self.assertIsNotNone(razao)
        self.assertTrue(razao.strip(), "razao vazia nao serve de mensagem")

    def test_the_two_questions_never_disagree(self):
        for valor in (self.BOA, self.TORTA, "", "   ", f"  {self.BOA}  ", "lixo"):
            with self.subTest(fen=valor):
                self.assertEqual(is_valid_fen(valor), fen_error(valor) is None)

    def test_the_surrounding_spaces_are_ignored_by_both(self):
        self.assertIsNone(fen_error(f"  {self.BOA}  "))
        self.assertTrue(is_valid_fen(f"  {self.BOA}  "))


class StartFenTests(unittest.TestCase):
    def test_setting_the_start_position_creates_the_header_block(self):
        text = "1.e4 e5 2.Nf3"
        fen = "8/8/8/4k3/8/8/4P3/4K3 w - - 0 1"

        updated = apply_edits(text, set_start_fen(text, fen).edits)

        self.assertIn(f'[FEN "{fen}"]', updated)
        self.assertIn('[SetUp "1"]', updated)
        self.assertTrue(updated.endswith("1.e4 e5 2.Nf3"))

    def test_setting_the_start_position_updates_an_existing_block(self):
        text = '[Event "x"]\n[White "A"]\n\n1.e4 e5'
        fen = "8/8/8/4k3/8/8/4P3/4K3 w - - 0 1"

        updated = apply_edits(text, set_start_fen(text, fen).edits)

        self.assertIn('[Event "x"]', updated)
        self.assertIn(f'[FEN "{fen}"]', updated)
        self.assertEqual(1, updated.count("[SetUp"))

    def test_only_the_game_under_the_cursor_gets_the_fen(self):
        fen = "4k3/8/4K3/8/8/8/4R3/8 w - - 0 1"
        segments = split_games(BOOK)
        second = segments[1]

        updated = apply_edits(
            BOOK,
            set_start_fen(BOOK, fen, second.content_offset, second.end_offset).edits,
        )

        self.assertEqual(1, updated.count(f'[FEN "{fen}"]'))
        # A FEN entrou no bloco da segunda partida, depois de Botvinnik.
        self.assertGreater(updated.index("[FEN"), updated.index("Botvinnik"))
        self.assertIn('[White "Smyslov"]', updated)

    def test_the_initial_position_removes_fen_and_setup(self):
        text = '[FEN "8/8/8/4k3/8/8/4P3/4K3 w - - 0 1"]\n[SetUp "1"]\n\n1.e4 Kf6'

        updated = apply_edits(text, set_start_fen(text, chess.STARTING_FEN).edits)

        self.assertNotIn("[FEN", updated)
        self.assertNotIn("[SetUp", updated)
        self.assertIn("1.e4 Kf6", updated)

    def test_clearing_a_document_without_fen_does_nothing(self):
        self.assertFalse(clear_start_fen("1.e4 e5").ok)

    def test_an_invalid_fen_is_refused(self):
        result = set_start_fen("1.e4 e5", "isto não e um fen")

        self.assertFalse(result.ok)
        self.assertIn("inválida", result.message)


class ParsePipelineTests(unittest.TestCase):
    def setUp(self):
        self.pipeline = ParsePipeline(ParseConfig.build())

    def test_only_the_game_under_the_cursor_is_analyzed(self):
        analysis = self.pipeline.analyze(BOOK, BOOK.index("Keres"))

        self.assertEqual(3, analysis.game_count)
        self.assertEqual(1, analysis.active_index)
        self.assertEqual(1, len(analysis.digests), "as demais partidas não deviam ter sido analisadas")
        self.assertEqual(["d4", "Nf6", "c4", "e6"], [move.display_san for move in analysis.ast.moves])

    def test_move_spans_are_absolute_in_the_whole_document(self):
        analysis = self.pipeline.analyze(BOOK, BOOK.index("Keres"))
        first_move = analysis.ast.moves[0]

        self.assertEqual("d4", BOOK[first_move.san_start_index : first_move.san_end_index])

    def test_each_game_keeps_its_own_start_position(self):
        analyses = self.pipeline.analyze_all(BOOK)

        self.assertEqual(chess.STARTING_FEN, analyses[0].start_fen)
        self.assertEqual("8/8/8/4k3/8/8/4P3/4K3 w - - 0 1", analyses[2].start_fen)
        self.assertTrue(all(move.is_valid for move in analyses[2].ast.moves))

    def test_the_header_alert_points_at_the_game_that_caused_it(self):
        analyses = self.pipeline.analyze_all(BOOK)

        issue = next(issue for issue in analyses[0].ast.issues if issue.code == "INVALID_DATE")
        self.assertEqual('[Date "1945"]', BOOK[issue.raw_start : issue.raw_end])
        self.assertEqual([], [issue for issue in analyses[1].ast.issues if issue.code == "INVALID_DATE"])

    def test_a_broken_start_fen_is_reported_where_it_is_written(self):
        """D10: a posicao do fragmento vem do cabecalho, e o cabecalho pode vir torto.

        `start_fen_of` volta a posicao inicial quando a FEN nao e uma posicao, e
        esse e o unico comportamento possivel -- o programa nao sabe de que
        diagrama era o estudo. O que faltava era dizer. Sem o alerta o painel
        enchia de aviso sobre os lances (`Kf6` lido como "provavelmente f6", e
        `Kf5` como nao reconhecido) e nenhum deles apontava o cabecalho.
        """
        broken = BOOK.replace('[FEN "8/8/8/4k3/8/8/4P3/4K3 w - - 0 1"]', '[FEN "lixo"]')

        analysis = self.pipeline.analyze_all(broken)[2]

        issue = next(issue for issue in analysis.ast.issues if issue.code == _INVALID_FEN)
        self.assertEqual('[FEN "lixo"]', broken[issue.raw_start : issue.raw_end])
        self.assertIn("lixo", issue.message)

    def test_the_broken_fen_is_the_first_alert_of_the_game(self):
        """Os avisos falsos sobre os lances sao "erro"; a causa deles tem de vir antes."""
        broken = BOOK.replace('[FEN "8/8/8/4k3/8/8/4P3/4K3 w - - 0 1"]', '[FEN "lixo"]')

        analysis = self.pipeline.analyze_all(broken)[2]

        self.assertEqual(_INVALID_FEN, sort_issues(analysis.ast.issues)[0].code)

    def test_a_game_whose_start_position_is_sound_gets_no_fen_alert(self):
        """Nem a FEN boa do estudo nem a ausencia de FEN nas duas partidas."""
        for index, analysis in enumerate(self.pipeline.analyze_all(BOOK)):
            with self.subTest(game=index):
                self.assertEqual([], [issue for issue in analysis.ast.issues if issue.code == _INVALID_FEN])

    def test_untouched_games_come_from_the_cache(self):
        first_pass = self.pipeline.analyze_all(BOOK)

        second_pass = self.pipeline.analyze_all(BOOK)

        for before, after in zip(first_pass, second_pass, strict=True):
            self.assertIs(before, after, "a partida foi reanalisada sem ter mudado")

    def test_editing_one_game_does_not_reanalyze_the_ones_before_it(self):
        first_pass = self.pipeline.analyze_all(BOOK)

        edited = BOOK.replace("1.e4 Kf6 2.e5+ Kf5 *", "1.e4 Kf6 2.e5+ Kf5 3.Kd2 *")
        second_pass = self.pipeline.analyze_all(edited)

        self.assertIs(first_pass[0], second_pass[0])
        self.assertIs(first_pass[1], second_pass[1])
        self.assertIsNot(first_pass[2], second_pass[2])
        self.assertEqual(5, second_pass[2].move_count)

    def test_learning_a_correction_invalidates_the_cache(self):
        text = "1.e4 e5 2.Nf3 Nc6 3.Bh5"
        before = self.pipeline.analyze(text, 0)
        self.assertFalse(before.ast.moves[-1].is_valid)

        self.pipeline.configure(ParseConfig.build(dictionary={"Bh5": "Bb5"}))
        after = self.pipeline.analyze(text, 0)

        self.assertTrue(after.ast.moves[-1].is_valid)
        self.assertFalse(after.ast.moves[-1].needs_review)

    def test_highlighting_survives_an_edit_that_pushes_the_later_games(self):
        """Digitar na partida 1 nao pode apagar o realce das partidas 2 e 3.

        Elas mudaram de lugar, mas nao de texto: as posicoes se corrigem com uma
        soma, sem reanalisar nada.
        """
        self.pipeline.analyze_all(BOOK)
        edited = BOOK.replace("1.e4 c5 2.Nf3 e6 1-0", "1.e4 c5 2.Nf3 e6 3.d4 cxd4 1-0")

        analysis = self.pipeline.analyze(edited, edited.index("c5"))

        self.assertEqual(3, len(analysis.digests), "as partidas seguintes perderam o realce")

        # Todo trecho realcado tem de cair exatamente sobre o lance que o gerou.
        self.assertEqual(
            ["1.d4", "Nf6", "2.c4", "2... g6", "3.Nc3", "e6"],
            [edited[start:end] for start, end, _kind, _variation in analysis.digests[1].spans],
        )
        self.assertEqual(
            ["1.e4", "Kf6", "2.e5+", "Kf5"],
            [edited[start:end] for start, end, _kind, _variation in analysis.digests[2].spans],
        )

    def test_summaries_report_only_what_is_known(self):
        analysis = self.pipeline.analyze(BOOK, 0)

        summaries = analysis.summaries()
        self.assertEqual(3, len(summaries))
        self.assertTrue(summaries[0].analyzed)
        self.assertEqual(4, summaries[0].move_count)
        self.assertFalse(summaries[1].analyzed)


class BookExportTests(unittest.TestCase):
    def setUp(self):
        self.pipeline = ParsePipeline(ParseConfig.build())

    def _read_all(self, pgn_text: str) -> list[chess.pgn.Game]:
        stream = io.StringIO(pgn_text)
        games = []
        while (game := chess.pgn.read_game(stream)) is not None:
            games.append(game)
        return games

    def test_the_whole_book_goes_into_one_file(self):
        analyses = self.pipeline.analyze_all(BOOK)

        pgn_text, report = build_book_pgn(build_games_for_export(analyses))

        self.assertTrue(report.ok, report.summary())
        self.assertEqual(3, report.games)

        games = self._read_all(pgn_text)
        self.assertEqual(3, len(games))
        self.assertEqual(["Smyslov", "Botvinnik", "?"], [game.headers["White"] for game in games])
        self.assertEqual([], [error for game in games for error in game.errors])

    def test_a_fragment_keeps_its_fen_and_setup(self):
        analyses = self.pipeline.analyze_all(BOOK)

        pgn_text, _report = build_book_pgn(build_games_for_export(analyses))

        fragment = self._read_all(pgn_text)[2]
        self.assertEqual("1", fragment.headers["SetUp"])
        self.assertEqual("8/8/8/4k3/8/8/4P3/4K3 w - - 0 1", fragment.headers["FEN"])
        self.assertEqual(["e4", "Kf6", "e5+", "Kf5"], [node.san() for node in fragment.mainline()])

    def test_a_game_that_does_not_check_out_is_reported(self):
        """Um lance perdido numa partida nao pode passar em silencio pelo lote."""
        analyses = self.pipeline.analyze_all(f"{GAME_ONE}\n=== Partida 2 ===\n\n1.e4 e5 2.Nf3 Xf6z\n")

        _pgn_text, report = build_book_pgn(build_games_for_export(analyses))

        self.assertFalse(report.ok)
        self.assertEqual([1], [index for index, _game_report in report.failed_games])
        self.assertIn("não conferem", report.summary())

    def test_file_names_are_readable_and_sortable(self):
        self.assertEqual(
            "01_Smyslov-Rudakovsky.pgn",
            game_file_name(0, {"White": "Smyslov", "Black": "Rudakovsky"}),
        )
        self.assertEqual("03_meu_livro.pgn", game_file_name(2, {}, "meu livro"))
        self.assertEqual("10_Estudo_de_final.pgn", game_file_name(9, {"Event": "Estudo de final"}))


class AsyncParserTests(unittest.TestCase):
    def setUp(self):
        self.parser = AsyncParser(ParseConfig.build())
        self.addCleanup(self.parser.shutdown)
        self.received = []
        self.parser.analysis_ready_signal.connect(self.received.append)

    def test_the_debounce_grows_with_the_document(self):
        self.assertEqual(AsyncParser.FAST_DEBOUNCE_MS, self.parser.debounce_interval("1.e4 e5"))
        self.assertEqual(AsyncParser.SLOW_DEBOUNCE_MS, self.parser.debounce_interval("x" * 40_000))

    def test_pending_requests_collapse_into_the_newest(self):
        self.parser.schedule("1.e4 e5", 0)
        self.parser.schedule("1.e4 e5 2.Nf3 Nc6", 0)
        QTest.qWait(700)

        self.assertEqual(1, len(self.received), "o pedido antigo devia ter sido descartado")
        self.assertEqual(["e4", "e5", "Nf3", "Nc6"], [move.display_san for move in self.received[0].ast.moves])

    def test_a_synchronous_parse_cancels_the_scheduled_one(self):
        self.parser.schedule("1.e4 e5", 0)

        analysis = self.parser.parse_now("1.d4 d5", 0)
        QTest.qWait(400)

        self.assertEqual(["d4", "d5"], [move.display_san for move in analysis.ast.moves])
        self.assertEqual([], self.received)

    def test_a_book_beyond_the_digest_limit_is_not_refilled_forever(self):
        # Com mais partidas que DIGEST_LIMIT o preenchimento expulsa os proprios
        # resumos, nunca completa, e cada resultado pedia outro preenchimento.
        book = "\n\n".join(f'[Event "g{n}"]\n\n1. e4 e5 2. Nf3 {n} *' for n in range(8))
        with mock.patch.object(ParsePipeline, "DIGEST_LIMIT", 5):
            self.parser.parse_now(book, 0)
            QTest.qWait(600)

            self.assertLessEqual(len(self.received), 1)
            self.assertFalse(self.parser.busy)

    def test_shutdown_is_safe_to_call_twice(self):
        self.parser.schedule("1.e4 e5", 0)
        QTest.qWait(400)

        self.parser.shutdown()
        self.parser.shutdown()


class OtherExportFormatsTests(unittest.TestCase):
    """Fase 6: as saidas que nao sao PGN (SPEC 5.5)."""

    BOOK = (
        '[Event "Torneio"]\n[White "Smyslov"]\n[Black "Rudakovsky"]\n\n'
        "1.e4 c5 {Siciliana} 2.Nf3 e6 (2... d6 3.d4) 3.Cc3 1-0\n"
    )

    def _games(self):
        pipeline = ParsePipeline(ParseConfig.build(locale="pt"))
        return build_games_for_export(pipeline.analyze_all(self.BOOK))

    def test_the_structural_json_keeps_what_the_pgn_throws_away(self):
        payload = json.loads(build_structural_json(self._games()))

        self.assertEqual("pgn-live-editor/structural", payload["format"])
        game = payload["games"][0]
        self.assertEqual("Smyslov", game["headers"]["White"])
        self.assertEqual("1-0", game["result"])

        # O span no texto bruto e a confianca sao justamente o que o PGN perde.
        first = game["moves"][0]
        self.assertEqual("e4", first["san"])
        self.assertEqual(2, len(first["span"]))
        self.assertEqual(self.BOOK[first["span"][0] : first["span"][1]], "e4")
        self.assertIn("confidence", first)

    def test_a_corrected_move_records_what_was_read(self):
        payload = json.loads(build_structural_json(self._games()))
        moves = payload["games"][0]["moves"]

        corrected = [move for move in moves if "read_as" in move]
        self.assertEqual(["Cc3"], [move["read_as"] for move in corrected])
        self.assertEqual(["Nc3"], [move["san"] for move in corrected])

    def test_the_variation_is_nested_in_the_json(self):
        payload = json.loads(build_structural_json(self._games()))
        moves = payload["games"][0]["moves"]

        with_variation = [move for move in moves if move.get("variations")]
        self.assertEqual(1, len(with_variation))
        self.assertEqual("d6", with_variation[0]["variations"][0][0]["san"])

    def test_the_json_is_valid_even_with_no_games(self):
        payload = json.loads(build_structural_json([]))
        self.assertEqual([], payload["games"])

    def test_the_normalized_text_is_for_reading_beside_the_book(self):
        text = build_normalized_text(self._games())

        self.assertIn("# 1. Smyslov - Rudakovsky", text)
        self.assertIn("1. e4 c5", text)
        # Sem chaves, sem parenteses: e para passar o olho, nao para importar.
        self.assertNotIn("{", text)
        self.assertNotIn("(", text)
        self.assertTrue(text.rstrip().endswith("1-0"))

    def test_the_normalized_text_breaks_every_four_white_moves(self):
        long_game = "1.e4 e5 2.Nf3 Nc6 3.Bb5 a6 4.Ba4 Nf6 5.O-O Be7 6.Re1 b5 7.Bb3 d6 8.c3 O-O 9.h3"
        pipeline = ParsePipeline(ParseConfig.build(locale="pt"))
        games = build_games_for_export(pipeline.analyze_all(long_game))

        lines = [line for line in build_normalized_text(games).splitlines() if line and not line.startswith("#")]

        self.assertEqual(
            ["1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6", "5. O-O Be7 6. Re1 b5 7. Bb3 d6 8. c3 O-O", "9. h3"],
            lines,
        )


class _Row(NamedTuple):
    """O que uma linha da lista mostra, como o usuario a ve."""

    text: str
    tool_tip: str
    checked: bool
    bold: bool
    foreground: object
    index: int


def _rows_of(panel: GamesPanel) -> list[_Row]:
    rows = []
    for row in range(panel.list_widget.count()):
        item = panel.list_widget.item(row)
        rows.append(
            _Row(
                text=item.text(),
                tool_tip=item.toolTip(),
                checked=item.checkState() == Qt.CheckState.Checked,
                bold=item.font().weight() == QFont.Weight.Bold,
                foreground=item.data(Qt.ItemDataRole.ForegroundRole),
                index=item.data(Qt.ItemDataRole.UserRole),
            )
        )
    return rows


class GamesPanelScaleTests(unittest.TestCase):
    """A lista de partidas de um livro grande (R-401).

    O preenchimento em segundo plano chega em lote: uma unica chegada pode
    trazer o resumo de milhares de partidas de uma vez, e a lista tem de
    absorver isso sem travar a volta do laco de eventos em que ela chega.
    """

    ROWS = 607

    def setUp(self):
        self.panel = GamesPanel()
        self.addCleanup(self.panel.deleteLater)

    def _summaries(self, analyzed: bool) -> list[SegmentSummary]:
        return [
            SegmentSummary(index=index, title=f"Partida {index + 1}", analyzed=analyzed, move_count=32)
            for index in range(self.ROWS)
        ]

    def _rows_with_counts(self) -> int:
        return sum("32 lances" in self.panel.list_widget.item(row).text() for row in range(self.ROWS))

    def test_every_row_ends_up_showing_its_counts(self):
        self.panel.set_summaries(self._summaries(analyzed=False))
        self.panel.set_summaries(self._summaries(analyzed=True))

        QTest.qWait(300)

        self.assertEqual(self.ROWS, self._rows_with_counts())

    def test_the_active_game_stays_selected_while_the_rest_of_the_list_fills_in(self):
        self.panel.set_summaries(self._summaries(analyzed=False), active_index=self.ROWS - 1)

        self.panel.set_summaries(self._summaries(analyzed=True), active_index=self.ROWS - 1)
        QTest.qWait(300)

        self.assertEqual(self.ROWS - 1, self.panel.list_widget.currentRow())

    def _walk_through_the_steps(self, panel: GamesPanel) -> list[SegmentSummary]:
        """Resumos chegando, uma partida concluida, o cursor mudando, um titulo reescrito."""
        for index, analyzed in enumerate((False, True)):
            panel.set_summaries(self._summaries(analyzed), active_index=index)
            panel.set_completed({index, self.ROWS - 1})
        final = self._summaries(analyzed=True)
        final[2] = replace(final[2], error_count=3)
        final[3] = replace(final[3], warning_count=1)
        final[4] = replace(final[4], title="Partida 5 (renomeada)")
        panel.set_summaries(final, active_index=1)
        panel.set_completed({1, self.ROWS - 1})
        return final

    def test_a_list_painted_step_by_step_shows_what_the_last_step_said(self):
        """A lista e repintada linha a linha, e so na parte que mudou.

        O risco dessa economia e a tela ficar devendo uma escrita e nunca mais
        saber. Cada coisa que a linha mostra e conferida aqui depois de uma
        sequencia de passos que mexe em todas elas.
        """
        final = self._walk_through_the_steps(self.panel)
        QTest.qWait(300)

        rows = _rows_of(self.panel)
        self.assertEqual("Partida 1  ·  32 lances", rows[0].text)
        self.assertEqual("Partida 3  ·  32 lances  ·  ✖ 3", rows[2].text)
        self.assertEqual("Partida 4  ·  32 lances  ·  ⚠ 1", rows[3].text)
        self.assertEqual("Partida 5 (renomeada)", rows[4].tool_tip, "a dica ficou com o titulo antigo")
        self.assertEqual([1, self.ROWS - 1], [row.index for row in rows if row.checked], "a marca de concluida")
        self.assertEqual([1], [row.index for row in rows if row.bold], "o negrito da partida do cursor")
        colours = {row.index: row.foreground.color().name() for row in rows if row.foreground is not None}
        self.assertEqual(
            {1: "#9ce1a5", 2: "#ff8c8c", self.ROWS - 1: "#9ce1a5"}, colours, "erro em vermelho, concluída em verde"
        )
        self.assertEqual([summary.title for summary in final], [row.tool_tip for row in rows])

    def test_a_list_painted_step_by_step_looks_like_a_panel_built_from_scratch(self):
        """Nenhum passo pode deixar uma linha diferente da que um painel novo mostraria."""
        final = self._walk_through_the_steps(self.panel)
        QTest.qWait(300)

        fresh = GamesPanel()
        self.addCleanup(fresh.deleteLater)
        fresh.set_completed({1, self.ROWS - 1})
        fresh.set_summaries(final, active_index=1)
        QTest.qWait(300)

        self.assertEqual(_rows_of(fresh), _rows_of(self.panel))
        self.assertEqual(fresh.lbl_progress.text(), self.panel.lbl_progress.text())


if __name__ == "__main__":
    unittest.main()
