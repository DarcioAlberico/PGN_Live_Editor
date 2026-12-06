"""A casca comum dos tres portoes de `tools/quality/`: o que ela decide, decide uma vez.

`allowlists.py` guarda o que o crapper, o dryer e o conf_tests fazem igual em volta
da medicao: as duas opcoes de linha de comando, a allowlist que nao abre, a entrada
que envelheceu, a linha que a reprova e o codigo de saida. Cada portao tem seu teste
de ponta a ponta (`test_crapper.py`, `test_dryer.py`, `test_conf_tests.py`); aqui
ficam as regras em si, uma a uma, porque um erro em qualquer uma delas sai calado nos
tres de uma vez -- um portao que deixa de reprovar continua verde.
"""

from __future__ import annotations

import argparse
import importlib.util
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import _isolation  # noqa: F401

REPO_ROOT = Path(__file__).resolve().parents[1]
QUALITY = REPO_ROOT / "tools" / "quality"
# Como quando o CI roda `python tools/quality/dryer.py`: a pasta do script entra no
# caminho, e com ela o `allowlists.py` que os tres portoes importam.
if str(QUALITY) not in sys.path:
    sys.path.insert(0, str(QUALITY))
_SPEC = importlib.util.spec_from_file_location("allowlists", QUALITY / "allowlists.py")
assert _SPEC is not None and _SPEC.loader is not None
allowlists = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(allowlists)


class ReadOrComplainTests(unittest.TestCase):
    """`--allowlist` ausente, legivel e torta -- os tres caminhos de entrada do portao."""

    def setUp(self):
        self.directory = Path(tempfile.mkdtemp(prefix="allowlists-read-"))

    def _read(self, path: Path) -> dict[str, int]:
        return allowlists.collect(path, lambda line: (line.entry.strip(), line.number))

    def _write(self, text: str) -> Path:
        path = self.directory / "allowlist.txt"
        path.write_text(text, encoding="utf-8")
        return path

    def test_without_an_allowlist_the_gate_measures_with_no_exceptions(self):
        chamadas = []

        allowed = allowlists.read_or_complain(None, lambda path: chamadas.append(path) or {"x": 1})

        self.assertEqual({}, allowed)
        self.assertEqual([], chamadas, "sem caminho o portao nao abre arquivo nenhum")

    def test_a_readable_allowlist_comes_back_as_the_reader_read_it(self):
        path = self._write("primeira  # motivo\nsegunda  # outro motivo\n")

        self.assertEqual({"primeira": 1, "segunda": 2}, allowlists.read_or_complain(path, self._read))

    def test_a_crooked_allowlist_comes_back_as_none_with_the_reason_on_stderr(self):
        # Quem chama devolve 2: um portao que nao sabe ler suas excecoes nao e verde.
        path = self._write("entrada sem justificativa\n")
        err = io.StringIO()

        with redirect_stderr(err):
            allowed = allowlists.read_or_complain(path, self._read)

        self.assertIsNone(allowed)
        self.assertIn("justificativa", err.getvalue())
        self.assertIn("allowlist.txt:1:", err.getvalue(), "o erro aponta a linha a editar")

    def test_the_reason_goes_to_stderr_and_not_to_the_report(self):
        path = self._write("entrada sem justificativa\n")
        out, err = io.StringIO(), io.StringIO()

        with redirect_stdout(out), redirect_stderr(err):
            allowlists.read_or_complain(path, self._read)

        self.assertEqual("", out.getvalue(), "o relatorio e stdout; erro de leitura nao e relatorio")
        self.assertNotEqual("", err.getvalue())


class StaleEntriesTests(unittest.TestCase):
    """A entrada velha: a excecao que sobreviveu ao que a justificava."""

    def test_an_entry_that_matches_something_measured_is_not_stale(self):
        self.assertEqual([], allowlists.stale_entries({("a.py", "f"): 1}, {("a.py", "f")}))

    def test_an_entry_that_matches_nothing_measured_is_stale(self):
        self.assertEqual([(1, ("a.py", "f"))], allowlists.stale_entries({("a.py", "f"): 1}, set()))

    def test_the_entry_keeps_the_line_it_came_from(self):
        # E por esse numero que o relatorio diz qual linha tirar.
        allowed = {("a.py", "f"): 7}

        self.assertEqual([(7, ("a.py", "f"))], allowlists.stale_entries(allowed, set()))

    def test_the_stale_entries_come_in_the_order_of_their_lines(self):
        """Quem le o relatorio tira as linhas de baixo para cima, e precisa delas em ordem."""
        allowed = {("c.py", "h"): 9, ("a.py", "f"): 2, ("b.py", "g"): 5}

        self.assertEqual([2, 5, 9], [number for number, _ in allowlists.stale_entries(allowed, set())])

    def test_a_live_entry_does_not_save_a_stale_one(self):
        allowed = {("a.py", "f"): 1, ("b.py", "g"): 2}

        self.assertEqual([(2, ("b.py", "g"))], allowlists.stale_entries(allowed, {("a.py", "f")}))

    def test_an_empty_allowlist_has_nothing_stale(self):
        self.assertEqual([], allowlists.stale_entries({}, {("a.py", "f")}))


