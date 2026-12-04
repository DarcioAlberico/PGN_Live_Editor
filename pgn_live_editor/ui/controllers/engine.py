"""O motor de xadrez: conferencia sob demanda, fora da thread de interface (fase 5, R-508, R-601)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtWidgets import QFileDialog, QMessageBox

from ...core.issues import ENGINE_ISSUE_CODES
from ...services.engine_service import (
    ENGINE_ENV_VAR,
    ScanFindings,
    discover_engine_path,
    load_engine_settings,
    save_engine_settings,
)


class EngineController(QObject):
    """Os alertas do motor ao lado dos do parser, enquanto valerem para o texto.

    `engine_chosen` leva o executavel escolhido a quem guarda as preferencias.
    """

    engine_chosen = pyqtSignal(str)

    def __init__(self, window, session):
        super().__init__(window)
        self.window = window
        self.session = session
        self.editor = window.editor_panel
        self.scanner = window.engine_scanner
        # Opcional e sob demanda: so roda quando a pessoa pede.
        self.settings = load_engine_settings()
        self._findings: ScanFindings | None = None
        self._pending_segment: tuple[str, int] = ("", 0)

    def apply_preferences(self, preferences) -> None:
        self.settings = replace(
            self.settings,
            path=preferences.engine_path,
            movetime_ms=preferences.engine_movetime_ms,
            threshold_cp=preferences.engine_threshold_cp,
            include_variations=preferences.engine_include_variations,
        )
        save_engine_settings(self.settings)

    # ------------------------------------------------------------------
    # Alertas
    # ------------------------------------------------------------------

    def forget_findings(self) -> None:
        self._findings = None

    def on_locale_changed(self, _locale: str) -> None:
        # Os alertas do motor falavam da leitura antiga dos lances.
        self._findings = None
        self.refresh_issues()

    def on_parsed(self, ast) -> None:
        self.window.issues_panel.set_issues(ast.issues + self._live_issues())

    def refresh_issues(self) -> None:
        self.on_parsed(self.editor.current_ast)

    def _live_issues(self) -> list:
        """Alertas do motor que ainda valem para a partida sob o cursor.

        A varredura custa segundos e a reanalise acontece a cada tecla: sem esta
        conferencia, os alertas do motor ou sumiriam no primeiro caractere ou
        ficariam apontando para o lugar errado.
        """
        findings = self._findings
        segment = self.editor.active_segment()
        if findings is None:
            return []

        body = segment.body if segment else self.editor.document_text()
        if not findings.matches(body):
            # O texto desta partida mudou: a varredura falava de outro texto.
            self._findings = None
            return []

        return findings.shifted_to(segment.raw_offset if segment else 0)

    def ignore(self, issue) -> None:
        """O "Ignorar" de um achado do motor so o tira da lista, sem tocar no texto bruto (R-508)."""
        if issue.code not in ENGINE_ISSUE_CODES:
            return
        # Achado do motor nao e token de OCR: silenciar aqui e so tirar da
        # lista. Mandar o parser tratar o lance como texto destruiria a partida.
        findings = self._findings
        if findings is not None:
            segment = self.editor.active_segment()
            delta = (segment.raw_offset if segment else 0) - findings.raw_offset
            original_start = issue.raw_start - delta
            findings.issues = [
                other
                for other in findings.issues
                if not (other.code == issue.code and other.raw_start == original_start)
            ]
            self.refresh_issues()
        self.window.report(f"Achado do motor sobre '{issue.raw_text}' dispensado.", 4000)

    # ------------------------------------------------------------------
    # Conferencia
    # ------------------------------------------------------------------

    def scan(self):
        if self.scanner.is_running:
            self.window.report("O motor já está conferindo uma partida.")
            return

        if not discover_engine_path(self.settings.path):
            self._offer_setup()
            return

        ast = self.editor.reparse_now()
        if not ast.moves:
            self.window.report("Não há linha principal para o motor conferir.")
            return

        segment = self.editor.active_segment()
        self._pending_segment = (
            segment.body if segment else self.editor.document_text(),
            segment.raw_offset if segment else 0,
        )
        self.window.report(
            "Motor conferindo a linha principal e as variantes..."
            if self.settings.include_variations
            else "Motor conferindo a linha principal...",
            0,
        )
        self.scanner.scan(ast, self.editor.current_start_fen, self.settings)

    def on_scan_finished(self, report):
        body, offset = self._pending_segment
        self._findings = ScanFindings(segment_body=body, raw_offset=offset, issues=list(report.issues))

        live = self._live_issues()
        self.refresh_issues()

        if report.issues and not live:
            self.window.report("O texto mudou durante a conferência; rode o motor de novo.")
            return
        self.window.report(report.summary())

    def on_scan_failed(self, message: str):
        self.window.statusBar().clearMessage()
        QMessageBox.warning(self.window, "Motor de xadrez", message)

    # ------------------------------------------------------------------
    # Escolha do executavel
    # ------------------------------------------------------------------

    def configure_engine(self):
        current = discover_engine_path(self.settings.path)
        file_path, _filter = QFileDialog.getOpenFileName(
            self.window,
            "Executável do motor UCI",
            current or str(self.session.dialog_directory()),
            "Executáveis (*.exe);;Todos os arquivos (*)",
        )
        if not file_path:
            return

        self.settings = replace(self.settings, path=file_path)
        save_engine_settings(self.settings)
        self.engine_chosen.emit(file_path)
        self.window.report(f"Motor de xadrez: {Path(file_path).name}")

    def _offer_setup(self):
        choice = QMessageBox.question(
            self.window,
            "Motor de xadrez",
            "Nenhum motor UCI foi encontrado.\n\n"
            "O motor é opcional. Ele serve para desconfiar de um lance de linha\n"
            "principal que derruba a avaliação sem o livro marcar com '?' -- que\n"
            "quase sempre é erro de leitura, não erro do mestre.\n\n"
            f"Instale o Stockfish no PATH, aponte o caminho em {ENGINE_ENV_VAR},\n"
            "ou escolha o executável agora.",
            QMessageBox.StandardButton.Open | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Open,
        )
        if choice == QMessageBox.StandardButton.Open:
            self.configure_engine()
