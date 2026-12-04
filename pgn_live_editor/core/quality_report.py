"""Validação chess-first de um livro antes da exportação."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

from .parser import GameAST


@dataclass(frozen=True)
class QualityFinding:
    severity: str
    code: str
    message: str
    game: int
    start: int = -1
    end: int = -1


def validate_game(ast: GameAST, game_index: int = 0) -> list[QualityFinding]:
    """Os alertas do parser, um por trecho, sem as cascatas.

    O parser ja da um alerta no trecho de cada lance invalido ou pendente; varrer
    os lances de novo contava cada um duas vezes. Cascata e consequencia de um
    erro anterior, que ja esta no relatorio.
    """
    return [
        QualityFinding(issue.severity, issue.code, issue.message, game_index, issue.raw_start, issue.raw_end)
        for issue in ast.issues
        if not issue.is_cascade
    ]


def validate_book(analyses: Iterable[tuple[int, GameAST]]) -> list[QualityFinding]:
    findings: list[QualityFinding] = []
    for game_index, ast in analyses:
        findings.extend(validate_game(ast, game_index))
    return findings


_SUMMARY_TERMS = (("error", "erro", "erros"), ("warning", "aviso", "avisos"), ("info", "informação", "informações"))


def format_quality_report(findings: list[QualityFinding]) -> str:
    if not findings:
        return "Relatório de qualidade\n\nNenhum problema encontrado."
    counts = Counter(item.severity for item in findings)
    summary = ", ".join(
        f"{counts[severity]} {one if counts[severity] == 1 else many}"
        for severity, one, many in _SUMMARY_TERMS
        if counts[severity]
    )
    lines = ["Relatório de qualidade", "", summary, ""]
    for item in findings:
        lines.append(f"[{item.severity.upper()}] Partida {item.game + 1} · {item.code}: {item.message}")
    return "\n".join(lines)
