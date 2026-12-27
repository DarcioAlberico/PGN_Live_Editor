"""A linha de comando (Fase 78): os quatro comandos pelo mesmo caminho da janela.

Texto e partidas inventados; nada de livro de verdade. O que se confere aqui e o que a
linha de comando acrescenta: de onde vem a configuracao, onde cai cada alerta no texto,
o codigo de saida, o formato da saida e o processo filho do PDF.
"""

from __future__ import annotations

import errno
import io
import json
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401
import chess.pgn

from pgn_live_editor import cli
from pgn_live_editor.cli import reading
from pgn_live_editor.core.issues import (
    ACTION_ACCEPT,
    ACTION_IGNORE,
    MOVE_NUMBER_MISMATCH,
    SUSPECT_BLUNDER,
    Candidate,
    Issue,
)
from pgn_live_editor.core.recognition_record import ReviewAction, build_recognition_records, reconcile_with_orphans
from pgn_live_editor.services import engine_service
from pgn_live_editor.services.engine_service import EngineUnavailable, ScanReport
from pgn_live_editor.services.project_service import Project, load_project, save_project

REPO_ROOT = Path(__file__).resolve().parents[1]

#: Duas partidas; o lance torto da segunda esta na linha 8, coluna 7.
TWO_GAMES = '[Event "A"]\n\n1. e4 e5 2. Nf3 Nc6 1-0\n\n[Event "B"]\n\n1. d4 d5\n2. c4 Qz7 3. e3 1-0\n'
CLEAN_GAME = '[Event "A"]\n\n1. e4 e5 2. Nf3 Nc6 1-0\n'
#: O livro diz `Bc4`, e a partida leva `Bb5`: so ele deixa `a6` e `Bxc6` legais.
DEDUCED_GAME = "1. e4 e5 2. Nf3 Nc6 3. Bc4 a6 4. Bxc6 dxc6\n"
BOOK_TEXT = "Capitulo 1\n\nDepois de 1.e4 e5 2.Nf3 Nc6 3.Bb5 a6 as brancas jogam 4.Ba4 Nf6 5.O-O com jogo normal.\n"
#: `P4C` pode ser `b4` ou `g4`; so `b4` deixa o `BXP` seguinte legal.
TIED_DESCRIPTIVE = "1. P4R P4R 2. C3BR C3BR 3. P4C BXP\n"
#: Notacao em portugues: so le sem erro com o idioma `pt`.
PORTUGUESE = "1. e4 e5 2. Cf3 Cc6 3. Bb5 a6 1-0\n"


def run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = cli.main(list(argv), out=out, err=err)
    return code, out.getvalue(), err.getvalue()


def mainline(pgn_path: Path) -> list[str]:
    with pgn_path.open(encoding="utf-8") as handle:
        game = chess.pgn.read_game(handle)
    assert game is not None
    board = game.board()
    sans = []
    for move in game.mainline_moves():
        sans.append(board.san(move))
        board.push(move)
    return sans


