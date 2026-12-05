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
"""

from __future__ import annotations

from collections.abc import Callable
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
