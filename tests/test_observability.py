"""Métricas locais: o resumo e o que ele deixou de fora."""

from __future__ import annotations

import json
from pathlib import Path

import _isolation  # noqa: F401

from pgn_live_editor.services.diagnostics import build_diagnostic_report
from pgn_live_editor.services.observability import (
    metrics_path,
    read_metrics,
    read_metrics_with_losses,
    summarize_metrics,
)


def test_metric_summary_is_aggregated_without_document_content():
    summary = summarize_metrics(
        [
            {"operation": "parse", "duration_ms": 10, "characters": 100},
            {"operation": "parse", "duration_ms": 30, "characters": 200},
            {"operation": "export_pgn", "duration_ms": 4},
        ]
    )
    assert summary["parse"] == {"count": 2.0, "average_ms": 20.0, "max_ms": 30.0}
    assert "characters" not in summary["parse"]


def use_own_metrics_dir(monkeypatch, tmp_path: Path) -> Path:
    """Desvia o `metrics.jsonl` para um diretorio so deste teste."""
    monkeypatch.setenv("PGN_LIVE_EDITOR_HOME", str(tmp_path))
    return metrics_path()


def write_lines(path: Path, *lines: str) -> None:
    path.write_text("".join(line + "\n" for line in lines), encoding="utf-8")


def measure(operation: str, duration_ms: float) -> str:
    return json.dumps({"timestamp": 1.0, "operation": operation, "duration_ms": duration_ms})


class TestWhatTheReportLeavesOut:
    """Relatório mais curto sem dizer que encurtou era o R-906.

    O processo morre no meio de um append e a última linha fica truncada. O
    relatório continuava dando média e máximo, agora sobre um pedaço das
    medidas, sem nada dizendo que era um pedaço.
    """

    def test_whole_file_loses_nothing(self, monkeypatch, tmp_path):
        path = use_own_metrics_dir(monkeypatch, tmp_path)
        write_lines(path, measure("abrir_livro", 10), measure("abrir_livro", 30))

        metrics, losses = read_metrics_with_losses()

        assert [item["duration_ms"] for item in metrics] == [10, 30]
        assert losses == []

    def test_no_file_at_all_loses_nothing(self, monkeypatch, tmp_path):
        use_own_metrics_dir(monkeypatch, tmp_path)

        assert read_metrics_with_losses() == ([], [])

    def test_a_truncated_line_is_counted_and_the_good_ones_survive(self, monkeypatch, tmp_path):
        path = use_own_metrics_dir(monkeypatch, tmp_path)
        write_lines(path, measure("abrir_livro", 10), '{"operation": "abrir_liv', measure("abrir_livro", 30))

        metrics, losses = read_metrics_with_losses()

        assert [item["duration_ms"] for item in metrics] == [10, 30]
        assert len(losses) == 1
        assert "1" in losses[0]

    def test_the_report_says_how_many_lines_it_skipped(self, monkeypatch, tmp_path):
        path = use_own_metrics_dir(monkeypatch, tmp_path)
        write_lines(path, measure("abrir_livro", 10), "nao e json", '{"operation": 7}', measure("abrir_livro", 30))

        report = build_diagnostic_report()

        assert "Métricas registradas: 2" in report
        assert "2 linha(s)" in report

    def test_a_whole_file_leaves_no_caveat_in_the_report(self, monkeypatch, tmp_path):
        path = use_own_metrics_dir(monkeypatch, tmp_path)
        write_lines(path, measure("abrir_livro", 10))

        report = build_diagnostic_report()

        assert "Métricas registradas: 1" in report
        assert "linha(s)" not in report

    def test_a_file_that_cannot_be_read_is_named_in_the_report(self, monkeypatch, tmp_path):
        path = use_own_metrics_dir(monkeypatch, tmp_path)
        path.mkdir()  # um diretorio no lugar do arquivo: abrir para ler falha

        metrics, losses = read_metrics_with_losses()

        assert metrics == []
        assert len(losses) == 1
        assert "metrics.jsonl" in losses[0]
        assert "não pôde ser lido" in build_diagnostic_report()

    def test_blank_lines_are_not_a_loss(self, monkeypatch, tmp_path):
        path = use_own_metrics_dir(monkeypatch, tmp_path)
        write_lines(path, measure("abrir_livro", 10), "", "   ")

        metrics, losses = read_metrics_with_losses()

        assert len(metrics) == 1
        assert losses == []

    def test_the_plain_reader_still_answers_with_a_list(self, monkeypatch, tmp_path):
        path = use_own_metrics_dir(monkeypatch, tmp_path)
        write_lines(path, measure("abrir_livro", 10), "nao e json")

        assert [item["operation"] for item in read_metrics()] == ["abrir_livro"]
