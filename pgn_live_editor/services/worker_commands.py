"""Subcomandos `--worker` do programa (SPEC_V3 §4.4, R-304).

Sem Qt de proposito: `__main__` despacha estes subcomandos **antes** de
importar qualquer coisa da interface -- o filho de OCR nao abre janela, e o
Torch nao disputa DLLs com o Qt no mesmo processo.
"""

from __future__ import annotations

import importlib
import sys
import traceback
from collections.abc import Sequence

#: Nome do subcomando -> modulo com `main(argv) -> int`.
WORKER_MODULES = {
    "diagram-ocr": "pgn_live_editor.services.diagram_ocr_process",
    "full-pdf": "pgn_live_editor.services.full_pdf_recognition_process",
    "warm-up": "pgn_live_editor.services.ocr_warm_up",
}


def _stderr_in_utf8() -> None:
    """O erro do filho sai em UTF-8, seja qual for a pagina de codigo da maquina."""
    stream_in_utf8(sys.stderr)


def stream_in_utf8(stream: object) -> None:
    """`stream` passa a escrever UTF-8, seja qual for a pagina de codigo da maquina.

    Vale para o `stderr` do filho (`_stderr_in_utf8`) e para a saida da linha de
    comando (`cli.py`), que escreve acento e simbolo de xadrez no console.

    O pai le este `stderr` como UTF-8 e mostra o fim dele ao usuario
    (`worker_host.run_process`). Um Python comum no Windows escreve na pagina de
    codigo ANSI (cp1252 de fabrica), e ai "pagina" chega como "p?gina" (R-702).
    O `PYTHONIOENCODING` que o pai passa resolve o caso do codigo-fonte; isto
    resolve tambem o filho que nao herdou nada e o exe congelado, onde o
    bootloader do PyInstaller ignora as variaveis `PYTHON*`.

    Sem `stderr` (exe `--windowed` aberto sem canos) nao ha o que reconfigurar.
    """
    reconfigure = getattr(stream, "reconfigure", None)
    if reconfigure is None:
        return
    try:
        # `backslashreplace` e o que o Python usa no `stderr` por padrao: um
        # surrogate solitario no caminho do arquivo (S-13) nao pode derrubar a
        # mensagem de erro que explica o problema.
        reconfigure(encoding="utf-8", errors="backslashreplace")
    except (OSError, ValueError):
        # Fluxo que nao aceita troca de codificacao; a mensagem ainda sai, so
        # arrisca perder o acento. Nao ha onde avisar: este processo so fala
        # pelo proprio stderr.
        return


def worker_command(name: str, *args: str) -> list[str]:
    """A linha de comando que roda o subcomando `name` num processo filho.

    No executavel congelado `sys.executable` e o proprio programa, e `-m` nao
    existe la: o filho abria uma segunda janela do editor (S-11).
    """
    if name not in WORKER_MODULES:
        raise ValueError(f"subcomando de worker desconhecido: {name}")
    if getattr(sys, "frozen", False):
        return [sys.executable, "--worker", name, *args]
    return [sys.executable, "-m", "pgn_live_editor", "--worker", name, *args]


def run_worker(argv: Sequence[str]) -> int:
    """`argv` = [nome, args...]. Devolve o codigo de saida do processo."""
    _stderr_in_utf8()
    if not argv or argv[0] not in WORKER_MODULES:
        known = ", ".join(sorted(WORKER_MODULES))
        print(
            f"subcomando de worker desconhecido: {argv[0] if argv else '(nenhum)'} (conhecidos: {known})",
            file=sys.stderr,
        )
        return 2
    module = importlib.import_module(WORKER_MODULES[argv[0]])
    try:
        return int(module.main(list(argv[1:])))
    except Exception:  # noqa: BLE001 - o filho relata por stderr e codigo de saida, nunca por janela
        # No exe `--windowed` a excecao que escapa do script nao para no
        # stderr: o bootloader do PyInstaller abre uma caixa modal ("Unhandled
        # exception in script") e o processo fica preso nela. O pai lanca o
        # filho com CREATE_NO_WINDOW, entao ninguem ve a caixa nem tem onde
        # clicar -- o usuario espera os 300 s do prazo para receber "tempo
        # esgotado" em vez da mensagem que diz o que falta (R-702).
        traceback.print_exc()
        return 1
