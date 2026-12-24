"""A sessao de trabalho: o projeto aberto e o que decide se ha trabalho por salvar (R-104, R-601)."""

from __future__ import annotations

import logging
from pathlib import Path

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QFileDialog, QMessageBox

from ...services.preferences_service import LOCALE_NAME
from ...services.project_service import (
    PROJECT_SUFFIX,
    Project,
    import_text_file,
    load_project,
    pinned_original_path,
    remember_recent_file,
    save_project,
)
from ...services.recovery import RecoverySession
from .base import Controller

logger = logging.getLogger(__name__)

PROJECT_FILTER = f"Projetos do PGN Live Editor (*{PROJECT_SUFFIX});;Todos os arquivos (*)"
UNSAVED_QUESTION = "Há alterações que ainda não foram salvas no projeto.\n\nDeseja salvar antes de {action}?"


class SessionController(Controller):
    """O projeto aberto, a troca de projeto e o portao de descarte.

    Novo, abrir, recentes, importar e recuperar trocam de projeto so por
    `switch_to`. Quem tem trabalho do projeto anterior escuta `leaving`; quem
    precisa do projeto novo antes de o texto entrar no editor escuta
    `switched`; `settled` avisa que o texto do projeto e o que esta no disco.
    """

    leaving = pyqtSignal()
    switched = pyqtSignal(object)
    settled = pyqtSignal()
    recent_changed = pyqtSignal()

    def __init__(self, window, dictionary_service):
        super().__init__(window)
        self.dictionary_service = dictionary_service
        self.project = Project()
        # O snapshot desta janela (R-102): um arquivo e uma trava so dela.
        self.recovery = RecoverySession()
        # Marcas de partida concluida e template do livro nao estao no texto
        # bruto -- sem isto elas sumiriam sem aviso ao fechar a janela. Cada
        # mudanca fora do texto avanca a geracao: e por ela que o autosave sabe
        # que ha estado novo para guardar mesmo com o texto parado.
        self.state_dirty = False
        self.generation = 0

    # ------------------------------------------------------------------
    # Trabalho por salvar
    # ------------------------------------------------------------------

    def mark_dirty(self, *, retitle: bool = True) -> None:
        """Uma mudanca fora do texto bruto (partida concluida, decisao de revisao...)."""
        self.state_dirty = True
        self.generation += 1
        if retitle:
            self.update_window_title()

    def is_dirty(self) -> bool:
        return self.state_dirty or self.editor.document_text() != self.project.raw_text

    def update_window_title(self) -> None:
        self._set_title(self.is_dirty())

    def retitle_while_typing(self) -> None:
        # `toPlainText()` copia o livro inteiro; usar o estado O(1) do Qt para
        # que atualizar o titulo nao custe 7 MB a cada tecla.
        self._set_title(self.state_dirty or self.editor.text_edit.document().isModified())

    def _set_title(self, dirty: bool) -> None:
        title = f"{'*' if dirty else ''}{self.project.display_name} - PGN Live Editor"
        if title != self.window.windowTitle():
            self.window.setWindowTitle(title)

    def dialog_directory(self) -> Path:
        """Onde os dialogos de arquivo abrem: a pasta do projeto, a do PDF, ou a atual."""
        if self.project.path is not None:
            return self.project.path.parent
        if self.window.pdf_panel.path is not None:
            return self.window.pdf_panel.path.parent
        return Path.cwd()

    def confirm_discard(self, title: str = "Trabalho não salvo", action: str = "continuar") -> bool:
        """Ha trabalho por salvar? A pessoa salva, descarta ou desiste."""
        if not self.is_dirty():
            return True

        choice = QMessageBox.question(
            self.window,
            title,
            UNSAVED_QUESTION.format(action=action),
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if choice == QMessageBox.StandardButton.Cancel:
            return False
        if choice == QMessageBox.StandardButton.Save:
            return self.save_project()
        return True

    # ------------------------------------------------------------------
    # Novo, abrir, importar
    # ------------------------------------------------------------------

    def new_project(self):
        if not self.confirm_discard():
            return
        self.switch_to(self.blank_project())
        self.recovery.clear()
        self.window.report("Projeto novo.", 4000)

    def blank_project(self, title: str = "") -> Project:
        """Projeto vazio. So os idiomas continuam: quem abre um projeto novo no meio
        de um livro espanhol esta, quase sempre, no mesmo livro."""
        project = Project()
        project.meta.title = title
        project.meta.notation_locale = self.editor.notation_locale
        project.meta.main_line_locale = self.editor.main_line_locale
        project.meta.dictionary_locale = self.dictionary_service.locale
        return project

    def open_path(self, path: Path) -> None:
        """Abrir um projeto por caminho (recentes, linha de comando): pergunta antes (R-105)."""
        if self.confirm_discard():
            self._load_project_path(path)

    def open_project(self):
        self._open_via_dialog("Abrir projeto", PROJECT_FILTER, self._load_project_path)

    def import_text(self):
        self._open_via_dialog(
            "Importar PGN ou texto", "PGN e texto (*.pgn *.txt);;Todos os arquivos (*)", self._import_path
        )

    def _open_via_dialog(self, title: str, file_filter: str, load) -> None:
        if not self.confirm_discard():
            return
        file_path, _filter = QFileDialog.getOpenFileName(self.window, title, str(self.dialog_directory()), file_filter)
        if file_path:
            load(Path(file_path))

    def _load_project_path(self, path: Path):
        try:
            project = load_project(path)
        except (OSError, ValueError) as exc:
            QMessageBox.critical(self.window, "Abrir projeto", f"Não foi possível abrir o projeto.\n\n{exc}")
            return

        # Antes da troca: o aviso sobre o PDF do projeto, que sai dela, fica na tela.
        self.window.report(f"Projeto aberto: {path.name}", 5000)
        self.switch_to(project, cursor_position=project.state.cursor_position)
        self._remember(path)
        self.update_window_title()
        if project.load_warnings:
            self._show_load_warnings(path, project.load_warnings)

    def _show_load_warnings(self, path: Path, warnings) -> None:
        """Parte do projeto veio estragada e voltou ao padrao: o usuario precisa saber (R-103).

        Nao modal: o texto ja esta aberto e e o que importa; o aviso so conta o
        que nao veio junto.

        E aqui que a pessoa fica sabendo do original fixo. E o momento certo,
        porque e quando ela descobre que o arquivo veio estragado, e o unico:
        salvar sobre o arquivo guarda o original sem perguntar nada.
        """
        for warning in warnings:
            logger.warning("%s: %s", path.name, warning)
        box = QMessageBox(self.window)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("Projeto aberto com avisos")
        box.setText(
            f"{path.name} abriu com o texto completo, mas {len(warnings)} configuração(ões) "
            "estavam ilegíveis e voltaram ao padrão. Salvar grava o projeto já corrigido. O arquivo "
            "original, com as partes que não deram para ler, fica guardado ao lado, em "
            f"{pinned_original_path(path).name}, e esse nunca é sobrescrito."
        )
        box.setDetailedText("\n".join(str(warning) for warning in warnings))
        box.setModal(False)
        box.show()

    def _import_path(self, path: Path) -> None:
        try:
            text = import_text_file(path)
        except OSError as exc:
            QMessageBox.critical(self.window, "Importar", f"Não foi possível ler o arquivo.\n\n{exc}")
            return
        # O texto importado ainda nao esta em projeto nenhum: `raw_text` vazio
        # deixa a janela suja ate o primeiro salvar.
        self.switch_to(self.blank_project(title=path.stem), text=text)
        self.window.report(f"Importado: {path.name} ({len(text)} caracteres)", 5000)

    def switch_to(self, project: Project, *, text: str | None = None, cursor_position: int = 0) -> None:
        """O unico caminho para trocar de projeto (R-104, SPEC v3 §10.1).

        Novo, abrir, recentes, importar e recuperar passam por aqui -- e o
        portao de descarte (`confirm_discard`) fica com quem chama. Nada da
        sessao anterior sobrevive: trabalho em segundo plano, achados do motor,
        dicionario e tokens ignorados, PDF e o cache de OCR dele. O texto novo
        entra **depois** da configuracao nova e com uma analise so; antes, a
        reconfiguracao reanalisava o texto antigo e reconciliava as decisoes do
        projeto novo contra ele (U-01).

        `text` e o que vai para o editor quando nao e `project.raw_text` -- o
        texto importado, que ainda nao esta salvo em projeto nenhum.
        """
        self.leaving.emit()
        self.project = project
        self.dictionary_service.set_locale(project.meta.dictionary_locale)
        self.dictionary_service.set_project(project.dictionary)
        self.editor.configure_recognition(
            locale=project.meta.notation_locale,
            main_line_locale=project.meta.main_line_locale,
            dictionary=self.dictionary_service.for_analysis(),
            ignored_tokens=project.state.ignored_issue_tokens,
            reparse=False,
        )
        self.window.games_panel.set_completed(project.state.completed_games)
        self.switched.emit(project)
        self.editor.load_document_text(project.raw_text if text is None else text, cursor_position)
        self.state_dirty = False
        self.settled.emit()
        self.update_window_title()

    def on_notation_locale_changed(self, locale: str) -> None:
        """A caixa do editor trocou o idioma: vale para o documento e vai para o projeto."""
        self._store_locale("notation_locale", locale, "Idioma do texto", LOCALE_NAME.get(locale, locale))

    def on_main_line_locale_changed(self, locale: str) -> None:
        """A caixa do editor trocou o idioma da linha principal: vai para o projeto."""
        name = LOCALE_NAME.get(locale, locale) if locale else "igual ao texto"
        self._store_locale("main_line_locale", locale, "Idioma da linha principal", name)

    def _store_locale(self, field: str, locale: str, label: str, name: str) -> None:
        """Grava um dos dois idiomas no projeto (so suja se mudou) e diz o que valeu."""
        if getattr(self.project.meta, field) != locale:
            setattr(self.project.meta, field, locale)
            self.mark_dirty()
        self.window.report(f"{label}: {name}. Texto reanalisado.", 5000)

    # ------------------------------------------------------------------
    # Salvar
    # ------------------------------------------------------------------

    def save_project(self) -> bool:
        if self.project.path is None:
            return self.save_project_as()
        return self._write_project(self.project.path)

    def save_project_as(self) -> bool:
        suggested = self.project.path or (self.dialog_directory() / f"projeto{PROJECT_SUFFIX}")
        file_path, _filter = QFileDialog.getSaveFileName(self.window, "Salvar projeto", str(suggested), PROJECT_FILTER)
        if not file_path:
            return False

        # O `.plez` quem poe e o `save_project`, sozinho: aqui havia uma segunda
        # copia da regra, e as duas erravam o nome com ponto ("Yusupov vol.2").
        return self._write_project(Path(file_path))

    def _write_project(self, path: Path) -> bool:
        # `is_dirty` compara o editor com `raw_text`: se a gravacao falhar, o
        # texto antigo volta, senao o programa fecharia sem perguntar e apagaria
        # a recuperacao.
        saved_text = self.project.raw_text
        self.project.raw_text = self.editor.document_text()
        # O idioma gravado e o que esta analisando o texto agora, e nao o padrao
        # com que o projeto nasceu -- senao reabrir o `.plez` trocava o idioma.
        self.project.meta.notation_locale = self.editor.notation_locale
        self.project.meta.main_line_locale = self.editor.main_line_locale
        self.project.state.cursor_position = self.editor.cursor_position()

        pinning = self.project.partial_source is not None
        try:
            saved_path = save_project(self.project, path)
        except Exception as exc:  # noqa: BLE001 - segunda linha de defesa (R-107)
            # OSError e o esperado (disco, permissao). Qualquer outra coisa e um
            # defeito -- mas o texto continua no editor e o programa, aberto: o
            # usuario pode tentar "Salvar como" noutro lugar.
            logger.exception("Falha ao salvar %s", path)
            self.project.raw_text = saved_text
            QMessageBox.critical(self.window, "Salvar projeto", f"Não foi possível salvar o projeto.\n\n{exc}")
            return False

        self.state_dirty = False
        self.settled.emit()
        self.editor.text_edit.document().setModified(False)
        self.recovery.clear()
        self._remember(saved_path)
        self.update_window_title()
        message = f"Projeto salvo em {saved_path}"
        if pinning and self.project.partial_source is None:
            # Esta gravacao guardou o original fixo: e a hora de dizer onde.
            message += f"; o original ficou em {pinned_original_path(saved_path).name}"
        self.window.report(message, 5000)
        return True

    def _remember(self, path: Path) -> None:
        remember_recent_file(path)
        self.recent_changed.emit()
