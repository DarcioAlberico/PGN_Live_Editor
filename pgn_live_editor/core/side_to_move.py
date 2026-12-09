"""Vocabulario de "quem joga": as frases de cada idioma e o formato de exercicio (R-506).

Duas partes do programa leem de quem e a vez no texto de um livro: a legenda do diagrama
(`chess_diagram_ocr/pdf_text`) e o exercicio do livro importado (`book_import`). Cada uma
tinha a sua lista, e a do OCR lia um `□` em qualquer legenda como "brancas jogam". So que
`□` e o sinal Informator de lance unico (`$7` em `nag_table`): `23...Rxe5□` nao diz de quem
e a vez, e `Black to move □` saia brancas (O-01 da docs/AUDITORIA_2026-11.md).

Precedencia, da fonte mais forte para a mais fraca (SPEC_V3 6.5):

    text     frase explicita: "Black to move", "Juegan negras", "pretas jogam"
    symbol   quadrado so no formato de exercicio ancorado: `□ 1.?`, `■ 1...?`
    question pergunta que nomeia quem joga: "How should White continue?"

O que vem depois precisa da posicao e mora em `chess_diagram_ocr/semantics`: o lance
numerado da legenda (`caption-move`, `64...Kd7?`), a legalidade e, por fim, o padrao
brancas (`default`), que sempre pede revisao.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

import chess

SideSource = Literal["text", "symbol", "question"]
"""De onde veio a declaracao. Os mesmos nomes que o servico grava em `side_to_move_source`."""

SOURCE_PRECEDENCE: tuple[SideSource, ...] = ("text", "symbol", "question")
"""A frase explicita vence o simbolo, e os dois vencem a pergunta.

`Black to move` ao lado de `□ 1.?` e pretas. E uma pergunta e a fonte mais fraca das tres
porque ela nao declara a vez, nomeia quem a pagina esta mandando jogar: onde uma frase ou um
formato de exercicio decidiu, a pergunta nao tem o que acrescentar.
"""


@dataclass(frozen=True)
class SideDeclaration:
    """Um lado a jogar lido no texto, com o trecho que decidiu e de que tipo ele era."""

    color: chess.Color
    evidence: str
    """O trecho que decidiu. Existe para o usuario poder discordar."""
    source: SideSource


# --------------------------------------------------------------------------------------
# Normalizacao
# --------------------------------------------------------------------------------------

_DASHES = "‐‑‒–—―−"

_APOSTROPHES = "’‘ʼ´"
"""Apostrofo tipografico. O NFKD nao o troca por `'`, e `What is White’s best move?` casa com
o padrao do possessivo so depois da troca.

Tres deles aparecem no lugar do apostrofo reto nos quatro livros da Fase 44: 746 vezes o `’`,
72 o `‘` e uma o `´`. O `ʼ` entra porque e o apostrofo de letra do Unicode, que o NFKD
tambem nao decompoe; o acento grave nao entra, porque em texto de livro ele nunca e apostrofo.
"""


def fold(text: str) -> str:
    """Minusculas, sem acento, espacos colapsados, travessao virando hifen, apostrofo reto.

    `ß` e tratado a parte porque o NFKD nao a decompoe: sem isso "Weiß am Zug" nao casa com
    padrao nenhum.
    """
    text = text.replace("ß", "ss")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    for dash in _DASHES:
        text = text.replace(dash, "-")
    for quote in _APOSTROPHES:
        text = text.replace(quote, "'")
    return re.sub(r"\s+", " ", text).strip().lower()


# --------------------------------------------------------------------------------------
# Frases por idioma
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Phrases:
    """As frases de um idioma, escritas uma vez para as duas cores.

    `{side}` em cada modelo e trocado pela palavra da cor. Antes eram duas listas paralelas,
    uma por cor, que precisavam andar juntas a mao.
    """

    white: str
    black: str
    templates: tuple[str, ...]

    questions: tuple[str, ...] = ()
    """Modelos que so valem dentro de uma pergunta. Ver `asked_side`."""


# O portugues do acervo nao segue uma forma so. Nas legendas do `400 Quebra-cabecas` (400
# exercicios) aparecem "brancas jogam" (117), "jogada das pretas" (52), "jogada de pretas"
# (27), "pretas jogam" (13), "jogar de pretas" (12) e "jogam as pretas" (1).
_PT_PLAY = r"jog(?:ada|ar|am|a)\s+(?:d(?:as|os|a|o|e)|as|os)\s+"

_EN_ASK = r"(?:can|cannot|can't|should|does|do)"
"""Verbo que, numa pergunta, poe o lado nomeado como quem vai jogar.

