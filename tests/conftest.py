"""Isolamento do ambiente para a suite inteira.

Quatro pontos, e os quatro foram descobertos por falha real:

**Diretorio de dados.** Sem o desvio, os testes leem `app.db` da maquina
de quem roda: preferencias, dicionario global, caminho do motor, arquivos
recentes. Um `locale` gravado num dia derruba um teste no outro, e derruba **so
ali** -- o CI, que roda num runner limpo, continua verde e o defeito parece
coisa do desenvolvedor. Pior ainda, os testes que gravam preferencia estariam
mexendo no perfil de verdade do usuario. O desvio mora em `_isolation.py`,
importado tambem por cada arquivo de teste, para valer fora do pytest.

**Plataforma do Qt.** `offscreen` antes de qualquer `import` de PyQt6, para que
a suite rode sem tela. Os arquivos de interface tambem o fazem por conta
propria, para continuarem executaveis por `python -m unittest`.

**Destruicao das janelas.** `deleteLater` nao destroi nada: ele **agenda** a
destruicao para a proxima volta do laco de eventos. Um teste de interface que
nunca gira o laco termina deixando a janela viva, e a suite vai acumulando
janelas mortas-vivas ate que algum teste adiante chame `QTest.qWait` -- e ai
uma duzia delas e destruida de uma vez, no meio de outro teste, com os timers
e as threads de todas elas disparando juntos. O processo morria com corrupcao
de heap (`0xc0000374`), sem excecao e sem traceback, num teste que nao tinha
nada a ver com a causa.

Purgar a fila depois de **cada** teste faz cada janela morrer dentro do teste
que a criou, que e onde ela devia ter morrido.

**Uma QApplication so.** Cada arquivo de interface faz `QApplication.instance()
or QApplication([])`, e a unica referencia viva era o `self.app` do caso da vez.
Quando o pytest solta a instancia do caso, o sip apaga a QApplication, e o caso
seguinte nao acha nenhuma e cria outra: numa rodada de dois arquivos de
interface nasciam treze. Qualquer objeto Qt que atravessasse a troca -- uma
janela ainda na fila do `deleteLater`, uma caixa de mensagem, o dono de uma
thread de trabalho -- ficava apontando para memoria liberada, e a primeira
varredura de arvore adiante (o `findChildren` de `window_driver.trigger`)
morria com access violation ou `SystemError: Negative size passed to
PyUnicode_New`, num teste que nao tinha nada a ver com a causa. Medido no
commit 4f27a9b, sem nenhuma mudanca de codigo: `test_span_ref.py` com
`test_session_switch.py`, 10 de 20 rodadas mortas; com a QApplication de
modulo, 0 de 20.
"""

from __future__ import annotations

import sys
from pathlib import Path

# `tests/` nao e pacote: os arquivos de teste se importam pelo nome
# (`from pdf_fixture import ...`), e o pytest so poe a pasta no `sys.path`
# quando o `rootdir` coincide. Explicito e mais barato que descobrir de novo.
sys.path.insert(0, str(Path(__file__).resolve().parent))

import _isolation  # noqa: E402, F401 -- antes do Qt e do programa
import pytest  # noqa: E402
from PyQt6.QtCore import QEvent  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

# Dona da QApplication da sessao, viva enquanto o processo viver. Ver "Uma
# QApplication so" acima. `instance()` passa a devolver sempre esta, e o
# `self.app` de cada teste e um apelido dela.
_application = QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def flush_qt_deletions():
    """Executa os `deleteLater` pendentes no fim de cada teste."""
    yield
    application = QApplication.instance()
    # O sinal que faltava quando a troca de QApplication derrubava a suite: ela
    # morria num teste adiante, sem dizer nada aqui. Trocar a aplicacao no meio
    # da sessao e sempre defeito, e o teste que trocou e quem tem de falhar.
    if application is not _application:
        raise RuntimeError(
            "este teste trocou a QApplication da sessao; use `QApplication.instance()` "
            "e nunca crie outra, senao os objetos Qt dos outros testes ficam sem programa"
        )
    # Duas voltas: a primeira destroi os objetos agendados, a segunda entrega
    # o que a destruicao deles agendou por sua vez (um filho que pede a propria
    # remocao no destrutor do pai, por exemplo).
    for _ in range(2):
        application.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        application.processEvents()
