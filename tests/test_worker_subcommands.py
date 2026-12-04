"""Subprocessos que funcionam no executavel congelado (R-304, SPEC_V3 §4.4).

S-11: os workers chamavam `[sys.executable, "-m", "pgn_live_editor.services..."]`.
No exe do PyInstaller `sys.executable` e o proprio programa: `-m` nao existe
la, o filho abria uma **segunda janela** do editor e o OCR nunca respondia.
"""

from __future__ import annotations

import io
import os
import subprocess
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401

from pgn_live_editor.services.worker_commands import WORKER_MODULES, run_worker, worker_command

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class CommandTests(unittest.TestCase):
    def test_from_source_the_child_runs_the_package_entry_point(self):
        with mock.patch.object(sys, "frozen", False, create=True):
            command = worker_command("diagram-ocr", "a.pdf", "3")

        self.assertEqual([sys.executable, "-m", "pgn_live_editor", "--worker", "diagram-ocr", "a.pdf", "3"], command)

    def test_frozen_the_child_is_the_executable_itself(self):
        with mock.patch.object(sys, "frozen", True, create=True):
            command = worker_command("full-pdf", "a.pdf")

        self.assertEqual([sys.executable, "--worker", "full-pdf", "a.pdf"], command)

    def test_an_unknown_worker_is_a_programming_error(self):
        with self.assertRaises(ValueError):
            worker_command("nao-existe")


class DispatchTests(unittest.TestCase):
    def run_entry_point(self, *args: str) -> subprocess.CompletedProcess[str]:
        probe = (
            "import sys, runpy\n"
            f"sys.argv = ['pgn_live_editor', *{list(args)!r}]\n"
            "try:\n"
            "    runpy.run_module('pgn_live_editor', run_name='__main__')\n"
            "except SystemExit as exc:\n"
            "    code = exc.code\n"
            "else:\n"
            "    code = 0\n"
            "print('QT=' + str('PyQt6.QtWidgets' in sys.modules))\n"
            "raise SystemExit(code)\n"
        )
        return subprocess.run(
            [sys.executable, "-c", probe],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )

    def test_each_worker_answers_without_starting_the_interface(self):
        for name in WORKER_MODULES:
            with self.subTest(worker=name):
                completed = self.run_entry_point("--worker", name, "--help")

                self.assertEqual(0, completed.returncode, completed.stderr[-500:])
                if name != "warm-up":  # o aquecimento nao recebe argumentos
                    self.assertIn("--output", completed.stdout)
                self.assertIn("QT=False", completed.stdout)

    def test_an_unknown_worker_fails_without_a_window(self):
        completed = self.run_entry_point("--worker", "nao-existe")

        self.assertEqual(2, completed.returncode)
        self.assertIn("nao-existe", completed.stderr)
        self.assertIn("QT=False", completed.stdout)


#: Mensagem com acento e trema, como as do OCR (`diagram_ocr._torch_error_message`).
ACCENTED_FAILURE = "Falha no OCR da página 3: não foi possível carregar o modelo (Ü)"

#: Roda `run_worker` com um worker cujo `main` levanta, e devolve o codigo de saida.
#: O modulo e montado na hora para nao depender de nenhum extra estar instalado.
RAISING_WORKER = """
import sys, types
module = types.ModuleType("worker_que_levanta")
def main(argv):
    raise RuntimeError(sys.argv[1])
module.main = main
sys.modules["worker_que_levanta"] = module
from pgn_live_editor.services.worker_commands import WORKER_MODULES, run_worker
WORKER_MODULES["levanta"] = "worker_que_levanta"
raise SystemExit(run_worker(["levanta"]))
"""


