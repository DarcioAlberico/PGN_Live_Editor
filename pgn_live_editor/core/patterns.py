"""Padroes de `re` montados a partir de literais -- a ordem decidida num lugar so.

Uma alternancia do `re` para no primeiro ramo que casa. Montada na ordem em que os
literais aparecem, ela erra sempre do mesmo jeito: `T` casa antes de `TD` e sobra o
`D` (coluna da torre da dama lida como torre), `+` casa antes de `+-` e sobra o `-`
(vantagem lida como "melhor"). O ramo mais longo vem primeiro, e isso nao e escolha
de quem chama -- era a mesma regra escrita duas vezes, em `descriptive` e em
`nag_table`, cada uma com o seu comentario.

A ordem e pelo tamanho do literal **antes** de escapar: `+/=` tem tres caracteres e
vem antes de `+=`, embora `\\+/=` escapado seja mais longo que `\\+=`. Escapar primeiro
trocaria a ordem de pares assim.
"""

from __future__ import annotations

import re
from collections.abc import Iterable


def alternation(names: Iterable[str]) -> str:
    """Alternancia de `re` com os literais de `names`, do mais longo ao mais curto."""
    return "|".join(re.escape(name) for name in sorted(names, key=len, reverse=True))
