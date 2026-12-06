"""O intervalo de linhas de uma funcao, sem o que esta definido dentro dela.

Dois portoes medem funcao por intervalo de linhas e precisam da mesma regra. O
crapper (R-908) tira as linhas das funcoes aninhadas antes de cruzar o intervalo
com a cobertura; o dryer (R-909) tira as mesmas linhas antes de tokenizar. A regra
mora aqui uma vez porque duas copias dela sao duas chances de uma divergir calada
-- e uma delas nem existia: o dryer media a funcao aninhada duas vezes, como
unidade propria e outra vez dentro da mae, entao toda mae feita quase so do seu
ajudante casava com o ajudante (`definitions <-> visit` de `conf_tests.py`, 0,90).

A regra e uma: **cada linha do modulo conta em uma unidade so**. O que sai do
intervalo da mae e o `def` de dentro, da sua linha ate o fim, em qualquer
profundidade. O que **fica** na mae, e por que:

- `lambda`. Ela nao e unidade propria em nenhum dos dois medidores, entao tira-la
  da mae a tiraria da medicao inteira. E ela e expressao dentro de uma instrucao
  da mae, nao uma definicao a parte: o que ela diz sobre a forma da mae e da mae.
- A linha do `class` aninhado, o docstring e os atributos de corpo dele. Classe
  tambem nao e unidade de nenhum dos dois. Os **metodos** dela saem, pela regra
  acima: `ast.walk` alcanca qualquer `def` descendente, e os dois medidores ja o
  medem sozinho.
- O decorador da aninhada. `node.lineno` e a linha do `def`, e a unidade da
  aninhada tambem comeca ali: deixar o `@...` na mae o conta uma vez, tira-lo o
  contaria zero.
"""

from __future__ import annotations

import ast

FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


def nested_lines(function: ast.AST) -> set[int]:
    lines: set[int] = set()
    for node in ast.walk(function):
        if node is not function and isinstance(node, FUNCTIONS):
            lines.update(range(node.lineno, (node.end_lineno or node.lineno) + 1))
    return lines
