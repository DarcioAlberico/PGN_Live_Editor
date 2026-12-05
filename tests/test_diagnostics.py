"""Diagnostico: o que o suporte precisa saber, sem nunca levar o texto do livro."""

from __future__ import annotations

import hashlib
import importlib.util
import os
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401

from pgn_live_editor.__main__ import main
from pgn_live_editor.chess_diagram_ocr.checkpoint import BUNDLED_MODEL_SHA256
from pgn_live_editor.chess_diagram_ocr.config import DEFAULT_MODEL_PATH
from pgn_live_editor.services.diagnostics import DIAGRAM_OCR_PACKAGES, build_diagnostic_report
from pgn_live_editor.services.diagram_ocr import MODEL_PATH_ENV

PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"
#: Quem instala a roda da esquerda importa o modulo da direita. O resto do extra
#: tem o mesmo nome dos dois lados.
MODULE_OF_DISTRIBUTION = {"opencv-python": "cv2"}


class DiagnosticReportTests(unittest.TestCase):
    def test_the_optional_parts_are_reported(self):
        with (
            mock.patch("pgn_live_editor.services.engine_service.discover_engine_path", return_value="C:/motor/sf.exe"),
            mock.patch(
                "pgn_live_editor.services.text_ocr.text_ocr_unavailable_reason",
                return_value="faltam os pacotes do extra 'text-ocr'",
            ),
        ):
            report = build_diagnostic_report()

        self.assertIn("Motor de xadrez: C:/motor/sf.exe", report)
        self.assertIn("OCR de texto: indisponível", report)
        self.assertIn("text-ocr", report)

    def test_an_available_ocr_is_said_without_a_reason(self):
        with mock.patch("pgn_live_editor.services.text_ocr.text_ocr_unavailable_reason", return_value=""):
            self.assertIn("OCR de texto: disponível (Windows)", build_diagnostic_report())

    def test_missing_engine_is_said_plainly(self):
        with mock.patch("pgn_live_editor.services.engine_service.discover_engine_path", return_value=""):
            self.assertIn("Motor de xadrez: nenhum encontrado", build_diagnostic_report())

    def test_a_broken_optional_part_does_not_break_the_report(self):
        with mock.patch(
            "pgn_live_editor.services.text_ocr.text_ocr_unavailable_reason", side_effect=RuntimeError("winrt")
        ):
            self.assertIn("OCR de texto: erro (winrt)", build_diagnostic_report())


