"""Reconhecimento do PDF inteiro: o texto e os diagramas de todas as paginas (R-106, R-601)."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtWidgets import QMessageBox

from ...core.diagram_review import upsert_record
from ...services.pdf_document import full_pdf_document
from .base import Controller


class FullPdfController(Controller):
    """Pede o reconhecimento em segundo plano e decide com a pessoa onde o resultado entra."""

    # O PDF do pedido em curso: o resultado e dele, mesmo com outro aberto.
    _source: Path | None = None

    def __init__(self, window, session):
        super().__init__(window, session)
        self.pdf = window.pdf_panel
        self.worker = window.full_pdf_recognition

    def recognize(self):
        pdf_path = self.pdf.path
        if pdf_path is None:
            self.window.report("Abra um PDF antes de reconhecer o documento inteiro.")
            return
        self.pdf.btn_full_recognition.setEnabled(False)
        self.pdf.btn_ocr.setEnabled(False)
        self.pdf.btn_cancel_full_recognition.setVisible(True)
        self.pdf.set_full_progress(0, 1, 0)
        self.window.report("Reconhecendo texto e diagramas do PDF inteiro em segundo plano…")
        start_page, end_page = self.pdf.recognition_range()
        # O resultado pertence a este PDF, mesmo que outro esteja aberto quando chegar.
        self._source = pdf_path
        self.worker.request(pdf_path, start_page=start_page, end_page=end_page)

    def _reset_buttons(self) -> None:
        self.pdf.btn_full_recognition.setEnabled(self.pdf.has_document())
        self.pdf.btn_ocr.setEnabled(self.pdf.has_document())
        self.pdf.btn_cancel_full_recognition.setVisible(False)
        self.pdf.clear_full_progress()

    def cancel(self):
        self.worker.cancel()
        self._reset_buttons()
        self.window.report("Reconhecimento integral cancelado. O resultado parcial não foi aplicado.")

    def on_progress(self, page: int, total: int, diagrams: int):
        self.pdf.set_full_progress(page, total, diagrams)
        self.window.report(
            f"Reconhecendo PDF: página {page}/{total} ({page * 100 // max(1, total)}%) — "
            f"{diagrams} diagrama(s) encontrados até agora…",
            0,
        )

    def on_failed(self, message: str):
        self._reset_buttons()
        QMessageBox.warning(self.window, "Reconhecimento integral indisponível", message)

    def on_recognized(self, pages: list[dict[str, object]]):
        """Resultado do PDF inteiro: pergunta o destino antes de mexer no texto (R-106).

        Antes trocava o documento por `setPlainText`, sem perguntar e apagando o
        Ctrl+Z, mesmo com o usuario editando enquanto o reconhecimento corria
        (U-04). Os registros de diagrama vao para o projeto que receber o texto.
        """
        try:
            self._deliver(pages)
        finally:
            self._reset_buttons()

    def _deliver(self, pages: list[dict[str, object]]) -> None:
        pdf_path = self._source
        text, records, summary = full_pdf_document(pages, pdf_path)
        while True:
            choice = "replace"
            if self.editor.document_text().strip():
                choice = self._ask_destination(len(pages), len(records))
            if choice == "cancel":
                self.window.report("Resultado do PDF inteiro descartado; o texto não foi alterado.")
                return
            # Desistir do "salvar?" volta a pergunta: minutos de OCR nao
            # somem por um Cancelar.
            if choice != "new" or self.session.confirm_discard():
                break
        problem = self._place_text(choice, text, pdf_path)
        state = self.session.project.state
        for record in records:
            upsert_record(state.diagram_records, record)
        if pdf_path is not None:
            state.pdf_path = str(pdf_path)
        self.session.mark_dirty()
        self.window.report(f"{problem} {summary}" if problem else summary)

    def _place_text(self, choice: str, text: str, pdf_path: Path | None) -> str:
        """O texto num projeto novo ou no lugar do atual, com o PDF dele aberto ao lado.

        Devolve o problema ao abrir esse PDF, ou vazio.
        """
        if choice == "new":
            project = self.session.blank_project(title=pdf_path.stem if pdf_path else "")
            # Antes do texto: a primeira analise ja precisa saber de que livro ele e.
            project.state.pdf_path = str(pdf_path) if pdf_path else ""
            self.session.switch_to(project, text=text)
        else:
            self.window.review.forget_origins()
            self.editor.replace_all_text(text)
        if pdf_path is None or self.pdf.path == pdf_path:
            return ""
        problem = self.pdf.open_pdf(pdf_path)
        if problem:
            self.pdf.close_pdf()  # o que ficou aberto nao e o livro deste texto
        return problem

    def _ask_destination(self, page_count: int, diagram_count: int) -> str:
        """'replace' (desfazivel), 'new' (projeto novo) ou 'cancel'."""
        box = QMessageBox(self.window)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("Reconhecimento do PDF concluído")
        box.setText(
            f"O reconhecimento terminou: {page_count} página(s), {diagram_count} diagrama(s).\n\n"
            "O editor já tem texto. Onde colocar o resultado?"
        )
        replace = box.addButton("Substituir o texto (Ctrl+Z desfaz)", QMessageBox.ButtonRole.AcceptRole)
        new = box.addButton("Abrir num projeto novo", QMessageBox.ButtonRole.ActionRole)
        box.addButton("Descartar o resultado", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(new)
        box.exec()
        clicked = box.clickedButton()
        if clicked is replace:
            return "replace"
        if clicked is new:
            return "new"
        return "cancel"
