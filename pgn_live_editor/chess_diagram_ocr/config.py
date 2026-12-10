import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

PIECE_CLASSES = [
    "empty",
    "P",
    "N",
    "B",
    "R",
    "Q",
    "K",
    "p",
    "n",
    "b",
    "r",
    "q",
    "k",
]

PIECE_TO_IDX = {name: idx for idx, name in enumerate(PIECE_CLASSES)}
IDX_TO_CLASS = {idx: name for name, idx in PIECE_TO_IDX.items()}

BOARD_SIZE = 800
CELL_SIZE = BOARD_SIZE // 8
MODEL_IMAGE_SIZE = 64

# Abaixo disso a casa entra em `BoardPrediction.uncertain_squares` (S-10). O valor e alto
# de proposito: o modelo e confiante ate quando erra (media ~0,80 nas casas erradas contra
# ~0,999 nas certas), entao um limiar baixo nao separaria nada. So destaca casas no dialogo
# de revisao: quem decide se o diagrama vai para a fila e `ACCEPT_MIN_CONFIDENCE` (R-505).
UNCERTAIN_SQUARE_THRESHOLD = 0.90

# Decodificacao sujeita as regras do xadrez (S-11) em vez de argmax por casa.
# O efeito medido esta em docs/BASELINE.md; ligado por padrao porque o argmax nao tem
# nenhuma obrigacao de produzir posicao legal.
CONSTRAINED_DECODING = True

# Teto de casas que o reparo pode reescrever. Alto demais e o decodificador "conserta"
# uma leitura ruim inventando uma posicao legal e errada -- pior que admitir a falha.
MAX_DECODE_CHANGES = 6

# Gate de exportacao (S-15): abaixo desta confianca minima por casa a posicao vai para o
# arquivo de revisao em vez do PGN principal. Medido no split de teste: a confianca minima
# fica >= 0,90 em quase todo tabuleiro exato, e a media nas casas erradas e ~0,75 -- entao
# 0,80 pega a maior parte do erro sem mandar tabuleiro bom para revisao. Provisorio ate a
# calibracao da S-28 dar um numero derivado da curva.
#
# E tambem o limiar da politica de revisao do editor (R-505), que usava 0,90 por conta
# propria. Nos 2588 diagramas dos 5 livros de `pdf/` (2026-12-04) so 5 ficam entre 0,80 e
# 0,90, e os 5 estao certos conferidos a olho; abaixo de 0,80 ha 24, um deles com a dama de
# h8 trocada de cor a 0,535 e 22 reparados abaixo de 0,50. Com 0,90 iriam 5 leituras certas a
# mais para a fila.
ACCEPT_MIN_CONFIDENCE = 0.80

# Politica de revisao (R-505): abaixo desta confianca a casa nao foi lida -- a classe
# escolhida ficou com menos da metade da massa de probabilidade.
UNREADABLE_SQUARE_CONFIDENCE = 0.50

# Acima deste numero de casas ilegiveis a leitura nao descreve posicao nenhuma
# (`ReviewReason.INVALID_READING`). Medido nos 1 525 diagramas dos quatro livros de teste:
# 1 441 leituras nao tem nenhuma casa abaixo de 0,50, 69 tem de 1 a 5, nenhuma tem 6, e as
# 15 de 7 para cima sao todas leitura que nao e a posicao da pagina (tabela de estatisticas,
# figura de algarismos nas casas, tabuleiro miudo que saiu ilegivel), conferida uma a uma no
# recorte. O limiar cai num vao do histograma: nada mora entre 5 e 7.
MAX_UNREADABLE_SQUARES = 5

# Acima de quantos homens alem do exercito inicial a leitura deixa de descrever posicao
# (`fen_utils.army_excess`). Um homem a mais e comum num livro de finais -- uma dama
# promovida --, e tambem e o que uma casa lida errado produz; dois no mesmo lado
# praticamente nao acontecem num diagrama impresso, e sao exatamente o que uma figura com
# marcas sobre as casas produz, porque a estrela do livro vira bispo preto.
# Medido nos mesmos 1 525: 1 481 leituras estao no exercito inicial, 15 tem um homem a mais
# (entre elas posicoes de promocao de verdade), e as 29 com dois ou mais sao todas leitura
# que nao e a posicao da pagina, conferida uma a uma no recorte.
MAX_ARMY_EXCESS = 1

OrientationMode = Literal["auto", "0", "180"]

# Orientacao decidida por diagrama em vez de um checkbox global (S-13).
DEFAULT_ORIENTATION_MODE: OrientationMode = "auto"

