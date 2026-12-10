"""Reconhecimento do PDF inteiro: o texto e os diagramas de todas as paginas (R-106, R-601)."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtWidgets import QMessageBox

from ...chess_diagram_ocr.record_fields import as_int, as_sequence
from ...core.diagram_review import pending_only_for_side, upsert_record
from ...core.diagram_text import diagram_comment, diagram_header_block, needs_review
from ...core.page_order import page_segments
from .base import Controller


def full_pdf_document(pages: list[dict[str, object]]) -> tuple[str, list[dict[str, object]], str]:
    """O texto, os registros de diagrama e o resumo do reconhecimento do PDF inteiro.

    As paginas chegam do subprocesso pelo `collect_pages`, que entrega de proposito o
    que ele chegou a gravar -- inclusive de uma execucao que morreu no meio. Nenhum
    campo tem tipo garantido aqui, e sao lidos pelos leitores da `record_fields`
    (R-903): uma pagina torta nao pode levar embora a entrega de todas as outras,
    depois de ate uma hora de OCR.

    Cada diagrama entra no **ponto do texto que corresponde a posicao dele na pagina**,
    pelo `text_offset` que o reconhecimento gravou (`core/page_order.py`). No livro o
    diagrama vem antes dos lances que partem dele, e o bloco `[FEN ...]` abre uma partida
    nova: escrito no fim da pagina, ele fazia os lances da pagina N serem lidos a partir
    do diagrama da pagina N-1. Diagrama sem o campo continua indo para o fim da pagina.

    O comentario do diagrama vem **depois** do bloco, e nao na linha de cima dele. O bloco
    abre partida nova, entao tudo o que esta acima dele e movetext da partida anterior: o
    aviso de "revisão necessária" de um diagrama ficava no fim da partida do diagrama
    anterior, descrevendo uma `[FEN]` que nao era a dela. Medido nos quatro livros de teste
    (1.525 diagramas): 1.525 comentarios fora da partida do proprio `[FEN]`, 0 dentro.
    Depois do bloco ele e a primeira coisa do movetext da partida que a `[FEN]` dele abre.
    """
    blocks: list[str] = []
    records: list[dict[str, object]] = []
    pending = 0
    side_only = 0
    for page in pages:
        page_number = as_int(page.get("page"))
        blocks.append(f"{{ PDF página {page_number} }}")
        # O texto cru, e nao o aparado: o `text_offset` do diagrama e um indice nele.
        page_text = str(page.get("text", ""))
        if not page_text.strip():
            if str(page.get("text_method", "")) == "no-text-layer":
                blocks.append("{ OCR de texto necessário nesta página: não há camada de texto no PDF. }")
            elif str(page.get("text_method", "")) == "ocr-failed":
                blocks.append(f"{{ OCR de texto falhou nesta página: {page.get('text_error', '')} }}")
            elif str(page.get("text_method", "")) == "interrupted":
                blocks.append(f"{{ Reconhecimento interrompido aqui: {page.get('ocr_error', '')} }}")
                continue
        page_records = [record for record in as_sequence(page.get("diagrams")) if isinstance(record, dict)]
        for piece, found in page_segments(page_text, page_records):
            if piece:
                blocks.append(piece)
            for record in found:
                records.append(record)
                # A mesma pergunta que escreve `[DiagramOCRReview]` duas linhas abaixo. Com a
                # regra propria daqui o resumo dizia "0 pendente(s)" ao lado de um texto que
                # pedia revisao, em todo registro com estado de revisao desconhecido.
                pending += needs_review(record)
                side_only += needs_review(record) and pending_only_for_side(record)
                blocks.append(diagram_header_block(record))
                blocks.append(diagram_comment(record, problems=False))
        # Depois do texto, como sempre: a pagina sem OCR de diagramas nao tem diagrama
        # nenhum para intercalar, e o aviso e dela inteira.
        ocr_error = str(page.get("ocr_error", "")).strip()
        if ocr_error:
            blocks.append(f"{{ OCR de diagramas indisponível nesta página: {ocr_error} }}")
        blocks.append("")
    failed_pages = sum(bool(str(page.get("ocr_error", "")).strip()) for page in pages)
    # O lado a jogar a parte (Fase 61): e a maior parte das pendencias, e nao pede que se confira
    # a leitura. A soma das duas continua sendo `needs_review`, a pergunta do `[DiagramOCRReview]`.
    reading = pending - side_only
    counts = [f"{reading} pendente(s) de revisão"] if reading else []
    counts += [f"{side_only} só pelo lado a jogar"] if side_only else []
    suffix = "".join(f", {count}" for count in counts)
    failure_suffix = f", {failed_pages} página(s) com falha de OCR" if failed_pages else ""
    summary = f"PDF inteiro carregado: {len(pages)} página(s), {len(records)} diagrama(s){suffix}{failure_suffix}."
    return "\n".join(blocks).strip(), records, summary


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
        text, records, summary = full_pdf_document(pages)
        pdf_path = self._source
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
        if choice == "new":
            project = self.session.blank_project(title=pdf_path.stem if pdf_path else "")
            self.session.switch_to(project, text=text)
        else:
            self.editor.replace_all_text(text)
        if pdf_path is not None and self.pdf.path != pdf_path:
            self.pdf.open_pdf(pdf_path)
        state = self.session.project.state
        for record in records:
            upsert_record(state.diagram_records, record)
        if pdf_path is not None:
            state.pdf_path = str(pdf_path)
        self.session.mark_dirty()
        self.window.report(summary)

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
