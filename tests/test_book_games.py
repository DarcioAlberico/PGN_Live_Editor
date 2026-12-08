"""Onde comeca e onde acaba cada partida do livro (`core/book_games.py`).

Os casos sao as quatro formas medidas nos livros do teste de dezembro --
`Game # 9` com Elo e ECO, `GAME 3` sem nenhum dos dois, `Partida 7` com hifen
comum e virgula antes do ano, `FINAL 4` com titulo e sem jogadores --, mas com
nomes e frases inventados: o texto dos livros nao entra no repositorio.

O que cada teste confere e o que o usuario ve: o texto convertido, os segmentos
que `game_splitter` acha nele, os cabecalhos de cada um e o resultado que o
parser le como termino da partida.
"""

from __future__ import annotations

import unittest

import _isolation  # noqa: F401

from pgn_live_editor.core.book_import import BookImportOptions, convert_book_text
from pgn_live_editor.core.game_splitter import split_games
from pgn_live_editor.core.normalizer import LiveTextNormalizer
from pgn_live_editor.core.parser import TolerantParser
from pgn_live_editor.core.tokenizer import PGNTokenizer


def segments(page: str, locale: str = "en"):
    return split_games(convert_book_text(page, BookImportOptions(locale=locale)).text)


def result_of(body: str, locale: str = "en") -> str | None:
    normalized = LiveTextNormalizer(locale=locale).normalize_with_mapping(body)
    return TolerantParser(locale=locale).parse(PGNTokenizer().tokenize(normalized)).result


class TitleOpensAGameTests(unittest.TestCase):
    def test_the_title_line_and_the_two_lines_under_it_become_the_headers(self):
        """`Game # 9` com Elo e ECO: a forma do livro de partidas comentadas."""
        page = "Game # 9\nT.Vendrell (2480) – M.Quaresma (2550) C00\nPtuj zonal 1995\n1.e4 e6 2.Nc3 d5\n"
        segment = segments(page)[0]
        self.assertEqual(
            {
                "Event": "Ptuj zonal",
                "Date": "1995.??.??",
                "White": "T.Vendrell",
                "Black": "M.Quaresma",
                "WhiteElo": "2480",
                "BlackElo": "2550",
                "ECO": "C00",
            },
            segment.headers,
        )
        self.assertEqual("1.e4 e6 2.Nc3 d5", segment.body.strip())

    def test_the_title_keeps_the_case_the_book_printed(self):
        page = "GAME 3\nR.Keminski – E.Glauber\nStockholm 2000\n1.d4 e6 2.c4 f5\n"
        report = convert_book_text(page, BookImportOptions(locale="en"))
        self.assertIn("=== GAME 3 ===", report.text)
        self.assertEqual(1, report.stats["games"])

    def test_a_line_without_elo_or_eco_fills_only_what_it_says(self):
        """Nada de inventado: sem Elo e sem ECO, as tags nao existem."""
        headers = segments("GAME 3\nR.Keminski – E.Glauber\nStockholm 2000\n1.d4 e6\n")[0].headers
        self.assertEqual(
            {"Event": "Stockholm", "Date": "2000.??.??", "White": "R.Keminski", "Black": "E.Glauber"},
            headers,
        )

    def test_the_portuguese_form_reads_the_plain_hyphen_and_the_comma_before_the_year(self):
        page = "Partida 7\nA.Varandas - P.Negreiros\nVilnius, 1912\nDefesa inventada\n1.e4 e5\n"
        headers = segments(page, locale="pt")[0].headers
        self.assertEqual("A.Varandas", headers["White"])
        self.assertEqual("P.Negreiros", headers["Black"])
        self.assertEqual("Vilnius", headers["Event"])
        self.assertEqual("1912.??.??", headers["Date"])

    def test_the_lowercase_particle_of_a_surname_stays_in_the_name(self):
        page = "GAME 1\nL.van Kooten – O.von Freymann\nAlushta 2009\n1.d4 d5\n"
        headers = segments(page)[0].headers
        self.assertEqual("L.van Kooten", headers["White"])
        self.assertEqual("O.von Freymann", headers["Black"])

    def test_a_page_marker_between_the_title_and_the_players_does_not_hide_them(self):
        """O leitor de PDF escreve `{ PDF página 129 }` e o numero impresso da pagina ali."""
        page = "GAME 9\n{ PDF página 129 }\n128\nL.Vanzeler – E.Glauber\nTuzla 2019\n1.d4 f5\n"
        segment = segments(page)[0]
        self.assertEqual("L.Vanzeler", segment.headers["White"])
        self.assertEqual("Tuzla", segment.headers["Event"])
        self.assertIn("PDF página 129", segment.body)

    def test_a_chapter_title_shaped_like_a_players_line_does_not_become_players(self):
        """`FINAL 3` e seguido do titulo do capitulo, e `Casas-chave` tem a forma
        exata de uma linha de jogadores -- o que falta nele e maiuscula dos dois
        lados do travessao."""
        segment = segments("FINAL 3\nCasas-chave\n1.Kd5 Kf7\n", locale="pt")[0]
        self.assertEqual({"Event": "FINAL 3"}, segment.headers)
        self.assertIn("Casas-chave", segment.body)

    def test_a_title_without_players_still_opens_and_names_the_game(self):
        page = "1.e4 e5 2.Nf3\nFINAL 4\nO peão da torre\n1.Kd5 Kf7 2.Kd6\n"
        found = segments(page, locale="pt")
        self.assertEqual(2, len(found))
        self.assertEqual({"Event": "FINAL 4"}, found[1].headers)
        self.assertIn("{O peão da torre}", found[1].body)

    def test_turning_the_option_off_leaves_the_page_as_it_was(self):
        page = "Game # 9\nT.Vendrell (2480) – M.Quaresma (2550) C00\nPtuj zonal 1995\n1.e4 e6\n"
        report = convert_book_text(page, BookImportOptions(locale="en", exercises_to_games=False))
        self.assertEqual(0, report.stats["games"])
        self.assertNotIn("[White", report.text)
        self.assertEqual(1, len(split_games(report.text)))


