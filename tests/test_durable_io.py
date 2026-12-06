"""Gravacao duravel: falhar no meio nunca deixa o usuario sem arquivo (S-02 / R-101).

A rotacao antiga renomeava o projeto para `.bak` **antes** de por o novo no
lugar. Se a troca final falhasse (antivirus, OneDrive, arquivo aberto em outro
programa), nao sobrava projeto nenhum no caminho -- e o backup mais antigo ja
tinha sido descartado pela rotacao.
"""

from __future__ import annotations

import os
import stat
import tempfile
import unittest
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401

from pgn_live_editor.services import durable_io
from pgn_live_editor.services.durable_io import DurableWriteError, write_durable, write_durable_text


class DurableWriteTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(tempfile.mkdtemp(prefix="durable-"))
        self.path = self.directory / "livro.plez"
        self.staged = self.path.with_name(self.path.name + ".bak.new")

    def files(self) -> dict[str, str]:
        return {p.name: p.read_text(encoding="utf-8") for p in sorted(self.directory.iterdir())}

    def file_at(self, fd: int) -> str:
        """O nome do arquivo que `fd` abriu, casado por `(st_dev, st_ino)`.

        E o que diz **qual** arquivo um `fsync` sincronizou, sem o teste ter de saber como
        `durable_io` abriu cada um. No Windows o `st_ino` do `os.fstat` e o indice NTFS do
        arquivo, o mesmo que o `os.stat` do caminho devolve.
        """
        handle = os.fstat(fd)
        for candidate in self.directory.iterdir():
            info = candidate.stat()
            if (info.st_dev, info.st_ino) == (handle.st_dev, handle.st_ino):
                return candidate.name
        return "?"

    def text_at(self, name: str) -> str:
        """O que esta no arquivo agora, ou vazio se nao der para ler como texto."""
        try:
            return (self.directory / name).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return ""

    @contextmanager
    def recording_durability(self) -> Iterator[list[tuple[str, str, str]]]:
        """Os `fsync` e as trocas da gravacao, na ordem em que acontecem.

        `("fsync", nome, conteudo)` para cada sincronizacao e `("replace", destino, "")`
        para cada troca -- e com os dois na mesma lista que se ve o que chegou ao disco
        antes do que.
        """
        events: list[tuple[str, str, str]] = []
        real_fsync, real_replace = os.fsync, os.replace

        def fsync(fd):
            real_fsync(fd)
            name = self.file_at(fd)
            events.append(("fsync", name, self.text_at(name)))

        def replace(source, target):
            real_replace(source, target)
            events.append(("replace", Path(target).name, ""))

        with (
            mock.patch.object(durable_io.os, "fsync", fsync),
            mock.patch.object(durable_io.os, "replace", replace),
        ):
            yield events

    def failing_staged_fsync(self):
        """`os.fsync` falha so na copia estagiada; a do temporario passa."""
        real_fsync = os.fsync

        def fsync(fd):
            if self.file_at(fd) == self.staged.name:
                raise OSError(5, "erro de entrada/saída")
            return real_fsync(fd)

        return mock.patch.object(durable_io.os, "fsync", side_effect=fsync)

    def failing_final_replace(self, error: OSError, times: int | None = None):
        """`os.replace` falha so na troca final (temporario -> destino)."""
        real_replace = os.replace
        calls = {"n": 0}

        def replace(source, target):
            if Path(target) == self.path and Path(source).name.endswith(".tmp"):
                calls["n"] += 1
                if times is None or calls["n"] <= times:
                    raise error
            return real_replace(source, target)

        return mock.patch.object(durable_io.os, "replace", side_effect=replace)

    def test_a_new_file_is_written(self):
        write_durable_text(self.path, "versao 1")

        self.assertEqual({"livro.plez": "versao 1"}, self.files())

    def test_each_save_pushes_the_previous_versions_down_the_backups(self):
        for version in range(1, 6):
            write_durable_text(self.path, f"versao {version}", backups=3)

        self.assertEqual(
            {
                "livro.plez": "versao 5",
                "livro.plez.bak": "versao 4",
                "livro.plez.bak.1": "versao 3",
                "livro.plez.bak.2": "versao 2",
            },
            self.files(),
        )

    def test_a_failed_final_swap_leaves_the_project_and_the_backups_as_they_were(self):
        write_durable_text(self.path, "versao 1", backups=3)
        write_durable_text(self.path, "versao 2", backups=3)
        before = self.files()

        with self.failing_final_replace(OSError("disco cheio")), self.assertRaises(DurableWriteError):
            write_durable_text(self.path, "versao 3", backups=3)

        self.assertEqual(before, self.files())

    def test_a_file_locked_by_another_program_fails_clearly_and_rotates_nothing(self):
        write_durable_text(self.path, "versao 1", backups=3)
        write_durable_text(self.path, "versao 2", backups=3)
        before = self.files()

        with (
            self.failing_final_replace(PermissionError(13, "arquivo em uso")),
            mock.patch.object(durable_io.time, "sleep"),
            self.assertRaises(DurableWriteError) as raised,
        ):
            write_durable_text(self.path, "versao 3", backups=3)

        self.assertIn("livro.plez", str(raised.exception))
        self.assertEqual(before, self.files())

    def test_a_short_lock_is_waited_out(self):
        write_durable_text(self.path, "versao 1", backups=3)

        with (
            self.failing_final_replace(PermissionError(13, "indexador"), times=2),
            mock.patch.object(durable_io.time, "sleep"),
        ):
            write_durable_text(self.path, "versao 2", backups=3)

        self.assertEqual({"livro.plez": "versao 2", "livro.plez.bak": "versao 1"}, self.files())

    def test_saving_the_same_content_twice_gives_the_same_bytes(self):
        write_durable(self.path, b"\x00\x01dados", backups=0)
        first = self.path.read_bytes()
        write_durable(self.path, b"\x00\x01dados", backups=0)

        self.assertEqual(first, self.path.read_bytes())
        self.assertEqual(["livro.plez"], [p.name for p in self.directory.iterdir()])

    def test_a_read_only_file_can_be_saved_again_once_the_user_clears_the_flag(self):
        """Um `.plez` so-leitura tornava o projeto insalvavel **para sempre**.

        O `copy2` levava o bit so-leitura para o `.bak.new`; dali em diante
        nenhuma copia conseguia sobrescreve-lo, e a limpeza do `except` nem
        apaga-lo (o `unlink` do Windows recusa arquivo so-leitura) -- o
        `PermissionError` dela ainda tomava o lugar do erro original, entao o
        chamador nao recebia nem o `DurableWriteError` com o caminho.
        """
        write_durable_text(self.path, "versao 1", backups=3)
        self.path.chmod(stat.S_IREAD)
        self.addCleanup(self.path.chmod, stat.S_IWRITE | stat.S_IREAD)

        try:
            write_durable_text(self.path, "versao 2", backups=3)
        except OSError as exc:
            # No Windows o `os.replace` nao passa por cima de arquivo
            # so-leitura. Falhar e legitimo; o que nao e, e falhar sem dizer
            # qual arquivo nem deixar o disco como estava.
            self.assertIsInstance(exc, DurableWriteError)
            self.assertIn("livro.plez", str(exc))
            self.assertEqual({"livro.plez": "versao 1"}, self.files())

        self.path.chmod(stat.S_IWRITE | stat.S_IREAD)
        write_durable_text(self.path, "versao 3", backups=3)

        self.assertEqual("versao 3", self.path.read_text(encoding="utf-8"))

    def test_the_staged_backup_reaches_the_disk_before_the_target_is_replaced(self):
        """Passo 2 do contrato (SPEC_V3 §2.1): copiar a versao atual **e** `fsync`.

        Sem o `fsync`, a copia fica no cache do sistema enquanto o `os.replace` ja pos o
        arquivo novo no lugar. Queda de energia entre os dois deixava um `.bak.new` vazio
        ou truncado -- e ele e a unica copia da versao anterior, porque a rotacao dos
        `.bak` so corre depois da troca.
        """
        write_durable_text(self.path, "versao 1", backups=3)

        with self.recording_durability() as events:
            write_durable_text(self.path, "versao 2", backups=3)

        synced = ("fsync", self.staged.name, "versao 1")
        self.assertIn(synced, events, events)
        self.assertLess(events.index(synced), events.index(("replace", self.path.name, "")), events)

    def test_a_staged_backup_that_cannot_be_synced_aborts_the_write(self):
        """Falhar no passo 2 e falhar a gravacao: nada muda no disco, e nada sobra.

        A copia que nao chegou ao disco nao vale como backup, e a rotacao a poria no
        lugar do `.bak` bom.
        """
        write_durable_text(self.path, "versao 1", backups=3)
        write_durable_text(self.path, "versao 2", backups=3)
        before = self.files()

        with self.failing_staged_fsync(), self.assertRaises(DurableWriteError) as raised:
            write_durable_text(self.path, "versao 3", backups=3)

        self.assertIn("livro.plez", str(raised.exception))
        self.assertEqual(before, self.files())

    def test_a_staged_copy_left_by_an_interrupted_save_does_not_block_the_next_one(self):
        """Sobra de um crash entre os passos 2 e 3, so-leitura como o `copy2` a fazia."""
        write_durable_text(self.path, "versao 1", backups=3)
        leftover = self.path.with_name(self.path.name + ".bak.new")
        leftover.write_text("sobra de um crash", encoding="utf-8")
        leftover.chmod(stat.S_IREAD)

        write_durable_text(self.path, "versao 2", backups=3)

        self.assertEqual({"livro.plez": "versao 2", "livro.plez.bak": "versao 1"}, self.files())

    def test_a_staged_copy_left_behind_does_not_crash_a_save_without_backups(self):
        """A rotacao olhava a sobra no disco: sem cadeia de backups, `IndexError`.

        E depois de o destino ja ter sido trocado -- a gravacao tinha dado
        certo, e o chamador recebia um defeito em vez do caminho gravado.
        """
        write_durable_text(self.path, "versao 1", backups=0)
        self.path.with_name(self.path.name + ".bak.new").write_text("sobra", encoding="utf-8")

        write_durable_text(self.path, "versao 2", backups=0)

        self.assertEqual("versao 2", self.path.read_text(encoding="utf-8"))

    def test_text_is_utf8_with_unix_newlines(self):
        write_durable_text(self.path, "Sem título\nlinha 2\n")

        self.assertEqual("Sem título\nlinha 2\n".encode(), self.path.read_bytes())


if __name__ == "__main__":
    unittest.main()
