"""mutator: teste de mutacao por AST que nunca toca o projeto de verdade.

Uso:
    uv run python tools/quality/mutator.py pgn_live_editor/core/candidates.py \
        --tests tests/test_regressions.py tests/test_historic_guards.py --max 25

Copia o pacote, os testes e `Trabalhos Salvos/` para uma pasta temporaria,
aplica UMA mutacao por vez na copia e roda os testes indicados com `-x`.
Mutante que os testes nao matam e "sobrevivente": uma regra sem teste que a
segure. Mutante que trava alem de `--timeout` conta como morto (um laco
infinito e uma falha visivel).

Com `--importers`, o mutante que escapa de `--tests` ainda enfrenta os outros
testes que importam o modulo, achados na hora. A lista escrita a mao envelhece:
um teste novo do modulo ficava fora dela, e a regra que ele segura contava como
solta. O relatorio diz quantos morreram assim; se forem muitos, a lista pede
revisao (ela so existe para o caso comum ser rapido).

Mutacoes: troca de comparacao (< <=, == !=, in/not in, is/is not), + <-> -,
* <-> //, and <-> or, remove `not`, inteiro +1, booleano invertido e
`return x` -> `return None` (pulado quando x ja e None, e quando e booleano:
`None` no lugar de `False` da no mesmo num `if`, e a inversao ja o cobre).

A amostra e deterministica (`--seed`), para que dois relatorios sejam comparaveis.

Com `--fail`, sai com codigo 1 se o placar ficar abaixo de `--min-score`
(portao do SPEC_V3 §9: >= 80 % nos modulos de decisao, no CI noturno). Sem ele
so relata, que e o que valia antes: medir sem reprovar deixa a regra sem teste
passar calada, do mesmo jeito que acontecia com o CRAP e com a duplicacao antes
da Fase 23. Suite que ja falha sem mutacao nenhuma sai com 2 -- nao ha placar a
medir, e um portao que nao sabe medir nao e um portao verde.
"""

from __future__ import annotations

import argparse
import ast
import copy
import importlib.util
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[2]


class Score(NamedTuple):
    """O placar de um modulo: quantos mutantes morreram, de quantos.

    `NamedTuple` e nao `dataclass` pelo mesmo motivo do `crapper`: a suite
    carrega esta ferramenta por `importlib`, fora de `sys.modules`, e ali um
    `dataclass` com anotacao adiada nao resolve o proprio tipo.
    """

    killed: int
    survivors: int
    #: Mutantes que travaram alem do `--timeout`. Contam como mortos (um laco
    #: infinito e uma falha visivel), e aparecem a parte porque placar alto feito
    #: de timeout nao e a mesma coisa que placar alto feito de teste.
    timeouts: int
    #: Mortos so por teste fora de `--tests`: contam como mortos, e dizem que a lista envelheceu.
    outside: int = 0

    @property
    def total(self) -> int:
        return self.killed + self.survivors


def verdict(module: str, score: Score, min_score: float) -> tuple[int, str]:
    """O codigo de saida e a linha de placar do relatorio.

    Modulo sem mutante nenhum **passa**: nao ha regra escapando, so nao ha o que
    mutar (modulo de tabela, de constantes). Reprovar ali seria o portao cobrando
    teste de mutacao de quem nao tem mutacao possivel -- e, pior, um `--max` que
    amostrasse zero viraria uma reprovacao que ninguem explica.
    """
    if not score.total:
        return 0, f"{module}: nenhum mutante -- o modulo nao tem no que mutar."

    ratio = score.killed / score.total
    line = (
        f"{module}: {score.total} mutantes, {score.killed} mortos "
        f"({score.timeouts} por timeout, {score.outside} por teste fora da lista), {score.survivors} sobreviventes, placar {ratio:.0%}"
    )
    if ratio < min_score:
        return 1, f"{line} -- abaixo do minimo de {min_score:.0%}"
    return 0, line


CMP_SWAP = {
    ast.Lt: ast.LtE,
    ast.LtE: ast.Lt,
    ast.Gt: ast.GtE,
    ast.GtE: ast.Gt,
    ast.Eq: ast.NotEq,
    ast.NotEq: ast.Eq,
    ast.In: ast.NotIn,
    ast.NotIn: ast.In,
    ast.Is: ast.IsNot,
    ast.IsNot: ast.Is,
}
BIN_SWAP = {ast.Add: ast.Sub, ast.Sub: ast.Add, ast.Mult: ast.FloorDiv, ast.FloorDiv: ast.Mult}


def candidates(tree: ast.AST):
    for node in ast.walk(tree):
        if isinstance(node, ast.Compare):
            for index, op in enumerate(node.ops):
                if type(op) in CMP_SWAP:
                    yield ("cmp", node, index)
        elif isinstance(node, ast.BinOp) and type(node.op) in BIN_SWAP:
            yield ("bin", node, None)
        elif isinstance(node, ast.BoolOp):
            yield ("bool", node, None)
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            yield ("not", node, None)
        elif isinstance(node, ast.Constant) and type(node.value) is int:
            yield ("int", node, None)
        elif isinstance(node, ast.Constant) and type(node.value) is bool:
            yield ("boolc", node, None)
        elif isinstance(node, ast.Return) and node.value is not None:
            pointless = isinstance(node.value, ast.Constant) and (
                node.value.value is None or type(node.value.value) is bool
            )
            if not pointless:
                yield ("ret", node, None)


