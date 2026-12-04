"""Catraca de tipos da `ui/`: a contagem de erros por arquivo só pode cair (R-703).

`core/` e `services/` são obrigatórios e estão limpos -- `uv run mypy` é o portão
deles. A `ui/` entra em modo gradual: cada arquivo que ainda erra tem uma linha em
`[tool.mypy_ratchet.baseline]` do `pyproject.toml` com quantos erros ele tem hoje, e
este script falha se algum número subir, se um arquivo fora da lista passar a errar,
ou se um número ficar alto demais depois de o arquivo melhorar. A lista é, então, uma
lista de exclusões que só diminui: arquivo zerado sai dela e passa a ser obrigatório.

    python tools/ci/mypy_ratchet.py            # confere (o CI roda isto)
    python tools/ci/mypy_ratchet.py --update   # grava as contagens de hoje

O `--update` existe para baixar a catraca sem contar erro na mão: corrija os tipos,
rode com `--update` e comite o `pyproject.toml` junto com a correção.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
PYPROJECT = REPO_ROOT / "pyproject.toml"
BASELINE_HEADER = "[tool.mypy_ratchet.baseline]"
# `caminho:linha: error:` e `caminho:linha:coluna: error:`. O `.+?` nao para no
# `C:` de um caminho absoluto do Windows porque ali nao vem digito depois.
ERROR_LINE = re.compile(r"^(.+?):\d+:(?:\d+:)? error:")


def parse_counts(output: str) -> dict[str, int]:
    """Erros por arquivo na saída do mypy, com o caminho em barras normais."""
    counts: dict[str, int] = {}
    for line in output.splitlines():
        match = ERROR_LINE.match(line)
        if match is None:
            continue
        path = match.group(1).replace("\\", "/")
        counts[path] = counts.get(path, 0) + 1
    return counts


def compare(counts: dict[str, int], baseline: dict[str, int]) -> list[str]:
    """As queixas da catraca, uma linha por arquivo. Lista vazia é verde."""
    problems: list[str] = []
    for path in sorted(set(counts) | set(baseline)):
        found = counts.get(path, 0)
        allowed = baseline.get(path, 0)
        if found > allowed and path in baseline:
            problems.append(f"{path}: {found} erros, o teto é {allowed}. A catraca nao sobe.")
        elif found > allowed:
            problems.append(f"{path}: {found} erros e nenhuma linha na catraca. Este arquivo era obrigatorio.")
        elif found < allowed:
            problems.append(f"{path}: {found} erros, o teto ainda é {allowed}. Rode --update e comite o pyproject.")
    return problems


def read_config() -> tuple[list[str], dict[str, int]]:
    config = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))["tool"]["mypy_ratchet"]
    return list(config["paths"]), dict(config["baseline"])


def run_mypy(paths: list[str]) -> str:
    completed = subprocess.run(
        [sys.executable, "-m", "mypy", *paths],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
    )
    output = completed.stdout + completed.stderr
    # Um mypy que nao chegou a verificar nada -- configuracao quebrada, modulo
    # que nao importa -- devolveria zero erro, e `--update` desarmaria a catraca
    # sem ninguem notar. So a linha de resumo prova que ele contou.
    if "Success: no issues found" not in output and "Found " not in output:
        raise SystemExit(f"O mypy nao produziu um resumo de erros; a contagem nao vale:\n{output}")
    return output


def write_baseline(counts: dict[str, int]) -> None:
    """Troca o bloco `[tool.mypy_ratchet.baseline]` pelas contagens de agora."""
    lines = PYPROJECT.read_text(encoding="utf-8").splitlines()
    start = lines.index(BASELINE_HEADER)
    end = start + 1
    while end < len(lines) and not lines[end].startswith("["):
        end += 1
    block = [BASELINE_HEADER] + [f'"{path}" = {count}' for path, count in sorted(counts.items()) if count]
    PYPROJECT.write_text("\n".join(lines[:start] + block + [""] + lines[end:]) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--update", action="store_true", help="grava as contagens de hoje no pyproject.toml")
    args = parser.parse_args(argv)

    paths, baseline = read_config()
    counts = parse_counts(run_mypy(paths))
    total = sum(counts.values())

    if args.update:
        write_baseline(counts)
        print(f"Catraca gravada: {total} erros em {len(counts)} arquivos de {', '.join(paths)}.")
        return 0

    problems = compare(counts, baseline)
    if problems:
        print(f"A catraca de tipos de {', '.join(paths)} nao fecha:", file=sys.stderr)
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
        print("\nCorrija os tipos, ou rode `python tools/ci/mypy_ratchet.py --update`", file=sys.stderr)
        print("se a contagem baixou, e comite o pyproject.toml.", file=sys.stderr)
        return 1

    print(f"Catraca fechada: {total} erros em {len(counts)} arquivos de {', '.join(paths)}, nenhum acima do teto.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
