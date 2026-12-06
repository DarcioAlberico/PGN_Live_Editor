"""A casca comum das allowlists dos portoes de `tools/quality/`.

Os tres portoes guardam suas excecoes em arquivos de formatos diferentes --
`caminho:funcao` no crapper, `caminho:funcao <-> caminho:funcao` no dryer,
`N-03 -> arquivo.py::teste` no conf_tests --, mas a casca de todos e a mesma:
uma entrada por linha, `#` abre a justificativa obrigatoria, linha em branco e
cabecalho passam batidos, e o numero da linha fica guardado para o portao poder
dizer qual linha tirar quando a entrada envelhece. A casca mora aqui, uma vez; o
que muda de portao a portao -- a chave e o valor de cada entrada -- fica em cada
um, na funcao que ele passa para `collect`.

Chave repetida e erro de leitura (codigo 2), nao entrada que conta uma vez: duas
linhas com a mesma chave desculpam a mesma coisa, e quando a divida e paga o
portao de entrada velha aponta so uma delas -- a outra fica no arquivo para
sempre, sem nada que a reprove. No conf_tests era pior: a segunda linha apagava
a primeira, e de duas justificativas diferentes so uma valia, calada.

A allowlist nao acaba na leitura do arquivo, e o resto dela tambem se repetia:
abrir o arquivo e sair com 2 quando ele nao abre (`read_or_complain`) e o codigo
de saida (`verdict`) sao iguais nos tres; as duas opcoes de linha de comando
(`add_gate_arguments`), a entrada que nada medido corresponde (`stale_entries`),
a linha que a reprova (`stale_line`, `report_stale`) e o resumo (`summary`) sao
iguais no crapper e no dryer, e o conf_tests pega so o que serve ao formato dele.
Tudo isso mora aqui pelo mesmo motivo da casca de leitura: duas copias de uma
regra sao duas chances de uma divergir calada.

O que **nao** mora aqui e a sequencia do `main` de cada portao -- monta o parser,
le a allowlist, mede, resume, lista, fecha. Ela e parecida nos tres porque e a
sequencia de qualquer CLI com allowlist, e um runner com callbacks para medir e
para escrever cada linha custaria ao leitor mais do que as tres copias custam.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Container, Iterable, Mapping, Sequence
from pathlib import Path, PureWindowsPath
from typing import NamedTuple


class AllowlistError(ValueError):
    """Allowlist que o portao nao consegue ler."""


class Line(NamedTuple):
    """Uma linha de entrada, com a justificativa ja separada do resto."""

    path: Path
    number: int
    #: A entrada sem a justificativa, como esta no arquivo (sem `strip`).
    entry: str
    #: O texto depois do `#`, sem espacos nas pontas. Nunca vazio.
    justification: str
    #: A linha toda, sem espacos nas pontas. E o que as mensagens de erro citam.
    text: str

    def error(self, message: str) -> AllowlistError:
        """O erro que aponta esta linha. Quem le a mensagem sabe o que editar."""
        return AllowlistError(f"{self.path}:{self.number}: {message}")


def function_key(text: str, line: Line) -> tuple[str, str]:
    """`caminho:funcao` -> a chave `(caminho, funcao)`. O crapper e o dryer a usam.

    E a entrada toda no crapper e um lado do par no dryer. O numero de linha nunca
    entra na chave: ele muda a cada edicao do modulo, e uma excecao nao expira por
    isso. `PureWindowsPath`: a barra invertida de quem copia a linha do relatorio no
    Windows vira `/` em qualquer sistema; `Path` no Linux a deixaria como parte do
    nome, e a entrada nunca casaria.
    """
    module, separator, function = text.strip().rpartition(":")
    if not separator or not module or not function:
        raise line.error(f"esperado `caminho:funcao`, veio {text.strip()!r}")
    return PureWindowsPath(module).as_posix(), function


def collect[Key, Value](path: Path, parse: Callable[[Line], tuple[Key, Value]]) -> dict[Key, Value]:
    """Le `path` linha a linha e monta a allowlist, com `parse` lendo cada entrada.

    `parse` recebe a `Line` e devolve a chave e o valor daquela entrada; para o que
    nao casa com o formato do portao, ele levanta `line.error(...)`.
    """
    allowed: dict[Key, Value] = {}
    # Em que linha cada chave apareceu primeiro, para a mensagem de repetida.
    first: dict[Key, int] = {}
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        entry, _, justification = raw.partition("#")
        if not entry.strip():
            continue
        line = Line(path, number, entry, justification.strip(), raw.strip())
        if not line.justification:
            raise line.error(f"falta a justificativa depois de `#`: {line.text!r}")
        key, value = parse(line)
        if key in first:
            raise line.error(
                f"entrada repetida -- esta linha desculpa o mesmo que a linha {first[key]}; "
                f"tire uma das duas: {line.text!r}"
            )
        first[key] = number
        allowed[key] = value
    return allowed


def add_gate_arguments(parser: argparse.ArgumentParser, *, fail: str, allowlist: str) -> None:
    """`--fail` e `--allowlist`, as duas opcoes que fazem de um medidor um portao.

    So a ajuda muda de portao a portao -- cada um diz o que mede e em que formato
    guarda as excecoes --, e por isso ela vem como argumento. O resto e igual: sem
    `--fail` o medidor e relatorio, e sem `--allowlist` ele mede sem excecao
    nenhuma.

    O conf_tests nao chama isto: ele declara `--allowlist` antes de `--fail`, e o
    `--help` dele sai nessa ordem. Trocar a ordem para usar esta funcao mudaria o
    texto que ele imprime, e nenhum portao muda de saida para ficar mais curto.
    """
    parser.add_argument("--fail", action="store_true", help=fail)
    parser.add_argument("--allowlist", type=Path, help=allowlist)


def read_or_complain[Key, Value](
    path: Path | None, read: Callable[[Path], dict[Key, Value]]
) -> dict[Key, Value] | None:
    """A allowlist de `--allowlist`, ou `None` quando o portao nao consegue le-la.

    Sem `--allowlist` o portao mede sem excecao nenhuma, e a allowlist vazia e isso.
    `None` quer dizer uma coisa so: o arquivo esta la e esta torto, e o motivo ja
    saiu no stderr apontando a linha. Quem chama devolve 2 -- um portao que nao sabe
    ler suas excecoes nao e um portao verde --, e o codigo fica visivel no `main`,
    nao escondido aqui.
    """
    try:
        return read(path) if path else {}
    except AllowlistError as error:
        print(error, file=sys.stderr)
        return None


def stale_entries[Key](allowed: Mapping[Key, int], measured: Container[Key]) -> list[tuple[int, Key]]:
    """As entradas da allowlist que nada medido corresponde, na ordem das linhas.

    Entrada velha e a excecao que sobreviveu ao que a justificava: a funcao sumiu,
    foi renomeada, ganhou teste, ou a uniao aconteceu e a semelhanca caiu. Nenhuma
    expira sozinha -- so o portao as tira --, e `measured` traz so o que ficou
    acima da medida, entao uma entrada para o que o portao nunca mede tambem cai
    aqui. A linha vem primeiro na tupla porque e por ela que o relatorio ordena:
    quem le tira as linhas de baixo para cima.
    """
    return sorted((number, key) for key, number in allowed.items() if key not in measured)


def summary(measured: str, violations: Sequence[object], stale: Sequence[object]) -> str:
    """A linha de resumo: o que o portao mediu, e as duas coisas que o reprovam.

    So `measured` muda de portao a portao -- quantas funcoes, quantos pares --, e o
    resto e igual porque e a mesma frase: fora da allowlist e velhas nela sao
    exatamente o que `verdict` reprova, e e por esses dois numeros que se le o
    resumo antes de abrir a lista.
    """
    return f"{measured}, {len(violations)} fora da allowlist, {len(stale)} velhas na allowlist"


def stale_line(allowlist: Path, number: int, reason: str) -> str:
    """A linha de relatorio que reprova uma entrada velha, dizendo qual tirar.

    O prefixo `arquivo:linha:` e o formato que editor e terminal sabem abrir. O
    motivo muda: no crapper e no dryer e sempre o mesmo (veja `report_stale`), no
    conf_tests sao tres, um por jeito de a excecao deixar de valer.
    """
    return f"{allowlist}:{number}: entrada velha -- {reason}"


def report_stale[Key](
    allowlist: Path, floor: float, stale: Iterable[tuple[int, Key]], describe: Callable[[Key], str]
) -> None:
    """As linhas de entrada velha do portao que compara a medicao com um piso.

    O crapper e o dryer so diferem no piso (`--threshold`, `--min-rank`) e em como
    se escreve a chave: uma funcao num, um par no outro. O `:g` fica aqui para que
    `10.0` saia `10` nos dois.
    """
    for number, key in stale:
        reason = f"nada medido acima de {floor:g} corresponde a {describe(key)}; tire a linha"
        print(stale_line(allowlist, number, reason))


def verdict(fail: bool, violations: Sequence[object], stale: Sequence[object]) -> int:
    """O codigo de saida do portao: 0 passou, 1 reprovou.

    A entrada velha reprova junto com a violacao -- allowlist que so cresce nao e
    portao --, e as duas so reprovam com `--fail`: sem ele os tres medidores sao
    relatorio, e quem roda a mao quer ver a lista, nao um codigo.
    """
    return 1 if fail and (violations or stale) else 0
