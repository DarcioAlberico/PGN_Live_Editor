"""Quebra o texto normalizado em tokens estruturais.

Novidades da Fase 2:

- `MOVE_CANDIDATE`: token com cara de lance que nao e SAN valido. Antes ele caia
  no catch-all `TEXT` e era **absorvido como comentario** -- foi assim que
  `tDc6` sumiu de uma partida sem gerar um unico aviso.
- comentario delimitado por linha: uma `{` sem fechamento nao engole mais o
  resto do documento enquanto o usuario digita.
- `NULL_MOVE` (`--`, `Z0`) para nao quebrar a arvore em posicoes de estudo.
- `RESULT` so no fim de uma linha, para que um `*` de prosa nao vire resultado.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .candidates import MISREAD_RANK_WORD_RE, PAWN_TO_LAST_RANK, looks_like_move
from .nag_table import suffix_nag_pattern, symbolic_nag_pattern
from .normalizer import COMMENT_PATTERN, NormalizedText

# Tipos de token que estabelecem "contexto de notacao" ao redor de um candidato.
#
# `COMMENT` esta aqui porque o livro escreve `18.Tf2 {e se} Dc8 {entao} 19.Tc1`
# o tempo todo: um lance entre dois comentarios continua sendo um lance. Sem
# isso ele era descartado como prosa -- e um lance perdido em silencio e o pior
# defeito possivel neste programa (D3). O preco e um alerta visivel a mais
# quando prosa entre chaves tem cara de lance, o que e exatamente o negocio que
# a SPEC manda fazer: duvidar em vez de adivinhar.
#
# Os parenteses de variante tambem: `(2 P-KB4 PxP)` e `... N-KB3 (2 P-KB4` perdiam
# o lance da ponta, engolido como prosa, quando o vizinho do outro lado era texto.
NOTATION_NEIGHBOURS = {
    "MOVE_NUMBER",
    "SAN_MOVE",
    "MOVE_CANDIDATE",
    "NULL_MOVE",
    "COMMENT",
    "VARIANT_OPEN",
    "VARIANT_CLOSE",
}


@dataclass
class Token:
    type: str
    value: str
    start_index: int
    end_index: int
    normalized_start_index: int | None = None
    normalized_end_index: int | None = None
    # Um candidato so vira alerta se estiver cercado de notacao. Isso impede
    # que prosa com numeros ("C45", "1945") encha o painel de falsos erros.
    in_notation_context: bool = False
    # So de um `DIAGRAM`: as casas cuja letra contradiz a cor da casa
    # (`FontDiagram.color_mismatches`). O valor do token e a posicao, que nao
    # guarda cor nenhuma, entao sem isto o parser nao teria como avisar.
    diagram_color_mismatches: tuple[str, ...] = ()


class PGNTokenizer:
    TRADITIONAL_NAG_PATTERN = r"(?:!!|\?\?|!\?|\?!|!|\?)"
    # Vem da tabela unica (`nag_table`), do glifo mais longo para o mais curto:
    # a alternancia do `re` para no primeiro que casar, e sem essa ordem `+`
    # casaria antes de `+-` e o "brancas ganham" do livro viraria outra coisa.
    SYMBOLIC_NAG_PATTERN = symbolic_nag_pattern()
    # Sufixo de livro (SPEC 2.2): so casa colado no lance anterior. E o que
    # resolve o `N` de novidade sem confundi-lo com o cavalo.
    SUFFIX_NAG_PATTERN = suffix_nag_pattern()
    NAG_PATTERN = rf"(?:\$\d+|{TRADITIONAL_NAG_PATTERN}|{SYMBOLIC_NAG_PATTERN}|{SUFFIX_NAG_PATTERN})"

    TOKEN_PATTERNS = [
        # O limite do comentario mora no normalizador: o tokenizador usa
        # exatamente o mesmo padrao, para os dois nunca discordarem.
        ("COMMENT", COMMENT_PATTERN),
        ("MOVE_NUMBER", r"\b\d+\s*(?:\.\.\.|\.\.)?\s*\."),
        (
            "SAN_MOVE",
            r"(?<!\S)(?:"
            # Promocao sem o `=`: `e1N`, `exd8Q`, `e8N+`. Vem **antes** da forma
            # geral porque ela casa `e1` e deixa o `N` virar marca de novidade
            # ($146) -- e `e1` sozinho nao e lance de peao nenhum. A fila de
            # chegada e a regra, e ela vive em `candidates.PAWN_TO_LAST_RANK`:
            # `Re8N` tem letra de peca, e segue novidade.
            rf"{PAWN_TO_LAST_RANK}[KQRBN][\+#]?|"
            r"[KQRBN]?[a-h]?[1-8]?x?[a-h][1-8](?:=[KQRBN])?[\+#]?|"
            r"[O0]-[O0]-[O0][\+#]?|"
            r"[O0]-[O0][\+#]?"
            # `b8=D` (promocao noutro idioma) nao e `b8` seguido do NAG `=`:
            # o token inteiro vai para o resolvedor como candidato.
            rf")(?!=[A-Za-z])(?=\s|$|[(){{}}]|{NAG_PATTERN})",
        ),
        ("NULL_MOVE", r"(?<![\w-])(?:--|Z0)(?=\s|$|[(){}])"),
        ("VARIANT_OPEN", r"\("),
        ("VARIANT_CLOSE", r"\)"),
        # O `\r?` e a regra do L-17: `.pgn` gravado no Windows poe um `\r` entre
        # o resultado e o fim da linha, e `$` nao casa antes dele. Sem isto, o
        # `1-0` do fim do arquivo nao era resultado nenhum -- ia para o PGN como
        # comentario do ultimo lance, e a partida saia exportada como `*`.
        ("RESULT", r"(?:1-0|0-1|1/2-1/2|\*)(?=[ \t]*\r?$)"),
        ("NAG", NAG_PATTERN),
        ("MOVE_CANDIDATE", r"[^\s(){};,]+"),
        ("TEXT", r"[^\s()]+"),
    ]

    def __init__(self) -> None:
        regex_parts = [f"(?P<{name}>{pattern})" for name, pattern in self.TOKEN_PATTERNS]
        self.tokenizer_regex = re.compile("|".join(regex_parts), re.MULTILINE)

    def tokenize(self, source: str | NormalizedText) -> list[Token]:
        if isinstance(source, NormalizedText):
            text = source.text
            normalized = source
        else:
            text = source
            normalized = None

        tokens: list[Token] = []
        for match in self.tokenizer_regex.finditer(text):
            # Os grupos sao alternativas no nivel de cima: so um participa.
            for name, _pattern in self.TOKEN_PATTERNS:
                value = match.group(name)
                if value and value.strip():
                    token = self._token(name, value, match, normalized)
                    if token is not None:
                        tokens.append(token)
                    break

        if normalized is not None and normalized.diagrams:
            tokens = _with_diagrams(tokens, normalized)

        self._mark_notation_context(tokens)
        return tokens

    @staticmethod
    def _token(name: str, value: str, match: re.Match[str], normalized: NormalizedText | None) -> Token | None:
        token_type = name
        cleaned = value.strip()
        if token_type == "MOVE_CANDIDATE":
            # A final period is sentence punctuation in prose-heavy book
            # notation (`... B3T.`), not part of the descriptive token.
            cleaned = cleaned.rstrip(".")
            if not cleaned:
                return None
            # O regex de candidato e amplo de proposito; o filtro semantico
            # ("tem cara de lance?") decide se ele vira candidato ou prosa.
            # Prosa volta com a pontuacao que tinha: o ponto so sai de quem
            # continua lance (N-04; antes "good." chegava ao PGN como "good").
            if not looks_like_move(cleaned):
                token_type = "TEXT"
                cleaned = value.strip()

        normalized_start = match.start(name)
        normalized_end = match.end(name)
        if token_type == "MOVE_CANDIDATE":
            normalized_end -= len(value.strip()) - len(cleaned)

        if normalized is None:
            start_index = normalized_start
            end_index = normalized_end
        else:
            start_index, end_index = normalized.raw_span_for(normalized_start, normalized_end)

        return Token(
            type=token_type,
            value=cleaned,
            start_index=start_index,
            end_index=end_index,
            normalized_start_index=normalized_start,
            normalized_end_index=normalized_end,
        )

    @staticmethod
    def _mark_notation_context(tokens: list[Token]) -> None:
        for index, token in enumerate(tokens):
            if token.type == "TEXT" and _stands_where_a_move_goes(tokens, index):
                token.type = "MOVE_CANDIDATE"
            if token.type == "MOVE_CANDIDATE":
                token.in_notation_context = (
                    _neighbour_type(tokens, index, -1) in NOTATION_NEIGHBOURS
                    or _neighbour_type(tokens, index, 1) in NOTATION_NEIGHBOURS
                )


def _with_diagrams(tokens: list[Token], normalized: NormalizedText) -> list[Token]:
    """Encaixa um token `DIAGRAM` por diagrama de fonte, na ordem do texto bruto.

    O valor e a parte das pecas da FEN; o intervalo e o do bloco no texto bruto.
    """
    diagram_tokens = [
        Token(
            type="DIAGRAM",
            value=diagram.placement,
            start_index=diagram.start,
            end_index=diagram.end,
            diagram_color_mismatches=diagram.color_mismatches,
        )
        for diagram in normalized.diagrams
    ]
    merged = tokens + diagram_tokens
    merged.sort(key=lambda token: token.start_index)
    return merged


_SEPARATORS = {",", ";"}


def _neighbour_type(tokens: list[Token], index: int, step: int) -> str | None:
    """Tipo do token vizinho na direcao `step`, pulando virgula e ponto e virgula soltos."""
    index += step
    while 0 <= index < len(tokens) and tokens[index].type == "TEXT" and tokens[index].value in _SEPARATORS:
        index += step
    return tokens[index].type if 0 <= index < len(tokens) else None


_MOVES = {"SAN_MOVE", "MOVE_CANDIDATE"}


def _stands_where_a_move_goes(tokens: list[Token], index: int) -> bool:
    """O `Rel` de `6. Rel b5` ou de `Rfe8 Rel 25. h3`; o `Tal` de `12. Cf3 Tal lance` nao.

    A forma e de palavra (`MISREAD_RANK_WORD_RE`), entao o vizinho de um lado so
    nao basta: ou o numero do lance vem logo antes, ou ha lance antes e notacao
    depois. O parser ainda pergunta ao tabuleiro.
    """
    if not MISREAD_RANK_WORD_RE.fullmatch(tokens[index].value):
        return False
    before = _neighbour_type(tokens, index, -1)
    after = _neighbour_type(tokens, index, 1)
    return before == "MOVE_NUMBER" or (before in _MOVES and after in {None, "MOVE_NUMBER", *_MOVES})


def comment_is_unclosed(value: str) -> bool:
    """Alguma `{` deste comentario ficou sem a `}` dela?

    Nao e "termina sem `}`". O livro escreve `{e se} Dc8 {entao}` e o OCR perde
    a primeira `}`: o comentario corre ate a `}` do comentario **seguinte**,
    termina com `}` e ainda assim deixou uma chave aberta -- e os lances do meio
    foram engolidos sem um aviso, que e o pior defeito possivel neste programa
    (D3). Contar as chaves ve os dois casos: a que nao tem `}` nenhuma, e a que
    usou a `}` de outra.

    Engolir continua sendo o que todo leitor de PGN faz com isso, aqui incluido;
    o que o aviso muda e o silencio.
    """
    return value.startswith("{") and value.count("{") > value.count("}")
