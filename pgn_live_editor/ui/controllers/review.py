"""Revisao: alertas, fila de reconhecimento e dicionario de OCR (SPEC 5.2, R-601)."""

from __future__ import annotations

import time
from pathlib import Path

from PyQt6.QtWidgets import QInputDialog, QMessageBox

from ...core.header_patterns import book_name
from ...core.issues import ENGINE_ISSUE_CODES
from ...core.recognition_record import (
    RecognitionRecord,
    ReviewAction,
    build_recognition_records,
    reconcile_with_orphans,
)
from ...core.record_origin import trace_origins
from ...core.review_queue import accept_identical, apply_batch_action, reject_rule
from ...core.revision import SpanRef
from ...core.substitutions import LAYER_PROJECT, SCOPE_TOKEN
from ...core.text_ops import OperationResult, TextEdit
from ...services.dictionary_service import DictionaryService, notation_locales
from ..dictionary_dialog import DictionaryDialog
from .base import Controller
from .pdf_diagram import same_pdf

# O inventario e auxiliar para auditoria e cria um dicionario por token.
# Faze-lo automaticamente num livro de milhoes de caracteres trava a interface
# e ainda consome centenas de MB; a analise PGN nao depende dele.
MAX_AUTO_RECOGNITION_CHARS = 500_000


