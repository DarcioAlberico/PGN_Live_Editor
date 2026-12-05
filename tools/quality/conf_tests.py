"""conf_tests: por achado CONF da auditoria, qual teste da suite o prova.

Uso:
    uv run python tools/quality/conf_tests.py . \
        --allowlist tools/quality/conf_allowlist.txt --fail

Le os ids e a coluna de evidencia das tabelas de `docs/AUDITORIA_2026-11.md`, varre
`tests/*.py` com a AST e diz, por achado, qual teste cai se o defeito voltar. A
medicao e um criterio da definicao de pronto v3 (`docs/ROADMAP_V3.md`): hoje 78 de 79.

Tres cuidados que a medicao ingenua (procurar `N-03` nos testes) erra:

1. O id aparece colado em nome de teste ou de classe (`test_n03_...`, `N07Tests`,
   `S04MetricsTests`), nao so na forma `N-03`. Os dois formatos contam.
2. A serie `S-xx` tem dois donos. Em `chess_diagram_ocr/` ela e a numeracao do
   ChessVisionOFF (`S-11` de decodificacao, `S-16` de texto de pagina, `S-48` de
   orientacao), nao os achados de `services/` da auditoria. Nos testes desse
   subsistema a serie `S` e ignorada, senao o S-11 da auditoria (PyInstaller) sai
   creditado a um teste de decodificacao.
3. Um id citado no nome, no docstring ou no corpo de uma funcao `test_*`, ou no nome
   da classe que agrupa testes, aponta o teste que cai se o defeito voltar. Um id
   citado so no docstring do modulo, ou num comentario de secao, nao aponta teste
   nenhum: fica num nivel mais fraco, para quem le conferir a mao.

Com `--fail`, sai com codigo 1 se algum achado CONF ficar sem teste nenhum e fora da
lista de excecoes de `--allowlist`, e tambem se a lista tiver entrada velha: achado
que ja tem teste citando o id (a excecao deixou de ser necessaria), teste citado que
nao existe mais (a excecao deixou de provar algo) ou id que nao esta nas tabelas CONF.
Sem isso a lista so cresce, e um teste apagado nao reprova nada. Lista malformada sai
com 2, e auditoria sem nenhuma linha CONF tambem: um portao que nao sabe ler suas
excecoes, ou que nao mediu nada, nao e um portao verde.
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple

AUDIT = Path("docs") / "AUDITORIA_2026-11.md"

#: `N-03` e `n03`/`N03` colado em identificador, sem casar `S-123` nem `R-908`.
ID = re.compile(r"(?<![0-9A-Za-z])([NLSUOQnlsuoq])[-_]?([0-9]{2})(?![0-9])")
TABLE_ROW = re.compile(r"^\|\s*([NLSUOQ]-\d{2})\s*\|([^|]*)\|([^|]*)\|")
ENTRY_ID = re.compile(r"^[NLSUOQ]-\d{2}$")

#: Separa o achado da sua prova, no relatorio e na lista de excecoes.
PROOF_SEPARATOR = "->"
#: Prova vazia de proposito: o achado nao da teste, e a justificativa diz por que.
NO_TEST = "nenhum"

#: Os estados possiveis de um achado, do mais forte ao mais fraco.
STATES = ("teste", "classe", "excecao", "so arquivo", "sem teste")

#: Dois pares sao o mesmo defeito visto de duas camadas (secao 0 da auditoria).
ALIASES = {"S-01": "U-02", "U-02": "S-01", "S-12": "U-06", "U-06": "S-12"}

#: Nos testes do OCR de diagramas a serie `S` e a do ChessVisionOFF, nao a auditoria.
OTHER_OWNER_OF_SERIES_S = ("test_chess_diagram_ocr_", "test_side_to_move")

#: O arquivo que testa este portao monta auditorias de mentira: os ids nele sao dado
#: de teste, e nenhum nivel conta.
FILE_THAT_TESTS_THE_GATE = "test_conf_tests.py"

#: O arquivo que *fala sobre* a medicao cita no docstring os achados que a lista de
#: excecoes cobre. A prova dele sao os seus proprios testes (niveis 1 e 2); a prosa
#: que explica a medicao nao prova achado nenhum (niveis 3 e 4).
FILE_ABOUT_THE_MEASUREMENT = "test_auditoria_lacunas.py"


def ids_in(text: str, filename: str) -> set[str]:
    """Os ids de achado citados em `text`, com os dois donos da serie `S` separados."""
    if filename == FILE_THAT_TESTS_THE_GATE:
        return set()
    found = {f"{letter.upper()}-{number}" for letter, number in ID.findall(text)}
    if filename.startswith(OTHER_OWNER_OF_SERIES_S):
        found = {ident for ident in found if not ident.startswith("S-")}
    return found


class Excuse(NamedTuple):
    """Uma linha da lista de excecoes. `test` e None quando o achado nao da teste."""

    test: str | None
    reason: str
    line: int


class AllowlistError(ValueError):
    """Lista de excecoes que o portao nao consegue ler."""


def read_allowlist(path: Path) -> dict[str, Excuse]:
    """Le `N-03 -> arquivo.py::teste  # justificativa`, uma por linha.

    A prova e o nome do teste que cai se o defeito voltar, ou `nenhum` para o achado
    que nao da teste. A justificativa e obrigatoria: sem ela, uma entrada nao diz por
    que o achado fica de fora do portao, e a lista deixa de ser divida registrada para
    ser so uma lista de ids. Linha em branco e linha que comeca por `#` (o cabecalho
    do arquivo) passam batidas.

    O numero da linha vai no valor, para o portao poder dizer qual linha tirar quando
    a entrada fica velha. A chave e o id, entao entrada repetida conta uma vez.
    """
    allowed: dict[str, Excuse] = {}
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        entry, _, justification = raw.partition("#")
        if not entry.strip():
            continue
        if not justification.strip():
            raise AllowlistError(f"{path}:{number}: falta a justificativa depois de `#`: {raw.strip()!r}")
        ident, separator, proof = (part.strip() for part in entry.partition(PROOF_SEPARATOR))
        if not separator or not ENTRY_ID.match(ident) or not proof:
            raise AllowlistError(
                f"{path}:{number}: esperado `N-03 {PROOF_SEPARATOR} arquivo.py::teste  # justificativa`, "
                f"veio {raw.strip()!r}"
            )
        if proof != NO_TEST and "::" not in proof:
            raise AllowlistError(f"{path}:{number}: a prova e `arquivo.py::teste` ou `{NO_TEST}`, veio {proof!r}")
        allowed[ident] = Excuse(None if proof == NO_TEST else proof, justification.strip(), number)
    return allowed


@dataclass
class Finding:
    """Um achado CONF e os lugares da suite que citam o id dele."""

    ident: str
    severity: str
    evidence: str
    tests: list[str] = field(default_factory=list)
    classes: list[str] = field(default_factory=list)
    modules: list[str] = field(default_factory=list)
    comments: list[str] = field(default_factory=list)
    excuse: Excuse | None = None
    excused_test_exists: bool = False

    @property
    def proven_by_id(self) -> bool:
        """Algum lugar da suite cita o id. Uma excecao para o achado fica desnecessaria."""
        return bool(self.tests or self.classes or self.modules or self.comments)

    @property
    def excused(self) -> bool:
        """A lista cobre o achado: sem teste por decisao, ou com um teste que existe."""
        if self.excuse is None:
            return False
        return self.excuse.test is None or self.excused_test_exists

    @property
    def verdict(self) -> tuple[str, str]:
        """O estado do achado e o que o prova, decididos num lugar so.

        Os dois saem da mesma escada de niveis: separados, um nivel novo entraria em
        uma e nao na outra, e o relatorio diria um estado com a prova de outro.
        """
        if self.tests:
            return "teste", ", ".join(self.tests)
        if self.classes:
            return "classe", "classe: " + ", ".join(self.classes)
        if self.modules:
            return "so arquivo", "docstring do modulo: " + ", ".join(self.modules)
        if self.comments:
            return "so arquivo", "comentario: " + ", ".join(self.comments)
        if self.excuse is None:
            return "sem teste", "nenhum"
        if self.excuse.test is None:
            return "sem teste", f"{NO_TEST} -- {self.excuse.reason}"
        if self.excused_test_exists:
            return "excecao", f"{self.excuse.test} (nao cita o id)"
        return "sem teste", f"{self.excuse.test} -- nao existe mais"

    @property
    def state(self) -> str:
        return self.verdict[0]

    @property
    def proof(self) -> str:
        return self.verdict[1]


def conf_findings(audit: Path) -> dict[str, Finding]:
    """Os achados cuja coluna de evidencia comeca com CONF, na ordem do documento."""
    found: dict[str, Finding] = {}
    for line in audit.read_text(encoding="utf-8").splitlines():
        match = TABLE_ROW.match(line.strip())
        if not match:
            continue
        ident, severity, evidence = (part.strip() for part in match.groups())
        if not evidence.startswith("CONF"):
            continue
        found.setdefault(ident, Finding(ident, severity, evidence))
    return found


class Definition(NamedTuple):
    name: str
    start: int
    end: int
    is_test: bool
    is_class: bool


def definitions(tree: ast.Module) -> list[Definition]:
    """Classes e funcoes do modulo, com o nome qualificado e o intervalo de linhas."""
    found: list[Definition] = []

    def visit(node: ast.AST, prefix: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.ClassDef):
                qualified = f"{prefix}{child.name}"
                found.append(Definition(qualified, child.lineno, child.end_lineno or child.lineno, False, True))
                visit(child, f"{qualified}.")
            elif isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef):
                qualified = f"{prefix}{child.name}"
                is_test = child.name.startswith("test")
                found.append(Definition(qualified, child.lineno, child.end_lineno or child.lineno, is_test, False))

    visit(tree, "")
    return found


def scan(root: Path, findings: dict[str, Finding]) -> None:
    """Varre `tests/*.py` e anota, em cada achado, os quatro niveis de citacao do id."""
    for path in sorted((root / "tests").glob("*.py")):
        source = path.read_text(encoding="utf-8")
        lines = source.splitlines()
        label = path.name
        tree = ast.parse(source)
        defined = definitions(tree)
        tests = [item for item in defined if item.is_test]
        classes = [item for item in defined if item.is_class]

        # Nivel 1: o id esta no nome, no docstring ou no corpo de uma funcao `test_*`.
        for test in tests:
            chunk = "\n".join(lines[test.start - 1 : test.end])
            for ident in sorted(ids_in(chunk, label)):
                if ident in findings:
                    findings[ident].tests.append(f"{label}::{test.name}")

        # Nivel 2: o id esta no nome ou no docstring da classe que agrupa os testes.
        for group in classes:
            head = "\n".join(lines[group.start - 1 : min(group.end, group.start + 6)])
            inside = [item.name for item in tests if group.start <= item.start <= group.end]
            for ident in sorted(ids_in(f"{group.name}\n{head}", label)):
                if ident not in findings:
                    continue
                if any(name.startswith(f"{label}::{group.name}") for name in findings[ident].tests):
                    continue
                findings[ident].classes.extend(f"{label}::{name}" for name in inside)

        if label == FILE_ABOUT_THE_MEASUREMENT:
            continue

        # Nivel 3: docstring do modulo.
        for ident in sorted(ids_in(ast.get_docstring(tree) or "", label)):
            if ident in findings:
                findings[ident].modules.append(label)

        # Nivel 4: qualquer outra mencao -- comentario de secao, auxiliar, constante.
        covered = {(item.start, item.end) for item in tests}
        for number, line in enumerate(lines, start=1):
            if any(start <= number <= end for start, end in covered):
                continue
            for ident in sorted(ids_in(line, label)):
                if ident in findings:
                    findings[ident].comments.append(f"{label}:{number}")


def apply_allowlist(root: Path, findings: dict[str, Finding], allowed: dict[str, Excuse]) -> list[tuple[int, str]]:
    """Liga cada excecao ao seu achado e devolve as entradas velhas, com linha e motivo.

    Entrada velha e a excecao que sobreviveu ao que a justificava: o achado ganhou um
    teste que cita o id, o teste citado saiu da suite, ou o id nunca esteve nas tabelas
    CONF. Nenhuma expira sozinha -- so este portao as tira.
    """
    stale: list[tuple[int, str]] = []
    for ident, excuse in allowed.items():
        finding = findings.get(ident)
        if finding is None:
            stale.append((excuse.line, f"{ident} nao esta nas tabelas CONF da auditoria; tire a linha"))
            continue
        finding.excuse = excuse
        if finding.proven_by_id:
            stale.append((excuse.line, f"{ident} ja tem teste que cita o id ({finding.proof}); tire a linha"))
            continue
        if excuse.test is None:
            continue
        filename, _, qualified = excuse.test.partition("::")
        source = root / "tests" / filename
        name = qualified.rpartition(".")[2]
        finding.excused_test_exists = source.is_file() and f"def {name}(" in source.read_text(encoding="utf-8")
        if not finding.excused_test_exists:
            stale.append((excuse.line, f"{ident}: o teste citado nao existe mais ({excuse.test})"))
    return sorted(stale)


def main() -> int:
    parser = argparse.ArgumentParser(description="achado CONF da auditoria -> teste que o prova")
    parser.add_argument("root", type=Path, help="raiz do repositorio")
    parser.add_argument(
        "--allowlist",
        type=Path,
        help=f"lista de excecoes (`N-03 {PROOF_SEPARATOR} arquivo.py::teste  # justificativa`)",
    )
    parser.add_argument("--fail", action="store_true", help="codigo 1 se algum achado CONF ficar sem teste")
    args = parser.parse_args()

    try:
        allowed = read_allowlist(args.allowlist) if args.allowlist else {}
    except AllowlistError as error:
        print(error, file=sys.stderr)
        return 2

    audit = args.root / AUDIT
    findings = conf_findings(audit)
    if not findings:
        print(f"{audit}: nenhuma linha CONF lida; o portao nao mediu nada", file=sys.stderr)
        return 2
    scan(args.root, findings)
    stale = apply_allowlist(args.root, findings, allowed)

    violations = [found for found in findings.values() if found.state == "sem teste" and not found.excused]
    proven = [found for found in findings.values() if found.state != "sem teste"]
    print(
        f"{len(findings)} achados CONF, {len(proven)} com um teste que os prova, "
        f"{len(violations)} sem teste fora da lista, {len(stale)} velhas na lista"
    )

    width = max(len(found.ident) for found in findings.values())
    for found in findings.values():
        print(f"{found.ident:<{width}}  {found.state:<10}  {found.proof}")

    board = dict.fromkeys(STATES, 0)
    for found in findings.values():
        board[found.state] += 1
    print("\n" + "  ".join(f"{state}: {count}" for state, count in board.items()))
    print(f"com um teste que os prova: {len(proven)} de {len(findings)}")

    print("\nSem teste:")
    for found in findings.values():
        if found.state != "sem teste":
            continue
        alias = ALIASES.get(found.ident)
        note = ""
        if alias in findings and findings[alias].state != "sem teste":
            note = f" (mesmo defeito que {alias}, que tem teste)"
        excused = "  (lista de excecoes)" if found.excused else ""
        print(f"  {found.ident:<5} {found.severity:<22} {found.proof}{note}{excused}")

    for line, reason in stale:
        print(f"{args.allowlist}:{line}: entrada velha -- {reason}")
    return 1 if args.fail and (violations or stale) else 0


if __name__ == "__main__":
    raise SystemExit(main())
