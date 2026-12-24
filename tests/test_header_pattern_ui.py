"""O dialogo que ensina o padrao de cabecalho pela selecao (Fase 82, etapa 2).

Roda sem tela, como o resto dos testes de interface. Nomes inventados. O que se
confere e o que a pessoa ve: a sugestao ao lado de cada linha impressa, a coluna
que diz o que cada linha do padrao le, a previa no livro inteiro, e o padrao que
o projeto guarda e a conversao usa.
"""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import _isolation  # noqa: F401

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication  # noqa: E402
from window_driver import convert_book, save_project_as, trigger  # noqa: E402

from pgn_live_editor.core.header_patterns import (  # noqa: E402
    HeaderPattern,
    PatternLine,
    SuggestedLine,
    pattern_from_json,
    suggest_pattern,
)
from pgn_live_editor.services.ai_header_pattern import AiPatternSuggestion  # noqa: E402
from pgn_live_editor.services.ai_providers import AiAnswer, AiError  # noqa: E402
from pgn_live_editor.services.project_service import load_project  # noqa: E402
from pgn_live_editor.ui.controllers import edit_commands  # noqa: E402
from pgn_live_editor.ui.header_pattern_dialog import (  # noqa: E402
    COL_OPTIONAL,
    COL_READS,
    MODE_REPLACE,
    HeaderPatternDialog,
)
from pgn_live_editor.ui.main_window import MainWindow  # noqa: E402

_app = QApplication.instance() or QApplication([])

EXAMPLE = ["12", "Ferraz,G – Quintela,A", "Torneio Inventado, Lisboa 1985 (16)", "Defesa Siciliana [B44]"]

BOOK = "\n".join(
    [
        "Capitulo 3",
        "",
        *EXAMPLE,
        "1.e4 c5 2.Nf3 e6 3.d4 cxd4 1-0",
        "",
        "13",
        "Quintela,A – Ferraz,G",
        "Torneio Inventado, Lisboa 1985 (17)",
        "1.d4 Nf6 2.c4 e6 1/2-1/2",
        "",
        "14",
        "Ferraz,G – Quintela,A",
        "Lisboa 1986",
        "1.c4 e5 1-0",
    ]
)
#: A linha do documento onde o exemplo comeca.
EXAMPLE_START = 2

ACTION = "Ensinar padrão de cabeçalho pela seleção..."


def dialog_for(lines=EXAMPLE, existing=()) -> HeaderPatternDialog:
    return HeaderPatternDialog(lines, BOOK, existing, example_start=EXAMPLE_START)