class TempDirTest(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory(prefix="pgn-cli-")
        self.addCleanup(self._dir.cleanup)
        self.dir = Path(self._dir.name)

    def write(self, name: str, text: str) -> Path:
        path = self.dir / name
        path.write_text(text, encoding="utf-8")
        return path

    def project(self, name: str, text: str, locale: str) -> Path:
        project = Project(raw_text=text)
        project.meta.notation_locale = locale
        return save_project(project, self.dir / name)


class DispatchTests(unittest.TestCase):
    def test_commands_and_help_go_to_the_command_line(self):
        for argv in (["converter", "x"], ["verificar"], ["exportar"], ["motor"], ["cabecalhos"], ["--ajuda"], ["-h"]):
            self.assertTrue(cli.is_cli_call(argv), argv)

    def test_only_no_argument_or_an_existing_file_opens_the_window(self):
        for argv in ([], [__file__], ["--worker", "full-pdf"], ["--diagnostico", "x.txt"]):
            self.assertFalse(cli.is_cli_call(argv), argv)

    def test_an_unknown_argument_goes_to_the_command_line(self):
        for argv in (["--version"], ["verifica", "x.plez"], ["Converter"], ["--jsno"], ["nao-existe.pgn"]):
            self.assertTrue(cli.is_cli_call(argv), argv)

    def test_a_mistyped_command_is_a_usage_error(self):
        code, _out, err = run("verifica", "x.plez")

        self.assertEqual(cli.EXIT_USAGE, code)
        self.assertIn("verificar", err)

    def test_version_prints_the_one_in_pyproject(self):
        with (REPO_ROOT / "pyproject.toml").open("rb") as handle:
            declared = tomllib.load(handle)["project"]["version"]

        with mock.patch.object(sys, "stdout", io.StringIO()) as out:
            code = cli.main(["--version"], out=io.StringIO(), err=io.StringIO())

        self.assertEqual((0, f"pgn-live-editor {declared}"), (code, out.getvalue().strip()))

    def test_help_lists_the_four_commands_and_exits_zero(self):
        buffer = io.StringIO()
        with mock.patch.object(sys, "stdout", buffer):
            code = cli.main(["--ajuda"], out=io.StringIO(), err=io.StringIO())
        self.assertEqual(0, code)
        for command in cli.COMMANDS:
            self.assertIn(command, buffer.getvalue())

    def test_a_bad_option_is_a_usage_error(self):
        with mock.patch.object(sys, "stderr", io.StringIO()):
            code = cli.main(["verificar"], out=io.StringIO(), err=io.StringIO())
        self.assertEqual(cli.EXIT_USAGE, code)


class VerifyTests(TempDirTest):
    def test_each_finding_points_at_its_line_and_column_in_the_whole_text(self):
        source = self.write("duas.pgn", TWO_GAMES)

        code, out, _err = run("verificar", str(source))

        self.assertEqual(cli.EXIT_PROBLEMS, code)
        first = out.splitlines()[0]
        self.assertTrue(first.startswith(f"{source}:8:7: error UNRECOGNIZED_MOVE:"), first)
        self.assertIn("[Qz7]", first)
        self.assertTrue(out.splitlines()[-1].startswith("2 partida(s)"))

    def test_json_names_the_game_and_the_candidates(self):
        source = self.write("duas.pgn", TWO_GAMES)

        code, out, _err = run("verificar", str(source), "--json")

        payload = json.loads(out)
        self.assertEqual(cli.EXIT_PROBLEMS, code)
        self.assertEqual("verificar", payload["comando"])
        problem = payload["problemas"][0]
        self.assertEqual((2, 8, 7), (problem["partida"], problem["linha"], problem["coluna"]))
        self.assertEqual(
            ("error", "UNRECOGNIZED_MOVE", "Qz7"), (problem["severidade"], problem["codigo"], problem["texto"])
        )
        self.assertIn("Qd7", problem["candidatos"])
        self.assertEqual(payload["alertas"]["error"], sum(p["severidade"] == "error" for p in payload["problemas"]))

    def test_a_move_deduced_from_the_next_moves_counts_as_a_warning_and_exits_ok(self):
        """Era nota, fora das suspeitas; aviso continua sem mudar o codigo de saida (Fase 99)."""
        source = self.write("a.txt", DEDUCED_GAME)

        code, out, _err = run("verificar", str(source), "--json")

        self.assertEqual(cli.EXIT_OK, code)
        payload = json.loads(out)
        self.assertEqual({"error": 0, "warning": 1, "info": 0}, payload["alertas"])
        self.assertEqual(
            ("AUTO_CORRECTED", "Bc4"), (payload["problemas"][0]["codigo"], payload["problemas"][0]["texto"])
        )

    def test_json_carries_what_an_agent_needs_to_act_on_the_finding(self):
        source = self.write("duas.pgn", TWO_GAMES)

        payload = json.loads(run("verificar", str(source), "--json")[1])

        first, cascade = payload["problemas"][:2]
        self.assertEqual(cli.JSON_VERSION, payload["versao"])
        # Os offsets contam os caracteres do arquivo como lido, `\r` incluido.
        self.assertEqual("Qz7", source.read_bytes().decode("utf-8")[first["inicio"] : first["fim"]])
        self.assertEqual("Qz7", first["trecho"])
        self.assertEqual(f"{first['inicio']}:{first['fim']}:UNRECOGNIZED_MOVE", first["id"])
        self.assertEqual(["aceitar", "ignorar", "comentar"], first["acoes"])
        suggestion = first["sugestoes"][0]
        self.assertEqual(("Qd7", "Qd7", "levenshtein"), (suggestion["lance"], suggestion["texto"], suggestion["fonte"]))
        self.assertTrue(0 < suggestion["confianca"] <= 1)
        self.assertEqual("rnbqkbnr/ppp1pppp/8/3p4/2PP4/8/PP2PPPP/RNBQKBNR b KQkq - 0 2", first["fen"])
        self.assertIn("dxc4", first["legais"])
        self.assertFalse(first["cascata"])
        self.assertEqual(
            ("e3", True, None, None), (cascade["trecho"], cascade["cascata"], cascade["fen"], cascade["legais"])
        )

    def test_the_excerpt_is_the_text_as_written_even_when_the_reading_normalizes_it(self):
        source = self.write("mate.pgn", '[Event "A"]\n\n1. e4 e5 2. Nf3 Qz7++ 1-0\n')

        problem = json.loads(run("verificar", str(source), "--idioma", "en", "--json")[1])["problemas"][0]

        self.assertEqual(("Qz7#", "Qz7++"), (problem["texto"], problem["trecho"]))

    def test_with_json_a_usage_error_also_comes_out_as_an_object(self):
        code, out, err = run("verificar", str(self.dir / "nao-existe.txt"), "--json")

        payload = json.loads(out)
        self.assertEqual(cli.EXIT_USAGE, code)
        self.assertEqual((cli.JSON_VERSION, "verificar", False), (payload["versao"], payload["comando"], payload["ok"]))
        self.assertIn("Arquivo não encontrado", payload["erro"])
        self.assertIn("Arquivo não encontrado", err)

    def test_the_chosen_game_and_no_cascade_narrow_the_list(self):
        source = self.write("duas.pgn", TWO_GAMES)

        _code, second, _err = run("verificar", str(source), "--partida", "2", "--json")
        code, first, _err = run("verificar", str(source), "--partida", "1", "--json")
        _code, roots, _err = run("verificar", str(source), "--sem-cascata", "--json")

        self.assertEqual(
            (1, ["Qz7", "e3"]), (json.loads(second)["partidas"], [p["texto"] for p in json.loads(second)["problemas"]])
        )
        self.assertEqual((cli.EXIT_OK, []), (code, json.loads(first)["problemas"]))
        self.assertEqual(["Qz7"], [p["texto"] for p in json.loads(roots)["problemas"]])

    def test_a_clean_game_exits_zero(self):
        code, out, _err = run("verificar", str(self.write("limpa.pgn", CLEAN_GAME)))

        self.assertEqual(cli.EXIT_OK, code)
        self.assertEqual(["1 partida(s), 4 lance(s): 0 erro(s), 0 aviso(s), 0 nota(s)"], out.splitlines())

    def test_only_errors_leaves_warnings_out(self):
        source = self.write("pt.txt", PORTUGUESE)

        _code, everything, _err = run("verificar", str(source), "--idioma", "en", "--json")
        _code, errors, _err = run("verificar", str(source), "--idioma", "en", "--json", "--so-erros")

        severities = {p["severidade"] for p in json.loads(everything)["problemas"]}
        self.assertIn("warning", severities, "o texto de teste precisa ter um aviso para o filtro tirar")
        self.assertEqual({"error"}, {p["severidade"] for p in json.loads(errors)["problemas"]})

    def test_auto_detects_the_notation_and_an_explicit_language_wins(self):
        source = self.write("pt.txt", PORTUGUESE)

        auto, _out, _err = run("verificar", str(source))
        forced, _out, _err = run("verificar", str(source), "--idioma", "en")

        self.assertEqual((cli.EXIT_OK, cli.EXIT_PROBLEMS), (auto, forced))

    def test_a_project_is_read_in_its_own_language(self):
        portuguese = self.project("pt.plez", PORTUGUESE, "pt")
        english = self.project("en.plez", PORTUGUESE, "en")

        self.assertEqual(cli.EXIT_OK, run("verificar", str(portuguese))[0])
        self.assertEqual(cli.EXIT_PROBLEMS, run("verificar", str(english))[0], "o projeto em ingles nao le Cf3")
        self.assertEqual(cli.EXIT_OK, run("verificar", str(english), "--idioma", "pt")[0])

    def test_a_missing_file_is_a_usage_error(self):
        code, out, err = run("verificar", str(self.dir / "nao-existe.txt"))

        self.assertEqual((cli.EXIT_USAGE, ""), (code, out))
        self.assertIn("Arquivo não encontrado", err)


class BrokenInputTests(TempDirTest):
    """Entrada estragada e erro de uso (saida 2), nunca traceback nem "achei erro" (saida 1)."""

    def test_an_invalid_project_is_a_usage_error(self):
        source = self.write("lixo.plez", "lixo")

        for command in ("verificar", "exportar", "converter", "motor", "consertar"):
            with self.subTest(command=command):
                code, out, err = run(command, str(source), "--json")

                self.assertEqual(cli.EXIT_USAGE, code)
                self.assertIn("Projeto inválido", err)
                self.assertFalse(json.loads(out)["ok"])

    def test_pages_that_are_not_utf8_are_a_usage_error(self):
        source = self.dir / "paginas.jsonl"
        source.write_bytes(b"caf\xe9\n")

        code, _out, err = run("verificar", str(source))

        self.assertEqual(cli.EXIT_USAGE, code)
        self.assertIn("erro:", err)


class NumberOptionTests(unittest.TestCase):
    """Numero fora da faixa e recusado na leitura dos argumentos, antes de qualquer trabalho."""

    def parse(self, *argv: str) -> int | None:
        with mock.patch.object(sys, "stderr", io.StringIO()):
            try:
                cli.build_parser().parse_args(list(argv))
            except cli.UsageError:
                return cli.EXIT_USAGE
        return None

    def test_a_negative_limit_is_refused(self):
        self.assertEqual(cli.EXIT_USAGE, self.parse("consertar", "x", "--limite", "-1"))
        self.assertIsNone(self.parse("consertar", "x", "--limite", "0"))

    def test_the_engine_numbers_have_a_floor(self):
        for option, refused, accepted in (
            ("--tempo", "0", "1"),
            ("--limiar", "-5", "1"),
            ("--profundidade", "-1", "0"),
        ):
            with self.subTest(option=option):
                self.assertEqual(cli.EXIT_USAGE, self.parse("motor", "x", option, refused))
                self.assertIsNone(self.parse("motor", "x", option, accepted))


class UsageMessageTests(unittest.TestCase):
    """O erro de argumento sai em portugues, com o uso do comando e, com `--json`, como objeto."""

    def test_the_usage_shown_is_the_one_of_the_command(self):
        cases = (
            (["verificar"], "faltam argumentos obrigatórios: entrada"),
            (["verificar", "x", "--bogus"], "argumentos não reconhecidos: --bogus"),
            (["verificar", "x", "--idioma", "ru"], "argumento --idioma: opção inválida: 'ru' (escolha entre"),
            (["verificar", "x", "--partida", "a"], "argumento --partida: pede um número inteiro: 'a'"),
            (["verificar", "x", "--partida"], "argumento --partida: pede um valor"),
        )
        for argv, message in cases:
            with self.subTest(argv=argv):
                code, out, err = run(*argv)

                self.assertEqual((cli.EXIT_USAGE, ""), (code, out))
                self.assertTrue(err.startswith("usage: pgn-live-editor verificar"), err)
                self.assertIn(f"erro: {message}", err)

    def test_with_json_it_also_comes_out_as_an_object(self):
        code, out, _err = run("verificar", "x", "--bogus", "--json")

        payload = json.loads(out)
        self.assertEqual(cli.EXIT_USAGE, code)
        self.assertEqual(("verificar", False), (payload["comando"], payload["ok"]))
        self.assertIn("--bogus", payload["erro"])


class HelpAndStandardInputTests(unittest.TestCase):
    def test_ajuda_with_a_command_shows_the_help_of_that_command(self):
        for argv in (["ajuda", "verificar"], ["--ajuda", "verificar"]):
            with self.subTest(argv=argv), mock.patch.object(sys, "stdout", io.StringIO()) as out:
                code = cli.main(argv, out=io.StringIO(), err=io.StringIO())

                self.assertEqual(cli.EXIT_OK, code)
                self.assertIn("--sem-cascata", out.getvalue())

    def test_verificar_reads_standard_input(self):
        with mock.patch.object(sys, "stdin", io.TextIOWrapper(io.BytesIO(TWO_GAMES.encode("utf-8")))):
            code, out, _err = run("verificar", "-")

        self.assertEqual(cli.EXIT_PROBLEMS, code)
        self.assertTrue(out.startswith("-:8:7: error UNRECOGNIZED_MOVE:"), out)


class ConvertTests(TempDirTest):
    def test_book_text_becomes_a_pgn_next_to_it(self):
        source = self.write("livro.txt", BOOK_TEXT)

        code, out, _err = run("converter", str(source))

        self.assertEqual(cli.EXIT_OK, code)
        target = self.dir / "livro.pgn"
        self.assertEqual(["e4", "e5", "Nf3", "Nc6", "Bb5", "a6", "Ba4", "Nf6", "O-O"], mainline(target))
        self.assertIn(f"PGN gravado em {target}", out)

    def test_the_project_keeps_the_converted_text(self):
        source = self.write("livro.txt", BOOK_TEXT)
        target = self.dir / "saida.pgn"

        code, out, _err = run("converter", str(source), "-o", str(target), "--projeto", str(self.dir / "p"), "--json")

        payload = json.loads(out)
        project = load_project(Path(payload["projeto"]))
        self.assertEqual(cli.EXIT_OK, code)
        self.assertEqual(str(target), payload["pgn"])
        self.assertEqual(
            ("livro", "livro.txt", "en"), (project.meta.title, project.meta.source, project.meta.notation_locale)
        )
        self.assertIn("{as brancas jogam}", project.raw_text)
        self.assertEqual((1, 9), (payload["partidas"], payload["lances"]))

    def test_recognized_pages_carry_the_recognition_summary(self):
        page = {"page": 3, "text": BOOK_TEXT, "text_method": "text-layer", "diagrams": [], "ocr_error": ""}
        source = self.write("paginas.jsonl", json.dumps(page) + "\n\n")

        code, out, _err = run("converter", str(source), "--json")

        payload = json.loads(out)
        self.assertEqual(cli.EXIT_OK, code)
        self.assertTrue(payload["reconhecimento"].startswith("PDF inteiro carregado: 1 página(s), 0 diagrama(s)"))
        self.assertEqual(
            ["e4", "e5", "Nf3", "Nc6", "Bb5", "a6", "Ba4", "Nf6", "O-O"], mainline(self.dir / "paginas.pgn")
        )

    def test_a_broken_page_line_names_the_line(self):
        source = self.write("paginas.jsonl", '{"page": 1, "text": ""}\n{quebrada\n')

        code, _out, err = run("converter", str(source))

        self.assertEqual(cli.EXIT_USAGE, code)
        self.assertIn(f"{source}:2: linha que não é JSON", err)

    def test_a_project_is_not_converted_again(self):
        code, _out, err = run("converter", str(self.project("p.plez", CLEAN_GAME, "en")))

        self.assertEqual(cli.EXIT_USAGE, code)
        self.assertIn("use `exportar`", err)

    def test_the_output_never_overwrites_the_input(self):
        source = self.write("livro.pgn", CLEAN_GAME)

        code, _out, err = run("converter", str(source))

        self.assertEqual(cli.EXIT_USAGE, code)
        self.assertIn("próprio arquivo de entrada", err)
        self.assertEqual(CLEAN_GAME, source.read_text(encoding="utf-8"))

    def test_text_without_moves_writes_nothing(self):
        source = self.write("prosa.txt", "Só prosa, nenhum lance.\n")

        code, _out, err = run("converter", str(source))

        self.assertEqual(cli.EXIT_USAGE, code)
        self.assertIn("Nenhuma partida", err)
        self.assertFalse((self.dir / "prosa.pgn").exists())


#: Um livro de cabecalho que as formas medidas nao leem: rodada sozinha, jogadores, evento.
PATTERN_BOOK = (
    "12\nFerraz,G – Quintela,A\nTorneio Inventado, Lisboa 1985\n1.e4 c5 2.Nf3 e6 1-0\n\n"
    "13\nQuintela,A – Ferraz,G\nTorneio Inventado, Lisboa 1985\n1.d4 d5 2.c4 e6 0-1\n\n"
    "14\nFerraz,G – Quintela,A\nLisboa 1986\n1.c4 e5 1-0\n"
)
PATTERN_LINES = ("--linha", "{Round}", "--linha", "{White} – {Black}", "--linha", "{Event}, {Site} {Date}")


def headers_of(pgn_path: Path) -> list[dict[str, str]]:
    games = []
    with pgn_path.open(encoding="utf-8") as handle:
        while (game := chess.pgn.read_game(handle)) is not None:
            games.append(dict(game.headers))
    return games


class HeaderPatternTests(TempDirTest):
    """O padrao de cabecalho (Fase 82): a previa `cabecalhos` e o `converter --linha`."""

    def test_the_preview_lists_each_block_and_the_near_miss(self):
        source = self.write("livro.txt", PATTERN_BOOK)

        code, out, _err = run("cabecalhos", str(source), *PATTERN_LINES)

        self.assertEqual(cli.EXIT_OK, code)
        self.assertIn(f"{source}:1: Event=Torneio Inventado | Site=Lisboa | Date=1985.??.?? | Round=12", out)
        self.assertIn(f"{source}:6: ", out)
        self.assertIn(f"{source}:13: quase: a linha 3 do padrão não leu «Lisboa 1986»", out)
        self.assertIn("2 bloco(s) lido(s) pelo padrão, 1 quase", out)

    def test_the_preview_as_json(self):
        source = self.write("livro.txt", PATTERN_BOOK)

        _code, out, _err = run("cabecalhos", str(source), *PATTERN_LINES, "--json")

        payload = json.loads(out)
        self.assertEqual([1, 6], [block["linha"] for block in payload["blocos"]])
        self.assertEqual("Quintela,A", payload["blocos"][1]["cabecalhos"]["White"])
        self.assertEqual(
            [{"linha": 11, "linha_que_falhou": 13, "linha_do_padrao": 3, "texto": "Lisboa 1986"}], payload["quase"]
        )

    def test_no_block_read_exits_with_one(self):
        source = self.write("livro.txt", BOOK_TEXT)

        code, _out, _err = run("cabecalhos", str(source), *PATTERN_LINES)

        self.assertEqual(cli.EXIT_PROBLEMS, code)

    def test_the_pattern_is_required(self):
        code, _out, err = run("cabecalhos", str(self.write("livro.txt", PATTERN_BOOK)))

        self.assertEqual(cli.EXIT_USAGE, code)
        self.assertIn("Diga o padrão", err)

    def test_a_bad_pattern_is_a_usage_error_that_says_why(self):
        code, _out, err = run("cabecalhos", str(self.write("livro.txt", PATTERN_BOOK)), "--linha", "{Branco Preto}")

        self.assertEqual(cli.EXIT_USAGE, code)
        self.assertIn("não é nome de tag", err)

    def test_the_converter_writes_the_headers_the_pattern_read(self):
        source = self.write("livro.txt", PATTERN_BOOK)

        code, out, _err = run("converter", str(source), "--idioma", "en", *PATTERN_LINES, "--opcional", "{Opening}")

        self.assertEqual(cli.EXIT_OK, code)
        self.assertIn("2 partida(s) abertas pelo padrão de cabeçalho", out)
        games = headers_of(self.dir / "livro.pgn")
        self.assertEqual(["Ferraz,G", "Quintela,A", "?"], [game["White"] for game in games])
        self.assertEqual(("Lisboa", "1985.??.??", "13"), (games[1]["Site"], games[1]["Date"], games[1]["Round"]))

    def test_the_pattern_file_and_the_project_keep_it(self):
        source = self.write("livro.txt", PATTERN_BOOK)
        pattern = self.write(
            "padrao.json",
            json.dumps(
                [
                    {"linhas": ["{Round}", "{White} – {Black}", "{Event}, {Site} {Date}"]},
                    {"nome": "sem evento", "linhas": ["{Round}", "{White} – {Black}", "{Site} {Date}"]},
                ]
            ),
        )
        project_path = self.dir / "livro.plez"

        code, out, _err = run(
            "converter", str(source), "--padrao-cabecalho", str(pattern), "--projeto", str(project_path), "--json"
        )

        self.assertEqual(cli.EXIT_OK, code)
        self.assertEqual(3, json.loads(out)["abertas_pelo_padrao"])
        self.assertEqual("Lisboa", headers_of(self.dir / "livro.pgn")[2]["Site"])
        # O projeto gravado serve de padrao para o livro seguinte.
        code, out, _err = run("cabecalhos", str(source), "--padrao-cabecalho", str(project_path))
        self.assertEqual(cli.EXIT_OK, code)
        self.assertIn("3 bloco(s) lido(s) pelo padrão, 0 quase", out)

    def test_the_preview_records_the_pattern_in_an_existing_project(self):
        source = self.write("livro.txt", PATTERN_BOOK)
        project_path = self.project("livro.plez", PATTERN_BOOK, "en")

        code, out, _err = run("cabecalhos", str(source), *PATTERN_LINES, "--gravar", str(project_path))

        self.assertEqual(cli.EXIT_OK, code)
        self.assertIn(f"Padrão gravado no projeto {project_path}", out)
        self.assertEqual(3, len(load_project(project_path).state.header_patterns[0]["linhas"]))

    def test_file_and_lines_together_are_refused(self):
        source = self.write("livro.txt", PATTERN_BOOK)

        code, _out, err = run("cabecalhos", str(source), "--padrao-cabecalho", "x.json", *PATTERN_LINES)

        self.assertEqual(cli.EXIT_USAGE, code)
        self.assertIn("não os dois", err)

    def test_a_pattern_file_that_is_not_json_names_the_line(self):
        source = self.write("livro.txt", PATTERN_BOOK)
        pattern = self.write("padrao.json", '{"linhas": [\n  "{Round}",\n  quebrado\n]}')

        code, _out, err = run("cabecalhos", str(source), "--padrao-cabecalho", str(pattern))

        self.assertEqual(cli.EXIT_USAGE, code)
        self.assertIn(f"{pattern}:3: não é JSON", err)


class ExportTests(TempDirTest):
    def test_the_format_comes_from_the_extension(self):
        source = self.project("p.plez", PORTUGUESE, "pt")
        cases = {"p.html": "<html", "p.json": '"games"', "p.txt": "# 1."}
        for name, marker in cases.items():
            with self.subTest(name=name):
                code, _out, _err = run("exportar", str(source), "-o", str(self.dir / name))
                self.assertEqual(cli.EXIT_OK, code)
                self.assertIn(marker, (self.dir / name).read_text(encoding="utf-8"))
        json.loads((self.dir / "p.json").read_text(encoding="utf-8"))

    def test_the_pgn_of_a_project_is_read_with_its_language(self):
        source = self.project("p.plez", PORTUGUESE, "pt")

        code, out, _err = run("exportar", str(source), "--json")

        self.assertEqual(cli.EXIT_OK, code)
        self.assertEqual(["e4", "e5", "Nf3", "Nc6", "Bb5", "a6"], mainline(self.dir / "p.pgn"))
        self.assertEqual(("pgn", 1), (json.loads(out)["formato"], json.loads(out)["partidas"]))

    def test_what_is_overwritten_is_kept_in_a_backup(self):
        source = self.write("a.pgn", CLEAN_GAME)
        for format_name, name in (("html", "a.html"), ("json", "a.json"), ("texto", "a.txt")):
            with self.subTest(format=format_name):
                self.write(name, "o que estava la")

                code, _out, _err = run("exportar", str(source), "--formato", format_name)

                self.assertEqual(cli.EXIT_OK, code)
                self.assertEqual("o que estava la", (self.dir / f"{name}.bak").read_text(encoding="utf-8"))

    def test_the_chosen_game_is_the_only_one_exported(self):
        source = self.write("duas.pgn", TWO_GAMES.replace("Qz7", "Qd7"))
        target = self.dir / "segunda.pgn"

        code, out, _err = run("exportar", str(source), "-o", str(target), "--partida", "2", "--json")

        self.assertEqual((cli.EXIT_OK, 1), (code, json.loads(out)["partidas"]))
        self.assertEqual("d4", mainline(target)[0])

    def test_an_explicit_format_wins_over_the_extension(self):
        source = self.write("a.pgn", CLEAN_GAME)
        target = self.dir / "saida.dat"

        code, _out, _err = run("exportar", str(source), "-o", str(target), "--formato", "html")

        self.assertEqual(cli.EXIT_OK, code)
        self.assertIn("<html", target.read_text(encoding="utf-8"))

    def test_an_unknown_extension_asks_for_the_format(self):
        source = self.write("a.pgn", CLEAN_GAME)

        code, _out, err = run("exportar", str(source), "-o", str(self.dir / "saida.dat"))

        self.assertEqual(cli.EXIT_USAGE, code)
        self.assertIn("--formato", err)

    def test_a_move_deduced_from_the_next_moves_is_warned_about(self):
        """O livro diz `Bc4`, e a partida leva `Bb5`: o arquivo sai igual, com o aviso (Fase 97)."""
        source = self.write("a.txt", DEDUCED_GAME)

        code, out, _err = run("exportar", str(source), "--json")

        self.assertEqual(cli.EXIT_OK, code)
        payload = json.loads(out)
        self.assertEqual(1, payload["leituras_por_conferir"])
        self.assertIn("partida 1: Bc4 -> Bb5", payload["resumo"])
        self.assertEqual("Bb5", mainline(self.dir / "a.pgn")[4])

    def test_every_format_warns_about_it(self):
        source = self.write("a.txt", DEDUCED_GAME)

        code, out, _err = run("exportar", str(source), "--formato", "html")

        self.assertEqual(cli.EXIT_OK, code)
        self.assertIn("1 lance(s) lido(s) sem certeza", out)

    def test_a_game_read_with_certainty_warns_about_nothing(self):
        source = self.write("a.txt", CLEAN_GAME)

        code, out, _err = run("exportar", str(source), "--json")

        self.assertEqual(cli.EXIT_OK, code)
        self.assertEqual(0, json.loads(out)["leituras_por_conferir"])
        self.assertNotIn("sem certeza", json.loads(out)["resumo"])

    def test_the_default_name_follows_the_format(self):
        source = self.write("a.pgn", CLEAN_GAME)

        code, _out, _err = run("exportar", str(source), "--formato", "texto")

        self.assertEqual(cli.EXIT_OK, code)
        self.assertTrue((self.dir / "a.txt").is_file())


class _FakeSession:
    """O motor sem processo: toda posicao vale zero, entao nenhum lance cai."""

    def __init__(self, settings):
        self.settings = settings

    def __enter__(self):
        return self

    def __exit__(self, *_exc_info):
        return None

    def evaluate(self, _board):
        return 0


class ApplyTests(TempDirTest):
    def first_error(self, source: Path) -> dict:
        return json.loads(run("verificar", str(source), "--json")[1])["problemas"][0]

    def actions(self, *actions: object) -> Path:
        return self.write("acoes.json", json.dumps(list(actions)))

    def test_accepting_the_suggestion_fixes_the_text_in_a_new_file(self):
        source = self.write("duas.pgn", TWO_GAMES)
        target = self.dir / "consertado.pgn"
        actions = self.actions({"acao": "aceitar", "id": self.first_error(source)["id"]})

        code, out, _err = run("aplicar", str(source), "-o", str(target), "--acoes", str(actions), "--json")

        payload = json.loads(out)
        self.assertEqual(cli.EXIT_OK, code)
        self.assertEqual((2, 0, str(target)), (payload["erros_antes"], payload["erros_depois"], payload["saida"]))
        self.assertEqual(
            [{"n": 1, "acao": "aceitar", "alvo": actions_id(actions), "mudanca": "Qz7 -> Qd7"}], payload["aplicadas"]
        )
        self.assertIn("2. c4 Qd7 3. e3", target.read_text(encoding="utf-8"))
        self.assertIn("Qz7", source.read_text(encoding="utf-8"), "a entrada fica como estava")

    def test_accepting_a_descriptive_reading_writes_descriptive(self):
        source = self.write("descritiva.pgn", TIED_DESCRIPTIVE)
        target = self.dir / "aceita.pgn"
        problems = json.loads(run("verificar", str(source), "--idioma", "pt", "--json")[1])["problemas"]
        tied = next(problem for problem in problems if problem["texto"] == "P4C")
        actions = self.actions({"acao": "aceitar", "id": tied["id"]})

        code, out, _err = run(
            "aplicar", str(source), "--idioma", "pt", "-o", str(target), "--acoes", str(actions), "--json"
        )

        self.assertEqual(cli.EXIT_OK, code)
        self.assertEqual(["b4", "g4"], [suggestion["lance"] for suggestion in tied["sugestoes"]])
        self.assertEqual(["P4CD", "P4CR"], [suggestion["texto"] for suggestion in tied["sugestoes"]])
        self.assertEqual("P4C -> P4CD", json.loads(out)["aplicadas"][0]["mudanca"])
        self.assertIn("3. P4CD BXP", target.read_text(encoding="utf-8"))

    def test_applying_over_a_file_keeps_the_old_one(self):
        source = self.write("duas.pgn", TWO_GAMES)
        target = self.write("saida.pgn", "o que estava la")
        actions = self.actions({"acao": "comentar", "id": self.first_error(source)["id"]})

        code, _out, _err = run("aplicar", str(source), "-o", str(target), "--acoes", str(actions))

        self.assertEqual(cli.EXIT_OK, code)
        self.assertEqual("o que estava la", (self.dir / "saida.pgn.bak").read_text(encoding="utf-8"))

    def test_the_actions_come_from_standard_input_too(self):
        source = self.write("duas.pgn", TWO_GAMES)
        target = self.dir / "consertado.pgn"
        listing = json.dumps({"acoes": [{"acao": "comentar", "id": self.first_error(source)["id"]}]})

        with mock.patch.object(sys, "stdin", io.TextIOWrapper(io.BytesIO(listing.encode("utf-8")))):
            code, out, _err = run("aplicar", str(source), "-o", str(target))

        self.assertEqual(cli.EXIT_OK, code)
        self.assertIn("{Qz7}", target.read_text(encoding="utf-8"))
        self.assertEqual(f"Gravado em {target}", out.splitlines()[-1])

    def test_ignore_and_learn_are_kept_in_the_new_project(self):
        # `Cf3` em portugues e lido como `Nf3` (AUTO_CORRECTED): e o alerta que oferece aprender.
        source = self.project("livro.plez", '[Event "A"]\n\n1. e4 e5 2. Cf3 Zz9 1-0\n', "pt")
        target = self.dir / "novo.plez"
        problems = json.loads(run("verificar", str(source), "--json")[1])["problemas"]
        by_text = {problem["texto"]: problem for problem in problems}
        actions = self.actions(
            {"acao": "ignorar", "id": by_text["Zz9"]["id"]},
            {"acao": "aprender", "id": by_text["Cf3"]["id"]},
        )

        code, out, _err = run("aplicar", str(source), "-o", str(target), "--acoes", str(actions), "--json")

        payload = json.loads(out)
        project = load_project(target)
        self.assertEqual((cli.EXIT_OK, []), (code, payload["recusadas"]))
        self.assertIn("Zz9", project.state.ignored_issue_tokens)
        self.assertEqual([("Cf3", "Nf3")], [(entry.pattern, entry.replacement) for entry in project.dictionary.entries])
        self.assertEqual(0, payload["erros_depois"])
        self.assertEqual([], load_project(source).state.ignored_issue_tokens, "a entrada fica como estava")

    def test_a_rule_learned_from_the_main_line_is_kept_in_its_language(self):
        """Fase 95: texto em portugues, partida em ingles; a regra vale na linha onde o lance estava."""
        # `bb5` e lido como `Bb5` (AUTO_CORRECTED): e o alerta que oferece aprender.
        project = Project(raw_text='[Event "A"]\n\n1. e4 e5 2. Nf3 Nc6 3. bb5 {As brancas cravam.} a6 *\n')
        project.meta.notation_locale, project.meta.main_line_locale = "pt", "en"
        source = save_project(project, self.dir / "misto.plez")
        target = self.dir / "aprendido.plez"
        alert = self.first_error(source)
        actions = self.actions({"acao": "aprender", "id": alert["id"]})

        code, _out, _err = run("aplicar", str(source), "-o", str(target), "--acoes", str(actions))

        self.assertEqual((cli.EXIT_OK, "bb5"), (code, alert["texto"]))
        rules = [(entry.pattern, entry.replacement, entry.locale) for entry in load_project(target).dictionary]
        self.assertEqual([("bb5", "Bb5", "en")], rules)

    def decided_project(self, counters: dict[str, int]) -> Path:
        """Um projeto como a janela o grava: com o registro de cada token e o contador de aceitacoes."""
        project = Project(raw_text=TWO_GAMES)
        project.meta.notation_locale = "en"
        project.state.recognition_records = build_recognition_records(TWO_GAMES)
        project.state.accepted_corrections = dict(counters)
        return save_project(project, self.dir / "livro.plez")

    def test_accepting_counts_in_the_new_project_and_the_third_time_is_reported(self):
        """Fase 90: antes o `aplicar` nao contava, e o livro tratado por um agente nunca chegava a 3."""
        source = self.decided_project({"Qz7→Qd7": 2})
        target = self.dir / "novo.plez"
        actions = self.actions({"acao": "aceitar", "id": self.first_error(source)["id"]})

        code, out, _err = run("aplicar", str(source), "-o", str(target), "--acoes", str(actions), "--json")

        self.assertEqual(cli.EXIT_OK, code)
        self.assertEqual([{"texto": "Qz7", "lance": "Qd7", "vezes": 3}], json.loads(out)["aprender_sugeridos"])
        self.assertEqual({"Qz7→Qd7": 3}, load_project(target).state.accepted_corrections)
        self.assertEqual({"Qz7→Qd7": 2}, load_project(source).state.accepted_corrections, "a entrada fica como estava")
        self.assertEqual(0, len(load_project(target).dictionary), "avisar nao e gravar")

    def test_the_offer_is_one_line_in_the_text_output(self):
        source = self.decided_project({"Qz7→Qd7": 2})
        actions = self.actions({"acao": "aceitar", "id": self.first_error(source)["id"]})

        _code, out, _err = run("aplicar", str(source), "-o", str(self.dir / "novo.plez"), "--acoes", str(actions))

        self.assertIn(
            f"{source}: 'Qz7' -> 'Qd7' já foi aceito 3 vezes neste projeto; para gravar no dicionário, "
            'mande {"acao": "aprender", "texto": "Qz7", "lance": "Qd7"}',
            out.splitlines(),
        )

    def test_the_offer_is_learned_even_after_its_last_alert_is_gone(self):
        """Fase 93: a aceitacao levou a ultima ocorrencia, e o "aprender" vai pelo texto e lance."""
        source = self.decided_project({"Qz7→Qd7": 2})
        accepted = self.dir / "aceito.plez"
        actions = self.actions({"acao": "aceitar", "id": self.first_error(source)["id"]})
        offer = json.loads(run("aplicar", str(source), "-o", str(accepted), "--acoes", str(actions), "--json")[1])
        problems = json.loads(run("verificar", str(accepted), "--json")[1])["problemas"]
        self.assertNotIn("Qz7", [problem["texto"] for problem in problems], "nao sobra alerta para o 'aprender'")
        target = self.dir / "aprendido.plez"
        learn = self.actions({"acao": "aprender", **offer["aprender_sugeridos"][0]})

        code, out, _err = run("aplicar", str(accepted), "-o", str(target), "--acoes", str(learn), "--json")

        self.assertEqual((cli.EXIT_OK, []), (code, json.loads(out)["recusadas"]))
        dictionary = load_project(target).dictionary
        self.assertEqual([("Qz7", "Qd7")], [(entry.pattern, entry.replacement) for entry in dictionary.entries])
        self.assertEqual(["en"], [entry.locale for entry in dictionary], "o idioma do texto, nao o padrao 'pt'")

    def test_learning_by_text_in_a_mixed_project_covers_both_languages(self):
        """Fase 95: sem alerta nao ha linha que diga o idioma; a regra vale no texto e na partida."""
        project = load_project(self.decided_project({"Qz7→Qd7": 3}))
        project.meta.notation_locale, project.meta.main_line_locale = "pt", "en"
        source = save_project(project, self.dir / "misto.plez")
        target = self.dir / "aprendido.plez"
        learn = self.actions({"acao": "aprender", "texto": "Qz7", "lance": "Qd7"})

        code, _out, _err = run("aplicar", str(source), "-o", str(target), "--acoes", str(learn))

        self.assertEqual(cli.EXIT_OK, code)
        self.assertEqual(["en", "pt"], sorted(entry.locale for entry in load_project(target).dictionary))

    def test_learning_by_text_what_was_never_accepted_is_refused(self):
        source = self.decided_project({"Qz7→Qd7": 1})
        target = self.dir / "novo.plez"
        actions = self.actions({"acao": "aprender", "texto": "Qz7", "lance": "Qe7"})

        code, out, _err = run("aplicar", str(source), "-o", str(target), "--acoes", str(actions), "--json")

        payload = json.loads(out)
        self.assertEqual((cli.EXIT_PROBLEMS, None), (code, payload["saida"]))
        self.assertIn("não foi aceito neste projeto", payload["recusadas"][0]["motivo"])
        self.assertFalse(target.exists())

    def test_before_the_third_time_nothing_is_offered(self):
        source = self.decided_project({})
        target = self.dir / "novo.plez"
        actions = self.actions({"acao": "aceitar", "id": self.first_error(source)["id"]})

        _code, out, _err = run("aplicar", str(source), "-o", str(target), "--acoes", str(actions), "--json")

        self.assertEqual([], json.loads(out)["aprender_sugeridos"])
        self.assertEqual({"Qz7→Qd7": 1}, load_project(target).state.accepted_corrections)

    def test_a_text_file_has_no_project_to_count_in(self):
        source = self.write("duas.pgn", TWO_GAMES)
        actions = self.actions({"acao": "aceitar", "id": self.first_error(source)["id"]})

        _code, out, _err = run("aplicar", str(source), "-o", str(self.dir / "x.pgn"), "--acoes", str(actions), "--json")

        self.assertEqual([], json.loads(out)["aprender_sugeridos"])

    def test_ignoring_marks_the_review_record_and_the_window_keeps_it(self):
        source = self.decided_project({})
        target = self.dir / "novo.plez"
        actions = self.actions({"acao": "ignorar", "id": self.first_error(source)["id"]})

        run("aplicar", str(source), "-o", str(target), "--acoes", str(actions))

        saved = load_project(target)
        # A janela, ao abrir o projeto, leva as decisoes guardadas para o texto recem-analisado.
        reopened, orphans = reconcile_with_orphans(
            build_recognition_records(saved.raw_text), saved.state.recognition_records
        )
        self.assertEqual([], orphans)
        self.assertEqual(
            {"Qz7": ReviewAction.IGNORED},
            {record.raw_text: record.action for record in reopened if record.is_human_decision},
        )

    def test_when_every_action_is_refused_nothing_is_written(self):
        source = self.write("duas.pgn", TWO_GAMES)
        target = self.dir / "consertado.pgn"
        actions = self.actions({"acao": "aceitar", "id": "0:1:NADA"}, {"acao": "ignorar", "id": "0:1:NADA"})

        code, out, _err = run("aplicar", str(source), "-o", str(target), "--acoes", str(actions), "--json")

        payload = json.loads(out)
        self.assertEqual(cli.EXIT_PROBLEMS, code)
        self.assertEqual(
            (None, [], [1, 2]), (payload["saida"], payload["aplicadas"], [r["n"] for r in payload["recusadas"]])
        )
        self.assertEqual((2, 2), (payload["erros_antes"], payload["erros_depois"]))
        self.assertFalse(target.exists())

    def test_a_refused_action_is_one_line_in_the_text_output(self):
        source = self.write("duas.pgn", TWO_GAMES)
        actions = self.actions({"acao": "aceitar", "id": self.first_error(source)["id"]}, {"acao": "voar"})

        code, out, _err = run("aplicar", str(source), "-o", str(self.dir / "x.pgn"), "--acoes", str(actions))

        self.assertEqual(cli.EXIT_PROBLEMS, code)
        self.assertTrue(out.splitlines()[0].startswith(f"{source}: ação 2 (voar) recusada: ação desconhecida"))
        self.assertEqual("1 de 2 ação(ões) aplicada(s); erros: 2 -> 0", out.splitlines()[1])

    def test_usage_errors(self):
        source = self.write("duas.pgn", TWO_GAMES)
        project = self.project("p.plez", TWO_GAMES, "en")
        good = str(self.actions([]))
        cases = (
            (["aplicar", str(source), "-o", str(source), "--acoes", good], "próprio arquivo de entrada"),
            (["aplicar", str(project), "-o", str(self.dir / "p.pgn"), "--acoes", good], "Projeto grava projeto"),
            (["aplicar", str(source), "-o", str(self.dir / "t.plez"), "--acoes", good], "Projeto grava projeto"),
            (
                ["aplicar", str(source), "-o", str(self.dir / "t.pgn"), "--acoes", str(self.write("r.json", "{"))],
                "não são JSON",
            ),
            (
                ["aplicar", str(source), "-o", str(self.dir / "t.pgn"), "--acoes", str(self.write("o.json", "{}"))],
                "lista JSON",
            ),
        )
        for argv, message in cases:
            with self.subTest(message=message):
                code, _out, err = run(*argv)

                self.assertEqual(cli.EXIT_USAGE, code)
                self.assertIn(message, err)

    def test_the_output_is_required(self):
        with mock.patch.object(sys, "stderr", io.StringIO()):
            code, _out, _err = run("aplicar", str(self.write("duas.pgn", TWO_GAMES)))

        self.assertEqual(cli.EXIT_USAGE, code)


def actions_id(path: Path) -> str:
    return json.loads(path.read_text(encoding="utf-8"))[0]["id"]


class FindingTests(unittest.TestCase):
    def test_a_suggestion_says_the_text_that_accepting_writes(self):
        candidate = Candidate("Nf3", 0.5, "ocr", "lance que faltava", replacement="Nf3 e5")
        issue = Issue("warning", MOVE_NUMBER_MISMATCH, "m", 10, 12, "e5", [candidate], [ACTION_ACCEPT])

        entry = cli.Finding(1, 1, 1, issue).as_dict()

        self.assertEqual([{"lance": "Nf3", "texto": "Nf3 e5", "confianca": 0.5, "fonte": "ocr"}], entry["sugestoes"])
        self.assertEqual(["aceitar"], entry["acoes"])

    def test_engine_findings_offer_no_action(self):
        issue = Issue("warning", SUSPECT_BLUNDER, "m", 0, 2, "e5", actions=[ACTION_ACCEPT, ACTION_IGNORE])

        self.assertEqual([], cli.Finding(1, 1, 1, issue).as_dict()["acoes"])

    def test_a_finding_off_a_move_has_no_position(self):
        entry = cli.Finding(1, 1, 1, Issue("info", "X", "m", 0, 1)).as_dict()

        self.assertEqual((None, None), (entry["fen"], entry["legais"]))


class EngineTests(TempDirTest):
    def test_only_the_chosen_games_go_to_the_engine(self):
        source = self.write("duas.pgn", TWO_GAMES.replace("Qz7", "Qd7"))
        scanned = []

        def scan(ast, start_fen, evaluate, settings):
            scanned.append(len(ast.moves))
            return ScanReport(scanned_moves=len(ast.moves))

        with (
            mock.patch.object(engine_service, "EngineSession", _FakeSession),
            mock.patch.object(engine_service, "scan_game", scan),
        ):
            code, out, err = run("motor", str(source), "--partida", "2", "--json")

        payload = json.loads(out)
        self.assertEqual(cli.EXIT_OK, code)
        self.assertEqual([5], scanned)
        self.assertEqual((1, 5), (payload["partidas"], payload["lances_conferidos"]))
        self.assertIn("Partida 2 (1 de 1)", err)

    def test_a_game_without_moves_is_refused_by_number(self):
        source = self.write("uma.pgn", CLEAN_GAME)

        with mock.patch.object(engine_service, "EngineSession", _FakeSession):
            code, _out, err = run("motor", str(source), "--partida", "1", "--partida", "7")

        self.assertEqual(cli.EXIT_USAGE, code)
        self.assertIn("inexistente(s): 7", err)

    def test_the_whole_scan_runs_with_a_quiet_engine(self):
        source = self.write("uma.pgn", CLEAN_GAME)

        with mock.patch.object(engine_service, "EngineSession", _FakeSession):
            code, out, _err = run("motor", str(source))

        self.assertEqual(cli.EXIT_OK, code)
        self.assertEqual(
            ["1 partida(s), 4 lance(s) conferido(s): 0 erro(s), 0 suspeita(s), 0 nota(s)"], out.splitlines()
        )

    def test_an_engine_that_will_not_start_is_a_usage_error(self):
        source = self.write("uma.pgn", CLEAN_GAME)

        def refuse(self):
            raise EngineUnavailable("Nenhum motor UCI encontrado.")

        with mock.patch.object(engine_service.EngineSession, "open", refuse):
            code, _out, err = run("motor", str(source))

        self.assertEqual(cli.EXIT_USAGE, code)
        self.assertIn("Nenhum motor UCI encontrado.", err)

    def test_the_options_override_the_saved_settings(self):
        args = cli.build_parser().parse_args(
            [
                "motor",
                "x.pgn",
                "--tempo",
                "50",
                "--profundidade",
                "12",
                "--limiar",
                "150",
                "--sem-variantes",
                "--motor",
                "sf.exe",
            ]
        )

        settings = cli._engine_settings(args)

        self.assertEqual(
            ("sf.exe", 50, 12, 150, False),
            (settings.path, settings.movetime_ms, settings.depth, settings.threshold_cp, settings.include_variations),
        )

    def test_without_options_the_saved_settings_stay(self):
        saved = engine_service.EngineSettings(path="meu.exe", movetime_ms=321, depth=4, threshold_cp=77)
        args = cli.build_parser().parse_args(["motor", "x.pgn"])

        with mock.patch.object(engine_service, "load_engine_settings", return_value=saved):
            self.assertEqual(saved, cli._engine_settings(args))


class PdfTests(TempDirTest):
    def script(self, body: str) -> list[str]:
        path = self.write("filho.py", body)
        return [sys.executable, str(path)]

    def test_the_progress_of_the_child_comes_out_in_portuguese(self):
        child = self.script(
            "import sys\n"
            "print('PROGRESS 1 2 3 3', file=sys.stderr)\n"
            "print('aviso solto', file=sys.stderr)\n"
            "print('PROGRESS 2 2 0 3', file=sys.stderr)\n"
        )
        err = io.StringIO()

        cli.recognize_pdf(self.dir / "livro.pdf", self.dir / "p.jsonl", err, command=child)

        self.assertEqual(
            ["Página 1 de 2, 3 diagrama(s) até aqui", "Página 2 de 2, 3 diagrama(s) até aqui"],
            err.getvalue().splitlines(),
        )

    def test_a_failing_child_brings_the_end_of_its_stderr(self):
        child = self.script(
            "import sys\nprint('PROGRESS 1 9 0 0', file=sys.stderr)\nprint('sem pymupdf', file=sys.stderr)\nsys.exit(3)\n"
        )

        with self.assertRaises(cli.CliError) as caught:
            cli.recognize_pdf(self.dir / "livro.pdf", self.dir / "p.jsonl", io.StringIO(), command=child)

        self.assertIn("sem pymupdf", str(caught.exception))
        self.assertNotIn("PROGRESS", str(caught.exception))

    def test_a_pdf_goes_through_the_recognition_child(self):
        pdf = self.write("livro.pdf", "%PDF falso")
        page = {"page": 1, "text": BOOK_TEXT, "text_method": "text-layer", "diagrams": [], "ocr_error": ""}

        def recognize(path, output, err, command=None):
            self.assertEqual(pdf, path)
            output.write_text(json.dumps(page) + "\n", encoding="utf-8")

        with mock.patch.object(reading, "recognize_pdf", recognize):
            code, _out, _err = run("converter", str(pdf), "--projeto", str(self.dir / "livro.plez"))

        self.assertEqual(cli.EXIT_OK, code)
        project = load_project(self.dir / "livro.plez")
        self.assertEqual(str(pdf), project.state.pdf_path)
        self.assertIn("{ PDF livro.pdf - página ", project.raw_text)
        self.assertEqual(9, len(mainline(self.dir / "livro.pgn")))


class ClosedPipeTests(TempDirTest):
    """Quem le a saida parou no meio (`| head`, `Select-Object -First`): o comando termina normal."""

    def test_the_exit_code_stays_and_nothing_is_complained(self):
        source = self.write("duas.pgn", TWO_GAMES)
        env = {**os.environ, "PYTHONPATH": str(REPO_ROOT)}
        argv = [sys.executable, "-m", "pgn_live_editor", "verificar", str(source)]

        with subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env) as process:
            assert process.stdout is not None and process.stderr is not None
            process.stdout.close()
            complaint = process.stderr.read().decode("utf-8", "replace")

        self.assertEqual((cli.EXIT_PROBLEMS, ""), (process.returncode, complaint))

    def test_another_write_error_is_not_swallowed(self):
        class FullDisk(io.StringIO):
            def write(self, _text):
                raise OSError(errno.ENOSPC, "disco cheio")

        with self.assertRaises(OSError):
            cli._emit(FullDisk(), False, {}, ["x"])


class EntryPointTests(TempDirTest):
    def test_python_m_runs_the_command_without_a_window(self):
        source = self.write("duas.pgn", TWO_GAMES)
        env = {**os.environ, "PYTHONPATH": str(REPO_ROOT), "PYTHONIOENCODING": "utf-8"}

        done = subprocess.run(
            [sys.executable, "-m", "pgn_live_editor", "verificar", str(source), "--so-erros"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=env,
            timeout=120,
            check=False,
        )

        self.assertEqual(cli.EXIT_PROBLEMS, done.returncode, done.stderr)
        self.assertIn(":8:7: error UNRECOGNIZED_MOVE", done.stdout)


if __name__ == "__main__":
    unittest.main()
