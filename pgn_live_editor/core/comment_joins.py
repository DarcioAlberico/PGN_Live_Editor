"""A frase que a coluna estreita partiu em varios comentarios volta a ser um comentario so.

No *Meu Sistema* a coluna tem uns 45 caracteres, e a pagina da frente do livro chega a 114.
`join_wrapped_lines` mede a margem pela linha mais larga do texto, e nenhuma linha da coluna
chega perto dela: cada linha vira paragrafo, cada paragrafo de prosa vira `{...}`, e a frase
sai em pedacos (`{nao havendo portanto} {motivo para pressa.}`). Medido nos quatro livros de
teste, 10 164 comentarios do *Meu Sistema* eram o meio de uma frase.

Juntar as linhas antes da conversao nao serve: e o paragrafo que decide onde abre a variante,
e o prototipo que juntou a prosa da coluna estreita perdeu 173 lances em 17 partidas. Aqui,
depois da conversao, so se juntam comentarios **colados**, sem nada entre eles alem de espaco:
os dois ja sao do mesmo lance, e nenhum lance muda de lugar.

O segundo comentario continua o primeiro quando o primeiro nao fecha a frase e o segundo comeca
com palavra minuscula que nao e lance de peao (`{35. Kg1} {g6}` fica como esta). Indice
(`{Lamprecht 188} {Landenbergue 240}`) e titulo comecam com maiuscula e ficam separados; a marca
de pagina e o comentario do diagrama, que acabam em `página N` sem ponto, tambem.
"""

from __future__ import annotations

import re
from collections import Counter

_COMMENT_RE = re.compile(r"\{([^{}]*)\}")
#: So espaco: quebra de linha entre os dois e outro paragrafo do texto convertido.
_SAME_NODE_GAP_RE = re.compile(r"[ \t]+")
_CLOSED_SENTENCE_RE = re.compile(r"[.!?:;][\"'”’)\]]*$")
#: Minuscula latina. O `ƒ` da fonte de figuras tambem e minuscula para o Python, e nao e prosa.
_LOWERCASE_START_RE = re.compile(r"[a-zß-öø-ÿ]")
_PAWN_MOVE_RE = re.compile(r"[a-h](?:x[a-h])?[1-8]")
#: O fim da marca de pagina (`PDF página 46`) e do comentario do diagrama (`| origem: ... página 240`),
#: que `diagram_text` reconhece por ele.
_PAGE_END_RE = re.compile(r"página \d+$")
_WORD_RE = re.compile(r"[^\W\d_]+")
_BROKEN_WORD_RE = re.compile(r"([^\W\d_]+)-$")

#: O pronome que o portugues liga ao verbo por hifen: `chegou-|se` e `chegou-se`, nao `chegouse`.
CLITICS = frozenset(
    {"me", "te", "se", "lhe", "lhes", "nos", "vos", "o", "a", "os", "as", "lo", "la", "los", "las", "no", "na", "nas"}
)


def join_split_comments(text: str) -> tuple[str, int]:
    """O texto com cada frase partida em comentarios colados num comentario so, e quantas juntas."""
    vocabulary = Counter(word.lower() for word in _WORD_RE.findall(text))
    pieces: list[str] = []
    copied = joins = 0
    open_start = open_end = -1
    body = ""
    for match in _COMMENT_RE.finditer(text):
        if open_start >= 0 and _SAME_NODE_GAP_RE.fullmatch(text[open_end : match.start()]):
            if continues_sentence(body, match.group(1)):
                body = join_bodies(body, match.group(1), vocabulary)
                open_end = match.end()
                joins += 1
                continue
        if open_start >= 0:
            pieces += [text[copied:open_start], f"{{{body}}}"]
            copied = open_end
        open_start, open_end, body = match.start(), match.end(), match.group(1)
    if open_start >= 0:
        pieces += [text[copied:open_start], f"{{{body}}}"]
        copied = open_end
    pieces.append(text[copied:])
    return "".join(pieces), joins


def continues_sentence(first: str, second: str) -> bool:
    """O comentario `second`, colado em `first`, e o resto da frase dele?"""
    first, second = first.strip(), second.strip()
    if not first or first.startswith("[") or _CLOSED_SENTENCE_RE.search(first) or _PAGE_END_RE.search(first):
        return False
    # O segundo nao precisa da mesma guarda: marca de pagina e comentario de diagrama comecam
    # com maiuscula, e a prosa que termina em `veja a página 12` continua a de cima.
    return _LOWERCASE_START_RE.match(second) is not None and _PAWN_MOVE_RE.match(second) is None


def join_bodies(first: str, second: str, vocabulary: Counter[str]) -> str:
    """As duas metades da frase numa so, com a palavra partida no fim da linha remontada.

    O livro sabe as palavras dele: `pos-|sibilidades` perde o hifen porque `possibilidades`
    aparece no texto; `constituindo-|se` o guarda porque `se` e pronome; `casa-|chave` tambem,
    porque `casa` e palavra que o livro usa sozinha. O resto (`criti-|camos`) perde o hifen.
    """
    head, tail = first.rstrip(), second.lstrip()
    broken = _BROKEN_WORD_RE.search(head)
    right = _WORD_RE.match(tail)
    if broken is None or right is None:
        return f"{head} {tail}"
    left = broken.group(1)
    if vocabulary[(left + right.group(0)).lower()] == 0 and _keeps_hyphen(left, right.group(0), vocabulary):
        return head + tail
    return head[:-1] + tail


def _keeps_hyphen(left: str, right: str, vocabulary: Counter[str]) -> bool:
    # A metade da esquerda conta uma vez por estar aqui mesmo, partida; palavra do livro e
    # a que aparece de novo.
    return right.lower() in CLITICS or vocabulary[left.lower()] >= 2
