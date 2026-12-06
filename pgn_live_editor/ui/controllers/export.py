"""Exportar: a partida, o livro, as partidas uma a uma, os outros formatos e o diagrama (R-601)."""

from __future__ import annotations

from pathlib import Path

import chess
from PyQt6.QtWidgets import QFileDialog, QMessageBox

from ...core.diagram_review import pending_only_for_side
from ...core.diagram_text import rejected_diagram
from ...core.parser import iter_moves
from ...services.diagram_generator import render_diagram_svg, write_png, write_svg
from ...services.durable_io import write_durable_text
from ...services.export_service import (
    build_book_pgn,
    build_html,
    build_normalized_text,
    build_pgn,
    build_structural_json,
    export_audit_text,
    game_file_name,
    validate_pgn_headers,
    write_pgn,
)
from ...services.parse_worker import SegmentAnalysis, build_games_for_export
from .base import Controller

NOTHING_TO_EXPORT = "Não há partida analisada para exportar."


def book_analyses(editor) -> list[SegmentAnalysis]:
    """Todas as partidas do documento, analisadas e com conteudo."""
    return [
        analysis
        for analysis in editor.analyze_whole_book()
        if analysis.ast.moves or analysis.ast.result or analysis.segment.headers
    ]


def book_numbers(analyses: list[SegmentAnalysis]) -> list[int]:
    """O numero que o painel de partidas mostra para cada analise, na ordem delas.

    O numero sai de `GameSegment.index`, que e de onde o painel tira o dele. Toda saida do
    livro contava a lista que recebia -- o laudo, o titulo do HTML, o bloco do texto
    normalizado e o `index` do JSON --, e `book_analyses` deixa de fora o segmento sem
    lance, sem resultado e sem cabecalho: um capitulo de prosa no meio do livro empurrava o
    numero de todas as partidas depois dele, e o laudo falava da "partida 5" quando a pessoa
    tinha de conferir a 6 (C3).

    Vale para a lista que `book_analyses` devolve: `build_games_for_export` filtra pelo
    mesmo criterio, entao as duas listas tem o mesmo tamanho e a mesma ordem. Se algum dia
    deixarem de ter, o `export_service` recusa o desalinho em vez de numerar errado calado.
    """
    return [analysis.segment.index for analysis in analyses]


def confirm_save(window, title: str, text: str) -> bool:
    """Aviso com Salvar/Cancelar; Cancelar e o padrao."""
    choice = QMessageBox.warning(
        window,
        title,
        text,
        QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Cancel,
        QMessageBox.StandardButton.Cancel,
    )
    return choice == QMessageBox.StandardButton.Save


def diagram_preview(records: list[dict]) -> str:
    """Os oito primeiros diagramas por página e índice -- o que cabe numa caixa de aviso."""
    return ", ".join(f"pág. {record.get('page', '?')}/d.{record.get('diagram', '?')}" for record in records[:8])


def exportable(analyses: list[SegmentAnalysis]) -> list[SegmentAnalysis]:
    """As partidas que vão a arquivo: a do diagrama rejeitado na revisão fica de fora (quarentena)."""
    return [analysis for analysis in analyses if not rejected_diagram(dict(analysis.ast.headers))]


