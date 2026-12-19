"""A IA sugere o padrao de cabecalho (Fase 82, etapa 3); a regra confere linha a linha.

Nenhum provedor de verdade: a IA e um falso que devolve as respostas dadas, na ordem.
Nomes inventados. O exemplo tem a forma que a sugestao por regra nao conhece: a rodada
num titulo com os jogadores separados por "x", a cidade sozinha, o comentarista e o arbitro
anunciados por uma palavra que a regra nao sabe.
"""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401

from pgn_live_editor import cli
from pgn_live_editor.core.header_patterns import suggest_pattern
from pgn_live_editor.services import ai_header_pattern
from pgn_live_editor.services.ai_header_pattern import (
    SYSTEM,
    ask_header_pattern,
    check_answer,
    local_asker,
    near_miss_headers,
    pattern_prompt,
)
from pgn_live_editor.services.ai_providers import AiAnswer, AiError

#: O cabecalho de exemplo, e a primeira linha de lances (que nunca entra).
EXAMPLE = ["Partida 23: Ferraz, G. x Quintela, A.", "Lisboa", "Mestre: Silva", "Árbitro: Costa", "1.d4 d5 2.c4 e6 1-0"]
#: O que a IA certa responde para ele.
GOOD = ["Partida {Round}: {White} x {Black}", "{Site}", "Mestre: {Annotator}", "Árbitro: {Arbiter}", ""]
#: Uma resposta com a ultima linha errada: `{ECO}` nao le o arbitro.
WRONG_LAST = ["Partida {Round}: {White} x {Black}", "{Site}", "Mestre: {Annotator}", "{ECO}", ""]

#: Um exemplo que a regra le inteiro: a IA nao tem onde ajudar.
KNOWN = ["12", "Ferraz,G – Quintela,A", "Torneio Inventado, Lisboa 1985 (16)", "Defesa Siciliana [B44]"]

BOOK = "\n".join(
    [
        "{ PDF página 3 }",
        *EXAMPLE,
        "",
        "Partida 24: Quintela, A. x Ferraz, G.",
        "Lisboa",
        "Mestre: Silva",
        "Árbitro: Neves",
        "1.d4 d5 2.c4 e6 0-1",
        "",
    ]
)


def answer(lines, *, optional=()) -> str:
    return json.dumps({"linhas": [{"padrao": text, "opcional": index in optional} for index, text in enumerate(lines)]})


class FakeProvider:
    """Devolve as respostas dadas, na ordem; a ultima se repete. Grava as perguntas."""

    def __init__(self, *texts: str, cloud: bool = False, name: str = "ollama", model: str = "m"):
        self.texts = list(texts)
        self.cloud, self.name, self.model = cloud, name, model
        self.prompts: list[tuple[str, str]] = []
        self.error: AiError | None = None

    def ask(self, system, prompt):
        self.prompts.append((system, prompt))
        if self.error is not None:
            raise self.error
        text = self.texts[min(len(self.prompts), len(self.texts)) - 1]
        return AiAnswer(self.name, self.model, text, 2.0)

    def models(self):
        return []


def checked(lines, example=EXAMPLE, **kwargs):
    return check_answer(example, AiAnswer("ollama", "m", answer(lines, **kwargs), 1.0))


class GuessTests(unittest.TestCase):
    """A sugestao por regra marca onde chutou: e so ali que a IA pode mexer."""

    def test_the_lines_the_rule_does_not_know_are_guesses(self):
        rule = suggest_pattern(EXAMPLE)

        self.assertEqual([True, True, True, True, False], [line.guess for line in rule])

    def test_the_round_the_city_the_year_and_the_eco_are_no_longer_guesses(self):
        rule = suggest_pattern(["(23) Ferraz, G. - Quintela, A.", "Lisboa", "1921", "[D61]"])

        self.assertEqual([False, False, False, False], [line.guess for line in rule])

    def test_the_lines_the_rule_knows_are_not(self):
        self.assertFalse(any(line.guess for line in suggest_pattern(KNOWN)))

    def test_a_page_marker_is_not_a_guess_but_a_bare_number_is(self):
        rule = suggest_pattern(["12", "Ferraz,G – Quintela,A", "{ PDF página 4 }", "", "45"])

        self.assertEqual([False, False, False, False, True], [line.guess for line in rule])


