"""Linha de comando: converter, verificar, exportar, motor, IA, recusas, cabecalhos e acoes, sem janela.

Uso: ``pgn-live-editor <comando> [opcoes]``. Sem comando o programa abre a janela, como
sempre; ``pgn-live-editor --ajuda`` lista os comandos, e um comando desconhecido e erro.

Cada comando passa pelo mesmo caminho da janela -- o conversor de livro, a analise, a
exportacao e a varredura do motor sao as funcoes que ela chama --, entao a saida da
linha de comando e a da janela nao divergem. O projeto `.plez` entra com a configuracao
dele (idioma, dicionario, alertas silenciados), como a janela o abre.

A saida em texto e uma linha por achado, no formato dos compiladores
(``arquivo:linha:coluna: severidade CODIGO: mensagem``); com ``--json`` sai um objeto so,
para outro programa ler. Codigo de saida: 0 sem problema, 1 quando ha erro de leitura no
texto (``verificar``) ou nada a gravar, 2 para entrada ou opcao invalida.

O ``aplicar`` faz, pela lista de acoes que um agente (Claude Code, Codex) escreve, os gestos
do painel de alertas: aceitar, comentar, ignorar, aprender, e a troca livre de um trecho.

A IA e local por padrao; a nuvem (Claude) so entra com ``--provedor claude`` escrito na
linha de comando, e a linha de comando avisa em ``stderr`` antes de mandar algo para la.
"""

from __future__ import annotations

import argparse
import contextlib
import errno
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, NoReturn, TextIO, cast

from . import __version__
from .core.book_import import BookImportOptions, convert_book_text
from .core.diagram_merge import apply_diagram_verdicts
from .core.diagram_review import upsert_record
from .core.header_patterns import (
    HeaderPattern,
    HeaderPatternError,
    PatternLine,
    SuggestedLine,
    document_lines,
    pattern_to_json,
    patterns_from_json,
    scan_text,
    suggest_pattern,
)
from .core.issues import (
    ACTION_ACCEPT,
    ACTION_IGNORE,
    ACTION_LEARN,
    ACTION_TO_COMMENT,
    ENGINE_ISSUE_CODES,
    Issue,
)
from .core.notation_detect import detect_notation_locale
from .core.parser import iter_moves
from .core.pgn_headers import tags_on_one_line
from .core.substitutions import Dictionary

if TYPE_CHECKING:
    from .services.agent_actions import Offer, Plan
    from .services.ai_providers import AiSettings, Provider
    from .services.ai_repair import Proposal, Rejection
    from .services.engine_service import EngineSettings
    from .services.parse_worker import SegmentAnalysis

#: Os comandos da linha de comando.
COMMANDS = ("converter", "verificar", "exportar", "motor", "ia", "consertar", "cabecalhos", "aplicar")
#: O pedido de ajuda, com as formas em portugues.
HELP_FLAGS = ("-h", "--help", "--ajuda", "ajuda")

EXIT_OK = 0
EXIT_PROBLEMS = 1
EXIT_USAGE = 2

#: O idioma quando o texto nao diz o dele: o mesmo padrao da janela.
DEFAULT_LOCALE = "pt"
AUTO_LOCALE = "auto"
#: Mesma lista de `services.preferences_service.LOCALES`, sem importar o modulo de preferencias.
LOCALE_CHOICES = ("pt", "en", "es", "de", "fr", "it")

#: Formato de saida do `exportar` pela extensao do arquivo.
FORMAT_BY_SUFFIX = {".pgn": "pgn", ".html": "html", ".htm": "html", ".json": "json", ".txt": "texto"}
FORMATS = ("pgn", "html", "json", "texto")
SUFFIX_BY_FORMAT = {"pgn": ".pgn", "html": ".html", "json": ".json", "texto": ".txt"}

SEVERITY_ORDER = ("error", "warning", "info")

#: Versao do contrato do `--json`: sobe so quando um campo some ou muda de sentido.
JSON_VERSION = 1
#: O nome de cada acao do alerta como o comando `aplicar` a recebe.
ACTION_NAMES = {
    ACTION_ACCEPT: "aceitar",
    ACTION_TO_COMMENT: "comentar",
    ACTION_IGNORE: "ignorar",
    ACTION_LEARN: "aprender",
}

#: Mesma lista de `services.ai_providers.PROVIDERS`, sem importar o modulo para montar a ajuda.
PROVIDER_CHOICES = ("ollama", "lmstudio", "claude")


class CliError(Exception):
    """Entrada ou opcao que o comando nao pode atender; a mensagem vai para a pessoa."""


class UsageError(Exception):
    """Argumento que o argparse recusa, com o leitor (do comando) cujo uso mostrar."""

    def __init__(self, parser: argparse.ArgumentParser, message: str) -> None:
        super().__init__(message)
        self.parser = parser


#: As mensagens do argparse, na ordem em que sao trocadas.
ARGPARSE_MESSAGES = (
    (r"^the following arguments are required: ", "faltam argumentos obrigatórios: "),
    (r"^argument ", "argumento "),
    (r"invalid choice: ", "opção inválida: "),
    (r"\(choose from ", "(escolha entre "),
    (r"invalid int value: ", "pede um número inteiro: "),
    (r"expected one argument$", "pede um valor"),
)


