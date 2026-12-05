"""O portao de CRAP do CI (R-908): a allowlist e o veredito de `--fail`.

`tools/quality/crapper.py` roda no CI e barra funcao de `core/` com CRAP >= 10.
Um erro de leitura da allowlist ou de comparacao ali nao derruba teste nenhum --
so deixa de barrar complexidade, calado. Entao o veredito e testado aqui.
"""

from __future__ import annotations

import importlib.util
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401

REPO_ROOT = Path(__file__).resolve().parents[1]
QUALITY = REPO_ROOT / "tools" / "quality"
# Como quando o CI roda `python tools/quality/crapper.py`: a pasta do script entra no
# caminho, e com ela o `allowlists.py` que os tres portoes importam.
if str(QUALITY) not in sys.path:
    sys.path.insert(0, str(QUALITY))
_SPEC = importlib.util.spec_from_file_location("crapper", QUALITY / "crapper.py")
assert _SPEC is not None and _SPEC.loader is not None
crapper = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(crapper)

#: Funcao de cc 12 (1 + 11 `if`). Coberta de ponta a ponta, o CRAP dela e 12.
RUIM = (
    "def ruim(value):\n" + "".join(f"    if value == {n}:\n        return {n}\n" for n in range(11)) + "    return -1\n"
)
#: Funcao de cc 1, para provar que o portao nao reclama de quem esta abaixo.
BOA = "def boa(value):\n    return value\n"


class AllowlistTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(tempfile.mkdtemp(prefix="crapper-allowlist-"))

    def _write(self, text: str) -> Path:
        path = self.directory / "allowlist.txt"
        path.write_text(text, encoding="utf-8")
        return path

    def test_an_entry_with_a_justification_is_allowed(self):
        path = self._write("pgn_live_editor/core/modulo.py:funcao  # tabela de 20 casos, R-999\n")

        self.assertEqual({("pgn_live_editor/core/modulo.py", "funcao"): 1}, crapper.read_allowlist(path))

    def test_an_entry_without_a_justification_is_an_error(self):
        path = self._write("pgn_live_editor/core/modulo.py:funcao\n")

        with self.assertRaises(crapper.AllowlistError) as caught:
            crapper.read_allowlist(path)

        self.assertIn("justificativa", str(caught.exception))
        self.assertIn(":1:", str(caught.exception), "o erro aponta a linha")

    def test_an_empty_justification_after_the_hash_is_an_error(self):
        # `funcao  #` passaria por "tem justificativa" numa leitura por presenca
        # do `#`; o que importa e haver texto depois dele.
        path = self._write("pgn_live_editor/core/modulo.py:funcao  #   \n")

        with self.assertRaises(crapper.AllowlistError):
            crapper.read_allowlist(path)

    def test_the_header_comment_and_blank_lines_are_ignored(self):
        path = self._write("# cabecalho que explica o formato\n\n   \n#\n")

        self.assertEqual({}, crapper.read_allowlist(path))

    def test_an_entry_without_a_function_name_is_an_error(self):
        path = self._write("pgn_live_editor/core/modulo.py  # falta o nome da funcao\n")

        with self.assertRaises(crapper.AllowlistError) as caught:
            crapper.read_allowlist(path)

        self.assertIn("caminho:funcao", str(caught.exception))

    def test_a_backslash_path_is_read_as_the_repository_path(self):
        # Quem copia a linha do relatorio no Windows traz `\`; a chave do portao
        # e sempre a forma com `/`.
        path = self._write("pgn_live_editor\\core\\modulo.py:funcao  # motivo\n")

        self.assertEqual({("pgn_live_editor/core/modulo.py", "funcao"): 1}, crapper.read_allowlist(path))

    # A linha repetida: duas entradas para a mesma chave desculpam a mesma coisa, e
    # o portao de entrada velha so sabe apontar uma delas -- a outra fica no arquivo
    # para sempre, sem nada que a reprove.

    def test_a_repeated_entry_is_an_error(self):
        path = self._write(
            "pgn_live_editor/core/modulo.py:funcao  # tabela de 20 casos, R-999\n"
            "pgn_live_editor/core/modulo.py:funcao  # a mesma excecao, outra vez\n"
        )

        with self.assertRaises(crapper.AllowlistError) as caught:
            crapper.read_allowlist(path)

        self.assertIn("repetida", str(caught.exception))
        self.assertIn(":2:", str(caught.exception), "o erro aponta a segunda ocorrencia")
        self.assertIn("linha 1", str(caught.exception), "e diz onde esta a primeira")

    def test_the_same_function_in_two_spellings_is_repeated(self):
        """O sutil: as duas linhas nao sao iguais, a chave e."""
        path = self._write(
            "pgn_live_editor/core/modulo.py:funcao  # motivo\n"
            "pgn_live_editor\\core\\modulo.py:funcao  # colada do relatorio no Windows\n"
        )

        with self.assertRaises(crapper.AllowlistError) as caught:
            crapper.read_allowlist(path)

        self.assertIn("repetida", str(caught.exception))

    def test_two_entries_for_different_functions_are_not_repeated(self):
        path = self._write(
            "pgn_live_editor/core/modulo.py:uma  # motivo\npgn_live_editor/core/modulo.py:outra  # outro motivo\n"
        )

        self.assertEqual(
            {("pgn_live_editor/core/modulo.py", "uma"): 1, ("pgn_live_editor/core/modulo.py", "outra"): 2},
            crapper.read_allowlist(path),
        )

    def test_the_repository_allowlist_is_readable(self):
        # O arquivo de verdade: uma linha torta nele quebraria o CI, nao a suite.
        allowlist = QUALITY / "crap_allowlist.txt"

        self.assertTrue(allowlist.is_file(), "o portao do CI aponta para este arquivo")
        for module, function in crapper.read_allowlist(allowlist):
            with self.subTest(entry=f"{module}:{function}"):
                self.assertTrue((REPO_ROOT / module).is_file(), "entrada de modulo que nao existe mais")


