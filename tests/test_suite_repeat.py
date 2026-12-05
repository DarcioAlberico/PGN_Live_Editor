"""O medidor de intermitencia da Definicao de pronto (`tools/ci/suite_repeat.py`).

Este script e que responde "a suite fica verde 20 vezes seguidas?". Se ele
errar o veredito, erra para o lado caro: uma intermitencia dada como verde
fecha um criterio da Definicao de pronto que nao esta fechado. E ninguem
notaria, porque a saida dele e justamente o que se le no lugar de olhar as 20
execucoes.

As execucoes de verdade nao acontecem aqui -- rodar a suite dentro da suite
nao termina. O que entra em teste e a decisao: contar, separar intermitencia de
defeito comum, e guardar a saida de quem reprovou.
"""

from __future__ import annotations

import importlib.util
import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401

REPO_ROOT = Path(__file__).resolve().parents[1]
_SPEC = importlib.util.spec_from_file_location("suite_repeat", REPO_ROOT / "tools" / "ci" / "suite_repeat.py")
assert _SPEC is not None and _SPEC.loader is not None
suite_repeat = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(suite_repeat)


def passed(number: int) -> object:
    return suite_repeat.RunResult(number, 0, 1.0, "")


def failed(number: int, tail: str = "1 failed, 1704 passed") -> object:
    return suite_repeat.RunResult(number, 1, 1.0, tail)


class VerdictTests(unittest.TestCase):
    def test_every_run_green_closes_the_criterion(self):
        code, message = suite_repeat.verdict([passed(1), passed(2), passed(3)])

        self.assertEqual(0, code)
        self.assertIn("3 vezes seguidas", message)

    def test_one_run_in_twenty_is_the_intermittency_this_exists_to_catch(self):
        results = [passed(number) for number in range(1, 21)]
        results[13] = failed(14)

        code, message = suite_repeat.verdict(results)

        self.assertEqual(1, code)
        self.assertIn("Intermitencia", message)
        self.assertIn("1 de 20", message)
        self.assertIn("a 14", message, "quem le precisa saber qual execucao caiu")

    def test_every_run_failing_is_reported_as_a_plain_defect(self):
        """Reprovar sempre nao e intermitencia, e o relatorio nao pode confundir as duas."""
        code, message = suite_repeat.verdict([failed(1), failed(2)])

        self.assertEqual(1, code)
        self.assertNotIn("Intermitencia", message)
        self.assertIn("defeito", message)

    def test_a_single_green_run_is_not_called_intermittency_free_by_accident(self):
        code, message = suite_repeat.verdict([passed(1)])

        self.assertEqual(0, code)
        self.assertIn("1 vezes seguidas", message)


class ReportTests(unittest.TestCase):
    def test_the_output_of_a_failed_run_reaches_the_report(self):
        text = suite_repeat.report([passed(1), failed(2, "FAILED tests/test_board.py::test_x")])

        self.assertIn("execucao 2", text)
        self.assertIn("FAILED tests/test_board.py::test_x", text)

    def test_a_green_run_contributes_no_output(self):
        """Guardar a saida das 20 custaria dezenas de MiB sem nada em troca."""
        text = suite_repeat.report([passed(1), passed(2)])

        self.assertNotIn("execucao 1", text)
        self.assertNotIn("execucao 2", text)

    def test_every_run_has_its_line(self):
        text = suite_repeat.report([passed(1), failed(2)])

        self.assertIn("  1/2", text)
        self.assertIn("  2/2", text)
        self.assertIn("FALHOU", text)


class RunOnceTests(unittest.TestCase):
    def _completed(self, code: int, stdout: str):
        return mock.Mock(returncode=code, stdout=stdout, stderr="")

    def test_a_green_run_keeps_no_output(self):
        with mock.patch.object(suite_repeat.subprocess, "run", return_value=self._completed(0, "1705 passed")):
            result = suite_repeat.run_once(1, [])

        self.assertTrue(result.ok)
        self.assertEqual("", result.tail)

    def test_a_failed_run_keeps_the_tail_of_the_output(self):
        output = "\n".join(f"linha {number}" for number in range(100)) + "\nFAILED tests/test_x.py::test_y"

        with mock.patch.object(suite_repeat.subprocess, "run", return_value=self._completed(1, output)):
            result = suite_repeat.run_once(7, [])

        self.assertFalse(result.ok)
        self.assertIn("FAILED tests/test_x.py::test_y", result.tail)
        self.assertEqual(suite_repeat.TAIL_LINES, len(result.tail.splitlines()))
        self.assertNotIn("linha 0", result.tail, "so o fim da saida, nao a suite inteira")

    def test_the_extra_arguments_reach_the_pytest_call(self):
        with mock.patch.object(suite_repeat.subprocess, "run", return_value=self._completed(0, "")) as called:
            suite_repeat.run_once(1, ["-k", "board"])

        command = called.call_args.args[0]
        self.assertEqual(["-q", "-k", "board"], command[-3:])


class MainTests(unittest.TestCase):
    def _main(self, argv: list[str], codes: list[int]) -> tuple[int, str]:
        runs = [suite_repeat.RunResult(number, code, 0.0, "") for number, code in enumerate(codes, start=1)]
        out = io.StringIO()
        with (
            mock.patch.object(suite_repeat.sys, "argv", ["suite_repeat.py", *argv]),
            mock.patch.object(suite_repeat, "run_once", side_effect=runs) as called,
            redirect_stdout(out),
        ):
            code = suite_repeat.main()
        self.called = called
        return code, out.getvalue()

    def test_it_runs_the_suite_as_many_times_as_asked(self):
        code, _out = self._main(["--runs", "3"], [0, 0, 0])

        self.assertEqual(0, code)
        self.assertEqual(3, self.called.call_count)

    def test_one_failure_fails_the_gate(self):
        code, out = self._main(["--runs", "3"], [0, 1, 0])

        self.assertEqual(1, code)
        self.assertIn("Intermitencia", out)

    def test_it_keeps_going_after_a_failure(self):
        """Parar na primeira reprovada daria "1 de 1" e esconderia a taxa."""
        code, out = self._main(["--runs", "4"], [1, 0, 0, 1])

        self.assertEqual(1, code)
        self.assertEqual(4, self.called.call_count)
        self.assertIn("2 de 4", out)

    def test_each_run_is_printed_while_it_goes(self):
        """Meia hora de job sem saida nenhuma parece travado."""
        _code, out = self._main(["--runs", "2"], [0, 0])

        self.assertIn("1/2", out)
        self.assertIn("2/2", out)

    def test_zero_runs_is_refused(self):
        with mock.patch.object(suite_repeat.sys, "argv", ["suite_repeat.py", "--runs", "0"]):
            with self.assertRaises(SystemExit) as caught:
                with redirect_stdout(io.StringIO()):
                    suite_repeat.main()

        self.assertEqual(2, caught.exception.code)


if __name__ == "__main__":
    unittest.main()
