"""A catraca de tipos da `ui/` (R-703): o teto por arquivo só pode cair.

O portão do CI é `tools/ci/mypy_ratchet.py`. Um erro de contagem ou de
comparação ali não derruba teste nenhum, só deixa de barrar tipo quebrado --
então a contagem e o veredito são testados aqui.
"""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

import _isolation  # noqa: F401

_SPEC = importlib.util.spec_from_file_location(
    "mypy_ratchet", Path(__file__).resolve().parents[1] / "tools" / "ci" / "mypy_ratchet.py"
)
assert _SPEC is not None and _SPEC.loader is not None
ratchet = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(ratchet)

SAIDA = """pgn_live_editor\\ui\\board_view.py:70: error: Item "None" of "QWidget | None" has no attribute "x"
pgn_live_editor\\ui\\board_view.py:71: note: By default the bodies of untyped functions are not checked
pgn_live_editor\\ui\\board_view.py:88: error: Need type annotation for "spans"  [var-annotated]
pgn_live_editor/ui/main_window.py:120:5: error: Incompatible types in assignment
Found 3 errors in 2 files (checked 48 source files)
"""


class ParseCountsTests(unittest.TestCase):
    def test_counts_errors_per_file_and_ignores_notes_and_the_summary(self):
        self.assertEqual(
            {"pgn_live_editor/ui/board_view.py": 2, "pgn_live_editor/ui/main_window.py": 1},
            ratchet.parse_counts(SAIDA),
        )

    def test_a_clean_run_counts_nothing(self):
        self.assertEqual({}, ratchet.parse_counts("Success: no issues found in 48 source files\n"))


class CompareTests(unittest.TestCase):
    def test_a_file_at_its_ceiling_passes(self):
        self.assertEqual([], ratchet.compare({"a.py": 4}, {"a.py": 4}))

    def test_a_file_above_its_ceiling_is_refused(self):
        problems = ratchet.compare({"a.py": 5}, {"a.py": 4})

        self.assertEqual(1, len(problems))
        self.assertIn("a catraca nao sobe", problems[0].lower())

    def test_a_file_outside_the_list_may_not_err_at_all(self):
        problems = ratchet.compare({"a.py": 4, "novo.py": 1}, {"a.py": 4})

        self.assertEqual(1, len(problems))
        self.assertIn("novo.py", problems[0])

    def test_a_file_that_improved_demands_the_ceiling_come_down(self):
        # Sem isto o teto fica com folga e um erro novo volta a passar.
        problems = ratchet.compare({"a.py": 2}, {"a.py": 4})

        self.assertEqual(1, len(problems))
        self.assertIn("--update", problems[0])

    def test_a_file_that_left_the_list_demands_the_line_be_removed(self):
        problems = ratchet.compare({}, {"a.py": 4})

        self.assertEqual(1, len(problems))
        self.assertIn("a.py", problems[0])


class RepositoryBaselineTests(unittest.TestCase):
    def test_the_recorded_baseline_only_lists_files_that_still_err(self):
        paths, baseline = ratchet.read_config()

        self.assertEqual(["pgn_live_editor/ui"], paths)
        self.assertTrue(baseline, "a catraca vazia significa ui/ limpa: mova-a para [tool.mypy] files")
        for path, ceiling in baseline.items():
            with self.subTest(path=path):
                self.assertGreater(ceiling, 0, "arquivo zerado sai da lista e passa a ser obrigatorio")
                self.assertTrue(path.startswith("pgn_live_editor/ui/"), "a catraca cobre so a ui/")
                self.assertTrue((Path(ratchet.REPO_ROOT) / path).is_file(), "arquivo da catraca que nao existe mais")


if __name__ == "__main__":
    unittest.main()
