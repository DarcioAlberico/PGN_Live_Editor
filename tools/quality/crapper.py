"""crapper: CRAP por funcao = cc² · (1 − cobertura)³ + cc.

Uso:
    uv run coverage run -m pytest -q
    uv run coverage json -o coverage.json
    uv run python tools/quality/crapper.py coverage.json pgn_live_editor/core --threshold 10

A complexidade ciclomatica vem da AST (1 + pontos de decisao, estilo McCabe); a
cobertura de cada funcao, das linhas executadas/faltantes do JSON do coverage.py
dentro do intervalo da funcao, sem as funcoes aninhadas. Funcao de modulo que o
coverage nunca viu conta como 0 % coberta.

Com `--fail`, sai com codigo 1 se alguma funcao passar do limite e nao estiver na
allowlist de `--allowlist` (portao de CI, R-908), e tambem se a allowlist tiver
entrada velha: linha que nao corresponde a nenhuma funcao medida acima do limite,
porque a funcao sumiu, foi renomeada ou ganhou teste. Sem isso a allowlist so
cresce, e uma divida ja paga fica listada para sempre. Allowlist malformada sai
com 2: um portao que nao sabe ler suas excecoes nao e um portao verde.
"""

from __future__ import annotations

import argparse
import ast
import json
import sys
from pathlib import Path, PureWindowsPath
from typing import NamedTuple

DECISIONS = (
    ast.If,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.IfExp,
    ast.ExceptHandler,
    ast.Assert,
    ast.comprehension,
    ast.match_case,
)
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


def complexity(function: ast.AST) -> int:
    value = 1
    for node in ast.walk(function):
        if node is not function and isinstance(node, (*FUNCTIONS, ast.Lambda)):
            continue
        if isinstance(node, DECISIONS):
            value += 1
            if isinstance(node, ast.comprehension):
                value += len(node.ifs)
        elif isinstance(node, ast.BoolOp):
            value += len(node.values) - 1
    return value


def nested_lines(function: ast.AST) -> set[int]:
    lines: set[int] = set()
    for node in ast.walk(function):
        if node is not function and isinstance(node, FUNCTIONS):
            lines.update(range(node.lineno, (node.end_lineno or node.lineno) + 1))
    return lines


class CrapRow(NamedTuple):
    """Uma funcao medida. `path` e `name` sao a chave da allowlist, nao `lineno`:
    o numero de linha muda a cada edicao do modulo, e uma excecao nao expira por
    isso."""

    crap: float
    cc: int
    covered: float
    path: str
    lineno: int
    name: str

    @property
    def location(self) -> str:
        return f"{self.path}:{self.lineno}"


class AllowlistError(ValueError):
    """Allowlist que o portao nao consegue ler."""


def read_allowlist(path: Path) -> dict[tuple[str, str], int]:
    """Le `caminho:funcao  # justificativa`, uma por linha, com a linha de cada entrada.

    A justificativa e obrigatoria: sem ela, uma entrada nao diz por que a funcao
    fica de fora do portao, e a allowlist deixa de ser divida registrada para ser
    so uma lista de nomes. Linha em branco e linha que comeca por `#` (o cabecalho
    do arquivo) passam batidas.

    O valor e o numero da linha, para o portao poder dizer qual linha tirar quando
    a entrada fica velha. A chave continua sendo `(caminho, funcao)`, entao `in`
    vale como valia no conjunto que isto era, e entrada repetida conta uma vez.
    """
    allowed: dict[tuple[str, str], int] = {}
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        entry, _, justification = raw.partition("#")
        if not entry.strip():
            continue
        if not justification.strip():
            raise AllowlistError(f"{path}:{number}: falta a justificativa depois de `#`: {raw.strip()!r}")
        module, separator, function = entry.strip().rpartition(":")
        if not separator or not module or not function:
            raise AllowlistError(f"{path}:{number}: esperado `caminho:funcao  # justificativa`, veio {raw.strip()!r}")
        # `PureWindowsPath`: a barra invertida vira `/` em qualquer sistema; `Path` no
        # Linux a deixa como parte do nome, e a entrada nunca casaria.
        allowed[PureWindowsPath(module).as_posix(), function] = number
    return allowed


def crap_rows(coverage_json: Path, root: Path) -> list[CrapRow]:
    coverage = json.loads(coverage_json.read_text(encoding="utf-8"))
    files = {Path(name).as_posix().lower(): data for name, data in coverage["files"].items()}
    rows = []
    for path in sorted(root.rglob("*.py")):
        relative = path.as_posix().lower()
        key = next((name for name in files if relative.endswith(name) or name.endswith(relative)), None)
        data = files.get(key) if key else None
        executed = set(data["executed_lines"]) if data else set()
        missing = set(data["missing_lines"]) if data else None
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for function in ast.walk(tree):
            if not isinstance(function, FUNCTIONS):
                continue
            span = set(range(function.lineno, (function.end_lineno or function.lineno) + 1)) - nested_lines(function)
            if missing is None:
                covered = 0.0
            else:
                hit, miss = len(span & executed), len(span & missing)
                covered = hit / (hit + miss) if hit + miss else 1.0
            cc = complexity(function)
            crap = cc**2 * (1 - covered) ** 3 + cc
            rows.append(CrapRow(crap, cc, covered, path.as_posix(), function.lineno, function.name))
    rows.sort(key=lambda row: (-row.crap, row.path, row.lineno))
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description="CRAP por funcao")
    parser.add_argument("coverage_json", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("--threshold", type=float, default=10.0)
    parser.add_argument("--fail", action="store_true", help="codigo 1 se alguma funcao passar do limite")
    parser.add_argument(
        "--allowlist",
        type=Path,
        help="arquivo com as funcoes que podem passar do limite (`caminho:funcao  # justificativa`)",
    )
    args = parser.parse_args()

    try:
        allowed = read_allowlist(args.allowlist) if args.allowlist else {}
    except AllowlistError as error:
        print(error, file=sys.stderr)
        return 2

    rows = crap_rows(args.coverage_json, args.root)
    over = [row for row in rows if row.crap >= args.threshold]
    violations = [row for row in over if (row.path, row.name) not in allowed]
    # Entrada velha: nenhuma funcao acima do limite corresponde a ela. A funcao sumiu,
    # foi renomeada ou ganhou teste, e a excecao nao expira sozinha -- so este portao a
    # tira. Pega tambem entrada de modulo fora de `root`, que o portao nunca mede.
    measured = {(row.path, row.name) for row in over}
    stale = sorted((number, key) for key, number in allowed.items() if key not in measured)
    print(
        f"{len(rows)} funcoes, {len(over)} com CRAP >= {args.threshold:g}, "
        f"{len(violations)} fora da allowlist, {len(stale)} velhas na allowlist"
    )
    for row in over:
        excused = "" if row in violations else "  (allowlist)"
        print(f"{row.crap:8.1f}  cc={row.cc:3d}  cob={row.covered:5.0%}  {row.name:40s} {row.location}{excused}")
    for number, (module, function) in stale:
        print(
            f"{args.allowlist}:{number}: entrada velha -- nada medido acima de "
            f"{args.threshold:g} corresponde a {module}:{function}; tire a linha"
        )
    return 1 if args.fail and (violations or stale) else 0


if __name__ == "__main__":
    raise SystemExit(main())