class Apply(ast.NodeTransformer):
    def __init__(self, target, kind, index):
        self.target, self.kind, self.index = target, kind, index

    def generic_visit(self, node):
        node = super().generic_visit(node)
        if node is not self.target:
            return node
        if self.kind == "cmp":
            node.ops[self.index] = CMP_SWAP[type(node.ops[self.index])]()
        elif self.kind == "bin":
            node.op = BIN_SWAP[type(node.op)]()
        elif self.kind == "bool":
            node.op = ast.Or() if isinstance(node.op, ast.And) else ast.And()
        elif self.kind == "not":
            return node.operand
        elif self.kind == "int":
            node.value = node.value + 1
        elif self.kind == "boolc":
            node.value = not node.value
        elif self.kind == "ret":
            node.value = ast.Constant(value=None)
        return node


def copy_project(work: Path) -> None:
    shutil.copytree(ROOT / "pgn_live_editor", work / "pgn_live_editor", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(ROOT / "tests", work / "tests", ignore=shutil.ignore_patterns("__pycache__"))
    if (ROOT / "Trabalhos Salvos").exists():
        shutil.copytree(ROOT / "Trabalhos Salvos", work / "Trabalhos Salvos")
    shutil.copy(ROOT / "pyproject.toml", work / "pyproject.toml")


def write_mutant(target: Path, source: str) -> None:
    """Grava o mutante e apaga o bytecode do anterior.

    O Python confere o `.pyc` pela data em segundos e pelo tamanho do fonte. Dois
    mutantes do mesmo tamanho gravados no mesmo segundo -- modulo pequeno, runner
    rapido -- rodavam os dois com o codigo do primeiro, e o placar mudava de um
    dia para o outro sem o projeto mudar.
    """
    target.write_text(source, encoding="utf-8")
    Path(importlib.util.cache_from_source(str(target))).unlink(missing_ok=True)


def _imports(source: str, package: str, name: str) -> bool:
    """Se o codigo importa o modulo `package.name`, no topo ou dentro de uma funcao."""
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import) and any(alias.name == f"{package}.{name}" for alias in node.names):
            return True
        if isinstance(node, ast.ImportFrom) and (
            node.module == f"{package}.{name}"
            or (node.module == package and any(alias.name == name for alias in node.names))
        ):
            return True
    return False


def importers(work: Path, module: str, listed: list[str]) -> list[str]:
    """Os testes que importam o modulo e nao estao na lista."""
    *package, name = Path(module).with_suffix("").parts
    found = [
        path.relative_to(work).as_posix()
        for path in sorted((work / "tests").glob("test_*.py"))
        if _imports(path.read_text(encoding="utf-8"), ".".join(package), name)
    ]
    return [test for test in found if test not in listed]


def outcome_of(work: Path, tests: list[str], others: list[str], timeout: float) -> str:
    """`fail`, `timeout`, `outside` (morto so por um teste fora da lista) ou `pass` (sobreviveu)."""
    outcome = run_tests(work, tests, timeout)
    if outcome != "pass" or not others:
        return outcome
    second = run_tests(work, others, timeout)
    return "outside" if second == "fail" else second


def run_tests(work: Path, tests: list[str], timeout: float) -> str:
    command = [sys.executable, "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider", *tests]
    try:
        result = subprocess.run(command, cwd=work, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return "timeout"
    return "pass" if result.returncode == 0 else "fail"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("module", help="caminho do modulo a mutar, relativo a raiz do projeto")
    parser.add_argument("--tests", nargs="+", required=True)
    parser.add_argument("--max", type=int, default=25, help="quantos mutantes amostrar")
    parser.add_argument("--seed", type=int, default=1234)
    parser.add_argument("--timeout", type=float, default=300.0, help="segundos por mutante")
    parser.add_argument("--min-score", type=float, default=0.8, help="placar minimo com --fail (padrao: 0,8)")
    parser.add_argument(
        "--importers",
        action="store_true",
        help="o mutante que escapa de --tests enfrenta tambem os outros testes que importam o modulo",
    )
    parser.add_argument("--fail", action="store_true", help="codigo 1 se o placar ficar abaixo de --min-score")
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix="mutator-") as tmp:
        work = Path(tmp)
        copy_project(work)
        target = work / args.module
        original = target.read_text(encoding="utf-8")
        tree = ast.parse(original)
        found = list(candidates(tree))
        random.Random(args.seed).shuffle(found)
        sample = found[: args.max]

        others = importers(work, args.module, args.tests) if args.importers else []
        if run_tests(work, [*args.tests, *others], args.timeout) != "pass":
            print("A suite ja falha sem mutacao nenhuma; nada a medir.")
            return 2

        order = list(ast.walk(tree))
        lines = original.splitlines()
        killed = timeouts = outside = 0
        survivors: list[str] = []
        for kind, node, index in sample:
            mutated_tree = copy.deepcopy(tree)
            twin = list(ast.walk(mutated_tree))[order.index(node)]
            mutated = ast.fix_missing_locations(Apply(twin, kind, index).visit(mutated_tree))
            write_mutant(target, ast.unparse(mutated))
            outcome = outcome_of(work, args.tests, others, args.timeout)
            if outcome == "pass":
                line = getattr(node, "lineno", 0)
                survivors.append(f"{args.module}:{line} [{kind}] {lines[line - 1].strip()[:100]}")
            else:
                killed += 1
                timeouts += outcome == "timeout"
                outside += outcome == "outside"

    code, line = verdict(args.module, Score(killed, len(survivors), timeouts, outside), args.min_score)
    print(line)
    for survivor in survivors:
        print("  SOBREVIVEU", survivor)
    return code if args.fail else 0


if __name__ == "__main__":
    raise SystemExit(main())
