"""O portao de mutacao do CI noturno (`tools/quality/mutator.py`, SPEC_V3 §9).

A ferramenta media e nunca reprovava: `main` devolvia 0 com qualquer placar. Com
`--fail` ela passa a barrar modulo de decisao abaixo de 80 %, e dai em diante um
erro no veredito custa o que o portao deveria ter pego -- regra sem teste que
entra calada, do mesmo jeito que entrava complexidade antes do portao do CRAP.

A mutacao de verdade nao acontece aqui: ela copia o projeto inteiro e roda a
suite uma vez por mutante, o que nao cabe dentro da suite. O que entra em teste
e a decisao (o placar e o veredito) e o motor de mutacao (quais nos sao
candidatos e o que cada mutacao faz no codigo) -- os dois rapidos, e os dois sem
teste nenhum antes disto.
"""

from __future__ import annotations

import ast
import importlib.util
import os
import py_compile
import tempfile
import unittest
from importlib.machinery import SourceFileLoader
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401

REPO_ROOT = Path(__file__).resolve().parents[1]
_SPEC = importlib.util.spec_from_file_location("mutator", REPO_ROOT / "tools" / "quality" / "mutator.py")
assert _SPEC is not None and _SPEC.loader is not None
mutator = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(mutator)


class VerdictTests(unittest.TestCase):
    def _verdict(self, killed: int, survivors: int, min_score: float = 0.8):
        return mutator.verdict("core/x.py", mutator.Score(killed, survivors, 0), min_score)

    def test_a_score_above_the_minimum_passes(self):
        code, line = self._verdict(killed=9, survivors=1)

        self.assertEqual(0, code)
        self.assertIn("placar 90%", line)

    def test_a_score_below_the_minimum_fails_and_says_the_minimum(self):
        code, line = self._verdict(killed=7, survivors=3)

        self.assertEqual(1, code)
        self.assertIn("placar 70%", line)
        self.assertIn("abaixo do minimo de 80%", line)

    def test_exactly_the_minimum_passes(self):
        """O criterio do SPEC e ">= 80 %"; 80 % redondo nao pode reprovar."""
        code, _line = self._verdict(killed=8, survivors=2)

        self.assertEqual(0, code)

    def test_a_module_with_nothing_to_mutate_passes(self):
        """Modulo de tabela nao tem regra escapando -- nao ha o que mutar.

        Sem esta saida o placar de 0 de 0 seria 0 %, e o portao reprovaria quem
        nao tem mutacao possivel.
        """
        code, line = self._verdict(killed=0, survivors=0)

        self.assertEqual(0, code)
        self.assertIn("nenhum mutante", line)
        self.assertNotIn("placar", line)

    def test_the_timeouts_appear_apart_from_the_rest(self):
        """Placar alto feito de timeout nao e placar alto feito de teste."""
        _code, line = mutator.verdict("core/x.py", mutator.Score(10, 0, 4), 0.8)

        self.assertIn("4 por timeout", line)

    def test_the_minimum_is_the_callers_to_choose(self):
        code, line = self._verdict(killed=7, survivors=3, min_score=0.5)

        self.assertEqual(0, code)
        self.assertNotIn("abaixo", line)


class ScoreTests(unittest.TestCase):
    def test_the_total_is_what_was_sampled(self):
        self.assertEqual(40, mutator.Score(32, 8, 2).total)

    def test_a_timeout_is_already_counted_among_the_killed(self):
        """Somar timeout ao total contaria o mesmo mutante duas vezes."""
        self.assertEqual(10, mutator.Score(10, 0, 3).total)


class CandidateTests(unittest.TestCase):
    def _kinds(self, source: str) -> list[str]:
        return [kind for kind, _node, _index in mutator.candidates(ast.parse(source))]

    def test_a_comparison_is_a_candidate(self):
        self.assertIn("cmp", self._kinds("x < 1"))

    def test_a_return_of_none_is_not_a_candidate(self):
        """Trocar `return None` por `return None` nao e mutacao: seria um mutante imortal."""
        self.assertNotIn("ret", self._kinds("def f():\n    return None\n"))

    def test_a_return_of_a_value_is_a_candidate(self):
        self.assertIn("ret", self._kinds("def f():\n    return 7\n"))

    def test_a_returned_boolean_is_mutated_once_and_never_to_none(self):
        """`return False` -> `return None` da no mesmo num `if`: era um mutante que teste nenhum mata."""
        for source in ("def f():\n    return False\n", "def f():\n    return True\n"):
            with self.subTest(source=source):
                self.assertEqual(["boolc"], self._kinds(source))

    def test_a_bare_return_is_not_a_candidate(self):
        self.assertNotIn("ret", self._kinds("def f():\n    return\n"))


