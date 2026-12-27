"""O comando `verificar`."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import TextIO

from .base import EXIT_OK, EXIT_PROBLEMS
from .output import _emit
from .reading import _game_count, _read_standard_input, _severity_counts, _wanted_games, analyze, locate, read_document


def cmd_verificar(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    """Os alertas da analise, um por linha; sai com 1 se algum for erro."""
    source = Path(args.entrada)
    piped = args.entrada == "-"
    document = _read_standard_input(args.idioma, err) if piped else read_document(source, args.idioma, err)
    analyses = analyze(document)
    if args.partida:
        analyses = _wanted_games(analyses, args.partida)
    findings = locate(document.text, [(analysis, analysis.ast.issues) for analysis in analyses])
    if args.so_erros:
        findings = [finding for finding in findings if finding.issue.severity == "error"]
    if args.sem_cascata:
        findings = [finding for finding in findings if not finding.issue.is_cascade]
    games, moves = _game_count(analyses)
    counts = _severity_counts(findings)
    payload: dict[str, object] = {
        "comando": "verificar",
        "entrada": str(source),
        "idioma": document.locale,
        "partidas": games,
        "lances": moves,
        "alertas": counts,
        "problemas": [finding.as_dict() for finding in findings],
    }
    lines = [finding.as_line(source) for finding in findings]
    lines.append(
        f"{games} partida(s), {moves} lance(s): "
        f"{counts['error']} erro(s), {counts['warning']} aviso(s), {counts['info']} nota(s)"
    )
    _emit(out, args.json, payload, lines)
    return EXIT_PROBLEMS if counts["error"] else EXIT_OK
