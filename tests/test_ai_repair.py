"""A IA propoe a leitura do lance recusado (Fase 80); a regra de OCR e a reanalise decidem.

Partida inventada: `2. Nf6` e o `2. Nf3` lido errado. Nenhum provedor de verdade: a IA
e um falso que reescreve o trecho recebido com a funcao dada.
"""

from __future__ import annotations

import io
import json
import re
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401

from pgn_live_editor import cli
from pgn_live_editor.services import ai_providers
from pgn_live_editor.services.ai_providers import AiAnswer, AiError, AiUnavailable
from pgn_live_editor.services.ai_repair import (
    SYSTEM,
    Proposal,
    Rejection,
    RepairSite,
    apply_proposals,
    ask_repair,
    judge,
    ocr_change,
    repair_sites,
)
from pgn_live_editor.services.project_service import Project, load_project, save_project

START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
#: O `Nf6` das brancas e a primeira recusa; o `O-O` e a segunda cadeia.
MISREAD = '[Event "A"]\n\n1. e4 e5 2. Nf6 Nc6 3. Bb5 a6 4. Ba4 Nf6 5. O-O Be7 1-0\n'
CLEAN = MISREAD.replace("2. Nf6", "2. Nf3")
#: Duas partidas com uma recusa confirmavel cada.
TWO_GAMES = MISREAD + '\n[Event "B"]\n\n1. d4 d5 2. Nf6 Nc6 3. e3 e6 1-0\n'


def document(text: str = MISREAD) -> cli.Document:
    return cli.Document(source=Path("livro.txt"), text=text, locale="en")


def sites(text: str = MISREAD) -> list[RepairSite]:
    return repair_sites(cli.analyze(document(text)))


def errors_at(text: str) -> list[int]:
    return cli._errors_at(document(text))(text)


class FakeProvider:
    """Reescreve o trecho do pedido com `rewrite`; grava as perguntas."""

    def __init__(self, rewrite: Callable[[str], str] = lambda window: window, *, cloud=False, name="ollama"):
        self.rewrite, self.cloud, self.name, self.model = rewrite, cloud, name, "m"
        self.prompts: list[tuple[str, str]] = []
        self.error: AiError | None = None
        self.raw: str | None = None

    def ask(self, system, prompt):
        self.prompts.append((system, prompt))
        if self.error is not None:
            raise self.error
        window = re.search(r"^Trecho: (.*)$", prompt, re.M).group(1)
        text = self.raw if self.raw is not None else json.dumps({"trecho": self.rewrite(window), "mudanca": "x"})
        return AiAnswer(self.name, self.model, text, 0.1)

    def models(self):
        return []


def fix_nf6(window: str) -> str:
    return window.replace("Nf6", "Nf3", 1)


class SiteTests(unittest.TestCase):
    def test_each_chain_gives_its_first_rejection_with_the_line_around_it(self):
        first, second = sites()
        self.assertEqual(("Nf6", 1, START), (first.token, first.game, first.fen))
        self.assertEqual("1. e4 e5 2. Nf6 Nc6 3. Bb5 a6", first.window(MISREAD))
        self.assertEqual(MISREAD.index("Nf6"), first.issue_start)
        self.assertEqual(MISREAD.index("Be7") + 3, first.line_end)
        self.assertEqual("O-O", second.token)
        self.assertEqual("a6 4. Ba4 Nf6 5. O-O Be7", second.window(MISREAD))
        self.assertEqual((7, True), (first.confirming, first.confirmable))
        self.assertEqual((1, False), (second.confirming, second.confirmable))

    def test_a_clean_game_has_nothing_to_repair(self):
        self.assertEqual([], sites(CLEAN))