class DialogTests(unittest.TestCase):
    def setUp(self):
        self.dialog = dialog_for()
        self.addCleanup(self.dialog.deleteLater)

    def test_each_printed_line_comes_with_the_suggested_pattern(self):
        self.assertEqual(
            [
                ("12", "{Round}", False),
                ("Ferraz,G – Quintela,A", "{White} – {Black}", False),
                ("Torneio Inventado, Lisboa 1985 (16)", "{Event}, {Site} {Date} ({_})", False),
                ("Defesa Siciliana [B44]", "{Opening} [{ECO}]", True),
            ],
            self.dialog.rows(),
        )

    def test_the_reads_column_says_what_each_line_reads(self):
        reads = self.dialog.table.item(1, COL_READS)
        self.assertEqual("White=Ferraz,G · Black=Quintela,A", reads.text())

    def test_the_preview_counts_the_whole_book_and_lists_the_near_miss(self):
        summary = self.dialog.lbl_summary.text()
        self.assertIn("2 bloco(s) lido(s), 1 quase", summary)
        self.assertIn("O exemplo selecionado é lido.", summary)
        items = [self.dialog.list_preview.item(row).text() for row in range(self.dialog.list_preview.count())]
        self.assertTrue(items[0].startswith("linha 3: Event=Torneio Inventado"))
        self.assertIn("linha 16: quase — a linha 3 do padrão não leu «Lisboa 1986»", items)

    def test_editing_a_line_updates_the_preview(self):
        self.dialog.set_line(2, "{Site} {Date}")
        self.dialog.refresh()

        self.assertEqual("não lê esta linha", self.dialog.table.item(2, COL_READS).text())
        self.assertIn("1 bloco(s) lido(s)", self.dialog.lbl_summary.text())
        self.assertIn("O padrão não lê o exemplo selecionado.", self.dialog.lbl_summary.text())

    def test_a_bad_line_says_why_and_blocks_saving(self):
        self.dialog.set_line(1, "{Branco Preto}")
        self.dialog.refresh()

        self.assertIn("não é nome de tag", self.dialog.table.item(1, COL_READS).text())
        self.assertIn("Corrija a linha 2 do padrão", self.dialog.lbl_error.text())
        self.assertFalse(self.dialog.ok_button.isEnabled())
        self.assertEqual([], self.dialog.patterns_to_save())
        # A previa segue com o resto do padrao, para a pessoa ver o efeito enquanto corrige.
        self.assertIn("bloco(s) lido(s)", self.dialog.lbl_summary.text())

        self.dialog.set_line(0, "")
        self.dialog.set_line(1, "")
        self.dialog.set_line(2, "")
        self.dialog.set_line(3, "")
        self.dialog.refresh()
        self.assertFalse(self.dialog.ok_button.isEnabled())
        self.assertIn("nenhuma linha", self.dialog.lbl_error.text())

    def test_the_first_line_cannot_be_optional(self):
        self.dialog.table.item(0, COL_OPTIONAL).setCheckState(self.dialog.table.item(3, COL_OPTIONAL).checkState())
        self.dialog.refresh()

        self.assertIn("primeira linha", self.dialog.lbl_error.text())
        self.assertFalse(self.dialog.ok_button.isEnabled())

    def test_a_blank_pattern_line_stays_out_of_the_pattern(self):
        self.dialog.set_line(3, "")
        self.dialog.refresh()

        self.assertEqual("fora do padrão", self.dialog.table.item(3, COL_READS).text())
        self.assertEqual(3, len(self.dialog.pattern().lines))

    def test_the_example_is_read_from_the_line_where_the_pattern_starts(self):
        dialog = HeaderPatternDialog(BOOK.split("\n")[1:6], BOOK, example_start=1)  # com a linha em branco de cima
        self.addCleanup(dialog.deleteLater)
        self.assertEqual(1, dialog.pattern_row())
        self.assertIn("O exemplo selecionado é lido.", dialog.lbl_summary.text())

        # A linha que a pessoa esvazia tambem sai do padrao: o exemplo passa a comecar na de baixo.
        dialog.set_line(1, "")
        dialog.refresh()
        self.assertEqual(2, dialog.pattern_row())
        self.assertIn("O exemplo selecionado é lido.", dialog.lbl_summary.text())

        dialog.set_line(2, "Jogo {Round}")
        dialog.refresh()
        self.assertIn("O padrão não lê o exemplo selecionado.", dialog.lbl_summary.text())

    def test_the_name_goes_into_the_pattern(self):
        self.dialog.txt_name.setText("Livro X")
        self.dialog.refresh()
        self.assertEqual("Livro X", self.dialog.pattern().name)

    def test_double_click_asks_the_editor_for_the_line(self):
        requested: list[int] = []
        self.dialog.line_requested.connect(requested.append)

        self.dialog.list_preview.itemDoubleClicked.emit(self.dialog.list_preview.item(0))

        self.assertEqual([EXAMPLE_START], requested)


class ExistingPatternTests(unittest.TestCase):
    OTHER = HeaderPattern(
        lines=(PatternLine("{Round}"), PatternLine("{White} – {Black}"), PatternLine("{Site} {Date}"))
    )

    def test_the_new_pattern_is_added_to_the_project_ones_and_the_preview_uses_both(self):
        dialog = dialog_for(existing=[self.OTHER])
        self.addCleanup(dialog.deleteLater)

        self.assertEqual(2, len(dialog.patterns_to_save()))
        self.assertIn("3 bloco(s) lido(s), 0 quase", dialog.lbl_summary.text())

    def test_or_it_replaces_them(self):
        dialog = dialog_for(existing=[self.OTHER])
        self.addCleanup(dialog.deleteLater)

        dialog.cmb_mode.setCurrentIndex(dialog.cmb_mode.findData(MODE_REPLACE))
        dialog.refresh()

        self.assertEqual([dialog.pattern()], dialog.patterns_to_save())

    def test_without_project_patterns_there_is_no_choice_to_make(self):
        dialog = dialog_for()
        self.addCleanup(dialog.deleteLater)
        self.assertFalse(dialog.cmb_mode.isVisibleTo(dialog))


