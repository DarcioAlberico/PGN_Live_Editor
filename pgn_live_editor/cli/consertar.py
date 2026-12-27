"""O comando `consertar`."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, TextIO

from .base import EXIT_OK, EXIT_PROBLEMS, CliError
from .output import _emit, _output_path
from .reading import Document, _line_starts, _position, _wanted_games, analyze, read_document

if TYPE_CHECKING:
    from ..services.ai_repair import Proposal, Rejection


def _errors_at(document: Document) -> Callable[[str], list[int]]:
    """O inicio de cada erro de uma partida reanalisada sozinha, com a configuracao do documento."""

    def errors_at(text: str) -> list[int]:
        analyses = analyze(replace(document, text=text))
        return [issue.raw_start for analysis in analyses for issue in analysis.ast.issues if issue.severity == "error"]

    return errors_at


def _write_repaired(source: Path, document: Document, target: Path, text: str) -> None:
    """O texto consertado num arquivo novo: projeto se a entrada era projeto, texto se nao."""
    from ..services.durable_io import write_durable_text
    from ..services.export_service import PGN_BACKUPS
    from ..services.project_service import load_project, save_project

    if document.from_project:
        project = load_project(source)
        project.raw_text = text
        save_project(project, target)
    else:
        write_durable_text(target, text, backups=PGN_BACKUPS)


def _proposal_dict(item: Proposal | Rejection, starts: list[int]) -> dict[str, object]:
    from ..services.ai_repair import Rejection

    line, column = _position(starts, item.site.issue_start)
    entry: dict[str, object] = {
        "partida": item.site.game,
        "linha": line,
        "coluna": column,
        "lance": item.site.token,
        "proposta": item.replacement,
    }
    if isinstance(item, Rejection):
        entry["motivo"] = item.reason
    else:
        entry.update(
            trecho=item.original, mudanca=item.change, erros_antes=item.errors_before, erros_depois=item.errors_after
        )
    return entry


def cmd_consertar(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    """Pergunta a IA pela leitura de cada primeira recusa; so oferece o que parece erro de OCR e conserta a linha."""
    from ..services.ai_providers import PROVIDER_LABELS, AiError, AiUnavailable, load_ai_settings, make_provider
    from ..services.ai_repair import WINDOW_PLIES, Rejection, apply_proposals, ask_repair, judge, repair_sites

    source = Path(args.entrada)
    if args.aplicar and not args.saida:
        raise CliError("--aplicar grava num arquivo novo: diga qual com -o.")
    target = _output_path(args.saida, source, ".txt") if args.aplicar else None
    document = read_document(source, args.idioma, err)
    analyses = analyze(document)
    found = repair_sites(_wanted_games(analyses, args.partida) if args.partida else analyses)
    sites = [site for site in found if site.confirmable]
    asked = sites[: args.limite]
    settings = load_ai_settings()
    provider = make_provider(args.provedor or settings.provider, settings, args.modelo or "")
    label = PROVIDER_LABELS[provider.name]
    if provider.cloud and asked:
        print(
            f"Vai para a nuvem ({label}, modelo {provider.model}): {len(asked)} trecho(s) do livro, "
            f"um por recusa, de até {2 * WINDOW_PLIES + 1} lances cada.",
            file=err,
            flush=True,
        )
    errors_at = _errors_at(document)
    proposals: list[Proposal] = []
    rejections: list[Rejection] = []
    failures: list[str] = []
    tried = 0
    for number, site in enumerate(asked, start=1):
        tried = number
        print(f"Recusa {number} de {len(asked)} (partida {site.game}, '{site.token}')", file=err, flush=True)
        try:
            replacement = ask_repair(provider, site, document.text)
        except AiError as exc:
            failures.append(str(exc))
            print(f"erro: {exc}", file=err, flush=True)
            if isinstance(exc, AiUnavailable):
                print("Parei aqui: as outras recusas dariam o mesmo erro.", file=err, flush=True)
                break
            continue
        verdict = judge(site, document.text, replacement, errors_at)
        if isinstance(verdict, Rejection):
            rejections.append(verdict)
        else:
            proposals.append(verdict)

    starts = _line_starts(document.text)
    applied: list[Proposal] = []
    if target is not None and proposals:
        repaired, applied = apply_proposals(document.text, proposals)
        _write_repaired(source, document, target, repaired)
    payload: dict[str, object] = {
        "comando": "consertar",
        "entrada": str(source),
        "provedor": provider.name,
        "modelo": provider.model,
        "nuvem": provider.cloud,
        "recusas": len(sites),
        "sem_lances_para_confirmar": len(found) - len(sites),
        "perguntadas": tried,
        "propostas": [_proposal_dict(item, starts) for item in proposals],
        "descartadas": [_proposal_dict(item, starts) for item in rejections],
        "falhas": failures,
        "aplicadas": len(applied),
        "saida": str(target) if applied else None,
    }
    lines = []
    for proposal in proposals:
        line, column = _position(starts, proposal.site.issue_start)
        lines.append(
            f"{source}:{line}:{column}: proposta {proposal.change} "
            f"(partida {proposal.site.game}: {proposal.errors_before} -> {proposal.errors_after} erro(s))"
        )
    lines.append(
        f"{len(sites)} recusa(s) a consertar ({len(found) - len(sites)} sem lances depois para confirmar), "
        f"{tried} perguntada(s) ao {label}: "
        f"{len(proposals)} proposta(s), {len(rejections)} descartada(s), {len(failures)} falha(s)"
    )
    if applied:
        lines.append(f"{len(applied)} proposta(s) aplicada(s) em {target}")
    _emit(out, args.json, payload, lines)
    return EXIT_PROBLEMS if tried and len(failures) == tried else EXIT_OK