class ReviewController(Controller):
    """As decisoes da pessoa sobre o que o programa leu -- e o que ele aprende com elas."""

    def __init__(self, window, session, dictionary_service):
        super().__init__(window, session)
        self.dictionary_service = dictionary_service
        self.panel = window.review_panel
        # Nome -> endereco dos livros ja vistos: a marca no texto so traz o nome.
        self._known_books: dict[str, str] = {}

    @property
    def state(self):
        return self.session.project.state

    # ------------------------------------------------------------------
    # Fila de reconhecimento
    # ------------------------------------------------------------------

    def reconcile(self, analysis) -> None:
        """Leva as decisoes guardadas para os tokens do texto recem-analisado."""
        if len(analysis.raw_text) > MAX_AUTO_RECOGNITION_CHARS:
            # Registros antigos nao podem ser associados calados ao texto novo.
            # Em livros grandes a fonte de verdade continua sendo o PGN, e o
            # inventario fica vazio ate existir uma acao explicita para gera-lo.
            self.state.recognition_records = []
        else:
            records, orphans = reconcile_with_orphans(
                build_recognition_records(analysis.raw_text), self.state.recognition_records
            )
            self.state.recognition_records = self._with_provenance(records, analysis)
            if orphans:
                # O token decidido sumiu do texto: dizer, em vez de perder calado.
                listed = ", ".join(sorted({orphan.raw_text for orphan in orphans}))
                self.window.report(f"{len(orphans)} decisão(ões) de revisão sem o trecho no texto: {listed}")
        self.panel.set_records(self.state.recognition_records)

    def _with_provenance(self, records: list[RecognitionRecord], analysis) -> list[RecognitionRecord]:
        """A partida, a pagina e o livro de cada registro; o PDF aberto so vale para pagina nova."""
        opened = self.state.pdf_path or None
        origins = trace_origins(records, self.state.recognition_records, opened)
        address = self._addresses({origin.pdf_path for origin in origins}, opened)
        enriched = []
        for record, (page, book) in zip(records, origins, strict=True):
            segment = analysis.segment_at(record.source.start)
            game = segment.index if segment is not None else None
            enriched.append(record.with_provenance(game=game, page=page, pdf_path=address[book]))
        return enriched

    def _addresses(self, books: set[str | None], opened: str | None) -> dict[str | None, str | None]:
        """Onde esta cada livro: o que mudou de pasta, ou de que so se sabe o nome, fica no
        endereco em que foi aberto por ultimo."""
        for book in (*books, opened):
            if book and Path(book).is_file():
                self._known_books[book_name(book).lower()] = book
        address = dict(zip(books, books, strict=True))
        for book in books:
            if book and not Path(book).is_file():
                address[book] = self._known_books.get(book_name(book).lower(), book)
        return address

    def forget_origins(self) -> None:
        """O texto do editor vai dar lugar ao de outro livro: a pagina de mesmo numero nao herda o antigo."""
        self.state.recognition_records = [
            record.with_provenance(game=record.game, page=None, pdf_path=None)
            for record in self.state.recognition_records
        ]

    def _decide(self, issue, action: ReviewAction, decision: str = "") -> None:
        """Persist a human decision for the exact token, when it is known."""
        start, end = int(issue.raw_start), int(issue.raw_end)
        records = self.state.recognition_records
        for index, record in enumerate(records):
            if record.source.start == start and record.source.end == end and record.raw_text == issue.raw_text:
                records[index] = record.decide(action, decision=decision or None, at=time.time())
                self.session.mark_dirty(retitle=False)
                self.panel.set_records(records)
                self.session.update_window_title()
                return

    def show_queue(self):
        tabs = self.window.review_tabs
        tabs.setCurrentWidget(self.panel)
        tabs.setVisible(True)
        self.panel.table.setFocus()

    def focus_record(self, record: RecognitionRecord):
        source = record.source
        if 0 <= source.start < source.end:
            self.editor.focus_span(source.start, source.end)
        if source.page is not None:
            self._show_page(source.pdf_path or self.state.pdf_path, max(0, source.page - 1))

    def _show_page(self, book: str, page: int) -> None:
        """A pagina do livro do item; com outro PDF aberto, abre o livro certo."""
        pdf = self.window.pdf_panel
        if book and not self._is_open(Path(book)):
            problem = self._open_book(Path(book), page)
            if problem:
                self.window.report(problem)
        elif pdf.has_document():
            pdf.go_to_page(page)
            pdf.setVisible(True)

    def _is_open(self, book: Path) -> bool:
        current = self.window.pdf_panel.path
        if current is None:
            return False
        if book.is_file():
            return book.resolve() == current.resolve()
        return same_pdf(book, current)  # o livro mudou de pasta: vale o nome

    def _open_book(self, book: Path, page: int) -> str:
        """Abre o livro e devolve o problema, ou vazio. Livro que sumiu nao fecha o PDF aberto."""
        pdf = self.window.pdf_panel
        if not book.is_file():
            return f"O item é de {book.name}, que não foi encontrado."
        if pdf.is_reading_range:
            return f"O item é de {book.name}; termine ou cancele a leitura do intervalo para abri-lo."
        return pdf.open_pdf(book, page)

    def _store(self, records: list[RecognitionRecord], changed: int) -> None:
        self.state.recognition_records = records
        if changed:
            self.session.mark_dirty(retitle=False)
            self.panel.set_records(records)

    def accept_records(self, selected: list[RecognitionRecord]):
        records, changed = accept_identical(self.state.recognition_records, {item.source_id for item in selected})
        if not changed:
            self.window.report("Aceitação em lote cancelada: as propostas não são idênticas.")
            return
        spans = [item for item in selected if item.source.end > item.source.start]
        edits = [TextEdit(item.source.start, item.source.end, item.proposal) for item in spans]
        self.editor.apply_operation(OperationResult(edits, "Correções idênticas aceitas."))
        self._store(records, changed)

    def reject_rule(self, rule_id: str):
        records, changed = reject_rule(self.state.recognition_records, rule_id)
        self._store(records, changed)
        if changed:
            self.window.report(f"{changed} proposta(s) da regra '{rule_id}' rejeitada(s).")

    def comment_records(self, selected: list[RecognitionRecord]):
        ids = {item.source_id for item in selected}
        records, changed = apply_batch_action(self.state.recognition_records, ids, ReviewAction.COMMENTED)
        text = self.editor.document_text()
        spans = [(item.source.start, item.source.end) for item in selected if 0 <= item.source.start < item.source.end]
        if spans:
            edits = [TextEdit(start, end, "{" + text[start:end] + "}") for start, end in spans]
            self.editor.apply_operation(OperationResult(edits, "Itens transformados em comentário."))
        self._store(records, changed)

    # ------------------------------------------------------------------
    # Alertas
    # ------------------------------------------------------------------

    def _issue_ref(self, issue) -> SpanRef:
        # O painel de alertas mostra os alertas da analise que esta no editor.
        return self.editor.span_ref(issue.raw_start, issue.raw_end)

    def _report_changed_span(self, issue) -> None:
        self.editor.reparse_now()
        self.window.report(f"O trecho '{issue.raw_text}' mudou desde a análise; confira o alerta de novo.")

    def accept_issue(self, issue):
        """Grava a correcao no texto bruto -- o alerta some porque a causa sumiu."""
        candidate = issue.best_candidate
        if not candidate:
            return
        text = candidate.replacement or candidate.san
        if not self.editor.replace_ref(self._issue_ref(issue), text):
            self._report_changed_span(issue)
            return
        self._decide(issue, ReviewAction.ACCEPTED, candidate.san)
        self.window.report(f"'{issue.raw_text}' substituído por '{text}'.", 4000)
        if candidate.replacement is None:
            # Inserir um lance que faltava nao e correcao de OCR: nada a aprender.
            self._count_acceptance(issue, candidate)

    def comment_issue(self, issue):
        if not self.editor.wrap_ref_as_comment(self._issue_ref(issue)):
            self._report_changed_span(issue)
            return
        self._decide(issue, ReviewAction.COMMENTED)
        self.window.report(f"'{issue.raw_text}' virou comentário.", 4000)

    def ignore_issue(self, issue):
        if issue.code in ENGINE_ISSUE_CODES:
            return  # o motor cuida dos achados dele (`EngineController.ignore`)

        token = issue.raw_text
        if not token or token in self.state.ignored_issue_tokens:
            return
        self._decide(issue, ReviewAction.IGNORED)
        self.state.ignored_issue_tokens.append(token)
        # Vale mesmo sem registro de reconhecimento (livros grandes nao os tem).
        self.session.mark_dirty()
        self.editor.set_ignored_tokens(self.state.ignored_issue_tokens)
        self.window.report(f"'{token}' passa a ser tratado como texto neste projeto.", 5000)

    def stop_ignoring_token(self):
        """O caminho de volta do "Ignorar": o trecho escolhido volta a ser analisado."""
        tokens = self.state.ignored_issue_tokens
        if not tokens:
            QMessageBox.information(self.window, "Textos ignorados", "Nenhum trecho está sendo ignorado neste projeto.")
            return
        token, chosen = QInputDialog.getItem(
            self.window, "Textos ignorados", "Voltar a analisar como lance:", tokens, 0, False
        )
        if not chosen or token not in tokens:
            return
        tokens.remove(token)
        self.session.mark_dirty()
        self.editor.set_ignored_tokens(tokens)
        self.window.report(f"'{token}' volta a ser analisado neste projeto.", 5000)

    # ------------------------------------------------------------------
    # Dicionario de OCR
    # ------------------------------------------------------------------

    def learn_issue(self, issue):
        candidate = issue.best_candidate
        if not candidate or not issue.raw_text:
            return
        self._learn(issue.raw_text, candidate.san, locales=(issue.locale,))
        self.window.report(
            f"Dicionário do projeto: '{issue.raw_text}' -> '{candidate.san}'. Salve o projeto para guardar.",
            6000,
        )

    def _learn(self, pattern: str, replacement: str, layer: str = LAYER_PROJECT, *, locales: tuple[str, ...]):
        self.dictionary_service.learn(pattern, replacement, SCOPE_TOKEN, layer, locales=locales)
        self.session.project.dictionary = self.dictionary_service.project
        self.editor.set_dictionary(self.dictionary_service.merged())
        self.session.mark_dirty()

    def edit_dictionary(self):
        """Editor das tres camadas, com o alcance de cada regra no texto atual."""
        project_before = self.dictionary_service.project
        merged_before = self.dictionary_service.merged()
        locales = notation_locales(self.editor.notation_locale, self.editor.main_line_locale)
        dialog = DictionaryDialog(self.dictionary_service, self.editor.document_text(), self.window, locales=locales)
        dialog.exec()

        # Abrir e fechar sem mudar nada nao reanalisa nem pede para salvar. O
        # meu dicionario (global) muda a analise, mas nao o projeto.
        if self.dictionary_service.merged() != merged_before:
            self.editor.set_dictionary(self.dictionary_service.merged())
        if self.dictionary_service.project != project_before:
            self.session.project.dictionary = self.dictionary_service.project
            self.session.mark_dirty()

    def _count_acceptance(self, issue, candidate):
        """Tres aceitacoes da mesma correcao e o scanner, nao acaso (SPEC 5.2)."""
        if not issue.raw_text or not candidate:
            return

        times = DictionaryService.register_acceptance(self.state.accepted_corrections, issue.raw_text, candidate.san)
        self.session.mark_dirty(retitle=False)
        if not DictionaryService.should_offer_to_learn(times):
            return

        choice = QMessageBox.question(
            self.window,
            "Aprender esta correção",
            f"Você já aceitou '{issue.raw_text}' -> '{candidate.san}' {times} vezes.\n\n"
            "Gravar no dicionário para o programa passar a fazer isso sozinho?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if choice == QMessageBox.StandardButton.Yes:
            self._learn(issue.raw_text, candidate.san, locales=(issue.locale,))
