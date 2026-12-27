"""A entrada de um comando: ler o arquivo como a janela o le, analisar e situar os alertas."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, TextIO

from ..core.issues import ENGINE_ISSUE_CODES, Issue
from ..core.notation_detect import detect_notation_locale
from ..core.parser import iter_moves
from ..core.substitutions import Dictionary
from .base import ACTION_NAMES, AUTO_LOCALE, DEFAULT_LOCALE, SEVERITY_ORDER, CliError

if TYPE_CHECKING:
    from ..services.parse_worker import SegmentAnalysis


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
    from ..services.pdf_document import full_pdf_document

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
    from ..services.worker_commands import worker_command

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
    from ..services.dictionary_service import DictionaryService
    from ..services.project_service import load_project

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
    from ..services.project_service import import_text_file

    text = import_text_file(path)
    return Document(source=path, text=text, locale=_pick_locale(requested_locale, text))


def _read_standard_input(requested_locale: str, err: TextIO) -> Document:
    """O texto da entrada padrao, lido como um `.txt` seria (mesma deteccao de codificacao)."""
    with tempfile.TemporaryDirectory(prefix="pgn-live-editor-stdin-") as scratch:
        path = Path(scratch) / "entrada.txt"
        path.write_bytes(sys.stdin.buffer.read())
        return read_document(path, requested_locale, err)


def analyze(document: Document) -> list[SegmentAnalysis]:
    """As partidas do texto analisadas com a configuracao do documento."""
    from ..services.parse_worker import ParseConfig, ParsePipeline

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


def _game_count(analyses: Sequence[SegmentAnalysis]) -> tuple[int, int]:
    with_moves = [analysis for analysis in analyses if analysis.move_count]
    return len(with_moves), sum(analysis.move_count for analysis in with_moves)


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