class WindowTests(unittest.TestCase):
    def setUp(self):
        self.window = MainWindow()
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.editor_panel.shutdown)
        self.messages: list[str] = []
        self.window.statusBar().messageChanged.connect(lambda message: message and self.messages.append(message))
        self.window.editor_panel.load_document_text(BOOK)
        self._dir = tempfile.TemporaryDirectory(prefix="pgn-pattern-ui-")
        self.addCleanup(self._dir.cleanup)

    def select(self, start: int, end: int) -> None:
        edit = self.window.editor_panel.text_edit
        cursor = edit.textCursor()
        cursor.setPosition(start)
        cursor.setPosition(end, cursor.MoveMode.KeepAnchor)
        edit.setTextCursor(cursor)

    def select_example(self) -> None:
        start = BOOK.index("12\n")
        self.select(start + 1, BOOK.index("[B44]") + 2)  # a selecao nao precisa pegar as linhas inteiras

    def saved_patterns(self) -> list[HeaderPattern]:
        path = Path(self._dir.name) / "livro.plez"
        save_project_as(self.window, path)
        return [pattern_from_json(payload) for payload in load_project(path).state.header_patterns]

    def test_the_menu_and_the_right_click_offer_the_command(self):
        actions = [action.text() for action in self.window.editor_panel.text_edit.context_actions]
        self.assertIn(ACTION, actions)

    def test_without_a_selection_it_asks_for_one(self):
        with mock.patch.object(HeaderPatternDialog, "exec") as exec_:
            trigger(self.window, ACTION)
        exec_.assert_not_called()
        self.assertTrue(any("Selecione no editor" in message for message in self.messages))

    def test_the_dialog_gets_the_whole_selected_lines(self):
        seen: list[list[str]] = []

        def capture(dialog):
            seen.append([printed for printed, _text, _optional in dialog.rows()])
            return HeaderPatternDialog.DialogCode.Rejected

        self.select_example()
        with mock.patch.object(HeaderPatternDialog, "exec", new=capture):
            trigger(self.window, ACTION)

        self.assertEqual([EXAMPLE], seen)

    def test_a_selection_that_starts_with_symbols_opens_the_dialog(self):
        seen: list[list[tuple[str, str, bool]]] = []

        def capture(dialog):
            seen.append(dialog.rows())
            return HeaderPatternDialog.DialogCode.Rejected

        self.window.editor_panel.load_document_text("***\nFerraz,G – Quintela,A\n1.e4 e5 1-0")
        self.select(0, len("***\nFerraz"))
        with mock.patch.object(HeaderPatternDialog, "exec", new=capture):
            trigger(self.window, ACTION)

        self.assertEqual([[("***", "", False), ("Ferraz,G – Quintela,A", "{White} – {Black}", False)]], seen)

    def test_cancel_leaves_the_project_alone(self):
        self.select_example()
        with mock.patch.object(HeaderPatternDialog, "exec", return_value=HeaderPatternDialog.DialogCode.Rejected):
            trigger(self.window, ACTION)

        self.assertEqual([], self.saved_patterns())

    def test_saved_pattern_goes_to_the_project_and_the_conversion_uses_it(self):
        self.select_example()
        with mock.patch.object(HeaderPatternDialog, "exec", return_value=HeaderPatternDialog.DialogCode.Accepted):
            trigger(self.window, ACTION)

        self.assertTrue(self.window.is_dirty())
        self.assertTrue(any("Padrão de cabeçalho gravado no projeto" in message for message in self.messages))
        patterns = self.saved_patterns()
        self.assertEqual(4, len(patterns[0].lines))

        self.select(0, 0)
        convert_book(self.window)
        text = self.window.editor_panel.document_text()
        self.assertIn('[White "Ferraz,G"]', text)
        self.assertIn('[Round "13"]', text)
        self.assertIn('[Opening "Defesa Siciliana"]', text)

    def test_saving_turns_the_selected_block_into_its_header(self):
        self.select_example()
        with mock.patch.object(HeaderPatternDialog, "exec", return_value=HeaderPatternDialog.DialogCode.Accepted):
            trigger(self.window, ACTION)

        text = self.window.editor_panel.document_text()
        header = [
            '[Event "Torneio Inventado"]',
            '[Site "Lisboa"]',
            '[Date "1985.??.??"]',
            '[Round "12"]',
            '[White "Ferraz,G"]',
            '[Black "Quintela,A"]',
            '[Opening "Defesa Siciliana"]',
            '[ECO "B44"]',
            "",
        ]
        self.assertEqual(BOOK.replace("\n".join(EXAMPLE), "\n".join(header)), text)
        self.assertTrue(any("virou cabeçalho (8 tags)" in message for message in self.messages))

        self.window.editor_panel.text_edit.undo()
        self.assertEqual(BOOK, self.window.editor_panel.document_text())

    def test_the_lines_left_out_above_the_pattern_stay_and_the_block_becomes_the_header(self):
        for lead in ("***\n", "\n", "\n***\n\n", "{ PDF página 3 }\n"):
            with self.subTest(lead=lead):
                before = "1.d4 d5 1-0\n\n" + lead
                text = before + "Ferraz,G – Quintela,A\nLisboa 1985\n1.e4 e5 1-0"
                self.window.editor_panel.load_document_text(text)
                self.select(len("1.d4 d5 1-0\n\n"), text.index("1985"))
                with mock.patch.object(
                    HeaderPatternDialog, "exec", return_value=HeaderPatternDialog.DialogCode.Accepted
                ):
                    trigger(self.window, ACTION)

                header = '[Site "Lisboa"]\n[Date "1985.??.??"]\n[White "Ferraz,G"]\n[Black "Quintela,A"]\n\n'
                self.assertEqual(before + header + "1.e4 e5 1-0", self.window.editor_panel.document_text())
                self.assertIn("virou cabeçalho (4 tags)", self.messages[-1])

                self.window.editor_panel.text_edit.undo()
                self.assertEqual(text, self.window.editor_panel.document_text())

    def test_a_pattern_that_does_not_read_the_block_leaves_the_text(self):
        self.select_example()
        other = [HeaderPattern((PatternLine("Jogo {Round}"), PatternLine("{White} – {Black}")))]
        with (
            mock.patch.object(HeaderPatternDialog, "exec", return_value=HeaderPatternDialog.DialogCode.Accepted),
            mock.patch.object(HeaderPatternDialog, "patterns_to_save", return_value=other),
        ):
            trigger(self.window, ACTION)

        self.assertEqual(BOOK, self.window.editor_panel.document_text())
        self.assertTrue(any("não lê o bloco selecionado" in message for message in self.messages))

    #: O segundo tem erro: "Branco Preto" nao e nome de tag.
    SAVED = ({"linhas": ["{White} x {Black}"]}, {"nome": "Torto", "linhas": ["{Branco Preto}"]})

    def teach(self, *, replace: bool = False) -> list[dict[str, object]]:
        """Ensina o exemplo num projeto que ja guarda `SAVED`; devolve o que ficou no projeto."""
        self.window.project.state.header_patterns = list(self.SAVED)

        def accept(dialog):
            if replace:
                dialog.cmb_mode.setCurrentIndex(dialog.cmb_mode.findData(MODE_REPLACE))
                dialog.refresh()
            return HeaderPatternDialog.DialogCode.Accepted

        self.select_example()
        with mock.patch.object(HeaderPatternDialog, "exec", new=accept):
            trigger(self.window, ACTION)
        return self.window.project.state.header_patterns

    def test_adding_a_pattern_keeps_the_saved_one_that_has_an_error(self):
        """Somar gravava so os que davam para ler: o padrao com erro sumia do projeto sem aviso."""
        patterns = self.teach()

        self.assertEqual(list(self.SAVED), patterns[:-1])
        self.assertEqual(3, len(patterns))

    def test_replacing_takes_them_all_out(self):
        patterns = self.teach(replace=True)

        self.assertEqual(1, len(patterns))
        self.assertNotIn(patterns[0], self.SAVED)

    def test_double_click_in_the_preview_selects_the_line_in_the_editor(self):
        def double_click(dialog):
            dialog.list_preview.itemDoubleClicked.emit(dialog.list_preview.item(1))
            return HeaderPatternDialog.DialogCode.Rejected

        self.select_example()
        with mock.patch.object(HeaderPatternDialog, "exec", new=double_click):
            trigger(self.window, ACTION)

        cursor = self.window.editor_panel.text_edit.textCursor()
        self.assertEqual("13", cursor.selectedText())

    def test_the_dialog_gets_the_local_ai_when_one_is_saved(self):
        seen: list[str] = []

        def capture(dialog):
            seen.append(dialog.btn_ai.text() if dialog.btn_ai is not None else "")
            return HeaderPatternDialog.DialogCode.Rejected

        self.select_example()
        fake = mock.Mock(name="ask")
        with (
            mock.patch.object(edit_commands, "local_asker", return_value=(fake, "Ollama gemma-falso")),
            mock.patch.object(HeaderPatternDialog, "exec", new=capture),
        ):
            trigger(self.window, ACTION)

        self.assertEqual(["Sugerir com a IA (Ollama gemma-falso)"], seen)
        fake.assert_not_called()  # so pergunta quando a pessoa pede


