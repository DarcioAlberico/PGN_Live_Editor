"""O comando `exportar`."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import TextIO

from .base import EXIT_OK, FORMAT_BY_SUFFIX, FORMATS, SUFFIX_BY_FORMAT, CliError
from .output import _emit, _output_path
from .reading import _wanted_games, analyze, read_document


def _format_for(args: argparse.Namespace, target: Path) -> str:
    if args.formato:
        return str(args.formato)
    chosen = FORMAT_BY_SUFFIX.get(target.suffix.lower())
    if chosen is None:
        raise CliError(f"Não sei o formato de {target.name}: use --formato ({', '.join(FORMATS)}).")
    return chosen


def cmd_exportar(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    """As partidas do texto ou do projeto em PGN, HTML, JSON estrutural ou texto normalizado."""
    from ..services.durable_io import write_durable_text
    from ..services.export_service import (
        PGN_BACKUPS,
        build_book_pgn,
        build_html,
        build_normalized_text,
        build_structural_json,
        doubtful_readings,
        write_pgn,
    )
    from ..services.parse_worker import build_games_for_export

    source = Path(args.entrada)
    target = _output_path(args.saida, source, SUFFIX_BY_FORMAT[args.formato or "pgn"])
    chosen = _format_for(args, target)
    document = read_document(source, args.idioma, err)
    analyses = analyze(document)
    if args.partida:
        analyses = _wanted_games(analyses, args.partida)
    games = build_games_for_export(analyses)
    if not games:
        raise CliError("Nenhuma partida para exportar.")
    summary = f"{len(games)} partida(s)"
    if chosen == "pgn":
        pgn_text, book = build_book_pgn(games)
        if not pgn_text.strip():
            raise CliError(f"Nenhuma partida para gravar. {book.summary()}")
        write_pgn(target, pgn_text)
        summary = book.summary()
        doubtful = book.doubtful_moves
    else:
        builders = {"html": build_html, "json": build_structural_json, "texto": build_normalized_text}
        write_durable_text(target, builders[chosen](games), backups=PGN_BACKUPS)
        # O laudo do livro so existe no PGN; o aviso do lance lido sem certeza vale para todo formato.
        if doubtful := sum(len(doubtful_readings(game)) for game in games):
            summary += f"; {doubtful} lance(s) lido(s) sem certeza, corrigidos abaixo do limiar ou deduzidos"
    payload: dict[str, object] = {
        "comando": "exportar",
        "entrada": str(source),
        "saida": str(target),
        "formato": chosen,
        "partidas": len(games),
        "resumo": summary,
        "leituras_por_conferir": doubtful,
    }
    _emit(out, args.json, payload, [summary, f"{chosen.upper()} gravado em {target}"])
    return EXIT_OK
