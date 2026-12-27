"""O comando `aplicar`."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING, TextIO

from .base import EXIT_OK, EXIT_PROBLEMS, CliError
from .output import _emit, _output_path
from .reading import Document, analyze, issue_id, read_document

if TYPE_CHECKING:
    from ..services.agent_actions import Offer, Plan


def _read_actions(spec: str) -> list[object]:
    """A lista de acoes do arquivo, ou da entrada padrao com `-`; aceita tambem `{"acoes": [...]}`."""
    data = sys.stdin.buffer.read() if spec == "-" else Path(spec).read_bytes()
    try:
        loaded = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CliError(f"As ações não são JSON: {exc}") from exc
    if isinstance(loaded, dict):
        loaded = loaded.get("acoes")
    if not isinstance(loaded, list):
        raise CliError('As ações são uma lista JSON (ou um objeto com a lista em "acoes").')
    return loaded


def _error_count(document: Document) -> int:
    return sum(issue.severity == "error" for analysis in analyze(document) for issue in analysis.ast.issues)


def _write_applied(source: Path, target: Path, text: str, plan: Plan) -> list[Offer]:
    """O projeto com o texto, as decisoes, os ignorados e o dicionario novos; ou so o texto.

    Devolve as correcoes que chegaram a vez de oferecer o "Aprender".
    """
    import time

    from ..services.agent_actions import record_decisions
    from ..services.dictionary_service import DictionaryService, notation_locales
    from ..services.durable_io import write_durable_text
    from ..services.export_service import PGN_BACKUPS
    from ..services.project_service import load_project, save_project

    if source.suffix.lower() != ".plez":
        write_durable_text(target, text, backups=PGN_BACKUPS)
        return []
    project = load_project(source)
    project.raw_text = text
    state = project.state
    state.recognition_records, offers = record_decisions(
        plan, state.recognition_records, state.accepted_corrections, at=time.time()
    )
    ignored = state.ignored_issue_tokens
    ignored.extend(token for token in plan.ignored if token not in ignored)
    service = DictionaryService()
    service.set_project(project.dictionary)
    # Sem alerta (o "aprender" pelo texto), nao ha linha que diga o idioma: vale nos do projeto.
    everywhere = notation_locales(project.meta.notation_locale, project.meta.main_line_locale)
    for item in plan.done:
        if item.learned:
            service.learn(*item.learned, locales=(item.locale,) if item.locale else everywhere)
    project.dictionary = service.project
    save_project(project, target)
    return offers


def _learn_action(offer: Offer) -> str:
    """A acao pronta para o agente mandar de volta."""
    return json.dumps({"acao": "aprender", "texto": offer.raw_text, "lance": offer.san}, ensure_ascii=False)


def cmd_aplicar(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    """Os gestos do painel de alertas pedidos numa lista JSON; grava num arquivo novo."""
    from ..services.agent_actions import plan_actions

    source = Path(args.entrada)
    target = _output_path(args.saida, source, source.suffix)
    if (source.suffix.lower() == ".plez") != (target.suffix.lower() == ".plez"):
        raise CliError("Projeto grava projeto, texto grava texto: a saída do .plez é .plez, e só dele.")
    actions = _read_actions(args.acoes)
    document = read_document(source, args.idioma, err)
    analyses = analyze(document)
    issues = {issue_id(issue): issue for analysis in analyses for issue in analysis.ast.issues}
    errors_before = sum(issue.severity == "error" for issue in issues.values())
    plan = plan_actions(document.text, issues, actions, in_project=document.from_project, accepted=document.accepted)
    errors_after = errors_before
    offers: list[Offer] = []
    if plan.done:
        offers = _write_applied(source, target, plan.apply(document.text), plan)
        errors_after = _error_count(read_document(target, args.idioma, err))
    payload: dict[str, object] = {
        "comando": "aplicar",
        "entrada": str(source),
        "saida": str(target) if plan.done else None,
        "pedidas": len(actions),
        "aplicadas": [
            {"n": item.number, "acao": item.kind, "alvo": item.target, "mudanca": item.change} for item in plan.done
        ],
        "recusadas": [
            {"n": item.number, "acao": item.kind, "alvo": item.target, "motivo": item.reason} for item in plan.refused
        ],
        "erros_antes": errors_before,
        "erros_depois": errors_after,
        "aprender_sugeridos": [{"texto": item.raw_text, "lance": item.san, "vezes": item.times} for item in offers],
    }
    lines = [f"{source}: ação {item.number} ({item.kind or '?'}) recusada: {item.reason}" for item in plan.refused]
    lines.extend(
        f"{source}: '{item.raw_text}' -> '{item.san}' já foi aceito {item.times} vezes neste projeto; "
        f"para gravar no dicionário, mande {_learn_action(item)}"
        for item in offers
    )
    lines.append(f"{len(plan.done)} de {len(actions)} ação(ões) aplicada(s); erros: {errors_before} -> {errors_after}")
    if plan.done:
        lines.append(f"Gravado em {target}")
    _emit(out, args.json, payload, lines)
    return EXIT_PROBLEMS if plan.refused else EXIT_OK
