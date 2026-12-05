"""Suite rodada N vezes seguidas: o criterio de intermitencia da Definicao de pronto.

A Definicao de pronto da v3 pede "suite verde 20 vezes seguidas (sem
intermitencia) em Linux **e** Windows". Uma passada verde nao prova isso: o
programa tem thread de trabalho, temporizador, trava de recuperacao e gravacao
em disco, e defeito nesses lugares aparece em uma execucao de cada vinte. Quem
mede na mao mede uma vez, anota "deu verde" e nao repete.

    python tools/ci/suite_repeat.py                 # 20 vezes
    python tools/ci/suite_repeat.py --runs 3        # para experimentar
    python tools/ci/suite_repeat.py -- -x -k board  # o resto vai para o pytest

Sai com codigo 1 se **qualquer** execucao reprovar, e diz quais. A diferenca
entre "reprovou sempre" e "reprovou em algumas" esta no relatorio, porque as
duas pedem coisas diferentes de quem le: a primeira e um defeito que qualquer
execucao acha, a segunda e a intermitencia que este script existe para pegar.

O que ele **nao** mede: ordem de teste. As 20 execucoes rodam na mesma ordem
(a do pytest, deterministica), entao o que aparece aqui e intermitencia de
tempo, de thread, de disco e de ambiente -- nao dependencia entre testes. Essa
e outra medicao, e seria outra ferramenta.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path
from typing import NamedTuple

REPO_ROOT = Path(__file__).resolve().parents[2]

#: Quantas linhas do fim da saida de uma execucao reprovada vao ao relatorio. O
#: `-q` do pytest termina com o resumo curto, que e o que diz qual teste caiu.
TAIL_LINES = 25


class RunResult(NamedTuple):
    """Uma execucao da suite: o numero dela, o veredito e quanto levou.

    `NamedTuple` e nao `dataclass` pela mesma razao do `crapper`: a suite carrega
    esta ferramenta por `importlib`, fora de `sys.modules`, e ali um `dataclass`
    com anotacao adiada nao consegue resolver o proprio tipo.
    """

    number: int
    code: int
    seconds: float
    #: As ultimas linhas da saida; vazio quando a execucao passou.
    tail: str

    @property
    def ok(self) -> bool:
        return self.code == 0


def run_once(number: int, pytest_args: list[str]) -> RunResult:
    """Uma execucao de `pytest`, com a saida guardada so se ela reprovar.

    Guardar a saida das 20 custaria dezenas de MiB sem nada em troca: de uma
    execucao verde nao se le nada.
    """
    started = time.monotonic()
    finished = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", *pytest_args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    seconds = time.monotonic() - started
    tail = "" if finished.returncode == 0 else _tail(finished.stdout + finished.stderr)
    return RunResult(number, finished.returncode, seconds, tail)


def _tail(output: str) -> str:
    return "\n".join(output.splitlines()[-TAIL_LINES:])


def verdict(results: list[RunResult]) -> tuple[int, str]:
    """O codigo de saida e a linha final do relatorio.

    Separa os tres casos porque cada um pede uma coisa diferente de quem le:
    verde em todas fecha o criterio; algumas reprovadas e a intermitencia que
    este script caca; todas reprovadas e um defeito comum, e o numero de
    execucoes nao diz nada sobre ele.
    """
    failed = [result.number for result in results if not result.ok]
    total = len(results)
    if not failed:
        return 0, f"Suite verde {total} vezes seguidas, sem intermitencia."
    if len(failed) == total:
        return 1, f"Suite reprovou nas {total} execucoes: nao e intermitencia, e defeito."
    numbers = ", ".join(str(number) for number in failed)
    return 1, f"Intermitencia: {len(failed)} de {total} execucoes reprovaram (a {numbers})."


def report(results: list[RunResult]) -> str:
    """Uma linha por execucao, mais a saida de cada reprovada e o veredito."""
    lines = [
        f"{result.number:3d}/{len(results)}  {'ok     ' if result.ok else f'FALHOU({result.code})'}"
        f"  {result.seconds:6.1f}s"
        for result in results
    ]
    for result in results:
        if result.tail:
            lines += [f"\n--- execucao {result.number} ---", result.tail]
    lines += ["", verdict(results)[1]]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="roda a suite N vezes e acusa intermitencia")
    parser.add_argument("--runs", type=int, default=20, help="quantas execucoes (padrao: 20)")
    parser.add_argument("pytest_args", nargs="*", help="o que vier depois de `--` vai para o pytest")
    args = parser.parse_args()

    if args.runs < 1:
        parser.error("--runs precisa ser 1 ou mais")

    results: list[RunResult] = []
    for number in range(1, args.runs + 1):
        result = run_once(number, args.pytest_args)
        results.append(result)
        # Uma linha por execucao, na hora: um job de CI de meia hora sem saida
        # nenhuma parece travado, e quem olha nao sabe se vale esperar.
        state = "ok" if result.ok else f"FALHOU ({result.code})"
        print(f"{number:3d}/{args.runs}  {state}  {result.seconds:.1f}s", flush=True)

    print()
    print(report(results))
    return verdict(results)[0]


if __name__ == "__main__":
    raise SystemExit(main())
