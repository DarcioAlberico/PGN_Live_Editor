"""dryer: funcoes duplicadas, por semelhanca de tokens normalizados.

Uso:
    uv run python tools/quality/dryer.py pgn_live_editor --min-rank 0.8

Nomes viram `N` e literais viram `L` (palavras-chave ficam), entao uma copia
renomeada ainda casa. A nota e o `ratio()` do difflib sobre as duas sequencias.
Funcoes com menos de `--min-tokens` tokens ficam de fora (getters e afins).

Com `--fail`, sai com codigo 1 se algum par passar da nota e nao estiver na
allowlist de `--allowlist` (portao de CI, R-909), e tambem se a allowlist tiver
entrada velha: linha que nao corresponde a nenhum par medido acima da nota,
porque uma das funcoes sumiu, foi renomeada ou a uniao aconteceu. Sem isso a
allowlist so cresce, e uma divida ja paga fica listada para sempre. Allowlist
malformada sai com 2: um portao que nao sabe ler suas excecoes nao e um portao
verde.
"""

from __future__ import annotations

import argparse
import ast
import io
import sys
import textwrap
import tokenize
from difflib import SequenceMatcher
from pathlib import Path, PureWindowsPath
from typing import NamedTuple

KEYWORDS = {
    "def", "return", "if", "elif", "else", "for", "while", "in", "not", "and", "or", "is",
    "None", "True", "False", "try", "except", "finally", "with", "as", "class", "lambda",
    "yield", "break", "continue", "pass", "raise", "self", "import", "from",
}  # fmt: skip
SKIPPED = (tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT, tokenize.ENDMARKER)

#: Separa os dois lados de um par, no relatorio e na allowlist.
PAIR_SEPARATOR = "<->"

#: Um lado de um par: `caminho:funcao`, sem numero de linha.
Side = tuple[str, str]
#: A chave de um par: os dois lados em ordem fixa, entao `A <-> B` e `B <-> A` sao o mesmo.
PairKey = tuple[Side, Side]


def normalized_tokens(source: str) -> list[str]:
    tokens = []
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type in SKIPPED:
            continue
        if token.type == tokenize.NAME:
            tokens.append(token.string if token.string in KEYWORDS else "N")
        elif token.type in (tokenize.NUMBER, tokenize.STRING):
            tokens.append("L")
        else:
            tokens.append(token.string)
    return tokens


class Unit(NamedTuple):
    """Uma funcao medida. `path` e `name` sao a chave da allowlist, nao `lineno`:
    o numero de linha muda a cada edicao do modulo, e uma excecao nao expira por
    isso."""

    path: str
    lineno: int
    name: str
    tokens: list[str]

    @property
    def location(self) -> str:
        return f"{self.path}:{self.lineno}"

    @property
    def side(self) -> Side:
        return self.path, self.name


class Pair(NamedTuple):
    rank: float
    size: int
    first: Unit
    second: Unit

    @property
    def key(self) -> PairKey:
        return pair_key(self.first.side, self.second.side)


def pair_key(first: Side, second: Side) -> PairKey:
    """A chave de um par, na ordem que nao depende de quem o dryer achou primeiro.

    Duas funcoes de **mesmo nome no mesmo arquivo** (dois `decide` de uma familia
    de estrategias, por exemplo) dao os dois lados iguais: a chave vale para
    qualquer par entre elas, e nao sabe distinguir um terceiro irmao que apareca
    depois. E o preco de nao usar numero de linha, e e o preco certo.
    """
    low, high = sorted((first, second))
    return low, high


class AllowlistError(ValueError):
    """Allowlist que o portao nao consegue ler."""


def _side(text: str, path: Path, number: int) -> Side:
    module, separator, function = text.strip().rpartition(":")
    if not separator or not module or not function:
        raise AllowlistError(f"{path}:{number}: esperado `caminho:funcao`, veio {text.strip()!r}")
    # `PureWindowsPath`: a barra invertida vira `/` em qualquer sistema (veja o crapper).
    return PureWindowsPath(module).as_posix(), function


