"""C2: aspa ou contrabarra sem escape num valor de tag nao pode partir a partida.

R-806 e R-902 fecharam o lado de quem **escreve**: todo escritor deste programa
passa o valor por `escape_tag_value`. Faltava o lado de quem **le**. O texto do
editor nem sempre saiu daqui: ele vem de PDF, de arquivo editado a mao e de
arquivo de outro programa -- e `[Event "Torneio "A" de Moscou"]` e
`[Site "C:\\livros\\"]` passam pelo leitor do `python-chess` sem um erro, porque
a expressao dele e gulosa.

Aqui a linha era recusada, e o estrago nao parava na tag:

* `extract_pgn_headers` encerrava o bloco ali: a tag morria e as de baixo
  voltavam como prosa da partida;
* `game_splitter`, que decide o corte pela mesma expressao, via movetext onde
  havia cabecalho -- e a primeira tag seguinte abria **outra partida**. Uma
  partida do livro saia do arquivo exportado como duas, uma delas sem lance.

A regra agora e a de todo leitor de PGN: o valor vai ate a ultima aspa da
linha. O painel de alertas diz que o valor estava torto, e a exportacao o grava
escapado -- entao o arquivo que sai daqui volta igual.
"""

from __future__ import annotations

import io
import unittest

import _isolation  # noqa: F401
import chess.pgn

from pgn_live_editor.core.game_splitter import split_games
from pgn_live_editor.core.pgn_headers import (
    UNESCAPED_TAG_VALUE,
    extract_pgn_headers,
    validate_headers,
)
from pgn_live_editor.services.export_service import build_book_pgn
from pgn_live_editor.services.parse_worker import ParsePipeline, build_games_for_export

GAME = (
    '[Event "Torneio de Moscou"]\n'
    '[Site "Moscou"]\n'
    '[Date "1945.??.??"]\n'
    '[Round "7"]\n'
    '[White "Smyslov"]\n'
    '[Black "Rudakovsky"]\n'
    '[Result "1-0"]\n'
    "\n"
    "1. e4 e5 2. Nf3 Nc6 1-0\n"
)

#: Apelido entre aspas, como o livro o imprime, sem o escape que o padrao pede.
QUOTED = GAME.replace('[White "Smyslov"]', '[White "Smyslov "o Mago""]')
#: Contrabarra no fim do valor: e ela que leva embora a aspa de fechamento.
BACKSLASHED = GAME.replace('[Site "Moscou"]', '[Site "C:\\livros\\"]')
#: O mesmo apelido, escrito como o padrao manda. Nada aqui pode mudar.
ESCAPED = GAME.replace('[White "Smyslov"]', '[White "Smyslov \\"o Mago\\""]')

TAGS = ("Event", "Site", "Date", "Round", "White", "Black", "Result")


def exported(raw_text: str) -> str:
    """O PGN que a exportacao de livro grava para este documento."""
    analyses = ParsePipeline().analyze_all(raw_text)
    pgn_text, _report = build_book_pgn(build_games_for_export(analyses))
    return pgn_text


def games_in(pgn_text: str) -> list[chess.pgn.Game]:
    stream = io.StringIO(pgn_text)
    games: list[chess.pgn.Game] = []
    while (game := chess.pgn.read_game(stream)) is not None:
        games.append(game)
    return games


class ReadingAnUnescapedValueTests(unittest.TestCase):
    def test_a_quote_without_escape_keeps_every_tag_of_the_block(self):
        headers, body, _consumed = extract_pgn_headers(QUOTED)

        self.assertEqual('Smyslov "o Mago"', headers.get("White"))
        # Antes o bloco morria no `White`: `Black` e `Result` voltavam como prosa.
        self.assertEqual(TAGS, tuple(headers))
        self.assertNotIn("[Black", body)

    def test_a_trailing_backslash_keeps_every_tag_of_the_block(self):
        headers, _body, _consumed = extract_pgn_headers(BACKSLASHED)

        self.assertEqual("C:\\livros\\", headers.get("Site"))
        self.assertEqual(TAGS, tuple(headers))

    def test_an_escaped_value_is_read_exactly_as_before(self):
        headers, _body, _consumed = extract_pgn_headers(ESCAPED)

        self.assertEqual('Smyslov "o Mago"', headers.get("White"))
        self.assertEqual(TAGS, tuple(headers))


