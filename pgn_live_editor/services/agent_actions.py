"""As acoes do painel de alertas sem janela: o que um agente (Claude Code, Codex) aplica.

O agente le os alertas pelo ``verificar --json`` e devolve uma lista de acoes. Cada acao
nomeia o alerta pelo ``id`` que o ``verificar`` deu (``inicio:fim:codigo``) e so vale se a
analise da entrada ainda tem esse alerta: o agente que trabalha sobre uma lista velha
recebe a acao de volta, recusada, em vez de mexer no lugar errado. A troca livre nao
nomeia alerta: diz o trecho e o texto que espera achar nele, e e recusada se ele mudou.

Os gestos sao os da janela (`ui/controllers/review.py`): aceitar grava a sugestao (a
primeira, ou o lance pedido entre elas), comentar envolve o trecho em chaves, ignorar e
aprender vao para o projeto -- e por isso so valem quando a entrada e um `.plez`.

No projeto fica tambem o que a janela guarda de cada gesto (`record_decisions`): a
aceitacao de uma leitura conta para o "Aprender", e o token ignorado fica decidido no
registro de reconhecimento. A janela pergunta na terceira aceitacao; aqui a linha de
comando so avisa, e quem decide aprender e o agente ou a pessoa. Se a aceitacao levou a
ultima ocorrencia, nao sobra alerta: o "aprender" vem entao com o ``texto`` e o ``lance``, e
so vale para uma correcao ja aceita no projeto ou antes, na mesma lista -- o par que a janela
ofereceria.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field

from ..core.issues import ACTION_ACCEPT, ACTION_IGNORE, ACTION_LEARN, ACTION_TO_COMMENT, Candidate, Issue
from ..core.recognition_record import RecognitionRecord, ReviewAction
from ..core.text_ops import wrap_as_comment
from .dictionary_service import DictionaryService

ACCEPT = "aceitar"
COMMENT = "comentar"
IGNORE = "ignorar"
LEARN = "aprender"
REPLACE = "trocar"
KINDS = (ACCEPT, COMMENT, IGNORE, LEARN, REPLACE)
#: A acao do painel de alertas que cada nome pede; o alerta diz quais aceita.
PANEL_ACTION = {ACCEPT: ACTION_ACCEPT, COMMENT: ACTION_TO_COMMENT, IGNORE: ACTION_IGNORE, LEARN: ACTION_LEARN}
#: Gestos que gravam no projeto, nao no texto.
PROJECT_ONLY = (IGNORE, LEARN)


class Refusal(Exception):
    """A acao nao pode ser feita; a mensagem diz por que."""


@dataclass(frozen=True)
class Edit:
    start: int
    end: int
    text: str

    def overlaps(self, other: Edit) -> bool:
        # Duas insercoes no mesmo ponto tambem colidem: a ordem delas ficaria ao acaso.
        return self.start == other.start or (self.start < other.end and other.start < self.end)


@dataclass(frozen=True)
class Done:
    """Uma acao feita; `number` e a posicao dela na lista recebida, contada de 1."""

    number: int
    kind: str
    target: str
    change: str
    edit: Edit | None = None
    ignored: str = ""
    learned: tuple[str, str] | None = None
    #: O idioma da linha do alerta aprendido; vazio quando o "aprender" veio sem alerta.
    locale: str = ""
    #: A leitura corrigida e o lance que entrou no lugar, para contar a aceitacao.
    accepted: tuple[str, str] | None = None
    #: O trecho do token ignorado, para decidir o registro dele.
    span: tuple[int, int] | None = None


@dataclass(frozen=True)
class Refused:
    number: int
    kind: str
    target: str
    reason: str


@dataclass
class Plan:
    done: list[Done] = field(default_factory=list)
    refused: list[Refused] = field(default_factory=list)

    def apply(self, text: str) -> str:
        """O texto com as trocas feitas, de tras para frente para nenhuma mover a seguinte."""
        edits = sorted((item.edit for item in self.done if item.edit), key=lambda edit: edit.start, reverse=True)
        for edit in edits:
            text = text[: edit.start] + edit.text + text[edit.end :]
        return text

    @property
    def ignored(self) -> list[str]:
        return list(dict.fromkeys(item.ignored for item in self.done if item.ignored))

    @property
    def learned(self) -> list[tuple[str, str]]:
        return [item.learned for item in self.done if item.learned]

    @property
    def rules(self) -> list[tuple[str, str, str]]:
        """O que o "aprender" grava: a leitura, o lance e o idioma da linha do alerta."""
        return [(*item.learned, item.locale) for item in self.done if item.learned]

    @property
    def accepted(self) -> list[tuple[str, str]]:
        return [item.accepted for item in self.done if item.accepted]


@dataclass(frozen=True)
class Offer:
    """Uma correcao aceita vezes bastantes para valer gravar no dicionario."""

    raw_text: str
    san: str
    times: int


def record_decisions(
    plan: Plan, records: Sequence[RecognitionRecord], counters: dict[str, int], at: float
) -> tuple[list[RecognitionRecord], list[Offer]]:
    """O que a janela guarda dos gestos feitos: `counters` muda no lugar, como na janela.

    Comentar e trocar nao deixam nada, nem na janela: o token muda de grafia, e a nova
    analise nao o leva para o registro novo.
    """
    offers = []
    for raw_text, san in plan.accepted:
        times = DictionaryService.register_acceptance(counters, raw_text, san)
        if DictionaryService.should_offer_to_learn(times) and (raw_text, san) not in plan.learned:
            offers.append(Offer(raw_text, san, times))
    ignored = {(*item.span, item.ignored) for item in plan.done if item.span}
    decided = [
        record.decide(ReviewAction.IGNORED, at=at)
        if (record.source.start, record.source.end, record.raw_text) in ignored
        else record
        for record in records
    ]
    return decided, offers


def _typed[T](action: Mapping[str, object], name: str, kind: type[T], label: str) -> T:
    value = action.get(name)
    # `bool` e `int` para o Python; um `true` no lugar do inicio nao e posicao.
    if isinstance(value, kind) and not isinstance(value, bool):
        return value
    raise Refusal(f"falta o campo '{name}' ({label})")


def _candidate(issue: Issue, action: Mapping[str, object]) -> Candidate:
    wanted = action.get("lance")
    if wanted is None:
        if issue.best_candidate is None:
            raise Refusal("o alerta não tem sugestão")
        return issue.best_candidate
    for candidate in issue.candidates:
        if candidate.san == wanted:
            return candidate
    raise Refusal(f"'{wanted}' não está entre as sugestões do alerta; para outro texto, use 'trocar'")


def _replace(text: str, action: Mapping[str, object]) -> Edit:
    start, end = _typed(action, "inicio", int, "número"), _typed(action, "fim", int, "número")
    expected, replacement = _typed(action, "trecho", str, "texto"), _typed(action, "texto", str, "texto")
    if not 0 <= start <= end <= len(text):
        raise Refusal(f"o trecho {start}:{end} está fora do texto ({len(text)} caracteres)")
    if text[start:end] != expected:
        raise Refusal(f"o trecho mudou: lá está '{text[start:end]}', não '{expected}'")
    return Edit(start, end, replacement)


def _on_issue(number: int, kind: str, text: str, issue: Issue, action: Mapping[str, object]) -> Done:
    target = f"{issue.raw_start}:{issue.raw_end}:{issue.code}"
    if PANEL_ACTION[kind] not in issue.actions:
        raise Refusal(f"o alerta não aceita '{kind}'")
    if kind == ACCEPT:
        candidate = _candidate(issue, action)
        written = candidate.replacement or candidate.san
        edit = Edit(issue.raw_start, issue.raw_end, written)
        # Inserir um lance que faltava nao e correcao de leitura: nada a contar (como na janela).
        reading = (issue.raw_text, candidate.san) if issue.raw_text and candidate.replacement is None else None
        shown = f"{text[issue.raw_start : issue.raw_end]} -> {written}"
        return Done(number, kind, target, shown, edit=edit, accepted=reading)
    if kind == COMMENT:
        result = wrap_as_comment(text, issue.raw_start, issue.raw_end)
        if not result.edits:
            raise Refusal(result.message)
        change = result.edits[0]
        edit = Edit(change.start, change.end, change.replacement)
        return Done(number, kind, target, f"{text[change.start : change.end]} -> {change.replacement}", edit=edit)
    if not issue.raw_text:
        raise Refusal("o alerta não tem texto a guardar no projeto")
    if kind == IGNORE:
        span = (issue.raw_start, issue.raw_end)
        return Done(number, kind, target, f"'{issue.raw_text}' passa a ser texto", ignored=issue.raw_text, span=span)
    candidate = _candidate(issue, action)
    learned = (issue.raw_text, candidate.san)
    shown = f"dicionário: '{issue.raw_text}' -> '{candidate.san}'"
    return Done(number, kind, target, shown, learned=learned, locale=issue.locale)


def _learn_accepted(number: int, action: Mapping[str, object], accepted: Collection[str]) -> Done:
    """O "aprender" sem alerta: so a correcao que ja foi aceita, como a janela oferece."""
    raw_text, san = _typed(action, "texto", str, "texto"), _typed(action, "lance", str, "texto")
    if DictionaryService.acceptance_key(raw_text, san) not in accepted:
        raise Refusal(
            f"'{raw_text}' -> '{san}' não foi aceito neste projeto; sem 'id', 'aprender' só grava uma correção aceita"
        )
    return Done(number, LEARN, raw_text, f"dicionário: '{raw_text}' -> '{san}'", learned=(raw_text, san))


def _one(
    number: int,
    text: str,
    issues: Mapping[str, Issue],
    action: object,
    in_project: bool,
    accepted: Collection[str],
) -> Done:
    if not isinstance(action, Mapping):
        raise Refusal("a ação não é um objeto JSON")
    kind = action.get("acao")
    if kind not in KINDS:
        raise Refusal(f"ação desconhecida: {kind!r}; as que valem: {', '.join(KINDS)}")
    if kind == REPLACE:
        edit = _replace(text, action)
        target = f"{edit.start}:{edit.end}"
        return Done(number, REPLACE, target, f"{text[edit.start : edit.end]} -> {edit.text}", edit=edit)
    if kind in PROJECT_ONLY and not in_project:
        raise Refusal(f"'{kind}' grava no projeto: só vale quando a entrada é um .plez")
    if kind == LEARN and "id" not in action:
        return _learn_accepted(number, action, accepted)
    issue = issues.get(str(action.get("id")))
    if issue is None:
        raise Refusal(f"o alerta {action.get('id')!r} não existe na análise da entrada")
    return _on_issue(number, str(kind), text, issue, action)


def _target(action: object) -> str:
    if not isinstance(action, Mapping):
        return ""
    if action.get("acao") == REPLACE:
        return f"{action.get('inicio')}:{action.get('fim')}"
    if "id" not in action:
        return str(action.get("texto", ""))
    return str(action.get("id", ""))


def plan_actions(
    text: str,
    issues: Mapping[str, Issue],
    actions: list[object],
    in_project: bool,
    accepted: Collection[str] = (),
) -> Plan:
    """Confere cada acao contra a analise da entrada; as que colidem com uma anterior sao recusadas.

    `accepted` sao as chaves (`DictionaryService.acceptance_key`) das correcoes que o projeto
    ja aceitou; as aceitas antes na mesma lista tambem valem para o "aprender" sem alerta.
    """
    plan = Plan()
    for number, action in enumerate(actions, start=1):
        kind = str(action.get("acao", "")) if isinstance(action, Mapping) else ""
        known = {*accepted, *(DictionaryService.acceptance_key(*pair) for pair in plan.accepted)}
        try:
            done = _one(number, text, issues, action, in_project, known)
            clash = next(
                (item for item in plan.done if item.edit and done.edit and done.edit.overlaps(item.edit)), None
            )
            if clash is not None:
                raise Refusal(f"mexe no mesmo trecho da ação {clash.number}")
        except Refusal as exc:
            plan.refused.append(Refused(number, kind, _target(action), str(exc)))
            continue
        plan.done.append(done)
    return plan
