"""Confere o executavel empacotado, de fora (R-702 do docs/ROADMAP_V3.md).

Rodar da raiz do projeto, com o `.exe` que o PyInstaller produziu:

    python tools/ci/smoke_exe.py "dist/PGN Live Editor/PGN Live Editor.exe"

O que se confere aqui nao da para conferir na suite: a suite roda **do
codigo-fonte**, e os tres defeitos que o empacotamento causa so existem no exe.

1. `--diagnostico` grava o relatorio e sai. E o unico jeito de ver o ambiente de
   um exe sem console (`console=False` no spec), e o que o suporte pede.
2. `--diagnostico` num caminho com acento e espaco: o produto e Windows-first e
   o CI so rodava em `ubuntu-latest` (Q-05).
3. `--worker diagram-ocr` e despachado antes do Qt e **termina por conta
   propria**. No exe `sys.executable` e o proprio programa: antes o filho abria
   uma segunda janela do editor e o OCR estourava o prazo (S-11).

O prazo de cada chamada e a parte que importa. Num exe `--windowed`, a excecao
que escapa do script nao vai so para o `stderr`: o bootloader do PyInstaller
abre uma caixa de dialogo modal ("Unhandled exception in script") e o processo
fica preso ali para sempre. O pai lanca o filho com `CREATE_NO_WINDOW`, entao
ninguem ve a caixa nem tem onde clicar. Um smoke sem prazo nao acusa isso: ele
*e* que trava.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
# `tests/` nao e pacote; `pdf_fixture` escreve um PDF de verdade sem dependencia
# nova, e e o mesmo PDF que os testes do painel usam. A raiz entra tambem: o
# `BUNDLED_MODEL_SHA256` vem do codigo-fonte, e assim o smoke roda sem depender de
# como o pacote esta instalado no ambiente.
sys.path.insert(0, str(PROJECT_ROOT / "tests"))
sys.path.insert(0, str(PROJECT_ROOT))

from pdf_fixture import write_pdf  # noqa: E402

from pgn_live_editor.chess_diagram_ocr.checkpoint import BUNDLED_MODEL_SHA256  # noqa: E402

#: Nenhuma destas chamadas faz trabalho de verdade; o que passar disto travou.
TIMEOUT_S = 90.0

#: Pasta com acento, espaco e trema -- os tres jeitos de quebrar um caminho no
#: Windows (ANSI, aspas que faltam, normalizacao Unicode).
ACCENTED_DIR = "Análises Ü"


class SmokeFailure(Exception):
    """O exe nao fez o que o usuario veria. A mensagem e o relatorio."""


def run_exe(
    executable: Path, *args: str, home: Path, extra_env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    """Roda o exe como o programa roda o proprio filho: sem console, com prazo.

    `PGN_LIVE_EDITOR_HOME` desvia o perfil: o smoke nunca le nem escreve as
    preferencias de quem roda, e o relatorio sai igual em qualquer maquina.

    O `stderr` e lido como UTF-8, igual ao `worker_host.run_process` do programa:
    o que chega aqui e o que chegaria ao usuario.
    """
    environment = dict(os.environ)
    environment["PGN_LIVE_EDITOR_HOME"] = str(home)
    environment.update(extra_env or {})
    started = time.monotonic()
    try:
        return subprocess.run(
            [str(executable), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=TIMEOUT_S,
            env=environment,
            check=False,
        )
    except subprocess.TimeoutExpired as expired:
        raise SmokeFailure(
            f"`{' '.join(args)}` nao terminou em {TIMEOUT_S:g} s (morto depois de "
            f"{time.monotonic() - started:.1f} s). Num exe --windowed isto e quase sempre a caixa "
            f'"Unhandled exception in script" do PyInstaller, que ninguem ve e ninguem fecha.\n'
            f"stderr: {(expired.stderr or '')[-800:]}"
        ) from expired


def check_diagnostic(executable: Path, scratch: Path, home: Path) -> str:
    target = scratch / "diagnostico.txt"
    completed = run_exe(executable, "--diagnostico", str(target), home=home)
    if completed.returncode != 0:
        raise SmokeFailure(f"--diagnostico saiu com {completed.returncode}\nstderr: {completed.stderr[-800:]}")
    if not target.is_file():
        raise SmokeFailure(f"--diagnostico saiu com 0 mas nao gravou {target}")
    report = target.read_text(encoding="utf-8")
    for expected in ("PGN Live Editor", "Python:", "Sistema:", str(executable)):
        if expected not in report:
            raise SmokeFailure(f"o diagnostico nao traz {expected!r}:\n{report}")
    # O modelo saiu do `package-data` e entra no exe pelo spec (R-807). Este e o unico
    # lugar que confere, de fora, que o exe **levou** os pesos e que o programa os acha
    # dentro do bundle: o sha256 no relatorio e o dos bytes que ele leu do disco.
    if BUNDLED_MODEL_SHA256 not in report:
        raise SmokeFailure(
            "o diagnostico nao traz o sha256 do classificador de pecas "
            f"({BUNDLED_MODEL_SHA256[:16]}...): o exe nao levou o modelo, ou o programa "
            f"procurou no lugar errado. Relatorio:\n{report}"
        )
    return f"{len(report.splitlines())} linhas, aponta para o proprio exe, modelo embutido conferido"


def check_diagnostic_at_an_accented_path(executable: Path, scratch: Path, home: Path) -> str:
    target = scratch / ACCENTED_DIR / "Sem título — diagnóstico.txt"
    target.parent.mkdir(parents=True, exist_ok=True)
    completed = run_exe(executable, "--diagnostico", str(target), home=home)
    if completed.returncode != 0:
        raise SmokeFailure(
            f"--diagnostico num caminho com acento saiu com {completed.returncode}\nstderr: {completed.stderr[-800:]}"
        )
    if not target.is_file():
        raise SmokeFailure(f"--diagnostico saiu com 0 mas nao gravou {target}")
    # O conteudo tem acento tambem: grava em UTF-8, nao na pagina de codigo.
    if "diagnóstico" not in target.read_text(encoding="utf-8"):
        raise SmokeFailure(f"o diagnostico em {target} nao esta em UTF-8")
    return f"gravou em {target.parent.name}/"


def check_worker_is_dispatched_before_qt(executable: Path, scratch: Path, home: Path) -> str:
    """`--worker diagram-ocr --help`: o subcomando responde, o editor nao abre.

    Se o despacho de `__main__` falhasse, `sys.argv[1]` cairia na janela: o
    `QApplication` subiria, nada seria impresso e o prazo estouraria (S-11).
    """
    completed = run_exe(executable, "--worker", "diagram-ocr", "--help", home=home)
    if completed.returncode != 0:
        raise SmokeFailure(
            f"--worker diagram-ocr --help saiu com {completed.returncode}\nstderr: {completed.stderr[-800:]}"
        )
    for expected in ("pdf_path", "page_index", "--output"):
        if expected not in completed.stdout:
            raise SmokeFailure(f"o --help do worker nao traz {expected!r}:\n{completed.stdout}")
    return "o subcomando responde sem subir o Qt"


def check_unknown_worker_fails_cleanly(executable: Path, scratch: Path, home: Path) -> str:
    completed = run_exe(executable, "--worker", "nao-existe", home=home)
    if completed.returncode != 2:
        raise SmokeFailure(
            f"--worker nao-existe devia sair com 2, saiu com {completed.returncode}\n"
            f"stdout: {completed.stdout[-400:]}\nstderr: {completed.stderr[-400:]}"
        )
    if "nao-existe" not in completed.stderr:
        raise SmokeFailure(f"o erro nao nomeia o subcomando pedido:\n{completed.stderr}")
    return "saida 2 com o nome pedido no stderr"


def check_worker_answers_a_real_request(executable: Path, scratch: Path, home: Path) -> str:
    """O caminho que o usuario aciona: ler os diagramas de uma pagina.

    Com o extra `diagram-ocr` no pacote, sai o JSON. Sem ele, tem de sair um
    erro **que diz o que falta**, com codigo de saida diferente de zero -- o pai
    guarda os ultimos 4 KB do `stderr` e e isso que o usuario le. O que nao
    pode e o filho ficar vivo: ai o usuario espera os 300 s do prazo do pai.
    """
    pdf_path = scratch / ACCENTED_DIR / "Sem título.pdf"
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    write_pdf(pdf_path, [["Diagrama de teste", "1.e4 c5 2.Nf3 d6"]])
    output = scratch / ACCENTED_DIR / "diagramas.json"

    completed = run_exe(executable, "--worker", "diagram-ocr", str(pdf_path), "0", "--output", str(output), home=home)
    if completed.returncode == 0:
        if not output.is_file():
            raise SmokeFailure("o worker saiu com 0 e nao gravou o JSON de resultado")
        return f"OCR embutido no pacote; gravou {output.stat().st_size} bytes"
    if "--extra diagram-ocr" not in completed.stderr:
        raise SmokeFailure(
            f"o worker falhou com {completed.returncode} sem dizer o que falta instalar; "
            f"e isto que chega ao usuario:\n{completed.stderr[-1500:]}"
        )
    return f"sem o extra no pacote; saiu com {completed.returncode} dizendo o que instalar"


def check_an_accented_message_arrives_readable(executable: Path, scratch: Path, home: Path) -> str:
    """A mensagem de erro do worker tem acento, e e o que o usuario le (R-702).

    `worker_host.run_process` le o `stderr` do filho como UTF-8 e mostra o fim
    dele; se o filho escrever na pagina de codigo ANSI do Windows, "Não foi
    possível" chega como "N?o foi poss?vel". A garantia esta no
    `_stderr_in_utf8()` de `worker_commands`, chamado no inicio do `run_worker`.

    A segunda rodada passa `PYTHONIOENCODING=cp1252`, a pagina de codigo padrao
    de fabrica do Windows. **Nao e uma simulacao de maquina cp1252**: o
    bootloader do PyInstaller usa `PyConfig_InitIsolatedConfig` e ignora as
    variaveis `PYTHON*` (conferido nos textos do `runw.exe`: ha `PyConfig`,
    `InitIsolatedConfig` e `configure_c_stdio`, e nenhum `PYTHONIOENCODING`).
    O que esta rodada fixa e que a variavel nao consegue piorar a mensagem. Numa
    maquina cuja pagina de codigo e cp1252 de verdade -- o runner do GitHub,
    nao esta aqui -- quem segura e a reconfiguracao do lado do filho.
    """
    pdf_path = scratch / ACCENTED_DIR / "Sem título.pdf"
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    write_pdf(pdf_path, [["Diagrama de teste"]])
    expected = "Não foi possível carregar o OCR nativo de diagramas"

    for label, extra_env in (("ambiente herdado", {}), ("PYTHONIOENCODING=cp1252", {"PYTHONIOENCODING": "cp1252"})):
        output = scratch / ACCENTED_DIR / f"diagramas-{len(extra_env)}.json"
        completed = run_exe(
            executable,
            "--worker",
            "diagram-ocr",
            str(pdf_path),
            "0",
            "--output",
            str(output),
            home=home,
            extra_env=extra_env,
        )
        if completed.returncode == 0:
            # O extra esta no pacote: o OCR respondeu e nao ha erro com acento
            # para conferir. Nao e falha, mas tambem nao e prova.
            return "o extra esta no pacote; nao houve mensagem de erro para conferir"
        if expected not in completed.stderr:
            raise SmokeFailure(
                f"com {label}, a mensagem acentuada nao chegou inteira. "
                f"Esperado conter {expected!r}. Veio:\n{completed.stderr[-1200:]}"
            )
        if "�" in completed.stderr:
            raise SmokeFailure(
                f"com {label}, o stderr do filho tem caractere de substituicao (U+FFFD): "
                f"ele nao escreveu em UTF-8.\n{completed.stderr[-1200:]}"
            )
    return "acento inteiro no ambiente herdado e com PYTHONIOENCODING=cp1252"


CHECKS = (
    ("diagnostico", check_diagnostic),
    ("diagnostico em caminho com acento", check_diagnostic_at_an_accented_path),
    ("worker despachado antes do Qt", check_worker_is_dispatched_before_qt),
    ("worker desconhecido", check_unknown_worker_fails_cleanly),
    ("worker atende um pedido de verdade", check_worker_answers_a_real_request),
    ("mensagem acentuada do filho chega legivel", check_an_accented_message_arrives_readable),
)


def resolve_executable(given: Path) -> Path:
    """Aceita o `.exe`, a pasta `dist/PGN Live Editor` ou a propria `dist`.

    Devolve sempre caminho absoluto: o job chama com `dist/...` relativo, e o
    `sys.executable` que o exe grava no diagnostico e absoluto.
    """
    if given.is_file():
        return given.resolve()
    for candidate in sorted(given.glob("**/PGN Live Editor.exe")):
        return candidate.resolve()
    raise SystemExit(f"nao achei o executavel em {given}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path, help="o .exe, ou a pasta onde ele esta")
    arguments = parser.parse_args(argv)

    executable = resolve_executable(arguments.executable)
    print(f"Exe: {executable}")
    print(f"Tamanho da pasta: {sum(f.stat().st_size for f in executable.parent.rglob('*') if f.is_file()) >> 20} MiB")

    failures = 0
    with tempfile.TemporaryDirectory(prefix="smoke-exe-") as temporary:
        scratch = Path(temporary) / "trabalho"
        scratch.mkdir()
        home = Path(temporary) / "perfil"
        home.mkdir()
        for name, check in CHECKS:
            started = time.monotonic()
            try:
                detail = check(executable, scratch, home)
            except SmokeFailure as failure:
                failures += 1
                print(f"FALHOU {name} ({time.monotonic() - started:.1f} s)\n        {failure}")
            else:
                print(f"ok     {name} ({time.monotonic() - started:.1f} s) -- {detail}")

    print(f"\n{len(CHECKS) - failures} de {len(CHECKS)} conferencias passaram")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