#: O exemplo que a regra nao conhece: titulo com os jogadores separados por "x", a cidade sozinha,
#: comentarista e arbitro anunciados por palavras que a regra nao sabe.
AI_EXAMPLE = ["Partida 23: Ferraz, G. x Quintela, A.", "Lisboa", "Mestre: Silva", "Árbitro: Costa"]
AI_BOOK = "\n".join(
    ["{ PDF página 3 }", *AI_EXAMPLE, "1.d4 d5 1-0", "", "Partida 24: Quintela, A. x Ferraz, G.", "Lisboa"]
)
AI_LINES = ["Partida {Round}: {White} x {Black}", "{Site}", "Mestre: {Annotator}", "Árbitro: {Arbiter}"]


def ai_result(lines=AI_LINES, *, notes=()) -> AiPatternSuggestion:
    rule = suggest_pattern(AI_EXAMPLE)
    suggested = [SuggestedLine(line.printed, text, False) for line, text in zip(rule, lines, strict=True)]
    pattern = HeaderPattern(lines=tuple(PatternLine(line.text) for line in suggested if line.text))
    from_ai = tuple(line.text != ruled.text for line, ruled in zip(suggested, rule, strict=True))
    return AiPatternSuggestion(suggested, pattern, AiAnswer("ollama", "m", "{}", 3.0), from_ai, tuple(notes), 7.0)


