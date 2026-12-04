"""Como se le um campo do registro de diagrama, num lugar so (R-903).

O registro e um dicionario plano que viaja em JSON: o subprocesso do OCR o
escreve, o editor o le, o `.plez` o grava e devolve. Nada no caminho garante o
tipo de um campo -- processo de outra versao, arquivo editado a mao, linha
cortada no JSONL que o `collect_pages` entrega pela metade de proposito.

A regra e uma: **um campo que nao da para converter vale o mesmo que um campo
ausente**, o padrao daquele campo, e nenhuma leitura levanta por causa do
conteudo. E a mesma promessa que `services/schemas.py` faz para o resto do
`.plez`; aqui ela vale para um dicionario plano, e nao para um dataclass com
tipos declarados, por isso o leitor e campo a campo.

Antes cada leitor tinha a sua resposta para o mesmo campo torto, e tres delas
eram levantar: a identidade de um registro (`record_key`) derrubava a fila de
revisao inteira por causa de um registro, e um numero de pagina fora de forma
derrubava a entrega de um PDF depois de ate uma hora de OCR.

Sem numpy nem torch, e sem importar nada do programa: e o modulo mais fundo
desta familia, e o editor o usa sem o extra do OCR instalado.
"""

from __future__ import annotations

import math


def as_optional_float(value: object) -> float | None:
    """O numero gravado, ou `None` quando o campo esta ausente ou fora de forma.

    Numero escrito como texto conta (`"0.5"` vale 0,5): e assim que ele chega de um
    arquivo editado a mao, e recusa-lo apagava a margem de orientacao em silencio.

    `nan` e `inf` nao contam. Um JSON padrao nem os representa, e levar um deles
    adiante cala as comparacoes que decidem a revisao -- todo `<` com `nan` e falso,
    entao um `nan` gravado na margem fazia a regra de orientacao parar de valer para
    aquele diagrama, sem erro e sem aviso.
    """
    try:
        # Tentar converter e a propria pergunta: o que nao converte cai no `except`.
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def as_float(value: object, default: float = 0.0) -> float:
    """O numero gravado, ou `default` quando nao ha numero para ler."""
    number = as_optional_float(value)
    return default if number is None else number


def as_optional_int(value: object) -> int | None:
    """O inteiro gravado, ou `None` quando o campo esta ausente ou fora de forma.

    Separado de `as_optional_float` de proposito: `"3.5"` nao e um inteiro, e
    arredonda-lo escondia que o campo veio errado. Fracao de verdade (`3.9`) continua
    truncando, como `int()` sempre fez aqui.
    """
    try:
        # Como em `as_optional_float`: converter e a pergunta, o `except` e a resposta.
        return int(value)  # type: ignore[call-overload]
    except (TypeError, ValueError, OverflowError):
        return None


def as_int(value: object, default: int = 0) -> int:
    """O inteiro gravado, ou `default` quando nao ha inteiro para ler."""
    number = as_optional_int(value)
    return default if number is None else number


def as_sequence(value: object) -> list[object]:
    """Os itens de uma lista gravada; qualquer outra coisa e lista nenhuma.

    Texto fica de fora de proposito: `"e1"` iteraria em tres letras e viraria tres
    casas reparadas.
    """
    return list(value) if isinstance(value, list | tuple) else []


def as_bbox(value: object) -> tuple[float, float, float, float] | None:
    """O retangulo gravado, ou `None`: so e retangulo com quatro lados, e os quatro numeros.

    E por ele que o duplo clique no PDF acha o diagrama sob o ponto. Sem os quatro
    nao ha onde clicar, e a pagina abre sem o diagrama em vez de levantar no clique.
    """
    sides = as_sequence(value)
    if len(sides) != 4:
        return None
    x0, y0, x1, y1 = (as_optional_float(side) for side in sides)
    if x0 is None or y0 is None or x1 is None or y1 is None:
        return None
    return (x0, y0, x1, y1)
