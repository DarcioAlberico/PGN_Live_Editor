"""O comando `motor`."""

from __future__ import annotations

import argparse
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, TextIO

from .base import EXIT_OK, CliError
from .output import _emit
from .reading import _severity_counts, _wanted_games, analyze, locate, read_document

if TYPE_CHECKING:
    from ..services.engine_service import EngineSettings


def _engine_settings(args: argparse.Namespace) -> EngineSettings:
    """As regulagens salvas pela janela, com o que a linha de comando trocar por cima."""
    from ..services.engine_service import load_engine_settings

    saved = load_engine_settings()
    return replace(
        saved,
        path=args.motor_caminho or saved.path,
        movetime_ms=saved.movetime_ms if args.tempo is None else args.tempo,
        depth=saved.depth if args.profundidade is None else args.profundidade,
        threshold_cp=saved.threshold_cp if args.limiar is None else args.limiar,
        include_variations=saved.include_variations and not args.sem_variantes,
    )


def cmd_motor(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    """A varredura do motor da janela: lances que derrubam a avaliacao, partida a partida."""
    from ..services.engine_service import EngineSession, EngineUnavailable, scan_game

    source = Path(args.entrada)
    document = read_document(source, args.idioma, err)
    chosen = _wanted_games(analyze(document), args.partida)
    settings = _engine_settings(args)
    scanned_games = []
    try:
        with EngineSession(settings) as session:
            for number, analysis in enumerate(chosen, start=1):
                print(f"Partida {analysis.segment.index + 1} ({number} de {len(chosen)})", file=err, flush=True)
                report = scan_game(analysis.ast, analysis.start_fen, session.evaluate, settings)
                scanned_games.append((analysis, report))
    except EngineUnavailable as exc:
        raise CliError(str(exc)) from exc
    findings = locate(document.text, [(analysis, report.issues) for analysis, report in scanned_games])
    scanned = sum(report.scanned_moves for _analysis, report in scanned_games)
    counts = _severity_counts(findings)
    payload: dict[str, object] = {
        "comando": "motor",
        "entrada": str(source),
        "partidas": len(chosen),
        "lances_conferidos": scanned,
        "alertas": counts,
        "problemas": [finding.as_dict() for finding in findings],
    }
    lines = [finding.as_line(source) for finding in findings]
    lines.append(
        f"{len(chosen)} partida(s), {scanned} lance(s) conferido(s): "
        f"{counts['error']} erro(s), {counts['warning']} suspeita(s), {counts['info']} nota(s)"
    )
    _emit(out, args.json, payload, lines)
    return EXIT_OK
