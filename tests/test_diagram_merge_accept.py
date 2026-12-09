"""O diagrama que os lances da propria partida confirmam sai aceito, e nao pendente.

A juncao da Fase 43 tirava o bloco do texto e punha `{[#]}` depois do lance que leva a
posicao -- a colocacao de pecas da leitura batia **exatamente** com a daquele lance. O
registro, porem, continuava pendente: o diagrama seguia na fila de revisao, a exportacao
seguia avisando dele e o comentario que ficou no texto seguia dizendo "revisão necessária"
ao lado de uma posicao que a partida ja provava.

Agora o registro passa a aceito com a posicao da partida -- colocacao, vez, roque e en
passant daquele lance --, e a origem do lado vira `moves`. O preco esta assumido: a prova e
so da colocacao de pecas, e ela passa por cima do motivo de revisao que o registro tinha
(confianca baixa, orientacao duvidosa, roque inferido, casas reparadas). Decisao de pessoa
e a unica coisa que nao e sobreposta.
"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401
import chess

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication, QFileDialog, QMessageBox  # noqa: E402
from window_driver import convert_book, save_project_as, trigger, type_text  # noqa: E402

from pgn_live_editor.core.book_import import BookImportOptions, convert_book_text  # noqa: E402
from pgn_live_editor.core.diagram_merge import apply_diagram_verdicts  # noqa: E402
from pgn_live_editor.core.diagram_review import pending_records  # noqa: E402
from pgn_live_editor.core.diagram_text import diagram_block, place_in_text  # noqa: E402
from pgn_live_editor.services.project_service import load_project  # noqa: E402
from pgn_live_editor.ui.main_window import MainWindow  # noqa: E402

_app = QApplication.instance() or QApplication([])

OPENING = ("e4", "e5", "Nf3", "Nc6", "Bb5")
#: A posicao depois de `3.Bb5`, como o leitor de diagrama a entrega: a colocacao certa, a vez
#: suposta nas brancas (`side_source` "default") e nenhum roque, que ele nao tem como ler.
AFTER_FIVE = "r1bqkbnr/pppp1ppp/2n5/1B2p3/4P3/5N2/PPPP1PPP/RNBQK2R"

#: Pendente por dois motivos que a leitura mediu: confianca abaixo de `ACCEPT_MIN_CONFIDENCE`
#: e nada no PDF dizendo de quem e a vez. Sao justamente os que a partida passa por cima.
READ = {
    "pdf_path": "C:/livros/exemplo.pdf",
    "page": 7,
    "diagram": 0,
    "fen": f"{AFTER_FIVE} w - - 0 1",
    "placement": AFTER_FIVE,
    "side_to_move": "w",
    "side_source": "default",
    "min_confidence": 0.71,
    "is_legal": True,
    "review": "pending",
    "problems": [],
}


def game_fen() -> str:
    """A posicao da partida depois de `3.Bb5`, que e a que o registro aceito passa a ter."""
    board = chess.Board()
    for move in OPENING:
        board.push_san(move)
    return board.fen()


def page_text(*records: dict) -> str:
    """A pagina como o reconhecimento integral a escreve: os lances e o bloco de cada diagrama."""
    moves = "1.e4 e5 2.Nf3 Nc6 3.Bb5"
    blocks = "".join(diagram_block(record) for record in records)
    return f"{{ PDF página 7 }}\n{moves}\n{blocks}3...a6 4.Ba4 Nf6 1-0\n"


def accepted(text: str, records: list[dict]):
    """Converte o texto de livro e leva o resultado aos registros, como o controlador faz."""
    report = convert_book_text(text, BookImportOptions(locale="en"))
    return apply_diagram_verdicts(report.text, records, report.diagram_verdicts)


class AcceptanceTests(unittest.TestCase):
    def test_the_confirmed_diagram_leaves_the_review_queue(self):
        records = [dict(READ)]

        accept = accepted(page_text(READ), records)

        self.assertEqual("accepted", records[0]["review"])
        self.assertEqual([], pending_records(records))
        self.assertEqual((records[0],), accept.accepted)

    def test_the_accepted_record_gets_the_position_of_the_game(self):
        """A vez, o roque e o en passant vem dos lances; a leitura nao tinha de onde tira-los."""
        records = [dict(READ)]

        accepted(page_text(READ), records)

        self.assertEqual(game_fen(), records[0]["fen"])
        self.assertEqual(AFTER_FIVE, records[0]["placement"])
        self.assertEqual("b", records[0]["side_to_move"])
        self.assertEqual("moves", records[0]["side_source"])

    def test_the_comment_left_in_the_text_stops_asking_for_review(self):
        records = [dict(READ)]

        accept = accepted(page_text(READ), records)

        self.assertIn("3.Bb5 {[#]} { Diagrama OCR 0:", accept.text)
        self.assertNotIn("revisão necessária", accept.text)
        self.assertNotIn("[FEN", accept.text)

    def test_the_double_click_still_finds_the_accepted_diagram_in_the_text(self):
        """A ancora da marca e o comentario, que foi reescrito: sem isso o clique duplicaria o bloco."""
        records = [dict(READ)]

        accept = accepted(page_text(READ), records)
        place = place_in_text(accept.text, records[0])

        self.assertIsNotNone(place)
        assert place is not None
        self.assertTrue(place.merged)

    def test_converting_the_same_page_twice_keeps_the_comment_in_step(self):
        """O texto convertido e sempre mais velho que a decisao: o bloco veio da leitura do PDF.

        Converter, desfazer e converter de novo com outras opcoes e o uso normal do dialogo. Na
        segunda passada o registro ja esta aceito, e o comentario da marca dizia "revisão
        necessária" ao lado da posicao que a primeira passada ja havia confirmado.
        """
        records = [dict(READ)]

        accepted(page_text(READ), records)
        again = accepted(page_text(READ), records)

        self.assertEqual((), again.accepted)
        self.assertEqual((records[0],), again.kept)
        self.assertNotIn("revisão necessária", again.text)

    def test_a_diagram_the_moves_do_not_confirm_stays_pending(self):
        other = {**READ, "fen": "r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w - - 0 1"}
        records = [dict(other)]

        accept = accepted(page_text(other), records)

        self.assertEqual("pending", records[0]["review"])
        self.assertEqual(((), ()), (accept.accepted, accept.kept))
        self.assertIn("revisão necessária", accept.text)

    def test_a_record_the_project_does_not_have_changes_nothing(self):
        """O texto veio de outro projeto: nao ha registro para aceitar, e o texto segue igual."""
        records: list[dict] = []

        accept = accepted(page_text(READ), records)

        self.assertEqual(((), ()), (accept.accepted, accept.kept))
        self.assertIn("revisão necessária", accept.text)

    def test_two_pdfs_with_the_same_page_and_number_keep_their_own_marks(self):
        """A marca de um nao e a do outro, e o comentario e quem as separa (`diagram_text._origin`).

        Sem o nome do PDF nele os dois registros reclamavam o mesmo trecho do texto, e as duas
        reescritas entravam uma em cima da outra: a segunda comia os lances que vinham depois da
        primeira marca.
        """
        twin = {**READ, "pdf_path": "D:/outros/outro.pdf"}
        records = [dict(READ), dict(twin)]

        accept = accepted(page_text(READ) + page_text(twin), records)

        self.assertEqual(["accepted", "accepted"], [record["review"] for record in records])
        self.assertEqual(2, accept.text.count("3...a6 4.Ba4 Nf6 1-0"))
        self.assertNotIn("revisão necessária", accept.text)

    def test_two_records_behind_the_same_header_are_left_alone(self):
        """O mesmo nome de PDF em pastas diferentes: nada no texto diz de qual deles e a marca."""
        twin = {**READ, "pdf_path": "D:/outra/exemplo.pdf"}
        records = [dict(READ), dict(twin)]

        accept = accepted(page_text(READ), records)

        self.assertEqual(["pending", "pending"], [record["review"] for record in records])
        self.assertEqual(((), ()), (accept.accepted, accept.kept))


class HumanDecisionTests(unittest.TestCase):
    """A coincidencia dos lances prova a posicao, nao o que a pessoa quis.

    O texto e sempre o que a leitura do PDF escreveu, com o bloco pendente: a decisao da
    pessoa veio depois dele, e e justamente por isso que o comentario da marca tem de passar
    a dizer o que o registro diz.
    """

    def decided(self, review: str, **changes) -> list[dict]:
        return [{**READ, "review": review, **changes}]

    def test_a_rejected_diagram_stays_rejected(self):
        records = self.decided("rejected")

        accept = accepted(page_text(READ), records)

        self.assertEqual("rejected", records[0]["review"])
        self.assertEqual(f"{AFTER_FIVE} w - - 0 1", records[0]["fen"])
        self.assertEqual("default", records[0]["side_source"])
        self.assertEqual(((), (records[0],)), (accept.accepted, accept.kept))

    def test_the_comment_of_a_rejected_diagram_stops_asking_for_review(self):
        """A pessoa olhou e reprovou: o comentario da marca nao pede o olho dela de novo."""
        accept = accepted(page_text(READ), self.decided("rejected"))

        self.assertIn("3.Bb5 {[#]} { Diagrama OCR 0:", accept.text)
        self.assertNotIn("revisão necessária", accept.text)

    def test_an_ignored_diagram_stays_ignored(self):
        records = self.decided("ignored")

        accepted(page_text(READ), records)

        self.assertEqual("ignored", records[0]["review"])

    def test_a_record_already_accepted_keeps_the_fen_it_had(self):
        """Aceito ja esta fora da fila: trocar a posicao dele seria outra decisao."""
        records = self.decided("accepted", min_confidence=0.99, side_source="text")

        accept = accepted(page_text(READ), records)

        self.assertEqual(f"{AFTER_FIVE} w - - 0 1", records[0]["fen"])
        self.assertEqual("text", records[0]["side_source"])
        self.assertEqual((records[0],), accept.kept)


class WindowCase(unittest.TestCase):
    """A janela com a pagina lida no editor e o registro do diagrama no projeto."""

    def setUp(self):
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            self.window = MainWindow()
        self.addCleanup(self.window.deleteLater)
        self.window.project.state.diagram_records = [dict(READ)]
        self.window.editor_panel.load_document_text(page_text(READ))

    @property
    def records(self) -> list[dict]:
        return self.window.project.state.diagram_records


class WindowTests(WindowCase):
    """O caminho real: Estrutura > Converter texto de livro..., com os registros no projeto."""

    def test_converting_the_book_takes_the_diagram_out_of_the_review_queue(self):
        convert_book(self.window)

        self.assertEqual([], pending_records(self.records))
        self.assertEqual(game_fen(), self.records[0]["fen"])

    def test_the_text_keeps_the_mark_and_drops_the_review_notice(self):
        convert_book(self.window)

        text = self.window.editor_panel.document_text()
        self.assertIn("3.Bb5 {[#]} { Diagrama OCR 0:", text)
        self.assertNotIn("revisão necessária", text)

    def test_the_status_bar_says_how_many_the_moves_confirmed(self):
        convert_book(self.window)

        self.assertIn("1 diagrama(s) confirmado(s) pelos lances e aceito(s)", self.window.statusBar().currentMessage())

    def test_exporting_does_not_warn_about_the_confirmed_diagram(self):
        convert_book(self.window)

        with (
            mock.patch.object(QMessageBox, "warning") as warned,
            mock.patch.object(QFileDialog, "getSaveFileName", return_value=("", "")) as save_dialog,
        ):
            trigger(self.window, "Exportar o livro num arquivo...")

        warned.assert_not_called()
        save_dialog.assert_called_once()


class UndoTests(WindowCase):
    """Um Ctrl+Z desfaz a conversao inteira: o texto dela e o que ela fez aos registros.

    O aceite nao e decisao de pessoa -- e parte do gesto, como o texto convertido
    (`DiagramRecordUndo`). Deixado fora da pilha, ele sobrevivia ao Ctrl+Z: o diagrama nao
    voltava para a fila, a exportacao nao avisava mais dele e o `.plez` salvo depois guardava
    um aceite que a pessoa acabara de desfazer.
    """

    def undone(self) -> None:
        convert_book(self.window)
        self.window.editor_panel.text_edit.undo()

    def test_undoing_gives_the_text_back_in_one_step(self):
        original = self.window.editor_panel.document_text()

        self.undone()

        self.assertEqual(original, self.window.editor_panel.document_text())

    def test_undoing_puts_the_diagram_back_in_the_review_queue(self):
        self.undone()

        self.assertEqual("pending", self.records[0]["review"])
        self.assertEqual([self.records[0]], pending_records(self.records))

    def test_undoing_gives_the_record_the_position_the_reading_had(self):
        """O FEN da partida sai com o aceite: a vez volta a ser a suposta pelo leitor."""
        self.undone()

        self.assertEqual(f"{AFTER_FIVE} w - - 0 1", self.records[0]["fen"])
        self.assertEqual("default", self.records[0]["side_source"])

    def test_exporting_after_the_undo_warns_about_the_pending_diagram_again(self):
        self.undone()

        with (
            mock.patch.object(QMessageBox, "warning", return_value=QMessageBox.StandardButton.No) as warned,
            mock.patch.object(QFileDialog, "getSaveFileName", return_value=("", "")) as save_dialog,
        ):
            trigger(self.window, "Exportar o livro num arquivo...")

        self.assertIn("1 posição(ões) de diagrama ainda pendente(s) de revisão", warned.call_args.args[2])
        save_dialog.assert_not_called()

    def test_the_project_saved_after_the_undo_keeps_the_record_pending(self):
        """O `.plez` e o que sobrevive a sessao, e era nele que o aceite desfeito ficava."""
        self.undone()

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "projeto.plez"
            save_project_as(self.window, path)
            reopened = load_project(path)

        self.assertEqual(["pending"], [str(record["review"]) for record in reopened.state.diagram_records])

    def test_redoing_accepts_the_diagram_again(self):
        self.undone()
        self.window.editor_panel.text_edit.redo()

        self.assertEqual("accepted", self.records[0]["review"])
        self.assertEqual(game_fen(), self.records[0]["fen"])
        self.assertEqual([], pending_records(self.records))

    def test_typing_after_the_undo_takes_the_redo_away_from_the_record_too(self):
        """O Qt corta o topo da pilha dele, e o aceite nao pode voltar por um Ctrl+Y que nao existe."""
        self.undone()
        type_text(self.window, " 1-0")
        self.window.editor_panel.text_edit.redo()

        self.assertEqual("pending", self.records[0]["review"])


if __name__ == "__main__":
    unittest.main()
