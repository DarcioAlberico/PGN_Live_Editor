"""Caminhos com acento e espaco, no sistema em que o programa roda (Q-05, R-702).

O produto e Windows-first, e o CI rodava so em `ubuntu-latest`: um caminho como
`Análises Ü/Sem título.plez` -- o nome que o proprio programa sugere para um
trabalho sem titulo -- nunca passava por teste no sistema do usuario. Os testes
que havia cobriam texto com acento **dentro** do arquivo (`test_project_service`
`test_accented_text_survives_the_zip`), nao o acento no **caminho**.

O caminho e outro problema. No Windows ele passa por `mkstemp` (o temporario de
`durable_io` leva o nome do destino no prefixo), por `os.replace`, pela cadeia
de `.bak`, pelo JSON dos recentes, pelo `origin_path` do snapshot de
recuperacao e pela linha de comando de um subprocesso. Cada um desses tem seu
jeito de trocar `í` por `?`.

A pasta de teste usa acento, trema e espaco de proposito: o espaco pega
comando montado sem aspas, o acento pega a pagina de codigo ANSI e o trema pega
normalizacao Unicode.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401

from pgn_live_editor.core.substitutions import SCOPE_PREFIX, Dictionary, Substitution
from pgn_live_editor.services.project_service import (
    Project,
    ProjectMeta,
    ProjectState,
    load_project,
    load_recent_files,
    remember_recent_file,
    save_project,
)
from pgn_live_editor.services.recovery import orphan_snapshots, restore_project
from pgn_live_editor.services.worker_host import run_process

PROJECT_ROOT = Path(__file__).resolve().parent.parent

#: Pasta e arquivo com acento, trema e espaco.
ACCENTED_DIR = "Análises Ü"
UNTITLED = "Sem título.plez"

BOOK_TEXT = '[Event "XIV Campeonato Soviético"]\n\n{Defesa Siciliana} 1.e4 c5 2.Nf3 d6\n'


def rich_project() -> Project:
    """Um projeto com as cinco partes preenchidas: salvar e reabrir tem de trazer tudo."""
    return Project(
        raw_text=BOOK_TEXT,
        meta=ProjectMeta(title="Análises de Smyslov", author="V. Smyslov", source="Livro Ü"),
        header_template={"Event": "Campeonato Soviético", "Site": "Moscou"},
        dictionary=Dictionary([Substitution(pattern="tD", replacement="N", scope=SCOPE_PREFIX)]),
        state=ProjectState(cursor_position=42, completed_games=[0, 3]),
    )


class AccentedPathTestCase(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory(prefix="acentos-")
        self.addCleanup(self._temp.cleanup)
        self.directory = Path(self._temp.name) / ACCENTED_DIR
        self.directory.mkdir()
        self.target = self.directory / UNTITLED


class ProjectAtAnAccentedPathTests(AccentedPathTestCase):
    def test_a_saved_project_reopens_from_the_accented_path(self):
        path = save_project(rich_project(), self.target)

        reopened = load_project(path)

        self.assertEqual(self.target, path)
        self.assertEqual(BOOK_TEXT, reopened.raw_text)
        self.assertEqual("Análises de Smyslov", reopened.meta.title)
        self.assertEqual({"Event": "Campeonato Soviético", "Site": "Moscou"}, reopened.header_template)
        self.assertEqual([0, 3], reopened.state.completed_games)
        self.assertEqual(self.target, reopened.path)
        self.assertEqual([], reopened.load_warnings)

    def test_the_accented_name_survives_a_listing_of_the_directory(self):
        """O nome no disco e o nome pedido, caractere a caractere.

        Um `í` que volta da listagem como `i` + acento combinante (NFD) abre o
        arquivo pelo caminho que o programa guardou e some da lista de recentes.
        """
        save_project(rich_project(), self.target)

        found = [entry.name for entry in self.directory.iterdir() if entry.suffix == ".plez"]

        self.assertEqual([UNTITLED], found)

    def test_saving_twice_leaves_the_backup_beside_the_accented_name(self):
        """O `.bak` e o temporario de `durable_io` levam o nome acentuado no prefixo."""
        save_project(rich_project(), self.target)
        second = rich_project()
        second.raw_text = BOOK_TEXT + "4.Nxd4 Nf6\n"
        save_project(second, self.target)

        backup = self.target.with_name(self.target.name + ".bak")

        self.assertTrue(backup.is_file(), sorted(entry.name for entry in self.directory.iterdir()))
        self.assertEqual(BOOK_TEXT, load_project(backup).raw_text)
        self.assertEqual(second.raw_text, load_project(self.target).raw_text)
        # Nada temporario sobra com o nome acentuado no prefixo.
        self.assertEqual([], [entry.name for entry in self.directory.iterdir() if entry.suffix == ".tmp"])

    def test_the_accented_path_round_trips_through_the_recent_list(self):
        path = save_project(rich_project(), self.target)

        remember_recent_file(path)

        self.assertIn(path, load_recent_files())


WRITE_SNAPSHOT_AND_CRASH = """
    import os, sys
    from pathlib import Path
    from pgn_live_editor.services.project_service import load_project
    from pgn_live_editor.services.recovery import RecoverySession
    project = load_project(Path(sys.argv[1]))
    RecoverySession().write(project, sys.argv[2], cursor_position=11)
    os._exit(1)   # sem limpar nada: e o crash que a recuperacao existe para cobrir