class ExportController(Controller):
    """Cada saida pergunta o que falta conferir antes e grava pelo dialogo comum."""

    def _diagrams_reviewed_as(self, state: str) -> list[dict]:
        return [
            record
            for record in self.session.project.state.diagram_records
            if str(record.get("review", "pending")) == state
        ]

    def _pending_diagrams(self) -> list[dict]:
        return self._diagrams_reviewed_as("pending")

    def _rejected_diagrams(self) -> list[dict]:
        return self._diagrams_reviewed_as("rejected")

    def _ignored_diagrams(self) -> list[dict]:
        return self._diagrams_reviewed_as("ignored")

    def confirm_diagram_export(self) -> bool:
        """Avisa dos diagramas que a revisao nao aprovou, contando cada decisao a parte.

        Sao tres coisas diferentes, e o que acontece com cada uma no arquivo tambem: o pendente
        ninguem olhou e o FEN lido vai ao PGN, o ignorado a pessoa tirou da fila sem decidir a
        posicao e o FEN tambem vai, o rejeitado a pessoa olhou e reprovou e a partida dele fica
        fora (quarentena). O bloco continua no texto do editor com a decisao escrita nele; o que
        muda e o arquivo exportado.
        """
        pending = self._pending_diagrams()
        rejected = self._rejected_diagrams()
        ignored = self._ignored_diagrams()
        if not pending and not rejected and not ignored:
            return True

        blocks: list[str] = []
        if pending:
            blocks.append(
                f"Há {len(pending)} posição(ões) de diagrama ainda pendente(s) de revisão.\n\n"
                f"{diagram_preview(pending)}"
            )
            if side_only := sum(map(pending_only_for_side, pending)):
                blocks.append(f"Destas, {side_only} só pelo lado a jogar, que a fila de revisão decide em lote.")
        if rejected:
            blocks.append(
                f"Há {len(rejected)} posição(ões) de diagrama rejeitada(s) na revisão; "
                f"a partida de cada uma fica fora do PGN exportado.\n\n{diagram_preview(rejected)}"
            )
        if ignored:
            blocks.append(
                f"Há {len(ignored)} posição(ões) de diagrama ignorada(s) na revisão; "
                f"o FEN lido vai ao PGN como está.\n\n{diagram_preview(ignored)}"
            )
        blocks.append("Exportar mesmo assim?")
        return confirm_save(self.window, "Diagramas não aprovados", "\n\n".join(blocks))

    def export_pgn(self):
        ast = self.editor.reparse_now()
        # Antes de "não há PGN analisado": o bloco de diagrama nao tem lance, e o motivo de
        # nao haver arquivo e a rejeicao, nao a falta de lances.
        if left_out := rejected_diagram(dict(ast.headers)):
            QMessageBox.information(
                self.window,
                "Exportar PGN",
                f"O diagrama {left_out.label} foi rejeitado na revisão: a posição lida não vai "
                "ao PGN exportado.\n\nConfira a posição na fila de revisão para exportar esta partida.",
            )
            return

        if not ast.moves and not ast.result:
            QMessageBox.information(self.window, "Exportar PGN", "Não há PGN analisado para exportar.")
            return

        pgn_text, report = build_pgn(ast, self.editor.current_start_fen)

        header_problems = validate_pgn_headers(dict(ast.headers), self.editor.current_start_fen)
        if header_problems:
            QMessageBox.warning(
                self.window,
                "Cabeçalhos PGN incoerentes",
                "\n".join(f"- {problem}" for problem in header_problems)
                + "\n\nAjuste os cabeçalhos antes de exportar.",
            )
            return

        if not self.confirm_diagram_export():
            return

        pending = [move for move in iter_moves(ast.moves) if move.needs_review]
        if pending:
            preview = ", ".join(f"{move.san} -> {move.display_san}" for move in pending[:5])
            if not confirm_save(
                self.window,
                "Correções por conferir",
                f"{len(pending)} lance(s) foram corrigidos automaticamente sem certeza e ainda\n"
                f"não foram conferidos:\n\n{preview}\n\n"
                "Exportar assim mesmo?",
            ):
                return

        if not report.ok and not confirm_save(
            self.window,
            "Conferência do PGN",
            f"O PGN gerado não confere com o que foi analisado:\n\n{report.summary()}\n\nSalvar assim mesmo?",
        ):
            return

        def write(output_path: Path) -> None:
            write_pgn(output_path, pgn_text)
            pending_diagrams = len(self._pending_diagrams())
            rejected_diagrams = len(self._rejected_diagrams())
            ignored_diagrams = len(self._ignored_diagrams())
            unapproved = pending_diagrams + rejected_diagrams + ignored_diagrams
            write_durable_text(
                output_path.with_suffix(output_path.suffix + ".report.txt"),
                export_audit_text(
                    report,
                    pending_diagrams=pending_diagrams,
                    rejected_diagrams=rejected_diagrams,
                    ignored_diagrams=ignored_diagrams,
                    policy="exportado após confirmação" if unapproved else "sem pendências",
                ),
            )

        saved = self.save_via_dialog(
            "Exportar PGN",
            f"{self.session.project.display_name}.pgn",
            "Arquivos PGN (*.pgn);;Arquivos de texto (*.txt);;Todos os arquivos (*)",
            write,
            suffix=".pgn",
        )
        if saved is not None:
            self.window.report(f"{report.actual_nodes} lances exportados para {saved}", 6000)

    # ------------------------------------------------------------------
    # Exportacao em lote (fase 4)
    # ------------------------------------------------------------------

    def confirm_book_report(self, report) -> bool:
        if not self.confirm_diagram_export():
            return False
        return report.ok or confirm_save(
            self.window, "Conferência do livro", f"{report.summary()}\n\nSalvar assim mesmo?"
        )

    def export_other_format(self, title: str, suffix: str, builder, file_filter: str):
        """Caminho comum das saidas que nao sao PGN (SPEC 5.5)."""
        # Pelo `book_analyses`, e nao direto pelo `analyze_whole_book`: as partidas que saem
        # sao as mesmas (`build_games_for_export` filtra pelo mesmo criterio), e e a lista de
        # analises que ainda tem o numero de painel de cada uma.
        analyses = book_analyses(self.editor)
        games = build_games_for_export(analyses)
        if not games:
            QMessageBox.information(self.window, title, NOTHING_TO_EXPORT)
            return

        saved = self.save_via_dialog(
            title,
            f"{self.session.project.display_name}{suffix}",
            file_filter,
            lambda path: write_durable_text(path, builder(games, book_numbers(analyses))),
            suffix=suffix,
        )
        if saved is not None:
            self.window.report(f"{len(games)} partida(s) em {saved.name}.")

    def export_structural_json(self):
        self.export_other_format(
            "Exportar análise em .json",
            ".json",
            build_structural_json,
            "Arquivos JSON (*.json);;Todos os arquivos (*)",
        )

    def export_normalized_text(self):
        self.export_other_format(
            "Exportar texto normalizado",
            ".txt",
            build_normalized_text,
            "Arquivos de texto (*.txt);;Todos os arquivos (*)",
        )

    def analyses_to_export(self, title: str):
        """As partidas analisadas do livro; sem nenhuma, avisa e devolve lista vazia."""
        analyses = book_analyses(self.editor)
        if not analyses:
            QMessageBox.information(self.window, title, NOTHING_TO_EXPORT)
        return analyses

    def export_html(self):
        analyses = self.analyses_to_export("Exportar HTML")
        if not analyses:
            return
        saved = self.save_via_dialog(
            "Exportar HTML navegável",
            f"{self.session.project.display_name}.html",
            "Página HTML (*.html);;Todos os arquivos (*)",
            lambda path: write_durable_text(path, build_html(build_games_for_export(analyses), book_numbers(analyses))),
            suffix=".html",
            failure_title="Exportar HTML",
        )
        if saved is not None:
            self.window.report(f"HTML navegável gravado em {saved}", 8000)

    def export_book(self):
        analyses = self.analyses_to_export("Exportar livro")
        if not analyses:
            return

        pgn_text, report = build_book_pgn(build_games_for_export(analyses), numbers=book_numbers(analyses))
        if not pgn_text.strip():
            # So a quarentena esvazia o arquivo: `analyses_to_export` ja barrou o livro sem
            # partida. Gravar um PGN em branco por cima de um bom seria perder os dois.
            QMessageBox.information(
                self.window, "Exportar livro", f"{report.summary()}\n\nNão sobrou partida para o arquivo."
            )
            return
        if not self.confirm_book_report(report):
            return

        saved = self.save_via_dialog(
            "Exportar livro",
            f"{self.session.project.display_name}.pgn",
            "Arquivos PGN (*.pgn);;Todos os arquivos (*)",
            lambda path: write_pgn(path, pgn_text),
            suffix=".pgn",
        )
        if saved is not None:
            self.window.report(f"{report.summary()} Arquivo: {saved}", 8000)

    def export_games_separately(self):
        analyses = self.analyses_to_export("Exportar partidas")
        if not analyses:
            return

        _book_text, report = build_book_pgn(build_games_for_export(analyses), numbers=book_numbers(analyses))
        if not self.confirm_book_report(report):
            return

        directory = QFileDialog.getExistingDirectory(
            self.window, "Pasta de destino", str(self.session.dialog_directory())
        )
        if not directory:
            return

        target_dir = Path(directory)
        written: list[Path] = []
        try:
            for analysis in exportable(analyses):
                pgn_text, _game_report = build_pgn(analysis.ast, analysis.start_fen)
                # O numero do arquivo e o da partida no painel (`GameSegment.index`), e nao a
                # posicao dela nesta lista. A quarentena tira a partida do diagrama rejeitado do
                # meio, e numerando a lista que sobra o `03_` era a partida que o painel mostra
                # como 4: a pessoa abria o arquivo errado para conferir (C3).
                name = game_file_name(
                    analysis.segment.index, analysis.segment.headers, self.session.project.display_name
                )
                write_pgn(target_dir / name, pgn_text)
                written.append(target_dir / name)
        except OSError as exc:
            QMessageBox.critical(self.window, "Exportar partidas", f"Não foi possível gravar os arquivos.\n\n{exc}")
            return

        left_out = f" {len(report.quarantined)} de diagrama rejeitado ficaram fora." if report.quarantined else ""
        self.window.report(f"{len(written)} arquivo(s) gravado(s) em {target_dir}.{left_out}", 8000)

    def export_current_diagram(self):
        chess_panel = self.window.chess_panel
        board = chess_panel.board.copy(stack=False)

        def write(target: Path) -> None:
            svg = render_diagram_svg(
                board,
                arrows=chess_panel.current_annotations().arrows,
                squares=chess_panel.current_annotations().squares,
                orientation=chess.BLACK if chess_panel.board_flipped else chess.WHITE,
                lastmove=chess_panel.current_last_move,
            )
            (write_png if target.suffix.lower() == ".png" else write_svg)(target, svg)

        saved = self.save_via_dialog(
            "Exportar diagrama",
            "diagrama.svg",
            "SVG (*.svg);;PNG (*.png)",
            write,
            suffix=lambda chosen_filter: ".png" if "PNG" in chosen_filter else ".svg",
            failure="Não foi possível exportar o diagrama.",
            errors=(OSError, RuntimeError),
        )
        if saved is not None:
            self.window.report(f"Diagrama exportado para {saved.name}.")