class OcrChangeTests(unittest.TestCase):
    def test_what_counts_as_a_reading_error(self):
        cases = {
            ("2. Nf6 Nc6", "2. Nf3 Nc6"): "Nf6 -> Nf3",
            ("8. Bb5+ Nd7 9. O-O", "8. Bb5+ Nbd7 9. O-O"): "Nd7 -> Nbd7",
            ("12. Rxd6 Kc7", "12. Rd5 Kc7"): "Rxd6 -> Rd5",
            ("8. Bg2 e5 8... O-O 9. d4 e5", "8. Bg2 O-O 9. d4 e5"): "apagado o e5 repetido",
            ("8. Bg2  e5 e5", "8. Bg2 e5"): "apagado o e5 repetido",
        }
        for (original, replacement), change in cases.items():
            with self.subTest(original=original):
                self.assertEqual(change, ocr_change(original, replacement))

    def test_what_does_not(self):
        cases = [
            ("2. Nf6 Nc6", "2. Be4 Nc6"),  # tres letras
            ("2. Nf6 Nc6", "2. Nf3 Nc3"),  # dois lances
            ("2. Nf6 Nc6 3. Bb5", "2. Nf3 Nc6 3. Bb4"),  # dois lances separados
            ("1. e4 e5 2. Nf3 3. e5 4. Bb5", "1. e4 e5 2. Nf3 Bb5"),  # apagado com dois numeros
            ("2. Nf6 Nc6", "3. Nf6 Nc6"),  # numero de lance
            ("2. Nf6 {bom} Nc6", "2. Nf6 {boa} Nc6"),  # comentario
            ("2. Nf6 Nc6", "2. Nf6 Nc6 3. Bb5"),  # lance novo
            ("2. Nf6 Nc6 3. Bb5", "2. Nf6 3. Bb5"),  # apagado sem repetir
            ("2. Nf6 {a} Nc6 {a}", "2. Nf6 Nc6 {a}"),  # comentario apagado
            ("2. Nf6 Nc6", "2. Nf6 Nc6"),  # nada mudou
        ]
        for original, replacement in cases:
            with self.subTest(replacement=replacement):
                self.assertIsNone(ocr_change(original, replacement))


class JudgeTests(unittest.TestCase):
    def setUp(self):
        self.site = sites()[0]
        self.window = self.site.window(MISREAD)

    def test_a_reading_fix_that_clears_the_line_is_a_proposal(self):
        verdict = judge(self.site, MISREAD, fix_nf6(self.window), errors_at)
        assert isinstance(verdict, Proposal)
        self.assertEqual("Nf6 -> Nf3", verdict.change)
        self.assertEqual((self.window, fix_nf6(self.window)), (verdict.original, verdict.replacement))
        self.assertEqual((4, 0), (verdict.errors_before, verdict.errors_after))

    def test_each_rule_says_why_it_refused(self):
        cases = {
            self.window + "  ": "a IA não achou correção",
            self.window.replace("Nf6 Nc6", "Nf3 Nc5"): "mudança maior que um erro de leitura",
            self.window.replace("Nf6", "Nf5"): "a linha continua com lance ilegal",
        }
        for replacement, reason in cases.items():
            with self.subTest(reason=reason):
                verdict = judge(self.site, MISREAD, replacement, errors_at)
                self.assertEqual(Rejection(self.site, reason, replacement), verdict)

    def test_a_clean_line_must_also_leave_the_game_with_fewer_errors(self):
        same_count = mock.Mock(side_effect=[[0], [0]])
        verdict = judge(self.site, MISREAD, fix_nf6(self.window), same_count)
        self.assertEqual("a partida não fica com menos erros", verdict.reason)
        segment = MISREAD[self.site.segment_start : self.site.segment_end]
        self.assertEqual(segment, same_count.call_args_list[0].args[0])
        self.assertIn("2. Nf3 Nc6", same_count.call_args_list[1].args[0])

    def test_an_error_after_the_window_but_inside_the_line_still_refuses(self):
        line_end = self.site.line_end - self.site.segment_start
        late = mock.Mock(side_effect=[[1, 2, 3], [line_end - 1]])
        self.assertEqual(
            "a linha continua com lance ilegal", judge(self.site, MISREAD, fix_nf6(self.window), late).reason
        )
        after_line = mock.Mock(side_effect=[[1, 2, 3], [line_end]])
        self.assertIsInstance(judge(self.site, MISREAD, fix_nf6(self.window), after_line), Proposal)


class AskTests(unittest.TestCase):
    def test_the_question_carries_the_position_the_excerpt_and_the_move(self):
        provider = FakeProvider(fix_nf6)
        site = sites()[0]
        self.assertEqual(fix_nf6(site.window(MISREAD)), ask_repair(provider, site, MISREAD))
        system, prompt = provider.prompts[0]
        self.assertEqual(SYSTEM, system)
        self.assertIn(f"FEN): {START}\n", prompt)
        self.assertIn(f"Trecho: {site.window(MISREAD)}\n", prompt)
        self.assertIn("'Nf6' não é legal", prompt)
        self.assertIn("Não invente lance", prompt)

    def test_an_answer_without_the_excerpt_is_an_error(self):
        provider = FakeProvider()
        for raw in ('{"mudanca": "nada"}', '{"trecho": 3}'):
            provider.raw = raw
            with self.subTest(raw=raw), self.assertRaisesRegex(AiError, "não traz o trecho"):
                ask_repair(provider, sites()[0], MISREAD)


