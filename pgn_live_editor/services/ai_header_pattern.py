"""A IA sugere o padrao de cabecalho do livro; a regra e a previa decidem (Fase 82, etapa 3).

A sugestao por regra (`suggest_pattern`) conhece as formas medidas: rodada, titulo
numerado, jogadores com Elo, evento com ano, abertura. O livro que imprime o cabecalho de
outro jeito -- o evento antes dos jogadores, a cidade numa linha e o ano noutra, o titulo
de capitulo no meio -- fica com `{_}` onde a regra nao reconhece nada. A IA le as linhas
como uma pessoa leria e diz que tag mora em cada pedaco.

O que ela devolve passa pela regra, **linha a linha**, antes de entrar na tabela:

- a linha da IA so entra se for uma linha de padrao que **le a sua linha impressa**; senao
  fica a da regra. Medido no gemma4 local (2B e 4B), a resposta inteira raramente lia o
  exemplo todo -- `{Round}: {Round}`, `{White},G – {Black},A` -- mas as linhas certas dela
  eram justamente as que a regra nao sabia;
- linha vazia da IA (fora do padrao) so entra onde a regra tambem nao tinha nada a ler;
- tag que aparece de novo numa linha de baixo vira `{_}` ali, como na sugestao por regra;
- o padrao que resulta precisa valer (`HeaderPattern`) e ler o proprio exemplo.

Passando, ela vira a sugestao da tabela, e a previa no livro inteiro mostra o que ela le.
Quem grava e a pessoa. A IA nunca toca o texto.

O texto que vai na pergunta: o cabecalho de exemplo e, se houver, alguns cabecalhos do
mesmo livro que a sugestao atual quase leu -- e por eles que a IA percebe o que muda de
partida para partida. Na janela o provedor e sempre o local gravado; a nuvem so entra
pela linha de comando, escrita (`ai_providers`).
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace

from ..core.header_patterns import (
    IGNORE,
    HeaderPattern,
    HeaderPatternError,
    PatternLine,
    PatternMatch,
    SuggestedLine,
    canonical_tag,
    document_lines,
    scan_text,
    suggest_pattern,
)
from .ai_providers import PROVIDER_LABELS, AiAnswer, AiError, Provider, extract_json, load_ai_settings, make_provider

SYSTEM = (
    "Você descreve o formato do cabeçalho das partidas num livro de xadrez lido por OCR. "
    "Responda só com JSON, sem texto em volta."
)

_SLOT = re.compile(r"\{([^{}]*)\}")

#: Quantos outros cabecalhos do livro vao na pergunta, no maximo.
MAX_OTHERS = 3
#: Quantas linhas de cada um.
MAX_OTHER_LINES = 6

RULES = """Escreva o padrão que lê esse cabeçalho: uma linha do padrão para cada linha impressa do exemplo, \
na mesma ordem.

Como se escreve uma linha do padrão:
- cada dado vira uma tag PGN entre chaves: {White}, {Black}, {Event}, {Site}, {Date}, {Round}, {WhiteElo}, \
{BlackElo}, {ECO}, {Opening}, {Annotator}, {Result};
- o texto fora das chaves é fixo: precisa estar impresso igual no cabeçalho de toda partida. Espaços, \
pontuação e traços são flexíveis, e maiúsculas não importam;
- {Date} lê só uma data ou um ano; {Round} só um número; {WhiteElo} e {BlackElo} só 3 ou 4 dígitos; \
{ECO} só o código (B44); {White} e {Black} começam por letra;
- {_} lê um trecho que muda de partida para partida e não vira tag; sozinho numa linha, aceita qualquer linha;
- cada tag aparece no máximo uma vez no padrão inteiro;
- "" (vazio) deixa a linha impressa fora do padrão, e a linha de lances nunca entra;
- "opcional": true para a linha que pode faltar em outras partidas. A primeira linha nunca é opcional;
- copie o texto fixo como está impresso: a mesma pontuação, o mesmo traço, a mesma palavra.

