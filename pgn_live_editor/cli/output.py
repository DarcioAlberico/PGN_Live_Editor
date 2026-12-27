"""A saida de um comando: texto ou JSON, e onde gravar."""

from __future__ import annotations

import contextlib
import errno
import json
import os
from collections.abc import Sequence
from pathlib import Path
from typing import TextIO

from .base import JSON_VERSION, CliError


def _emit(out: TextIO, as_json: bool, payload: dict[str, object], lines: Sequence[str]) -> None:
    if as_json:
        lines = [json.dumps({"versao": JSON_VERSION, **payload}, ensure_ascii=False, indent=2)]
    try:
        for line in lines:
            out.write(line + "\n")
        out.flush()
    except OSError as exc:
        # Cano fechado por quem lia: EPIPE, ou EINVAL no Windows.
        if exc.errno not in (errno.EPIPE, errno.EINVAL):
            raise
        _discard(out)


def _discard(out: TextIO) -> None:
    """Manda o resto de `out` para o nada, para o descarregar da saida nao reclamar do cano."""
    with contextlib.suppress(OSError, ValueError):
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, out.fileno())
        os.close(devnull)


def _output_path(args_output: str | None, source: Path, suffix: str) -> Path:
    target = Path(args_output) if args_output else source.with_suffix(suffix)
    if target.resolve() == source.resolve():
        raise CliError(f"A saída não pode ser o próprio arquivo de entrada: {target}")
    return target