class CheckTests(unittest.TestCase):
    def test_the_right_answer_becomes_the_pattern(self):
        result = checked(GOOD)

        self.assertEqual(GOOD, [line.text for line in result.lines])
        self.assertEqual((True, True, True, True, False), result.from_ai)
        self.assertEqual(4, result.changed)
        self.assertEqual((), result.notes)
        match = result.pattern.match_at(EXAMPLE, 0)
        self.assertEqual(
            {
                "Round": "23",
                "White": "Ferraz, G.",
                "Black": "Quintela, A.",
                "Site": "Lisboa",
                "Annotator": "Silva",
                "Arbiter": "Costa",
            },
            match.headers,
        )

    def test_a_line_the_rule_knows_stays_even_if_the_ai_line_reads_too(self):
        # Medido no modelo local: `{White},G – {Black},A` le o exemplo, e so ele.
        result = checked(
            ["{Round}", "{White},G – {Black},A", "{Event}, {Site} {Date} ({_})", "{Opening} [{ECO}]"], KNOWN
        )

        self.assertEqual("{White} – {Black}", result.lines[1].text)
        self.assertEqual(0, result.changed)

    def test_an_ai_line_that_does_not_read_its_printed_line_leaves_the_rule_one(self):
        result = checked(["Partida {Round}: {White} x {Black}", "{Event} {Date}", "Mestre: {Annotator}", "{ECO}", ""])

        self.assertEqual("{Opening}", result.lines[1].text)
        self.assertEqual("{_}", result.lines[3].text)
        self.assertEqual((True, False, True, False, False), result.from_ai)
        self.assertEqual(2, len(result.notes))
        self.assertIn("Linha 4: «{ECO}» não lê «Árbitro: Costa»", result.notes[1])
        self.assertIn("Linha 2: «{Event} {Date}» não lê «Lisboa»", result.notes[0])

    def test_a_line_that_is_not_a_pattern_line_leaves_the_rule_one(self):
        result = checked(
            ["Partida {Round}: {White} x {Black}", "{Site", "Mestre: {Annotator}", "Árbitro: {Arbiter}", ""]
        )

        self.assertEqual("{Opening}", result.lines[1].text)
        self.assertIn("Linha 2:", result.notes[0])

    def test_a_tag_read_again_below_becomes_ignored(self):
        result = checked(["Partida {Round}: {White} x {Black}", "{Site}", "Mestre: {Site}", "Árbitro: {Arbiter}", ""])

        self.assertEqual("Mestre: {_}", result.lines[2].text)
        self.assertEqual(
            {"Round", "White", "Black", "Site", "Arbiter"}, set(result.pattern.match_at(EXAMPLE, 0).headers)
        )

    def test_the_rule_tag_keeps_its_place_over_the_ai_one(self):
        # A linha 1 e da regra e le {White}; a IA quer {White} de novo na linha 3.
        example = ["Ferraz – Quintela", "Lisboa", "Mestre: Silva"]
        result = checked(["{White} – {Black}", "{Site}", "Mestre: {White}"], example)

        self.assertEqual("{White} – {Black}", result.lines[0].text)
        self.assertEqual("Mestre: {_}", result.lines[2].text)

    def test_the_first_line_is_never_optional(self):
        result = checked(GOOD, optional={0, 1})

        self.assertFalse(result.lines[0].optional)
        self.assertTrue(result.lines[1].optional)

    def test_leaving_a_guessed_line_out_is_taken_only_where_the_rule_read_nothing(self):
        result = checked(["", "{Site}", "Mestre: {Annotator}", "", ""])

        self.assertEqual(EXAMPLE[0], result.lines[0].text)  # a primeira linha da regra fica
        self.assertEqual("", result.lines[3].text)  # o `{_}` sai
        self.assertIn("Linha 1: a IA a deixou fora do padrão", result.notes[0])

    def test_the_wrong_number_of_lines_is_refused(self):
        with self.assertRaisesRegex(AiError, "3 linha"):
            check_answer(EXAMPLE, AiAnswer("ollama", "m", answer(GOOD[:3]), 1.0))

    def test_an_answer_without_json_is_refused(self):
        with self.assertRaisesRegex(AiError, "JSON"):
            check_answer(EXAMPLE, AiAnswer("ollama", "m", "não sei", 1.0))

    def test_a_pattern_that_does_not_read_the_example_is_refused(self):
        # Cada linha le a sua, mas `{Round}` opcional na abertura... a primeira linha da IA
        # sozinha nao ancora: o padrao inteiro nao vale.
        with self.assertRaisesRegex(AiError, "não vale"):
            checked(["{_}", "{Site}", "Mestre: {Annotator}", "Árbitro: {Arbiter}", ""])


