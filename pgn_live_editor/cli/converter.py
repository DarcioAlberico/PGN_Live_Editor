"""O comando `converter`."""

from __future__ import annotations

import argparse
from dataclasses import replace
from pathlib import Path
from typing import TextIO

from ..core.book_import import BookImportOptions, convert_book_text
from ..core.diagram_merge import apply_diagram_verdicts
from ..core.diagram_review import upsert_record
from ..core.header_patterns import pattern_to_json
from .base import EXIT_OK, CliError
from .cabecalhos import _patterns
from .output import _emit, _output_path
from .reading import _game_count, _severity_counts, analyze, locate, read_document


def cmd_converter(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    """Texto do livro (ou o reconhecimento do PDF) -> PGN, pelo conversor da janela."""
    from ..services.export_service import build_book_pgn, write_pgn
    from ..services.parse_worker import build_games_for_export
    from ..services.project_service import Project, save_project

    source = Path(args.entrada)
    document = read_document(source, args.idioma, err)
    if document.from_project:
        raise CliError("O projeto já está convertido: use `exportar` para tirar o PGN dele.")
    target = _output_path(args.saida, source, ".pgn")
    patterns = _patterns(args, required=False)

    options = BookImportOptions(locale=document.locale, header_patterns=tuple(patterns))
    report = convert_book_text(document.text, options)
    project = Project(raw_text="")
    for record in document.records:
        upsert_record(project.state.diagram_records, record)
    acceptance = apply_diagram_verdicts(report.text, project.state.diagram_records, report.diagram_verdicts)
    converted = replace(document, text=acceptance.text)
    analyses = analyze(converted)
    pgn_text, book = build_book_pgn(build_games_for_export(analyses))
    if not pgn_text.strip():
        raise CliError(f"Nenhuma partida para gravar. {book.summary()}")
    write_pgn(target, pgn_text)

    saved_project = None
    if args.projeto:
        project.raw_text = converted.text
        project.meta.title = args.titulo or source.stem
        project.meta.source = source.name
        project.meta.locale = project.meta.notation_locale = document.locale
        if source.suffix.lower() == ".pdf":
            project.state.pdf_path = str(source)
        project.state.header_patterns = [pattern_to_json(pattern) for pattern in patterns]
        saved_project = save_project(project, Path(args.projeto))

    findings = locate(converted.text, [(analysis, analysis.ast.issues) for analysis in analyses])
    games, moves = _game_count(analyses)
    counts = _severity_counts(findings)
    payload: dict[str, object] = {
        "comando": "converter",
        "entrada": str(source),
        "idioma": document.locale,
        "pgn": str(target),
        "projeto": str(saved_project) if saved_project else None,
        "reconhecimento": document.recognition or None,
        "partidas": games,
        "lances": moves,
        "alertas": counts,
        "exportacao": book.summary(),
        "partidas_exportadas": book.games,
        "quarentena": len(book.quarantined),
        "abertas_pelo_padrao": report.stats["header_pattern_games"] if patterns else None,
    }
    lines = [line for line in [document.recognition] if line]
    if patterns:
        lines.append(f"{report.stats['header_pattern_games']} partida(s) abertas pelo padrão de cabeçalho")
    lines += [
        f"Idioma da notação: {document.locale}",
        f"{games} partida(s) com lances, {moves} lance(s); "
        f"{counts['error']} erro(s), {counts['warning']} aviso(s), {counts['info']} nota(s)",
        book.summary(),
        f"PGN gravado em {target}",
    ]
    if saved_project:
        lines.append(f"Projeto gravado em {saved_project}")
    _emit(out, args.json, payload, lines)
    return EXIT_OK
