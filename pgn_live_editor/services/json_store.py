"""Arquivo JSON de configuracao no diretorio de dados: le sem levantar, grava duravel.

O dicionario global (`dictionary.json`) e as regulagens do motor (`engine.json`)
vao e voltam do disco pelo mesmo caminho, e este modulo e esse caminho:

- ler: arquivo ausente, ilegivel ou que nao e JSON da o padrao do chamador, sem
  excecao; o conteudo lido vai para o decodificador do chamador, que valida
  campo a campo (R-103). Ausente e normal e nao diz nada; ilegivel e perda do
  que o usuario salvou, e volta junto com um aviso para quem chamou logar e
  mostrar, com o arquivo ilegivel guardado como `.corrompido` (R-906);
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
import shutil
from collections.abc import Callable
from pathlib import Path

from .durable_io import write_durable_text

#: Onde o arquivo ilegivel e guardado antes de a proxima gravacao passar por cima.
CORRUPT_SUFFIX = ".corrompido"


def load_json[T](
    path: Path, decode: Callable[[object], T], default: Callable[[], T], *, fallback: str
) -> tuple[T, list[str]]:
    """`decode` do conteudo de `path`, mais o que nao deu para ler dele (R-906).

    Ausente e o caso normal do primeiro uso: nada a dizer. Ilegivel e outra
    coisa -- e **perda do que o usuario salvou**. A volta ao padrao fica (quem
    abre o programa precisa de regulagens que funcionem), mas sai daqui com um
    aviso em texto para o usuario, e o arquivo ilegivel e guardado ao lado como
    `<nome>.corrompido`: a gravacao nao tem `.bak` (`backups=0`), entao a
    primeira gravacao da sessao passaria por cima do que o usuario ainda
    poderia recuperar a mao.

    O aviso sai como **dado**, do mesmo jeito que o de
    `core.substitutions.load_base_dictionary`: quem chama registra no log com a
    mensagem dele e, quando o usuario perde algo que ele mesmo escreveu,
    entrega o aviso a interface. `fallback` diz o que vale sem o arquivo.
    """
    if not path.is_file():
        return default(), []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return default(), [f"{path.name}: não deu para ler ({exc}); {fallback}. {_keep_unreadable(path)}"]
    return decode(payload), []


def load_logged[T](
    path: Path, decode: Callable[[object], T], default: Callable[[], T], *, fallback: str, log: logging.Logger
) -> T:
    """`load_json` com os avisos no log de quem chamou.

    Para as regulagens que nao tem dialogo a avisar (motor, IA): quem abre as
    preferencias ve os valores que valem agora, e o log e o unico lugar onde fica
    o que se perdeu.
    """
    value, warnings = load_json(path, decode, default, fallback=fallback)
    for warning in warnings:
        log.warning("%s", warning)
    return value


def _keep_unreadable(path: Path) -> str:
    """Copia o ilegivel para `<nome>.corrompido` e diz onde ele ficou."""
    kept = path.with_name(path.name + CORRUPT_SUFFIX)
    try:
        shutil.copy2(path, kept)
    except OSError as exc:
        return f"Nem copiar o arquivo ilegível deu ({exc}); a próxima gravação vai apagá-lo."
    return f"O conteúdo ilegível ficou guardado em {kept.name}."


def save_json(path: Path, payload: object, *, log: logging.Logger, failure: str) -> None:
    """Grava `payload` em `path`; se nao der, registra `failure` em `log` e segue."""
    try:
        write_durable_text(path, json.dumps(payload, ensure_ascii=False, indent=2))
    except OSError:
        log.warning(failure, exc_info=True)
