"""Diagnostico: o que o suporte precisa saber, sem nunca levar o texto do livro."""

from __future__ import annotations

import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401

from pgn_live_editor.__main__ import main
from pgn_live_editor.chess_diagram_ocr.checkpoint import BUNDLED_MODEL_SHA256
from pgn_live_editor.chess_diagram_ocr.config import DEFAULT_MODEL_PATH
from pgn_live_editor.services.diagnostics import build_diagnostic_report
from pgn_live_editor.services.diagram_ocr import MODEL_PATH_ENV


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