class OneGameStaysOneGameTests(unittest.TestCase):
    """O corte de partidas sai da mesma expressao: recusar a linha partia o livro."""

    def test_the_document_is_still_a_single_game(self):
        for label, raw_text in (("aspa", QUOTED), ("contrabarra", BACKSLASHED)):
            with self.subTest(label):
                self.assertEqual(1, len(split_games(raw_text)))

    def test_the_exported_file_is_still_a_single_game(self):
        for label, raw_text in (("aspa", QUOTED), ("contrabarra", BACKSLASHED)):
            with self.subTest(label):
                games = games_in(exported(raw_text))

                # Antes saiam duas: a primeira sem lance nenhum, a segunda com o
                # `[Event]` padrao no lugar do nome do torneio.
                self.assertEqual(1, len(games))
                self.assertEqual([], games[0].errors)
                self.assertEqual(4, len(list(games[0].mainline_moves())))

    def test_the_value_survives_the_export_and_comes_back_whole(self):
        pgn_text = exported(QUOTED)

        self.assertIn('[White "Smyslov \\"o Mago\\""]', pgn_text)
        headers, _body, _consumed = extract_pgn_headers(pgn_text)
        self.assertEqual('Smyslov "o Mago"', headers.get("White"))
        self.assertEqual("Torneio de Moscou", headers.get("Event"))

    def test_the_exported_path_of_a_backslashed_value_comes_back_whole(self):
        pgn_text = exported(BACKSLASHED)

        headers, _body, _consumed = extract_pgn_headers(pgn_text)
        self.assertEqual("C:\\livros\\", headers.get("Site"))
        self.assertEqual("Rudakovsky", headers.get("Black"))


class TheReaderSaysWhatItToleratedTests(unittest.TestCase):
    """Ler nao e aprovar: o painel de alertas conta o que estava torto."""

    def warnings(self, raw_text: str) -> list:
        headers, _body, _consumed = extract_pgn_headers(raw_text)
        return [issue for issue in validate_headers(headers, raw_text) if issue.code == UNESCAPED_TAG_VALUE]

    def test_the_unescaped_line_is_reported_where_it_is(self):
        issues = self.warnings(QUOTED)

        self.assertEqual(1, len(issues))
        self.assertEqual("warning", issues[0].severity)
        self.assertIn("[White]", issues[0].message)
        self.assertEqual('[White "Smyslov "o Mago""]', QUOTED[issues[0].raw_start : issues[0].raw_end])

    def test_a_trailing_backslash_is_reported_too(self):
        issues = self.warnings(BACKSLASHED)

        self.assertEqual(1, len(issues))
        self.assertIn("[Site]", issues[0].message)

    def test_a_well_written_block_is_not_reported(self):
        self.assertEqual([], self.warnings(GAME))
        self.assertEqual([], self.warnings(ESCAPED))
        # A marca de ordem de byte nao e aspa sem escape: a linha e lida, e
        # nao ha nada a tolerar nela.
        self.assertEqual([], self.warnings("\ufeff" + GAME))

    def test_a_tag_line_in_the_movetext_is_not_reported(self):
        """O aviso e do bloco de cabecalhos; prosa com colchete nao e cabecalho."""
        raw_text = GAME.replace("1. e4 e5", '1. e4 {veja [Nota "a"b"]} e5')

        self.assertEqual([], self.warnings(raw_text))


class BomBeforeTheFirstTagTests(unittest.TestCase):
    """O mesmo estrago do C2, por outra causa: a marca de ordem de byte.

    `\\ufeff` nao e espaco para o `str.strip()` do Python, entao
    `\\ufeff[Event "..."]` deixava de ser linha de cabecalho -- e o estrago era
    o do C2 inteiro: o bloco da primeira partida morria e a tag seguinte abria
    outra partida. Quem grava `.pgn` em UTF-8 no Windows poe essa marca, e PGN
    concatenado a mao a traz no meio do arquivo.
    """

    def test_every_tag_of_the_block_survives_the_mark(self):
        headers, body, _consumed = extract_pgn_headers("\ufeff" + GAME)

        self.assertEqual("Torneio de Moscou", headers.get("Event"))
        self.assertEqual(TAGS, tuple(headers))
        self.assertNotIn("[Site", body)

    def test_the_document_is_still_a_single_game(self):
        self.assertEqual(1, len(split_games("\ufeff" + GAME)))

    def test_the_exported_file_is_still_one_game_with_its_own_event(self):
        games = games_in(exported("\ufeff" + GAME))

        # Antes saiam duas: a primeira so com a linha do `[Event]` como prosa,
        # a segunda com o `[Event]` padrao da exportacao no lugar do torneio.
        self.assertEqual(1, len(games))
        self.assertEqual("Torneio de Moscou", games[0].headers.get("Event"))
        self.assertEqual(4, len(list(games[0].mainline_moves())))


if __name__ == "__main__":
    unittest.main()