# A partir desta diferenca de min_confidence entre as duas orientacoes, a confianca decide
# sozinha. Medido no split de teste: a margem mediana e 0,925 e o percentil 5 e 0,220 --
# acima de 0,20 a confianca acertou 100% das 320 vezes.
ORIENTATION_DECISIVE_MARGIN = 0.20

# Abaixo da margem decisiva a confianca vira ruido (medido no 1937 Kemeri: duas leituras de
# pe corretas com margem de 0,001 e 0,019) e quem decide e a estrutura da posicao. Diferenca
# minima, em filas, entre o prior de peoes de uma orientacao e o da outra para ele decidir.
# 1,0 fila e conservador: nos casos reais medidos a diferenca foi de 5 a 8 filas.
ORIENTATION_PAWN_PRIOR_MARGIN = 1.0

# Politica de revisao (R-505): abaixo desta margem com sinal a orientacao escolhida vai para
# revisao, inclusive quando a margem e negativa (uma regra escolheu a menos confiante).
# Calibrado nos 2588 diagramas dos 5 livros de `pdf/` (2026-12-04): das 2564 leituras com
# confianca >= 0,80 nenhuma tem margem abaixo de 0,111 (p1 0,296; mediana 0,986) nem saiu
# girada; das 24 abaixo de 0,80, 18 tem margem < 0,10, entre elas as 12 giradas. 0,10 fica no
# vao; 0,20 (a margem decisiva) mandaria 7 leituras confiantes e de pe a mais para a fila.
ORIENTATION_MIN_MARGIN = 0.10

# Aplicar ou nao a temperatura calibrada (S-28) que o checkpoint carrega.
#
# Desligado por medicao, nao por preguica. O temperature scaling minimiza a NLL de
# validacao e consegue: a NLL cai (0,00403 -> 0,00301 no res32). Mas as duas coisas que o
# produto usa pioram:
#
# | com T calibrado | ECE no teste | rejeitados pelo gate |
# |---|---|---|
# | phase5, T=1,00 | 0,000265 | 6 de 320 |
# | phase5, T=1,85 | 0,000837 | 12 de 320 |
#
# O motivo e estrutural: o modelo acerta 99,98% das casas, e ai confianca 0,9998 ja e
# quase perfeitamente calibrada. Achata-la afasta a confianca da verdade em vez de
# aproximar -- o ECE penaliza confianca abaixo do acerto tanto quanto acima. A NLL melhora
# porque e dominada pelas poucas casas erradas com confianca alta; o ECE, que pondera por
# contagem, vai no sentido oposto. Os dois objetivos discordam, e o que o criterio de
# aceite da S-28 nomeia e o ECE.
#
# O custo pratico de aplicar seria dobrar a fila de revisao sem corrigir uma casa. A
# temperatura continua sendo ajustada e gravada no checkpoint: ela e diagnostico util
# (T=1,85 diz que o modelo e confiante demais no sentido da NLL) e volta a valer se um dia
# a acuracia por casa cair para uma faixa em que haja erro de calibracao para corrigir.
APPLY_CALIBRATED_TEMPERATURE = False

# Teto de diagramas por pagina. Era 8, espalhado por seis arquivos, e cortava diagrama de
# verdade: as paginas de exercicio do "A Matter of Endgame Technique" tem grade 3x3, e o
# nono diagrama -- o de menor score entre nove praticamente empatados -- caia fora sem que
# nada avisasse.
#
# Medido em 6 livros, 15 paginas de cada, com teto 8 contra teto 30: so o Aagaard perde
# algo (55 contra 58 diagramas), e nenhum outro livro ganha um unico candidato a mais.
# Ou seja, subir o teto nao admite lixo -- quem filtra e o piso de score de `detect_boards`,
# nao este numero. 12 cobre grade 3x3 e 3x4 com folga.
DEFAULT_MAX_BOARDS = 12


