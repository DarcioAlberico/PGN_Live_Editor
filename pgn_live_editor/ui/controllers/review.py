"""Revisao: alertas, fila de reconhecimento e dicionario de OCR (SPEC 5.2, R-601)."""

from __future__ import annotations

import hashlib
import time
from bisect import bisect_right
from pathlib import Path

from PyQt6.QtWidgets import QInputDialog, QMessageBox

from ...core.header_patterns import book_name
from ...core.issues import ENGINE_ISSUE_CODES
from ...core.recognition_record import (
    Reading,
    RecognitionRecord,
    ReviewAction,
    build_recognition_records,
    reconcile_with_orphans,
)
from ...core.record_origin import trace_origins
from ...core.review_queue import accept_identical, can_dismiss, can_restore, dismiss, restore
from ...core.revision import SpanRef
from ...core.substitutions import LAYER_PROJECT, SCOPE_TOKEN
from ...core.suspects import book_records, is_partial, readings_of, reconcile_partial, suspects_of
from ...core.text_ops import OperationResult, TextEdit
from ...services.dictionary_service import DictionaryService, notation_locales
from ..dictionary_dialog import DictionaryDialog
from .base import Controller
from .pdf_diagram import same_pdf

# O inventario completo cria um registro por token. Refaze-lo a cada analise num
# livro de milhoes de caracteres trava a interface e consome centenas de MB:
# acima disto, a fila tem so o que pede revisao (`core.suspects`).
MAX_FULL_INVENTORY_CHARS = 500_000


