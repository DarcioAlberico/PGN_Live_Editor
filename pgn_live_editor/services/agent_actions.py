"""As acoes do painel de alertas sem janela: o que um agente (Claude Code, Codex) aplica.

O agente le os alertas pelo ``verificar --json`` e devolve uma lista de acoes. Cada acao
nomeia o alerta pelo ``id`` que o ``verificar`` deu (``inicio:fim:codigo``) e so vale se a
analise da entrada ainda tem esse alerta: o agente que trabalha sobre uma lista velha
recebe a acao de volta, recusada, em vez de mexer no lugar errado. A troca livre nao
nomeia alerta: diz o trecho e o texto que espera achar nele, e e recusada se ele mudou.

Os gestos sao os da janela (`ui/controllers/review.py`): aceitar grava a sugestao (a
primeira, ou o lance pedido entre elas), comentar envolve o trecho em chaves, ignorar e
aprender vao para o projeto -- e por isso so valem quando a entrada e um `.plez`.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from ..core.issues import ACTION_ACCEPT, ACTION_IGNORE, ACTION_LEARN, ACTION_TO_COMMENT, Candidate, Issue
from ..core.text_ops import wrap_as_comment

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
        return Done(number, kind, target, f"{text[issue.raw_start : issue.raw_end]} -> {written}", edit=edit)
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
        return Done(number, kind, target, f"'{issue.raw_text}' passa a ser texto", ignored=issue.raw_text)
    candidate = _candidate(issue, action)
    learned = (issue.raw_text, candidate.san)
    return Done(number, kind, target, f"dicionário: '{issue.raw_text}' -> '{candidate.san}'", learned=learned)


def _one(number: int, text: str, issues: Mapping[str, Issue], action: object, in_project: bool) -> Done:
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
    issue = issues.get(str(action.get("id")))
    if issue is None:
        raise Refusal(f"o alerta {action.get('id')!r} não existe na análise da entrada")
    return _on_issue(number, str(kind), text, issue, action)


def _target(action: object) -> str:
    if not isinstance(action, Mapping):
        return ""
    if action.get("acao") == REPLACE:
        return f"{action.get('inicio')}:{action.get('fim')}"
    return str(action.get("id", ""))


def plan_actions(text: str, issues: Mapping[str, Issue], actions: list[object], in_project: bool) -> Plan:
    """Confere cada acao contra a analise da entrada; as que colidem com uma anterior sao recusadas."""
    plan = Plan()
    for number, action in enumerate(actions, start=1):
        kind = str(action.get("acao", "")) if isinstance(action, Mapping) else ""
        try:
            done = _one(number, text, issues, action, in_project)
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
