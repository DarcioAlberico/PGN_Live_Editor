"""dryer: funcoes duplicadas, por semelhanca de tokens normalizados.

Uso:
    uv run python tools/quality/dryer.py pgn_live_editor --min-rank 0.8

Nomes viram `N` e literais viram `L` (palavras-chave ficam), entao uma copia
renomeada ainda casa. A nota e o `ratio()` do difflib sobre as duas sequencias.
Funcoes com menos de `--min-tokens` tokens ficam de fora (getters e afins).
Funcao aninhada e medida uma vez, na unidade dela: as linhas dela saem da unidade
da mae, como no crapper (veja `spans.py`).

Com `--fail`, sai com codigo 1 se algum par passar da nota e nao estiver na
allowlist de `--allowlist` (portao de CI, R-909), e tambem se a allowlist tiver
entrada velha: linha que nao corresponde a nenhum par medido acima da nota,
porque uma das funcoes sumiu, foi renomeada ou a uniao aconteceu. Sem isso a
allowlist so cresce, e uma divida ja paga fica listada para sempre. Allowlist
malformada sai com 2 -- linha sem justificativa, linha torta e linha repetida
(veja `allowlists.py`): um portao que nao sabe ler suas excecoes nao e um portao
verde.
"""

from __future__ import annotations

import argparse
import ast
import io
import textwrap
import tokenize
from difflib import SequenceMatcher
from pathlib import Path
from typing import NamedTuple

from allowlists import (
    AllowlistError,  # noqa: F401 - re-export: `read_allowlist` a levanta, e o teste do portao a pega por aqui
    Line,
    add_gate_arguments,
    collect,
    function_key,
    read_or_complain,
    report_stale,
    stale_entries,
    summary,
    verdict,
)
from spans import FUNCTIONS, nested_lines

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


def read_allowlist(path: Path) -> dict[PairKey, int]:
    """Le `caminho:funcao <-> caminho:funcao  # justificativa`, com a linha de cada par.

    A chave e o `PairKey`, entao `in` vale como valia no conjunto que isto era; o
    valor e o numero da linha, para o portao poder dizer qual linha tirar quando a
    entrada fica velha. A justificativa obrigatoria, o cabecalho ignorado e a chave
    repetida -- o mesmo par nas duas ordens, inclusive -- sao a casca comum dos tres
    portoes, em `allowlists.py`.
    """
    return collect(path, _entry)


def _entry(line: Line) -> tuple[PairKey, int]:
    first, separator, second = line.entry.partition(PAIR_SEPARATOR)
    if not separator:
        raise line.error(
            f"esperado `caminho:funcao {PAIR_SEPARATOR} caminho:funcao  # justificativa`, veio {line.entry.strip()!r}"
        )
    return pair_key(function_key(first, line), function_key(second, line)), line.number


def _describe(key: PairKey) -> str:
    """A chave de volta na forma da allowlist, para o relatorio de entrada velha."""
    return f" {PAIR_SEPARATOR} ".join(f"{module}:{function}" for module, function in key)


def units(root: Path, min_tokens: int) -> list[Unit]:
    found = []
    for path in sorted(root.rglob("*.py")):
        source = path.read_text(encoding="utf-8")
        lines = source.splitlines()
        for function in ast.walk(ast.parse(source)):
            if not isinstance(function, FUNCTIONS):
                continue
            # Cada linha do modulo entra em uma unidade so: as das funcoes
            # aninhadas saem daqui e contam na unidade de cada uma (`spans.py` diz
            # por que a `lambda` e o `class` aninhado ficam). Medir a aninhada
            # tambem dentro da mae fazia toda mae feita quase so do seu ajudante
            # casar com ele -- `definitions <-> visit` de `conf_tests.py` em 0,90.
            nested = nested_lines(function)
            numbered = enumerate(lines[function.lineno - 1 : function.end_lineno], start=function.lineno)
            body = textwrap.dedent("\n".join(line for number, line in numbered if number not in nested))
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
    add_gate_arguments(
        parser,
        fail="codigo 1 se houver par fora da allowlist",
        allowlist=f"arquivo com os pares que podem passar da nota (`caminho:funcao {PAIR_SEPARATOR} caminho:funcao"
        "  # justificativa`)",
    )
    args = parser.parse_args()

    allowed = read_or_complain(args.allowlist, read_allowlist)
    if allowed is None:
        return 2

    found = units(args.root, args.min_tokens)
    pairs = similar_pairs(found, args.min_rank)
    violations = [pair for pair in pairs if pair.key not in allowed]
    # Entrada velha: nenhum par acima da nota corresponde a ela. Uma das duas funcoes
    # sumiu, foi renomeada, ou a uniao aconteceu e a semelhanca caiu -- e a excecao nao
    # expira sozinha, so este portao a tira.
    stale = stale_entries(allowed, {pair.key for pair in pairs})
    print(summary(f"{len(found)} funcoes, {len(pairs)} pares com nota >= {args.min_rank:g}", violations, stale))
    for pair in pairs:
        excused = "  (allowlist)" if pair.key in allowed else ""
        print(
            f"{pair.rank:.2f} tok={pair.size:4d}  {pair.first.name} @ {pair.first.location}"
            f"  {PAIR_SEPARATOR}  {pair.second.name} @ {pair.second.location}{excused}"
        )
    report_stale(args.allowlist, args.min_rank, stale, _describe)
    return verdict(args.fail, violations, stale)


if __name__ == "__main__":
    raise SystemExit(main())