O verbo vem **antes** do lado nos modelos, e e essa inversao que faz a precisao: "should
White" e pergunta, "White should avoid 16.dxe5?" e prosa sobre uma variante que acaba em
sinal de lance ruim. Trocar a ordem transformaria metade do comentario de qualquer livro em
declaracao de vez.

A lista e curta de proposito. `could`, `would`, `will`, `may` e `might` perguntam sobre uma
variante imaginaria -- "Would Black be better after 12.Nd5?" fala de uma posicao que nao e a
do diagrama -- e nenhum deles aparece no acervo medido como enunciado de exercicio.
"""

_PT_ASK = r"(?:podem|devem|deveriam|conseguem)"
_ES_ASK = r"(?:pueden|deben|deberian)"

_PT_WH = r"(?:como|o que|que|qual|quais|quando|onde|quem)"
_ES_WH = r"(?:como|que|cual|cuales|cuando|donde|quien)"
"""Palavra interrogativa. Em ingles a pergunta se marca pela inversao (`should White`), e e a
inversao que o modelo exige; em portugues e espanhol a ordem e a mesma da afirmativa, e ai o
`?` nao basta como crivo -- em livro de xadrez `?` e sinal de lance ruim, e `as brancas podem
ganhar com 23.Rd8?` nao e pergunta nenhuma. Por isso nestes dois idiomas o modelo pede a
palavra interrogativa, ou a inversao (`podem as pretas`).
"""

VOCABULARY: dict[str, Phrases] = {
    "pt": Phrases(
        white="brancas",
        black="(?:pretas|negras)",
        templates=(
            r"(?:as\s+)?{side}\s+(?:jogam|jogar|comecam|iniciam)",
            _PT_PLAY + "{side}",
            r"(?:e\s+a\s+)?vez\s+d[ao]s\s+{side}",
            r"{side}\s+no\s+lance",
        ),
        questions=(
            _PT_WH + r"\s+(?:\w+\s+){0,3}(?:as\s+)?{side}\s+" + _PT_ASK,
            _PT_ASK + r"\s+(?:as\s+)?{side}",
            r"qual\s+(?:e\s+)?(?:o|a)\s+(?:melhor|unic[ao])\s+\w+\s+d[ao]s\s+{side}",
        ),
    ),
    "en": Phrases(
        white="white",
        black="black",
        templates=(r"{side}\s+to\s+(?:move|play)", r"{side}\s+(?:plays|moves|begins|starts)"),
        questions=(
            _EN_ASK + r"\s+{side}",
            r"(?:what|which)(?:\s+is|'s)\s+{side}'s\s+(?:best|strongest|only)",
            r"(?:what|which)(?:\s+is|'s)\s+the\s+(?:best|strongest|only)\s+\w+(?:\s+\w+)?\s+for\s+{side}",
        ),
    ),
    "de": Phrases(
        white="weiss?",
        black="schwarz",
        templates=(r"{side}\s+(?:am\s+zug|zieht|beginnt|spielt|setzt)", r"am\s+zug\s*:\s*{side}"),
    ),
    "es": Phrases(
        white="blancas",
        black="negras",
        templates=(r"juegan\s+(?:las\s+)?{side}", r"{side}\s+juegan", r"turno\s+de\s+las\s+{side}"),
        questions=(
            _ES_WH + r"\s+(?:\w+\s+){0,3}(?:las\s+)?{side}\s+" + _ES_ASK,
            _ES_ASK + r"\s+(?:las\s+)?{side}",
        ),
    ),
    "fr": Phrases(
        white="blancs",
        black="noirs",
        templates=(r"(?:les\s+)?{side}\s+jouent", r"trait\s+aux\s+{side}"),
    ),
}
"""As frases de "quem joga" por idioma, sobre texto ja passado por `fold`."""


def _compile(*, interrogative: bool) -> tuple[tuple[chess.Color, re.Pattern[str]], ...]:
    """Um padrao por (modelo, cor), com a palavra da cor no lugar de `{side}`."""
    return tuple(
        (color, re.compile(rf"\b{template.replace('{side}', word)}\b"))
        for phrases in VOCABULARY.values()
        for template in (phrases.questions if interrogative else phrases.templates)
        for color, word in ((chess.WHITE, phrases.white), (chess.BLACK, phrases.black))
    )


_PATTERNS = _compile(interrogative=False)
_QUESTION_PATTERNS = _compile(interrogative=True)

_SUBORDINATORS = frozenset(
    {
        "se",
        "if",
        "when",
        "wenn",
        "quando",
        "after",
        "depois",
        "apos",
        "because",
        "porque",
        "since",
        "although",
        "though",
        "embora",
        "caso",
        "que",
        "para",
        "wo",
        "als",
        "nachdem",
        "wie",
    }
)
"""Palavra logo antes da frase que transforma declaracao em hipotese.