class ApplyTests(unittest.TestCase):
    def proposal(self, site: RepairSite, replacement: str) -> Proposal:
        return Proposal(site, site.window(MISREAD), replacement, "x", 1, 0)

    def test_proposals_go_in_from_the_end_and_overlapping_ones_are_skipped(self):
        first, second = sites()
        fixed = self.proposal(first, fix_nf6(first.window(MISREAD)))
        overlapping = self.proposal(second, second.window(MISREAD).replace("O-O", "O-O-O"))
        text, applied = apply_proposals(MISREAD, [overlapping, fixed])
        self.assertEqual(CLEAN, text)
        self.assertEqual([fixed], applied)

    def test_two_proposals_that_change_the_length_both_land_where_they_were(self):
        found = sites(TWO_GAMES)
        first, second = found[0], found[-1]
        longer = Proposal(first, first.window(TWO_GAMES), first.window(TWO_GAMES) + " {a mais}", "x", 1, 0)
        fixed = Proposal(second, second.window(TWO_GAMES), fix_nf6(second.window(TWO_GAMES)), "x", 1, 0)
        text, applied = apply_proposals(TWO_GAMES, [longer, fixed])
        self.assertEqual([longer, fixed], applied)
        self.assertIn("a6 {a mais} 4. Ba4", text)
        self.assertIn("1. d4 d5 2. Nf3 Nc6", text)

    def test_a_text_that_changed_since_the_analysis_is_refused(self):
        site = sites()[0]
        with self.assertRaisesRegex(ValueError, "mudou"):
            apply_proposals(MISREAD.replace("1. e4", "1. d4"), [self.proposal(site, "x")])


def run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = cli.main(list(argv), out=out, err=err)
    return code, out.getvalue(), err.getvalue()


