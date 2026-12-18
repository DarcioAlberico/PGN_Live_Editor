"""A IA propoe a leitura de um lance recusado; o python-chess e a reanalise decidem (Fase 80).

Medicao que deu o desenho: nos quatro livros de teste, 99% dos lances recusados estao
**bem escritos** e so nao sao legais ali; o erro de leitura costuma estar antes (um lance
lido errado, um duplicado). Por isso a IA nao recebe o lance sozinho: recebe o trecho da
linha em volta da primeira recusa de cada cadeia, com a posicao antes dele, e devolve o
trecho reescrito.

O que ela devolve so vira **proposta** se passar por duas regras, as duas do dono:

- **parece erro de OCR**: muda um lance so, em ate duas letras, ou apaga um lance que
  aparece de novo no trecho. Trocar varios lances, inventar lance ou mexer na prosa e
  recusado: no prototipo, 5 das 8 correcoes que deixavam a linha legal eram desse tipo;
- **a linha fica legal**: reanalisada a partida, nao sobra erro do inicio do trecho ao
  fim da linha dele, e a partida tem menos erros que antes. Um erro a menos nao basta --
  trocar o lance recusado por qualquer lance legal ja tira um. Pelo mesmo motivo a recusa
  precisa de `MIN_CONFIRMING` lances depois dela na linha: numa variante de um lance so,
  qualquer lance legal "conserta" a linha, e no prototipo foi o que a IA fez.

Nada aqui grava o texto: a proposta e mostrada, e aplicar e pedido a parte.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

import Levenshtein

from ..core.issues import UNRECOGNIZED_MOVE
from .ai_providers import AiError, Provider, extract_json

if TYPE_CHECKING:
    from ..core.parser import MoveNode
    from .parse_worker import SegmentAnalysis

#: Lances da linha antes e depois da recusa que vao no trecho.
WINDOW_PLIES = 3
#: Quantas letras um lance pode mudar e ainda ser erro de leitura.
MAX_LETTERS = 2
#: Lances depois da recusa, na mesma linha, que precisam ficar legais para a correcao valer.
MIN_CONFIRMING = 2

SYSTEM = (
    "Você corrige trechos de livros de xadrez lidos por OCR, em notação algébrica inglesa (SAN). "
    "Responda só com JSON, sem texto em volta."
)

#: Comentario inteiro, numero de lance (`12.`, `12...`) ou o resto ate o espaco.
_TOKEN = re.compile(r"\{[^}]*\}|\d+\.+|[^\s{]+")
_NUMBER = re.compile(r"\d+\.+")


@dataclass(frozen=True)
class RepairSite:
    """A primeira recusa de uma cadeia e o trecho da linha em volta dela, em offsets absolutos."""

    game: int
    token: str
    issue_start: int
    fen: str
    window_start: int
    window_end: int
    #: Fim do ultimo lance da linha da recusa: ate aqui a correcao precisa deixar tudo legal.
    line_end: int
    segment_start: int
    segment_end: int
    #: Quantos lances a linha tem depois da recusa: o que confirma a correcao.
    confirming: int = 0

    @property
    def confirmable(self) -> bool:
        return self.confirming >= MIN_CONFIRMING

    def window(self, text: str) -> str:
        return text[self.window_start : self.window_end]


@dataclass(frozen=True)
class Proposal:
    site: RepairSite
    original: str
    replacement: str
    #: O que mudou, em palavras: "Ng6 -> Ng5" ou "apagado o e5 repetido".
    change: str
    errors_before: int
    errors_after: int


@dataclass(frozen=True)
class Rejection:
    site: RepairSite
    reason: str
    replacement: str = ""


def _lines(moves: Sequence[MoveNode]) -> Iterator[Sequence[MoveNode]]:
    yield moves
    for move in moves:
        for variation in move.variations:
            yield from _lines(variation)


def repair_sites(analyses: Iterable[SegmentAnalysis]) -> list[RepairSite]:
    """A primeira recusa de cada cadeia (`UNRECOGNIZED_MOVE` fora de cascata), uma vez cada."""
    sites: dict[int, RepairSite] = {}
    for analysis in analyses:
        where: dict[int, tuple[Sequence[MoveNode], int]] = {}
        for line in _lines(analysis.ast.moves):
            for index, node in enumerate(line):
                where[node.san_start_index] = (line, index)
        for issue in analysis.ast.issues:
            if issue.code != UNRECOGNIZED_MOVE or issue.is_cascade or issue.raw_start not in where:
                continue
            line, index = where[issue.raw_start]
            first = line[max(0, index - WINDOW_PLIES)]
            last = line[min(len(line) - 1, index + WINDOW_PLIES)]
            if not first.parent_fen or issue.raw_start in sites:
                continue
            segment = analysis.segment
            sites[issue.raw_start] = RepairSite(
                game=segment.index + 1,
                token=issue.raw_text,
                issue_start=issue.raw_start,
                fen=first.parent_fen,
                window_start=first.start_index,
                window_end=last.nag_end,
                line_end=line[-1].nag_end,
                segment_start=segment.start_offset,
                segment_end=segment.end_offset,
                confirming=len(line) - 1 - index,
            )
    return sorted(sites.values(), key=lambda site: site.issue_start)


def repair_prompt(site: RepairSite, window: str) -> str:
    return (
        f"Posição antes do trecho (FEN): {site.fen}\n"
        f"Trecho: {window}\n"
        f"O lance '{site.token}' não é legal na posição em que aparece. O erro de leitura pode estar nele "
        "ou num lance antes dele. Corrija só erro de leitura: uma ou duas letras trocadas num lance, ou um "
        "lance repetido por engano. Não invente lance, não troque vários lances e não mexa nos comentários "
        "entre chaves nem nos números de lance. Se não houver correção assim, devolva o trecho igual. "
        'Responda {"trecho": "...", "mudanca": "o que mudou, em poucas palavras"}.'
    )


def _tokens(text: str) -> list[str]:
    return _TOKEN.findall(text)


def ocr_change(original: str, replacement: str) -> str | None:
    """O que mudou, se a mudanca parece erro de leitura; `None` se nao parece.

    Vale: um lance trocado por outro a ate `MAX_LETTERS` letras, ou um lance apagado
    (com o numero dele, se havia) que aparece de novo no trecho. Os espacos nao contam.
    """
    from difflib import SequenceMatcher

    before, after = _tokens(original), _tokens(replacement)
    changes = [op for op in SequenceMatcher(None, before, after, autojunk=False).get_opcodes() if op[0] != "equal"]
    if len(changes) != 1:
        return None
    kind, i1, i2, j1, j2 = changes[0]
    old, new = before[i1:i2], after[j1:j2]
    if kind == "replace" and len(old) == len(new) == 1:
        if _NUMBER.fullmatch(old[0]) or old[0].startswith("{") or new[0].startswith("{"):
            return None
        if Levenshtein.distance(old[0], new[0]) <= MAX_LETTERS:
            return f"{old[0]} -> {new[0]}"
        return None
    if kind == "delete":
        moves = [token for token in old if not _NUMBER.fullmatch(token)]
        if len(moves) == 1 and len(old) <= 2 and not moves[0].startswith("{"):
            rest = before[:i1] + before[i2:]
            if moves[0] in rest:
                return f"apagado o {moves[0]} repetido"
    return None


ErrorsAt = Callable[[str], list[int]]


def judge(site: RepairSite, text: str, replacement: str, errors_at: ErrorsAt) -> Proposal | Rejection:
    """A correcao vira proposta so se parece erro de OCR e deixa a linha inteira legal.

    `errors_at(texto_da_partida)` devolve o inicio de cada erro da partida, contado do
    inicio do texto dado: a partida e reanalisada sozinha, antes e depois da troca.
    """
    original = site.window(text)
    if replacement.strip() == original.strip():
        return Rejection(site, "a IA não achou correção", replacement)
    change = ocr_change(original, replacement)
    if change is None:
        return Rejection(site, "mudança maior que um erro de leitura", replacement)
    segment = text[site.segment_start : site.segment_end]
    start, end = site.window_start - site.segment_start, site.window_end - site.segment_start
    before = errors_at(segment)
    after = errors_at(segment[:start] + replacement + segment[end:])
    line_end = site.line_end - site.segment_start + len(replacement) - len(original)
    if any(start <= position < line_end for position in after):
        return Rejection(site, "a linha continua com lance ilegal", replacement)
    if len(after) >= len(before):
        return Rejection(site, "a partida não fica com menos erros", replacement)
    return Proposal(site, original, replacement, change, len(before), len(after))


def ask_repair(provider: Provider, site: RepairSite, text: str) -> str:
    """O trecho reescrito pela IA. Levanta `AiError` se ela nao responde o JSON pedido."""
    answer = provider.ask(SYSTEM, repair_prompt(site, site.window(text)))
    replacement = extract_json(answer.text).get("trecho")
    if not isinstance(replacement, str):
        raise AiError(f"A resposta não traz o trecho: {answer.text[:200]!r}")
    return replacement


def apply_proposals(text: str, proposals: Iterable[Proposal]) -> tuple[str, list[Proposal]]:
    """O texto com as propostas trocadas, do fim para o comeco para os offsets valerem.

    Duas propostas cujos trechos se cruzam: so a primeira entra. Volta o texto e as que
    entraram.
    """
    chosen: list[Proposal] = []
    for proposal in sorted(proposals, key=lambda item: item.site.window_start):
        if chosen and proposal.site.window_start < chosen[-1].site.window_end:
            continue
        chosen.append(proposal)
    for proposal in reversed(chosen):
        site = proposal.site
        if text[site.window_start : site.window_end] != proposal.original:
            raise ValueError("o texto mudou desde a análise")
        text = text[: site.window_start] + proposal.replacement + text[site.window_end :]
    return text, chosen