class _Parser(argparse.ArgumentParser):
    """Levanta `UsageError` em vez de imprimir em ingles e encerrar o processo."""

    def error(self, message: str) -> NoReturn:
        for pattern, replacement in ARGPARSE_MESSAGES:
            message = re.sub(pattern, replacement, message)
        raise UsageError(self, message)


@dataclass
class Document:
    """O texto a analisar e a configuracao com que a janela o leria."""

    source: Path
    text: str
    locale: str
    main_line_locale: str = ""
    dictionary: Dictionary = field(default_factory=Dictionary)
    ignored_tokens: tuple[str, ...] = ()
    #: Os registros de diagrama do reconhecimento do PDF (`.jsonl`/`.pdf`) ou do projeto.
    records: list[dict[str, object]] = field(default_factory=list)
    #: O resumo do reconhecimento do PDF; vazio para as outras entradas.
    recognition: str = ""
    from_project: bool = False
    #: As correcoes ja aceitas no projeto (`DictionaryService.acceptance_key`), para o "aprender".
    accepted: tuple[str, ...] = ()


def issue_id(issue: Issue) -> str:
    """O nome do alerta para o `aplicar`: o trecho dele no texto e o codigo."""
    return f"{issue.raw_start}:{issue.raw_end}:{issue.code}"


def legal_sans(fen: str) -> list[str]:
    import chess

    board = chess.Board(fen)
    return [board.san(move) for move in board.legal_moves]


@dataclass(frozen=True)
class Finding:
    """Um alerta com o lugar dele no texto analisado."""

    game: int
    line: int
    column: int
    issue: Issue
    #: O texto do documento no trecho do alerta, como esta: o `raw_text` pode vir normalizado.
    excerpt: str = ""
    #: A posicao antes do lance do alerta; vazia fora de lance e na cascata, que nao a conhece.
    fen: str = ""

    def as_dict(self) -> dict[str, object]:
        issue = self.issue
        # Os achados do motor nao sao da analise que o `aplicar` refaz: nenhuma acao vale para eles.
        actions = [] if issue.code in ENGINE_ISSUE_CODES else issue.actions
        return {
            "id": issue_id(issue),
            "partida": self.game,
            "linha": self.line,
            "coluna": self.column,
            "inicio": issue.raw_start,
            "fim": issue.raw_end,
            "severidade": issue.severity,
            "codigo": issue.code,
            "mensagem": issue.message,
            "texto": issue.raw_text,
            "trecho": self.excerpt,
            "cascata": issue.is_cascade,
            "acoes": [ACTION_NAMES[action] for action in actions if action in ACTION_NAMES],
            "candidatos": [candidate.san for candidate in issue.candidates],
            "sugestoes": [
                {
                    "lance": candidate.san,
                    "texto": candidate.replacement or candidate.san,
                    "confianca": round(candidate.confidence, 2),
                    "fonte": candidate.source,
                }
                for candidate in issue.candidates
            ],
            "fen": self.fen or None,
            "legais": legal_sans(self.fen) if self.fen else None,
        }

    def as_line(self, source: Path) -> str:
        issue = self.issue
        shown = f" [{issue.raw_text}]" if issue.raw_text else ""
        return f"{source}:{self.line}:{self.column}: {issue.severity} {issue.code}: {issue.message}{shown}"


# ----------------------------------------------------------------------
# Entrada
# ----------------------------------------------------------------------


def _pick_locale(requested: str, text: str, fallback: str = DEFAULT_LOCALE) -> str:
    if requested != AUTO_LOCALE:
        return requested
    return detect_notation_locale(text) or fallback


def _read_pages(path: Path) -> list[dict[str, object]]:
    """As paginas do reconhecimento; linha torta e o arquivo inteiro recusado com o numero dela."""
    pages: list[dict[str, object]] = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            page = json.loads(line)
        except json.JSONDecodeError as exc:
            raise CliError(f"{path}:{number}: linha que não é JSON ({exc.msg}).") from exc
        if not isinstance(page, dict):
            raise CliError(f"{path}:{number}: a linha não é uma página do reconhecimento.")
        pages.append(page)
    return pages


def _from_pages(
    path: Path, pages: list[dict[str, object]], requested_locale: str, book: Path | None = None
) -> Document:
    from .services.pdf_document import full_pdf_document

    text, records, summary = full_pdf_document(pages, book)
    return Document(
        source=path, text=text, locale=_pick_locale(requested_locale, text), records=records, recognition=summary
    )


def _relay_progress(line: str, err: TextIO) -> None:
    """`PROGRESS feitas total diagramas_da_pagina diagramas` do worker, em portugues."""
    parts = line.split()
    if len(parts) == 5 and parts[0] == "PROGRESS":
        _tag, done, total, _page_diagrams, diagrams = parts
        print(f"Página {done} de {total}, {diagrams} diagrama(s) até aqui", file=err, flush=True)