def wait_until(condition, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        _app.processEvents()
        if condition():
            return True
        time.sleep(0.005)
    return condition()


class AiTests(unittest.TestCase):
    """O botao Sugerir com a IA: em segundo plano, e so nas linhas que a pessoa nao mexeu."""

    def dialog(self, ask) -> HeaderPatternDialog:
        dialog = HeaderPatternDialog(AI_EXAMPLE, AI_BOOK, example_start=1, ask_ai=ask, ai_label="Falso m")
        self.addCleanup(dialog.deleteLater)
        self.addCleanup(lambda: dialog.done(0))
        return dialog

    def test_without_a_provider_there_is_no_button(self):
        dialog = dialog_for()
        self.addCleanup(dialog.deleteLater)

        self.assertIsNone(dialog.btn_ai)

    def test_the_button_asks_in_the_background_and_fills_the_table(self):
        calls: list[tuple[list[str], list[list[str]], list[str]]] = []

        def ask(example, others, rule):
            calls.append((list(example), [list(block) for block in others], [line.text for line in rule]))
            return ai_result()

        dialog = self.dialog(ask)
        dialog.btn_ai.click()

        self.assertTrue(wait_until(lambda: dialog.btn_ai.isEnabled()))
        self.assertEqual(AI_EXAMPLE, calls[0][0])
        self.assertEqual(AI_EXAMPLE[0], calls[0][2][0])  # a sugestao por regra vai junto
        self.assertEqual(AI_LINES, [text for _printed, text, _optional in dialog.rows()])
        self.assertIn("A IA mudou a linha 1, 2, 3, 4 em 7 s", dialog.lbl_ai.text())
        self.assertIn("Site=Lisboa", dialog.table.item(1, COL_READS).text())
        self.assertTrue(dialog.ok_button.isEnabled())

    def test_a_line_the_person_already_changed_is_kept(self):
        dialog = self.dialog(lambda *_args: ai_result())
        dialog.set_line(1, "{Event}")

        changed = dialog.apply_ai(ai_result())

        self.assertEqual([0, 2, 3], changed)
        self.assertEqual("{Event}", dialog.rows()[1][1])
        self.assertIn("Ficaram as linhas que você já tinha mudado: 2.", dialog.lbl_ai.text())

    def test_nothing_better_is_said_too(self):
        dialog = self.dialog(lambda *_args: ai_result())
        rule = [line.text for line in suggest_pattern(AI_EXAMPLE)]

        dialog.apply_ai(ai_result(rule, notes=("Linha 4: «{ECO}» não lê «Árbitro: Costa»; ficou a da regra.",)))

        self.assertIn("A IA não achou nada melhor", dialog.lbl_ai.text())
        self.assertIn("«{ECO}» não lê", dialog.lbl_ai.toolTip())

    def test_a_failure_is_shown_and_the_table_stays(self):
        def ask(*_args):
            raise AiError("O Ollama não respondeu em 180 s.")

        dialog = self.dialog(ask)
        before = dialog.rows()
        dialog.btn_ai.click()

        self.assertTrue(wait_until(lambda: dialog.btn_ai.isEnabled()))
        self.assertIn("A IA não ajudou: O Ollama não respondeu em 180 s.", dialog.lbl_ai.text())
        self.assertEqual(before, dialog.rows())

    def test_the_near_misses_of_the_book_go_to_the_ai(self):
        dialog = self.dialog(lambda *_args: ai_result())
        dialog.apply_ai(ai_result())

        # Com o padrao da IA, o segundo bloco quase casa (falta o ano): e ele que vai junto.
        self.assertEqual([["Partida 24: Quintela, A. x Ferraz, G.", "Lisboa"]], dialog.other_headers())


if __name__ == "__main__":
    unittest.main()