class ReviewController(Controller):
    """As decisoes da pessoa sobre o que o programa leu -- e o que ele aprende com elas."""

    def __init__(self, window, session, dictionary_service):
        super().__init__(window, session)
        self.dictionary_service = dictionary_service
        self.panel = window.review_panel
        # Nome -> endereco dos livros ja vistos: a marca no texto so traz o nome.
        self._known_books: dict[str, str] = {}
        # `False` enquanto um livro grande ainda e lido: os registros guardados
        # podem ser de um texto anterior, e as posicoes deles nao valem.
        self._queue_is_current = True

    @property
    def state(self):
        return self.session.project.state

    # ------------------------------------------------------------------
    # Fila de reconhecimento
    # ------------------------------------------------------------------

    def reconcile(self, analysis) -> None:
        """Leva as decisoes guardadas para os tokens do texto recem-analisado."""
        text = analysis.raw_text
        previous = self.state.recognition_records
        large = len(text) > MAX_FULL_INVENTORY_CHARS
        self._queue_is_current = not large or analysis.is_complete
        if not self._queue_is_current:
            # O resto do livro chega da analise em segundo plano. As decisoes
            # guardadas ficam como estao: e contra elas que a fila vai reconciliar.
            self.panel.show_preparing()
            return
        fresh = self._large_book_records(analysis) if large else self._full_records(analysis)
        if large or is_partial(previous):
            records, orphans = reconcile_partial(fresh, previous, text)
        else:
            records, orphans = reconcile_with_orphans(fresh, previous)
        self.state.recognition_records = self._with_provenance(records, analysis)
        if orphans:
            # O token decidido sumiu do texto: dizer, em vez de perder calado.
            listed = ", ".join(sorted({orphan.raw_text for orphan in orphans}))
            self.window.report(f"{len(orphans)} decisão(ões) de revisão sem o trecho no texto: {listed}")
        self.panel.set_records(self.state.recognition_records)

    @staticmethod
    def _full_records(analysis) -> list[RecognitionRecord]:
        """Um registro por token; o que pede revisao vem dos resumos das partidas ja lidas."""
        readings: dict[int, Reading] = {}
        for segment in analysis.segments:
            digest = analysis.digests.get(segment.index)
            if digest is not None:
                readings.update(readings_of(digest.suspects, segment.raw_offset))
        return build_recognition_records(analysis.raw_text, readings=readings)

    @staticmethod
    def _large_book_records(analysis) -> list[RecognitionRecord]:
        games = [(segment.raw_offset, analysis.digests[segment.index].suspects) for segment in analysis.segments]
        return book_records(games, hashlib.sha256(analysis.raw_text.encode("utf-8")).hexdigest())

    def _with_provenance(self, records: list[RecognitionRecord], analysis) -> list[RecognitionRecord]:
        """A partida, a pagina e o livro de cada registro; o PDF aberto so vale para pagina nova."""
        opened = self.state.pdf_path or None
        previous = self.state.recognition_records
        if is_partial(records):
            previous = suspects_of(previous)
        origins = trace_origins(records, previous, opened)
        address = self._addresses({origin.pdf_path for origin in origins}, opened)
        starts = [segment.start_offset for segment in analysis.segments]
        enriched = []
        for record, (page, book) in zip(records, origins, strict=True):
            game = max(0, bisect_right(starts, record.source.start) - 1) if starts else None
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
        self.panel.reset_filters()
        self.state.recognition_records = [
            record.with_provenance(game=record.game, page=None, pdf_path=None)
            for record in self.state.recognition_records
        ]

    def _decide(self, issue, action: ReviewAction, decision: str = "") -> None:
        """Persist a human decision for the exact token, when it is known."""
        if not self._queue_is_current:
            return  # as posicoes guardadas sao de um texto anterior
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
        _records, changed = accept_identical(self.state.recognition_records, {item.source_id for item in selected})
        if not changed:
            self.window.report("Aceitação em lote cancelada: as propostas não são idênticas.")
            return
        self._edit_text([(item, item.proposal) for item in selected], "Correções idênticas aceitas.")

    def dismiss_records(self, selected: list[RecognitionRecord]):
        records, changed = dismiss(self.state.recognition_records, {item.source_id for item in selected})
        self._store(records, changed)
        if changed:
            self.window.report(f"{changed} item(ns) dispensado(s) da fila; o texto fica como está.")

    def restore_records(self, selected: list[RecognitionRecord]):
        """O caminho de volta do "Dispensar"."""
        restored = {item.source_id for item in selected if can_restore(item)}
        if not restored:
            return
        self.state.recognition_records = restore(self.state.recognition_records, restored)
        self.session.mark_dirty(retitle=False)
        # O item pode ter mudado de estado enquanto estava fora: outra correcao o resolveu, ou
        # agora ele espera por uma recusa anterior. Quem sabe e a analise que esta na tela.
        self.reconcile(self.editor.analysis)
        queued = sum(can_dismiss(record) for record in self.state.recognition_records if record.source_id in restored)
        message = f"{queued} item(ns) devolvido(s) à fila."
        if queued < len(restored):
            message += f" {len(restored) - queued} já não pede(m) revisão."
        self.window.report(message)

    def comment_records(self, selected: list[RecognitionRecord]):
        self._edit_text([(item, "{" + item.raw_text + "}") for item in selected], "Itens transformados em comentário.")

    def _edit_text(self, changes: list[tuple[RecognitionRecord, str]], message: str) -> None:
        """Troca cada item da fila no texto; a decisao **e** o texto novo.

        A edicao reanalisa na hora e a fila volta com as posicoes de agora.
        Regravar os registros de antes punha as posicoes velhas no lugar delas,
        e o gesto seguinte cortava o texto no lugar errado.
        """
        text = self.editor.document_text()
        if any(text[item.source.start : item.source.end] != item.raw_text for item, _new in changes):
            self.editor.reparse_now()
            self.window.report("O texto mudou desde a análise; a fila foi refeita. Escolha o item de novo.")
            return
        edits = [TextEdit(item.source.start, item.source.end, new) for item, new in changes]
        self.editor.apply_operation(OperationResult(edits, message))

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
        if text == issue.raw_text:
            # A descritiva que ja diz o lance com certeza: aceitar e so a decisao (Fase 102).
            self._decide(issue, ReviewAction.ACCEPTED, candidate.san)
            self.window.report(f"'{text}' já diz '{candidate.san}'; o texto fica como está.", 4000)
            return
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
