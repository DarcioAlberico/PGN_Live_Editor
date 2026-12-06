"""Relatorios de texto: qualidade do livro, comparacao de projetos e diagnostico (R-601)."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox

from ...core.project_diff import compare_projects, format_project_diff
from ...core.quality_report import format_quality_report, validate_book
from ...services.diagnostics import build_diagnostic_report
from ...services.durable_io import write_durable_text
from ...services.project_service import Project, load_project
from .base import Controller
from .export import book_analyses
from .session import PROJECT_FILTER

TEXT_REPORT_FILTER = "Relatório de texto (*.txt);;Todos os arquivos (*)"


class ReportsController(Controller):
    """Cada relatorio aparece numa caixa ou vai para um `.txt` ao lado do projeto."""

    def _save_text_report(self, title: str, slug: str, report: str, *, failure_title: str, saved: str) -> None:
        """Grava um relatorio de texto ao lado do projeto, `<projeto>_<slug>.txt`, e conta onde.

        `saved` e a mensagem da barra de status, com `{path}` no lugar do arquivo gravado.
        """
        path = self.save_via_dialog(
            title,
            f"{self.session.project.display_name}_{slug}.txt",
            TEXT_REPORT_FILTER,
            lambda path: write_durable_text(path, report + "\n"),
            suffix=".txt",
            failure_title=failure_title,
        )
        if path is not None:
            self.window.report(saved.format(path=path), 8000)

    def _quality_findings(self):
        """Os achados do livro, cada um com o numero que o painel de partidas mostra.

        O numero sai de `GameSegment.index`, que e de onde o painel tira o dele.
        Numerando a lista filtrada, um capitulo de prosa sem lance nenhum -- que
        `book_analyses` deixa de fora, e que laudo nenhum cita -- empurrava o
        numero de todas as partidas depois dele: o laudo falava da "Partida 7" e
        a pessoa ia conferir a 8 (C3).
        """
        return validate_book((analysis.segment.index, analysis.ast) for analysis in book_analyses(self.editor))

    def show_quality_report(self):
        findings = self._quality_findings()
        dialog = QMessageBox(self.window)
        dialog.setWindowTitle("Qualidade do livro")
        dialog.setText(format_quality_report(findings))
        dialog.setDetailedText("\n".join(f"{item.code}: {item.message}" for item in findings))
        dialog.exec()

    def save_quality_report(self):
        self._save_text_report(
            "Salvar relatório de qualidade",
            "qualidade",
            format_quality_report(self._quality_findings()),
            failure_title="Relatório de qualidade",
            saved="Relatório de qualidade gravado em {path}",
        )

    def _build_project_comparison(self):
        file_path, _filter = QFileDialog.getOpenFileName(
            self.window, "Comparar com projeto", str(self.session.dialog_directory()), PROJECT_FILTER
        )
        if not file_path:
            return None
        try:
            other = load_project(Path(file_path))
        except (OSError, ValueError) as exc:
            QMessageBox.critical(self.window, "Comparar projetos", f"Não foi possível abrir o projeto.\n\n{exc}")
            return None
        project = self.session.project
        current = Project(
            raw_text=self.editor.document_text(),
            meta=project.meta,
            header_template=project.header_template,
            dictionary=project.dictionary,
            state=project.state,
        )
        return compare_projects(other, current)

    def compare_with_project(self):
        diff = self._build_project_comparison()
        if diff is not None:
            QMessageBox.information(self.window, "Comparar projetos", format_project_diff(diff))

    def save_project_comparison(self):
        diff = self._build_project_comparison()
        if diff is not None:
            self._save_text_report(
                "Salvar comparação de projetos",
                "comparacao",
                format_project_diff(diff),
                failure_title="Comparar projetos",
                saved="Comparação gravada em {path}",
            )

    def _diagnostic_text(self) -> str:
        return build_diagnostic_report(project_path=self.session.project.path, pdf_path=self.window.pdf_panel.path)

    def copy_diagnostic(self):
        QApplication.clipboard().setText(self._diagnostic_text())
        self.window.report("Diagnóstico copiado sem incluir o texto do documento.")

    def save_diagnostic(self):
        saved = self.save_via_dialog(
            "Salvar diagnóstico",
            "pgn-live-editor-diagnostic.txt",
            "Arquivo de texto (*.txt);;Todos os arquivos (*)",
            lambda path: write_durable_text(path, self._diagnostic_text()),
            failure_title="Diagnóstico",
            failure="Não foi possível salvar o diagnóstico.",
        )
        if saved is not None:
            self.window.report(f"Diagnóstico salvo em {saved.name}.")