def recognize_pdf(path: Path, output: Path, err: TextIO, command: Sequence[str] | None = None) -> None:
    """Roda o reconhecimento do PDF inteiro no processo filho, como a janela faz.

    O filho e o mesmo `--worker full-pdf` da janela: precisa do extra `diagram-ocr`.
    O progresso sai em `err`; o fim do `stderr` do filho vai na mensagem de falha.
    """
    from .services.worker_commands import worker_command

    argv = list(command) if command is not None else worker_command("full-pdf", str(path), "--output", str(output))
    tail: list[str] = []
    with subprocess.Popen(
        argv, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace"
    ) as process:
        assert process.stderr is not None
        for line in process.stderr:
            if line.startswith("PROGRESS "):
                _relay_progress(line, err)
            else:
                tail = [*tail, line.rstrip("\n")][-20:]
    if process.returncode != 0:
        detail = "\n".join(tail).strip() or f"código de saída {process.returncode}"
        raise CliError(f"O reconhecimento do PDF falhou: {detail}")


def _from_project(path: Path, requested_locale: str) -> Document:
    from .services.dictionary_service import DictionaryService
    from .services.project_service import load_project

    project = load_project(path)
    service = DictionaryService()
    service.set_project(project.dictionary)
    locale = project.meta.notation_locale if requested_locale == AUTO_LOCALE else requested_locale
    return Document(
        source=path,
        text=project.raw_text,
        locale=locale,
        main_line_locale=project.meta.main_line_locale,
        dictionary=service.merged(),
        ignored_tokens=tuple(project.state.ignored_issue_tokens),
        records=list(project.state.diagram_records),
        from_project=True,
        accepted=tuple(project.state.accepted_corrections),
    )


def read_document(path: Path, requested_locale: str, err: TextIO) -> Document:
    """Le a entrada pelo tipo do arquivo: projeto, paginas do reconhecimento, PDF ou texto."""
    if not path.is_file():
        raise CliError(f"Arquivo não encontrado: {path}")
    suffix = path.suffix.lower()
    if suffix == ".plez":
        return _from_project(path, requested_locale)
    if suffix == ".jsonl":
        return _from_pages(path, _read_pages(path), requested_locale)
    if suffix == ".pdf":
        with tempfile.TemporaryDirectory(prefix="pgn-live-editor-pdf-") as scratch:
            pages_path = Path(scratch) / "paginas.jsonl"
            recognize_pdf(path, pages_path, err)
            return _from_pages(path, _read_pages(pages_path), requested_locale, book=path)
    from .services.project_service import import_text_file

    text = import_text_file(path)
    return Document(source=path, text=text, locale=_pick_locale(requested_locale, text))


# ----------------------------------------------------------------------
# Analise
# ----------------------------------------------------------------------


def analyze(document: Document) -> list[SegmentAnalysis]:
    """As partidas do texto analisadas com a configuracao do documento."""
    from .services.parse_worker import ParseConfig, ParsePipeline

    config = ParseConfig.build(
        locale=document.locale,
        main_line_locale=document.main_line_locale,
        dictionary=document.dictionary,
        ignored_tokens=document.ignored_tokens,
    )
    return ParsePipeline(config).analyze_all(document.text)


def _line_starts(text: str) -> list[int]:
    starts = [0]
    starts.extend(index + 1 for index, char in enumerate(text) if char == "\n")
    return starts


def _position(starts: list[int], offset: int) -> tuple[int, int]:
    """Linha e coluna (contadas de 1) do caractere `offset` do texto."""
    from bisect import bisect_right

    line = bisect_right(starts, offset)
    return line, offset - starts[line - 1] + 1


def locate(text: str, games: Iterable[tuple[SegmentAnalysis, Sequence[Issue]]]) -> list[Finding]:
    """Os alertas de cada partida, com a posicao deles no texto inteiro.

    O `raw_start` ja conta do inicio do documento: e o mesmo indice que o painel de
    alertas entrega ao editor para selecionar o trecho.
    """
    starts = _line_starts(text)
    findings: list[Finding] = []
    for analysis, issues in games:
        moves = {move.san_start_index: move for move in iter_moves(analysis.ast.moves)}
        for issue in issues:
            line, column = _position(starts, issue.raw_start)
            # Na cascata a posicao guardada e a de antes da primeira recusa, nao a deste lance.
            move = None if issue.is_cascade else moves.get(issue.raw_start)
            findings.append(
                Finding(
                    game=analysis.segment.index + 1,
                    line=line,
                    column=column,
                    issue=issue,
                    excerpt=text[issue.raw_start : issue.raw_end],
                    fen=(move.parent_fen or "") if move else "",
                )
            )
    return findings


def _severity_counts(findings: Sequence[Finding]) -> dict[str, int]:
    counts: Counter[str] = Counter(finding.issue.severity for finding in findings)
    return {severity: counts[severity] for severity in SEVERITY_ORDER}


# ----------------------------------------------------------------------
# Saida
# ----------------------------------------------------------------------


def _emit(out: TextIO, as_json: bool, payload: dict[str, object], lines: Sequence[str]) -> None:
    if as_json:
        lines = [json.dumps({"versao": JSON_VERSION, **payload}, ensure_ascii=False, indent=2)]
    try:
        for line in lines:
            out.write(line + "\n")
        out.flush()
    except OSError as exc:
        # Cano fechado por quem lia: EPIPE, ou EINVAL no Windows.
        if exc.errno not in (errno.EPIPE, errno.EINVAL):
            raise
        _discard(out)


