"""Normalizacao **so do que e inequivoco**.

O que sai daqui e o que nao depende de contexto: Unicode, glifos de peca,
variantes de traco, roque com zeros, simbolos de avaliacao e espacamento de
numero de lance. Nenhuma dessas transformacoes pode mudar o sentido de uma
palavra de prosa.

Tudo que depende de contexto -- letra de peca por idioma (`C`->`N`), ruido de
OCR (`tD`->`N`), `ch`->`+`, `mate`->`#` -- mudou-se para `candidates.py`, onde
so e tentado sobre um token com cara de lance e so e aceito se der um lance
legal na posicao. Era esse acoplamento que transformava `chances` em `+ances`
e `Cada` em `Nada`.
"""

from __future__ import annotations

import itertools
import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass

from .font_diagram import FontDiagram, mask_font_diagrams
from .nag_table import BOOK_SYMBOL_ALIASES, BOOK_SYMBOL_PATTERN

# Onde um comentario termina -- regra unica, usada aqui e no tokenizador.
#
# Duas exigencias opostas se encontram aqui. Uma pagina de livro quebra o texto
# em linhas, entao um comentario legitimo **precisa** poder ocupar varias linhas.
# Ao mesmo tempo, uma `{` recem-digitada nao pode engolir o resto do capítulo
# (era o D7). A regra que atende as duas: **se existe `}` no mesmo parágrafo, o
# comentario vai ate la, atravessando quantas linhas forem; se nao existe, ele
# para no fim da linha.** A linha em branco e o limite porque nenhum parágrafo
# de livro tem uma no meio -- e uma `}` do outro lado dela pertence a outro
# comentario, nao a este.
COMMENT_PATTERN = (
    # Linha em branco fecha o comentario. O `\r` entra na classe pela regra do
    # L-17: num arquivo do Windows a linha em branco e `\r\n`, e sem ele o
    # comentario aberto atravessava o paragrafo e engolia os lances dali.
    r"\{(?:[^}\n]|\n(?![ \t\r]*(?:\n|$)))*\}"  # fechado: pode ocupar varias linhas
    r"|\{[^}\n]*"  # aberto: vale so ate o fim da linha
)
COMMENT_RE = re.compile(COMMENT_PATTERN, re.MULTILINE)


def comment_span_end(text: str, start: int) -> int:
    """Fim (exclusivo) do comentario aberto em `start`."""
    match = COMMENT_RE.match(text, start)
    return match.end() if match else start + 1


#: Um caractere que a normalizacao Unicode pode mudar: fora do ASCII, ou a crase.
_NOT_PLAIN_ASCII_RE = re.compile(r"[^\x00-\x7f]|`")

#: (e comentario?, texto, spans) -- um pedaco do texto entre comentarios, ou um comentario.
_Piece = tuple[bool, str, list[tuple[int, int]]]


def _split_comments(text: str, raw_spans: list[tuple[int, int]]) -> list[_Piece]:
    """O texto em pedacos alternados: fora de comentario / comentario (`comment_span_end`)."""
    pieces: list[_Piece] = []
    cursor = 0
    index = text.find("{")
    while index != -1:
        if cursor < index:
            pieces.append((False, text[cursor:index], raw_spans[cursor:index]))
        end = comment_span_end(text, index)
        pieces.append((True, text[index:end], raw_spans[index:end]))
        cursor = end
        index = text.find("{", cursor)
    if cursor < len(text):
        pieces.append((False, text[cursor:], raw_spans[cursor:]))
    return pieces


def _join(pieces: list[_Piece]) -> NormalizedText:
    spans: list[tuple[int, int]] = []
    for _is_comment, _text, piece_spans in pieces:
        spans.extend(piece_spans)
    return NormalizedText("".join(text for _is_comment, text, _spans in pieces), spans)


