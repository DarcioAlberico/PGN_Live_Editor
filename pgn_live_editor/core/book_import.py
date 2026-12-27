"""Texto de livro impresso -> movetext que o editor entende.

O `paste_cleanup` resolve o **layout** da pagina: junta linha quebrada,
remonta palavra hifenizada, tira numero de pagina. Este modulo resolve a
**estrutura**, que e o que sobra e o que da trabalho de verdade: descobrir
onde comeca e termina cada variante.

Um livro de repertorio moderno nao escreve parenteses. Ele escreve rotulos:

    7...h6
    A) 8.Be3 Ng4 [8...b5 9.f3 transposes ...] 9.0-0-0 Nxe3 10.Qxe3 Nc6
    B) 8.Bh4? falls into an elementary trap: 8...Nxe4!µ
    C) 8.Bxf6 Qxf6 9.0-0-0 Nc6
    C1) 10.Nb3?! This has been the most popular move ... 10...b5 11.f4 Qd8
    C2) 10.Nxc6 bxc6 11.f4 Qd8 12.Bc4 Be7=

E o mesmo trecho em PGN e:

    7...h6 8.Be3 ( 8.Bh4 $2 8...Nxe4 $1 $17 )
    ( 8.Bxf6 Qxf6 9.0-0-0 Nc6 10.Nb3 $6 ( 10.Nxc6 bxc6 11.f4 Qd8 12.Bc4 Be7 $10 )
      10...b5 11.f4 Qd8 ) 8...Ng4 ( 8...b5 9.f3 ) 9.0-0-0 Nxe3 10.Qxe3 Nc6

Trocar um pelo outro a mao e o gargalo do fluxo. Tres regras fazem quase
tudo:

1. **O primeiro irmao continua a linha; os demais viram parenteses** -- e o
   que faz `A)` sumir e `B)`/`C)` aparecerem entre `(` e `)`. E os
   parenteses entram logo depois do **primeiro lance** de `A)`, porque em
   PGN uma variante e alternativa ao lance imediatamente anterior.
2. **`[...]` e uma variante embutida**, e o `;` dentro dela separa irmas.
3. **Prosa e comentario.** Todo trecho que nao e notacao entra em `{}` --
   caso contrario ele desaparece do PGN exportado, que e a metade do livro
   que interessa guardar.

O que **nao** da para decidir sem tabuleiro esta em `notes`, nunca em
silencio: a SPEC (secao 0, principio 3) manda duvidar em voz alta.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from functools import lru_cache

import chess

from .book_games import mark_games
from .buried_moves import free_buried_moves
from .candidates import (
    EN_PASSANT_MARK_RE,
    ENGLISH_PIECE_LETTERS,
    LOCALE_PIECE_MAPS,
    MISREAD_RANK_RE,
    MISREAD_RANK_WORD_RE,
    PAWN_TO_LAST_RANK,
)
from .comment_joins import join_split_comments
from .delimiters import comment_spans, in_comment, structural_chars
from .descriptive import FALLBACK_ORDER, LANGUAGES, parse_descriptive
from .diagram_lead import move_leads_into_diagrams, restart_games_after_diagrams
from .diagram_merge import DiagramVerdict, merge_confirmed_diagrams
from .diagram_return import return_variations_to_their_game
from .fen_tools import DIAGRAM_MARK
from .header_patterns import PAGE_MARK_RE, HeaderPattern
from .loose_lines import enclose_loose_lines
from .nag_table import SEARCHABLE_GLYPHS, map_book_symbols, suffix_nag_pattern
from .normalizer import LiveTextNormalizer, comment_span_end
from .notation_detect import SIGNALS
from .pasted_diagrams import put_diagrams_back, set_diagrams_aside
from .patterns import alternation
from .pgn_headers import HEADER_LINE_RE, VALID_RESULTS
from .position_caption import ends_in_a_position_caption, whole_position_captions
from .printed_game import printed_game, reads_better
from .side_to_move import exercise_prompt
from .text_block import BlockReader

# ----------------------------------------------------------------------
# Reconhecimento de notacao
# ----------------------------------------------------------------------

#: A tabela de NAG decide quais glifos existem; `alternation` decide a ordem em
#: que eles entram na alternancia -- do mais longo ao mais curto, senao `!` casa
#: antes de `!!` e o `!!` da pagina chega ao PGN como `$1 $1`. Antes, `!!`, `??`,
#: `!?`, `?!` e `[!?]` vinham tambem escritos a mao aqui, na frente dos glifos:
#: a ordem passava a nao importar, mas ao custo de repetir num literal metade da
#: tabela -- um glifo novo de duas letras entraria so num dos dois lugares.
#:
#: O sufixo de livro entra pela mesma funcao que o tokenizador usa
#: (`suffix_nag_pattern`), e com ela a espiada-atras que e a regra inteira: o `N`
#: de novidade teorica ($146) so vale **colado no fim de um lance**. Solto, ele
#: continua sendo a letra do cavalo -- a espiada-atras nao casa depois de espaco.
#: Sem isto, `19.Nxd7N` nao fechava atomo nenhum: o `N` sobrava depois do lance,
#: a borda `(?![\w-])` reprovava, e o trecho inteiro caia no grupo `other` e saia
#: num comentario de prosa, levando consigo os lances vizinhos.
_NAG_ALT = rf"(?:\$\d+|{alternation(SEARCHABLE_GLYPHS)}|{suffix_nag_pattern()})"


#: Como um colchete **protegido** abre: `[Event "`, `[%cal`, `[#]`. Nenhum dos
#: tres e variante embutida nem prosa -- os tres passam crus, e e por isso que a
#: mesma definicao serve a tres leituras: `_verbatim_end` (o colchete nao vira
#: parentese), `_token_re` (o colchete nao vira comentario) e `_split_regions`
#: (a linha de cabecalho nao entra em paragrafo nenhum).
_PROTECTED_OPENER = r"\[\s*(?:%|#\]|[A-Z][A-Za-z]*\s+\")"
_PROTECTED_BRACKET_RE = re.compile(f"^{_PROTECTED_OPENER}")
#: O colchete protegido inteiro, do `[` ao `]` -- a forma de token. O `]?` final
#: le o colchete que o livro nao fechou do mesmo modo que `_verbatim_end`: ate o
#: fim do paragrafo, em vez de devolve-lo a prosa.
_PROTECTED_BRACKET = rf"{_PROTECTED_OPENER}[^\]]*\]?"

#: O resultado da partida. Ele nao e prosa: lido como palavra, o `1/2-1/2` no fim
#: da pagina fechava uma frase em volta dos ultimos lances -- `o plano... 6.Te1
#: b5 1/2-1/2` tem prosa de um lado e "palavra" do outro, e dois lances cercados
#: de prosa sao uma citacao (veja `_demote_citations`). Os dois ultimos lances da
#: partida iam para dentro do comentario. A tabela e a de `pgn_headers`.
_RESULT = rf"(?<![\w./-])(?:{alternation(VALID_RESULTS)})(?![\w/-])"
#: Numero de lance, com a reticencia **solta** que os livros brasileiros usam
#: para o lance das pretas: `1. ...Ta1`. O espaco entre os pontos e a corrida sem
#: limite sao os do `MOVE_NUMBER_PATTERN` do normalizador, e pela mesma razao que
#: esta escrita la: contado ate tres, o quarto ponto de `1. ...` sobra. Com o
#: `\.{1,3}` de antes, `...Ta1` casava inteiro em `other` e o lance chegava ao PGN
#: como prosa -- `1. {Ta1}`, dez lances a menos na pagina do exercicio.
_MOVE_NUMBER = r"\d{1,3}\s*\.(?:\s*\.)*"


#: O xeque, o mate e o xeque duplo (`++`). Em `Rd8++-` a borda do atomo devolve o segundo `+` ao `+-`.
_CHECK = r"(?:\+\+|[+#])?"


def _piece_letters(locale: str) -> str:
    """As letras de peca do idioma, prontas para um `[...]` de `re`.

    Vem de `LOCALE_PIECE_MAPS`, a tabela que o resolvedor de candidatos ja usa --
    aqui so se pergunta **quais letras existem**, nunca o que elas viram.
    Traduzir `C`->`N` neste ponto desfaria a inversao da Fase 2 (veja
    `candidates.py`): o paragrafo ainda tem prosa, e trocar letra as cegas fazia
    `Cada` virar `Nada`.

    As inglesas entram sempre, como ja entram no normalizador: livro em
    portugues com notacao inglesa e comum, e o SAN ingles e o que o PGN exporta.
    Idioma que a tabela nao conhece cai so nelas -- o mesmo recuo de
    `candidates._piece_map`.
    """
    return "".join(sorted(ENGLISH_PIECE_LETTERS | set(LOCALE_PIECE_MAPS.get(locale, {}))))


#: O miolo de um lance descritivo, como a pagina o escreve: `P-K4`, `Kt-KB3`,
#: `PxP`, `QPxB`, `P4R`, `C3AR`, `TD1C`, `C/4D-5C`, `P-K8=Q`, `R-B7+`. Comeca por
#: letra de peca em **maiuscula** e segue pelo alfabeto da descritiva. A
#: maiuscula nao e estilo: ela e a unica coisa que separa `D4D` (dama, descritiva
#: portuguesa) de `d4` (SAN), e e a mesma exigencia de
#: `descriptive._written_like_descriptive` (L-01). As minusculas toleradas sao as
#: tres que a notacao usa: o `x` da captura, o `t` do `Kt` ingles anterior a 1950
#: e o sufixo do fim (abaixo).
#: A origem entre parenteses (`C(4D)5C`, `T(1A)1D`, `N(Q2)-B3`) entra fechada,
#: nunca como parentese solto: assim ela fica **dentro** do lance em vez de abrir
#: uma variante no meio dele, e o `)` de um rotulo citado na prosa (`the line in
#: C) above`) continua sendo o parentese que `_settle_parens` julga.
#: `descriptive.prepare_token` ja le esta forma sem a ajuda do normalizador.
_DESCRIPTIVE_CORE = r"(?:Kt|[A-Z])(?:Kt|[A-Z0-9]|\([A-Z0-9]{1,4}\)|[x×/=+#-])*"
#: O sufixo que o livro cola no lance em minusculas: `Q-B3ch`, `PxPe.p.`,
#: `BxPdis.ch`, `Q-R7mate`. Tem de comecar por letra: assim o ponto que fecha a
#: frase (`10. C7A+.`) fica de fora do lance, onde um PGN nao o aceitaria.
_DESCRIPTIVE_TAIL = r"(?:[a-z][a-z.]{0,5})?"
#: Sem digito nem captura nao ha lance descritivo nenhum, e e esta guarda que faz
#: palavra de prosa em maiuscula (`SMYSLOV`, `THE`, `RESUMO`) nem chegar ao grupo
#: `desc`: ela cai no `other` de sempre, com o mesmo pedaco de texto que sempre
#: teve. E o que mantem a pagina algebrica igual byte a byte.
#: O `X` maiusculo da captura (`PXP`, `BDXC`, `TXT`) so conta entre pecas: solto, ele e letra de `TEXTO`.
_CAPITAL_CAPTURE = r"(?:Kt|[PCBTDRNKQA]){1,3}X(?:Kt|[PCBTDRNKQA]){1,3}"
_DESCRIPTIVE_HAS_A_SQUARE = rf"(?=[A-Za-z0-9x×/=+#()-]*[\dx×]|{_CAPITAL_CAPTURE})"


@lru_cache(maxsize=4096)
def _reads_as_descriptive(token: str) -> bool:
    """O token e lance descritivo para o `descriptive.py` -- a autoridade do programa, nao uma segunda gramatica.

    O regex acima so **delimita** o token; quem diz se ele e lance e a mesma
    tabela que o resolvedor usa com o tabuleiro na mao, nas tres familias que ela
    conhece (`FALLBACK_ORDER`). Em todas, e nao so na do idioma do editor, porque
    o resolvedor tambem le as tres: um livro espanhol aberto com a caixa em
    portugues tem de continuar legivel (`descriptive_candidates`).

    Em cache porque a previa do dialogo reconverte o documento a cada opcao
    trocada, e uma pagina repete `PxP` e `P-K4` dezenas de vezes.
    """
    return any(parse_descriptive(token, LANGUAGES[code]) is not None for code in FALLBACK_ORDER)


#: O lance descritivo sozinho, do jeito que o atomo de `_token_re` o delimita --
#: para quem precisa olhar **so** o que vem adiante de um numero sem ponto. Vem
#: dos mesmos tres pedacos, e nao de uma segunda escrita deles.
_DESCRIPTIVE_MOVE_RE = re.compile(rf"{_DESCRIPTIVE_HAS_A_SQUARE}({_DESCRIPTIVE_CORE}{_DESCRIPTIVE_TAIL})(?![\w-])")


def _opens_a_descriptive_move(text: str, position: int) -> bool:
    """Comeca em `position` um lance descritivo?

    E a condicao que contem o numero **sem ponto** -- a mesma do atomo, com o
    regex delimitando e `descriptive.py` decidindo. Sem ela, o `47` de
    "EXERCICIO 47 - Brancas jogam" seria numero de lance e partiria a frase em
    duas; com ela, o `2` de `2 Kt-KB3` e numero de lance onde o livro ingles
    antigo nao escreve ponto.

    A posicao vem por parametro em vez de o chamador fatiar o texto: numa pagina
    descritiva cada numero perguntaria pelo resto do paragrafo, e copia-lo
    duzentas vezes e o caminho quadratico que o normalizador ja evitou (N-01).
    """
    match = _DESCRIPTIVE_MOVE_RE.match(text, position)
    return match is not None and _reads_as_descriptive(match.group(1))


#: A tabela do normalizador, e a janela em que ela vale: palavra depois da qual o
#: numero nao e de lance (`diagrama 12`, `página 7`). Importada, nao copiada --
#: pela mesma razao que `_STRUCTURAL_GLYPHS` e `_SPACED_CAPTURE_RE` vem de la:
#: uma lista so no programa, e os dois leitores do mesmo numero concordando.
_NOT_A_MOVE_NUMBER_BEFORE = LiveTextNormalizer.NOT_A_MOVE_NUMBER_BEFORE
_NOT_A_MOVE_NUMBER_WINDOW = LiveTextNormalizer.NOT_A_MOVE_NUMBER_WINDOW
#: A metade da tabela que nomeia **um lance** (`o lance 2.exd5`). Em forma de
#: palavra inteira, e nao de janela de texto como as duas de cima: quem a
#: consulta e a regra de citacao, que ja tem o token de prosa na mao. Da mesma
#: origem e pela mesma razao: uma lista so no programa.
_MOVE_NOUN_RE = re.compile(LiveTextNormalizer.MOVE_NOUN, re.IGNORECASE)


def _guarded_number(text: str, start: int) -> bool:
    """A palavra antes do numero que comeca em `start` diz que ele nao e de lance?

    So a vizinhanca imediata decide, pela mesma razao que esta escrita no
    normalizador: procurar no prefixo inteiro custa o texto inteiro por numero e
    deixa um livro em descritiva quadratico (N-01). `search(texto, inicio, fim)`
    mantem o `$` da tabela no fim da janela e o lookbehind vendo antes dela.
    """
    return _NOT_A_MOVE_NUMBER_BEFORE.search(text, max(0, start - _NOT_A_MOVE_NUMBER_WINDOW), start) is not None


def _undotted_move_number(text: str, start: int, move_start: int) -> bool:
    """O numero sem ponto que comeca em `start` e numero de **lance**?

    Duas condicoes, e as duas sao de outro leitor do mesmo programa: o lance
    adiante contem o numero (o atomo de `_token_re`), e a palavra antes dele nao
    o nega (a guarda do normalizador). Sem a primeira, "EXERCICIO 47" parte a
    frase; sem a segunda, `diagrama 2 P4R` repete o lance 2 e abre uma variante
    que o livro nao escreveu.
    """
    return _opens_a_descriptive_move(text, move_start) and not _guarded_number(text, start)


# Com teto: o idioma tambem vem do arquivo de projeto, que e JSON editavel, e um
# cache sem limite cresceria com cada valor estranho que aparecesse ali. Seis
# idiomas existem; dezesseis e folga de sobra.
@lru_cache(maxsize=16)
def _token_re(locale: str) -> re.Pattern[str]:
    """O tokenizador do idioma: `Cf6` so e lance onde `C` e letra de peca.

    A classe de letras vinha escrita a mao, `[KQRBN]`, e por isso `1.d4 Cf6
    2.c4 e6 3.Cf3 d5` saia `1.d4 {Cf6 2.c4 e6 3.Cf3 d5}` -- a pagina em prosa, e
    o relatorio dizendo "Nenhuma decisão duvidosa.". Monta-la por idioma e o que
    faz o conversor ver a notacao que o resto do programa (normalizador,
    resolvedor, descritiva) ja via. Em cache porque a previa do dialogo reconverte
    o documento a cada opcao trocada.
    """
    pieces = _piece_letters(locale)
    san_alt = (
        # A promocao sem o `=`, que o PGN exige e a pagina impressa nao:
        # `74.Kf3 e1N` do *100 Finais*. Vem **antes** da forma geral, como no
        # `SAN_MOVE` do tokenizador e pela mesma razao: a geral casa `e1`, e o
        # `N` que sobra o `nags` agora aceita -- a promocao sairia lida como
        # `e1` mais marca de novidade. A fila de chegada e o que separa as duas,
        # e ela vive num lugar so, em `candidates.PAWN_TO_LAST_RANK`, com os
        # outros dois leitores dela: `Re8N` tem letra de peca, e segue novidade.
        rf"{PAWN_TO_LAST_RANK}[{pieces}]{_CHECK}"
        rf"|[{pieces}]?[a-h]?[1-8]?x?[a-h][1-8](?:=[{pieces}])?{_CHECK}"
        r"|[O0]-[O0]-[O0][+#]?"
        r"|[O0]-[O0][+#]?"
    )
    # Um "atomo" e um lance com o numero opcional grudado e as anotacoes que o
    # seguem: `10.Nb3?!`, `8...Nxe4!∓`, `O-O`. As bordas `(?<![\w-])`/`(?![\w-])`
    # sao o que impede `d4-square` e `Nothing` de virarem lance.
    atom = rf"(?<![\w-])(?:(?P<num>{_MOVE_NUMBER})\s*)?(?P<san>{san_alt})(?P<nags>(?:{_NAG_ALT})*)(?![\w-])"
    # O atomo descritivo, com a mesma forma: numero opcional, lance, anotacoes.
    # O numero **sem ponto** vive so aqui -- `2 Kt-KB3` e o que o livro ingles
    # antigo escreve --, e o que o contem e o lance adiante: sozinho, `47` de
    # "EXERCICIO 47 - Brancas jogam" voltaria a ser numero de lance e partiria a
    # frase em duas (e a mesma condicao do `UNDOTTED_MOVE_NUMBER_PATTERN` do
    # normalizador, que vale depois, no editor). Vem antes do grupo `number`
    # justamente para que `1 P-K4` saia um atomo so, e nao numero + palavra.
    descriptive = (
        rf"(?<![\w-])(?:(?P<dnum>{_MOVE_NUMBER}|\d{{1,3}})\s*)?{_DESCRIPTIVE_HAS_A_SQUARE}"
        rf"(?P<dsan>{_DESCRIPTIVE_CORE}{_DESCRIPTIVE_TAIL})(?P<dnags>(?:{_NAG_ALT})*)(?![\w-])"
    )
    return re.compile(
        r"(?P<brace>\{[^}]*\})"
        rf"|(?P<protected>{_PROTECTED_BRACKET})"
        r"|(?P<paren>[()])"
        rf"|(?P<result>{_RESULT})"
        rf"|(?P<atom>{atom})"
        rf"|(?P<desc>{descriptive})"
        rf"|(?P<number>(?<![\w.]){_MOVE_NUMBER}(?![\w.]))"
        rf"|(?P<nag>{_NAG_ALT})"
        r"|(?P<space>\s+)"
        r"|(?P<other>[^\s(){}]+)"
    )


#: A forma do rotulo da Thinkers/Quality/Everyman sem o `)`: `A`, `C2`, `B1.2`.
#: Vive sozinha porque dois leitores a consultam -- o rotulo na cabeca da linha
#: (`LABEL_RE`) e o que o livro escreve no meio da frase
#: (`_announced_by_a_label`) --, e tem de ser a mesma forma nos dois.
_LABEL_BODY = r"[A-Z]\d*(?:\.\d+)*"

#: Rotulo de variante da Thinkers/Quality/Everyman: `A)`, `C2)`, `B1.2)`.
LABEL_RE = re.compile(rf"^({_LABEL_BODY})\)\s+")

#: O rotulo sem o `)`, como um token sozinho: o `A` de `with A) 8.a4`.
_LABEL_HEAD_RE = re.compile(_LABEL_BODY)

#: O ramo que o livro rotula com **letra minuscula** na cabeca da linha: `a)`,
#: `b)`, `c)`. Letra sozinha, e separada de `_LABEL_BODY` de proposito: o rotulo
#: de secao e maiusculo e leva numero (`B1.2`), e abre uma secao do capitulo com
#: linha propria; o ramo minusculo e uma alternativa no mesmo meio-lance, dentro
#: da analise de uma partida (veja `_branch_group`).
_BRANCH_RE = re.compile(r"^([a-z])\)\s+")

_CHAPTER_HEADER_RE = re.compile(r"^Chapter\s+\d+$", re.IGNORECASE)
_PART_HEADER_RE = re.compile(r"^Part\s+[IVXLC]+$", re.IGNORECASE)
_BARE_NUMBER_RE = re.compile(r"^\d{1,4}$")
_POSITION_AFTER_RE = re.compile(r"^(?:Position after|Posi[cç][aã]o ap[oó]s)\s*:", re.IGNORECASE)

#: As palavras de `Posição depois de`, a legenda mais comprida (`position_caption`).
_CAPTION_WORDS = 3

_FURNITURE_LINES = frozenset(
    {
        "show/hide solution",
        "show in text mode",
        "chapter guide",
        "table of contents",
        "key to symbols",
    }
)

#: Restos de hifenizacao que o extrator de PDF nao soube decodificar. O
#: `double￾edged` do Najdorf era `double-edged` na pagina impressa.
_BROKEN_HYPHEN_RE = re.compile(r"(?<=\w)[￾�­](?=\w)")

#: Glifos que o editor resolve depois, mas que a analise **estrutural** precisa
#: ver resolvidos antes dela: `7…h6` so e lance das pretas se as reticencias
#: forem tres pontos, `O−O` com o menos de tipografo (U+2212) so e roque se for
#: hifen, e `♘f3` so e lance se a figurinha for `N`. As duas tabelas sao as do
#: `LiveTextNormalizer`, para nao nascer aqui uma segunda lista de glifos do
#: mesmo programa. O `…` nao esta em nenhuma delas porque la quem o desfaz e o
#: NFKC -- que aqui destruiria os simbolos do livro (`²`, `¹`) que
#: `map_book_symbols` acabou de ler (veja `nag_table`).
_STRUCTURAL_GLYPHS = str.maketrans(
    {"…": "..."} | LiveTextNormalizer.PIECE_GLYPHS | LiveTextNormalizer.UNICODE_REPLACEMENTS
)

DIAGRAM_REMOVE = "remove"
DIAGRAM_COMMENT = "comment"


@dataclass
class BookImportOptions:
    #: O idioma da notacao da pagina (`pt`, `es`, `de`, ...): e ele que diz se
    #: `Cf6` e lance ou palavra. Vem da caixa de idioma do editor, pelo dialogo.
    #:
    #: Fica aqui, e nao num parametro de `convert_book_text`, porque
    #: `action_convert_book_text(options)` reconverte a partir **so** das opcoes
    #: quando nao recebe a previa pronta: um idioma por fora do objeto sumiria
    #: calado nesse caminho, que e justamente o que esta fase veio corrigir. E o
    #: padrao `en` mantem toda chamada sem opcoes -- o corpus e a suite -- lendo
    #: exatamente o que lia.
    locale: str = "en"
    map_symbols: bool = True
    repair_broken_hyphens: bool = True
    strip_furniture: bool = True
    #: O que fazer com `Position after: 15...a5`: sumir, ou virar `{[#]}`.
    diagram_marks: str = DIAGRAM_REMOVE
    labels_to_variations: bool = True
    brackets_to_variations: bool = True
    prose_to_comments: bool = True
    #: Separar cada unidade de jogo numa partida: o exercicio com diagrama
    #: (`□ 1.?`), a partida que o livro intitula (`Game # 9`, `FINAL 4`) e o
    #: resultado que fecha uma linha de lances (`1–0`). Sao os tres sinais com
    #: que a pagina impressa diz "aqui acaba uma partida e comeca outra", e um
    #: interruptor so para os tres porque e uma promessa so: sem nenhum deles o
    #: livro inteiro chega ao editor como uma partida de milhares de lances.
    exercises_to_games: bool = True
    #: `8.0-0-0` seguido de `8.f4!?` e uma alternativa, nao uma continuacao.
    #: E heuristica -- por isso cada uso vira uma nota no relatorio.
    regressions_to_variations: bool = True
    #: O padrao de cabecalho deste livro (`header_patterns`): as linhas com que a
    #: pagina abre cada partida, como a pessoa as descreveu. Vem antes das formas
    #: medidas de `book_games`; vazio, o conversor le so elas, como sempre leu.
    header_patterns: tuple[HeaderPattern, ...] = ()


@dataclass
class BookImportReport:
    text: str
    stats: Counter = field(default_factory=Counter)
    notes: list[str] = field(default_factory=list)
    diagram_verdicts: tuple[DiagramVerdict, ...] = ()
    """O veredito de cada bloco de diagrama do texto: o que os lances provaram sobre ele.

    Nao e contagem: cada um traz a ancora do diagrama, a posicao da partida no lance da marca
    e se o lance seguinte contraria a vez lida, que e o que `diagram_merge.apply_diagram_verdicts`
    leva ao registro do projeto quando a conversao e aplicada. So este relatorio liga as duas
    coisas -- o texto do diagrama juntado saiu sem o bloco, e com ele sumiu o `[FEN]` por onde
    se chegaria ao registro.
    """

    def summary(self) -> str:
        pieces = [
            ("symbols", "{n} símbolo(s) de livro convertido(s)"),
            ("labels", "{n} rótulo(s) de variante"),
            ("brackets", "{n} variante(s) entre colchetes"),
            ("comments", "{n} trecho(s) de prosa viraram comentário"),
            ("joined_comments", "{n} comentário(s) partido(s) pela coluna juntado(s) ao anterior"),
            ("citations", "{n} lance(s) citado(s) na frase devolvido(s) à prosa"),
            ("index_entries", "{n} linha(s) de índice do livro viraram comentário"),
            ("furniture", "{n} linha(s) de página descartada(s)"),
            ("diagrams", "{n} marcador(es) de diagrama"),
            ("merged_diagrams", "{n} diagrama(s) confirmado(s) pelos lances da própria partida"),
            ("pasted_diagrams", "{n} diagrama(s) colado(s) no texto viraram marca, confirmados pela partida"),
            ("kept_diagrams", "{n} diagrama(s) colado(s) ficaram inteiros: a posição não confere com a partida"),
            ("diagram_leads", "{n} lance(s) de cima do diagrama passaram para a partida dele"),
            ("diagram_restarts", "{n} partida(s) recomeçada(s) do lance 1 logo depois do diagrama"),
            ("returned_variations", "{n} variante(s) de baixo do diagrama voltaram para a partida de cima"),
            ("buried_moves", "{n} lance(s) citados num comentário voltaram para a linha"),
            ("loose_lines", "{n} trecho(s) soltos depois de uma variante viraram variante"),
            ("exercises", "{n} exercício(s) viraram partidas"),
            ("games", "{n} partida(s) abertas pelo título"),
            ("results", "{n} partida(s) encerradas pelo resultado"),
            ("printed_games", "{n} partida(s) lida(s) pelos parágrafos só de lances"),
            ("regressions", "{n} variante(s) deduzida(s) pela numeração"),
            ("side_notes", "{n} nota(s) lateral(is) viraram variante do rótulo abaixo"),
        ]
        parts = [template.format(n=self.stats[key]) for key, template in pieces if self.stats[key]]
        return " | ".join(parts) if parts else "Nada a converter."


# ----------------------------------------------------------------------
# Etapa 1 -- linhas: mobiliario de pagina, diagramas, exercicios
# ----------------------------------------------------------------------


@dataclass
class _Chunk:
    """Um paragrafo logico: a linha principal, um rotulo do livro, ou uma linha do indice dele."""

    label: str
    text: str
    #: Separador de partida a emitir **antes** deste trecho (exercicios).
    separator: str = ""
    #: A linha e uma entrada do **indice** do livro, e nao movetext: os lances
    #: dela sao o sumario do capitulo, nao a linha a jogar (veja `_is_index_entry`).
    listing: bool = False


def _strip_lines(text: str, options: BookImportOptions, report: BookImportReport) -> list[str]:
    """Tira o que e da pagina impressa e marca onde comeca cada exercicio."""
    kept: list[str] = []
    marks = _PageMarks()

    for raw_line in text.splitlines():
        line = raw_line.strip()
        # `□ 1.?` / `■ 1...?` -- a pergunta de um exercicio, com o lado que joga.
        exercise = exercise_prompt(line) if line and options.exercises_to_games else None
        if exercise is not None:
            kept += marks.exercise_header(exercise.color)
            report.stats["exercises"] += 1
            continue
        replacement = _page_furniture(line, options, marks, report) if line and options.strip_furniture else None
        kept += [line] if replacement is None else replacement

    return kept


@dataclass
class _PageMarks:
    """O que a pagina impressa disse antes do proximo exercicio: o numero dele e o capitulo de onde veio."""

    number: str = ""
    chapter: str = ""

    def exercise_header(self, color: chess.Color) -> list[str]:
        """O separador de partida e o comentario que abrem o exercicio; as marcas recomecam."""
        side = "brancas jogam" if color == chess.WHITE else "pretas jogam"
        number = f"Exercício {self.number}" if self.number else ""
        title = " — ".join(part for part in (number, self.chapter) if part) or "Exercício"
        self.number = self.chapter = ""
        return ["", f"=== {title} ===", f"{{{title} — {side}}}"]


def _page_furniture(
    line: str, options: BookImportOptions, marks: _PageMarks, report: BookImportReport
) -> list[str] | None:
    """O que fica no lugar de uma linha que e da pagina impressa; None se ela e do texto."""
    if _POSITION_AFTER_RE.match(line):
        report.stats["diagrams"] += 1
        return [DIAGRAM_MARK] if options.diagram_marks == DIAGRAM_COMMENT else []
    if _CHAPTER_HEADER_RE.match(line):
        # Cabecalho corrente da pagina -- mas nos exercicios ele diz de
        # que capitulo veio a posicao, e isso vale guardar.
        marks.chapter = line
    elif _BARE_NUMBER_RE.match(line):
        # Numero de pagina, ou o numero do exercicio. A ordem impressa
        # distingue: o do exercicio vem **antes** do "Chapter N" de onde
        # a posicao saiu, o da pagina vem depois. Nas duas leituras o
        # numero sai do movetext.
        if not marks.chapter:
            marks.number = line
    elif line.lower() not in _FURNITURE_LINES and not _PART_HEADER_RE.match(line):
        return None
    report.stats["furniture"] += 1
    return []


#: Uma coluna de livro tem largura fixa. Abaixo disto o texto nao veio de
#: uma pagina diagramada e nao ha margem direita para consultar.
_MIN_COLUMN_WIDTH = 60
#: Linha mais larga do que qualquer coluna impressa (a maior dos livros de teste tem 114): e o paragrafo
#: inteiro numa linha so, como a pagina da web o copia.
_MAX_COLUMN_WIDTH = 200
#: Folga para a palavra que nao coube na linha.
_MARGIN_SLACK = 10
#: Folga maior, valida so quando a linha nem sequer termina a frase --
#: paragrafo nenhum acaba no meio de uma oracao.
_OPEN_SENTENCE_SLACK = 25

_SENTENCE_END_RE = re.compile(r"[.!?:;\"'\]\)=]$")


def _reaches_margin(line: str, width: int) -> bool:
    """A linha bateu na margem direita -- ou seja, ela continua na proxima.

    E o unico sinal confiavel que a extracao de PDF preserva. `7...Be7`
    sozinho numa linha e um lance da linha principal; `...to occupy the
    d4-square.] 16...Qb6 17.f5 Nxd4 18.Nxd4 e5 19.Nb5 Rd8`, com quase a
    mesma quantidade de notacao, e o meio de um paragrafo. O que separa os
    dois nao e o conteudo, e o comprimento.
    """
    length = _printed_length(line)
    if length >= width - _MARGIN_SLACK:
        return True
    return length >= width - _OPEN_SENTENCE_SLACK and not _SENTENCE_END_RE.search(line)


def _printed_length(line: str) -> int:
    """O comprimento da linha na coluna impressa; o marcador de pagina nao esta no livro.

    Ele traz o nome do arquivo, que passa facil de cem letras: contado, virava a
    linha mais larga do trecho, e nenhuma linha do livro batia mais na margem.
    """
    return 0 if PAGE_MARK_RE.match(line.lstrip()) else len(line)


def _is_double_spaced(lines: list[str]) -> bool:
    """Quase todo par de linhas com texto e separado por linha em branco?"""
    gaps = blank_gaps = 0
    seen_text = pending_blank = False
    for line in lines:
        if not line.strip():
            pending_blank = seen_text
            continue
        if seen_text:
            gaps += 1
            blank_gaps += int(pending_blank)
        seen_text, pending_blank = True, False
    return gaps >= 3 and blank_gaps >= 0.8 * gaps


def join_wrapped_lines(lines: list[str]) -> list[str]:
    """Remonta os paragrafos quebrados pela largura da coluna impressa."""
    meaningful = [line for line in lines if line.strip()]
    width = max((_printed_length(line) for line in meaningful), default=0)
    if width < _MIN_COLUMN_WIDTH:
        # Trecho pequeno, ou texto digitado a mao: sem margem para consultar,
        # cada linha vale por um paragrafo. Juntar seria adivinhar.
        return meaningful
    return _join_at_margin(lines, width)


def _join_at_margin(lines: list[str], width: int) -> list[str]:
    joined: list[str] = []
    # A pergunta e sempre sobre a **ultima linha fisica**, nunca sobre o
    # paragrafo ja remontado: juntar duas linhas cheias da uma cadeia com o
    # dobro da largura, e a partir dai tudo "bate na margem" e o documento
    # inteiro vira um paragrafo so.
    last_physical = ""
    # Linha em branco e fim de paragrafo: antes ela era jogada fora e so a
    # margem decidia -- depois da linha mais larga do trecho, o paragrafo
    # seguinte (uma regressao `8.f4 ...`) era colado nela (L-03). A excecao e
    # o texto em espaco duplo (PDF que poe linha em branco entre **todas** as
    # linhas, ate no meio da frase): ali uma linha em branco sozinha nao diz
    # nada, e so duas ou mais seguidas separam paragrafos.
    # Com o paragrafo inteiro numa linha, a linha em branco entre eles e o fim de paragrafo mesmo.
    breaking_run = 2 if width <= _MAX_COLUMN_WIDTH and _is_double_spaced(lines) else 1
    blank_run = 0
    for line in lines:
        if not line.strip():
            blank_run += 1
            continue
        after_blank = blank_run >= breaking_run
        blank_run = 0
        if joined and not after_blank and _continues_paragraph(joined[-1], last_physical, line, width):
            joined[-1] = f"{joined[-1]} {line}"
        else:
            joined.append(line)
        last_physical = line
    return joined


def _continues_paragraph(paragraph: str, last_physical: str, line: str, width: int) -> bool:
    # Um rotulo ou um separador **sempre** abre paragrafo, por mais que a
    # linha anterior tenha batido na margem. Sem esta guarda, o `B)` que
    # vem depois de uma linha cheia era engolido por ela e o grupo inteiro
    # perdia um nivel. O ramo minusculo (`a)`, `b)`) abre pela mesma razao: o
    # livro o imprime em linha propria, e a linha de cima bate na margem o
    # tempo todo -- na pagina 15 do Hansen ela engolia o `a)` **e** o lance que
    # o anuncia. Quem decide se o ramo vira variante e `_branch_group`, no
    # paragrafo; aqui so se respeita a quebra que o livro escreveu.
    if LABEL_RE.match(line) or _BRANCH_RE.match(line) or _is_separator(line):
        return False
    # ... e o separador tambem **fecha** o seu. Ele e uma linha inteira que
    # `_strip_lines` escreve, nao prosa que a coluna impressa quebrou, entao a
    # margem nao tem o que dizer sobre ele. Um titulo comprido
    # (`=== Exercício 12 — Chapter 7: ... ===`) bate na margem, colava a linha
    # de baixo em si, e com isso o `===` final deixava de terminar a linha: o
    # separador virava prosa e o corte de partida se perdia.
    if _is_separator(last_physical):
        return False
    # Delimitador aberto nao atravessa paragrafo. `15.Bxf6 [15.Bb7 Rb8=` cai
    # exatamente na folga da margem e termina num `=`, que sao os dois
    # sinais de fim de paragrafo -- mas a variante embutida continua na
    # linha de baixo, e o `]` dela ficaria orfao. O `(` da pagina que
    # **escreve** parenteses vale o mesmo: partido em dois paragrafos, nenhuma
    # das metades fecha e `_settle_parens` devolve as duas a prosa -- e com uma
    # palavra ao lado elas entram no comentario, calando a variante inteira.
    if _unclosed(paragraph, "[", "]") or _unclosed(paragraph, "(", ")"):
        return True
    if not _reaches_margin(last_physical, width):
        return False
    # A margem e um sinal de **tipografia**, e ela sozinha nao sabe que a linha
    # de baixo recomecou a analise.
    return not _restarts_the_analysis(paragraph, line)


def _unclosed(paragraph: str, opener: str, closer: str) -> bool:
    """O paragrafo abriu o delimitador e nao o fechou -- ou seja, ele continua na linha de baixo."""
    printed = PAGE_MARK_RE.sub("", paragraph)  # `(` no nome do arquivo nao e do livro
    return printed.count(opener) > printed.count(closer)


#: O paragrafo parou no meio da frase: ele acaba numa palavra (letra), numa
#: virgula ou nos dois-pontos que anunciam a linha de baixo. Frase aberta e o
#: unico desmentido confiavel do recomeco: a linha que vem abaixo dela e a
#: continuacao da propria frase, e a notacao dentro dela e citacao. O digito, o
#: `+`, o `#`, o `=` e os sinais de avaliacao (`±`, `⩱`, `©`) ficam de fora de
#: proposito -- um paragrafo que acaba neles acaba num **lance**.
_ENDS_MID_SENTENCE_RE = re.compile(r"[,:]$|[^\W\d_]$")


def _restarts_the_analysis(paragraph: str, line: str) -> bool:
    """A linha abre com um lance numerado que o paragrafo **ja passou**?

    O livro imprime o lance da partida em linha propria (`15.Rad1!` na pagina 15
    do Hansen), e a linha de cima bate na margem: colados, a ancora cai no fim
    de um paragrafo que ja correu ate o lance 21, o analisador nao pode joga-la
    ali e descarta o trecho inteiro. Voltar atras e o mesmo sinal que a regra 6
    da espinha ja usa entre paragrafos (`_continues`), so que aqui ele chega
    antes -- enquanto ainda ha dois paragrafos para separar.

    A frase aberta manda mais que o numero: "We will explore the" seguido de
    `1.d4 e6 2.Nf3 f5 move order in more detail` e uma frase so, partida pela
    coluna, e o lance dentro dela e citado, nao jogado.
    """
    head = _LEADING_NUMBER_RE.match(line)
    ply = _numbered_ply(head) if head else None
    last = _last_move_number(paragraph) if ply is not None else None
    if ply is None or last is None or _ply_order(ply) >= _ply_order(last):
        return False
    return _ENDS_MID_SENTENCE_RE.search(paragraph.rstrip()) is None


def _is_separator(line: str) -> bool:
    """`=== Exercício 3 ===`: o separador de partida que `_strip_lines` escreve."""
    return line.startswith("===") and line.endswith("===")


#: O numero de pagina no fim de uma entrada de indice: o `24` de `B) 3.Nf3 Game
#: 1 24`. A corrida de quatro digitos e a de `_BARE_NUMBER_RE`, e pela mesma
#: razao -- numero de pagina nenhum passa de quatro algarismos. A borda da
#: esquerda e o que separa o numero **solto** do algarismo que faz parte do
#: lance ou do resultado: `8.b4` e `7.c5 Be7 8.b4` acabam no lance, `O-O` no
#: roque e `1–0` no resultado, com o travessao do livro ou o menos de tipografo.
_INDEX_PAGE_RE = re.compile(r"(?<![\w.\-–−])\d{1,4}\s*$")


def _is_index_entry(label: str, body: str) -> bool:
    """A linha e uma entrada do indice do livro, e nao a linha a jogar?

    O livro de abertura abre cada capitulo pelo sumario das variantes dele, e
    repete o sumario inteiro no fim do volume (*Playing the Stonewall Dutch*,
    paginas 36, 106, 151, 199, 223, 310, 407, 453, 492, 569 e 618 a 623). Cada
    entrada e um rotulo, os lances que levam aquela secao e o **numero da
    pagina** onde ela esta: `B) 3.Nf3 Game 1 24`, `C41) 10...exd5!? 152`.

    O numero de pagina no fim e o que a separa de um titulo de secao, e separa
    sem sobreposicao: nos quatro livros da auditoria, 260 linhas com rotulo
    acabam em numero solto e **todas** as 260 estao nessas vinte paginas; as
    outras 151 linhas com rotulo do *Stonewall*, e todas as dos outros tres
    livros, acabam em lance. Lida como movetext, a entrada levava os lances do
    sumario para a linha -- `5.Bf4!? ( ... 5.Nf3 c6 6.0-0 Bd6 60 7.Bf4 ... ) ...`
    na pagina 106 -- e empurrava a linha do capitulo (`1.d4 e6 2.c4 f5 3.g3`)
    para dentro de uma variante. Os numeros de pagina ficavam de lance a lance
    (decisao do dono, 2026-12-09: "indice vira comentario").
    """
    return bool(label) and _INDEX_PAGE_RE.search(body) is not None


def _branch_head_ply(paragraph: str) -> tuple[int, bool] | None:
    """O meio-lance numerado em que o ramo **comeca**, ou None quando ele comeca em prosa."""
    body = paragraph[match.end() :] if (match := _BRANCH_RE.match(paragraph)) else paragraph
    return _numbered_ply(found) if (found := _LEADING_NUMBER_RE.match(body)) else None


def _branch_group(paragraphs: list[str]) -> frozenset[int]:
    """Quais paragrafos sao a lista de ramos que o livro rotulou com letra minuscula.

    `15.Rad1, and now: a) 15...Qxa4 b) 15...Nxf3+ c) 15...Bd5` -- o livro corta
    a analise de uma partida em ramos e os rotula com letra minuscula. Cada ramo
    e uma alternativa no meio-lance seguinte ao lance que os anuncia, e nenhum
    ganhava ancora propria: lidos em sequencia, os tres davam tres meios-lances
    do mesmo numero na mesma linha.

    A mesma tipografia serve a **enumeracao de prosa**, e o livro de texto a usa
    muito mais: "a) ganho material; b) ruptura do contato". Lida como ramo, ela
    viraria variante sem lance nenhum dentro. Quem separa as duas e o que o ramo
    escreve na cabeca, e separa sem sobreposicao nos quatro livros da auditoria:
    das 16 corridas de rotulo minusculo, **2** tem dois ou mais ramos que
    comecam no mesmo meio-lance numerado (paginas 15 e 25 do Hansen) e 14 nao
    tem nenhum ramo comecando em lance -- 12 no *Meu Sistema*, todas prosa, e 2
    no *Stonewall*, que nomeiam o lance dentro da frase ("The most solid is
    16...a5"). A corrida da pagina 111 do *Stonewall* tem um ramo so comecando
    em lance, e por isso tambem fica de fora: um ramo sozinho nao e lista.

    A corrida inteira entra ou fica inteira de fora, porque e um objeto
    tipografico so. Na pagina 15 o ramo `a)` comeca numa prosa que o leitor de
    PDF estragou ("the cannot be captured 15...Qxa4"), e ainda assim o lance
    dele e o mesmo 15.o das pretas dos outros dois.
    """
    marked: set[int] = set()
    run: list[int] = []
    for index, paragraph in enumerate([*paragraphs, ""]):
        if _BRANCH_RE.match(paragraph):
            run.append(index)
            continue
        plies = Counter(ply for i in run if (ply := _branch_head_ply(paragraphs[i])) is not None)
        if len(run) > 1 and plies and max(plies.values()) > 1:
            marked |= set(run)
        run = []
    return frozenset(marked)


def _split_label(paragraph: str, *, branch: bool) -> tuple[str, str]:
    """`(rotulo, corpo)` do paragrafo; `("", paragrafo)` quando ele nao tem rotulo.

    `branch` diz qual rotulo perguntar: o ramo de letra minuscula (`a)`), que
    `_branch_group` ja decidiu ser lista de ramos, ou o rotulo de secao
    (`LABEL_RE`). Um paragrafo nunca e os dois.
    """
    match = (_BRANCH_RE if branch else LABEL_RE).match(paragraph)
    return (match.group(1), paragraph[match.end() :]) if match else ("", paragraph)


#: A resposta das pretas sem numero, sozinha na linha: `hxg6`, `Nfxd7`, `Ke7`, `0-0`. As
#: letras de peca sao as do SAN ingles e as dos livros ibericos (`D`, `T`, `C`).
_LONE_REPLY_RE = re.compile(
    r"^(?:[KQRBNDTCA]?[a-h]?[1-8]?x?[a-h][1-8](?:=?[QRBNDTC])?|O-O(?:-O)?|0-0(?:-0)?)[+#†]?[!?]*$"
)

#: O paragrafo que acaba no lance das brancas, ainda sem a resposta: `... 14.Bxg6+`.
_ENDS_IN_WHITE_MOVE_RE = re.compile(r"(?<![\w.])\d{1,3}\.\s*[^\s.]\S*$")


def _rejoin_lone_replies(paragraphs: list[str]) -> list[str]:
    """A resposta das pretas que a coluna estreita deixou sozinha na linha volta ao lance das brancas.

    No *Meu Sistema* a coluna e estreita, e o livro imprime o par de lances partido em duas
    linhas curtas: `14.Bxg6+` numa, `hxg6` na de baixo, `15.Qxg6+` na seguinte. Linha curta
    nao bate na margem, e cada uma virava um paragrafo -- o `hxg6` sozinho no dele, sem lance
    vizinho, ia para a prosa como `{hxg6}`, e a linha seguia sem a resposta das pretas.
    """
    rejoined: list[str] = []
    for paragraph in paragraphs:
        if rejoined and _LONE_REPLY_RE.match(paragraph) and _ENDS_IN_WHITE_MOVE_RE.search(rejoined[-1]):
            rejoined[-1] = f"{rejoined[-1]} {paragraph}"
        else:
            rejoined.append(paragraph)
    return rejoined


def _to_chunks(lines: list[str]) -> list[_Chunk]:
    """Junta as linhas em paragrafos logicos, cortando em cada rotulo."""
    chunks: list[_Chunk] = []
    pending_separator = ""

    paragraphs = _rejoin_lone_replies([line.strip() for line in join_wrapped_lines(lines)])
    branches = _branch_group(paragraphs)
    for index, stripped in enumerate(paragraphs):
        if _is_separator(stripped):
            pending_separator = stripped
            continue

        label, body = _split_label(stripped, branch=index in branches)
        if _is_index_entry(label, body):
            # Rotulo nenhum: a entrada nao e um no da arvore do livro, e o
            # texto dela segue como a pagina o escreveu, `A)` incluido.
            chunks.append(_Chunk(label="", text=stripped, separator=pending_separator, listing=True))
            pending_separator = ""
        elif body.strip():
            chunks.append(_Chunk(label=label, text=body, separator=pending_separator))
            pending_separator = ""

    if pending_separator:
        # Separador na ultima linha do trecho, sem paragrafo depois dele. E o
        # caso de toda partida que o livro intitula: `=== Game 9 ===` e seguido
        # pelo bloco `[White "..."]`, e a linha de cabecalho abre **outro**
        # trecho (`_split_regions`). Pendurado so no proximo paragrafo, o
        # separador sumia calado e o titulo da partida ia com ele.
        chunks.append(_Chunk(label="", text="", separator=pending_separator))

    return chunks


# ----------------------------------------------------------------------
# Etapa 2 -- dentro do paragrafo: colchetes e prosa
# ----------------------------------------------------------------------


@dataclass(frozen=True)
class _Brackets:
    """O paragrafo com os colchetes virados parenteses, e onde ficou cada `(` novo.

    As posicoes sao o que liga o colchete ao veredito de `_settle_parens`, que
    so corre depois: quem conta a estatistica e o grupo que **sobrou** variante,
    nao o `[` que a pagina escreveu.
    """

    text: str
    #: Posicao, em `text`, de cada `(` que esta etapa escreveu.
    openers: frozenset[int]


def _brackets_to_parens(text: str, report: BookImportReport) -> _Brackets:
    """`[A; B]` -> `( A ) ( B )`, sem tocar em `[Event "..."]`, `[%cal]` nem em comentario.

    O colchete protegido e o comentario sao copiados **inteiros**: antes o `[`
    de um `[%cal Ge4]` era poupado mas o `]` dele virava `)` e fechava a
    variante no meio, e colchetes dentro de `{...}` viravam variante (L-16).
    """
    out: list[str] = []
    openers: list[int] = []
    depth = 0
    index = 0

    while (found := _BRACKET_EVENT_RE.search(text, index)) is not None:
        start = found.start()
        out.append(text[index:start])
        index = _verbatim_end(text, start)
        if index > start:
            out.append(text[start:index])
            continue
        char = text[start]
        index = start + 1
        if char == "[":
            depth += 1
            openers.append(len(out))
            out.append("(")
        elif char == "]" and depth > 0:
            depth -= 1
            out.append(")")
        elif char == ";" and depth > 0:
            # Dentro de colchete, `;` separa linhas irmas -- fecha uma e
            # abre a proxima, no mesmo ponto de ancoragem.
            out.append(") ")
            openers.append(len(out))
            out.append("(")
        else:
            out.append(char)
    out.append(text[index:])

    if depth:
        report.notes.append(f"{depth} colchete(s) sem fechamento; foram fechados no fim do parágrafo.")
        out.append(")" * depth)

    return _Brackets("".join(out), _piece_starts(out, openers))


def _piece_starts(pieces: list[str], wanted: list[int]) -> frozenset[int]:
    """Onde comeca, no texto que `pieces` junta, cada peca cujo indice esta em `wanted`."""
    starts: list[int] = []
    position = 0
    for piece in pieces:
        starts.append(position)
        position += len(piece)
    return frozenset(starts[index] for index in wanted)


#: O que `_brackets_to_parens` precisa olhar; o resto do texto e copiado como esta.
_BRACKET_EVENT_RE = re.compile(r"[{\[\];]")


def _verbatim_end(text: str, start: int) -> int:
    """Fim do comentario ou do colchete protegido que abre em `start`; o proprio `start` se nao abre nenhum."""
    if text[start] == "{":
        return comment_span_end(text, start)
    if text[start] == "[" and _PROTECTED_BRACKET_RE.match(text[start:]):
        close = text.find("]", start)
        return close + 1 if close != -1 else len(text)
    return start


@dataclass
class _Tok:
    #: `verbatim` e o unico que nenhuma etapa seguinte reclassifica: `[Event
    #: "..."]` e `[%cal Ge4]` tem de sair como entraram, e um deles dado por
    #: `notation` ainda cairia na regra de citacao -- um `[%cal]` entre duas
    #: palavras conta como lance solto, e lance solto no meio de frase volta a
    #: prosa, de volta ao `{}` que este token existe para evitar.
    kind: str  # 'notation' | 'san' | 'nag' | 'prose' | 'verbatim'
    text: str
    #: Onde o token comeca no paragrafo -- e por onde a contagem de colchetes
    #: reencontra o `(` que `_brackets_to_parens` escreveu.
    start: int = 0
    #: Parentese que o paragrafo nao casou: `wins a pawn, as the line in C)
    #: above also shows.` e `the trap (see the diagram below.` -- as duas formas
    #: que o livro imprime. Quem marca e `_settle_parens`, porque e ele que ja
    #: faz a conta do par; e e por aqui que a regra de citacao reconhece o
    #: rotulo escrito no meio da frase (`_announced_by_a_label`).
    unpaired: bool = False


#: A ordem importa: e a mesma da alternancia de `_token_re`. `lastgroup` nao
#: serve aqui porque `atom` tem grupos nomeados dentro dele e o `re` devolve
#: o mais interno que casou, nao o da alternativa.
_TOKEN_GROUPS = ("brace", "protected", "paren", "result", "atom", "desc", "number", "nag", "space", "other")


def _matched_group(match: re.Match) -> str:
    for name in _TOKEN_GROUPS:
        if match.group(name) is not None:
            return name
    return "other"


def _is_a_move(match: re.Match) -> bool:
    """O casamento e um **lance** -- algebrico ou descritivo -- e nao numero solto, parentese, resultado ou palavra."""
    group = _matched_group(match)
    return group == "atom" or (group == "desc" and _reads_as_descriptive(match.group("dsan")))


def _token_kind(match: re.Match) -> str:
    """O papel do token: `notation`, `san`, `nag`, `prose` ou `verbatim` -- vazio para o espaco, que nao vira token."""
    group = _matched_group(match)
    if group == "space":
        return ""
    if group == "protected":
        return "verbatim"
    if group in {"brace", "paren", "number", "result"}:
        return "notation"
    if group in {"atom", "desc"}:
        if not _is_a_move(match):
            # Palavra que tinha forma de lance descritivo e a tabela recusou
            # (`N.o`, `P-K9`): volta a prosa, com o mesmo texto que o grupo
            # `other` lhe daria.
            return "prose"
        # Numero de lance grudado nao deixa duvida; lance solto ainda pode ser
        # uma casa citada na prosa ("thanks to the e5 weakness").
        return "notation" if match.group("num" if group == "atom" else "dnum") else "san"
    return "nag" if group == "nag" else "prose"


def _guarded_number_tokens(match: re.Match) -> list[_Tok]:
    """O numero que a palavra antes dele nega, em prosa; vazio quando ele e numero de lance mesmo.

    Duas formas da pagina chegam aqui, e para as duas quem decide e a guarda do
    normalizador -- uma lista de palavras so no programa.

    O numero **solto**, que o livro escreve com o ponto da frase colado:
    `Chapter 6.`, `Final 9.`, `Game 11.`. Ele nao e lance nenhum, entao volta
    inteiro a prosa. Lido como lance, ele chegava ao movetext **atras** do numero
    corrente, e numero para tras o parser le como citacao: a citacao ia dali ate a
    partida retomar e os lances que ela colhesse saiam da linha -- 57 num trecho
    do *100 Finais*, 29 no *Stonewall*.

    E o numero **sem ponto** grudado num lance descritivo: `diagrama 12 P4R` tem
    lance -- `P4R` --, mas nao tem numero de lance. Inteiro, o atomo chegava ao
    movetext como `12 P4R` e o diagrama virava o lance 12 da partida. Partido, o
    numero volta a prosa e o lance fica solto, que e exatamente onde a regra 3
    decide por vizinhanca -- a guarda nega o numero, nao o lance.

    O numero **com** ponto grudado num lance nao passa por aqui, de proposito:
    `Por exemplo 10.Nd4 11.c3` e `a variante 1.d4 d5` sao linhas de verdade, e o
    numero de `o lance 2.exd5` e numero de lance mesmo -- o do lance que a frase
    nomeia. Quem julga essa forma e a regra de citacao, que olha a corrida
    inteira: `o lance 40.f4 e fraco devido a 40...g5 41.g3` cita uma **linha**, e
    tirar dela so a cabeca e pior do que deixa-la (veja `_is_citation`).
    """
    if _matched_group(match) == "number":
        return [_Tok("prose", match.group(0), match.start())] if _guarded_number(match.string, match.start()) else []
    number = match.group("dnum")
    if number is None or "." in number or not _is_a_move(match):
        return []
    text, start = match.string, match.start("dnum")
    if not _guarded_number(text, start):
        return []
    return [
        _Tok("prose", number, start),
        _Tok("san", text[match.start("dsan") : match.end()], match.start("dsan")),
    ]


@lru_cache(maxsize=16)
def _garbled_move_re(locale: str) -> re.Pattern[str]:
    """A palavra com forma de lance lido errado: `Rte1`, `Qte2`, `Bxx4`, `Re11`, `e44`.

    Letra de peca seguida de minuscula, ou coluna, e depois a fila -- o que
    nenhuma palavra de prosa tem. A peca sem minuscula fica de fora: `B12` e
    `C2` sao rotulo e secao do livro, e o rotulo citado na frase nao e lance.
    A fila lida como letra (`RfS`, `Rel`) tambem e lance lido errado.
    O numero grudado (`6.Rte1`) vem no grupo `num`, como no atomo.
    """
    pieces = _piece_letters(locale)
    return re.compile(
        r"(?P<num>\d{1,3}\.(?:\.\.)?)?"
        rf"(?:(?:[{pieces}][a-z]{{1,3}}|[a-h][a-z]{{0,3}})[1-9]\d?(?:=?[{pieces}])?[+#]?"
        rf"|{MISREAD_RANK_RE.pattern}|{MISREAD_RANK_WORD_RE.pattern})[!?]*[,;:.]?"
    )


def _classify(text: str, locale: str) -> list[_Tok]:
    tokens: list[_Tok] = []
    for match in _token_re(locale).finditer(text):
        kind = _token_kind(match)
        if not kind:
            continue
        garbled = _garbled_move_re(locale).fullmatch(match.group(0)) if kind == "prose" else None
        if garbled:
            # O lance torto ia para o comentario calado, e o lance sumia do PGN.
            # Com numero grudado ele e notacao, como o atomo; solto, so entra
            # na linha se encostar em notacao. La o analisador o marca como nao
            # reconhecido, com sugestao.
            kind = "notation" if garbled.group("num") else "san"
        guarded = _guarded_number_tokens(match)
        if guarded:
            tokens += guarded
        else:
            tokens.append(_Tok(kind, match.group(0), match.start()))
    return tokens


def _settle_parens(tokens: list[_Tok]) -> None:
    """Parentese de prosa volta a ser prosa; so o par que delimita uma linha fica notacao.

    O `(` da frase e o `(` da variante sao o mesmo caractere, entao `_token_re`
    nao tem como separa-los -- e nenhuma regra sobre um parentese **sozinho**
    separa. Quem decide e o **par**, por duas condicoes.

    A primeira nao e heuristica nenhuma: parentese que nao fecha nao delimita
    nada. `wins a pawn, as the line in C) above also shows.` e `the trap (see
    the diagram below.` sao as duas formas que o livro imprime, e as duas
    deixavam o PGN desequilibrado -- a primeira fechava a variante irma no meio
    da frase e ainda sobrava um `)`, e o editor recebia arvore quebrada.

    A segunda olha dentro do par: uma variante tem lance, e lance com numero
    grudado nao deixa duvida (`( 8...b5 9.f3 )`). `the knight (on b3) was badly
    placed` nao tem nenhum -- `b3` ali e casa citada, nao lance --, e o par
    inteiro volta a prosa, com a frase inteira num comentario so.

    Decidir por par, e nao por caractere, e o que mantem o resto equilibrado:
    de cada par, ou os dois sao notacao, ou nenhum e.
    """
    opened: list[int] = []
    to_prose: list[int] = []

    for index, token in enumerate(tokens):
        if token.kind != "notation":
            continue
        if token.text == "(":
            opened.append(index)
        elif token.text == ")":
            if not opened:
                to_prose.append(index)
                tokens[index].unpaired = True
                continue
            start = opened.pop()
            if not _holds_a_line(tokens, start, index):
                to_prose += [start, index]

    for index in to_prose + opened:
        tokens[index].kind = "prose"
    for index in opened:
        tokens[index].unpaired = True


def _holds_a_line(tokens: list[_Tok], start: int, end: int) -> bool:
    """O par guarda notacao propria -- lance numerado, numero de lance ou comentario ja escrito?

    Os parenteses de dentro nao contam: cada par tem de ter o seu, senao
    `(on b3)` herdaria a variante de verdade que estivesse aninhada nele.
    """
    return any(token.kind == "notation" and token.text not in "()" for token in tokens[start + 1 : end])


def _heads_a_printed_label(tokens: list[_Tok], index: int) -> bool:
    """O token e o **corpo** de um rotulo que o livro escreveu no meio da frase: o `A2` de `A2) 8.Bb2`?

    O lugar unico da forma `<corpo>)` dentro da frase, lido por duas etapas que
    nao poderiam discordar: `_promote_adjacent_moves`, para nao ler o corpo como
    lance, e `_announced_by_a_label`, para nao jogar o lance que ele anuncia.

    Nao olha a classe do token do corpo, de proposito. Quem pergunta primeiro e
    a promocao, e la o corpo ainda e um candidato a lance solto (`san`): exigir
    `prose` ali seria perguntar depois da resposta.

    As tres condicoes sao da tipografia, e as duas ultimas sao as de
    `_announced_by_a_label`, de onde vieram:

    - o corpo tem a forma do rotulo (`_LABEL_HEAD_RE`, a mesma de `LABEL_RE`);
    - o `)` e um que o paragrafo **nao abriu** (`unpaired`), que e como o livro
      escreve o rotulo no meio da frase;
    - o `)` tem **espaco** depois dele, que e o que `LABEL_RE` tambem exige na
      cabeca da linha.
    """
    if index + 2 >= len(tokens):
        return False
    closer, following = tokens[index + 1], tokens[index + 2]
    return (
        _LABEL_HEAD_RE.fullmatch(tokens[index].text) is not None
        and closer.kind == "prose"
        and closer.text == ")"
        and closer.unpaired
        and following.start > closer.start + len(closer.text)
    )


def _promote_adjacent_moves(tokens: list[_Tok]) -> None:
    """Um lance solto e notacao se **encostar** em notacao.

    E o que separa `Nfd7` de `9...dxe5 10.fxe5 Nfd7` -- que e lance -- de
    `Nxe6` em "White threatens both Nxe6 and Nd5" -- que e prosa. Sozinha,
    nenhuma regra local acerta os dois; a vizinhanca acerta.

    O corpo do rotulo nao entra na conta da vizinhanca, por mais que encoste no
    lance: `A2` tem a forma de um lance solto, e na frase que anuncia as secoes
    (`A1) 8.a4, A2) 8.Bb2`) ele encosta no lance do rotulo anterior -- a virgula
    nao e vizinha (`_MOVE_SEPARATORS`). Promovido, levava consigo o `)` do
    proprio rotulo, que sozinho nao casa com parentese nenhum e o fim da
    montagem devolvia como `{)}`; e deixava `_announced_by_a_label` sem a
    cabeca de prosa que ela pede, de modo que o lance anunciado entrava na
    linha. Sao 11 corpos assim nos quatro livros da auditoria, todos no
    *Stonewall* e todos rotulo de secao; os outros 376 ja ficavam prosa por
    terem palavra, e nao lance, de um dos lados.
    """
    changed = True
    while changed:
        changed = False
        for index, token in enumerate(tokens):
            if (
                token.kind == "san"
                and not _heads_a_printed_label(tokens, index)
                and _touches_notation(tokens, index)
                and not _is_a_loose_word(tokens, index)
            ):
                token.kind = "notation"
                changed = True

    for token in tokens:
        if token.kind == "san":
            token.kind = "prose"
    _settle_nags(tokens)


def _settle_nags(tokens: list[_Tok]) -> None:
    """Um `!` ou um `=` herda o que vier antes dele: depois de lance e avaliacao, depois de prosa e pontuacao."""
    for index, token in enumerate(tokens):
        if token.kind == "nag":
            previous = tokens[index - 1].kind if index else "prose"
            token.kind = previous if previous in {"notation", "prose"} else "prose"


#: Os tokens ao lado dos quais um lance solto e lance. O colchete protegido
#: ancora como notacao, por mais que nenhuma etapa o reclassifique: `1.e4 [%cal
#: Ge2e4] c5` tem o comando **dentro** da linha, e sem isto o `c5` do outro lado
#: dele perdia a vizinhanca e saia num comentario so para ele.
_ANCHORS = frozenset({"notation", "verbatim"})

#: A pontuacao com que o livro iberico separa os dois lances do par: `1. C3C!,
#: DxP; 2. T7AD, TD1C`. Entre lances ela nao e vizinha de ninguem -- contada como
#: prosa, ela deixava o lance das pretas sem nenhum vizinho de notacao e ele
#: saia num comentario so para ele, metade da pagina de Pachman. O parentese
#: fica de fora de proposito: `the knight (on b3) was badly placed` tem o `)`
#: colado na casa citada, e pular o parentese ali daria a `b3` a vizinhanca da
#: linha de verdade que vem depois dele.
_MOVE_SEPARATORS = frozenset(",;")


def _not_a_neighbour(token: _Tok) -> bool:
    """O token nao conta como vizinho: NAG colado no lance, o `e.p.` dele, ou a pontuacao entre dois lances."""
    if token.kind == "prose":
        return token.text in _MOVE_SEPARATORS or EN_PASSANT_MARK_RE.fullmatch(token.text) is not None
    return token.kind == "nag"


def _touches_notation(tokens: list[_Tok], index: int) -> bool:
    """O vizinho de um dos lados, pulando NAG e pontuacao de separacao, ancora o lance?"""
    before = next((tokens[i] for i in range(index - 1, -1, -1) if not _not_a_neighbour(tokens[i])), None)
    after = next((tokens[i] for i in range(index + 1, len(tokens)) if not _not_a_neighbour(tokens[i])), None)
    return (before is not None and before.kind in _ANCHORS) or (after is not None and after.kind in _ANCHORS)


def _is_a_loose_word(tokens: list[_Tok], index: int) -> bool:
    """O `Tal` de `12.Cf3 Tal lance perde.`: forma de Ta1 mal lido, mas com prosa de um dos lados.

    O `Rel` de `24.Re3 Rel 25.h3` tem lance antes, e lance ou o fim do paragrafo depois.
    """
    if not MISREAD_RANK_WORD_RE.fullmatch(tokens[index].text.rstrip("!?,;:.")):
        return False
    around = [tokens[i].kind for i in (index - 1, index + 1) if 0 <= i < len(tokens)]
    return index == 0 or "prose" in around


#: Ate quantos lances seguidos, cercados de prosa dos dois lados, ainda sao
#: uma **citacao** e nao uma linha. "transposes to the 6.Be3 e6 variation"
#: tem dois; uma linha de verdade tem cinco, dez, vinte.
_CITATION_RUN_LIMIT = 2

#: Ate quantas palavras antes de um lance ainda sao um conector de variante
#: ("After", "or", "e.g.", "with the idea of") e nao uma frase.
_CONNECTOR_WORD_LIMIT = 3


def _demote_citations(tokens: list[_Tok], report: BookImportReport) -> None:
    """Lance citado no meio de uma frase volta a ser prosa.

    O livro escreve "transposes to the 6.Be3 e6 variation" e "White
    threatens both Nxe6 and Nd5": ali `6.Be3` e `Nxe6` nao sao lances a
    jogar, sao o assunto da frase. Deixa-los como lance quebra a linha e
    enche o painel de alertas; devolve-los a prosa preserva o texto inteiro
    dentro do comentario, que e o modo de errar que nao perde nada.

    Duas condicoes contem a regra, e as duas vieram de contra-exemplos do
    proprio livro:

    - a linha ja tem de ter **comecado** naquele nivel, e a corrida nao pode
      estar continuando-a. `[After 16.Bg2?! e5!µ White doesn't...]` tem prosa
      dos dois lados e mesmo assim e uma variante de verdade -- porque
      `16.Bg2` e o primeiro lance dali.
    - a borda conta como notacao: `B) 8.Bh4? falls into a trap: 8...Nxe4!µ`
      termina em lance, e lance no fim do paragrafo nao e citacao.

    O que cada nivel guarda, por isso, e o **meio-lance** que ele jogou por
    ultimo, e nao um "ja comecou": era um `bool`, e com ele a pagina que numera
    todo meio-lance perdia a continuacao anunciada na prosa -- `13.Rc1 This was
    T. Hansen - Sargissian, Yerevan 1999, and now 13...b6N= seems easiest.`
    tinha prosa dos dois lados, a linha comecada, e `13...b6` e o meio-lance
    seguinte a `13.Rc1`, nao uma citacao.
    """
    played: list[tuple[int, bool] | None] = [None]
    index = 0

    while index < len(tokens):
        token = tokens[index]
        if token.kind != "notation":
            index += 1
        elif token.text == "(":
            played.append(None)
            index += 1
        elif token.text == ")":
            if len(played) > 1:
                played.pop()
            index += 1
        else:
            index = _settle_run(tokens, index, played, report)


def _settle_run(tokens: list[_Tok], index: int, played: list[tuple[int, bool] | None], report: BookImportReport) -> int:
    """A sequencia de lances que comeca em `index` volta a prosa se for citacao; devolve onde ela acaba."""
    if _named_by_a_position_caption(tokens, index):
        # So a cabeca: o resto da corrida e a linha que o livro joga dali. E a linha continua
        # do lance nomeado, que o diagrama ja mostra jogado.
        tokens[index].kind = "prose"
        report.stats["citations"] += 1
        played[-1] = _token_ply(tokens[index])
        return index + 1
    end = index
    while end < len(tokens) and tokens[end].kind == "notation" and tokens[end].text not in "()":
        end += 1
    if _is_citation(tokens, index, end, played[-1]):
        for item in tokens[index:end]:
            item.kind = "prose"
        report.stats["citations"] += 1
    elif end > index:
        played[-1] = _last_ply(tokens[index:end]) or played[-1]
    return max(end, index + 1)


def _named_by_a_position_caption(tokens: list[_Tok], index: int) -> bool:
    """O lance e o da legenda `Posição após 6.Bd2`, o que levou a posicao do diagrama?

    A legenda nomeia o lance que o diagrama **ja mostra jogado** (`position_caption`): 22
    partidas do *Meu Sistema* caiam nele, cada uma com a linha arrastada atras. A regra geral de
    citacao nao o alcanca, porque o lance costuma ser o meio-lance seguinte da linha de cima, e
    por isso parece continua-la.

    So o lance numerado conta, e so ele sai da corrida: em `Posição após 4.e5 4...Ne4!` o
    `4...Ne4` e o primeiro lance da partida do diagrama.
    """
    if _token_ply(tokens[index]) is None:
        return False
    return ends_in_a_position_caption(" ".join(token.text for token in tokens[max(0, index - _CAPTION_WORDS) : index]))


def _last_ply(run: list[_Tok]) -> tuple[int, bool] | None:
    """O ultimo meio-lance **numerado** da corrida, ou None quando nenhum token dela traz numero.

    Numerado, e nao contado: `13.Rc1 Nfd7` para em `13.`, e o nivel fica
    sabendo um meio-lance a menos do que jogou. E de proposito -- contar os
    lances sem numero aqui seria uma segunda escrita do `_line_plies`, que faz
    essa conta no texto montado. A pagina que numera todo meio-lance, que e a
    forma pela qual a regra existe, nao passa por isto.
    """
    return next((ply for ply in map(_token_ply, reversed(run)) if ply is not None), None)


def _is_citation(tokens: list[_Tok], index: int, end: int, line_played: tuple[int, bool] | None) -> bool:
    """Lance anunciado por um rotulo no meio da frase, ou poucos lances com prosa dos dois lados."""
    if _announced_by_a_label(tokens, index):
        return True
    surrounded = index > 0 and _in_a_sentence(tokens[index - 1]) and _the_sentence_goes_on(tokens, end)
    if not surrounded or end - index > _CITATION_RUN_LIMIT:
        return False
    if line_played is not None:
        # A linha comecou neste nivel: o que decide e a numeracao da pagina --
        # o meio-lance seguinte continua a linha, qualquer outro a cita.
        return _token_ply(tokens[index]) != _next_ply(line_played)
    return _opened_by_prose(tokens, index) or _named_and_not_played_on(tokens, index, end)


#: Pontuacao e mais nada: o que o livro escreve **depois** do ultimo lance do
#: paragrafo, sem dizer mais nada sobre ele.
_ONLY_PUNCTUATION_RE = re.compile(r"^[^\w]+$")


def _the_sentence_goes_on(tokens: list[_Tok], end: int) -> bool:
    """Depois da corrida a frase continua, ou o paragrafo acabou ali?

    "a borda conta como notacao" (`_demote_citations`): lance no fim do
    paragrafo nao e citacao, porque nao ha o outro lado da frase. O ponto final
    que o livro imprime colado no lance nao abre esse outro lado -- `a) the
    cannot be captured 15...Qxa4 16.Rxd8#.` (Hansen, pagina 15) acabava ali, e
    o `.` sozinho fazia o papel da prosa que falta: a corrida inteira ia ao
    comentario, e com ela os dois meios-lances do ramo.
    """
    rest = tokens[end:]
    if not rest or all(_ONLY_PUNCTUATION_RE.match(token.text) for token in rest):
        return False
    return _in_a_sentence(rest[0])


def _token_ply(token: _Tok) -> tuple[int, bool] | None:
    """`(numero, e_das_brancas)` do lance que o token traz, ou None quando ele nao traz numero.

    Quem le o numero e `_numbered_ply`, o mesmo leitor que a montagem usa para
    pedir a ordem dos meio-lances a `_Spine` -- aqui so se aponta a forma para o
    **comeco do token**, que e onde `_token_re` grudou o numero no lance. Uma
    segunda conta de pontos aqui diria `13...b6` de uma forma na regra de prosa
    e de outra na espinha.
    """
    match = _LEADING_NUMBER_RE.match(token.text)
    return _numbered_ply(match) if match is not None else None


def _named_and_not_played_on(tokens: list[_Tok], index: int, end: int) -> bool:
    """A frase **nomeia** este lance (`O lance 3...d6`) e nao segue jogando a partir dele?

    E a terceira forma de a frase dizer que o lance e assunto dela, e existe
    porque as outras duas nao alcancam a pagina que **comeca** por essa palavra:
    o livro quebra o paragrafo antes de `O lance 3...d6 e incomodo`, de modo que
    a linha nao comecou naquele nivel e ha duas palavras de prosa na frente do
    lance -- menos que o conector de `_opened_by_prose`. Sao 37 lances assim nos
    quatro livros chegando ao movetext, 22 deles legais na posicao e portanto
    jogados sem alerta nenhum: dali em diante a linha segue um meio-lance
    adiante do livro.

    So o substantivo que nomeia **um lance** conta. O resto da tabela de
    referencia nomeia o que nao e lance, e ali o numero nem e de lance (quem o
    nega e `_guarded_number`, antes daqui); e `Por exemplo 3.Nf3 Nc6 4.Bc4`
    anuncia uma linha a jogar -- 6 casos nos quatro livros, todos linha.

    A segunda condicao separa o lance citado da **linha** citada, e e a pagina
    que a escreve: `o lance 40.f4 e fraco devido a 40...g5 41.g3` segue no
    meio-lance seguinte ao nomeado, entao ali o livro joga a partir dele e o
    numero repetido abre variante para a linha inteira
    (`regressions_to_variations`). Tirar dessa forma so a cabeca deixava
    `40...g5 41.g3` na linha de fora, onde nenhum dos dois e legal -- 5 lances
    perdidos na partida 90 do *Meu Sistema*, 13 na 119. Ja `O lance 34...Rc8 e
    imparavel.` volta a `34.Rxd4`, que e a linha retomando, e esse o livro cita.
    """
    before = tokens[index - 1]
    if before.kind != "prose" or _MOVE_NOUN_RE.fullmatch(before.text) is None:
        return False
    named = _token_ply(tokens[index])
    if named is None:
        return True
    following = next(
        (_token_ply(token) for token in tokens[end:] if token.kind == "notation" and token.text not in "()"),
        None,
    )
    return following != _next_ply(named)


def _announced_by_a_label(tokens: list[_Tok], index: int) -> bool:
    """O lance vem de um rotulo que o livro escreveu **no meio da frase**?

    `Now we have a major branching point, with A) 8.a4, B) 8.Bb2 and C) 8.Ne5
    all requiring attention.` -- a frase anuncia as secoes do capitulo e as
    nomeia pelo lance de cada uma. O lance nao e para jogar ali: a linha dele
    vem depois, debaixo do titulo que o livro lhe da na cabeca da linha
    (`A) 8.a4`). Lido como lance, o anuncio enchia a linha de meios-lances do
    mesmo numero -- `8.a4 8.Bb2 8.Ne5` e, logo abaixo, o `8.a4` do titulo, que e
    o duplicado que o dono viu (pagina 224; a pagina 107 tem o mesmo com
    `A) 5.Bf4!?`).

    O rotulo e o que decide, e sozinho: nao o que vem depois do lance nem o
    tamanho da corrida. Das 115 ocorrencias dos quatro livros, 53 tem palavra
    depois do lance, 32 um ponto, 28 uma virgula, 1 um ponto-e-virgula e 1 um
    parentese -- e nas 115 o lance nomeia uma secao. Pela virgula, a regra
    geral de citacao nem pergunta: na pagina iberica ela separa o lance das
    brancas do das pretas (`_in_a_sentence`), e e o rotulo que diz que aqui ela
    e pontuacao de frase. O tamanho tambem nao serve: 112 trazem um lance so,
    duas trazem dois e uma traz quatro (`A) 1.d4 e6 2.Nf3 f5`).

    Duas condicoes contem a regra, e as duas vieram de contraexemplos do *Meu
    Sistema*. Vivem em `_heads_a_printed_label`, que e o lugar unico da forma
    `<corpo>)` dentro da frase:

    - o `)` e um que o paragrafo **nao abriu**, que e como o livro escreve o
      rotulo no meio da frase. `(I) 1.f4 d5 2.Nf3 c5` tem o `(` ao lado, e o
      `1.f4` depois dele e lance de verdade.
    - o `)` tem **espaco** depois dele, que e o que `LABEL_RE` tambem exige na
      cabeca da linha. O livro imprime `7.Rxg7+ Q(ou K)xg7`, e a coluna quebrou
      no meio: o paragrafo de baixo comeca em `K)xg7 8.Rh1`, com o `(` na
      pagina anterior -- entao ali o `)` nao tem par mesmo. O `xg7` colado nele
      e o que diz que aquilo nao e rotulo, e sem esta condicao `xg7 8.Rh1` iam
      os dois para o comentario.
    """
    return index >= 2 and _heads_a_printed_label(tokens, index - 2)


#: Pontuacao que o livro poe **entre** lances, e nunca no fim de uma frase: o
#: parentese da variante e os separadores do par iberico. Fecham frase, e por
#: isso ficam de fora, a aspa, o ponto, os dois-pontos e os de interrogacao.
_BETWEEN_MOVES = _MOVE_SEPARATORS | frozenset("()")


def _in_a_sentence(token: _Tok) -> bool:
    """O vizinho e prosa de frase, ou so pontuacao entre lances?

    `8...Nxe4 (a known resource) 9.Bxd8` tem um `(` depois do lance, nao uma
    palavra: o lance nao esta no meio de frase nenhuma, e sem esta distincao a
    regra de citacao o levava para dentro do comentario em vez de deixa-lo na
    linha. So o parentese que `_settle_parens` devolveu a prosa cai aqui, e
    antes dela nenhum caia -- a pontuacao do fim da frase continua valendo por
    frase, como sempre valeu.

    A virgula e o ponto-e-virgula entram na mesma excecao, e pela mesma razao:
    na pagina iberica eles separam o lance das brancas do das pretas, de modo que
    **cada** lance ficava cercado de "prosa" e virava citacao. A pagina de
    Pachman chegava a sete lances dos dezenove por isto. O `e.p.` tambem: ele e do lance.
    """
    return (
        token.kind == "prose" and token.text not in _BETWEEN_MOVES and EN_PASSANT_MARK_RE.fullmatch(token.text) is None
    )


def _opened_by_prose(tokens: list[_Tok], index: int) -> bool:
    """Frase inteira antes do lance quer dizer que ele e assunto, nao continuacao.

    "Placing the queen on d2 in the 6.Bg5 Najdorf..." e prosa da primeira
    palavra a ultima. Ate tres palavras ainda e conector de variante --
    "After", "or", "e.g.", "with the idea".
    """
    leading_words = 0
    cursor = index - 1
    while cursor >= 0 and tokens[cursor].kind == "prose":
        leading_words += 1
        cursor -= 1
    return leading_words > _CONNECTOR_WORD_LIMIT


def _comment(body: str) -> str:
    """`body` dentro de `{}`, que e onde o PGN guarda texto.

    `{` e `}` dentro dele fechariam o comentario no meio, entao viram
    parenteses -- que e o que o PGN deixa passar ali.
    """
    return "{" + body.replace("{", "(").replace("}", ")") + "}"


_HAS_LETTER_RE = re.compile(r"[^\W\d_]")


def _tidy_prose(body: str) -> str:
    """Junta as palavras sem deixar espaco antes de pontuacao.

    A pontuacao do fim da frase anterior costuma sobrar na frente do
    comentario (`Ne5=. The position is...` deixa um `.` orfao); ela sai.
    """
    # O `(?!\.)` preserva a reticencia de lance das pretas dentro da prosa:
    # "the 'free' move ...h6" nao pode virar "move...h6".
    body = re.sub(r"\s+([,;:!?%)])", r"\1", body)
    body = re.sub(r"\s+\.(?!\.)", ".", body)
    # O parentese de prosa (`_settle_parens`) chega aqui como palavra solta;
    # sem isto a frase sairia "the knight ( on b3 ) was badly placed".
    body = re.sub(r"\(\s+", "(", body)
    body = re.sub(r"^[\s.,;:]+", "", body)
    return re.sub(r"\s{2,}", " ", body).strip()


def _surviving_brackets(tokens: list[_Tok], openers: frozenset[int]) -> int:
    """Quantos `[...]` do paragrafo `_settle_parens` deixou virar variante de verdade.

    `The knight [on b3] was badly placed` nao tem lance dentro, e o par inteiro
    volta a prosa: contar o `[` era prometer no sumario uma variante que o PGN
    nao tem. Chamar depois de `_settle_parens` e o que faz a conta valer.
    """
    return sum(1 for token in tokens if token.kind == "notation" and token.start in openers)


def _wrap_prose(text: str, report: BookImportReport, bracket_openers: frozenset[int], locale: str) -> str:
    """Envolve em `{}` todo trecho que nao e notacao."""
    tokens = _classify(text, locale)
    _settle_parens(tokens)
    report.stats["brackets"] += _surviving_brackets(tokens, bracket_openers)
    _promote_adjacent_moves(tokens)
    _demote_citations(tokens, report)

    parts: list[str] = []
    prose_run: list[str] = []

    def flush_prose():
        if not prose_run:
            return
        body = _tidy_prose(" ".join(prose_run))
        prose_run.clear()
        if not _HAS_LETTER_RE.search(body):
            # Pontuacao solta nao merece um comentario so para ela -- e um
            # parentese sem prosa ao lado passa cru **de proposito**, por mais
            # que `_settle_parens` o tenha dado por prosa: o par dele pode
            # estar em outro paragrafo, e so a partida inteira casa os dois.
            # Fechar esta porta aqui corta a arvore da pagina que atravessa
            # parenteses por linha em branco (medido em
            # `tests/corpus/smyslov_rudakovsky_1945.txt`, no idioma dela: 81 nos
            # -> 33). Quem nao casa nem na
            # partida fica com `_balance_parens`, no fim da montagem.
            if body:
                parts.append(body)
            return
        parts.append(_comment(body))
        report.stats["comments"] += 1

    for token in tokens:
        if token.kind == "prose":
            prose_run.append(token.text)
        else:
            flush_prose()
            parts.append(token.text)

    flush_prose()
    return " ".join(parts)


# ----------------------------------------------------------------------
# Etapa 3 -- a arvore de rotulos
# ----------------------------------------------------------------------


def label_lineage(label: str) -> list[str]:
    """`"B1.2"` -> `["B", "B1", "B1.2"]` -- a cadeia de rotulos ate a raiz."""
    head, rest = label[0], label[1:]
    lineage = [head]
    if not rest:
        return lineage

    accumulated = head
    for index, piece in enumerate(rest.split(".")):
        accumulated = f"{accumulated}{piece}" if index == 0 else f"{accumulated}.{piece}"
        lineage.append(accumulated)
    return lineage


@dataclass
class _Node:
    label: str
    text: str = ""
    children: list[_Node] = field(default_factory=list)


def _first_move_split(text: str, locale: str) -> tuple[str, str]:
    """Separa o primeiro lance do resto.

    Em PGN a variante e alternativa ao lance **anterior** a ela, entao as
    irmas de um grupo tem de entrar logo depois do primeiro lance da linha
    que continua -- e nao no fim dela.
    """
    for match in _token_re(locale).finditer(text):
        if _is_a_move(match):
            return text[: match.end()].strip(), text[match.end() :].strip()
    return text.strip(), ""


def _render_group(children: list[_Node], locale: str) -> str:
    """O grupo de rotulos: a linha que continua, as irmas entre parenteses, e o grupo de baixo.

    **Todo** no do grupo leva o rotulo que o livro lhe deu, a linha que continua
    inclusive: o rotulo vai na cabeca dela, antes do primeiro lance, que e onde a
    pagina o imprime e onde `tree_walk.book_label` o le (R-803).

    So a irma o levava, porque so ela e uma variante do PGN. O rotulo, porem, nao
    serve para dizer "esta linha e variante": serve para o leitor achar na arvore
    a linha que acabou de ler na pagina. Neste livro quase todo grupo tem um no
    so -- as irmas de `F1)` vem paginas depois, em outro trecho, e viram grupo
    proprio --, e por isso 132 dos 133 grupos do *Playing the Stonewall Dutch*
    chegavam ao texto convertido sem rotulo nenhum: o livro inteiro tinha **um**
    comentario de rotulo, e quem lia `F2)` na pagina nao achava `F2` em lugar
    nenhum.
    """
    if not children:
        return ""

    first, *siblings = children
    head, tail = _first_move_split(first.text, locale)

    parts = [_label_comment(first.label), head]
    parts.extend(f"( {_render_sibling(sibling, locale)} )" for sibling in siblings)
    parts.append(tail)
    parts.append(_render_group(first.children, locale))
    return " ".join(part for part in parts if part)


def _render_sibling(node: _Node, locale: str) -> str:
    """A irma do grupo, com o rotulo que o livro lhe deu na cabeca da linha.

    O rotulo e a unica coisa com que o leitor acha na arvore a linha que acabou
    de ler na pagina, e a contagem por nivel do sumario nao o reproduz: ela
    conta as variantes do PGN, e o livro conta as alternativas que **ele**
    rotulou. Um colchete embutido, ou um grupo dentro de outra variante, ja
    basta para as duas divergirem -- e ai quem le `C2)` na pagina acha `C3.2)`
    na arvore (L-09). A forma e a que `tree_walk.book_label` le: um comentario
    que e so o rotulo, com o `)` que o livro escreve (R-803).

    So a irma leva rotulo, porque so ela e uma variante: a primeira do grupo
    continua a linha-mae, em PGN ela **e** a linha-mae, e um comentario no meio
    dela nao seria rotulo de linha nenhuma. E a mesma razao por que a contagem
    de `tree_walk.branches` comeca em `B`: o livro chama de `A)` a linha que
    continua. Trecho sem rotulo -- a raiz do grupo -- nao escreve comentario.
    """
    return " ".join(
        part for part in (_label_comment(node.label), node.text, _render_group(node.children, locale)) if part
    )


def _label_comment(label: str) -> str:
    """O rotulo do livro na forma que `tree_walk.book_label` le: so ele, com o `)` que o livro escreve (R-803)."""
    return f"{{{label})}}" if label else ""


# ----------------------------------------------------------------------
# Etapa 4 -- a espinha: onde cada paragrafo sem rotulo se encaixa
# ----------------------------------------------------------------------

#: O numero de lance da espinha, com a reticencia **solta** que o livro
#: brasileiro e o iberico usam para o lance das pretas (`1. ...Ta1`, `2. ...,
#: C3AR`). Os pontos vinham contados sem o espaco no meio, `(\.{1,3})`, e por
#: isso `2. ...` era lido como lance das **brancas**: a regra 6 via o paragrafo
#: repetir o lance que ele continua e abria uma variante dentro da variante que o
#: proprio livro ja havia escrito, com a linha de dentro reancorada noutra
#: posicao -- seis lances ilegiveis na pagina de Panov. A corrida e a mesma do
#: `_MOVE_NUMBER` daqui e a do `MOVE_NUMBER_PATTERN` do normalizador: tres
#: leitores do mesmo numero, uma forma so.
#: A segunda alternativa e o numero **sem ponto** do livro ingles antigo (`2
#: Kt-KB3`). Sem ela, numa pagina escrita toda assim a espinha nao via numero
#: nenhum e a regra 6 nao existia ali: o paragrafo que repete o lance 3
#: continuava a linha como se fosse o 4. Ela so pre-filtra pela maiuscula com
#: que todo lance descritivo comeca; quem contem o numero e `_numbered_ply`.
_LEADING_NUMBER_RE = re.compile(r"(?<![\w.])(\d{1,3})(?:\s*((?:\.\s*)+)|[ \t]+(?=[A-Z]))")
_BRACE_SPAN_RE = re.compile(r"\{[^}]*\}")


def _outside_comments(text: str) -> str:
    """O trecho sem os comentarios -- `{... 6.Bg5 ...}` nao e lance nenhum."""
    return _BRACE_SPAN_RE.sub(" ", text)


def _own_line(text: str) -> str:
    """So a linha do **proprio** trecho: fora dos comentarios e fora dos parenteses.

    E a mesma regra que `_line_plies` ja segue, e por uma razao que vale igual
    aqui: o numero que esta dentro de `( ... )` e de outra linha. A pagina de
    Panov escreve a variante inteira entre parenteses -- `( 2. ..., C3AR ... 9.
    A4AD )` --, e lido junto o `9.` de dentro dela virava o ultimo lance **da
    linha**: o paragrafo seguinte, `3. P4D`, parecia estar voltando atras e a
    regra 6 o transformava em variante. Tres lances da linha principal viravam
    uma alternativa.
    """
    kept: list[str] = []
    depth = 0
    for char in _outside_comments(text):
        if char == "(":
            depth += 1
        elif char == ")":
            depth = max(0, depth - 1)
        elif not depth:
            kept.append(char)
    return "".join(kept)


def _numbered_ply(match: re.Match) -> tuple[int, bool] | None:
    """`(numero, e_das_brancas)` do numero que `match` leu, ou None quando ele nao e de lance.

    O numero sem ponto vale so grudado no lance, e a pagina que o escreve assim
    poe os dois meios-lances depois dele -- `2 Kt-KB3 Kt-QB3` --, de modo que ele
    e sempre o das brancas: a reticencia do lance das pretas e de quem escreve
    ponto.
    """
    dots = match.group(2)
    if dots is None and not _undotted_move_number(match.string, match.start(), match.end()):
        return None
    return int(match.group(1)), dots is None or dots.count(".") == 1


def _candidate_numbers(text: str) -> list[re.Match[str]]:
    """Os numeros da linha do **proprio** trecho, ainda sem conferir qual deles e de lance."""
    return list(_LEADING_NUMBER_RE.finditer(_own_line(text)))


def _first_counted(matches: Iterable[re.Match[str]]) -> tuple[int, bool] | None:
    """O primeiro numero que conta, na ordem em que os casamentos vierem.

    Conferir um numero sem ponto custa uma busca na tabela do normalizador, e numa
    pagina descritiva **todo** numero e sem ponto: parar no primeiro que vale, em
    vez de conferir a linha inteira e pegar uma ponta, e o que mantem o tempo da
    pagina de 27 KiB onde a Fase 35 o deixou.
    """
    for match in matches:
        ply = _numbered_ply(match)
        if ply is not None:
            return ply
    return None


def _first_move_number(text: str) -> tuple[int, bool] | None:
    """`(numero, e_das_brancas)` do primeiro lance numerado do trecho."""
    return _first_counted(_candidate_numbers(text))


def _last_move_number(text: str) -> tuple[int, bool] | None:
    """O mesmo pela outra ponta: o ultimo lance numerado do trecho."""
    return _first_counted(reversed(_candidate_numbers(text)))


def _continues(previous: tuple[int, bool] | None, candidate: tuple[int, bool] | None) -> bool:
    """O trecho continua a linha, ou repete um lance que ela ja teve?

    Repetir e o sinal de alternativa: um livro escreve `8.0-0-0` e, logo
    abaixo, `8.f4!?` -- que nao e o nono lance, e outro oitavo.
    """
    if previous is None or candidate is None:
        return True
    return _ply_order(candidate) > _ply_order(previous)


def _ply_order(move: tuple[int, bool]) -> int:
    """Onde o meio-lance entra na ordem da linha: `8.` antes de `8...`, que vem antes de `9.`.

    So serve para comparar. O indice de meio-lance que `_line_plies` e
    `_split_after_ply` contam e outro -- ele conta a partir do primeiro lance do
    texto, e e por ele que `_split_after_ply` acha o lance no movetext.
    """
    number, is_white = move
    return 2 * number + (0 if is_white else 1)


def _next_ply(move: tuple[int, bool]) -> tuple[int, bool]:
    """O meio-lance seguinte: depois do lance das brancas vem o das pretas."""
    number, is_white = move
    return (number, False) if is_white else (number + 1, True)


def _opens_with_prose(text: str) -> bool:
    """O trecho comeca por prosa, e por isso continua a frase do trecho de cima?

    Aqui o trecho ja e movetext, e toda prosa dele esta em `{}` (regra 3): a
    primeira chave e o teste. Quem decide o que e prosa continua sendo
    `_wrap_prose`, um lugar so (R-806).
    """
    return text.lstrip().startswith("{")


def _runs_on(text: str) -> bool:
    """A frase do trecho ficou pela metade, e por isso os lances da linha de baixo sao dela?

    Quem diz de qual linha e o lance seguinte e o livro, e ele o diz pela frase
    que nao terminou na borda da coluna. `Ao se jogar 18...cxd5 poderia seguir`
    numa linha impressa e `19.exd5 e as pretas, embora obtivessem` na outra sao
    uma frase so, e os lances dela sao da alternativa (*Meu Sistema*, pagina
    152). Pelo numero, `19.` e o ponto em que a linha de fora retomaria: fechada
    ali, a alternativa perdia os lances que o proprio livro deu a ela, e eles
    iam para a linha principal.

    O corte se le pelo fim da prosa, que e onde o livro quebrou a linha. Nas 237
    decisoes de retomada dos quatro livros, dois fins dizem que a frase continua:

    - o dois-pontos, o livro anunciando a continuacao (`Black should have played
      14...Nd4 and now:` seguido de `15.Qxd7+ Rxd7 16.Nxd4`, Hansen, pagina 15;
      o `Ao qual seguiu:` de Nimzovitsch). Medido na fase 49: 35 lances a mais
      na linha principal e as 17 leituras que o *Catastrophes 9* perdia sem ele.
    - a letra, que e a frase cortada no meio do pensamento (`poderia seguir`,
      `devido a`, `então`, `A simple and good reply is`): 32 casos, todos
      continuacao da alternativa.

    O que fica de fora fica pelo mesmo teste. O ponto final fecha a frase, e com
    ela a alternativa -- sao 185 dos 237 casos, e e por isso que `Teria sido
    correto 21.g4.` nao segura a variante da partida 110. O algarismo tira o
    marcador que o leitor de PDF escreve entre as paginas (`{ PDF página 92 }`,
    16 casos), que nao e frase do livro nenhuma.

    O trecho aqui ja e movetext, e toda prosa dele esta em `{}` (regra 3): a
    chave do fim e o que diz que o trecho acabou **em prosa**, e nao em lance.
    `Teria sido correto 21.g4` acaba no lance, a frase fechou nele, e a linha de
    baixo e outra. Quem decide o que e prosa continua sendo `_wrap_prose`, um
    lugar so (R-806).
    """
    body = text.rstrip()
    if not body.endswith("}"):
        return False
    prose = body.removesuffix("}").rstrip()
    return prose.endswith(":") or prose[-1:].isalpha()


# ----------------------------------------------------------------------
# Montagem
# ----------------------------------------------------------------------


@dataclass
class _Region:
    """Um trecho de linhas inteiras, e o que fazer com ele: converter, ou copiar cru."""

    lines: list[str]
    verbatim: bool

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


def _split_regions(text: str) -> list[_Region]:
    """Separa as linhas `[Tag "valor"]` do resto; cada uma delas passa crua, na sua propria linha.

    Converter um documento que **ja** tem cabecalhos -- a exportacao do proprio
    editor, um `.pgn` qualquer, todo bloco de diagrama que o leitor de PDF
    escreve -- destruia os cabecalhos: eles entravam na remontagem de paragrafo
    como prosa e saiam como `{[Event "..."]}`. O estrago nao era so de texto. Sem
    `[FEN]` e `[SetUp]` a partida volta a comecar da posicao inicial, e o lance
    seguinte reancora em **outro** lance legal (`Rc4` virava `c4`); sem a linha
    de cabecalho, `game_splitter` nao ve a fronteira e duas partidas viram uma; e
    sem o par (`Site`, `DiagramOCR`), `diagram_text.sync_reviewed_blocks` nao
    acha mais o bloco que ele mesmo gerou, e a revisao do diagrama nao chega ao
    texto.
    """
    regions: list[_Region] = []
    for line in text.splitlines():
        stripped = line.strip()
        # Exatamente a linha que `game_splitter` e `extract_pgn_headers` leem --
        # quem decide o que e cabecalho e quem o consome (R-806).
        verbatim = HEADER_LINE_RE.match(stripped) is not None
        if not regions or regions[-1].verbatim != verbatim:
            regions.append(_Region([], verbatim))
        regions[-1].lines.append(stripped if verbatim else line)
    return regions


def convert_book_text(text: str, options: BookImportOptions | None = None) -> BookImportReport:
    """Converte o texto de um livro no movetext que o editor analisa."""
    options = options or BookImportOptions()
    report = BookImportReport(text=text)
    text, pasted = set_diagrams_aside(text)
    text, report.stats["diagram_leads"] = move_leads_into_diagrams(whole_position_captions(text))
    text, report.stats["diagram_restarts"] = restart_games_after_diagrams(text)
    marked = _mark_games(text, report, options.header_patterns) if options.exercises_to_games else text
    pieces = [
        region.text if region.verbatim else _convert_region(region.text, options, report)
        for region in _split_regions(marked)
    ]
    report.text = "\n".join(piece for piece in pieces if piece)
    _merge_diagrams(report, options)
    # So depois da juncao: a variante de um diagrama que juntou ja esta na partida dela.
    report.text, report.stats["returned_variations"] = return_variations_to_their_game(
        report.text, locale=options.locale
    )
    report.text, report.stats["loose_lines"] = enclose_loose_lines(report.text, locale=options.locale)
    # Depois do trecho solto: tirado antes, o lance citado pode ocupar o lugar de onde aquele sai.
    report.text, report.stats["buried_moves"] = free_buried_moves(report.text, locale=options.locale)
    report.text, report.stats["joined_comments"] = join_split_comments(report.text)
    # Por ultimo: a posicao so se compara com a linha principal pronta.
    back = put_diagrams_back(report.text, pasted, locale=options.locale)
    report.text = back.text
    report.stats["pasted_diagrams"], report.stats["kept_diagrams"] = back.confirmed, back.kept
    return report


def _merge_diagrams(report: BookImportReport, options: BookImportOptions) -> None:
    """O diagrama que os lances da partida confirmam vira `{[#]}` e nao a corta em duas.

    Depois da conversao, e nao antes: e aqui que os lances estao legiveis. No texto
    como a pagina o trouxe, `A)` ainda nao e parentese e a prosa ainda nao esta em
    `{}` -- medido no Hansen, a comparacao no texto cru confirma 3 diagramas dos 126,
    contra 107 depois da conversao, porque antes dela quase nenhuma partida tem
    linha principal que chegue ao diagrama.

    Nao tem interruptor proprio em `BookImportOptions`. Bloco de diagrama so existe
    em texto que o leitor de PDF escreveu, e la nao ha escolha a oferecer: o corte
    no meio da partida nunca foi o que alguem queria. Sem bloco nenhum no texto, a
    passada custa um `split_games` e nada mais.
    """
    merge = merge_confirmed_diagrams(report.text, locale=options.locale)
    report.text = merge.text
    report.diagram_verdicts = merge.verdicts
    report.stats["merged_diagrams"] += len(merge.merged)


def _mark_games(text: str, report: BookImportReport, patterns: Sequence[HeaderPattern] = ()) -> str:
    """Onde comeca e onde acaba cada partida, escrito no texto antes de tudo (veja `book_games`).

    Vem antes de `_split_regions`, e nao depois, porque e `_split_regions` que
    da aos cabecalhos o caminho verbatim: escritos depois dele, os
    `[White "..."]` desta leitura entrariam na remontagem de paragrafo e sairiam
    como `{[White "..."]}` -- prosa, nao cabecalho, e nenhuma partida cortada
    (R-806). Os glifos do livro tambem ainda sao os da pagina aqui, e e por isso
    que `book_games` le o travessao e o `½` em vez de esperar `_repair_glyphs`.
    """
    marks = mark_games(text, patterns)
    report.stats["games"] += marks.opened
    report.stats["results"] += marks.closed
    report.stats["header_pattern_games"] += marks.by_pattern
    if patterns:
        report.notes.append(f"{marks.by_pattern} partida(s) abertas pelo padrão de cabeçalho do livro.")
    if marks.titles_without_headers:
        report.notes.append(
            f"{marks.titles_without_headers} partida(s) abertas pelo título não traziam "
            "linha de jogadores legível; ficaram só com o título."
        )
    return marks.text


def _convert_region(text: str, options: BookImportOptions, report: BookImportReport) -> str:
    """O movetext de um trecho sem linha de cabecalho dentro."""
    chunks = _to_chunks(_strip_lines(_repair_glyphs(text, options, report), options, report))
    printed = [chunk.text for chunk in chunks]
    for chunk in chunks:
        _convert_paragraph(chunk, options, report)

    if not chunks:
        return ""
    if not options.labels_to_variations:
        # Sem a regra 1 nao ha espinha para contar partida; o documento inteiro
        # e o escopo, que e o maior possivel -- so sobra cru o `)` que nao casa
        # com parentese nenhum em lugar nenhum.
        return _balance_parens("\n\n".join(_render_flat(chunk) for chunk in chunks))
    if options.prose_to_comments and options.regressions_to_variations:
        chunks = _with_printed_games(chunks, printed, options, report)
    return _assemble(chunks, options, report)


def _with_printed_games(
    chunks: list[_Chunk], printed: list[str], options: BookImportOptions, report: BookImportReport
) -> list[_Chunk]:
    """A partida que a pagina imprime em paragrafos so de lances vira um trecho so, ja montado.

    So quando ela se le melhor assim do que pela espinha (`printed_game.reads_better`). O livro de
    rotulos tem a propria arvore, e fica com ela.
    """
    reader = BlockReader(options.locale)
    starts = [index for index, chunk in enumerate(chunks) if index == 0 or chunk.separator]
    settled: list[_Chunk] = []
    for start, end in zip(starts, [*starts[1:], len(chunks)], strict=True):
        game = chunks[start:end]
        text = _as_printed_game(game, printed[start:end], options, reader, report)
        if text is None:
            settled += game
            continue
        settled.append(_Chunk(label="", text=text, separator=game[0].separator))
        report.stats["printed_games"] += 1
    return settled


def _as_printed_game(
    game: list[_Chunk], printed: list[str], options: BookImportOptions, reader: BlockReader, report: BookImportReport
) -> str | None:
    """O movetext da partida pelos paragrafos so de lances; `None` se a espinha a le melhor."""
    if any(chunk.label or chunk.listing for chunk in game):
        return None
    notes: list[str] = []
    text = printed_game(printed, reader, notes)
    if text is None or not reads_better(text, _assemble(game, options, BookImportReport("")), reader):
        return None
    report.notes += notes
    return text


def _render_flat(chunk: _Chunk) -> str:
    """O paragrafo sozinho, como o livro o escreveu -- rotulo incluido.

    Desligar a regra 1 diz que o rotulo nao vira variante, nao que o livro nao
    rotulou nada: `_to_chunks` tira o `A)` da frente do texto para a arvore de
    rotulos poder le-lo, e sem escreve-lo de volta aqui ele desaparecia do PGN.
    Volta como comentario, a mesma forma que a regra 1 poe na cabeca da irma --
    e o rotulo e justamente por onde o leitor acha na arvore a linha da pagina.
    """
    return " ".join(part for part in (chunk.separator, _label_comment(chunk.label), chunk.text) if part)


def _repair_glyphs(text: str, options: BookImportOptions, report: BookImportReport) -> str:
    """Simbolos da fonte do livro, hifens que o extrator de PDF quebrou, glifos de tipografo.

    A ordem e a unica que funciona. `map_book_symbols` primeiro, no texto como a
    pagina o trouxe (`nag_table`). Depois a remontagem de hifene, porque
    `_STRUCTURAL_GLYPHS` **apaga** o hifen condicional (U+00AD) e o
    `double­edged` do livro perderia o hifen em vez de recupera-lo. Os
    glifos no fim, antes de qualquer decisao de estrutura.
    """
    if options.map_symbols:
        # Soma, nao atribui: um documento com cabecalhos no meio tem mais de um
        # trecho a converter, e a contagem e do documento.
        text, mapped = map_book_symbols(text)
        report.stats["symbols"] += mapped
    if options.repair_broken_hyphens:
        text, repaired = _BROKEN_HYPHEN_RE.subn("-", text)
        if repaired:
            report.notes.append(f"{repaired} hífen(s) quebrado(s) pelo extrator de PDF remontado(s).")
    text, checks = _DAGGER_CHECK_RE.subn("+", text.translate(_STRUCTURAL_GLYPHS))
    if checks:
        report.notes.append(f"{checks} xeque(s) impressos como cruz (`†`) lidos como `+`.")
    return _close_spaced_captures(text, report)


#: A cruz colada ao fim de um lance (`23.Qe6†`) e o xeque da fonte da Chessage
#: (*Playing the Stonewall Dutch*). Solta, ela nao e lance nem palavra, e
#: `_classify` a dava por prosa: dois xeques seguidos (`23.Qe6† Kg7 24.Qe5†`)
#: deixavam a resposta e o lance entre duas "palavras", e `_demote_citations`
#: os lia como citacao e os punha no comentario. So depois do que acaba um
#: lance: a casa (`Qe6†`), a promocao (`d1=Q†`) ou o roque, com letra ou com
#: zero (`O-O†`, `0-0†`). Depois de outra letra nao, porque ai a cruz e a nota
#: de rodape da prosa (`note†`).
_DAGGER_CHECK_RE = re.compile(r"(?:(?<=[1-8])|(?<==[QRBN])|(?<=O-O)|(?<=0-0))†")


#: A captura com espacos que o extrator de PDF entrega nos livros ingleses
#: antigos: `P x P`, `B xP`, `NP x B`. A tabela e a do `LiveTextNormalizer`, que
#: faz a mesma emenda depois, no editor -- e tarde demais, porque aqui ela e
#: decisao de **estrutura**, do mesmo jeito que a reticencia tipografica: com o
#: espaco aberto sao tres tokens, o `P` solto nao e lance nenhum
#: (`descriptive.parse_descriptive` recusa peca sem casa) e a captura inteira ia
#: para o comentario. Sao sessenta dos noventa e quatro lances da pagina de
#: Philidor (`tests/corpus/pachman_philidor_1783_en.txt`).
_SPACED_CAPTURE_RE = re.compile(LiveTextNormalizer.SPACED_CAPTURE_PATTERN)


def _close_spaced_captures(text: str, report: BookImportReport) -> str:
    """`P x P` -> `PxP`, so fora dos comentarios: dentro deles o texto e do autor, nao notacao."""
    spans = comment_spans(text)
    closed = 0

    def join(match: re.Match) -> str:
        nonlocal closed
        if in_comment(spans, match.start()):
            return match.group(0)
        closed += 1
        return f"{match.group(1)}x"

    repaired = _SPACED_CAPTURE_RE.sub(join, text)
    if closed:
        report.notes.append(f"{closed} captura(s) com espaço (`P x P`) remontada(s) como um lance só.")
    return repaired


#: Quanto do paragrafo cabe na nota. Uma linha de coluna de livro tem o dobro
#: disto, e as primeiras palavras bastam para achar o trecho na pagina.
_NOTE_HEAD_CHARS = 38


def _quoted_head(text: str) -> str:
    """As primeiras palavras do paragrafo, entre aspas: e por elas que o usuario o acha na pagina.

    A reticencia so entra quando ha mesmo texto cortado. Prometer corte onde nao
    houve manda o usuario procurar o resto de uma frase que acabou ali.
    """
    head = text[:_NOTE_HEAD_CHARS].strip()
    return f"'{head}…'" if len(text) > _NOTE_HEAD_CHARS else f"'{head}'"


def _kept_a_move(body: str, locale: str) -> bool:
    """Sobrou **lance** fora de comentario?

    Numero de lance solto, parentese e resultado chegam ao PGN como notacao e
    nao sao lance nenhum: a pagina descritiva do corpus sai com `1.`, `2.`, `3.`
    e todos os lances dentro de um comentario, e contados como notacao eles
    diriam que nada se perdeu.
    """
    return any(_is_a_move(match) for match in _token_re(locale).finditer(_outside_comments(body)))


def _unread_notation(text: str, locale: str) -> int:
    """Quantos trechos a deteccao de idioma le como notacao e o tokenizador deste conversor nao le.

    `notation_detect.SIGNALS` e a tabela com que o programa adivinha o idioma da
    notacao, e ela conhece a descritiva inglesa, espanhola e portuguesa (`P-K4`,
    `P4AD`, `C3BR`) alem do SAN de seis idiomas -- ler a pagina por ela e nao por
    uma lista nova e o que mantem uma tabela so no programa. Descontar o que
    `_token_re` ja le como lance e o que torna a conta uma medida de **cegueira**:
    o que sobra e notacao que outro leitor do programa ve aqui e este nao.
    """
    moves = [match.span() for match in _token_re(locale).finditer(text) if _is_a_move(match)]
    found = {match.span() for _locales, pattern in SIGNALS for match in pattern.finditer(text)}
    return sum(1 for start, end in found if not any(start < stop and begin < end for begin, stop in moves))


#: Quantos sinais de notacao ilegivel bastam para dizer que o paragrafo tinha
#: lances. Medido nos paragrafos sem lance das 20 paginas do corpus: nas 15
#: algebricas nenhum passa de zero (cabecalho corrente, titulo, prosa), e nas 5
#: descritivas cada paragrafo de lances marca 2, 4, 5, 6, 10, 16, 32 ou 69. O
#: corte em dois nomeia as cinco paginas e ainda deixa margem para a frase que
#: cita um lance de notacao antiga.
_LOST_NOTATION_SIGNALS = 2


def _note_lost_notation(source: str, body: str, locale: str, report: BookImportReport) -> None:
    """O paragrafo tinha cara de lances e saiu sem nenhum: isso nao pode sair calado.

    E o modo de errar que esconde o erro. Na Fase 34 a pagina em portugues saia
    inteira dentro de um comentario -- `1.d4 {Cf6 2.c4 e6 3.Cf3 d5}` -- e o
    dialogo dizia "Nenhuma decisão duvidosa."; a pagina descritiva ainda sai
    assim (SPEC 3.6). Sem esta nota o usuario so descobre pela arvore vazia, e
    e o contrario do principio 3 da secao 0.

    A ordem das duas perguntas tambem e a barata primeiro: quase todo paragrafo
    guarda lance, e ai a tabela de sinais nem e consultada -- a previa do
    dialogo reconverte o documento a cada opcao trocada.
    """
    if _kept_a_move(body, locale):
        return
    if _unread_notation(source, locale) < _LOST_NOTATION_SIGNALS:
        return
    report.notes.append(f"{_quoted_head(source)} tem cara de lances, mas nenhum foi reconhecido: virou comentário.")


def _convert_paragraph(chunk: _Chunk, options: BookImportOptions, report: BookImportReport) -> None:
    """Colchetes viram variantes e prosa vira comentario, dentro de um paragrafo."""
    if chunk.listing and options.prose_to_comments:
        # A entrada de indice vai inteira para o comentario, como a pagina a
        # escreveu: ela nao tem lance a jogar, e o que ela tem -- o rotulo, os
        # lances do sumario, o numero da pagina -- e o que o leitor quer ler.
        chunk.text = _comment(re.sub(r"\s{2,}", " ", chunk.text).strip())
        report.stats["index_entries"] += 1
        return
    brackets = (
        _brackets_to_parens(chunk.text, report)
        if options.brackets_to_variations
        else _Brackets(chunk.text, frozenset())
    )
    body = brackets.text
    if options.prose_to_comments:
        body = _wrap_prose(body, report, brackets.openers, options.locale)
        _note_lost_notation(chunk.text, body, options.locale, report)
    else:
        # Sem a regra 3 nao ha `_settle_parens`, e ninguem devolve parentese
        # nenhum a prosa: todo grupo de colchete chega ao PGN como variante.
        report.stats["brackets"] += len(brackets.openers)
    chunk.text = re.sub(r"\s{2,}", " ", body).strip()
    if chunk.label:
        report.stats["labels"] += 1


_NUMBERED_TOKEN_RE = re.compile(r"^(\d+)\.(\.\.)?(.*)$")
#: O numero de lance **sem ponto**, que na pagina e um token sozinho: `2 Kt-KB3`.
#: A corrida de tres digitos e a de `_MOVE_NUMBER`, para o ano de `London 1783`
#: ficar de fora -- aqui ela importa duas vezes, porque um token de quatro
#: digitos nao tem o espaco que o `(?<![\w.])` do `_LEADING_NUMBER_RE` consulta.
_UNDOTTED_TOKEN_RE = re.compile(r"^\d{1,3}$")
#: Mesma tabela de resultados de `_RESULT`, e pelo mesmo motivo: resultado nao e lance.
_NOT_A_MOVE_TOKEN_RE = re.compile(rf"^(?:\$\d+|[!?]{{1,2}}|{alternation(VALID_RESULTS)}|[^\w].*)$")


def _split_after_ply(text: str, number: int, is_black: bool) -> tuple[str, str] | None:
    """`text` partido logo depois do lance `number` (das brancas ou pretas), ou None.

    So olha a linha do proprio paragrafo: o que esta em comentario ou dentro de
    parenteses nao conta. NAG colado ou logo depois do lance fica com ele.
    """
    target = 2 * (number - 1) + int(is_black)
    tokens = list(re.finditer(r"\S+", text))
    for ply, position in _line_plies(text, tokens):
        if ply == target:
            end = tokens[position].end()
            for following in tokens[position + 1 :]:
                if not re.fullmatch(r"\$\d+|[!?]{1,2}", following.group()):
                    break
                end = following.end()
            return text[:end], text[end:]
    return None


def _next_token_start(tokens: list[re.Match[str]], position: int) -> int:
    """Onde comeca o token seguinte; o fim do texto quando `position` e o ultimo."""
    if position + 1 < len(tokens):
        return tokens[position + 1].start()
    return len(tokens[position].string)


def _ply_opened_by(match: re.Match[str], following: int) -> tuple[int, str] | None:
    """O meio-lance que o numero de lance na frente do token abre, e o que sobra do token depois dele.

    None quando o token nao comeca por numero de lance. O numero sem ponto e um
    token sozinho e o lance dele e o que comeca em `following`, entao o resto
    volta vazio: quem conta aquele lance e a volta seguinte do laco, como conta
    qualquer lance sem numero na frente.
    """
    token = match.group()
    numbered = _NUMBERED_TOKEN_RE.match(token)
    if numbered:
        return 2 * (int(numbered.group(1)) - 1) + int(bool(numbered.group(2))), numbered.group(3)
    # Sem a guarda de `diagrama 12` que `_numbered_ply` consulta: aqui o texto e
    # o movetext que o paragrafo ja virou, e nele a palavra antes do numero esta
    # dentro de um `{}` que `_line_plies` nem le.
    if _UNDOTTED_TOKEN_RE.match(token) and _opens_a_descriptive_move(match.string, following):
        return 2 * (int(token) - 1), ""
    return None


def _line_plies(text: str, tokens: list[re.Match[str]]) -> Iterator[tuple[int, int]]:
    """(meio-lance, indice em `tokens`) de cada lance da linha do paragrafo, contado pelos numeros dela."""
    spans = comment_spans(text)
    next_ply: int | None = None
    depth = 0
    for position, match in enumerate(tokens):
        token = match.group()
        if in_comment(spans, match.start()):
            continue
        opened, closed = token.count("("), token.count(")")
        if depth or opened:
            depth = max(0, depth + opened - closed)
            continue
        numbered = _ply_opened_by(match, _next_token_start(tokens, position))
        if numbered is not None:
            next_ply, token = numbered
        if next_ply is None or not token or _NOT_A_MOVE_TOKEN_RE.match(token):
            continue
        yield next_ply, position
        next_ply += 1


def _assemble(chunks: list[_Chunk], options: BookImportOptions, report: BookImportReport) -> str:
    """Monta o documento: espinha sem rotulo + arvore de rotulos em cada no."""
    spine = _Spine(report)
    index = 0
    while index < len(chunks):
        chunk = chunks[index]
        if chunk.separator:
            spine.separate(chunk.separator)
        if not chunk.label:
            candidate = _first_move_number(chunk.text)
            if options.regressions_to_variations and candidate is not None:
                spine.regress(chunk.text, candidate)
            spine.add_paragraph(chunk.text)
            index += 1
            continue
        # O grupo de rotulos que segue o paragrafo. Rotulo sem paragrafo dono
        # antes: a pagina colada comecou no meio de um grupo, ou num separador.
        # Vale como linha solta, no nivel corrente.
        index, group = _consume_label_group(chunks, index, report, options.locale)
        spine.add_group(group.rendered, group.tail, options.locale)
        if group.result:
            # O termino da partida escrito no fim do grupo sai **do** grupo,
            # pelo mesmo caminho do paragrafo sem rotulo: `add_paragraph` fecha
            # as variantes abertas antes de escrever o resultado.
            spine.add_paragraph(group.result)
    return spine.finish()


def _balance_parens(movetext: str) -> str:
    """O parentese que a partida inteira nao casa volta para um comentario.

    Parentese sem prosa ao lado sai cru de `_wrap_prose` **de proposito**,
    porque o par dele pode estar em outro paragrafo: a pagina impressa quebra a
    variante na virada da coluna, e `( 3.Bb5+ Bd7` fica num paragrafo e
    `4.Bxd7+ Qxd7 )` no de baixo. Fechado por paragrafo, nenhuma das metades
    fecha e as duas viram comentario -- a arvore da pagina cai pela metade
    (medido em `tests/corpus/smyslov_rudakovsky_1945.txt`, no idioma dela: 81
    nos -> 33).

    A partida e o escopo em que a conta fecha, e e aqui que ela existe. O `)`
    que fecha abaixo de zero **nela** nao casa com parentese nenhum, nao
    delimita variante nenhuma, e cru chegava ao editor como arvore quebrada
    (`UNBALANCED_PAREN`). Como toda prosa, vai para `{}` (regra 3).

    O `(` que a partida termina sem fechar vai pelo mesmo caminho, `{(}`: o livro
    nao disse onde a variante acaba, e fecha-la no fim da partida diria que tudo
    depois dela e variante. Como comentario, os lances seguem na linha em que a
    pagina os imprimiu (decisao do dono, Fase 31).
    """
    loose: list[int] = []
    opened: list[int] = []
    for index, char in structural_chars(movetext, "()"):
        if char == "(":
            opened.append(index)
        elif opened:
            opened.pop()
        else:
            loose.append(index)

    for index in sorted(loose + opened, reverse=True):
        movetext = f"{movetext[:index]}{{{movetext[index]}}}{movetext[index + 1 :]}"
    return movetext


#: O resultado no fim do movetext de um paragrafo. O `$` e a regra inteira: o
#: resultado que o paragrafo guarda **dentro** de um comentario ou de uma
#: variante escrita pelo livro e de uma partida citada (`and draw agreed, ½–½,
#: Sax-P.Nikolic, Banja Luka 1981`), e nao o termino desta. A tabela e a de
#: `_RESULT`, que e a de `pgn_headers`.
_FINAL_RESULT_RE = re.compile(rf"\s*({_RESULT})\s*$")


def _split_at_final_result(text: str) -> tuple[str, str]:
    """O paragrafo sem o resultado do fim, e o resultado; `("", texto)` quando nao ha um."""
    match = _FINAL_RESULT_RE.search(text)
    if match is None:
        return text, ""
    return text[: match.start()].strip(), match.group(1)


def _belongs_to_a_side_note(piece: str, candidate: tuple[int, bool]) -> bool:
    """O paragrafo pode ser a nota lateral do rotulo (veja `_Spine._take_side_note`)?

    Duas condicoes, e as duas sao da tipografia. Ele tem de **comecar** no
    meio-lance do rotulo, que e o que o faz alternativa dele e nao da linha. E
    tem de abrir e fechar todos os parenteses que escreve, porque e isso que
    permite poe-lo dentro de `( )`: um `)` que ele nao abriu fecharia a variante
    nova em vez da dele -- `3.Bg5 ( ) 3.Bf4 Bd6`, variante vazia e os lances de
    volta na linha. E a metade de baixo da variante que a coluna impressa
    partiu, a que `_wrap_prose` deixa passar crua de proposito porque o `(` dela
    esta no paragrafo de cima ou na pagina anterior.

    Nos quatro livros da auditoria a conferencia nao reprova nenhum dos 9
    paragrafos que comecam no meio-lance do rotulo. Os 2 que ela reprovava eram
    o corpo de rotulo que `_promote_adjacent_moves` lia como lance e que
    deixava o `)` do rotulo solto no meio do paragrafo
    (`_heads_a_printed_label`); nao era o leitor de PDF que partia o rotulo --
    nos quatro livros o texto cru nao traz nenhum `A3 )`, e a pagina 493 do
    *Stonewall* imprime `A3) 3.d5!?`.
    """
    if _first_move_number(piece) != candidate:
        return False
    depth = 0
    for _index, char in structural_chars(piece, "()"):
        depth += 1 if char == "(" else -1
        if depth < 0:
            return False
    return not depth


@dataclass
class _Level:
    """Um nivel aberto da espinha: a linha principal, ou uma variante que a regra 6 abriu."""

    #: O ultimo numero de lance que o nivel viu. E o que permite saber, quando um
    #: trecho reaparece, a qual linha ele esta voltando -- `8...b5` depois de uma
    #: variante que chegou ao lance 19 nao continua a variante, volta a principal.
    last: tuple[int, bool] | None = None
    #: O lance que a variante substitui, e por isso o ponto de onde ela saiu.
    #: `None` na linha principal, que nao saiu de nenhuma.
    branch: tuple[int, bool] | None = None
    #: O resto do paragrafo que a regressao interrompeu (`d6 3.d4 cxd4`): ele
    #: volta logo depois do `)` (R-211).
    tail: str = ""
    #: O ultimo trecho do nivel cortou a frase na borda da coluna: o livro ainda
    #: estava falando da alternativa, e a continuacao da linha de baixo e dela.
    runs_on: bool = False

    def holds(self, candidate: tuple[int, bool], *, resumes: bool) -> bool:
        """O trecho que comeca em `candidate` ainda e deste nivel?

        Continuar a linha do nivel e a primeira pergunta, e sozinha ela nao
        basta -- e a Fase 50 inteira. A variante que a regra 6 abre substitui
        **um** lance da linha de fora, e por isso o meio-lance seguinte ao que
        ela substitui continua as duas por numeracao: depois de `21.Re1? (
        21.g4`, o `21...Ke7` e tanto a resposta a `21.g4` quanto a resposta a
        `21.Re1?` que o livro imprimiu. Lido sempre como continuacao da
        variante, o resto da pagina inteiro entrava nela -- a partida 110 do
        *Meu Sistema* saia com 2 lances na linha principal onde o livro imprime
        75. O ponto de retomada da linha de fora e onde a variante fecha.

        Quem passa **do** ponto de retomada segue dentro: a variante que o livro
        continua de verdade (`( 21.g4 Ke7 22.g5`) chega ao paragrafo seguinte
        com numero maior que o da retomada.

        Tres coisas tiram a retomada de cena, e em todas e a pagina que decide.

        `resumes` e falso para o grupo de rotulos: `A)`, `B)`, `C)` sao a arvore
        **do** lance impresso logo acima deles, e esse lance costuma ser o da
        retomada -- depois de `( 7...h6`, o grupo `A) 8.Be3 Ng4` e a continuacao
        de `7...h6` e nao a volta a linha de fora (corpus `najdorf_bg5_7qd2`).

        `resumes` e falso tambem para o trecho que comeca por prosa, que
        continua a frase do trecho de cima. Na coluna estreita cada linha
        impressa e um trecho, e a frase que fala da alternativa atravessa duas:
        `Com 9.Qe2 tambem se defenderia,` numa, `pois sobreviria a troca
        9...fxe5 10.Nxe5` na outra (*Meu Sistema*, pagina 139).

        `runs_on` e a frase do proprio livro, que acabou na borda da coluna sem
        acabar: o que vem na linha de baixo a termina, e por isso e dela --
        `Black should have played 14...Nd4 and now:` seguido de `15.Qxd7+ Rxd7
        16.Nxd4`, e `Ao se jogar 18...cxd5 poderia seguir` seguido de `19.exd5`.
        E o espelho de `_opens_with_prose`, pela outra ponta da quebra de linha.

        Pelo `_continues` os tres ainda fecham a variante que deixaram para
        tras: o que muda e so a retomada no meio-lance seguinte ao do ramo.
        """
        if not _continues(self.last, candidate):
            return False
        if not resumes or self.runs_on or self.branch is None:
            return True
        return _continues(_next_ply(self.branch), candidate)


@dataclass
class _Spine:
    """O documento em montagem: as partidas prontas e os trechos da partida aberta."""

    report: BookImportReport
    documents: list[str] = field(default_factory=list)
    pieces: list[str] = field(default_factory=list)
    levels: list[_Level] = field(default_factory=lambda: [_Level()])

    def separate(self, separator: str) -> None:
        """Fecha a partida aberta; o separador abre a proxima."""
        self._end_game()
        self.documents.append(separator)

    def regress(self, text: str, candidate: tuple[int, bool]) -> None:
        """O paragrafo repete um lance: volta ao nivel que ele continua ou abre uma variante nova."""
        self._return_to_the_line(candidate, resumes=not _opens_with_prose(text))
        if _continues(self.levels[-1].last, candidate):
            return
        # A variante vem logo depois do lance que ela repete -- o lugar
        # padrao do PGN. Antes o `(` ia para o fim do paragrafo
        # anterior (`3.d4 cxd4 ( 2.Nc3 ... )`), e so o parser tolerante
        # entendia (L-18). Sem achar o lance ali, fica como era.
        number, is_white = candidate
        split = _split_after_ply(self.pieces[-1], number, is_black=not is_white) if self.pieces else None
        rest = ""
        if split is not None:
            self.pieces[-1], rest = split
        self.pieces.append("(")
        self.levels.append(_Level(branch=candidate, tail=rest))
        self.report.stats["regressions"] += 1
        self.report.notes.append(
            f"{_quoted_head(text)} repete o lance {number}: lido como alternativa, não como continuação."
        )

    def _return_to_the_line(self, candidate: tuple[int, bool], *, resumes: bool) -> None:
        """Fecha as variantes que o trecho deixou para tras; a linha principal nunca fecha."""
        while len(self.levels) > 1 and not self.levels[-1].holds(candidate, resumes=resumes):
            self._close_level()

    def add_paragraph(self, text: str) -> None:
        line, result = _split_at_final_result(text)
        if line:
            self.pieces.append(line)
        if result:
            # O resultado e o **termino** da partida, e em PGN o termino vem
            # depois de toda variante fechada. A regra 6 abre variante o tempo
            # todo pela numeracao (`10...Bb4` depois do lance 13 e outra linha),
            # e o `1-0` da ultima linha da pagina caia dentro dela: o parser nao
            # le resultado de variante como resultado da partida, e o livro
            # inteiro exportava `[Result "*"]` com o `1-0` escrito no texto.
            self._close_open_levels()
            self.pieces.append(result)
        self.levels[-1].last = _last_move_number(text) or self.levels[-1].last
        self.levels[-1].runs_on = _runs_on(text)

    def add_group(self, rendered: str, tail: tuple[int, bool] | None, locale: str) -> None:
        """O grupo de rotulos entra no nivel a que a numeracao dele pertence.

        A pergunta e a que `regress` faz pelo paragrafo sem rotulo, e o grupo
        nao a fazia: a variante aberta continuava aberta debaixo dele e engolia
        o resto da pagina. No *Stonewall* o livro escreve a alternativa (`5.Nh3
        is an important option`) e retoma a linha pelo proprio rotulo (`A)
        5.Bf4!?`) -- a partida 131 saia com um lance na linha principal.

        Fechar nao basta, porque o livro tambem imprime a alternativa **antes**
        do titulo de que ela e alternativa, e e `_take_side_note` que a devolve
        ao lugar dela.
        """
        if not rendered:
            return
        candidate = _first_move_number(rendered)
        if candidate is not None:
            self._return_to_the_line(candidate, resumes=False)
        note = self._take_side_note(candidate)
        if note:
            head, rendered = _first_move_split(rendered, locale)
            self.pieces.extend((head, "(", note, ")"))
            # A linha passou a ser a do rotulo: o ultimo lance dela e o dele, e
            # nao o da nota, que acabou de sair da linha.
            self.levels[-1].last = candidate
        if rendered:
            self.pieces.append(rendered)
        self.levels[-1].last = tail or self.levels[-1].last

    def _take_side_note(self, candidate: tuple[int, bool] | None) -> str:
        """Tira da linha os paragrafos que o livro imprimiu antes do rotulo, no mesmo meio-lance.

        A nota lateral e a alternativa escrita **acima** do titulo de que ela e
        alternativa. Na pagina 107 do *Playing the Stonewall Dutch* o livro
        imprime `5.Nh3 is an important option ...` e so depois o titulo da secao,
        `A) 5.Bf4!?`: os dois sao o quinto lance das brancas, e lidos em sequencia
        davam dois quintos lances numa linha. O rotulo `A)` e a linha que
        continua (R-803), entao o que vem antes dele no mesmo meio-lance e que e
        a variante.

        Quem decide e a tipografia, e a unidade dela e o paragrafo: a nota e a
        corrida de paragrafos do fim da linha que **comecam** nesse meio-lance.
        Com isso o lance do mesmo meio-lance escrito no meio de um paragrafo que
        comecou antes nao e nota lateral nenhuma -- `8...Be7 {... F51) 9.Nc3
        followed by the big main line of} 9.Nd2` continua sendo a linha, e e a
        frase do livro que o diz. Dos 139 grupos dos quatro livros, 8 tem um
        paragrafo que comeca nesse meio-lance e 6 viram variante (os outros dois
        em `_belongs_to_a_side_note`), todos no *Stonewall* -- o unico livro com
        grupo de rotulos de verdade: 133 contra 6 do *100 Finais*.

        A corrida nunca atravessa a borda do nivel: o `(` e o `)` que `_Spine`
        escreve sao pedacos sem lance numerado, e o paragrafo partido ao meio por
        um parentese aberto tambem le `None` (`_own_line` nao le dentro de
        parentese). Por isso a nota sai sempre inteira.
        """
        if candidate is None:
            return ""
        start = len(self.pieces)
        while start and _belongs_to_a_side_note(self.pieces[start - 1], candidate):
            start -= 1
        note = " ".join(self.pieces[start:])
        if note:
            del self.pieces[start:]
            self.report.stats["side_notes"] += 1
            self.report.notes.append(
                f"{_quoted_head(note)} está no mesmo lance do rótulo que vem abaixo: lido como variante dele."
            )
        return note

    def finish(self) -> str:
        self._end_game()
        body = "\n\n".join(part for part in self.documents if part.strip())
        return re.sub(r"[ \t]{2,}", " ", body).strip()

    def _end_game(self) -> None:
        self._close_open_levels()
        if self.pieces:
            self.documents.append(_balance_parens(" ".join(self.pieces)))
            self.pieces = []
        self.levels = [_Level()]

    def _close_open_levels(self) -> None:
        while len(self.levels) > 1:
            self._close_level()

    def _close_level(self) -> None:
        self.pieces.append(")")
        rest = self.levels.pop().tail.strip()
        if rest:
            self.pieces.append(rest)


def _group_tail_number(children: list[_Node]) -> tuple[int, bool] | None:
    """Ultimo numero da linha que o grupo **continua** (a cadeia de primeiros).

    Os irmaos viram parenteses e nao contam: quem segue depois do grupo e a
    linha principal dele.
    """
    node: _Node | None = children[0] if children else None
    last: tuple[int, bool] | None = None
    while node is not None:
        last = _last_move_number(node.text) or last
        node = node.children[0] if node.children else None
    return last


@dataclass(frozen=True)
class _Group:
    """O grupo de rotulos ja rendido, pronto para entrar na espinha."""

    #: O movetext do grupo: o primeiro rotulo na linha, os irmaos entre `( )`.
    rendered: str
    #: O ultimo lance da linha principal do grupo, para a espinha continuar dela.
    tail: tuple[int, bool] | None
    #: O termino da partida que o ultimo trecho do grupo trazia, se trazia um.
    result: str = ""


def _extend_the_label(last_node: _Node | None, text: str) -> _Node | None:
    """Junta ao ultimo rotulo o paragrafo sem rotulo que o continua; None quando ele nao continua.

    Paragrafo sem rotulo depois de um rotulo: ou ele **continua** aquela
    variante -- o livro quebra a linha na virada da pagina o tempo todo -- ou e
    a volta a linha principal. A numeracao decide: `15.g4 a5` seguido de
    `16.Nbd4` continua; seguido de `8.0-0-0` nao continua coisa nenhuma, esta
    voltando. Sem rotulo nenhum antes dele, nao ha o que continuar.
    """
    if last_node is None or not _continues(_last_move_number(last_node.text), _first_move_number(text)):
        return None
    last_node.text = f"{last_node.text} {text}".strip()
    return last_node


def _consume_label_group(chunks: list[_Chunk], start: int, report: BookImportReport, locale: str) -> tuple[int, _Group]:
    """Le a sequencia de rotulos que comeca em `chunks[start]` e a rende de uma vez.

    O separador do primeiro trecho ja foi aplicado por quem chama; um separador
    adiante encerra o grupo.

    O termino da partida sai do texto do trecho e volta em `_Group.result`, e
    nao fica dentro do grupo. A regra e a de `add_paragraph`, da Fase 31: em PGN
    o resultado vem depois de toda variante fechada, e o rotulo rende irmaos
    entre parenteses -- o `1-0` impresso na linha de baixo do ultimo ramo
    (pagina 15 do Hansen) saia dentro do `( )` do irmao, e a partida inteira
    exportava `[Result "*"]` com o `1-0` escrito no movetext.
    """
    index = start
    root = _Node(label="")
    by_label: dict[str, _Node] = {}
    results: list[str] = []

    last_node: _Node | None = None

    while index < len(chunks) and (index == start or not chunks[index].separator):
        chunk = chunks[index]
        text, found = _split_at_final_result(chunk.text)

        if not chunk.label:
            extended = _extend_the_label(last_node, text)
            if extended is None:
                break
            last_node = extended
        else:
            last_node = _Node(label=chunk.label, text=text)
            _parent_of(chunk.label, by_label, root, report).children.append(last_node)
            by_label[chunk.label] = last_node

        results.append(found)
        index += 1

    if not root.children:
        return index, _Group(rendered="", tail=None)

    return index, _Group(
        rendered=_render_group(root.children, locale),
        tail=_group_tail_number(root.children),
        # O resultado do trecho mais de baixo do grupo: a partida termina na
        # ultima linha que o livro imprimiu, nao na primeira.
        result=next((found for found in reversed(results) if found), ""),
    )


def _parent_of(label: str, by_label: dict[str, _Node], root: _Node, report: BookImportReport) -> _Node:
    """O no de que o rotulo e filho: `B1.2)` pendura em `B1)`, `A)` na raiz."""
    lineage = label_lineage(label)
    parent = by_label.get(lineage[-2]) if len(lineage) > 1 else root
    if parent is None:
        # `B1.2)` sem `B1)` antes: o livro pulou um nivel, ou a pagina
        # colada comecou no meio. Pendura no ancestral mais proximo que
        # exista, e diz que fez isso.
        parent = next((by_label[name] for name in reversed(lineage[:-1]) if name in by_label), root)
        owner = parent.label or "linha principal"
        report.notes.append(f"Rótulo {label}) apareceu sem o nível acima; foi ligado a {owner}.")
    return parent
