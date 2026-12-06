"""Gravacao duravel: um lugar so decide como um arquivo do usuario vai para o disco.

Contrato (SPEC v3 §2.1, R-101 do docs/ROADMAP_V3.md), nesta ordem:

1. grava num temporario ao lado do destino (mesmo volume), `flush` + `fsync`;
2. se o destino existe, **copia** a versao atual para `<nome>.bak.new` e
   `fsync` da copia -- so o conteudo, nunca o modo do arquivo (ver `_remove`);
3. `os.replace(temporario, destino)`, com algumas novas tentativas curtas em
   `PermissionError` -- antivirus, indexador e OneDrive seguram o arquivo por
   instantes no Windows;
4. so depois do sucesso, desce os backups: `.bak` -> `.bak.1` -> ... e
   `.bak.new` -> `.bak`.

Se qualquer passo ate o 3 falhar, o destino e os backups ficam exatamente como
estavam, nada temporario sobra, e sobe `DurableWriteError` com o caminho. Antes,
cada gravador fazia o seu jeito, e o do projeto renomeava o arquivo para `.bak`
**antes** de por o novo no lugar (S-02): uma falha na troca final deixava o
usuario sem projeto nenhum no caminho.

Nenhuma sobra de uma gravacao interrompida impede a gravacao seguinte: o
`.bak.new` que ficou de um crash e apagado antes de a copia nova entrar, e a
rotacao olha a copia desta gravacao, nao o que estava no disco.
"""

from __future__ import annotations

import logging
import os
import shutil
import stat
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import BinaryIO

logger = logging.getLogger(__name__)

REPLACE_ATTEMPTS = 5
REPLACE_WAIT_S = 0.1


class DurableWriteError(OSError):
    """A gravacao nao aconteceu; o arquivo anterior e os backups estao intactos."""


def backup_paths(path: Path, backups: int) -> list[Path]:
    """`[x.bak, x.bak.1, ..., x.bak.(n-1)]` -- os nomes que o programa sempre usou."""
    return [path.with_name(path.name + (".bak" if index == 0 else f".bak.{index}")) for index in range(backups)]


def write_durable_with(path: Path, writer: Callable[[BinaryIO], object], *, backups: int = 0) -> None:
    """Grava `path` com o que `writer` escrever no arquivo aberto (binario, seekable)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    temp_path = Path(temp_name)
    staged_backup = path.with_name(path.name + ".bak.new")
    staged = False
    try:
        with os.fdopen(handle, "wb") as stream:
            writer(stream)
            stream.flush()
            os.fsync(stream.fileno())
        if backups and path.exists():
            # Uma gravacao interrompida (queda de energia, processo morto) deixa
            # o `.bak.new` para tras. Ele e area de estagio, nao backup
            # prometido: o passo 5 do contrato manda apaga-lo em qualquer falha.
            _remove(staged_backup)
            # `copyfile`, nao `copy2`: o modo do arquivo **nao** vem junto. Um
            # `.plez` so-leitura -- saiu de um ZIP, de um backup, de um CD --
            # dava um `.bak.new` so-leitura, e dai nenhuma gravacao conseguia
            # sobrescreve-lo nem apaga-lo: o projeto ficava insalvavel para
            # sempre, inclusive depois de o usuario limpar o bit do `.plez`.
            shutil.copyfile(path, staged_backup)
            staged = True
            # A copia tambem desce ao disco antes da troca (passo 2 do contrato). Sem o
            # `fsync`, ela existia so no cache do sistema enquanto o `os.replace` ja punha
            # o arquivo novo no lugar: uma queda de energia entre os dois deixava um
            # `.bak.new` vazio ou truncado, e ele e a unica copia da versao anterior --
            # a rotacao para `.bak` so corre depois da troca.
            # `r+b`, e nao `rb`: o `os.fsync` do Windows pede `FlushFileBuffers`, que exige
            # acesso de escrita no descritor (`rb` da `EBADF`). Abrir para escrita e seguro
            # aqui justamente porque o modo nao veio na copia (ver `copyfile` acima): o
            # `.bak.new` e gravavel mesmo quando a origem e so-leitura.
            with open(staged_backup, "r+b") as staged_stream:
                os.fsync(staged_stream.fileno())
        _replace_with_retries(temp_path, path)
    except BaseException as exc:
        _remove(temp_path)
        if staged:
            _remove(staged_backup)
        if isinstance(exc, OSError) and not isinstance(exc, DurableWriteError):
            raise DurableWriteError(exc.errno, f"Não foi possível gravar {path}: {exc}", str(path)) from exc
        raise
    # A copia **desta** gravacao, nunca um `.bak.new` que ja estava no disco:
    # com `backups=0` a cadeia e vazia, e girar uma sobra morria em `IndexError`
    # depois de o destino ja ter sido trocado.
    if staged:
        _rotate(staged_backup, backup_paths(path, backups))


def write_durable(path: Path, data: bytes, *, backups: int = 0) -> None:
    write_durable_with(path, lambda stream: stream.write(data), backups=backups)


def write_durable_text(path: Path, text: str, *, backups: int = 0) -> None:
    """Texto em UTF-8, com `\\n` como fim de linha em qualquer sistema."""
    write_durable(path, text.encode("utf-8"), backups=backups)


def _remove(path: Path) -> None:
    """Apaga `path`, mesmo so-leitura, e nunca levanta.

    Duas razoes para nao levantar. A limpeza do `except` corre **depois** de a
    gravacao ter falhado: um erro aqui tomava o lugar do erro de verdade, e o
    chamador recebia um `PermissionError` cru em vez do `DurableWriteError` com
    o caminho e a causa. E o `unlink` do Windows recusa arquivo so-leitura, que
    e justo o caso em que ha sobra para apagar.
    """
    try:
        path.unlink(missing_ok=True)
    except OSError:
        try:
            path.chmod(stat.S_IWRITE)
            path.unlink(missing_ok=True)
        except OSError:
            logger.warning("Sobra de gravacao nao apagada: %s", path, exc_info=True)


def _replace_with_retries(source: Path, target: Path) -> None:
    for attempt in range(1, REPLACE_ATTEMPTS + 1):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if attempt == REPLACE_ATTEMPTS:
                raise
            time.sleep(REPLACE_WAIT_S)


def _rotate(staged: Path, chain: list[Path]) -> None:
    """Desce a cadeia de backups. Falhar aqui nao desfaz a gravacao, que ja aconteceu."""
    try:
        for older, newer in zip(reversed(chain[:-1]), reversed(chain[1:]), strict=True):
            if older.exists():
                os.replace(older, newer)
        os.replace(staged, chain[0])
    except OSError:
        logger.warning(
            "Backups de %s nao foram girados; a versao anterior ficou em %s", chain[0], staged, exc_info=True
        )