@dataclass
class NormalizedText:
    """Texto normalizado + o intervalo de origem de cada caractere no texto bruto."""

    text: str
    raw_spans: list[tuple[int, int]]
    #: Diagramas em fonte de xadrez tirados do texto (no lugar deles ficaram
    #: espacos); posicoes no texto bruto. O tokenizador os devolve como token.
    diagrams: tuple[FontDiagram, ...] = ()

    def raw_span_for(self, start: int, end: int) -> tuple[int, int]:
        if start >= end or start < 0 or end > len(self.raw_spans):
            return (start, end)

        spans = self.raw_spans[start:end]
        return (min(span[0] for span in spans), max(span[1] for span in spans))


class LiveTextNormalizer:
    """Limpa o texto sem nunca alterar o sentido de uma palavra."""

    PIECE_GLYPHS = {
        "♔": "K",
        "♕": "Q",
        "♖": "R",
        "♗": "B",
        "♘": "N",
        "♙": "",
        "♚": "K",
        "♛": "Q",
        "♜": "R",
        "♝": "B",
        "♞": "N",
        "♟": "",
    }

    UNICODE_REPLACEMENTS = {
        "–": "-",
        "—": "-",
        "−": "-",
        "′": "'",
        "`": "'",
        "´": "'",
        "“": '"',
        "”": '"',
        "­": "",  # hífen condicional herdado do PDF
        "​": "",  # espaco de largura zero
        "﻿": "",  # BOM no meio do texto
        # Antes do NFKC: ele faria `½` virar `1⁄2` (barra de fracao U+2044), e
        # `½-½` deixava de ser o resultado de empate (N-09).
        "½": "1/2",
        "⁄": "/",
        # Sinal de captura dos livros espanhois e russos (`C×e5`, `A×C`). Fora
        # da notacao ele so aparece em medidas (`3 × 3`), que nao mudam de sentido.
        "×": "x",
    }

    # Substituicoes seguras: ancoradas em pontuacao e em contexto de notacao,
    # nunca em letras soltas, e por isso incapazes de corromper prosa.
    #
    # `+-` e `-+` **nao** estao aqui de proposito. Eles ja sao os glifos
    # canonicos de `$18` e `$19` ("brancas ganham" / "pretas ganham"), e a
    # versao anterior os reescrevia como `±` e `∓`, que sao `$16` e `$17`
    # ("claramente melhor"). Todo `+–` de um livro -- 191 deles so no Najdorf
    # Bg5 Revisited -- virava meia avaliacao a menos, sem aviso nenhum.
    SYMBOL_PATTERNS: tuple[tuple[str, str], ...] = (
        (r"\b0-0-0\b", "O-O-O"),
        (r"\b0-0\b", "O-O"),
        # O tradutor automatico come os tracos do roque: `8. OO`, `14. OOO`, `OO-O+`.
        # So maiuscula e solto: `Oo` e casa de diagrama em fonte de xadrez.
        (r"(?<![\w-])(?:OOO|OO-O|O-OO)(?![\w-])", "O-O-O"),
        (r"(?<![\w-])OO(?![\w-])", "O-O"),
        # `Rd8++-` nao e mate: e o xeque e o `+-` de "brancas ganham".
        (r"(?<=[a-h1-8QRBNO])\+\+(?!-)", "#"),
        (r"=/\+", "⩱"),
        (r"\+/=", "⩲"),
        (r"-/\+", "∓"),
        (r"\+/-", "±"),
    )

    # Numero de lance: consome **todos** os pontos consecutivos.
    # A versao anterior parava em 3, e por isso `10. ...` virava `10... .`
    # -- o ponto orfao que foi parar nos PGN ja exportados.
    # O lookahead impede que decimais de prosa (`2.5 vezes`) sejam tocados, e
    # `\d{1,3}` impede que anos (`1945.`) sejam lidos como numero de lance.
    #
    # A virgula depois das reticencias (`2. ..., C3AR`) e do estilo espanhol e
    # e consumida junto: sem isso o lance das pretas era lido como das brancas.
    MOVE_NUMBER_PATTERN = r"\b(\d{1,3})\s*((?:\.\s*)+)(?:,\s*)?(?=[A-Za-z(]|[0O]-[0O]|--|$)"

    # Livro ingles numera sem ponto: `1 P-K4 P-K4 2 N-KB3`. O numero so vira
    # numero de lance se o que vem depois tiver cara de lance -- descritivo
    # (`P-K4`, `N-KB3`, `P4R`, `PxP`) ou SAN (`e4`, `Nf3`, `O-O`). Prosa como
    # `2 Brühl-Philidor` ou `London 1783` nao casa: tem minuscula, ou quatro digitos.
    UNDOTTED_MOVE_NUMBER_PATTERN = (
        r"(?<![\w.\-/])(\d{1,3})[ \t]+(?="
        r"(?:KT|Kt|[PNBRQKCTDA]){1,3}(?:-|[x×])"  # P-K4, N-KB3, PxP
        r"|[PCTDRA][1-8](?:[A-Z]|[ \t,;)!?+]|$)"  # P4R, C3AR, T1D
        r"|[PCTDRA][A-Z]{1,2}[1-8x×]"  # CR5R, PDxP
        r"|[KQRBNCDTA]?[a-h]?[1-8]?x?[a-h][1-8]"  # e4, Nf3, Cxe5
        r"|[O0]-[O0]"
        r")"
    )
    # Palavras que antecedem um numero que nao e de lance (`diagrama 23 ...`).
    #
    # Sao duas formas de palavra, e o que as separa e o **ponto**. O substantivo
    # de referencia nomeia o que o numero rotula e fica encostado nele:
    # `diagrama 12`, `Chapter 6.`, `o lance 40`, `on move 88`. Entre ele e o
    # numero nao cabe ponto, porque um ponto ali fechou a frase e o numero
    # depois dele pertence a oracao seguinte -- "para a teoria desse final.
    # 1...Kd7", "with a complicated game. 13.Ne5", "em tres lances. 2...Ke7".
    # Sao 92 numeros de lance de verdade nos quatro livros da auditoria com uma
    # palavra desta tabela e o ponto da frase atras deles, e so nao viram prosa
    # porque estao grudados no lance, forma que esta tabela nao julga. A
    # abreviatura, ao contrario, traz o ponto dentro de si (`p. 7`, `fig. 3`,
    # `nº 5`) e nenhuma delas termina frase: so para ela o ponto e opcional.
    #
    # `lance`, `move` e `jugada` entraram pelos 18 numeros soltos que os quatro
    # livros escrevem assim -- "apos o lance 9.", "no lance 33.", "won on move
    # 88." --, todos prosa, nenhum lance. O plural ficou fora porque a pagina so
    # o escreve fechando frase ("em tres lances. 2...Ke7"). `variante`/`variation`
    # continuam fora: a pagina as escreve antes de um lance a jogar ("a variante
    # 1.d4 d5").
    #
    # A palavra que nomeia **um lance**, e so ela: `o lance 2.exd5`, `on move
    # 88`, `la jugada 5`. Vive a parte do resto da tabela porque um leitor
    # precisa separar as duas metades. Para o numero **solto** as duas dizem a
    # mesma coisa -- "este numero nao e de lance" -- e e so o que esta tabela
    # decide. Para o numero grudado num lance elas divergem: depois de
    # `diagrama` o numero nao e de lance nenhum (`diagrama 12 P4R` tem lance,
    # mas o 12 e do diagrama), enquanto depois de `lance` o numero e de lance
    # mesmo, e justamente por isso o lance que ele numera e o **assunto** da
    # frase. Quem le esta metade e `book_import._is_citation`.
    MOVE_NOUN = r"lance|move|jugada"
    _REFERENCE_NOUN = (
        r"diagram|diagrama|figura|figure|page|página|pagina|número|numero"
        r"|chapter|capítulo|capitulo|game|partida|exercício|exercise|ejemplo|exemplo|example"
        rf"|{MOVE_NOUN}"
        r"|final|finais|finales|section|seção|secao|sección|seccion|paragraph|parágrafo|paragrafo|párrafo|parrafo"
    )
    _REFERENCE_ABBREVIATION = r"dia|fig|p|pag|pág|no|n|nº|núm|num|ex"
    NOT_A_MOVE_NUMBER_BEFORE = re.compile(
        rf"(?<![^\W\d_])(?:{_REFERENCE_NOUN}|(?:{_REFERENCE_ABBREVIATION})\.?)\s*$",
        re.IGNORECASE,
    )
    # A maior palavra da lista tem 9 letras; a folga cobre ponto e espacos.
    NOT_A_MOVE_NUMBER_WINDOW = 48

    # Xeque solto (`Q-R5 +`, `Dh5 +`): o OCR separa o sinal do lance, e sozinho
    # ele ia para o PGN como comentario `{+}`.
    # So depois de algo que termina como lance (`Q-R5`, `BxP`, `O-O`): prosa
    # termina em minuscula, e `brancas + pretas` fica como esta.
    DETACHED_CHECK_PATTERN = r"(?<=[A-Z0-9])[ \t]+(\+\+|\+|#)(?=[ \t\n)]|$)"

    # Captura com espacos (`P x P`, `B xP`), como o OCR entrega os livros ingleses.
    SPACED_CAPTURE_PATTERN = (
        r"(?<![A-Za-z0-9])((?:KT|Kt|[PNBRQKCTDA]){1,3})(?:[ \t]+[x×][ \t]*|[ \t]*[x×][ \t]+)"
        r"(?=(?:KT|Kt|[PNBRQKCTDA]))"
    )
    # Origem entre parenteses na descritiva: `C(4D)5C`, `T(1A)1D`, `N(Q2)-B3`.
    # Sem isso o `(` abria uma variante no meio do lance.
    DESCRIPTIVE_ORIGIN_PATTERN = (
        r"(?<![A-Za-z0-9])((?:KT|Kt|[PNBRQKCTDA])[A-Z]{0,2})\(([1-8]?[A-Z]{0,3}[1-8]?)\)(-?)(?=[1-8A-Zx×])"
    )

    def __init__(self, locale: str = "en"):
        # `locale` ja nao decide letra de peca aqui (isso e do CandidateResolver),
        # mas segue registrado para quem monta o pipeline a partir do normalizador.
        self.locale = locale

    # ------------------------------------------------------------------
    # Mapeamento de spans (o que permite marcar o lance no texto bruto)
    # ------------------------------------------------------------------

    def _expand_spans(self, source_spans: list[tuple[int, int]], output_length: int) -> list[tuple[int, int]]:
        if output_length <= 0:
            return []

        if not source_spans:
            return [(0, 0)] * output_length

        if output_length == 1:
            return [(source_spans[0][0], source_spans[-1][1])]

        source_length = len(source_spans)
        if output_length == source_length:
            return list(source_spans)
        if output_length < source_length:
            spans: list[tuple[int, int]] = []
            for index in range(output_length):
                chunk_start = int(index * source_length / output_length)
                chunk_end = max(chunk_start + 1, int((index + 1) * source_length / output_length))
                chunk = source_spans[chunk_start:chunk_end]
                spans.append((chunk[0][0], chunk[-1][1]))
            return spans

        tail_anchor = source_spans[-1][1]
        spans = list(source_spans)
        spans.extend([(tail_anchor, tail_anchor)] * (output_length - source_length))
        return spans

    def _normalize_unicode(self, text: str, raw_spans: list[tuple[int, int]]) -> NormalizedText:
        # Texto ASCII sem nada a trocar sai como entrou: o NFKC de ASCII e ele
        # mesmo, e o laco por caractere era um terco do custo do normalizador.
        if text.isascii() and "`" not in text:
            return NormalizedText(text, raw_spans)

        normalized_chars: list[str] = []
        normalized_spans: list[tuple[int, int]] = []
        replacements = self.UNICODE_REPLACEMENTS
        cursor = 0

        # So os caracteres que podem mudar passam pelo laco; os trechos ASCII
        # entre eles sao copiados de uma vez.
        for match in _NOT_PLAIN_ASCII_RE.finditer(text):
            index = match.start()
            if cursor < index:
                normalized_chars.append(text[cursor:index])
                normalized_spans.extend(raw_spans[cursor:index])
            cursor = index + 1
            char, raw_span = text[index], raw_spans[index]
            translated = replacements.get(char, char)
            if not translated:
                continue

            normalized_char = unicodedata.normalize("NFKC", translated)
            if not normalized_char:
                continue

            normalized_chars.append(normalized_char)
            if len(normalized_char) == 1:
                normalized_spans.append(raw_span)
            else:
                normalized_spans.extend(self._expand_spans([raw_span], len(normalized_char)))

        if cursor < len(text):
            normalized_chars.append(text[cursor:])
            normalized_spans.extend(raw_spans[cursor:])
        return NormalizedText("".join(normalized_chars), normalized_spans)

    def _replace_pattern(
        self, text: str, raw_spans: list[tuple[int, int]], pattern: str, replacement
    ) -> NormalizedText:
        matches = re.finditer(pattern, text)
        first = next(matches, None)
        if first is None:
            # A maioria das passadas nao acha nada num trecho: sem reconstruir a lista de spans.
            return NormalizedText(text, raw_spans)

        parts: list[str] = []
        spans: list[tuple[int, int]] = []
        cursor = 0

        for match in itertools.chain((first,), matches):
            start, end = match.span()
            parts.append(text[cursor:start])
            spans.extend(raw_spans[cursor:start])

            replacement_text = replacement(match) if callable(replacement) else replacement
            source_spans = raw_spans[start:end]
            parts.append(replacement_text)
            spans.extend(self._expand_spans(source_spans, len(replacement_text)))
            cursor = end

        parts.append(text[cursor:])
        spans.extend(raw_spans[cursor:])
        return NormalizedText("".join(parts), spans)

    def _apply_outside_comments(self, text: str, raw_spans: list[tuple[int, int]], transform) -> NormalizedText:
        """Executa `transform` so fora de `{...}`.

        O limite do comentario e o de `comment_span_end`: fechado, ele pode
        ocupar varias linhas; aberto, para no fim da linha, para que digitar `{`
        nao faca o resto do capítulo parar de ser analisado.
        """
        return _join(self._transform_outside(_split_comments(text, raw_spans), transform))

    @staticmethod
    def _transform_outside(pieces: list[_Piece], transform) -> list[_Piece]:
        result: list[_Piece] = []
        for is_comment, text, spans in pieces:
            if is_comment or not text:
                result.append((is_comment, text, spans))
            else:
                normalized = transform(text, spans)
                result.append((False, normalized.text, normalized.raw_spans))
        return result

    # ------------------------------------------------------------------
    # Pipeline
    # ------------------------------------------------------------------

    def _replace_book_symbols(self, text: str, raw_spans: list[tuple[int, int]]) -> NormalizedText:
        return self._replace_pattern(
            text,
            raw_spans,
            BOOK_SYMBOL_PATTERN,
            lambda match: BOOK_SYMBOL_ALIASES[match.group(0)],
        )

    @staticmethod
    def _format_descriptive_origin(match: re.Match) -> str:
        piece, origin = match.group(1), match.group(2)
        following = match.string[match.end() : match.end() + 1]
        # `N(2)xP` e captura: o traco so entra antes de uma casa de destino.
        separator = "" if following in ("x", "×") else "-"
        return f"{piece}/{origin}{separator}"

    def _format_undotted_move_number(self, match: re.Match, whole: str) -> str:
        number = match.group(1)
        # So a vizinhanca imediata decide ("diagrama 12"). Buscar no prefixo
        # inteiro do texto custava o texto inteiro por numero e deixava um livro
        # em descritiva quadratico (N-01). `search(texto, pos, endpos)` mantem o
        # `$` no fim da janela e o lookbehind enxergando antes dela.
        window_start = max(0, match.start() - self.NOT_A_MOVE_NUMBER_WINDOW)
        if int(number) == 0 or self.NOT_A_MOVE_NUMBER_BEFORE.search(whole, window_start, match.start()):
            return match.group(0)
        return f"{number}. "

    @staticmethod
    def _format_move_number(match: re.Match) -> str:
        number = match.group(1)
        dots = match.group(2).count(".")
        return f"{number}... " if dots >= 2 else f"{number}. "

    def normalize_with_mapping(self, raw_text: str, base_offset: int = 0) -> NormalizedText:
        # O diagrama sai antes de tudo: nenhuma passada abaixo pode ler `(((`
        # como variante nem `!` como avaliacao dentro dele.
        raw_text, diagrams = mask_font_diagrams(raw_text, base_offset)
        normalized = self._normalize_masked(raw_text, base_offset)
        normalized.diagrams = diagrams
        return normalized

    def _normalize_masked(self, raw_text: str, base_offset: int) -> NormalizedText:
        raw_spans = list(
            zip(
                range(base_offset, base_offset + len(raw_text)),
                range(base_offset + 1, base_offset + len(raw_text) + 1),
                strict=True,
            )
        )

        # Simbolo de livro **antes** do NFKC, e nao depois: a fonte de simbolos
        # da Thinkers/Quality/Everyman reaproveita codepoints latinos, e o NFKC
        # converte `²` em `2`, `³` em `3` e `¹` em `1`. Depois dele, `Rad8³`
        # chega ao tokenizador como `Rad83` e a avaliacao ja nao existe.
        normalized = self._apply_outside_comments(raw_text, raw_spans, self._replace_book_symbols)
        text, raw_spans = normalized.text, normalized.raw_spans

        normalized = self._normalize_unicode(text, raw_spans)
        text, raw_spans = normalized.text, normalized.raw_spans

        if any(glyph in text for glyph in self.PIECE_GLYPHS):
            glyph_chars: list[str] = []
            glyph_spans: list[tuple[int, int]] = []
            for char, raw_span in zip(text, raw_spans, strict=False):
                replacement = self.PIECE_GLYPHS.get(char, char)
                if not replacement:
                    continue
                glyph_chars.append(replacement)
                glyph_spans.extend(self._expand_spans([raw_span], len(replacement)))
            text = "".join(glyph_chars)
            raw_spans = glyph_spans

        # Daqui em diante as regioes de comentario sao calculadas **uma vez**
        # (R-402): nenhuma passada cria nem apaga chave, e cada uma so mexe
        # fora dos comentarios -- as regioes nao mudam. Antes, cada uma das 12
        # passadas reprocurava `{` caractere a caractere, em Python.
        pieces = _split_comments(text, raw_spans)

        for pattern, replacement in self.SYMBOL_PATTERNS:
            pieces = self._transform_outside(
                pieces,
                lambda current_text, current_spans, p=pattern, r=replacement: self._replace_pattern(
                    current_text, current_spans, p, r
                ),
            )

        descriptive_steps: tuple[tuple[str, Callable[[re.Match], str]], ...] = (
            (self.DETACHED_CHECK_PATTERN, lambda match: match.group(1)),
            (self.SPACED_CAPTURE_PATTERN, lambda match: f"{match.group(1)}x"),
            (self.DESCRIPTIVE_ORIGIN_PATTERN, self._format_descriptive_origin),
        )
        for step_pattern, step_replacement in descriptive_steps:
            pieces = self._transform_outside(
                pieces,
                lambda current_text, current_spans, p=step_pattern, r=step_replacement: self._replace_pattern(
                    current_text, current_spans, p, r
                ),
            )

        pieces = self._transform_outside(
            pieces,
            lambda current_text, current_spans: self._replace_pattern(
                current_text,
                current_spans,
                self.UNDOTTED_MOVE_NUMBER_PATTERN,
                lambda match: self._format_undotted_move_number(match, current_text),
            ),
        )

        return _join(
            self._transform_outside(
                pieces,
                lambda current_text, current_spans: self._replace_pattern(
                    current_text,
                    current_spans,
                    self.MOVE_NUMBER_PATTERN,
                    self._format_move_number,
                ),
            )
        )

    def normalize(self, raw_text: str) -> str:
        return self.normalize_with_mapping(raw_text).text
