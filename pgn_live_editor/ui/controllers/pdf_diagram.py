"""O PDF ao lado do texto e a leitura dos diagramas dele (fase 5, R-306, R-505, R-601)."""

from __future__ import annotations

import copy
import hashlib
from dataclasses import dataclass, replace
from pathlib import Path

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QMessageBox

from ...chess_diagram_ocr.provenance import record_fen
from ...chess_diagram_ocr.record_fields import as_bbox, as_int
from ...core.diagram_review import apply_manual_fen, record_key, upsert_record
from ...core.diagram_text import DiagramPlace, diagram_block, place_in_text, sync_reviewed_blocks
from ...core.revision import SpanRef
from ...core.text_ops import OperationResult
from ...services import ocr_warm_up
from ...services.project_service import header_patterns_of
from ..book_import_dialog import BookImportDialog
from ..diagram_queue_dialog import DiagramQueueDialog
from ..position_editor import PositionEditorDialog
from .base import Controller

# Com PDF aberto, a leitura de diagramas e provavel: o OCR esquenta depois de a
# janela assentar (R-405).
OCR_WARM_UP_MS = 3000


@dataclass(frozen=True)
class DiagramDestination:
    """Para onde vai o resultado de uma leitura de diagramas (R-306).

    Guardado no pedido: o resultado chega segundos depois, e o PDF, o projeto
    e o cursor do momento da chegada podem ser outros (U-14).
    """

    project: object
    pdf_path: Path
    page: int
    insert_at: SpanRef
    batch: bool
    clicks: tuple[tuple[float, float], ...] = ()


def point_in_bbox(x: float, y: float, bbox: object, padding: float = 8.0) -> bool:
    """O ponto clicado esta dentro do retangulo gravado. Sem retangulo, nao esta (R-903)."""
    sides = as_bbox(bbox)
    if sides is None:
        return False
    left, top, right, bottom = sides
    return left - padding <= x <= right + padding and top - padding <= y <= bottom + padding


def same_pdf(saved: object, current: Path) -> bool:
    try:
        saved_path = Path(str(saved)).resolve()
        return saved_path == current.resolve() or saved_path.name.lower() == current.name.lower()
    except (OSError, ValueError):
        return False


def file_sha256(path) -> str:
    """O hash do arquivo, ou vazio quando ele nao pode ser lido."""
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return ""