"""


class RecoveryAtAnAccentedPathTests(AccentedPathTestCase):
    """Um crash com o trabalho num caminho acentuado tem de voltar apontando para ele.

    O snapshot roda noutro processo de proposito: a trava e por instancia, e o
    sistema so a solta quando o processo morre -- e assim que um orfao nasce.
    """

    def setUp(self):
        super().setUp()
        # Perfil proprio: o orfao que este teste cria por fora nao pode sobrar
        # no `PGN_LIVE_EDITOR_HOME` da suite. Quem roda depois acha o orfao,
        # oferece a recuperacao que ninguem pediu e deixa uma janela viva --
        # e a suite morre de corrupcao de heap num teste sem relacao nenhuma
        # (o mesmo defeito que o `conftest.py` descreve).
        home = Path(self._temp.name) / "perfil"
        home.mkdir()
        patch = mock.patch.dict(os.environ, {"PGN_LIVE_EDITOR_HOME": str(home)})
        patch.start()
        self.addCleanup(patch.stop)

    def crash_with_a_snapshot(self, origin: Path, raw_text: str) -> None:
        completed = subprocess.run(
            [sys.executable, "-c", textwrap.dedent(WRITE_SNAPSHOT_AND_CRASH), str(origin), raw_text],
            cwd=PROJECT_ROOT,
            env=dict(os.environ),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
            check=False,
        )
        self.assertEqual(1, completed.returncode, completed.stderr[-800:])

    def test_an_orphan_snapshot_points_back_at_the_accented_origin(self):
        save_project(rich_project(), self.target)
        edited = BOOK_TEXT + "{texto que só existe no snapshot} 4.Nxd4\n"

        self.crash_with_a_snapshot(self.target, edited)
        orphans = [snapshot for snapshot in orphan_snapshots() if snapshot.origin_path == self.target]

        self.assertEqual(1, len(orphans), [str(snapshot.snapshot_path) for snapshot in orphan_snapshots()])
        recovered = restore_project(orphans[0])
        self.assertEqual(edited, recovered.raw_text)
        self.assertEqual(self.target, recovered.path)
        self.assertEqual("Análises de Smyslov", recovered.meta.title)
        self.assertEqual(11, orphans[0].cursor_position)


class Context:
    """O contrato que `run_process` usa do contexto de trabalho."""

    cancelled = False

    def on_cancel(self, callback):
        pass


class WorkerSubprocessWithAnAccentedPathTests(AccentedPathTestCase):
    """O caminho acentuado e a mensagem acentuada passando pelo subprocesso (R-304)."""

    def test_the_accented_path_reaches_the_child_process_intact(self):
        """`--diagnostico` num caminho acentuado, pelo mesmo `run_process` dos workers.

        E o caminho que o `worker_command` monta para o OCR: o nome do arquivo
        vai como argumento de linha de comando e o filho grava onde mandaram.
        """
        report = self.directory / "diagnóstico do trabalho.txt"
        command = [sys.executable, "-m", "pgn_live_editor", "--diagnostico", str(report)]

        completed = run_process(command, Context(), timeout=120)

        self.assertEqual(0, completed.returncode, completed.stderr)
        self.assertTrue(report.is_file(), sorted(entry.name for entry in self.directory.iterdir()))
        self.assertIn("PGN Live Editor", report.read_text(encoding="utf-8"))

    def test_an_accented_message_from_the_child_arrives_readable(self):
        """A mensagem de erro do filho e o que o usuario le; o acento nao pode virar `?`.

        `PYTHONIOENCODING=cp1252` no ambiente fixa aqui o que no Windows e o
        padrao de fabrica: a pagina de codigo ANSI. Sem isso o teste dependeria
        da maquina -- nesta, com a opcao UTF-8 do Windows 11 ligada
        (`getpreferredencoding` devolve `cp65001`), o defeito ficava escondido.

        Aqui a garantia e do pai: `run_process` impoe `PYTHONIOENCODING=utf-8`
        no ambiente do filho, e o que estava no ambiente de quem chamou nao
        atravessa. A garantia do lado do filho, que vale tambem no exe
        congelado, esta em `test_worker_subcommands.py`.
        """
        message = "Falha no OCR da página 3: não foi possível carregar o modelo (Ü)"
        child = [sys.executable, "-c", f"import sys; sys.stderr.write({message!r}); sys.exit(0)"]

        with mock.patch.dict(os.environ, {"PYTHONIOENCODING": "cp1252"}):
            completed = run_process(child, Context(), timeout=120)

        self.assertEqual(message, completed.stderr)


if __name__ == "__main__":
    unittest.main()