def _discard(out: TextIO) -> None:
    """Manda o resto de `out` para o nada, para o descarregar da saida nao reclamar do cano."""
    with contextlib.suppress(OSError, ValueError):
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, out.fileno())
        os.close(devnull)


def _game_count(analyses: Sequence[SegmentAnalysis]) -> tuple[int, int]:
    with_moves = [analysis for analysis in analyses if analysis.move_count]
    return len(with_moves), sum(analysis.move_count for analysis in with_moves)


# ----------------------------------------------------------------------
# Comandos
# ----------------------------------------------------------------------


def _output_path(args_output: str | None, source: Path, suffix: str) -> Path:
    target = Path(args_output) if args_output else source.with_suffix(suffix)
    if target.resolve() == source.resolve():
        raise CliError(f"A saída não pode ser o próprio arquivo de entrada: {target}")
    return target


def cmd_converter(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    """Texto do livro (ou o reconhecimento do PDF) -> PGN, pelo conversor da janela."""
    from .services.export_service import build_book_pgn, write_pgn
    from .services.parse_worker import build_games_for_export
    from .services.project_service import Project, save_project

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


def _read_standard_input(requested_locale: str, err: TextIO) -> Document:
    """O texto da entrada padrao, lido como um `.txt` seria (mesma deteccao de codificacao)."""
    with tempfile.TemporaryDirectory(prefix="pgn-live-editor-stdin-") as scratch:
        path = Path(scratch) / "entrada.txt"
        path.write_bytes(sys.stdin.buffer.read())
        return read_document(path, requested_locale, err)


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


def _format_for(args: argparse.Namespace, target: Path) -> str:
    if args.formato:
        return str(args.formato)
    chosen = FORMAT_BY_SUFFIX.get(target.suffix.lower())
    if chosen is None:
        raise CliError(f"Não sei o formato de {target.name}: use --formato ({', '.join(FORMATS)}).")
    return chosen


def cmd_exportar(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    """As partidas do texto ou do projeto em PGN, HTML, JSON estrutural ou texto normalizado."""
    from .services.durable_io import write_durable_text
    from .services.export_service import (
        PGN_BACKUPS,
        build_book_pgn,
        build_html,
        build_normalized_text,
        build_structural_json,
        doubtful_readings,
        write_pgn,
    )
    from .services.parse_worker import build_games_for_export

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


def _engine_settings(args: argparse.Namespace) -> EngineSettings:
    """As regulagens salvas pela janela, com o que a linha de comando trocar por cima."""
    from .services.engine_service import load_engine_settings

    saved = load_engine_settings()
    return replace(
        saved,
        path=args.motor_caminho or saved.path,
        movetime_ms=saved.movetime_ms if args.tempo is None else args.tempo,
        depth=saved.depth if args.profundidade is None else args.profundidade,
        threshold_cp=saved.threshold_cp if args.limiar is None else args.limiar,
        include_variations=saved.include_variations and not args.sem_variantes,
    )


def _wanted_games(analyses: Sequence[SegmentAnalysis], numbers: Sequence[int] | None) -> list[SegmentAnalysis]:
    with_moves = [analysis for analysis in analyses if analysis.move_count]
    if not numbers:
        return with_moves
    wanted = set(numbers)
    chosen = [analysis for analysis in with_moves if analysis.segment.index + 1 in wanted]
    missing = sorted(wanted - {analysis.segment.index + 1 for analysis in chosen})
    if missing:
        raise CliError(f"Partida(s) sem lances ou inexistente(s): {', '.join(map(str, missing))}")
    return chosen


def cmd_motor(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    """A varredura do motor da janela: lances que derrubam a avaliacao, partida a partida."""
    from .services.engine_service import EngineSession, EngineUnavailable, scan_game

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


def _ia_provider(args: argparse.Namespace, err: TextIO) -> tuple[AiSettings, Provider]:
    from .services.ai_providers import PROVIDER_LABELS, load_ai_settings, make_provider

    settings = load_ai_settings()
    provider = make_provider(args.provedor or settings.provider, settings, args.modelo or "")
    if provider.cloud and args.acao == "testar":
        label = PROVIDER_LABELS[provider.name]
        print(f"Vai para a nuvem ({label}, modelo {provider.model}): só a pergunta de teste.", file=err, flush=True)
    return settings, provider


def cmd_ia(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    """Testa a conexao com um provedor de IA ou lista os modelos dele."""
    from .services.ai_providers import (
        LOCAL_PROVIDERS,
        PROVIDER_LABELS,
        AiError,
        check_connection,
        save_ai_settings,
    )

    if args.salvar and (args.acao != "testar" or (args.provedor or "ollama") not in LOCAL_PROVIDERS):
        raise CliError("--salvar vale só com `ia testar` e provedor local: a nuvem não vira padrão.")
    payload: dict[str, object] = {"comando": "ia", "acao": args.acao}
    try:
        settings, provider = _ia_provider(args, err)
        payload.update(provedor=provider.name, modelo=provider.model, nuvem=provider.cloud)
        label = f"{PROVIDER_LABELS[provider.name]} ({provider.model})"
        if args.acao == "modelos":
            models = provider.models()
            payload["modelos"] = models
            lines = [*models, f"{len(models)} modelo(s) em {PROVIDER_LABELS[provider.name]}"]
        else:
            answer = check_connection(provider)
            payload["segundos"] = round(answer.seconds, 1)
            lines = [f"{label} respondeu em {answer.seconds:.1f} s: conexão ok"]
            if args.salvar:
                save_ai_settings(replace(settings, provider=provider.name, model=provider.model))
                lines.append(f"{label} gravado como padrão")
    except AiError as exc:
        payload.update(ok=False, erro=str(exc))
        _emit(out, args.json, payload, [])
        print(f"erro: {exc}", file=err)
        return EXIT_PROBLEMS
    payload["ok"] = True
    _emit(out, args.json, payload, lines)
    return EXIT_OK


def _errors_at(document: Document) -> Callable[[str], list[int]]:
    """O inicio de cada erro de uma partida reanalisada sozinha, com a configuracao do documento."""

    def errors_at(text: str) -> list[int]:
        analyses = analyze(replace(document, text=text))
        return [issue.raw_start for analysis in analyses for issue in analysis.ast.issues if issue.severity == "error"]

    return errors_at


def _write_repaired(source: Path, document: Document, target: Path, text: str) -> None:
    """O texto consertado num arquivo novo: projeto se a entrada era projeto, texto se nao."""
    from .services.durable_io import write_durable_text
    from .services.export_service import PGN_BACKUPS
    from .services.project_service import load_project, save_project

    if document.from_project:
        project = load_project(source)
        project.raw_text = text
        save_project(project, target)
    else:
        write_durable_text(target, text, backups=PGN_BACKUPS)


def _proposal_dict(item: Proposal | Rejection, starts: list[int]) -> dict[str, object]:
    from .services.ai_repair import Rejection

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
    from .services.ai_providers import PROVIDER_LABELS, AiError, AiUnavailable, load_ai_settings, make_provider
    from .services.ai_repair import WINDOW_PLIES, Rejection, apply_proposals, ask_repair, judge, repair_sites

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

    from .services.agent_actions import record_decisions
    from .services.dictionary_service import DictionaryService, notation_locales
    from .services.durable_io import write_durable_text
    from .services.export_service import PGN_BACKUPS
    from .services.project_service import load_project, save_project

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
    from .services.agent_actions import plan_actions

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


def load_patterns(path: Path) -> list[HeaderPattern]:
    """Os padroes de cabecalho de um `.json`, ou os gravados num projeto `.plez`."""
    if not path.is_file():
        raise CliError(f"Arquivo de padrão não encontrado: {path}")
    if path.suffix.lower() == ".plez":
        from .services.project_service import header_patterns_of, load_project

        patterns, problems = header_patterns_of(load_project(path).state)
        if problems:
            raise CliError(" ".join(problems))
        if not patterns:
            raise CliError(f"O projeto {path.name} não tem padrão de cabeçalho gravado.")
        return patterns
    try:
        return patterns_from_json(json.loads(path.read_text(encoding="utf-8")))
    except json.JSONDecodeError as exc:
        raise CliError(f"{path}:{exc.lineno}: não é JSON ({exc.msg}).") from exc
    except HeaderPatternError as exc:
        raise CliError(f"{path}: {exc}") from exc


def _patterns(args: argparse.Namespace, *, required: bool) -> list[HeaderPattern]:
    """O padrao do arquivo (`--padrao-cabecalho`) ou o escrito na linha de comando (`--linha`)."""
    path, lines = args.padrao_cabecalho, args.linhas or []
    if path and lines:
        raise CliError("Use --padrao-cabecalho ou --linha/--opcional, não os dois.")
    if path:
        return load_patterns(Path(path))
    if lines:
        try:
            return [HeaderPattern(lines=tuple(PatternLine(text, optional=optional) for text, optional in lines))]
        except HeaderPatternError as exc:
            raise CliError(str(exc)) from exc
    if required:
        raise CliError("Diga o padrão: --padrao-cabecalho ARQUIVO, ou uma --linha por linha do cabeçalho.")
    return []


def _example_range(value: str, total: int) -> tuple[int, int]:
    """`N-M` (ou `N`), contado de 1 e com as duas pontas: o indice da primeira linha e o fim, contados de 0."""
    first, _, last = value.partition("-")
    try:
        start, end = int(first), int(last or first)
    except ValueError as exc:
        raise CliError(f"--exemplo pede as linhas do cabeçalho como N-M: {value!r}") from exc
    if not 1 <= start <= end <= total:
        raise CliError(f"--exemplo {value}: o texto tem {total} linha(s).")
    return start - 1, end


def _suggested_pattern(
    args: argparse.Namespace, text: str, text_lines: list[str], err: TextIO
) -> tuple[HeaderPattern, dict[str, object]]:
    """O padrao sugerido para as linhas de `--exemplo`: pela regra e, com `--ia`, melhorado pela IA."""
    start, end = _example_range(args.exemplo, len(text_lines))
    example = text_lines[start:end]
    rule = suggest_pattern(example)
    lines, from_ai = rule, [False] * len(rule)
    notes: Sequence[str] = ()
    payload: dict[str, object] = {"exemplo": [start + 1, end]}
    if args.ia:
        from .services.ai_header_pattern import MAX_OTHERS, ask_header_pattern, near_miss_headers
        from .services.ai_providers import PROVIDER_LABELS, AiError, load_ai_settings, make_provider

        settings = load_ai_settings()
        provider = make_provider(args.provedor or settings.provider, settings, args.modelo or "")
        others: list[list[str]] = []
        try:
            others = near_miss_headers(text, _rule_pattern(rule), start, len(example))[:MAX_OTHERS]
        except HeaderPatternError:
            pass
        if provider.cloud:
            print(
                f"Vai para a nuvem ({PROVIDER_LABELS[provider.name]}, modelo {provider.model}): as {len(example)} "
                f"linha(s) do exemplo e {len(others)} cabeçalho(s) parecido(s) do livro.",
                file=err,
                flush=True,
            )
        payload.update(provedor=provider.name, modelo=provider.model, nuvem=provider.cloud)
        try:
            result = ask_header_pattern(provider, example, others, rule)
        except AiError as exc:
            payload["erro_ia"] = str(exc)
            print(f"A IA não ajudou: {exc} Fica a sugestão da regra.", file=err, flush=True)
        else:
            lines, from_ai, notes = result.lines, list(result.from_ai), result.notes
            payload["segundos"] = round(result.seconds, 1)
    payload.update(
        linhas=[{"impressa": line.printed.strip(), "padrao": line.text, "opcional": line.optional} for line in lines],
        da_ia=[number for number, ai in enumerate(from_ai, start=1) if ai],
        notas=list(notes),
    )
    try:
        return _rule_pattern(lines), payload
    except HeaderPatternError as exc:
        raise CliError(
            f"A sugestão para --exemplo {args.exemplo} não vale: {exc} Escreva o padrão com --linha."
        ) from exc


def _rule_pattern(lines: Sequence[SuggestedLine]) -> HeaderPattern:
    return HeaderPattern(lines=tuple(PatternLine(line.text, optional=line.optional) for line in lines if line.text))


def _suggestion_lines(suggestion: dict[str, object]) -> list[str]:
    """O padrao sugerido, uma linha por linha impressa, para a pessoa copiar ou corrigir."""
    shown = ["Padrão sugerido:"]
    from_ai = set(cast("list[int]", suggestion.get("da_ia") or []))
    for number, line in enumerate(cast("list[dict[str, object]]", suggestion["linhas"]), start=1):
        mark = " (IA)" if number in from_ai else ""
        optional = " (opcional)" if line["opcional"] else ""
        shown.append(f"  {line['impressa']!s:40}  {line['padrao'] or '(fora do padrão)'}{optional}{mark}")
    shown += [f"  {note}" for note in cast("list[str]", suggestion.get("notas") or [])]
    if suggestion.get("erro_ia"):
        shown.append(f"  A IA não ajudou: {suggestion['erro_ia']}")
    return shown


def cmd_cabecalhos(args: argparse.Namespace, out: TextIO, err: TextIO) -> int:
    """A previa do padrao de cabecalho: os blocos que ele le no livro, e os que quase casaram."""
    from .services.project_service import load_project, save_project

    source = Path(args.entrada)
    document = read_document(source, AUTO_LOCALE, err)
    text_lines = document_lines(document.text)
    suggestion: dict[str, object] | None = None
    if args.exemplo:
        if args.padrao_cabecalho or args.linhas:
            raise CliError("Use --exemplo ou o padrão escrito (--padrao-cabecalho, --linha), não os dois.")
        pattern, suggestion = _suggested_pattern(args, document.text, text_lines, err)
        patterns = [pattern]
    else:
        if args.ia:
            raise CliError("--ia sugere o padrão a partir de um exemplo: diga as linhas dele com --exemplo N-M.")
        patterns = _patterns(args, required=True)
    scan = scan_text(document.text, patterns)

    saved = None
    if args.gravar:
        target = Path(args.gravar)
        if target.suffix.lower() != ".plez" or not target.is_file():
            raise CliError(f"--gravar pede um projeto .plez que já existe: {target}")
        project = load_project(target)
        project.state.header_patterns = [pattern_to_json(pattern) for pattern in patterns]
        saved = save_project(project, target)

    payload: dict[str, object] = {
        "comando": "cabecalhos",
        "entrada": str(source),
        "padroes": [pattern_to_json(pattern) for pattern in patterns],
        "sugestao": suggestion,
        "blocos": [
            {"linha": match.start + 1, "linhas": match.end - match.start, "cabecalhos": match.headers}
            for match in scan.matches
        ],
        "quase": [
            {
                "linha": miss.start + 1,
                "linha_que_falhou": miss.failed_line + 1,
                "linha_do_padrao": miss.pattern_line,
                "texto": text_lines[miss.failed_line] if miss.failed_line < len(text_lines) else "",
            }
            for miss in scan.misses
        ],
        "gravado_em": str(saved) if saved else None,
    }
    lines = _suggestion_lines(suggestion) if suggestion else []
    lines += [f"{source}:{match.start + 1}: {tags_on_one_line(match.headers, ' | ')}" for match in scan.matches]
    for miss in scan.misses:
        shown = text_lines[miss.failed_line].strip() if miss.failed_line < len(text_lines) else ""
        lines.append(f"{source}:{miss.failed_line + 1}: quase: a linha {miss.pattern_line} do padrão não leu «{shown}»")
    lines.append(f"{len(scan.matches)} bloco(s) lido(s) pelo padrão, {len(scan.misses)} quase")
    if saved:
        lines.append(f"Padrão gravado no projeto {saved}")
    _emit(out, args.json, payload, lines)
    return EXIT_OK if scan.matches else EXIT_PROBLEMS


# ----------------------------------------------------------------------
# Argumentos
# ----------------------------------------------------------------------


def _integer_from(minimum: int) -> Callable[[str], int]:
    """Tipo do argparse: inteiro de `minimum` para cima."""

    def parse(value: str) -> int:
        try:
            number = int(value)
        except ValueError:
            number = minimum - 1
        if number < minimum:
            raise argparse.ArgumentTypeError(f"pede um inteiro a partir de {minimum}: {value!r}")
        return number

    return parse


def _locale_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--idioma",
        choices=(AUTO_LOCALE, *LOCALE_CHOICES),
        default=AUTO_LOCALE,
        help="idioma da notação; 'auto' detecta pelo texto (padrão), e o projeto usa o dele",
    )


def _json_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--json", action="store_true", help="um objeto JSON na saída, para outro programa ler")


def _pattern_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--padrao-cabecalho", help="o padrão de cabeçalho do livro: um .json, ou um .plez que já tenha um gravado"
    )
    parser.add_argument(
        "--linha",
        dest="linhas",
        action="append",
        type=lambda text: (text, False),
        help="uma linha do padrão, como '{White} – {Black}'; repita, na ordem da página",
    )
    parser.add_argument(
        "--opcional",
        dest="linhas",
        action="append",
        type=lambda text: (text, True),
        help="uma linha do padrão que pode faltar na página",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog="pgn-live-editor",
        description="Sem comando, abre a janela. Com um comando, trabalha sem janela.",
        epilog="Entrada: .plez (projeto), .pdf, .jsonl (páginas já reconhecidas), ou texto (.txt, .pgn).",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="comando", required=True, metavar="comando")

    converter = commands.add_parser("converter", help="texto ou PDF do livro -> PGN, pelo conversor de livro")
    converter.add_argument("entrada")
    converter.add_argument("-o", "--saida", help="o PGN; padrão: a entrada com .pgn")
    converter.add_argument("--projeto", help="grava também o projeto .plez com o texto convertido")
    converter.add_argument("--titulo", help="título do projeto; padrão: o nome da entrada")
    _pattern_options(converter)
    _locale_option(converter)
    _json_option(converter)

    verificar = commands.add_parser("verificar", help="lista os alertas da análise; sai com 1 se houver erro")
    verificar.add_argument("entrada", help="o arquivo, ou '-' para ler o texto da entrada padrão")
    verificar.add_argument("--so-erros", action="store_true", help="só os alertas de severidade erro")
    verificar.add_argument("--partida", type=int, action="append", help="só esta partida (repita para mais de uma)")
    verificar.add_argument(
        "--sem-cascata", action="store_true", help="sem os alertas que só existem por causa de uma recusa antes"
    )
    _locale_option(verificar)
    _json_option(verificar)

    exportar = commands.add_parser("exportar", help="partidas em PGN, HTML, JSON estrutural ou texto")
    exportar.add_argument("entrada")
    exportar.add_argument("-o", "--saida", help="o arquivo de saída; o formato sai da extensão")
    exportar.add_argument("--formato", choices=FORMATS, help="força o formato, seja qual for a extensão")
    exportar.add_argument("--partida", type=int, action="append", help="só esta partida (repita para mais de uma)")
    _locale_option(exportar)
    _json_option(exportar)

    motor = commands.add_parser("motor", help="confere as partidas com o motor UCI (Stockfish)")
    motor.add_argument("entrada")
    motor.add_argument("--partida", type=int, action="append", help="só esta partida (repita para mais de uma)")
    motor.add_argument("--tempo", type=_integer_from(1), help="milissegundos por posição")
    motor.add_argument("--profundidade", type=_integer_from(0), help="profundidade fixa em vez de tempo")
    motor.add_argument("--limiar", type=_integer_from(1), help="queda mínima, em centipeões, para suspeitar do lance")
    motor.add_argument("--sem-variantes", action="store_true", help="só a linha principal")
    motor.add_argument("--motor", dest="motor_caminho", help="caminho do executável UCI")
    _locale_option(motor)
    _json_option(motor)

    ia = commands.add_parser("ia", help="testa um provedor de IA ou lista os modelos dele")
    ia.add_argument("acao", choices=("testar", "modelos"))
    ia.add_argument(
        "--provedor", choices=PROVIDER_CHOICES, help="padrão: o local gravado (ollama); a nuvem só se escrita aqui"
    )
    ia.add_argument("--modelo", help="o modelo do provedor; padrão: o gravado para ele")
    ia.add_argument("--salvar", action="store_true", help="se o teste passar, grava o provedor local como padrão")
    _json_option(ia)

    consertar = commands.add_parser("consertar", help="a IA propõe a leitura dos lances recusados")
    consertar.add_argument("entrada")
    consertar.add_argument(
        "--provedor", choices=PROVIDER_CHOICES, help="padrão: o local gravado (ollama); a nuvem só se escrita aqui"
    )
    consertar.add_argument("--modelo", help="o modelo do provedor; padrão: o gravado para ele")
    consertar.add_argument("--partida", type=int, action="append", help="só esta partida (repita para mais de uma)")
    consertar.add_argument(
        "--limite", type=_integer_from(0), default=10, help="quantas recusas perguntar, no máximo (padrão 10)"
    )
    consertar.add_argument("--aplicar", action="store_true", help="grava as propostas num arquivo novo (-o)")
    consertar.add_argument("-o", "--saida", help="o arquivo consertado; nunca a própria entrada")
    _locale_option(consertar)
    _json_option(consertar)

    cabecalhos = commands.add_parser(
        "cabecalhos",
        help="mostra os cabeçalhos que um padrão lê no livro, sem converter nada",
        epilog="Exemplo: cabecalhos livro.txt --linha '{Round}' --linha '{White} – {Black}' "
        "--linha '{Event}, {Site} {Date}' --opcional '{Opening} [{ECO}]'",
    )
    cabecalhos.add_argument("entrada")
    _pattern_options(cabecalhos)
    cabecalhos.add_argument(
        "--exemplo", help="as linhas (N-M, contadas de 1) do cabeçalho de uma partida: o padrão é sugerido por elas"
    )
    cabecalhos.add_argument("--ia", action="store_true", help="com --exemplo, a IA melhora a sugestão")
    cabecalhos.add_argument(
        "--provedor", choices=PROVIDER_CHOICES, help="padrão: o local gravado (ollama); a nuvem só se escrita aqui"
    )
    cabecalhos.add_argument("--modelo", help="o modelo do provedor; padrão: o gravado para ele")
    cabecalhos.add_argument("--gravar", help="grava o padrão neste projeto .plez, para a janela usar na conversão")
    _json_option(cabecalhos)

    aplicar = commands.add_parser("aplicar", help="faz as ações de uma lista JSON nos alertas (para agentes)")
    aplicar.add_argument("entrada")
    aplicar.add_argument("-o", "--saida", required=True, help="o arquivo novo; nunca a própria entrada")
    aplicar.add_argument(
        "--acoes", default="-", help="o arquivo com a lista JSON de ações; '-' lê da entrada padrão (padrão)"
    )
    _locale_option(aplicar)
    _json_option(aplicar)
    for command in commands.choices.values():
        command.set_defaults(parser=command)
    return parser


HANDLERS: dict[str, Callable[[argparse.Namespace, TextIO, TextIO], int]] = {
    "converter": cmd_converter,
    "verificar": cmd_verificar,
    "exportar": cmd_exportar,
    "motor": cmd_motor,
    "ia": cmd_ia,
    "consertar": cmd_consertar,
    "cabecalhos": cmd_cabecalhos,
    "aplicar": cmd_aplicar,
}


def is_cli_call(argv: Sequence[str]) -> bool:
    """A linha de comando atende tudo que nao e pedido de janela.

    A janela abre sem argumento ou com um arquivo que existe (arrastado sobre o programa);
    `--worker` e `--diagnostico` sao do `__main__`. Um comando digitado errado sai com erro
    em vez de abrir a janela e prender quem o chamou.
    """
    if not argv or argv[0] == "--worker" or "--diagnostico" in argv:
        return False
    return argv[0] in COMMANDS or argv[0] in HELP_FLAGS or not Path(argv[0]).is_file()


def main(argv: Sequence[str], out: TextIO | None = None, err: TextIO | None = None) -> int:
    from .services.schemas import ProjectFormatError
    from .services.worker_commands import stream_in_utf8

    if out is None:
        stream_in_utf8(sys.stdout)
        out = sys.stdout
    if err is None:
        stream_in_utf8(sys.stderr)
        err = sys.stderr
    arguments = list(argv)
    if arguments[:1] in (["--ajuda"], ["ajuda"]):
        arguments = [*arguments[1:2], "--help"]
    parser = build_parser()
    try:
        args, unknown = parser.parse_known_args(arguments)
        if unknown:
            args.parser.error(f"argumentos não reconhecidos: {' '.join(unknown)}")
    except UsageError as exc:
        exc.parser.print_usage(err)
        print(f"erro: {exc}", file=err)
        command = next((name for name in arguments[:1] if name in COMMANDS), None)
        _emit(out, "--json" in arguments, {"comando": command, "ok": False, "erro": str(exc)}, [])
        return EXIT_USAGE
    except SystemExit as exc:  # `--help` e `--version`
        return int(exc.code or 0)
    try:
        return HANDLERS[args.comando](args, out, err)
    except (CliError, OSError, ProjectFormatError, UnicodeDecodeError) as exc:
        print(f"erro: {exc}", file=err)
        # Com `--json` o erro tambem sai como objeto: quem le a saida nao precisa ler o `stderr`.
        _emit(out, args.json, {"comando": args.comando, "ok": False, "erro": str(exc)}, [])
        return EXIT_USAGE
