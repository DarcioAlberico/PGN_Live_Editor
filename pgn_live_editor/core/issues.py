"""Modelo de alerta do parser.

Regra do projeto (SPEC 0, principio 3): **duvidar e melhor que adivinhar**.
Tudo que o parser corrige, descarta ou nao entende vira um `Issue` visivel,
com o trecho exato no texto bruto, o grau de confianca e as acoes possiveis.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

Severity = Literal["info", "warning", "error"]

# Acoes que o painel de alertas oferece.
ACTION_ACCEPT = "accept"  # grava a correcao no texto bruto
ACTION_IGNORE = "ignore"  # silencia este token nesta sessao/projeto
ACTION_LEARN = "learn"  # grava no dicionario do projeto
ACTION_TO_COMMENT = "to_comment"  # envolve o trecho em chaves


@dataclass(frozen=True)
class Candidate:
    """Uma hipotese de lance legal para um token que nao era SAN valido."""

    san: str
    confidence: float
    source: str  # 'dicionario' | 'idioma' | 'ocr' | 'levenshtein'
    rationale: str
    #: Texto que "Aceitar" grava no lugar do trecho, quando nao e o proprio SAN.
    #: O lance que falta, por exemplo, entra **antes** do numero impresso.
    replacement: str | None = None

    def __str__(self) -> str:
        return f"{self.san} ({self.confidence:.0%}, {self.source})"


@dataclass
class Issue:
    severity: Severity
    code: str
    message: str
    raw_start: int
    raw_end: int
    raw_text: str = ""
    candidates: list[Candidate] = field(default_factory=list)
    actions: list[str] = field(default_factory=list)
    is_cascade: bool = False
    #: O idioma em que a analise lia o trecho: o da linha principal ou o do texto.
    #: A regra aprendida deste alerta vale nele, e so nele.
    locale: str = ""

    @property
    def best_candidate(self) -> Candidate | None:
        return self.candidates[0] if self.candidates else None


# Codigos usados pelo parser --------------------------------------------------

UNRECOGNIZED_MOVE = "UNRECOGNIZED_MOVE"
AUTO_CORRECTED = "AUTO_CORRECTED"
AMBIGUOUS_MOVE = "AMBIGUOUS_MOVE"
UNCLOSED_BRACE = "UNCLOSED_BRACE"
UNBALANCED_PAREN = "UNBALANCED_PAREN"
ORPHAN_VARIATION = "ORPHAN_VARIATION"
INVALID_DATE = "INVALID_DATE"
INVALID_RESULT = "INVALID_RESULT"
# O numero impresso no livro nao bate com a vez de jogar: sumiu (ou sobrou) um
# lance antes daqui -- quase sempre um lance que o OCR nao conseguiu ler.
MOVE_NUMBER_MISMATCH = "MOVE_NUMBER_MISMATCH"
# Lance citado na prosa ("con la amenaza T1T"): ficou no comentario, nao foi jogado.
CITED_MOVE = "CITED_MOVE"

# Fase 5: nao vem do parser, vem do motor de xadrez (services/engine_service.py).
# Lance de linha principal que despenca a avaliacao sem o livro marcar com '?'.
SUSPECT_BLUNDER = "SUSPECT_BLUNDER"
# A mesma queda, mas a resposta do livro aproveita: erro do jogador que o livro
# mostra e pune, nao erro de leitura. Info, nao alerta (R-508).
PLAYER_ERROR_SHOWN = "PLAYER_ERROR_SHOWN"
# Entre leituras ambiguas de um token, o motor ve uma so que nao perde material.
ENGINE_PREFERENCE = "ENGINE_PREFERENCE"
# Achados do motor nao sao token de OCR: "Ignorar" so os tira da lista.
ENGINE_ISSUE_CODES = frozenset({SUSPECT_BLUNDER, PLAYER_ERROR_SHOWN, ENGINE_PREFERENCE})

SEVERITY_ORDER: dict[str, int] = {"error": 0, "warning": 1, "info": 2}

SEVERITY_LABEL: dict[str, str] = {
    "error": "Erro",
    "warning": "Aviso",
    "info": "Info",
}


def sort_issues(issues: list[Issue]) -> list[Issue]:
    """Erros primeiro; dentro de cada nivel, na ordem em que aparecem no texto."""
    return sorted(issues, key=lambda issue: (SEVERITY_ORDER.get(issue.severity, 9), issue.raw_start))


def count_by_severity(issues: list[Issue]) -> dict[str, int]:
    counts = {"error": 0, "warning": 0, "info": 0}
    for issue in issues:
        if issue.severity in counts:
            counts[issue.severity] += 1
    return counts


# Caractere que nao era texto (surrogate solitario) e virou U+FFFD na entrada.
INVALID_CHARACTER = "INVALID_CHARACTER"

# Trecho com lances de outra linha ("Compare 1. d4 d5 ..."), guardado como comentario.
CITATION_COLLECTED = "CITATION_COLLECTED"
# O livro reimprimiu o numero e os lances que ja estavam na linha para retomar a
# propria partida depois de um comentario longo ("18.Bg2 and Black can resign").
# A repeticao foi descartada e a leitura seguiu de onde a linha estava.
GAME_RESUMED = "GAME_RESUMED"

# NAG (`!`, `$1`, `±`) sem lance antes dele na linha: fica como comentario.
DANGLING_NAG = "DANGLING_NAG"
# `(` sem `)` ate o fim do texto.
UNCLOSED_VARIATION = "UNCLOSED_VARIATION"
# Parenteses sem lance nenhum dentro: o texto deles virou comentario.
EMPTY_VARIATION = "EMPTY_VARIATION"
# Trecho so de prosa: fica no texto bruto, mas nao ha lance para levar ao PGN.
PROSE_WITHOUT_MOVES = "PROSE_WITHOUT_MOVES"

# Diagrama em fonte de xadrez colado no texto (core/font_diagram.py).
# Antes do primeiro lance: virou a posicao inicial da partida.
DIAGRAM_START = "DIAGRAM_START"
# No meio da partida: o tabuleiro neste ponto e o do diagrama.
DIAGRAM_CONFIRMED = "DIAGRAM_CONFIRMED"
# O tabuleiro neste ponto nao e o do diagrama: lance errado antes daqui, prosa
# lida como lance, ou o proprio diagrama errado.
DIAGRAM_MISMATCH = "DIAGRAM_MISMATCH"
# O diagrama nao forma uma posicao jogavel (sem rei, rei em xeque fora da vez...).
DIAGRAM_INVALID = "DIAGRAM_INVALID"
# A partida comeca de um diagrama e o roque dele foi deduzido: o bloco e uma
# posicao sem historia, e o direito saiu de rei e torre nas casas de origem.
# Erra sempre que uma das duas andou e voltou antes da pagina, e um roque a mais
# no PGN e lance que a partida nao tinha -- por isso aviso, nao deducao calada.
DIAGRAM_CASTLING_DEDUCED = "DIAGRAM_CASTLING_DEDUCED"
# A partida parte de um diagrama cuja vez de jogar ninguem leu (`[DiagramOCRSide "default"]`,
# que e o "supondo brancas" do reconhecimento) e o primeiro lance do livro diz outra: a vez foi
# trocada para a que o lance mostra. Erra se o livro repetir ali os lances que levaram ao
# diagrama em vez de continuar dele -- por isso aviso, nao deducao calada, como no roque.
DIAGRAM_SIDE_DEDUCED = "DIAGRAM_SIDE_DEDUCED"
# As letras do bloco contradizem a cor das casas (minuscula em casa escura...):
# bloco colado torto ou outra fonte de diagrama. As pecas sao as mesmas, entao a
# posicao e lida como esta -- o que o aviso diz e que ela veio de um bloco suspeito.
DIAGRAM_COLORS_SWAPPED = "DIAGRAM_COLORS_SWAPPED"

# O lance anterior nao foi lido, entao o tabuleiro ficou um meio-lance atras do
# livro e este lance entrou no lugar do que faltou: o livro o imprime para um
# lado e ele e jogado pelo outro. Legal na posicao, e por isso calado antes.
REPLACED_LOST_MOVE = "REPLACED_LOST_MOVE"