class GateTests(unittest.TestCase):
    """`--fail` sobre uma arvore de mentira, com a cobertura toda em 100 %."""

    def setUp(self):
        self.directory = Path(tempfile.mkdtemp(prefix="crapper-gate-"))
        self.root = self.directory / "core"
        self.root.mkdir()
        (self.root / "ruim.py").write_text(RUIM, encoding="utf-8")
        (self.root / "boa.py").write_text(BOA, encoding="utf-8")
        self.coverage = self.directory / "coverage.json"
        self.coverage.write_text(
            json.dumps(
                {
                    "files": {
                        str(self.root / "ruim.py"): {
                            "executed_lines": list(range(1, len(RUIM.splitlines()) + 1)),
                            "missing_lines": [],
                        },
                        str(self.root / "boa.py"): {
                            "executed_lines": [1, 2],
                            "missing_lines": [],
                        },
                    }
                }
            ),
            encoding="utf-8",
        )

    def _run(self, *extra: str) -> tuple[int, str, str]:
        argv = ["crapper.py", str(self.coverage), str(self.root), "--threshold", "10", *extra]
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("sys.argv", argv), redirect_stdout(out), redirect_stderr(err):
            code = crapper.main()
        return code, out.getvalue(), err.getvalue()

    def _allowlist(self, text: str) -> str:
        path = self.directory / "allowlist.txt"
        path.write_text(text, encoding="utf-8")
        return str(path)

    def test_a_function_over_the_threshold_fails_the_gate(self):
        code, out, _ = self._run("--fail")

        self.assertEqual(1, code)
        self.assertIn("ruim", out)
        self.assertIn("1 fora da allowlist", out)

    def test_without_fail_the_same_violation_only_reports(self):
        code, out, _ = self._run()

        self.assertEqual(0, code, "sem --fail o crapper e relatorio, nao portao")
        self.assertIn("ruim", out)

    def test_a_tree_with_nothing_over_the_threshold_passes(self):
        (self.root / "ruim.py").unlink()

        code, out, _ = self._run("--fail")

        self.assertEqual(0, code)
        self.assertIn("0 com CRAP >= 10", out)

    def test_an_allowlisted_function_passes_the_gate(self):
        entry = f"{(self.root / 'ruim.py').as_posix()}:ruim  # tabela de 11 casos, some na fase seguinte"

        code, out, _ = self._run("--fail", "--allowlist", self._allowlist(entry + "\n"))

        self.assertEqual(0, code)
        self.assertIn("0 fora da allowlist", out)
        self.assertIn("0 velhas na allowlist", out, "a entrada que desculpa alguem nao e velha")
        self.assertIn("(allowlist)", out, "a funcao desculpada continua no relatorio")

    def test_an_allowlist_entry_for_another_function_does_not_excuse_this_one(self):
        entry = f"{(self.root / 'ruim.py').as_posix()}:outra  # motivo"

        code, _, _ = self._run("--fail", "--allowlist", self._allowlist(entry + "\n"))

        self.assertEqual(1, code)

    def test_an_allowlist_without_a_justification_stops_the_gate(self):
        entry = f"{(self.root / 'ruim.py').as_posix()}:ruim"

        code, _, err = self._run("--fail", "--allowlist", self._allowlist(entry + "\n"))

        self.assertEqual(2, code, "allowlist ilegivel nao e portao verde")
        self.assertIn("justificativa", err)

    def test_a_repeated_allowlist_entry_stops_the_gate(self):
        entry = f"{(self.root / 'ruim.py').as_posix()}:ruim  # tabela de 11 casos"

        code, _, err = self._run("--fail", "--allowlist", self._allowlist(f"{entry}\n{entry}\n"))

        self.assertEqual(2, code, "allowlist que diz a mesma coisa duas vezes nao e portao verde")
        self.assertIn("repetida", err)
        self.assertIn("allowlist.txt:2:", err, "o portao diz qual linha sobrou")
        self.assertIn("linha 1", err)

    # A entrada velha: a excecao sobrevive a divida que a justificava. Sem este
    # portao a allowlist so cresce, e nada mais na suite reprova uma linha que
    # deixou de corresponder a alguma funcao acima do limite.

    def test_an_entry_that_matches_nothing_measured_fails_the_gate(self):
        # A funcao saiu do modulo; a linha dela ficaria listada para sempre.
        (self.root / "ruim.py").unlink()
        entry = f"{(self.root / 'ruim.py').as_posix()}:ruim  # motivo que ja nao vale"

        code, out, _ = self._run("--fail", "--allowlist", self._allowlist(entry + "\n"))

        self.assertEqual(1, code)
        self.assertIn("1 velhas na allowlist", out)
        self.assertIn("allowlist.txt:1:", out, "o portao diz qual linha sobrou")
        self.assertIn("entrada velha", out)

    def test_an_entry_for_a_function_under_the_threshold_is_stale(self):
        """O caso sutil: a funcao continua no modulo, o que caiu foi o CRAP dela."""
        viva = f"{(self.root / 'ruim.py').as_posix()}:ruim  # tabela de 11 casos"
        paga = f"{(self.root / 'boa.py').as_posix()}:boa  # cc 1, nunca passou do limite"

        code, out, _ = self._run("--fail", "--allowlist", self._allowlist(f"{viva}\n{paga}\n"))

        self.assertEqual(1, code, "a entrada viva nao salva a velha")
        self.assertIn("0 fora da allowlist", out, "nenhuma funcao desculpada a mais")
        self.assertIn("1 velhas na allowlist", out)
        self.assertIn("allowlist.txt:2:", out, "o numero e a linha de verdade, nao uma constante")

    def test_without_fail_a_stale_entry_only_reports(self):
        (self.root / "ruim.py").unlink()
        entry = f"{(self.root / 'ruim.py').as_posix()}:ruim  # motivo que ja nao vale"

        code, out, _ = self._run("--allowlist", self._allowlist(entry + "\n"))

        self.assertEqual(0, code, "sem --fail o crapper e relatorio, nao portao")
        self.assertIn("entrada velha", out)

    def test_the_gate_passes_again_once_the_stale_line_goes(self):
        (self.root / "ruim.py").unlink()
        velha = f"{(self.root / 'ruim.py').as_posix()}:ruim  # motivo que ja nao vale"
        self.assertEqual(1, self._run("--fail", "--allowlist", self._allowlist(velha + "\n"))[0])

        code, out, _ = self._run("--fail", "--allowlist", self._allowlist("# so o cabecalho\n"))

        self.assertEqual(0, code)
        self.assertIn("0 velhas na allowlist", out)


if __name__ == "__main__":
    unittest.main()
