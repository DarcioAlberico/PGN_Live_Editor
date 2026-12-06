"""Recuperacao de sessao v2: o projeto inteiro, um arquivo por instancia (R-102).

O que mudou e por que (docs/AUDITORIA_2026-11.md, S-01 e S-14):

- o snapshot guarda o **projeto inteiro** (as mesmas cinco partes do `.plez`,
  por `project_to_parts`), nao so o texto. Antes, recuperar e salvar gravava
  por cima do `.plez` um projeto sem cabecalhos, dicionario, partidas
  concluidas e leituras de diagrama;
- cada instancia tem o seu `recovery/<instancia>.json`, e segura uma trava de
  sistema operacional em `recovery/<instancia>.lock` enquanto vive. So e
  "orfao" -- oferecido ao abrir -- o snapshot cuja trava ninguem segura: a
  instancia morreu. Antes havia um `session.json` so, e a segunda janela
  sobrescrevia e, ao fechar, apagava a recuperacao da primeira.

O `session.json` antigo (formato 1, so texto) continua sendo oferecido, e ao
restaurar ele carrega o projeto de origem e troca so o texto.

O snapshot guarda tambem o `partial_source` da sessao: a divida de guardar o
original fixo (SPEC_V3 §2.2) nao pode morrer no crash, senao a primeira
gravacao depois de recuperar apaga o que o programa nao conseguiu ler. Snapshot
gravado por uma versao anterior nao tem o campo e recupera como antes, sem a
divida -- e so a janela entre o crash e a troca de versao.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any

from .durable_io import write_durable_text
from .project_service import Project, load_project, project_from_parts, project_to_parts, recovery_dir
from .schemas import ProjectFormatError

logger = logging.getLogger(__name__)

SNAPSHOT_FORMAT = "pgn-live-editor/recovery"
SNAPSHOT_VERSION = 2
LEGACY_FILE = "session.json"


# ----------------------------------------------------------------------
# Trava por instancia: o sistema operacional a solta quando o processo morre
# ----------------------------------------------------------------------


def _lock(handle) -> None:
    handle.seek(0)
    if sys.platform == "win32":
        import msvcrt

        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


def _unlock(handle) -> None:
    handle.seek(0)
    if sys.platform == "win32":
        import msvcrt

        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _held_by_someone(lock_path: Path) -> bool:
    """Alguma instancia viva segura esta trava?"""
    if not lock_path.exists():
        return False
    try:
        with open(lock_path, "r+b") as handle:
            try:
                _lock(handle)
            except OSError:
                return True
            _unlock(handle)
            return False
    except OSError:
        # Nem abrir deu: no Windows, outra instancia segurando o arquivo.
        return True


# ----------------------------------------------------------------------
# O snapshot
# ----------------------------------------------------------------------


@dataclass
class RecoverySnapshot:
    project: Project
    origin_path: Path | None
    saved_at: float
    cursor_position: int
    snapshot_path: Path
    legacy: bool = False
    #: O `Project.partial_source` da sessao que caiu: o arquivo cujo original
    #: fixo a proxima gravacao ainda tem de guardar (SPEC_V3 §2.2).
    partial_source: Path | None = None

    @property
    def raw_text(self) -> str:
        return self.project.raw_text

    @property
    def age_seconds(self) -> float:
        return max(0.0, time.time() - self.saved_at)


class RecoverySession:
    """O snapshot desta instancia. A trava so e criada no primeiro `write`."""

    def __init__(self) -> None:
        self.instance = uuid.uuid4().hex
        self._lock_handle: IO[bytes] | None = None

    @property
    def snapshot_path(self) -> Path:
        return recovery_dir() / f"{self.instance}.json"

    @property
    def lock_path(self) -> Path:
        return recovery_dir() / f"{self.instance}.lock"

    def write(self, project: Project, raw_text: str, *, cursor_position: int = 0) -> Path | None:
        """Grava o projeto com o texto atual do editor. Texto em branco nao vale snapshot."""
        if not raw_text.strip():
            return None
        self._hold_lock()
        parts = project_to_parts(project)
        parts["raw_text"] = raw_text
        payload = {
            "format": SNAPSHOT_FORMAT,
            "version": SNAPSHOT_VERSION,
            "instance": self.instance,
            "pid": os.getpid(),
            "saved_at": time.time(),
            "origin_path": str(project.path) if project.path else "",
            # O original fixo que esta sessao ainda deve guardar antes de
            # sobrescrever a origem (SPEC_V3 §2.2). Sem isto no snapshot,
            # recuperar depois de um crash perdia a divida, e a primeira
            # gravacao apagava o que o programa nao conseguiu ler.
            "partial_source": str(project.partial_source) if project.partial_source else "",
            "cursor_position": int(cursor_position),
            "project": parts,
        }
        write_durable_text(self.snapshot_path, json.dumps(payload, ensure_ascii=False))
        return self.snapshot_path

    def clear(self) -> None:
        """Fechamento normal (ou projeto salvo): o snapshot desta instancia nao e mais preciso."""
        self.snapshot_path.unlink(missing_ok=True)
        if self._lock_handle is not None:
            try:
                _unlock(self._lock_handle)
            except OSError:
                # Fechar o arquivo logo abaixo solta a trava do sistema
                # operacional de qualquer jeito, e por isso a proxima abertura
                # nao fica presa num lock orfao -- mas quem mexer nesta ordem
                # tem de encontrar o aviso no log, nao o silencio (R-906).
                logger.warning("trava %s nao soltou; o fechamento vai solta-la", self.lock_path, exc_info=True)
            self._lock_handle.close()
            self._lock_handle = None
        try:
            self.lock_path.unlink(missing_ok=True)
        except OSError:
            # Nenhuma recuperacao se perde: `orphan_snapshots` percorre os
            # `.json`, e uma trava sem snapshot ao lado nao esconde nada. O que
            # sobra e um arquivo no `recovery/` -- e em DEBUG o aviso nao
            # chegava ao log, que `crash_safety.install` deixa em INFO (R-906).
            logger.warning("trava %s nao removida do disco", self.lock_path, exc_info=True)

    def _hold_lock(self) -> None:
        if self._lock_handle is not None:
            return
        handle = open(self.lock_path, "a+b")  # noqa: SIM115 - fica aberto enquanto a instancia vive
        handle.seek(0)
        handle.truncate()
        handle.write(str(os.getpid()).encode() or b"0")
        handle.flush()
        _lock(handle)
        self._lock_handle = handle


def orphan_snapshots() -> list[RecoverySnapshot]:
    """Snapshots de instancias que morreram, do mais novo para o mais antigo.

    Arquivo ilegivel, sem projeto ou so com espaco em branco e ignorado (e
    registrado no log), nunca levanta: isto roda na abertura do programa.
    """
    found: list[RecoverySnapshot] = []
    for path in sorted(recovery_dir().glob("*.json")):
        if path.name != LEGACY_FILE and _held_by_someone(path.with_suffix(".lock")):
            continue
        snapshot = _read(path)
        if snapshot is not None:
            found.append(snapshot)
    found.sort(key=lambda snapshot: snapshot.saved_at, reverse=True)
    return found


def _read(path: Path) -> RecoverySnapshot | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        # `RecursionError`: JSON aninhado fundo demais. Sem ele aqui, um
        # snapshot estragado derrubava a listagem inteira na abertura do
        # programa e escondia os outros, que estavam bons.
        logger.warning("Snapshot de recuperacao ilegivel: %s", path.name, exc_info=True)
        return None
    if not isinstance(payload, dict):
        return None
    parts: dict[str, Any]
    if path.name == LEGACY_FILE:
        parts = {"raw_text": payload.get("raw_text")}
    else:
        project_parts = payload.get("project")
        if not isinstance(project_parts, dict):
            return None
        parts = project_parts
    raw_text = parts.get("raw_text")
    if not isinstance(raw_text, str) or not raw_text.strip():
        return None
    origin_path = _path_field(payload.get("origin_path"))
    partial_source = _path_field(payload.get("partial_source"))
    try:
        project = project_from_parts(
            raw_text=raw_text,
            meta_payload=parts.get("meta", {}),
            state_payload=parts.get("state", {}),
            headers_payload=parts.get("headers", {}),
            dictionary_payload=parts.get("dictionary", {}),
            path=origin_path,
        )
    except ProjectFormatError:
        logger.warning("Snapshot %s e de uma versao mais nova", path.name)
        return None
    cursor = payload.get("cursor_position")
    return RecoverySnapshot(
        project=project,
        origin_path=origin_path,
        saved_at=_seconds(payload.get("saved_at")),
        cursor_position=cursor if isinstance(cursor, int) and not isinstance(cursor, bool) else 0,
        snapshot_path=path,
        legacy=path.name == LEGACY_FILE,
        partial_source=partial_source,
    )


def _path_field(value: object) -> Path | None:
    """Um caminho gravado no snapshot: vazio, ausente ou de outro tipo e `None`."""
    return Path(value) if isinstance(value, str) and value else None


def _seconds(value: object) -> float:
    """O `saved_at` do snapshot, 0.0 quando nao e numero ou nao cabe num float.

    Um inteiro de 400 digitos aqui levantava `OverflowError` dentro do
    `orphan_snapshots`, que roda na abertura do programa: um snapshot estragado
    escondia todos os outros e a oferta de recuperacao nao aparecia.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0.0
    try:
        return float(value)
    except OverflowError:
        return 0.0


