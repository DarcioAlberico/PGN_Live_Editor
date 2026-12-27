"""Linha de comando: converter, verificar, exportar, motor, IA, recusas, cabecalhos e acoes, sem janela.

Uso: ``pgn-live-editor <comando> [opcoes]``. Sem comando o programa abre a janela, como
sempre; ``pgn-live-editor --ajuda`` lista os comandos, e um comando desconhecido e erro.

Cada comando passa pelo mesmo caminho da janela -- o conversor de livro, a analise, a
exportacao e a varredura do motor sao as funcoes que ela chama --, entao a saida da
linha de comando e a da janela nao divergem. O projeto `.plez` entra com a configuracao
dele (idioma, dicionario, alertas silenciados), como a janela o abre.

A saida em texto e uma linha por achado, no formato dos compiladores
(``arquivo:linha:coluna: severidade CODIGO: mensagem``); com ``--json`` sai um objeto so,
para outro programa ler. Codigo de saida: 0 sem problema, 1 quando ha erro de leitura no
texto (``verificar``) ou nada a gravar, 2 para entrada ou opcao invalida.

O ``aplicar`` faz, pela lista de acoes que um agente (Claude Code, Codex) escreve, os gestos
do painel de alertas: aceitar, comentar, ignorar, aprender, e a troca livre de um trecho.

A IA e local por padrao; a nuvem (Claude) so entra com ``--provedor claude`` escrito na
linha de comando, e a linha de comando avisa em ``stderr`` antes de mandar algo para la.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TextIO

from .aplicar import cmd_aplicar
from .arguments import UsageError, build_parser
from .base import COMMANDS, EXIT_OK, EXIT_PROBLEMS, EXIT_USAGE, HELP_FLAGS, JSON_VERSION, CliError
from .cabecalhos import cmd_cabecalhos
from .consertar import _errors_at, cmd_consertar
from .converter import cmd_converter
from .exportar import cmd_exportar
from .ia import cmd_ia
from .motor import _engine_settings, cmd_motor
from .output import _emit
from .reading import Document, Finding, analyze, read_document, recognize_pdf
from .verificar import cmd_verificar

#: `_emit`, `_engine_settings` e `_errors_at` saem daqui para os testes.
__all__ = [
    "COMMANDS",
    "EXIT_OK",
    "EXIT_PROBLEMS",
    "EXIT_USAGE",
    "HELP_FLAGS",
    "HANDLERS",
    "JSON_VERSION",
    "CliError",
    "Document",
    "Finding",
    "UsageError",
    "_emit",
    "_engine_settings",
    "_errors_at",
    "analyze",
    "build_parser",
    "is_cli_call",
    "main",
    "read_document",
    "recognize_pdf",
]

HANDLERS: dict[str, Callable[[argparse.Namespace, TextIO, TextIO], int]] = {
    "converter": cmd_converter,
    "verificar": cmd_verificar,
    "exportar": cmd_exportar,
    "motor": cmd_motor,
    "ia": cmd_ia,
    "consertar": cmd_consertar,
    "cabecalhos": cmd_cabecalhos,
    "aplicar": cmd_aplicar,
}


def is_cli_call(argv: Sequence[str]) -> bool:
    """A linha de comando atende tudo que nao e pedido de janela.

    A janela abre sem argumento ou com um arquivo que existe (arrastado sobre o programa);
    `--worker` e `--diagnostico` sao do `__main__`. Um comando digitado errado sai com erro
    em vez de abrir a janela e prender quem o chamou.
    """
    if not argv or argv[0] == "--worker" or "--diagnostico" in argv:
        return False
    return argv[0] in COMMANDS or argv[0] in HELP_FLAGS or not Path(argv[0]).is_file()


def main(argv: Sequence[str], out: TextIO | None = None, err: TextIO | None = None) -> int:
    from ..services.schemas import ProjectFormatError
    from ..services.worker_commands import stream_in_utf8

    if out is None:
        stream_in_utf8(sys.stdout)
        out = sys.stdout
    if err is None:
        stream_in_utf8(sys.stderr)
        err = sys.stderr
    arguments = list(argv)
    if arguments[:1] in (["--ajuda"], ["ajuda"]):
        arguments = [*arguments[1:2], "--help"]
    parser = build_parser()
    try:
        args, unknown = parser.parse_known_args(arguments)
        if unknown:
            args.parser.error(f"argumentos não reconhecidos: {' '.join(unknown)}")
    except UsageError as exc:
        exc.parser.print_usage(err)
        print(f"erro: {exc}", file=err)
        command = next((name for name in arguments[:1] if name in COMMANDS), None)
        _emit(out, "--json" in arguments, {"comando": command, "ok": False, "erro": str(exc)}, [])
        return EXIT_USAGE
    except SystemExit as exc:  # `--help` e `--version`
        return int(exc.code or 0)
    try:
        return HANDLERS[args.comando](args, out, err)
    except (CliError, OSError, ProjectFormatError, UnicodeDecodeError) as exc:
        print(f"erro: {exc}", file=err)
        # Com `--json` o erro tambem sai como objeto: quem le a saida nao precisa ler o `stderr`.
        _emit(out, args.json, {"comando": args.comando, "ok": False, "erro": str(exc)}, [])
        return EXIT_USAGE