class ConsertarCommandTests(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory(prefix="pgn-consertar-")
        self.addCleanup(self._dir.cleanup)
        self.dir = Path(self._dir.name)
        self.book = self.dir / "livro.txt"
        self.book.write_text(MISREAD, encoding="utf-8")
        self.provider = FakeProvider(fix_nf6)
        self.made: list[tuple[str, str]] = []
        patcher = mock.patch.object(ai_providers, "make_provider", side_effect=self._make)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _make(self, name, settings, model=""):
        self.made.append((name, model))
        self.provider.name, self.provider.cloud = name, name == "claude"
        return self.provider

    def test_consertar_goes_to_the_command_line(self):
        self.assertTrue(cli.is_cli_call(["consertar"]))

    def test_the_proposal_is_shown_and_nothing_is_written(self):
        code, out, err = run("consertar", str(self.book), "--idioma", "en")
        self.assertEqual(0, code)
        self.assertEqual([("ollama", "")], self.made)
        self.assertIn(f"{self.book}:3:13: proposta Nf6 -> Nf3 (partida 1: 4 -> 0 erro(s))", out)
        self.assertIn(
            "1 recusa(s) a consertar (1 sem lances depois para confirmar), 1 perguntada(s) ao Ollama: "
            "1 proposta(s), 0 descartada(s), 0 falha(s)",
            out,
        )
        self.assertIn("Recusa 1 de 1 (partida 1, 'Nf6')", err)
        self.assertNotIn("nuvem", err)
        self.assertEqual(MISREAD, self.book.read_text(encoding="utf-8"))
        self.assertEqual(["livro.txt"], [path.name for path in self.dir.iterdir()])

    def test_the_json_lists_proposals_and_discards_with_the_reason(self):
        code, out, _err = run("consertar", str(self.book), "--idioma", "en", "--json")
        payload = json.loads(out)
        counts = (payload["recusas"], payload["sem_lances_para_confirmar"], payload["perguntadas"])
        self.assertEqual((0, (1, 1, 1)), (code, counts))
        self.assertEqual(
            {"partida": 1, "linha": 3, "coluna": 13, "lance": "Nf6", "mudanca": "Nf6 -> Nf3", "erros_antes": 4},
            {
                key: payload["propostas"][0][key]
                for key in ("partida", "linha", "coluna", "lance", "mudanca", "erros_antes")
            },
        )
        self.assertEqual([], payload["descartadas"])
        self.assertEqual((None, 0), (payload["saida"], payload["aplicadas"]))

    def test_an_error_that_will_repeat_stops_the_questions(self):
        self.book.write_text(TWO_GAMES, encoding="utf-8")
        self.provider.error = AiUnavailable("modelo não encontrado")
        code, out, err = run("consertar", str(self.book), "--idioma", "en", "--json")
        payload = json.loads(out)
        self.assertEqual((1, 1, 1), (code, payload["perguntadas"], len(payload["falhas"])))
        self.assertGreater(payload["recusas"], 1, "o texto de teste precisa ter mais de uma recusa")
        self.assertIn("Parei aqui", err)

    def test_the_limit_caps_the_questions(self):
        self.book.write_text(TWO_GAMES, encoding="utf-8")
        run("consertar", str(self.book), "--idioma", "en", "--limite", "1")
        self.assertEqual(1, len(self.provider.prompts))

    def test_the_cloud_is_announced_with_the_number_of_excerpts(self):
        code, _out, err = run("consertar", str(self.book), "--idioma", "en", "--provedor", "claude", "--limite", "1")
        self.assertEqual(0, code)
        self.assertIn("Vai para a nuvem (Claude, modelo m): 1 trecho(s) do livro, um por recusa, de até 7 lances", err)
        self.assertLess(err.index("nuvem"), err.index("Recusa 1"))

    def test_apply_writes_a_new_file_and_needs_one(self):
        code, _out, err = run("consertar", str(self.book), "--idioma", "en", "--aplicar")
        self.assertEqual(2, code)
        self.assertIn("-o", err)
        self.assertEqual([], self.provider.prompts)
        target = self.dir / "consertado.txt"
        code, out, _err = run("consertar", str(self.book), "--idioma", "en", "--aplicar", "-o", str(target))
        self.assertEqual(0, code)
        self.assertEqual(CLEAN, target.read_text(encoding="utf-8"))
        self.assertIn(f"1 proposta(s) aplicada(s) em {target}", out)
        self.assertEqual(MISREAD, self.book.read_text(encoding="utf-8"))

    def test_apply_to_a_project_saves_a_project(self):
        project = Project(raw_text=MISREAD)
        project.meta.notation_locale = "en"
        project.meta.title = "Inventado"
        source = save_project(project, self.dir / "livro.plez")
        target = self.dir / "consertado.plez"
        self.assertEqual(0, run("consertar", str(source), "--aplicar", "-o", str(target))[0])
        saved = load_project(target)
        self.assertEqual((CLEAN, "Inventado"), (saved.raw_text, saved.meta.title))
        self.assertEqual(MISREAD, load_project(source).raw_text)

    def test_a_rejection_without_moves_after_it_is_not_asked(self):
        self.book.write_text('[Event "A"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bb5 Kf6 1-0\n', encoding="utf-8")
        code, out, _err = run("consertar", str(self.book), "--idioma", "en", "--provedor", "claude")
        self.assertEqual(0, code)
        self.assertEqual([], self.provider.prompts)
        self.assertIn("0 recusa(s) a consertar (1 sem lances depois para confirmar)", out)

    def test_every_question_failing_exits_with_one(self):
        self.provider.error = AiError("O Ollama não respondeu")
        code, out, err = run("consertar", str(self.book), "--idioma", "en")
        self.assertEqual(1, code)
        self.assertIn("0 proposta(s), 0 descartada(s), 1 falha(s)", out)
        self.assertIn("erro: O Ollama não respondeu", err)

    def test_nothing_to_repair_asks_nothing_and_exits_clean(self):
        self.book.write_text(CLEAN, encoding="utf-8")
        code, out, err = run("consertar", str(self.book), "--idioma", "en", "--provedor", "claude")
        self.assertEqual(0, code)
        self.assertEqual([], self.provider.prompts)
        self.assertIn("0 recusa(s) a consertar", out)
        self.assertNotIn("nuvem", err)

    def test_only_the_asked_games(self):
        self.book.write_text(TWO_GAMES, encoding="utf-8")
        run("consertar", str(self.book), "--idioma", "en", "--partida", "2")
        self.assertEqual(1, len(self.provider.prompts))
        self.assertIn("1. d4 d5 2. Nf6", self.provider.prompts[0][1])


if __name__ == "__main__":
    unittest.main()
