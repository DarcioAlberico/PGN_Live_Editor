"""Os textos que vem do proprio Qt, em portugues (item aberto da Fase 54).

Todo texto do programa esta escrito em portugues no codigo, mas os botoes que o
Qt desenha por conta propria nao sao do programa: "Cancel", "Open", "Save",
"&Yes", "&No" do `QDialogButtonBox` e do `QMessageBox`, e o menu de botao
direito de qualquer campo de texto ("Undo", "Cut", "Select All"). Eles saem da
traducao que o Qt tem embutida, e sem `QTranslator` instalado nenhuma e
carregada -- nem numa maquina cujo sistema **esta** em portugues (medido: neste
Windows pt-BR o `QDialogButtonBox` abria com "Cancel"). Consertar caixa por
caixa deixaria em portugues so as que alguem lembrasse de relabelar.

O idioma e fixo, e nao o do sistema, de proposito. O programa nao tem traducao
dos textos dele: num Windows em ingles seguir o sistema deixaria o dialogo
metade em cada lingua -- "Cancel" ao lado de "Gravar assim mesmo?". A
preferencia `interface_locale` (`preferences_service`) **nao** manda aqui: a
lista dela e a dos idiomas de **notacao** ("Português (C, D, T, B, R)"), o
proprio campo se diz "reservado para a interface", e nenhum texto do programa
muda de lingua com ela.

`qtbase` e o catalogo que cobre tudo isso (QtCore, QtGui e QtWidgets numa
traducao so). O `qt_pt_BR.qm` ao lado dele e o guarda-chuva que ainda puxa
QtDeclarative, QtMultimedia e companhia -- modulos que o
`packaging/pgn-live-editor.spec` tira do pacote.
"""

from __future__ import annotations

import logging

from PyQt6.QtCore import QCoreApplication, QLibraryInfo, QLocale, QTranslator

logger = logging.getLogger(__name__)

#: Portugues do Brasil: e a lingua em que os textos do programa estao escritos.
INTERFACE_LOCALE = QLocale("pt_BR")

#: Catalogo do Qt com os botoes padrao e o menu dos campos de texto.
CATALOG = "qtbase"


def translations_directory() -> str:
    """A pasta de `.qm` do Qt deste ambiente.

    Num checkout e a da roda do PyQt6; num executavel do PyInstaller e a pasta
    de traducoes **dentro** do pacote, porque a roda grava um `qt.conf`
    embutido que aponta o prefixo do Qt para a propria pasta dela.
    """
    return QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)


def _loaded() -> QTranslator | None:
    """O tradutor com o catalogo carregado, `None` se nao houver `.qm`.

    Um lugar so para a carga, lido pela instalacao e pelo diagnostico: o
    relatorio existe para dizer qual arquivo a abertura vai achar, e duas cargas
    diferentes dariam um diagnostico que mente na mao do suporte.
    """
    translator = QTranslator()
    if not translator.load(INTERFACE_LOCALE, CATALOG, "_", translations_directory()):
        return None
    return translator


def translation_file() -> str:
    """O `.qm` que `install` carregaria, `""` se este ambiente nao tiver nenhum.

    Nao precisa de `QApplication`: e o que permite ao `--diagnostico` dizer, de
    dentro do executavel empacotado, qual arquivo o programa vai achar (ou que
    nao ha nenhum) sem abrir janela.
    """
    translator = _loaded()
    return translator.filePath() if translator is not None else ""


def install(app: QCoreApplication) -> QTranslator | None:
    """Instala a traducao do Qt em `app` e devolve o tradutor (`None` se faltar).

    O tradutor fica filho de `app`: `installTranslator` nao toma posse nenhuma, e
    um `QTranslator` que o Python coletasse deixaria os botoes voltarem ao ingles
    no meio do programa.

    Falta de arquivo nao impede o programa de abrir -- os botoes padrao e que
    saem em ingles -- entao aqui e aviso no log, e nao excecao.
    """
    translator = _loaded()
    if translator is None:
        logger.warning(
            "nenhum %s_*.qm para %s em %s: os botoes padrao dos dialogos saem em ingles",
            CATALOG,
            INTERFACE_LOCALE.name(),
            translations_directory(),
        )
        return None
    translator.setParent(app)
    app.installTranslator(translator)
    return translator