"Se as brancas jogarem 32.f2xg2" fala de uma variante imaginaria, nao de quem esta na vez.
Foi um dos falsos positivos medidos, no `Melhores Finais de Capablanca`.
"""


def stated_side(text: str, *, opening_only: bool = False) -> SideDeclaration | None:
    """O lado a jogar que uma frase deste texto declara, ou `None`.

    `opening_only` exige que a frase abra o texto. E o crivo da prosa: os falsos positivos
    medidos sao todos oracionais ("it was possible for White to play 20.Nd3"), e os
    verdadeiros que moram em paragrafo abrem a linha ("White to play and win -- Do you...").

    Duas frases de cores opostas no mesmo texto nao tem resposta: e a pagina de solucoes
    que lista `11: Brancas jogam` e `12: Pretas jogam` juntas.
    """
    folded = fold(text)
    agreed = _one_color(_hits(_PATTERNS, folded))
    if agreed is None:
        return None

    start, color, evidence = agreed
    if opening_only and start != 0:
        return None
    return SideDeclaration(color=color, evidence=evidence, source="text")


def _preceded_by_subordinator(folded: str, start: int) -> bool:
    prefix_words = folded[:start].split()
    return bool(prefix_words) and prefix_words[-1] in _SUBORDINATORS


_Hit = tuple[int, chess.Color, str]
"""Onde o padrao casou, que cor ele diz e o trecho que decidiu."""


def _hits(patterns: tuple[tuple[chess.Color, re.Pattern[str]], ...], folded: str) -> list[_Hit]:
    """O que estes padroes acham no texto, sem o que vem depois de um subordinador."""
    found: list[_Hit] = []
    for color, pattern in patterns:
        match = pattern.search(folded)
        if match is None or _preceded_by_subordinator(folded, match.start()):
            continue
        found.append((match.start(), color, match.group(0)))
    return found


def _one_color(hits: list[_Hit]) -> _Hit | None:
    """O primeiro achado, se todos apontarem a mesma cor. `None` se nao houver ou discordarem."""
    if not hits or len({color for _start, color, _evidence in hits}) > 1:
        return None
    return min(hits)


# --------------------------------------------------------------------------------------
# A pergunta impressa ao lado do diagrama
# --------------------------------------------------------------------------------------

_CLAUSE_BREAK = re.compile(r"[.!?;:]\s")
"""Fim de oracao. Pontuacao **seguida de espaco**, que e o que separa `mate. What did...` de
`14...Bxb5` -- num lance os pontos nao tem espaco depois, e cortar neles partiria a pergunta
`How should Black continue, 14...Bxb5 or 14...Rfe8?` fora do lugar.
"""


def _questions(folded: str) -> list[tuple[int, str]]:
    """As oracoes interrogativas deste texto, cada uma com o deslocamento onde ela comeca."""
    found: list[tuple[int, str]] = []
    start = 0
    for break_ in _CLAUSE_BREAK.finditer(folded):
        clause = folded[start : break_.start() + 1]
        if "?" in clause:
            found.append((start, clause))
        start = break_.end()
    if "?" in folded[start:]:
        found.append((start, folded[start:]))
    return found


def asked_side(text: str) -> SideDeclaration | None:
    """O lado que uma **pergunta** deste texto nomeia como quem joga, ou `None`.

    Existe porque o enunciado impresso ao lado do diagrama e, nos livros de exercicio
    medidos, a unica coisa na pagina que diz de quem e a vez -- e ele nunca esta na forma
    declarativa que `stated_side` conhece: "How should Black best continue?", "What is
    White's best move?", "Can Black get away with 9...Nxe5?".

    Dois crivos, e os dois foram impostos pela medicao (Hansen, 126 diagramas):

    1. **So dentro da pergunta.** O lado tem de ser nomeado numa oracao que termina em `?`.
       Sem isso, `16.Nd5 is White's best move.` -- prosa sobre uma variante -- decidiria a vez
       do diagrama. E o que separa as duas nao e o padrao, e a pontuacao.
    2. **So como sujeito de quem vai jogar.** `What did Black miss?` nomeia as pretas, e quem
       joga ali e as brancas: a pergunta e sobre o lance que as pretas **ja** fizeram. Por
       isso o vocabulario pede o verbo (`_EN_ASK`) ou o possessivo (`White's best move`), e
       nao a mera presenca da palavra.

    `None` quando a pergunta nao nomeia lado nenhum (`can you find the refutation?`, `Why is
    this move a mistake?`) e quando ela nomeia os dois como quem joga (`Does Black have
    anything better, and how should White answer?`): nos dois casos escolher seria inventar.
    """
    folded = fold(text)
    agreed = _one_color(
        [
            # A evidencia e a oracao inteira, e nao o trecho: e ela que o usuario le para
            # discordar, e `should black` sozinho nao diz nada a ninguem.
            (offset + start, color, clause.strip())
            for offset, clause in _questions(folded)
            for start, color, _evidence in _hits(_QUESTION_PATTERNS, clause)
        ]
    )
    if agreed is None:
        return None

    _start, color, evidence = agreed
    return SideDeclaration(color=color, evidence=evidence, source="question")


# --------------------------------------------------------------------------------------
# Simbolos e o formato de exercicio
# --------------------------------------------------------------------------------------

WHITE_SYMBOLS = "◻□▫⬜◽⚪"
"""Quadrado (ou circulo) vazado: brancas jogam -- **so** no formato de exercicio."""

BLACK_SYMBOLS = "◼■▪⬛◾⚫"
"""Quadrado (ou circulo) cheio: pretas jogam -- **so** no formato de exercicio."""

EXERCISE_PROMPT = re.compile(rf"^([{WHITE_SYMBOLS}{BLACK_SYMBOLS}])\s*1\s*\.{{1,3}}\s*\?$")
"""`□ 1.?` / `■ 1...?`: a pergunta de um exercicio, a linha inteira e nada mais.

