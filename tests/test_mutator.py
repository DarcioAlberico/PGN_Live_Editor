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
import unittest
from pathlib import Path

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


if __name__ == "__main__":
    unittest.main()
