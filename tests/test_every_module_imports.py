"""Todo modulo do pacote importa (O-05 e O-10 da docs/AUDITORIA_2026-11.md).

O-05: `chess_diagram_ocr/service.py` importava `.dataset`, um modulo que nunca
veio para este repositorio, e ninguem percebeu -- O-10 diz por que: nenhum teste
importava todos os modulos, e o importador so reclama de quem alguem importa.

**Processo filho.** Importar o pacote inteiro aqui deixaria torch, OpenCV, numpy
e PyMuPDF em `sys.modules` do processo do pytest, e os testes que provam o import
tardio (R-405, `test_startup_imports.py`) passariam sem valer nada. O filho roda
com `-c` e `cwd` na raiz do projeto, como o `test_startup_imports.py`: assim o
`sys.path[0]` e a raiz, e o que importa e **esta** copia do pacote, nao a
instalada no venv. O filho confere isso antes de qualquer import e desiste com
`RAIZ_ERRADA` se nao for.

**Descoberta pelo disco e pelo pkgutil.** `core/` e `ui/` nao tem `__init__.py`:
sao pacotes de namespace, e `pkgutil.iter_modules` nao enxerga pacote de
namespace. So com `walk_packages` ficariam de fora o `core/` e a `ui/` inteiros,
85 dos 130 modulos (contados em 2026-12-04). A varredura do disco e que cobre os
dois, e o `walk_packages` fica para o que for importavel sem ser um `.py` na
arvore.

**Extra opcional.** Um `ImportError` cuja raiz e `numpy`, `cv2`, `pymupdf`/`fitz`,
`torch`/`torchvision` ou `winrt` vira PULOU com o nome do extra que falta: o job
`test` do CI nao instala nenhum deles. Qualquer outro erro e falha, inclusive
`ImportError` de modulo do proprio pacote -- que e justamente o O-05.
"""

from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path

import _isolation  # noqa: F401

PROJECT_ROOT = Path(__file__).resolve().parents[1]

PROBE = """
import importlib
import pkgutil
import sys
from pathlib import Path

sys.path.insert(0, "tests")
import _isolation

EXTRAS = {"numpy", "cv2", "fitz", "pymupdf", "torch", "torchvision", "winrt"}

import pgn_live_editor

raiz = Path("pgn_live_editor").resolve()
if Path(pgn_live_editor.__file__).resolve().parent != raiz:
    raise SystemExit("RAIZ_ERRADA " + pgn_live_editor.__file__)

nomes = set()
for arquivo in raiz.rglob("*.py"):
    partes = arquivo.relative_to(raiz.parent).with_suffix("").parts
    if partes[-1] == "__init__":
        partes = partes[:-1]
    nomes.add(".".join(partes))
for info in pkgutil.walk_packages(pgn_live_editor.__path__, "pgn_live_editor.", onerror=lambda nome: None):
    nomes.add(info.name)

for nome in sorted(nomes):
    try:
        importlib.import_module(nome)
    except BaseException as exc:
        faltando = (getattr(exc, "name", None) or "").split(".")[0]
        if isinstance(exc, ImportError) and faltando in EXTRAS:
            print("PULOU " + nome + " (extra ausente: " + faltando + ")", flush=True)
        else:
            print("FALHOU " + nome + " " + type(exc).__name__ + ": " + str(exc), flush=True)
    else:
        print("OK " + nome, flush=True)
"""


class EveryModuleImportsTests(unittest.TestCase):
    def test_every_module_in_the_package_imports(self):
        completed = subprocess.run(
            [sys.executable, "-c", PROBE],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            timeout=600,
            check=False,
            env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        )

        # Codigo de saida antes das linhas: um modulo que mata o interpretador
        # (ou a raiz errada) nao imprime FALHOU nenhum.
        self.assertEqual(0, completed.returncode, completed.stderr[-2000:])
        linhas = completed.stdout.splitlines()
        self.assertEqual([], [linha for linha in linhas if linha.startswith("FALHOU")])

        vistos = {linha.split()[1] for linha in linhas}
        # Os dois pacotes de namespace. Se a descoberta voltar a depender so do
        # pkgutil, estes modulos desaparecem e o teste fica verde sem provar nada.
        self.assertIn("pgn_live_editor.core.parser", vistos)
        self.assertIn("pgn_live_editor.ui.main_window", vistos)


if __name__ == "__main__":
    unittest.main()