def read_allowlist(path: Path) -> dict[PairKey, int]:
    """Le `caminho:funcao <-> caminho:funcao  # justificativa`, com a linha de cada par.

    A justificativa e obrigatoria: sem ela, uma entrada nao diz por que aquele
    par fica de fora do portao, e a allowlist deixa de ser divida registrada para
    ser so uma lista de nomes. Linha em branco e linha que comeca por `#` (o
    cabecalho do arquivo) passam batidas.

    O valor e o numero da linha, para o portao poder dizer qual linha tirar quando
    a entrada fica velha. A chave continua sendo o `PairKey`, entao `in` vale como
    valia no conjunto que isto era, e entrada repetida conta uma vez.
    """
    allowed: dict[PairKey, int] = {}
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        entry, _, justification = raw.partition("#")
        if not entry.strip():
            continue
        if not justification.strip():
            raise AllowlistError(f"{path}:{number}: falta a justificativa depois de `#`: {raw.strip()!r}")
        first, separator, second = entry.partition(PAIR_SEPARATOR)
        if not separator:
            raise AllowlistError(
                f"{path}:{number}: esperado "
                f"`caminho:funcao {PAIR_SEPARATOR} caminho:funcao  # justificativa`, veio {entry.strip()!r}"
            )
        allowed[pair_key(_side(first, path, number), _side(second, path, number))] = number
    return allowed


def units(root: Path, min_tokens: int) -> list[Unit]:
    found = []
    for path in sorted(root.rglob("*.py")):
        source = path.read_text(encoding="utf-8")
        lines = source.splitlines()
        for function in ast.walk(ast.parse(source)):
            if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            body = textwrap.dedent("\n".join(lines[function.lineno - 1 : function.end_lineno]))
            try:
                tokens = normalized_tokens(body)
            except (tokenize.TokenError, IndentationError):
                continue
            if len(tokens) >= min_tokens:
                found.append(Unit(path.as_posix(), function.lineno, function.name, tokens))
    return found


def similar_pairs(found: list[Unit], min_rank: float) -> list[Pair]:
    pairs = []
    for i, first in enumerate(found):
        for second in found[i + 1 :]:
            shorter, longer = sorted((len(first.tokens), len(second.tokens)))
            if shorter / longer < min_rank:
                continue
            matcher = SequenceMatcher(None, first.tokens, second.tokens, autojunk=False)
            if matcher.real_quick_ratio() < min_rank or matcher.quick_ratio() < min_rank:
                continue
            rank = matcher.ratio()
            if rank >= min_rank:
                pairs.append(Pair(rank, shorter, first, second))
    pairs.sort(key=lambda pair: (-pair.rank, -pair.size))
    return pairs


def main() -> int:
    parser = argparse.ArgumentParser(description="pares de funcoes duplicadas")
    parser.add_argument("root", type=Path)
    parser.add_argument("--min-rank", type=float, default=0.8)
    parser.add_argument("--min-tokens", type=int, default=40)
    parser.add_argument("--fail", action="store_true", help="codigo 1 se houver par fora da allowlist")
    parser.add_argument(
        "--allowlist",
        type=Path,
        help=f"arquivo com os pares que podem passar da nota (`caminho:funcao {PAIR_SEPARATOR} caminho:funcao"
        "  # justificativa`)",
    )
    args = parser.parse_args()

    try:
        allowed = read_allowlist(args.allowlist) if args.allowlist else {}
    except AllowlistError as error:
        print(error, file=sys.stderr)
        return 2

    found = units(args.root, args.min_tokens)
    pairs = similar_pairs(found, args.min_rank)
    violations = [pair for pair in pairs if pair.key not in allowed]
    # Entrada velha: nenhum par acima da nota corresponde a ela. Uma das duas funcoes
    # sumiu, foi renomeada, ou a uniao aconteceu e a semelhanca caiu -- e a excecao nao
    # expira sozinha, so este portao a tira.
    measured = {pair.key for pair in pairs}
    stale = sorted((number, key) for key, number in allowed.items() if key not in measured)
    print(
        f"{len(found)} funcoes, {len(pairs)} pares com nota >= {args.min_rank:g}, "
        f"{len(violations)} fora da allowlist, {len(stale)} velhas na allowlist"
    )
    for pair in pairs:
        excused = "  (allowlist)" if pair.key in allowed else ""
        print(
            f"{pair.rank:.2f} tok={pair.size:4d}  {pair.first.name} @ {pair.first.location}"
            f"  {PAIR_SEPARATOR}  {pair.second.name} @ {pair.second.location}{excused}"
        )
    for number, key in stale:
        entry = f" {PAIR_SEPARATOR} ".join(f"{module}:{function}" for module, function in key)
        print(
            f"{args.allowlist}:{number}: entrada velha -- nada medido acima de "
            f"{args.min_rank:g} corresponde a {entry}; tire a linha"
        )
    return 1 if args.fail and (violations or stale) else 0


if __name__ == "__main__":
    raise SystemExit(main())
