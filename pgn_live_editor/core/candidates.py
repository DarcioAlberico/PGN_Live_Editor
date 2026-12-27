"""Resolucao de tokens ambiguos **com o tabuleiro na mao**.

Esta e a inversao central da Fase 2. Antes, o normalizador trocava `C`->`N`,
`ch`->`+` e `mate`->`#` no texto inteiro, as cegas, antes de qualquer analise --
e por isso destruia prosa (`chances` -> `+ances`, `Cada` -> `Nada`).

Aqui as transformacoes ambiguas so sao tentadas sobre um token que ja foi
classificado como candidato a lance, e uma hipotese so e aceita se resultar num
lance **legal na posicao corrente**. Cada hipotese carrega a confianca e a
explicacao que o painel de alertas mostra ao usuario.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

import chess
import Levenshtein

from .descriptive import descriptive_candidates
from .issues import Candidate
from .substitutions import (
    SCOPE_TOKEN,
    Dictionary,
    Substitution,
    load_base_dictionary,
    merge_layers,
)

# Letras de peca por idioma de notacao.
#
# `R` -> `K` e o caso delicado: em portugues, espanhol, frances e italiano o Rei
# e `R`, mas `R` tambem e a Torre em ingles. O conflito nao precisa de regra
# especial -- a hipotese `exato` vale 1.0 e so cede quando nao da lance legal.
# Numa posicao em que a torre pode ir para h1, `Rh1` continua sendo a torre;
# quando ela nao pode, o Rei entra. Sem esta entrada, um livro em portugues
# perdia a partida inteira no primeiro lance de rei.
LOCALE_PIECE_MAPS: dict[str, dict[str, str]] = {
    "en": {},
    "pt": {"R": "K", "D": "Q", "T": "R", "B": "B", "C": "N"},
    "es": {"R": "K", "D": "Q", "T": "R", "A": "B", "C": "N"},
    "de": {"D": "Q", "T": "R", "L": "B", "S": "N"},
    "fr": {"R": "K", "D": "Q", "T": "R", "F": "B", "C": "N"},
    "it": {"R": "K", "D": "Q", "T": "R", "A": "B", "C": "N"},
}

ENGLISH_PIECE_LETTERS = frozenset("KQRBN")

#: O peao que chega a fila de promocao, como a pagina impressa o escreve: `e1`,
#: `exd8`, `f8`. E a regra inteira da promocao escrita **sem** o `=` que o
#: padrao PGN exige (`e1N`, `exd8Q`): peao nenhum alcanca a primeira ou a
#: oitava fila sem promover, e lance de peca nao comeca por letra de casa --
#: e por isso que `Re8N` continua sendo a marca de novidade ($146) e nao uma
#: promocao para cavalo.
#:
#: Mora aqui, ao lado de `PROMOTION_RE`, porque os tres leitores do mesmo
#: lance precisam da mesma regra e cada um a tinha escrito a mao: o tokenizador
#: (`tokenizer.SAN_MOVE`), o conversor de livro (`book_import._token_re`) e a
#: traducao da peca promovida (`PROMOTION_RE`). Escrita em tres lugares, ela
#: entrava num e faltava no outro: a Fase 50 ensinou a forma sem `=` aos dois
#: primeiros e `e1C` (promocao espanhola) continuou sem leitura nenhuma.
PAWN_TO_LAST_RANK = r"[a-h](?:x[a-h])?[18]"

#: A promocao inteira, com o `=` do padrao ou sem ele: `b8=D`, `exd1T`, `f8Q+`.
#: Ancorada no inicio do token de proposito -- e a ancora que exige o peao e
#: deixa `Re8N` de fora. O grupo 1 e o peao, o grupo 2 e a peca promovida.
PROMOTION_RE = re.compile(rf"^({PAWN_TO_LAST_RANK})=?([A-Za-z])")

# Um token so e considerado candidato a lance se tiver cara de notacao:
# ao menos uma letra, ao menos um digito de casa, e nenhum caractere estranho.
#
# Os sinais de avaliacao entram no conjunto porque o livro imprime `Bg5!` e
# `Cd5?` colados. Um `Bg5!` em ingles ja se salvava (o SAN casa e o `!` vira NAG
# a parte), mas `Tg5!` em portugues morria aqui, antes de chegar ao resolvedor
# que sabe tirar o sufixo -- e o lance sumia sem alerta nenhum.
# `/` e `×` entram pela notacao descritiva (`N/Q2-B3`, `C/4D-5C`, `A×C`), e o
# limite subiu para caber `QR/Q1-QB1` e `P8TD=D+`.
MOVE_CANDIDATE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.\-+#=!?∞±∓⩱⩲□/×]{1,10}$")
# Captura descritiva sem casa nenhuma: `PxP`, `AxC`, `NPxB`, `QBPxKNP`. Peca em
# maiuscula sempre -- e isso que separa `CxA` de uma palavra como `caxa`.
# `Kt` (cavalo no ingles antigo), `ch`/`dis.ch` (xeque) e `e.p.` vem em caixa
# mista nos livros: o filtro os aceita assim, como a descritiva ja aceitava (L-01).
_DESCRIPTIVE_PIECE = r"(?:K[Tt]|[PCBTDRNKQA])"
_DESCRIPTIVE_TAIL = r"(?:[+#]|(?:(?:[Dd]is|[Dd]bl)\.?\s*)?(?:CH|[Cc]h)\.?|[Ee]\.?\s*[Pp]\.?)?"
DESCRIPTIVE_CAPTURE_RE = re.compile(rf"{_DESCRIPTIVE_PIECE}{{1,3}}[xX×:]{_DESCRIPTIVE_PIECE}{{1,3}}{_DESCRIPTIVE_TAIL}")
#: O `e.p.` que o livro separa do lance por um espaco: `15. PXP e.p. C4B`.
EN_PASSANT_MARK_RE = re.compile(r"(?:e\.?p\.?|a\.p\.)[,;]?")
# Fileira ilegivel no OCR ingles: `P-KS` (K5), `K-Kl` (K1), `N-KBS` (KB3).
# Mais que isso (`B-IH`, `P-K'`) nao tem conserto automatico, mas tambem nao pode
# sumir como prosa: vira candidato, e o painel mostra o alerta.
DESCRIPTIVE_OCR_RE = re.compile(
    r"(?:K[Tt]|[PNBRQK]){1,3}-(?:[KQ]?(?:K[Tt]|[RNB])?[SlIZ|]|[A-Z]{1,3}['’`]?)(?:[+#]|ch)?"
)
#: A fila lida como letra: `S` por 5, `l` e `I` por 1.
_RANK_GLYPHS = {"S": "5", "l": "1", "I": "1"}
_ANY_PIECE = "".join(sorted(ENGLISH_PIECE_LETTERS.union(*LOCALE_PIECE_MAPS.values())))
#: O lance com a fila lida como letra, nas formas que nenhuma palavra tem: `eS`,
#: `RfS+`, `RedI`, `Rxel`, `Rel+`, `gxfl=Q`. O grupo e a letra que esta no lugar da fila.
MISREAD_RANK_RE = re.compile(
    rf"(?:[{_ANY_PIECE}]?[a-h]?[1-8]?x?[a-h](?P<five>S)"
    rf"|[{_ANY_PIECE}][a-h]?[1-8]?x?[a-h](?P<one>I)"
    rf"|[{_ANY_PIECE}][a-h]?[1-8]?x[a-h](?P<taken>l)"
    rf"|[{_ANY_PIECE}][a-h]?[1-8]?[a-h](?P<check>l)(?=[+#])"
    rf"|(?:[a-h]x)?[a-h](?P<promoted>[lI])=[{_ANY_PIECE}])[+#]?"
)
#: O mesmo erro na forma que tambem e palavra: `Rel` e Re1, mas `Tal`, `Del` e
#: `Bel` a pagina escreve. Quem decide e a vizinhanca, e depois o tabuleiro.
MISREAD_RANK_WORD_RE = re.compile(rf"[{_ANY_PIECE}][a-h]?[1-8]?[a-h]l")
#: O lance que nao traz digito de casa e mesmo assim e lance.
_MOVES_WITHOUT_A_RANK = (DESCRIPTIVE_CAPTURE_RE, DESCRIPTIVE_OCR_RE, MISREAD_RANK_RE)
#: Numero nunca e lance: `1945`, `26`, `1/2`, e a fila ou a ordem por extenso, `7ª`
#: (que o normalizador escreve `7a`), `1º`, `7th`.
_NUMBER_RE = re.compile(r"[^A-Za-z]+|\d{1,2}(?:[ao]s?|st|nd|rd|th)")
ANNOTATION_SUFFIX_RE = re.compile(r"(?:[!?]{1,2}|[∞±∓⩱⩲□])+$")

# Limiares de aplicacao (SPEC 2.3).
CONFIDENCE_AUTO_APPLY = 0.90
CONFIDENCE_PROVISIONAL = 0.60


def looks_like_move(token: str) -> bool:
    """Filtro barato que impede prosa de virar candidato a lance.

    `Cada`, `chances` e `Chega` nao passam (sem digito de casa); `Cf3`, `tDc6`
    e `Dh5ch` passam.
    """
    if not MOVE_CANDIDATE_RE.match(token):
        return False
    shorthand = ANNOTATION_SUFFIX_RE.sub("", token)
    if any(shape.fullmatch(shorthand) for shape in _MOVES_WITHOUT_A_RANK):
        return True
    if _NUMBER_RE.fullmatch(token):
        return False
    if not any(char.isdigit() for char in token):
        # Sem digito so sobra o roque; `Cada` e `chances` param aqui.
        return token.upper().replace("0", "O") in {"O-O", "O-O-O"}
    # Digitos fora de 1-8 continuam valendo: o OCR erra a casa tanto quanto a
    # letra da peca, e perder um lance em silencio e pior que um alerta a mais.
    return True


def standard_promotion(san: str) -> str:
    """O `=` que o padrao PGN exige na promocao: `f8Q` -> `f8=Q`. Qualquer outro SAN volta como veio.

    A pagina impressa escreve `74.Kf3 e1N` e o python-chess le as duas formas,
    mas so a do `=` e a do padrao. So o `=` entra: o sinal de xeque e a
    desambiguacao sao o que o autor escreveu, e nao e esta funcao que os julga.
    """
    return PROMOTION_RE.sub(r"\1=\2", san)


def as_dictionary(source: Dictionary | Mapping[str, str] | None) -> Dictionary:
    """Aceita o dicionario novo ou o mapa antigo `{padrao: substituicao}`."""
    if source is None:
        return Dictionary()
    if isinstance(source, Dictionary):
        return source
    return Dictionary.from_token_map(source)


class CandidateResolver:
    """Propoe lances legais para um token que nao era SAN valido."""

    def __init__(self, locale: str = "pt", dictionary: Dictionary | Mapping[str, str] | None = None):
        self.locale = locale
        # O aviso de camada embutida incompleta e relatado pelo
        # `DictionaryService` do processo da interface, que le o mesmo arquivo:
        # o resolvedor roda tambem no worker, e dois relatos seriam o dobro.
        self.base, _ = load_base_dictionary()
        self.dictionary = as_dictionary(dictionary)
        self._active_layers: tuple[Dictionary, Dictionary] | None = None
        # O documento provou estar escrito na notacao do idioma? Ver
        # `notation_is_confirmed` e `_expand`.
        self.notation_confirmed = False

    def set_locale(self, locale: str) -> None:
        self.locale = locale

    @property
    def active(self) -> Dictionary:
        """Base embutida + o que o usuario acrescentou; o usuario vence.

        Guardado enquanto as duas camadas forem os mesmos objetos (um
        `Dictionary` nao muda: `with_entry` devolve outro). Juntar as camadas
        e montar os mapas por idioma, tres vezes por lance, era ~10 % da
        analise de um livro em descritiva (R-401).
        """
        layers = self._active_layers
        if layers is None or layers[0] is not self.base or layers[1] is not self.dictionary:
            self._active_layers = (self.base, self.dictionary)
            self._active = merge_layers(self.base, self.dictionary)
            self._by_locale: dict[tuple[str, str], object] = {}
        return self._active

    def _for_locale(self, kind: str):
        active = self.active
        key = (kind, self.locale)
        if key not in self._by_locale:
            if kind == "token":
                self._by_locale[key] = active.token_map(self.locale)
            elif kind == "prefix":
                self._by_locale[key] = sorted(active.prefix_map(self.locale).items(), key=lambda item: -len(item[0]))
            else:
                self._by_locale[key] = active.free_list(self.locale)
        return self._by_locale[key]

    def set_notation_confirmed(self, confirmed: bool) -> None:
        self.notation_confirmed = confirmed

    def proof_letters(self) -> set[str]:
        """Letras que so existem na notacao deste idioma.

        `C`, `D` e `T` nao sao letras de peca do SAN ingles: um `Cf3` legal no
        documento prova que ele esta em portugues. `B` nao prova nada (e Bispo
        nos dois) e `R` menos ainda -- e justamente a letra em disputa.
        """
        return {letter for letter in self._piece_map() if letter not in ENGLISH_PIECE_LETTERS}

    def collides_with_english(self, token: str) -> bool:
        """`Rc7` quer dizer Rei em portugues e Torre em ingles."""
        letter = token[:1]
        mapping = self._piece_map()
        return letter in ENGLISH_PIECE_LETTERS and mapping.get(letter, letter) != letter

    def learn(self, raw_token: str, san: str) -> None:
        """Grava uma correcao confirmada pelo usuario, no escopo mais estreito."""
        self.dictionary = self.dictionary.with_entry(
            Substitution(pattern=raw_token, replacement=san, scope=SCOPE_TOKEN, locale=self.locale)
        )

    # ------------------------------------------------------------------
    # Geracao de hipoteses
    # ------------------------------------------------------------------

    def _piece_map(self) -> dict[str, str]:
        return LOCALE_PIECE_MAPS.get(self.locale, {})

    def _expand(self, token: str) -> list[tuple[str, float, str, str]]:
        """(texto, confianca, fonte, explicacao) para cada hipotese textual."""
        # Texto -> (confianca, fonte, explicacao); a primeira hipotese de cada texto vence.
        states: dict[str, tuple[float, str, str]] = {}

        # A semente vale 1.0 sempre: as etapas seguintes multiplicam por ela, e
        # rebaixa-la aqui rebaixaria junto toda hipotese derivada. O desconto da
        # leitura inglesa e aplicado no fim, em `resolve`, so a ela mesma.
        _add_state(states, token, 1.0, "exato", token)

        # 1. Dicionario do usuario, escopo de token: casamento exato e inteiro.
        #    E o mais especifico que existe, e por isso o mais confiavel.
        token_map = self._for_locale("token")
        if token in token_map:
            _add_state(states, token_map[token], 0.99, "dicionário", f"{token} -> {token_map[token]} (dicionário)")

        # As etapas seguintes sao cumulativas: cada uma trabalha sobre o que a
        # anterior produziu, e a confianca e o produto dos fatores aplicados.
        for stage in (
            self._strip_annotation,
            self._strip_novelty,
            self._suffix_words,
            self._ocr_prefix,
            self._misread_rank,
            self._free_substitution,
            self._fix_case,
            self._locale_piece,
        ):
            for text, (confidence, source, rationale) in list(states.items()):
                result = stage(text)
                if result is None:
                    continue
                new_text, factor, new_source, note = result
                if new_text == text:
                    continue
                _add_state(states, new_text, confidence * factor, *_chained(source, rationale, new_source, note))

        return [(text, *state) for text, state in states.items()]

    def _strip_annotation(self, token: str):
        stripped = ANNOTATION_SUFFIX_RE.sub("", token)
        if stripped == token or not stripped:
            return None
        return (stripped, 1.0, "anotação", f"sem o sinal de avaliação: {token} -> {stripped}")

    def _strip_novelty(self, token: str):
        # `Nf3N` = novidade teorica. Nao confundir com promocao `e8=N`.
        if len(token) > 2 and token.endswith("N") and not token.endswith("=N"):
            return (token[:-1], 0.98, "novidade", f"marca de novidade: {token} -> {token[:-1]}")
        return None

    def _suffix_words(self, token: str):
        """`ch` = cheque e `mate` = mate em livros antigos, **so como sufixo**."""
        lowered = token.lower()
        for suffix, replacement in (("mate", "#"), ("mat", "#"), ("ch", "+")):
            if lowered.endswith(suffix) and len(token) > len(suffix) + 1:
                converted = token[: -len(suffix)] + replacement
                return (converted, 0.97, "sufixo", f"{token} -> {converted}")
        return None

    def _ocr_prefix(self, token: str):
        for bad, good in self._for_locale("prefix"):
            if token.startswith(bad) and len(token) > len(bad):
                converted = good + token[len(bad) :]
                return (converted, 0.92, "ocr", f"ruido de OCR: {token} -> {converted}")
        return None

    def _misread_rank(self, token: str):
        """A fila lida como letra: `RfS` -> `Rf5`, `Rel` -> `Re1`."""
        match = MISREAD_RANK_RE.fullmatch(token)
        if match is not None and match.lastgroup is not None:
            index = match.start(match.lastgroup)
        elif MISREAD_RANK_WORD_RE.fullmatch(token):
            index = len(token) - 1
        else:
            return None
        converted = token[:index] + _RANK_GLYPHS[token[index]] + token[index + 1 :]
        return (converted, 0.92, "ocr", f"fila lida como letra: {token} -> {converted}")

    def _free_substitution(self, token: str):
        """Escopo `livre`: troca em qualquer trecho do token.

        Não há risco de corromper prosa aqui -- so chegam tokens com cara de
        lance, e o resultado ainda precisa ser legal. O risco e outro: e o
        escopo que mais produz lance legal **errado**, e por isso vale menos
        que os demais e a interface o marca como arriscado.
        """
        for pattern, replacement in self._for_locale("free"):
            if pattern and pattern in token:
                converted = token.replace(pattern, replacement)
                if converted and converted != token:
                    return (converted, 0.88, "livre", f"substituição livre: {token} -> {converted}")
        return None

    def _fix_case(self, token: str):
        if token[:1].islower() and token[:1] in "kqrbnptcdlsaf":
            converted = token[0].upper() + token[1:]
            return (converted, 0.96, "caixa", f"letra de peça minuscula: {token} -> {converted}")
        return None

    def _locale_piece(self, token: str):
        mapping = self._piece_map()
        letter = token[:1]
        converted = token
        if letter in mapping and len(token) > 1:
            converted = mapping[letter] + token[1:]
        # A peca promovida tambem vem no idioma do livro: `b8=D`, `dxc8=T`, e
        # tambem sem o `=` que a pagina impressa omite: `e1C`. Sai sempre com o
        # `=`, que e a forma do padrao PGN. Letra que o idioma nao conhece volta
        # como veio: assim um `exd8Q` em ingles nao produz hipotese de idioma
        # nenhuma, como nao produzia.
        converted = PROMOTION_RE.sub(lambda match: _translated_promotion(match, mapping), converted)
        if converted != token:
            return (converted, 0.95, "idioma", f"notação {self.locale}: {token} -> {converted}")
        return None

    # ------------------------------------------------------------------
    # Levenshtein com limiar proporcional
    # ------------------------------------------------------------------

    def _levenshtein_candidates(self, token: str, board: chess.Board) -> list[Candidate]:
        legal_sans = [board.san(move) for move in board.legal_moves]
        if not legal_sans:
            return []

        core = ANNOTATION_SUFFIX_RE.sub("", token) or token
        scored = sorted((Levenshtein.distance(core, san), san) for san in legal_sans)
        best_distance, best_san = scored[0]
        if not 0 < best_distance <= _max_distance(core):
            return []
        # Lista ordenada: so os vizinhos imediatos podem empatar com o melhor.
        ties = [san for distance, san in scored[1:3] if distance == best_distance]
        return [
            Candidate(
                san=best_san,
                confidence=_nearest_confidence(core, best_san, best_distance, tied=bool(ties)),
                source="levenshtein",
                rationale=_nearest_rationale(best_distance, ties),
            )
        ]

    # ------------------------------------------------------------------
    # API
    # ------------------------------------------------------------------

    def _exact_reading_confidence(self, token: str) -> tuple[float, str]:
        """Quanto vale ler o token como esta, sem traduzir nada.

        Normalmente 1.0 -- e a leitura do proprio PGN. Ela so cede quando **o
        documento provou** estar noutra notacao e a letra muda de sentido entre
        os dois idiomas: num final de torre em portugues, `Rc7` costuma ser
        legal como Torre **e** como Rei, e escolher a torre destroi a partida
        inteira dali para frente. Sem essa prova -- um PGN ingles importado, por
        exemplo -- nada muda e `Rc7` continua sendo a torre.
        """
        if self.notation_confirmed and self.collides_with_english(token):
            return (0.80, f"leitura inglesa de '{token}'; o documento usa notação {self.locale}")
        return (1.0, "lance legal")

    def _descriptive_candidates(self, token: str, board: chess.Board) -> list[Candidate]:
        """Notacao descritiva (`P4R`, `C3AR`, `N-KB3`): ver `descriptive.py`."""
        return descriptive_candidates(token, board, self.locale)

    def resolve(self, token: str, board: chess.Board, *, fuzzy: bool = True) -> list[Candidate]:
        """Hipoteses legais para `token`, da mais confiavel para a menos.

        `fuzzy=False` pula o Levenshtein: quem so aceita leitura segura (a
        previa de ancora de variante, o desempate pela continuacao) nunca usaria
        o resultado dele, e ele e a parte cara -- gera o SAN de todo lance legal.
        """
        candidates = self._textual_candidates(token, board)
        seen_sans = {candidate.san for candidate in candidates}
        for candidate in self._descriptive_candidates(token, board):
            if candidate.san not in seen_sans:
                candidates.append(candidate)
                seen_sans.add(candidate.san)

        if not candidates and fuzzy:
            candidates = self._levenshtein_candidates(token, board)

        candidates.sort(key=lambda candidate: -candidate.confidence)
        return candidates

    def _textual_candidates(self, token: str, board: chess.Board) -> list[Candidate]:
        """Um candidato por SAN legal entre as hipoteses de `_expand`, na ordem delas."""
        candidates: list[Candidate] = []
        seen_sans: set[str] = set()
        exact_confidence, exact_rationale = self._exact_reading_confidence(token)

        for text, confidence, source, rationale in self._expand(token):
            if source == "exato":
                confidence, rationale = exact_confidence, exact_rationale

            try:
                move = board.parse_san(text)
            except (ValueError, AssertionError):
                continue

            san = board.san(move)
            if san in seen_sans:
                continue
            seen_sans.add(san)
            candidates.append(
                Candidate(
                    san=san,
                    confidence=round(confidence, 3),
                    source=source,
                    rationale=rationale,
                )
            )
        return candidates


def _translated_promotion(match: re.Match[str], mapping: Mapping[str, str]) -> str:
    """A promocao com a peca no SAN ingles e o `=` do padrao; o texto cru se o idioma nao conhece a letra."""
    piece = mapping.get(match.group(2))
    return f"{match.group(1)}={piece}" if piece else match.group(0)


def _add_state(
    states: dict[str, tuple[float, str, str]], text: str, confidence: float, source: str, rationale: str
) -> None:
    if text and text not in states:
        states[text] = (confidence, source, rationale)


def _chained(source: str, rationale: str, new_source: str, note: str) -> tuple[str, str]:
    """Fonte e explicacao acumuladas, para que o painel mostre a cadeia inteira.

    Ex.: `Dh5ch` -> sufixo -> `Dh5+` -> idioma -> `Qh5+`.
    """
    if source == "exato":
        return new_source, note
    return f"{source}+{new_source}", f"{rationale}; {note}"


def _max_distance(core: str) -> int:
    # Um token curto tem pouca informacao: distancia 2 em `Kd5` "conserta"
    # para praticamente qualquer coisa. Por isso o limiar acompanha o tamanho.
    return 1 if len(core) <= 3 else 2


def _nearest_confidence(core: str, best_san: str, distance: int, *, tied: bool) -> float:
    confidence = 0.75 if distance == 1 else 0.55
    if tied:
        confidence = min(confidence, 0.40)
    if _piece_letter(core) != _piece_letter(best_san):
        confidence = min(confidence, 0.60)
    elif _destination(core) != _destination(best_san):
        confidence = min(confidence, 0.70)
    return confidence


def _nearest_rationale(distance: int, ties: list[str]) -> str:
    rationale = f"lance legal mais próximo ({distance} caractere(s) de diferenca)"
    return f"{rationale}; empatado com {', '.join(ties)}" if ties else rationale


def _piece_letter(san: str) -> str:
    """Letra da peca de um SAN ingles; vazio para lance de peao."""
    if san[:1] in "KQRBN":
        return san[0]
    if san.startswith("O-O"):
        return "K"
    return ""


def _destination(san: str) -> str:
    match = re.search(r"([a-h][1-8])(?:=[QRBN])?[+#]?$", san)
    return match.group(1) if match else ""