class PromptTests(unittest.TestCase):
    def test_the_prompt_carries_the_example_as_a_json_list(self):
        prompt = pattern_prompt(EXAMPLE)

        self.assertIn(json.dumps(EXAMPLE, ensure_ascii=False), prompt)
        self.assertIn("exatamente 5 itens", prompt)
        self.assertNotIn("Outros cabeçalhos", prompt)

    def test_other_headers_of_the_book_go_too_at_most_three(self):
        others = [[f"({n}) Ferraz, G. - Quintela, A.", "Lisboa"] for n in range(30, 35)]

        prompt = pattern_prompt(EXAMPLE, others)

        self.assertIn("(30) Ferraz", prompt)
        self.assertIn("(32) Ferraz", prompt)
        self.assertNotIn("(33) Ferraz", prompt)

    def test_the_near_misses_of_the_book_are_the_other_headers(self):
        pattern = checked(GOOD).pattern
        book = BOOK.replace("Árbitro: Neves", "Juiz: Neves")  # o segundo bloco quase casa

        others = near_miss_headers(book, pattern, 1, len(EXAMPLE))

        self.assertEqual(
            [
                [
                    "Partida 24: Quintela, A. x Ferraz, G.",
                    "Lisboa",
                    "Mestre: Silva",
                    "Juiz: Neves",
                    "1.d4 d5 2.c4 e6 0-1",
                ]
            ],
            others,
        )


class AskTests(unittest.TestCase):
    def test_one_question_when_every_line_passes(self):
        provider = FakeProvider(answer(GOOD))

        result = ask_header_pattern(provider, EXAMPLE)

        self.assertEqual(1, len(provider.prompts))
        self.assertEqual(SYSTEM, provider.prompts[0][0])
        self.assertEqual(4, result.changed)
        self.assertEqual(2.0, result.seconds)

    def test_a_refused_line_gets_a_second_question_with_the_reason(self):
        provider = FakeProvider(answer(WRONG_LAST), answer(GOOD))

        result = ask_header_pattern(provider, EXAMPLE)

        self.assertEqual(2, len(provider.prompts))
        second = provider.prompts[1][1]
        self.assertIn("Sua resposta anterior", second)
        self.assertIn("«{ECO}» não lê «Árbitro: Costa»", second)
        self.assertEqual("Árbitro: {Arbiter}", result.lines[3].text)
        self.assertEqual(4.0, result.seconds)

    def test_the_round_that_changed_more_lines_wins(self):
        first = answer(WRONG_LAST)
        worse = answer(["{Round}", "{Site}", "{Date}", "{ECO}", ""])
        provider = FakeProvider(first, worse)

        result = ask_header_pattern(provider, EXAMPLE)

        self.assertEqual("Partida {Round}: {White} x {Black}", result.lines[0].text)

    def test_no_second_question_when_asked_for_none(self):
        provider = FakeProvider(answer(WRONG_LAST))

        ask_header_pattern(provider, EXAMPLE, retries=0)

        self.assertEqual(1, len(provider.prompts))

    def test_two_unusable_answers_raise_the_first_reason(self):
        provider = FakeProvider("não sei")

        with self.assertRaisesRegex(AiError, "JSON"):
            ask_header_pattern(provider, EXAMPLE)
        self.assertEqual(2, len(provider.prompts))

    def test_a_provider_error_is_not_asked_again(self):
        provider = FakeProvider(answer(GOOD))
        provider.error = AiError("O Ollama não respondeu em 180 s.")

        with self.assertRaisesRegex(AiError, "180 s"):
            ask_header_pattern(provider, EXAMPLE)
        self.assertEqual(1, len(provider.prompts))


class LocalAskerTests(unittest.TestCase):
    def test_the_window_asks_the_saved_local_provider(self):
        provider = FakeProvider(answer(GOOD), model="gemma-falso")
        with mock.patch.object(ai_header_pattern, "make_provider", return_value=provider) as make:
            ask, label = local_asker()

        self.assertEqual("Ollama gemma-falso", label)
        self.assertEqual("ollama", make.call_args.args[0])
        assert ask is not None
        self.assertEqual(4, ask(EXAMPLE, [], suggest_pattern(EXAMPLE)).changed)

    def test_without_a_saved_model_there_is_no_button(self):
        with mock.patch.object(ai_header_pattern, "make_provider", return_value=FakeProvider(model="")):
            self.assertEqual((None, ""), local_asker())

    def test_the_cloud_never_comes_from_the_window(self):
        with mock.patch.object(ai_header_pattern, "make_provider", return_value=FakeProvider(cloud=True)):
            self.assertEqual((None, ""), local_asker())


