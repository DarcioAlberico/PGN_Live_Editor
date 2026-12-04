"""R-806: o motor nunca sai do diretorio corrente.

`shutil.which` no Windows procura **no diretorio corrente antes do PATH**, e
faz isso mesmo quando se passa `path=` explicito -- ele insere `os.curdir` no
inicio da busca sempre que o nome pedido nao tem pasta. Quem abre um `.pgn` por
duplo clique entrega ao programa o diretorio da pasta clicada: um
`stockfish.exe` deixado ali seria aberto como motor UCI, com o programa ate
esperando 30 s por ele.

Uma entrada vazia ou relativa do PATH tem o mesmo efeito, nos dois sistemas.

Estes testes apagam `NoDefaultCurrentDirectoryInExePath` de proposito: o Git
Bash define essa variavel, e com ela definida o Windows **nao** procura no
diretorio corrente -- o defeito desapareceria so por causa de onde a suite foi
rodada, e o teste passaria sem provar nada.
"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pgn_live_editor.services import engine_service  # noqa: E402
from pgn_live_editor.services.engine_service import ENGINE_ENV_VAR, discover_engine_path  # noqa: E402

CURDIR_VAR = "NoDefaultCurrentDirectoryInExePath"


def plant_engine(folder: Path) -> Path:
    """Um `stockfish` falso, com os dois nomes que a busca tenta."""
    folder.mkdir(parents=True, exist_ok=True)
    executable = folder / "stockfish.exe"
    executable.write_text("", encoding="utf-8")
    executable.chmod(0o755)
    posix_name = folder / "stockfish"
    posix_name.write_text("", encoding="utf-8")
    posix_name.chmod(0o755)
    return executable


class EnginePathSearchTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop(ENGINE_ENV_VAR, None)
        os.environ.pop(CURDIR_VAR, None)

        # `TEMP` so existe no Windows; o `tempfile` acha a pasta temporaria nos dois.
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp(prefix="r806-")))
        self.workdir = self.tmp / "pasta-do-usuario"
        self.workdir.mkdir(parents=True, exist_ok=True)
        self.addCleanup(self._clean)

        # Sem motor em `engine/`, para o teste valer na maquina que tem um.
        bundled = mock.patch.object(engine_service, "bundled_engine_dirs", return_value=[self.tmp / "sem-motor"])
        bundled.start()
        self.addCleanup(bundled.stop)

        self.previous_dir = os.getcwd()
        self.addCleanup(lambda: os.chdir(self.previous_dir))

    def _clean(self):
        import shutil as shutil_module

        shutil_module.rmtree(self.tmp, ignore_errors=True)

    def test_an_executable_in_the_current_directory_is_not_the_engine(self):
        planted = plant_engine(self.workdir)
        empty = self.tmp / "sem-nada"
        empty.mkdir(parents=True, exist_ok=True)
        # PATH com entrada vazia e com "." -- as duas significam diretorio corrente.
        os.environ["PATH"] = f"{os.pathsep}.{os.pathsep}{empty}"
        os.chdir(self.workdir)

        found = discover_engine_path("")

        self.assertEqual("", found, f"a busca escolheu {found!r}, plantado em {planted}")

    def test_an_engine_on_the_path_is_still_found(self):
        folder = self.tmp / "ferramentas"
        planted = plant_engine(folder)
        os.environ["PATH"] = str(folder)
        os.chdir(self.workdir)

        found = discover_engine_path("")

        self.assertTrue(found, "o motor instalado no PATH tem de continuar sendo achado")
        self.assertEqual(Path(planted).parent, Path(found).parent)
        # Caminho absoluto: um relativo deixaria de valer na proxima troca de pasta.
        self.assertTrue(Path(found).is_absolute(), found)


if __name__ == "__main__":
    unittest.main()