class VerdictTests(unittest.TestCase):
    """O codigo de saida: 0 passou, 1 reprovou, e so com `--fail`."""

    def test_nothing_to_report_passes(self):
        self.assertEqual(0, allowlists.verdict(True, [], []))

    def test_a_violation_fails_the_gate(self):
        self.assertEqual(1, allowlists.verdict(True, ["uma funcao acima do limite"], []))

    def test_a_stale_entry_alone_fails_the_gate(self):
        """O sutil: nada violou a medida, e a allowlist ficou com uma linha paga."""
        self.assertEqual(1, allowlists.verdict(True, [], [(1, ("a.py", "f"))]))

    def test_without_fail_the_measurer_is_a_report_and_not_a_gate(self):
        violations = ["uma funcao acima do limite"]
        stale = [(1, ("a.py", "f"))]

        self.assertEqual(0, allowlists.verdict(False, violations, stale))


class SummaryTests(unittest.TestCase):
    def test_the_summary_ends_with_the_two_numbers_that_decide_the_verdict(self):
        head = "120 funcoes, 3 com CRAP >= 10"

        linha = allowlists.summary(head, ["uma", "outra"], [(1, ("a.py", "f"))])

        self.assertEqual("120 funcoes, 3 com CRAP >= 10, 2 fora da allowlist, 1 velhas na allowlist", linha)

    def test_a_gate_with_nothing_to_report_says_so_in_the_same_sentence(self):
        linha = allowlists.summary("120 funcoes, 0 com CRAP >= 10", [], [])

        self.assertIn("0 fora da allowlist", linha)
        self.assertIn("0 velhas na allowlist", linha)


class StaleReportTests(unittest.TestCase):
    """As linhas de entrada velha: o formato que editor e terminal sabem abrir."""

    def test_the_line_points_at_the_file_and_the_line_to_remove(self):
        # O caminho sai como o sistema o escreve -- e o que o terminal sabe abrir.
        allowlist = Path("tools/quality/crap_allowlist.txt")

        linha = allowlists.stale_line(allowlist, 12, "o motivo")

        self.assertEqual(f"{allowlist}:12: entrada velha -- o motivo", linha)

    def _report(self, floor: float, stale: list[tuple[int, str]]) -> str:
        out = io.StringIO()
        with redirect_stdout(out):
            allowlists.report_stale(Path("allowlist.txt"), floor, stale, lambda key: key)
        return out.getvalue()

    def test_the_report_names_the_measure_the_entry_fell_under(self):
        saida = self._report(10.0, [(3, "a.py:f")])

        self.assertEqual(
            "allowlist.txt:3: entrada velha -- nada medido acima de 10 corresponde a a.py:f; tire a linha\n", saida
        )

    def test_a_whole_floor_loses_its_trailing_zero(self):
        """`--threshold 10` e `--threshold 10.0` sao o mesmo limite, e o relatorio diz um so."""
        self.assertIn("acima de 10 ", self._report(10.0, [(1, "a.py:f")]))

    def test_a_fractional_floor_keeps_its_digits(self):
        self.assertIn("acima de 0.8 ", self._report(0.8, [(1, "a.py:f")]))

    def test_nothing_stale_prints_nothing(self):
        self.assertEqual("", self._report(10.0, []))

    def test_every_stale_entry_gets_its_own_line(self):
        saida = self._report(10.0, [(1, "a.py:f"), (2, "b.py:g")])

        self.assertEqual(["allowlist.txt:1", "allowlist.txt:2"], [linha[:15] for linha in saida.splitlines()])


class GateArgumentTests(unittest.TestCase):
    """`--fail` e `--allowlist`, as duas opcoes que fazem de um medidor um portao."""

    def _parse(self, *argv: str) -> argparse.Namespace:
        parser = argparse.ArgumentParser()
        allowlists.add_gate_arguments(parser, fail="reprova", allowlist="as excecoes")
        return parser.parse_args(list(argv))

    def test_without_the_flags_the_measurer_only_reports(self):
        args = self._parse()

        self.assertFalse(args.fail)
        self.assertIsNone(args.allowlist, "sem o arquivo o portao mede sem excecao nenhuma")

    def test_fail_turns_the_measurer_into_a_gate(self):
        self.assertTrue(self._parse("--fail").fail)

    def test_the_allowlist_comes_back_as_a_path(self):
        args = self._parse("--allowlist", "tools/quality/crap_allowlist.txt")

        self.assertEqual(Path("tools/quality/crap_allowlist.txt"), args.allowlist)


if __name__ == "__main__":
    unittest.main()