class DiagramReaderPartTests(unittest.TestCase):
    """Se **este** programa le diagrama, dito em uma linha.

    Sao dois executaveis do mesmo spec, e o leve e o completo menos o leitor. A
    unica diferenca visivel era o tamanho da pasta (121 MiB contra 717 MiB), e e o
    `--diagnostico` que o suporte pede, nao a pasta.
    """

    @staticmethod
    def _extra_missing(*absent: str):
        """`find_spec` dizendo que faltam so os nomes dados; os outros do extra estao ai.

        Fixar os cinco de uma vez e o que faz a mensagem ser a mesma na maquina de
        quem desenvolve (que nao tem nenhum deles), no CI e no exe completo (que
        tem todos). Nome de fora do extra continua respondendo a verdade.
        """
        real = importlib.util.find_spec
        installed = mock.Mock(name="ModuleSpec")

        def fake(name, package=None):
            if name in DIAGRAM_OCR_PACKAGES:
                return None if name in absent else installed
            return real(name, package)

        return mock.patch("importlib.util.find_spec", side_effect=fake)

    def test_the_whole_extra_present_is_said_in_one_line(self):
        with self._extra_missing():
            self.assertIn("Leitor de diagramas: disponível", build_diagnostic_report())

    def test_what_is_missing_is_named_one_by_one(self):
        with self._extra_missing("torch", "numpy"):
            report = build_diagnostic_report()

        self.assertIn("Leitor de diagramas: indisponível — faltam torch, numpy", report)
        self.assertIn("uv sync --extra diagram-ocr", report)

    def test_a_frozen_light_package_points_at_the_other_download(self):
        """Num `.exe` nao ha o que instalar: o congelado so importa do proprio pacote."""
        with self._extra_missing(*DIAGRAM_OCR_PACKAGES), mock.patch.object(sys, "frozen", True, create=True):
            report = build_diagnostic_report()

        self.assertIn("Leitor de diagramas: indisponível", report)
        self.assertIn("pacote completo", report)
        self.assertNotIn("uv sync", report)

    def test_the_report_does_not_import_the_packages_it_reports(self):
        """Os cinco pacotes estao no `sys.path` e **explodem** se importados.

        E o seam exato da promessa: achar o modulo nao e carrega-lo. Carregar o
        torch custa segundos e 365 MiB de DLL, e o diagnostico e o que se pede
        quando o ambiente esta incompleto -- ele nao pode depender da peca que
        pode estar quebrada. Um relatorio que trocasse `find_spec` por um `import`
        morre aqui, em vez de so ficar lento no dia em que alguem reclamar.
        """
        with tempfile.TemporaryDirectory() as folder:
            for name in DIAGRAM_OCR_PACKAGES:
                (Path(folder) / f"{name}.py").write_text(
                    f'raise AssertionError("o diagnostico importou o {name}")\n', encoding="utf-8"
                )
            # Os de verdade saem do `sys.modules` pela duracao do teste: num ambiente
            # com o extra instalado, um modulo ja importado nem consultaria o `sys.path`,
            # e a prova nao valeria nada justamente onde ela importa.
            saved = {name: sys.modules.pop(name, None) for name in DIAGRAM_OCR_PACKAGES}
            sys.path.insert(0, folder)
            importlib.invalidate_caches()
            try:
                report = build_diagnostic_report()
            finally:
                sys.path.remove(folder)
                for name, module in saved.items():
                    sys.modules.pop(name, None)
                    if module is not None:
                        sys.modules[name] = module
                importlib.invalidate_caches()

        self.assertIn("Leitor de diagramas: disponível", report)

    @unittest.skipUnless(PYPROJECT.is_file(), "pyproject.toml fora do alcance")
    def test_the_list_is_the_diagram_ocr_extra(self):
        """A lista do relatorio e o extra do `pyproject`, nome por nome.

        Uma dependencia nova no extra sem uma linha aqui daria um "disponível"
        falso: o relatorio diria que ha leitor e a leitura morreria no import.
        """
        extra = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["project"]["optional-dependencies"]
        distributions = [
            requirement.split(">")[0].split("=")[0].split(";")[0].strip() for requirement in extra["diagram-ocr"]
        ]

        self.assertEqual(
            sorted(MODULE_OF_DISTRIBUTION.get(name, name) for name in distributions),
            sorted(DIAGRAM_OCR_PACKAGES),
        )


class DiagnosticModelTests(unittest.TestCase):
    """O modelo de diagramas no diagnostico (R-807).

    Ele nao vai mais no wheel, entao o relatorio e o lugar onde se descobre se o
    programa achou o arquivo, qual arquivo achou e se e o modelo embutido."""

    def test_the_model_in_use_is_named_with_its_sha256(self):
        with tempfile.TemporaryDirectory() as folder:
            model = Path(folder) / "meu_modelo.pt"
            model.write_bytes(b"pesos")
            with mock.patch.dict(os.environ, {MODEL_PATH_ENV: str(model)}):
                report = build_diagnostic_report()

        self.assertIn("meu_modelo.pt", report)
        self.assertIn(f"sha256 {hashlib.sha256(b'pesos').hexdigest()}", report)
        self.assertIn("modelo de fora", report)

    def test_a_missing_model_says_what_is_missing_and_how_to_point_at_one(self):
        with tempfile.TemporaryDirectory() as folder:
            missing = Path(folder) / "nao-existe.pt"
            with mock.patch.dict(os.environ, {MODEL_PATH_ENV: str(missing)}):
                report = build_diagnostic_report()

        self.assertIn("ausente", report)
        self.assertIn(str(missing), report)
        self.assertIn(MODEL_PATH_ENV, report)

    @unittest.skipUnless(DEFAULT_MODEL_PATH.exists(), "modelo embutido ausente")
    def test_the_model_that_comes_with_the_program_is_recognized_as_such(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(MODEL_PATH_ENV, None)
            report = build_diagnostic_report()

        self.assertIn(DEFAULT_MODEL_PATH.name, report)
        self.assertIn(f"sha256 {BUNDLED_MODEL_SHA256}", report)
        self.assertIn("o modelo que acompanha o programa", report)


class DiagnosticCommandLineTests(unittest.TestCase):
    def test_the_flag_writes_the_report_without_opening_a_window(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "diag.txt"
            with (
                mock.patch.object(sys, "argv", ["pgn-live-editor", "--diagnostico", str(target)]),
                mock.patch("PyQt6.QtWidgets.QApplication") as application,
                self.assertRaises(SystemExit) as raised,
            ):
                main()

            self.assertEqual(0, raised.exception.code)
            application.assert_not_called()
            self.assertIn("PGN Live Editor — diagnóstico", target.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