E o unico lugar em que um simbolo decide o lado. Fora dele `□` e lance unico (`$7`), e
nenhum glifo de `nag_table` vale como declaracao.
"""


def exercise_prompt(line: str) -> SideDeclaration | None:
    """O lado a jogar da pergunta de exercicio que ocupa a linha inteira, ou `None`."""
    match = EXERCISE_PROMPT.match(line.strip())
    if match is None:
        return None
    color = chess.WHITE if match.group(1) in WHITE_SYMBOLS else chess.BLACK
    return SideDeclaration(color=color, evidence=match.group(0), source="symbol")


# --------------------------------------------------------------------------------------
# Decisao
# --------------------------------------------------------------------------------------


def decide(declarations: Iterable[SideDeclaration]) -> SideDeclaration | None:
    """A declaracao que vale entre varias, ou `None` se a fonte mais forte se contradiz.

    A fonte mais forte presente decide sozinha: `Black to move` e `□ 1.?` na mesma legenda
    sao pretas. Se ela diz as duas coisas, a mais fraca nao desempata -- a pagina esta
    dizendo as duas coisas, e escolher uma seria inventar.
    """
    found = list(declarations)
    for source in SOURCE_PRECEDENCE:
        strongest = [item for item in found if item.source == source]
        if strongest:
            return strongest[0] if len({item.color for item in strongest}) == 1 else None
    return None