class ApplyTests(unittest.TestCase):
    def _mutate(self, source: str, kind: str) -> str:
        tree = ast.parse(source)
        target, index = next((node, index) for found, node, index in mutator.candidates(tree) if found == kind)
        mutated = mutator.Apply(target, kind, index).visit(tree)
        return ast.unparse(ast.fix_missing_locations(mutated))

    def test_a_strict_comparison_becomes_the_loose_one(self):
        self.assertEqual("x <= 1", self._mutate("x < 1", "cmp"))

    def test_and_becomes_or(self):
        self.assertEqual("a or b", self._mutate("a and b", "bool"))

    def test_a_not_is_removed(self):
        self.assertEqual("a", self._mutate("not a", "not"))

    def test_a_returned_value_becomes_none(self):
        self.assertIn("return None", self._mutate("def f():\n    return 7\n", "ret"))

    def test_the_mutation_does_not_touch_the_rest_of_the_code(self):
        """Uma mutacao por mutante: duas e um placar que nao diz de qual regra e."""
        mutated = self._mutate("def f(x):\n    if x < 1:\n        return 2\n    return 3\n", "cmp")

        self.assertIn("x <= 1", mutated)
        self.assertIn("return 2", mutated)
        self.assertIn("return 3", mutated)


class ScratchCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)


class WriteMutantTests(ScratchCase):
    def test_a_mutant_never_runs_with_the_bytecode_of_the_one_before(self):
        """Mesmo tamanho e mesmo segundo: o Python reaproveitava o `.pyc`, e o placar mudava de um dia para o outro."""
        module = self.work / "regra.py"
        module.write_text("LIMITE = 1\n", encoding="utf-8")
        os.utime(module, (1_700_000_000, 1_700_000_000))
        py_compile.compile(str(module))

        mutator.write_mutant(module, "LIMITE = 2\n")
        os.utime(module, (1_700_000_000, 1_700_000_000))

        namespace: dict[str, object] = {}
        exec(SourceFileLoader("regra", str(module)).get_code("regra"), namespace)
        self.assertEqual(2, namespace["LIMITE"])

    def test_the_first_mutant_has_no_bytecode_to_remove(self):
        module = self.work / "regra.py"

        mutator.write_mutant(module, "LIMITE = 2\n")

        self.assertEqual("LIMITE = 2\n", module.read_text(encoding="utf-8"))


class ImportersTests(ScratchCase):
    """A lista de testes do workflow envelhecia: o teste novo do modulo ficava fora dela e a regra contava como solta."""

    def _importers(self, *listed: str, **files: str) -> list[str]:
        (self.work / "tests").mkdir()
        for name, source in files.items():
            (self.work / "tests" / f"{name}.py").write_text(source, encoding="utf-8")
        return mutator.importers(self.work, "pgn_live_editor/core/parser.py", list(listed))

    def test_every_way_of_importing_the_module_counts(self):
        found = self._importers(
            test_a="from pgn_live_editor.core.parser import PGNParser\n",
            test_b="import pgn_live_editor.core.parser as p\n",
            test_c="from pgn_live_editor.core import notation, parser\n",
            test_d="def test():\n    from pgn_live_editor.core.parser import PGNParser\n",
        )

        self.assertEqual([f"tests/test_{letter}.py" for letter in "abcd"], found)

    def test_another_module_or_a_mention_does_not_count(self):
        found = self._importers(
            test_a="from pgn_live_editor.core.parser_rules import X\n",
            test_b='"""Fala de pgn_live_editor.core.parser."""\n',
            test_c="from email import parser\n",
            test_d="from pgn_live_editor.core import notation\n",
            helper="from pgn_live_editor.core.parser import PGNParser\n",
        )

        self.assertEqual([], found)

    def test_a_listed_test_is_not_run_twice(self):
        source = "from pgn_live_editor.core.parser import PGNParser\n"

        self.assertEqual(["tests/test_b.py"], self._importers("tests/test_a.py", test_a=source, test_b=source))


class OutcomeTests(unittest.TestCase):
    def _meet(self, *results: str, others: tuple[str, ...] = ("tests/test_b.py",)) -> tuple[str, list[list[str]]]:
        with mock.patch.object(mutator, "run_tests", side_effect=results) as run:
            outcome = mutator.outcome_of(Path("."), ["tests/test_a.py"], list(others), 1.0)
        return outcome, [call.args[1] for call in run.call_args_list]

    def test_a_mutant_the_list_kills_does_not_pay_for_the_other_tests(self):
        self.assertEqual(("fail", [["tests/test_a.py"]]), self._meet("fail"))

    def test_a_mutant_that_escapes_the_list_meets_the_other_tests(self):
        for second, expected in (("fail", "outside"), ("timeout", "timeout"), ("pass", "pass")):
            with self.subTest(second=second):
                outcome, runs = self._meet("pass", second)

                self.assertEqual(expected, outcome)
                self.assertEqual([["tests/test_a.py"], ["tests/test_b.py"]], runs)

    def test_without_other_tests_the_mutant_escapes(self):
        """O pytest sem arquivo nenhum rodaria a pasta inteira."""
        self.assertEqual(("pass", [["tests/test_a.py"]]), self._meet("pass", others=()))


if __name__ == "__main__":
    unittest.main()