class ResultClosesAGameTests(unittest.TestCase):
    def test_a_result_alone_on_its_line_ends_the_game(self):
        page = "GAME 3\nR.Keminski – E.Glauber\nStockholm 2000\n1.d4 e6 2.c4 f5\n1–0\nC2) 4.f3!?\n"
        found = segments(page)
        self.assertEqual(2, len(found))
        self.assertEqual("1-0", result_of(found[0].body))
        self.assertIn("4.f3", found[1].body)
        self.assertNotIn("4.f3", found[0].body)

    def test_a_result_that_closes_a_line_of_moves_ends_the_game(self):
        """`90.Kg8 1-0.` -- com o ponto final que o livro em portugues cola nele."""
        page = "1.Kd5 Kf7 2.Kd6 Kf8 3.e6 Ke8 4.e7 1-0.\nEssa posição aparece em muitos manuais.\n"
        found = segments(page, locale="pt")
        self.assertEqual(2, len(found))
        self.assertEqual("1-0", result_of(found[0].body))
        self.assertIn("manuais", found[1].body)

    def test_the_half_point_glyph_of_the_printed_page_counts_as_a_result(self):
        """O `½` so vira `1/2` em `_repair_glyphs`, depois desta leitura."""
        page = "1.d4 d5 2.c4 e6 3.Nc3 ½–½\nOutra ideia aqui.\n"
        found = segments(page)
        self.assertEqual(2, len(found))
        self.assertEqual("1/2-1/2", result_of(found[0].body))

    def test_a_result_quoted_in_the_middle_of_a_sentence_ends_nothing(self):
        """`and draw agreed, ½–½, Vendrell-Quaresma, 1981` e partida citada."""
        page = "1.d4 d5 2.c4 e6\nAfter this and draw agreed, ½–½, Vendrell-Quaresma, 1981, the line is fine.\n"
        report = convert_book_text(page, BookImportOptions(locale="en"))
        self.assertEqual(0, report.stats["results"])
        self.assertEqual(1, len(split_games(report.text)))

    def test_a_result_on_the_last_line_leaves_no_empty_game_behind(self):
        """Fim do texto ja fecha a partida: o separador ali so custaria um
        segmento sem lance, sem resultado e sem cabecalho na lista de partidas."""
        report = convert_book_text("1.d4 d5 2.c4 e6 3.Nc3 1-0\n")
        self.assertEqual(0, report.stats["results"])
        self.assertEqual(1, len(split_games(report.text)))


class CountingTests(unittest.TestCase):
    def test_the_report_counts_each_rule_separately(self):
        page = (
            "GAME 1\nR.Keminski – E.Glauber\nStockholm 2000\n1.d4 e6\n1–0\n"
            "GAME 2\nA.Varandas – P.Negreiros\nTuzla 2019\n1.e4 e5\n0–1\n"
            "Fim do capítulo.\n"
        )
        report = convert_book_text(page, BookImportOptions(locale="en"))
        self.assertEqual(2, report.stats["games"])
        self.assertEqual(2, report.stats["results"])
        self.assertIn("2 partida(s) abertas pelo título", report.summary())
        self.assertIn("2 partida(s) encerradas pelo resultado", report.summary())

    def test_a_title_without_a_players_line_is_reported_once_for_the_document(self):
        page = "FINAL 1\nA regra do quadrado\n1.Kd5 Kf7\nFINAL 2\nO peão na sexta\n1.Kb6 Kd7\n"
        report = convert_book_text(page, BookImportOptions(locale="pt"))
        notes = [note for note in report.notes if "linha de jogadores" in note]
        self.assertEqual(1, len(notes))
        self.assertIn("2 partida(s)", notes[0])


if __name__ == "__main__":
    unittest.main()