def restore_project(snapshot: RecoverySnapshot) -> Project:
    """O projeto a reabrir. Aponta para a origem quando ela ainda existe.

    O snapshot novo ja traz o projeto inteiro. O antigo so trazia o texto: a
    origem e carregada e so o texto e trocado -- o resto do projeto fica.

    O **original fixo** continua devido depois de um crash (SPEC_V3 §2.2).
    Quem abriu um `.plez` com avisos tem no disco dados que o programa nao leu,
    e o campo que manda guarda-los antes de sobrescrever (`partial_source`)
    atravessa o crash dentro do proprio snapshot -- e a sessao que sabia o que
    ainda devia, e perguntar de novo ao arquivo custaria carrega-lo inteiro so
    para jogar a resposta fora. Antes, recuperar desarmava o campo e a primeira
    gravacao apagava o original sem guardar copia.
    """
    origin = snapshot.origin_path if snapshot.origin_path and snapshot.origin_path.is_file() else None
    if not snapshot.legacy:
        project = snapshot.project
        project.path = origin
        # Devido so se o arquivo que a gravacao vai sobrescrever e justo aquele
        # que abriu com avisos: outro caminho (ou nenhum) nao apaga nada.
        project.partial_source = snapshot.partial_source if snapshot.partial_source == origin else None
        return project
    if origin is not None:
        try:
            project = load_project(origin)
        except (OSError, ValueError):
            logger.warning("Origem %s nao abriu; recuperando so o texto", origin, exc_info=True)
            return Project(raw_text=snapshot.raw_text)
        # O snapshot antigo nao tem o campo, e aqui nao falta: a origem acabou
        # de ser carregada e e o `load_project` quem o arma.
        project.raw_text = snapshot.raw_text
        return project
    return Project(raw_text=snapshot.raw_text)


def discard(snapshot: RecoverySnapshot) -> None:
    """O usuario decidiu (recuperou ou descartou): o orfao nao volta a ser oferecido."""
    snapshot.snapshot_path.unlink(missing_ok=True)
    lock = snapshot.snapshot_path.with_suffix(".lock")
    if not _held_by_someone(lock):
        lock.unlink(missing_ok=True)