class PdfDiagramController(Controller):
    """O PDF que acompanha o projeto e os diagramas lidos nele, do pedido a revisao."""

    def __init__(self, window, session):
        super().__init__(window, session)
        self.pdf = window.pdf_panel
        self.ocr = window.diagram_ocr
        self._destination: DiagramDestination | None = None
        #: O que a pessoa precisa saber do PDF do projeto aberto, ou vazio.
        self.pdf_notice = ""
        self._warm_up_timer = QTimer(self)
        self._warm_up_timer.setSingleShot(True)
        self._warm_up_timer.setInterval(OCR_WARM_UP_MS)
        self._warm_up_timer.timeout.connect(lambda: ocr_warm_up.warm_up_diagram_ocr())

    @property
    def records(self) -> list[dict]:
        return self.session.project.state.diagram_records

    # ------------------------------------------------------------------
    # O PDF do projeto
    # ------------------------------------------------------------------

    def forget_request(self) -> None:
        """O que estava sendo lido para o projeto anterior nao tem onde cair no novo."""
        self.ocr.cancel()
        self._destination = None

    def restore_pdf(self, project):
        """O PDF que acompanha o trabalho, na pagina em que se parou."""
        self.pdf_notice = self._open_project_pdf(project)
        self.window.report(self.pdf_notice)

    def _open_project_pdf(self, project) -> str:
        target = project.state.pdf_path
        if not target or not Path(target).is_file():
            self.pdf.close_pdf()
            self.pdf.setVisible(False)
            return f"O PDF do projeto não foi encontrado: {target}" if target else ""

        # Abrir o PDF dispara `on_pdf_opened`, que grava o hash atual no projeto:
        # o do ultimo salvamento tem de ser guardado antes.
        saved_hash = project.state.pdf_sha256
        problem = self.pdf.open_pdf(Path(target), project.state.pdf_page)
        if problem:
            self.pdf.close_pdf()  # o que ficou aberto e do projeto anterior
            return problem
        if saved_hash:
            current_hash = file_sha256(target)
            if current_hash and current_hash != saved_hash:
                return "Aviso: o PDF associado foi alterado desde o último salvamento."
        return ""

    def toggle_panel(self):
        self.pdf.setVisible(not self.pdf.isVisible())

    def on_page_changed(self, page: int):
        """A pagina fica guardada no projeto: reabrir volta onde parou."""
        state = self.session.project.state
        if state.pdf_page != page:
            state.pdf_page = page
            self.session.mark_dirty(retitle=False)

    def on_pdf_opened(self, path: str):
        # Uma vez por sessao, e so com o extra instalado -- `warm_up_diagram_ocr` decide.
        self._warm_up_timer.start()
        state = self.session.project.state
        state.pdf_path = path
        state.pdf_sha256 = file_sha256(path)
        self.session.mark_dirty(retitle=False)
        self.pdf.setVisible(True)
        self.session.update_window_title()

    def insert_from_pdf(self, text: str):
        """O trecho escolhido no PDF entra no cursor, como uma colagem normal."""
        self.editor.insert_text_at_cursor(text)
        self.editor.text_edit.setFocus()
        self.window.report(f"{len(text)} caractere(s) vindos do PDF.")

    def convert_from_pdf(self, text: str):
        """A pagina do PDF ja convertida, com a previa antes de entrar."""
        patterns, problems = header_patterns_of(self.session.project.state)
        if problems:
            self.window.report(" ".join(problems))
        dialog = BookImportDialog(
            text, self.window, notation_locale=self.editor.notation_locale, header_patterns=patterns
        )
        if dialog.exec() != BookImportDialog.DialogCode.Accepted:
            return

        converted = dialog.converted_text()
        if converted:
            self.insert_from_pdf(converted)

    # ------------------------------------------------------------------
    # Leitura dos diagramas de uma pagina
    # ------------------------------------------------------------------

    def read_diagrams(self):
        """Le os diagramas da pagina atual e insere posicoes FEN no documento.

        O reconhecimento e deliberadamente explicito: nao altera o texto sem a
        solicitacao do usuario. O adapter mantem o OCR pesado opcional; quando
        indisponivel, a mensagem explica como ativa-lo.
        """
        self._start_reading(batch=True)

    def _start_reading(self, *, batch: bool, click: tuple[float, float] | None = None) -> None:
        pdf_path = self.pdf.path
        if pdf_path is None:
            self.window.report("Abra um PDF antes de ler os diagramas.")
            return
        if self.ocr.busy:
            self.window.report("Os diagramas de uma página já estão sendo lidos; aguarde ou cancele.")
            return

        position = self.editor.cursor_position()
        self._destination = DiagramDestination(
            project=self.session.project,
            pdf_path=pdf_path,
            page=self.pdf.current_page(),
            insert_at=SpanRef(self.editor.document_text(), position, position),
            batch=batch,
            clicks=(click,) if click is not None else (),
        )
        self.pdf.btn_ocr.setEnabled(False)
        self.pdf.btn_cancel_ocr.setVisible(True)
        self.window.report("Lendo diagramas da página em segundo plano…")
        self.ocr.request(pdf_path, self._destination.page)

    def on_diagram_clicked(self, page: int, x: float, y: float):
        """Abre no tabuleiro o diagrama sob o duplo clique."""
        path = self.pdf.path
        if path is None:
            return
        page_records = [
            record
            for record in self.records
            if same_pdf(record.get("pdf_path", ""), path) and as_int(record.get("page")) == page + 1
        ]
        matching = [record for record in page_records if point_in_bbox(x, y, record.get("bbox_pdf"))]
        if matching:
            self.open_record(matching[0])
            return
        # Em paginas com um unico diagrama, o reconhecimento ja persistido e
        # inequivoco. Isso tambem cobre pequenos deslocamentos do viewport Qt.
        if len(page_records) == 1:
            self.open_record(page_records[0])
            return
        destination = self._destination
        if self.ocr.busy and destination is not None:
            # Um pedido novo substituiria a leitura do botao, e o lote sumiria.
            if destination.page == page and destination.pdf_path == path:
                self._destination = replace(destination, clicks=(*destination.clicks, (x, y)))
                self.window.report("O diagrama abre assim que a leitura desta página terminar.")
            else:
                self.window.report("Os diagramas de outra página estão sendo lidos; aguarde.")
            return
        self._start_reading(batch=False, click=(x, y))

    def open_record(self, record: dict[str, object], destination: DiagramDestination | None = None):
        fen = record_fen(record)
        if not fen:
            return
        if str(record.get("review", "pending")) == "pending" or not bool(record.get("is_legal", True)):
            dialog = PositionEditorDialog.for_record(record, self.window)
            if dialog.exec() != PositionEditorDialog.DialogCode.Accepted:
                return
            fen = dialog.reviewed_fen()
            before = dict(record)
            apply_manual_fen(record, fen)
            self.session.mark_dirty(retitle=False)
            self._sync_blocks([(before, record)])
        place = place_in_text(self.editor.document_text(), record)
        self.window.report(self._ensure_block(record, destination, place))
        if place is not None and place.merged:
            # A posicao deste diagrama nao esta escrita em lugar nenhum: ela e a dos lances
            # na marca `{[#]}`. O tabuleiro segue o cursor, e e para la que ele vai -- mostrar
            # a FEN lida aqui seria mostrar o lado a jogar chutado pelo leitor de diagrama.
            self.editor.focus_span(place.start, place.end)
        else:
            self.window.chess_panel.show_fen_position(fen)
        self.window.report(f"Diagrama {record.get('diagram', '')} aberto no tabuleiro.")

    def _ensure_block(
        self, record: dict[str, object], destination: DiagramDestination | None, place: DiagramPlace | None
    ) -> str:
        """O bloco deste diagrama no texto, escrito quando ele ainda nao tem lugar nenhum la.

        A posicao de um diagrama entra no texto so como o bloco dele, com a ancora (`Site` e
        `DiagramOCR`) de que a revisao precisa depois. Na partida sob o cursor ela seria um FEN
        sem dono, numa partida que a pessoa nao pediu para mudar. Com o bloco la -- lido em lote
        ou por um clique antes -- nada muda: `sync_reviewed_blocks` e quem o mantem em dia.

        O diagrama que os lances da partida confirmaram tambem ja tem o lugar dele, a marca
        `{[#]}`: escrever o bloco ali seria cortar em duas a partida que a pessoa edita.
        """
        if place is None:
            self._insert_blocks(destination, diagram_block(record))
            self.session.mark_dirty(retitle=False)
            return f"Diagrama {record.get('diagram', '')} escrito no texto como partida própria."
        if place.merged:
            return f"Diagrama {record.get('diagram', '')}: a própria partida confirma a posição, na marca do texto."
        return ""

    def on_diagrams_read(self, payload):
        page_index, results = payload
        destination, self._destination = self._destination, None
        try:
            if destination is None:
                return
            if not self._destination_holds(destination):
                return
            if not results:
                self.window.report(f"Nenhum diagrama reconhecido na página {page_index + 1}.")
                return
            pdf_path, page_number = str(destination.pdf_path), destination.page + 1
            if destination.batch:
                self._insert_batch(destination, results)
            for x, y in destination.clicks:
                clicked = next((item for item in results if point_in_bbox(x, y, item.bbox_pdf)), None)
                if clicked is None:
                    self.window.report("Nenhum diagrama foi detectado exatamente no ponto clicado.")
                    continue
                records = self.records
                record = clicked.to_record(pdf_path=pdf_path, page=page_number)
                if not destination.batch:
                    upsert_record(records, record)
                # O projeto guarda uma copia: a revisao tem de cair nela, e nao na leitura solta.
                # No lote ela ja esta la, talvez revisada, e a leitura nova a desfaria.
                self.open_record(next(item for item in records if record_key(item) == record_key(record)), destination)
        finally:
            self._reset_buttons()

    def _destination_holds(self, destination: DiagramDestination) -> bool:
        """O projeto e o PDF do pedido ainda estao na tela -- ou o usuario aceita o atual."""
        current = self.pdf.path
        same = current is not None and current.resolve() == destination.pdf_path.resolve()
        if destination.project is self.session.project and same:
            return True
        answer = QMessageBox.question(
            self.window,
            "Diagramas de outro documento",
            f"Os diagramas lidos são da página {destination.page + 1} de {destination.pdf_path.name}, "
            "mas o documento aberto mudou desde o pedido.\n\nInserir mesmo assim no texto atual?",
        )
        if answer != QMessageBox.StandardButton.Yes:
            self.window.report("Diagramas descartados: o documento mudou durante a leitura.")
            return False
        return True

    def _insert_batch(self, destination: DiagramDestination, results) -> None:
        pdf_path, page_number = str(destination.pdf_path), destination.page + 1
        blocks = []
        records = []
        for result in results:
            # A revisao manual e a mesma do duplo clique e da fila: sobre o registro (R-505).
            record = result.to_record(pdf_path=pdf_path, page=page_number)
            if record["review"] == "pending":
                dialog = PositionEditorDialog.for_record(record, self.window)
                if dialog.exec() == PositionEditorDialog.DialogCode.Accepted:
                    apply_manual_fen(record, dialog.reviewed_fen())
            upsert_record(self.records, record)
            records.append(record)
            blocks.append(diagram_block(record))
        self._insert_blocks(destination, "\n".join(blocks))
        self.session.mark_dirty(retitle=False)
        pending = sum(record["review"] == "pending" for record in records)
        suffix = f", {pending} pendente(s) de revisão" if pending else ""
        self.window.report(f"{len(results)} diagrama(s) convertido(s) em FEN{suffix}.")

    def _insert_blocks(self, destination: DiagramDestination | None, blocks: str) -> None:
        """Escreve onde estava o cursor ao pedir -- o usuario pode ter seguido digitando (R-306)."""
        located = destination.insert_at.locate(self.editor.document_text()) if destination is not None else None
        if located is not None:
            self.editor.insert_text_at(located[0], blocks)
        else:
            self.editor.insert_text_at_cursor(blocks)

    def _reset_buttons(self) -> None:
        self.pdf.btn_ocr.setEnabled(self.pdf.has_document())
        self.pdf.btn_cancel_ocr.setVisible(False)

    def cancel_reading(self):
        self.forget_request()
        self._reset_buttons()
        self.window.report("Leitura de diagramas cancelada.")

    def on_reading_failed(self, message: str):
        self._destination = None
        self._reset_buttons()
        QMessageBox.warning(self.window, "OCR de diagramas indisponível", message)

    # ------------------------------------------------------------------
    # Fila de revisao
    # ------------------------------------------------------------------

    def review_queue(self):
        records = self.records
        before = copy.deepcopy(records)
        dialog = DiagramQueueDialog(records, self.window)
        dialog.page_requested_signal.connect(self.pdf.go_to_page)
        dialog.fen_requested_signal.connect(self._apply_diagram_fen)
        dialog.exec()
        # So olhar a fila nao e trabalho a salvar; decidir um diagrama e.
        if records != before:
            self.session.mark_dirty()
            # A fila so muda registros no lugar: o de antes de cada um esta na mesma posicao.
            changed = [(old, new) for old, new in zip(before, records, strict=True) if old != new]
            self.window.report(f"Fila de revisão atualizada. {self._sync_blocks(changed)}".strip())

    def _sync_blocks(self, changes: list[tuple[dict, dict]]) -> str:
        """Leva a revisao dos registros aos blocos que o editor gerou para eles, num Ctrl+Z so.

        Devolve o resumo para a barra de status; os blocos mudados a mao, que ficam como
        estao, sao ditos numa caixa: sem isso o PGN exportado contradiria a revisao calado.

        O diagrama que a propria partida confirmou nao tem bloco -- a posicao dele sai dos
        lances --, e o que se reescreve dele e o comentario da marca; ele e dito a parte, em
        vez de sair da conta. No Hansen eram 104 de 126 diagramas revisados dos quais a barra
        nao dizia uma palavra.
        """
        sync = sync_reviewed_blocks(self.editor.document_text(), changes)
        if sync.edits:
            self.editor.apply_operation(OperationResult(sync.edits))
        if sync.left_alone:
            listed = ", ".join(f"pág. {r.get('page', '?')}/d.{r.get('diagram', '?')}" for r in sync.left_alone[:8])
            more = f" e mais {len(sync.left_alone) - 8}" if len(sync.left_alone) > 8 else ""
            QMessageBox.information(
                self.window,
                "Diagramas mudados no texto",
                f"{len(sync.left_alone)} bloco(s) de diagrama no texto não estão mais como foram gerados "
                f"(FEN, revisão ou comentário mudados à mão) e ficaram como estavam: {listed}{more}.\n\n"
                "A revisão vale no projeto. Confira o FEN desses blocos antes de exportar.",
            )
        parts = [f"{sync.updated} diagrama(s) atualizado(s) no texto."] if sync.updated else []
        if sync.merged:
            parts.append(f"{len(sync.merged)} confirmado(s) pelos lances: ali só há o comentário.")
        return " ".join(parts)

    def _apply_diagram_fen(self, fen: str):
        """Poe a posicao de um diagrama da fila como inicio da partida sob o cursor.

        O bloco do proprio diagrama ja acompanha a revisao (`_sync_blocks`); isto e
        para outra partida que parta da mesma posicao, como a do texto do livro.
        """
        self.window.report(self.editor.action_set_start_fen(fen))
