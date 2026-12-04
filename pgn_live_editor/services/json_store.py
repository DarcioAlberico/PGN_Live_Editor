"""Arquivo JSON de configuracao no diretorio de dados: le sem levantar, grava duravel.

O dicionario global (`dictionary.json`) e as regulagens do motor (`engine.json`)
vao e voltam do disco pelo mesmo caminho, e este modulo e esse caminho:

- ler: arquivo ausente, ilegivel ou que nao e JSON da o padrao do chamador, sem
  excecao; o conteudo lido vai para o decodificador do chamador, que valida
  campo a campo (R-103);
- gravar: pela gravacao duravel (R-101), em UTF-8 legivel e indentado; uma
  falha nao derruba o programa, deixa o arquivo anterior intacto e vai para o
  log **de quem chamou**, com a mensagem dele.

O que muda de um arquivo para outro (caminho, padrao, formato, mensagem) chega
por parametro. As preferencias nao passam por aqui: moram em SQLite (`app.db`),
que grava chave a chave numa transacao (ver `preferences_service`).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from pathlib import Path

from .durable_io import write_durable_text


def load_json[T](path: Path, decode: Callable[[object], T], default: Callable[[], T]) -> T:
    """`decode` do conteudo de `path`; ausente, ilegivel ou fora do JSON da `default()`."""
    if not path.is_file():
        return default()
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default()
    return decode(payload)


def save_json(path: Path, payload: object, *, log: logging.Logger, failure: str) -> None:
    """Grava `payload` em `path`; se nao der, registra `failure` em `log` e segue."""
    try:
        write_durable_text(path, json.dumps(payload, ensure_ascii=False, indent=2))
    except OSError:
        log.warning(failure, exc_info=True)