Exemplo, de outro livro. Cabeçalho impresso:
["Game # 9", "P.Enders (2480) – T.Luther (2550) C00", "Ptuj zonal 1995", "1.e4 e6 2.d4 d5"]
Resposta:
{"linhas": [{"padrao": "Game # {Round}", "opcional": false}, \
{"padrao": "{White} ({WhiteElo}) – {Black} ({BlackElo}) {ECO}", "opcional": false}, \
{"padrao": "{Event} {Date}", "opcional": false}, {"padrao": "", "opcional": false}]}
"""


@dataclass(frozen=True)
class AiPatternSuggestion:
    """O padrao que resulta da resposta da IA conferida pela regra: uma linha por linha impressa."""

    lines: list[SuggestedLine]
    pattern: HeaderPattern
    answer: AiAnswer
    #: Por linha impressa: a linha do padrao veio da IA (e e diferente da regra).
    from_ai: tuple[bool, ...]
    #: Por que cada linha recusada da IA ficou de fora, para a pessoa ver.
    notes: tuple[str, ...] = ()
    #: O tempo de todas as perguntas (a resposta guarda so o da ultima).
    seconds: float = 0.0

    @property
    def changed(self) -> int:
        """Quantas linhas a IA mudou em relacao a sugestao por regra."""
        return sum(self.from_ai)


def pattern_prompt(example: Sequence[str], others: Sequence[Sequence[str]] = ()) -> str:
    """A pergunta: as regras do padrao, o exemplo numerado e os outros cabecalhos do livro."""
    # Lista JSON, e nao linhas numeradas: com `1: 12` o modelo pequeno lia o numero da
    # linha como parte do cabecalho e respondia `{Round}: {Round}`.
    printed = json.dumps([line.strip() for line in example], ensure_ascii=False)
    parts = [RULES, f"O cabeçalho impresso deste livro ({len(example)} linhas):\n{printed}"]
    chosen = [list(block)[:MAX_OTHER_LINES] for block in others[:MAX_OTHERS] if block]
    if chosen:
        shown = "\n---\n".join("\n".join(line.strip() for line in block) for block in chosen)
        parts.append(
            "Outros cabeçalhos do mesmo livro, que o padrão também deve ler (podem ter uma linha a mais "
            f"ou a menos, e vir seguidos do começo da partida):\n---\n{shown}\n---"
        )
    parts.append(
        f'Responda {{"linhas": [{{"padrao": "...", "opcional": false}}, ...]}} com exatamente {len(example)} '
        "itens, um por linha do exemplo, na ordem."
    )
    return "\n\n".join(parts)


def answer_lines(example: Sequence[str], text: str) -> list[tuple[str, bool]]:
    """As linhas de padrao da resposta, `(texto, opcional)`, uma por linha impressa."""
    items = extract_json(text).get("linhas")
    if not isinstance(items, list):
        raise AiError(f'A resposta não traz "linhas": {text[:200]!r}')
    if len(items) != len(example):
        raise AiError(f"A IA devolveu {len(items)} linha(s) de padrão para {len(example)} linha(s) impressa(s).")
    lines: list[tuple[str, bool]] = []
    for number, item in enumerate(items, start=1):
        if isinstance(item, str):
            lines.append((item.strip(), False))
        elif isinstance(item, dict) and isinstance(item.get("padrao", ""), str):
            lines.append((str(item.get("padrao", "")).strip(), item.get("opcional") is True))
        else:
            raise AiError(f'A linha {number} da resposta não é texto nem {{"padrao": ...}}: {item!r}')
    return lines


def _reads(text: str, optional: bool, printed: str) -> str:
    """Vazio se a linha do padrao le a linha impressa; senao, o motivo."""
    try:
        line = PatternLine(text, optional=optional)
    except HeaderPatternError as exc:
        return str(exc)
    return "" if line.read(printed) is not None else f"não lê «{printed.strip()}»"


def _without_repeats(lines: list[SuggestedLine], from_ai: Sequence[bool]) -> list[SuggestedLine]:
    """Tag da IA que ja tem dono vira `{_}`: o padrao le cada tag uma vez, e a da regra tem a vez."""
    used = {
        canonical_tag(match[1].strip())
        for line, ai in zip(lines, from_ai, strict=True)
        if not ai
        for match in _SLOT.finditer(line.text)
    }
    out: list[SuggestedLine] = []
    for line, ai in zip(lines, from_ai, strict=True):
        if not ai:
            out.append(line)
            continue

        def slot(match: re.Match[str]) -> str:
            name = canonical_tag(match[1].strip())
            if name in (IGNORE, ""):
                return match[0]
            if name in used:
                return "{" + IGNORE + "}"
            used.add(name)
            return match[0]

        out.append(SuggestedLine(line.printed, _SLOT.sub(slot, line.text), line.optional))
    return out


def check_answer(
    example: Sequence[str], answer: AiAnswer, rule: Sequence[SuggestedLine] | None = None
) -> AiPatternSuggestion:
    """A resposta da IA conferida linha a linha contra a sugestao por regra.

    Levanta `AiError` se a resposta nao traz as linhas, ou se o padrao que resulta nao
    vale ou nao le o exemplo.
    """
    rule = list(rule) if rule is not None else suggest_pattern(example)
    proposed = answer_lines(example, answer.text)
    lines: list[SuggestedLine] = []
    from_ai: list[bool] = []
    notes: list[str] = []
    for number, (printed, ruled, (text, optional)) in enumerate(zip(example, rule, proposed, strict=True), start=1):
        if not lines or all(not line.text for line in lines):
            optional = False  # a primeira linha do padrao abre a partida: nunca e opcional
        if not ruled.guess or (text, optional) == (ruled.text, ruled.optional):
            # A linha que a regra reconheceu fica: medido, o modelo pequeno trocava
            # `{White} – {Black}` por `{White},G – {Black},A`, que le o exemplo e mais nada.
            lines.append(ruled)
            from_ai.append(False)
            continue
        if not text:
            if ruled.text in ("", "{" + IGNORE + "}"):
                lines.append(SuggestedLine(printed, "", False))
                from_ai.append(bool(ruled.text))
            else:
                lines.append(ruled)
                from_ai.append(False)
                notes.append(f"Linha {number}: a IA a deixou fora do padrão; ficou a da regra.")
            continue
        problem = _reads(text, optional, printed)
        if problem:
            lines.append(ruled)
            from_ai.append(False)
            notes.append(f"Linha {number}: «{text}» {problem}; ficou a da regra.")
            continue
        lines.append(SuggestedLine(printed, text, optional))
        from_ai.append(True)
    lines = _without_repeats(lines, from_ai)
    # Conta como da IA so a linha que terminou diferente da regra (o `{_}` da tag repetida volta a ser igual).
    from_ai = [
        ai and (line.text, line.optional) != (ruled.text, ruled.optional)
        for ai, line, ruled in zip(from_ai, lines, rule, strict=True)
    ]
    try:
        pattern = HeaderPattern(
            lines=tuple(PatternLine(line.text, optional=line.optional) for line in lines if line.text)
        )
    except HeaderPatternError as exc:
        raise AiError(f"O padrão com as linhas da IA não vale: {exc}") from exc
    first = next(index for index, line in enumerate(lines) if line.text)
    if not isinstance(pattern.match_at(list(example), first), PatternMatch):
        raise AiError("O padrão com as linhas da IA não lê o próprio exemplo.")
    return AiPatternSuggestion(lines, pattern, answer, tuple(from_ai), tuple(notes), answer.seconds)


def retry_prompt(prompt: str, previous: str, problems: Sequence[str]) -> str:
    """A segunda pergunta: a primeira, a resposta dela e o que a regra recusou."""
    refused = "\n".join(f"- {problem}" for problem in problems)
    return (
        f"{prompt}\n\nSua resposta anterior:\n{previous.strip()}\n\n"
        f"O programa conferiu cada linha do padrão na linha impressa, e recusou:\n{refused}\n\n"
        "O texto fora das chaves precisa estar impresso naquela linha, com os parênteses, colchetes "
        "e números fixos dela; o que muda de partida para partida vai numa tag ou em {_}. "
        "Responda de novo, o JSON inteiro."
    )


def ask_header_pattern(
    provider: Provider,
    example: Sequence[str],
    others: Sequence[Sequence[str]] = (),
    rule: Sequence[SuggestedLine] | None = None,
    *,
    retries: int = 1,
) -> AiPatternSuggestion:
    """Pergunta a IA e confere a resposta; com linha recusada, pergunta de novo com o motivo.

    Medido no gemma4 de 2B, a segunda rodada acertava linhas que a primeira errou (a cidade
    e o ano em linhas separadas). Fica a rodada que mudou mais linhas. Levanta `AiError` se
    a IA nao responde ou nenhuma rodada passa pela regra.
    """
    rule = list(rule) if rule is not None else suggest_pattern(example)
    prompt = pattern_prompt(example, others)
    best: AiPatternSuggestion | None = None
    error: AiError | None = None
    seconds = 0.0
    asked = prompt
    for _round in range(retries + 1):
        # Erro do provedor (sem resposta, tempo esgotado) sobe direto: perguntar de novo nao ajuda.
        answer = provider.ask(SYSTEM, asked)
        seconds += answer.seconds
        try:
            result = check_answer(example, answer, rule)
        except AiError as exc:
            error = error or exc
            problems: Sequence[str] = [str(exc)]
        else:
            if best is None or (result.changed, -len(result.notes)) >= (best.changed, -len(best.notes)):
                best = result
            problems = result.notes
        if not problems:
            break
        asked = retry_prompt(prompt, answer.text, problems)
    if best is None:
        raise error or AiError("A IA não respondeu.")
    return replace(best, seconds=seconds)


def local_asker() -> tuple[Callable[..., AiPatternSuggestion] | None, str]:
    """O perguntador da janela e o nome dele: sempre o provedor local gravado (`ia.json`).

    O `ia.json` nunca guarda a nuvem (`AiSettings.from_dict`), entao o texto do livro nao
    sai da maquina pela janela. Sem modelo gravado, nao ha botao: `(None, "")`.
    """
    settings = load_ai_settings()
    provider = make_provider(settings.provider, settings)
    if provider.cloud or not provider.model:
        return None, ""

    def ask(
        example: Sequence[str], others: Sequence[Sequence[str]], rule: Sequence[SuggestedLine]
    ) -> AiPatternSuggestion:
        return ask_header_pattern(provider, example, others, rule)

    return ask, f"{PROVIDER_LABELS.get(provider.name, provider.name)} {provider.model}"


def near_miss_headers(text: str, pattern: HeaderPattern, example_start: int, size: int) -> list[list[str]]:
    """Os blocos do livro que `pattern` quase leu, do tamanho do exemplo e sem ele.

    Vao na pergunta: e por eles que a IA ve o que muda de partida para partida.
    """
    lines = document_lines(text)
    return [
        lines[miss.start : miss.start + size]
        for miss in scan_text(text, [pattern]).misses
        if not example_start <= miss.start < example_start + size
    ]