class FailingWorkerTests(unittest.TestCase):
    """O filho relata falha por `stderr` e codigo de saida, nunca por janela.

    No exe `--windowed` a excecao que escapa do script nao para no `stderr`: o
    bootloader do PyInstaller abre a caixa modal "Unhandled exception in script"
    e o processo fica preso nela. O pai lanca o filho com `CREATE_NO_WINDOW`,
    entao ninguem ve a caixa nem tem onde clicar, e o usuario espera os 300 s do
    prazo do pai para receber "tempo esgotado" em vez da mensagem que diz o que
    falta (R-702). Do codigo-fonte isto nao aparece, e por isso passou.
    """

    def raising_worker(self):
        """Um modulo de worker cujo `main` levanta, montado sem arquivo nenhum."""

        def main(argv):
            raise RuntimeError(ACCENTED_FAILURE)

        module = types.ModuleType("worker_que_levanta")
        module.main = main
        return module

    def test_a_worker_that_raises_becomes_an_exit_code_and_a_traceback(self):
        captured = io.StringIO()
        with (
            mock.patch.dict(WORKER_MODULES, {"levanta": "worker_que_levanta"}),
            mock.patch.dict(sys.modules, {"worker_que_levanta": self.raising_worker()}),
            mock.patch.object(sys, "stderr", captured),
        ):
            code = run_worker(["levanta"])

        self.assertEqual(1, code)
        reported = captured.getvalue()
        self.assertIn("RuntimeError", reported)
        self.assertIn(ACCENTED_FAILURE, reported)
        self.assertIn("Traceback", reported)

    def test_a_stderr_that_cannot_be_reconfigured_does_not_break_the_report(self):
        """`io.StringIO` nao tem `reconfigure`; o relato tem de sair igual."""
        captured = io.StringIO()
        self.assertFalse(hasattr(captured, "reconfigure"))

        with (
            mock.patch.dict(WORKER_MODULES, {"levanta": "worker_que_levanta"}),
            mock.patch.dict(sys.modules, {"worker_que_levanta": self.raising_worker()}),
            mock.patch.object(sys, "stderr", captured),
        ):
            code = run_worker(["levanta"])

        self.assertEqual(1, code)
        self.assertIn(ACCENTED_FAILURE, captured.getvalue())

    def test_a_worker_that_raises_without_any_stderr_still_exits_nonzero(self):
        """Exe `--windowed` aberto sem canos: `sys.stderr` e `None`.

        Nao ha onde escrever o traceback, mas o codigo de saida tem de sair --
        e o unico sinal que resta, e e nele que o pai se apoia.
        """
        with (
            mock.patch.dict(WORKER_MODULES, {"levanta": "worker_que_levanta"}),
            mock.patch.dict(sys.modules, {"worker_que_levanta": self.raising_worker()}),
            mock.patch.object(sys, "stderr", None),
            mock.patch.object(sys, "stdout", None),
        ):
            code = run_worker(["levanta"])

        self.assertEqual(1, code)

    def test_the_child_writes_the_accent_in_utf8_even_on_a_cp1252_machine(self):
        """A ponta do filho: `run_worker` poe o proprio `stderr` em UTF-8.

        `PYTHONIOENCODING=cp1252` fixa a pagina de codigo ANSI que e o padrao
        de fabrica do Windows, e o filho e lancado por `subprocess` cru, **sem**
        o `PYTHONIOENCODING=utf-8` que `run_process` impoe: o que esta sendo
        conferido aqui e so a garantia do lado do filho. E ela que vale no exe
        congelado, onde o bootloader do PyInstaller ignora as variaveis
        `PYTHON*` (`PyConfig_InitIsolatedConfig`).
        """
        completed = subprocess.run(
            [sys.executable, "-c", RAISING_WORKER, ACCENTED_FAILURE],
            cwd=PROJECT_ROOT,
            env=dict(os.environ, PYTHONIOENCODING="cp1252"),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            check=False,
        )

        self.assertEqual(1, completed.returncode, completed.stderr[-800:])
        self.assertIn(ACCENTED_FAILURE, completed.stderr)
        self.assertNotIn("�", completed.stderr)


if __name__ == "__main__":
    unittest.main()