@dataclass(frozen=True)
class RecallOptions:
    """As tres recuperacoes de recall do detector de contorno (R-602, portadas do ChessVisionOFF).

    Medidas no conjunto de campo daquele projeto (68 paginas, 115 diagramas), cada uma sozinha
    e as tres juntas:

    | variante | recall | precisao |
    |---|---|---|
    | tronco cru | 0,9478 | 0,9732 |
    | so multiescala (somando) | 0,9826 | 0,9741 |
    | so resgate de quadrado | 0,9652 | 0,9737 |
    | so piso de contraste no embutido | 0,9478 | 1,0000 |
    | as tres | **0,9913** | **1,0000** |

    Os numeros sao de outro acervo e nao destes quatro livros; o que esta medido aqui, nos 1 525
    diagramas, esta no bloco da Fase 60 do `docs/ROADMAP_V3.md`. Parametro explicito e nao
    atributo de modulo: `None` e o detector cru, e e so o que serve para medir o que elas valem.
    """

    scales: tuple[float, ...] = (0.5,)
    """Escalas **extras** em que a busca de contorno roda, somando a escala 1,0.

    0,5 e nao 0,66 nem 0,35: somando uma escala so, 0,66 da recall 0,9739, 0,35 da 0,9739 e 0,5
    da 0,9826. Acrescentar 0,35 junto com 0,5 nao muda numero nenhum. Vazio desliga."""

    rescue_squares: bool = True
    """Oferecer o maior quadrado que cabe numa recusa por `sem-contraste-de-casa` a mesma guarda:
    o contorno que emenda o tabuleiro com a legenda sai com as 64 casas fora de registro."""

    embedded_floor: float | None = 0.0
    """Piso de contraste de casa para uma **imagem embutida** ser candidata; `None` desliga.

    E o zero da S-143 aplicado a fonte que nunca o teve. Nao contradiz a S-12: o PDF declarou uma
    *imagem* ali, e nunca declarou que ela e um diagrama."""


DEFAULT_RECALL = RecallOptions()
"""O pacote ligado, com os valores medidos. E o padrao de `detect_boards` e `detect_diagrams`."""

ReadingOrder = Literal["row", "column"]

# Ordem em que os diagramas de uma pagina sao numerados (S-14). Um unico padrao aqui e o
# que faz o "diagrama 2" da GUI ser o mesmo do header [Diagram "2"] no PGN: antes a GUI
# usava "row" (padrao de detect_boards) e a exportacao passava "column", e numa pagina de
# duas colunas a numeracao divergia -- justamente quando o usuario quer conferir.
# "column" e o correto para a maioria dos livros de xadrez, que sao de duas colunas.
DEFAULT_READING_ORDER: ReadingOrder = "column"


def _project_root() -> Path:
    """Onde ficam `data/`, `models/`, `PDF/` e `PGN/`.

    Num checkout, é a raiz do repositório: `src/chess_diagram_ocr/config.py` → dois níveis
    acima. **Num bundle do PyInstaller isso apontaria para dentro do pacote** (S-55), que é
    somente-leitura na prática e some a cada reinstalação -- e o `labels.csv` é trabalho
    humano acumulado, o último arquivo que se quer dentro de um diretório descartável.

    Congelado, a raiz é a pasta que **contém** o executável. O usuário vê `data/`,
    `models/`, `PDF/` e `PGN/` ao lado do `.exe`, pode fazer backup copiando a pasta, e
    reinstalar não apaga rótulo nenhum.

    `sys.frozen` é posto pelo bootloader do PyInstaller; `sys.executable` é o `.exe` no modo
    `--onedir`, que é o modo que este projeto usa (ver `packaging/cvoff.spec` para por quê).
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


PROJECT_ROOT = _project_root()

"""Onde ficam os recursos **somente-leitura** que vão dentro do bundle (`assets/`).

Igual a `PROJECT_ROOT` num checkout. Congelado, é a pasta interna do PyInstaller -- e a
distinção importa: imagem de peça é dado do programa, `labels.csv` é dado do usuário, e
misturar os dois é o que faz reinstalar apagar trabalho.
"""

DEFAULT_DATASET_CSV = PROJECT_ROOT / "data" / "labels.csv"
DEFAULT_MODEL_PATH = Path(__file__).resolve().parents[1] / "models" / "piece_classifier.pt"

DEFAULT_SPLITS_PATH = PROJECT_ROOT / "data" / "splits.csv"
"""A partição, aqui e em nenhum outro lugar (S-383).

Ela estava declarada **seis vezes** dentro de `cli/`, sob dois nomes -- `DEFAULT_SPLITS_PATH`
em quatro comandos e `DEFAULT_SPLITS` em dois -- e por dois caminhos diferentes:
`PROJECT_ROOT / "data" / "splits.csv"` num grupo e `DEFAULT_DATASET_CSV.parent / "splits.csv"`
no outro. Hoje as duas fórmulas dão o mesmo arquivo, e é justamente aí que mora o defeito:
mudar o `labels.csv` de pasta faria metade dos comandos seguir e a outra metade ficar, e a
diferença apareceria como "o `cvoff-eval` mede outro conjunto que o `cvoff-audit`"."""

"""DPI de renderização de página. Era o literal `220` em doze declarações de `--dpi` (S-383).

O número tem razão medida -- é o DPI em que a detecção da S-08 foi calibrada -- e um literal
repetido doze vezes é um número sem dono: mudá-lo obrigaria a achar as doze."""