def run(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = cli.main(list(argv), out=out, err=err)
    return code, out.getvalue(), err.getvalue()


class CliTests(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory(prefix="pgn-ai-pattern-")
        self.addCleanup(self._dir.cleanup)
        self.source = Path(self._dir.name) / "livro.txt"
        self.source.write_text(BOOK, encoding="utf-8")

    def test_the_example_lines_give_the_rule_suggestion(self):
        code, out, _err = run("cabecalhos", str(self.source), "--exemplo", "2-5")

        self.assertEqual(cli.EXIT_OK, code)
        self.assertIn("Padrão sugerido:", out)
        self.assertIn("{Opening} (opcional)", out)
        self.assertIn(f"{self.source}:2: Opening=Lisboa", out)

    def test_an_example_that_starts_with_symbols_is_read_from_the_next_line(self):
        self.source.write_text("***\nFerraz,G – Quintela,A\n1.e4 e5 1-0\n", encoding="utf-8")

        code, out, _err = run("cabecalhos", str(self.source), "--exemplo", "1-2")

        self.assertEqual(cli.EXIT_OK, code)
        self.assertIn(f"{self.source}:2: White=Ferraz,G | Black=Quintela,A", out)

    def test_an_example_of_symbols_only_is_an_error_in_one_sentence(self):
        self.source.write_text("***\n———\nFerraz,G – Quintela,A\n", encoding="utf-8")

        code, _out, err = run("cabecalhos", str(self.source), "--exemplo", "1-2")

        self.assertEqual(cli.EXIT_USAGE, code)
        self.assertIn("A sugestão para --exemplo 1-2 não vale: O padrão não tem nenhuma linha.", err)

    def test_with_ia_the_ai_lines_come_in_and_the_whole_book_is_read(self):
        provider = FakeProvider(answer(GOOD[:4]))
        with mock.patch("pgn_live_editor.services.ai_providers.make_provider", return_value=provider):
            code, out, err = run("cabecalhos", str(self.source), "--exemplo", "2-5", "--ia", "--json")

        self.assertEqual(cli.EXIT_OK, code, err)
        payload = json.loads(out)
        suggestion = payload["sugestao"]
        self.assertEqual([2, 5], suggestion["exemplo"])
        self.assertEqual([1, 2, 3, 4], suggestion["da_ia"])
        self.assertEqual("Árbitro: {Arbiter}", suggestion["linhas"][3]["padrao"])
        self.assertFalse(suggestion["nuvem"])
        self.assertEqual(["23", "24"], [block["cabecalhos"]["Round"] for block in payload["blocos"]])
        self.assertEqual("", err)

    def test_the_cloud_says_what_leaves_the_machine(self):
        provider = FakeProvider(answer(GOOD[:4]), cloud=True, name="claude", model="sonnet")
        with mock.patch("pgn_live_editor.services.ai_providers.make_provider", return_value=provider):
            _code, _out, err = run("cabecalhos", str(self.source), "--exemplo", "2-5", "--ia", "--provedor", "claude")

        self.assertIn("Vai para a nuvem (Claude, modelo sonnet): as 4 linha(s) do exemplo", err)

    def test_when_the_ai_fails_the_rule_suggestion_stays(self):
        provider = FakeProvider()
        provider.error = AiError("O Ollama não respondeu em 180 s.")
        with mock.patch("pgn_live_editor.services.ai_providers.make_provider", return_value=provider):
            code, out, err = run("cabecalhos", str(self.source), "--exemplo", "2-5", "--ia")

        self.assertEqual(cli.EXIT_OK, code)
        self.assertIn("A IA não ajudou: O Ollama não respondeu em 180 s.", err)
        self.assertIn("{Opening} (opcional)", out)

    def test_ia_needs_an_example(self):
        code, _out, err = run("cabecalhos", str(self.source), "--ia")

        self.assertEqual(cli.EXIT_USAGE, code)
        self.assertIn("--exemplo N-M", err)

    def test_the_example_and_a_written_pattern_do_not_mix(self):
        code, _out, err = run("cabecalhos", str(self.source), "--exemplo", "2-5", "--linha", "{Round}")

        self.assertEqual(cli.EXIT_USAGE, code)
        self.assertIn("não os dois", err)

    def test_an_example_outside_the_text_is_refused(self):
        code, _out, err = run("cabecalhos", str(self.source), "--exemplo", "40-44")

        self.assertEqual(cli.EXIT_USAGE, code)
        self.assertIn("linha(s)", err)


if __name__ == "__main__":
    unittest.main()
