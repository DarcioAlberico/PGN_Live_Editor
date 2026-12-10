"""O diagrama que a propria partida confirma vira marca `{[#]}` em vez de parti-la em duas.

O reconhecimento do PDF inteiro escreve cada diagrama como um bloco de cabecalho
PGN (`diagram_text.diagram_header_block`), e `game_splitter` abre partida nova em
todo bloco de cabecalho que venha depois de movetext. O diagrama impresso no
**meio** de uma partida a cortava em duas, e a segunda metade partia da FEN do
bloco -- com o lado a jogar chutado, porque o leitor de diagrama supoe brancas.

Aqui a colocacao de pecas da FEN e comparada com a posicao a que a partida chegou.

Confere: o bloco sai do texto, `{[#]}` entra depois do lance que leva aquela
posicao levando o comentario do diagrama consigo, e a partida segue inteira -- o
lado a jogar passa a sair dos lances, que e a unica fonte confiavel que existe
para ele. Nao confere: o bloco fica onde esta e continua abrindo partida, que e o
que ele fazia antes desta fase.

O comentario e o que resta da ancora do diagrama. Sem o bloco, `Site` e
`DiagramOCR` nao estao mais no texto, e era por eles que a revisao reconhecia um
diagrama ja escrito: o duplo clique num diagrama juntado escrevia uma **segunda**
copia do bloco, que cortava em duas a partida sendo editada.

**So a colocacao de pecas e comparada.** O lado a jogar e o roque do bloco vem de
heuristica (`side_to_move`, `font_diagram.deduced_castling`) e nao provam nada.

O registro do diagrama no projeto tambem muda com isso (`apply_diagram_verdicts`): a posicao
dele passa a ser a da partida naquele lance e ele sai aceito, porque a coincidencia exata da
colocacao de pecas e prova melhor do que qualquer coisa que a revisao fosse conferir ali. Com
uma excecao: decisao de pessoa nao e sobreposta.

O bloco que **nao** juntou tambem e julgado pelos lances, no mesmo lugar e pelo outro lado: ele
continua abrindo a partida que o segue, e o primeiro lance dela ser do outro lado contradiz a
vez que a leitura escreveu na `[FEN]`. Esse diagrama volta para a fila de revisao, com a
posicao como esta -- a contradicao diz que uma das duas leituras errou, a do tabuleiro ou a do
lance, e nao qual.

Medido nos quatro livros de teste (1525 diagramas, 306 com a vez lida da pagina): 12 voltam a
fila, 8 deles de "aceito" -- Hansen 1, *100 Finais* 1, *Meu Sistema* 0, *Stonewall* 10. A regua
da vez verdadeira (as partidas do proprio livro, sem os blocos de diagrama) responde sobre um
deles, e diz que a leitura estava errada; nos outros 11 a propria partida nao alcanca aquela
colocacao de pecas, que e por que o diagrama nao juntou.

A janela e da **linha principal**, e nao do ultimo lance lido. Medido nos quatro
livros da Fase 43 (1525 diagramas): o fim da linha principal confirma 138
diagramas; a janela de `MERGE_LOOKBACK_PLIES` meio-lances acrescenta 19, nenhum a
mais de 6 meio-lances do fim. (Na Fase 55, com a vez chutada do bloco chegando a
`_Reader.main_line`, sao 179 pelo fim da linha e 48 pela janela, 227 ao todo.)
Aceitar tambem a posicao de um lance de variante
acrescentaria 23, e 13 deles estao a oito lances ou mais do fim do texto -- dessa
distancia a coincidencia explica o encontro tão bem quanto o diagrama, e o preco
de errar e juntar duas partidas que nao eram uma.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace
from functools import partial
from typing import Any

import chess

from .candidates import CONFIDENCE_AUTO_APPLY
from .diagram_review import apply_confirmed_fen, mark_side_contradicted
from .diagram_text import (
    DIAGRAM_TAG,
    leading_comment,
    record_anchor,
    side_was_guessed,
    side_was_read,
    sync_reviewed_blocks,
    trailing_comment,
    with_pdf_in_origin,
)
from .fen_tools import DIAGRAM_MARK, is_valid_fen, start_fen_of
from .game_splitter import GameSegment, split_games
from .normalizer import LiveTextNormalizer
from .parser import MOVE_TOKEN_TYPES, MoveNode, TolerantParser
from .text_ops import apply_edits, nag_end_of
from .tokenizer import PGNTokenizer, Token

#: Quantos meio-lances da linha principal o diagrama ainda pode estar atras do fim
#: do texto da partida. O livro imprime o diagrama ao lado do lance que leva a ele,
#: e a pagina extraida as vezes corre alguns lances adiante antes de o bloco entrar.
#: E o espelho do `parser.DIAGRAM_LOOKAHEAD_PLIES`, que olha para o outro lado: o
#: diagrama de fonte chega **antes** dos lances dele, e este chega depois.
MERGE_LOOKBACK_PLIES = 10

#: O veredito de cada diagrama. Um deles junta; os outros quatro dizem por que nao.
MERGED = "merged"
#: A partida anterior nao tem lance nenhum -- o diagrama nao continua partida, abre uma.
NO_MOVES = "no-moves"
#: Uma linha separadora abre este segmento: quem a escreveu disse que ali comeca outra partida.
SEPARATED = "separated"
#: A FEN do bloco nao e uma posicao; nada a comparar.
UNREADABLE_FEN = "unreadable-fen"
#: A colocacao de pecas nao e nenhuma das posicoes da janela.
MISMATCH = "mismatch"


@dataclass(frozen=True)
class DiagramVerdict:
    """O que foi feito com um diagrama, e por que.

    `site` e `diagram` sao a ancora com que `diagram_text` acha o bloco no texto (o
    nome do PDF com a pagina, e o numero do diagrama): e por eles que quem revisa
    reconhece de qual diagrama o veredito fala.
    """

    site: str
    diagram: str
    reason: str
    #: Quantos meio-lances antes do fim da linha principal o diagrama confere. So em `MERGED`.
    plies_back: int | None = None
    fen: str = ""
    """A posicao da partida no lance da marca, em FEN completo. Vazia fora de `MERGED`.

    E o que a partida prova a mais do que a colocacao de pecas: a vez de jogar, os direitos
    de roque e o en passant daquele lance, que a leitura do diagrama nunca teve de onde tirar
    (`side_to_move`, `font_diagram.deduced_castling`). `apply_diagram_verdicts` a leva ao
    registro do projeto, que ate aqui ficava com o FEN chutado do bloco que saiu do texto.
    """
    side_contradicted: bool = False
    """O primeiro lance do livro depois deste diagrama e do outro lado, e a vez dele foi lida.

    Nunca em `MERGED`: ali o bloco sai do texto e a vez passa a vir dos lances
    (`apply_confirmed_fen`), e nao ha leitura a contradizer. No fim dos campos porque
    `plies_back` e `fen` sao passados por posicao, e o veredito e montado em quatro lugares.
    """


@dataclass(frozen=True)
class DiagramMergeResult:
    text: str
    #: Um veredito por bloco de diagrama do texto, na ordem em que eles aparecem.
    verdicts: tuple[DiagramVerdict, ...]

    @property
    def merged(self) -> tuple[DiagramVerdict, ...]:
        return tuple(verdict for verdict in self.verdicts if verdict.reason == MERGED)


def merge_confirmed_diagrams(text: str, *, locale: str = "en") -> DiagramMergeResult:
    """Junta a partida cortada por cada diagrama cuja posicao os lances dela confirmam.

    Em cadeia: o segundo diagrama de uma partida e comparado com a partida ja
    juntada no primeiro, e nao com o pedaco entre os dois. E o que tira o chute do
    lado a jogar de toda a corrente -- com o corte, cada pedaco partia da FEN do
    bloco anterior, e um lado errado la desalinhava todos os lances daqui para a
    frente.
    """
    # Texto sem bloco de diagrama nenhum -- todo livro colado a mao, todo `.pgn`,
    # toda chamada da suite -- sai daqui sem pagar nem o `split_games`. A passada
    # custa um parse do movetext do documento, e e so o documento que o leitor de
    # PDF escreveu que tem o que ela procura.
    if f'[{DIAGRAM_TAG} "' not in text:
        return DiagramMergeResult(text, ())

    segments = split_games(text)
    reader = _Reader(locale)
    verdicts: list[DiagramVerdict] = []
    done: list[str] = []
    game = _Game.of(text, segments[0])
    for segment in segments[1:]:
        verdict = _absorb(game, text, segment, reader)
        if verdict is not None and verdict.reason == MERGED:
            verdicts.append(verdict)
            continue
        done.append(game.text)
        game = _Game.of(text, segment)
        if verdict is not None:
            # O bloco deste diagrama ficou no texto, e os lances do segmento que ele abre sao
            # os que o livro imprime depois dele: e o primeiro deles que contradiz, ou nao, a
            # vez que a leitura escreveu na `[FEN]`.
            contradicted = side_was_read(segment.headers) and reader.other_side_plays_first(game)
            verdicts.append(replace(verdict, side_contradicted=contradicted))
    done.append(game.text)
    return DiagramMergeResult("".join(done), tuple(verdicts))


# ---------------------------------------------------------------------------
# O que a juncao faz ao registro do diagrama no projeto
# ---------------------------------------------------------------------------

#: O unico estado de revisao em que o diagrama ainda esta na fila -- e tambem o de um registro
#: sem o campo. Rejeitado, ignorado e comentado sao decisoes de pessoa, e aceito ja esta
#: resolvido: a coincidencia dos lances nao passa por cima de nenhum dos quatro.
_UNDECIDED = "pending"


@dataclass(frozen=True)
class DiagramAcceptance:
    """O que a juncao fez aos registros do projeto, e o texto com os comentarios em dia."""

    text: str
    accepted: tuple[dict[str, Any], ...]
    """O registro de cada diagrama que passou a aceito, com o FEN da partida."""
    kept: tuple[dict[str, Any], ...]
    """Os que a partida confirmou e que ja nao estavam pendentes: o registro ficou como estava.

    Decisao de pessoa (rejeitado, ignorado, comentado) ou aceite que a propria politica da
    leitura ja dera. Nos dois casos nao ha fila de onde tirar o diagrama, e por isso o FEN
    deles tambem fica: trocar a posicao de um registro ja decidido e outra decisao, e nao
    esta e que os lances provam.

    O comentario deles no texto e posto em dia como o dos aceitos. O texto convertido e
    sempre mais velho que a decisao -- o bloco foi escrito pela leitura do PDF --, e sem isso
    a segunda conversao do mesmo livro deixava "revisão necessária" ao lado da marca de todo
    diagrama que a primeira ja tinha aceito.
    """
    contradicted: tuple[dict[str, Any], ...]
    """Os que voltaram para a fila porque o lance seguinte contraria a vez lida da pagina.

    O contrario dos aceitos, pela mesma evidencia: ali os lances confirmam a colocacao de
    pecas, aqui eles desmentem o lado. A posicao do registro nao muda
    (`diagram_review.mark_side_contradicted`), e o bloco no texto volta a pedir revisao.
    """


def apply_diagram_verdicts(
    text: str, records: list[dict[str, Any]], verdicts: Iterable[DiagramVerdict]
) -> DiagramAcceptance:
    """Leva ao registro de cada diagrama o que os lances da partida provaram sobre ele.

    A posicao do registro passa a ser a da partida naquele lance, inteira: a colocacao de
    pecas que a comparacao provou, e com ela a vez, o roque e o en passant, que a leitura do
    diagrama nunca teve de onde tirar. Com isso o que se mediu da leitura deixa de descrever
    a posicao, e a politica da R-505 volta a julgar o registro do zero
    (`diagram_review.apply_confirmed_fen`) -- o que o tira da fila, da contagem de pendentes
    da exportacao e do "revisão necessária" do comentario no texto.

    **Decisao de pessoa nao e sobreposta.** Vira aceito so o registro pendente (ou sem o
    campo, que e a mesma coisa). Um diagrama rejeitado na revisao e juntado depois numa
    reconversao continua rejeitado, e com ele a quarentena da partida dele na exportacao: a
    coincidencia dos lances e prova sobre a posicao, nao sobre o que a pessoa quis.

    **E manda de volta para a fila o diagrama que os lances desmentem.** O bloco que nao
    juntou continua no texto abrindo a partida que o segue, e o primeiro lance dela ser do
    outro lado contradiz a vez que a leitura escreveu na `[FEN]`
    (`diagram_review.mark_side_contradicted`). A posicao nao muda. Os dois lados da mesma
    evidencia moram aqui porque sao uma passada so pelo texto: um `sync_reviewed_blocks`
    leva ao bloco de cada diagrama o que o registro dele passou a dizer, e um Ctrl+Z desfaz
    a conversao inteira.

    `records` e mudado no lugar, como `diagram_review.upsert_record`. O texto devolvido e o
    recebido com o comentario de cada marca dizendo o que o registro dela diz.
    """
    by_anchor: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for record in records:
        by_anchor.setdefault(record_anchor(record), []).append(record)
    changes: list[tuple[dict[str, Any], dict[str, Any]]] = []
    accepted: list[dict[str, Any]] = []
    kept: list[dict[str, Any]] = []
    contradicted: list[dict[str, Any]] = []
    for verdict in verdicts:
        # Dois registros com a mesma ancora (o mesmo nome de PDF em pastas diferentes): nada
        # no texto diz de qual deles e a marca, como em `diagram_text.sync_reviewed_blocks`.
        found = by_anchor.get((verdict.site, verdict.diagram), [])
        if len(found) != 1:
            continue
        record = found[0]
        before = dict(record)
        if verdict.side_contradicted:
            # Nunca num veredito `MERGED`: ali a vez passa a vir dos lances.
            if mark_side_contradicted(record):
                contradicted.append(record)
                changes.append((before, record))
            continue
        if verdict.reason != MERGED:
            continue
        if str(record.get("review", _UNDECIDED)) != _UNDECIDED:
            kept.append(record)
            # O texto convertido traz o bloco como a leitura o escreveu, e a decisao veio
            # depois dele: o comentario e comparado com o do registro pendente, que e o que
            # ele diz, e passa a dizer o que o registro diz hoje.
            changes.append(({**record, "review": _UNDECIDED}, record))
            continue
        apply_confirmed_fen(record, verdict.fen)
        if record != before:
            accepted.append(record)
            changes.append((before, record))
    sync = sync_reviewed_blocks(text, changes)
    return DiagramAcceptance(apply_edits(text, sync.edits), tuple(accepted), tuple(kept), tuple(contradicted))


# ---------------------------------------------------------------------------
# A partida sendo montada
# ---------------------------------------------------------------------------


@dataclass
class _Game:
    """A partida sendo montada: o texto dela, onde o movetext comeca, de que posicao parte.

    O texto e a fatia do documento que vai do comeco do segmento ao fim dele, entao
    os segmentos continuam ladrilhando o documento e juntar duas partidas e
    concatenar as fatias sem o bloco de cabecalho do diagrama. Os indices de lance
    que o parser devolve sao relativos a `text`: `body_start` e o `base_offset` que
    o normalizador recebe, e e por isso que `nag_end_of` pode ler `text` direto.
    """

    text: str
    body_start: int
    start_fen: str
    side_guessed: bool = False
    """A vez de jogar de `start_fen` foi adivinhada (`[DiagramOCRSide "default"]`).

    Guardada junto da FEN porque e o cabecalho que a sabe, e e a FEN que ela qualifica: sem
    ela `_Reader.main_line` lia com as brancas a partida que **parte** de um diagrama de vez
    chutada, todo lance impresso das pretas era ilegal, e o diagrama seguinte era comparado
    com uma linha principal que morria no primeiro lance -- ou nao existia (`NO_MOVES`).
    """

    @classmethod
    def of(cls, raw_text: str, segment: GameSegment) -> _Game:
        return cls(
            raw_text[segment.start_offset : segment.end_offset],
            segment.raw_offset - segment.start_offset,
            start_fen_of(segment.headers),
            side_was_guessed(segment.headers),
        )

    def absorb(self, raw_text: str, segment: GameSegment, at: int, *, as_variation: bool = False) -> None:
        """O bloco de cabecalho do diagrama sai, `{[#]}` entra em `at` com o comentario, o corpo no fim.

        O comentario vai junto da marca, e nao fica onde o bloco estava. Ele e a unica coisa
        que diz de que diagrama a marca e -- e a ancora pela qual a revisao reconhece que
        este diagrama ja tem lugar no texto (`diagram_text.place_in_text`) -- e ali ele
        tambem passa a estar ao lado do lance que leva a posicao, e nao ate dez meio-lances
        adiante, onde a pagina extraida por acaso trouxe o bloco.

        `as_variation` poe o corpo entre parenteses **na marca**, em vez de no fim: ele
        continua da posicao do diagrama, e nao de onde a linha parou
        (`_Reader.body_continues_from_the_mark`). O corpo fica onde a `[FEN]` do bloco o
        ancorava, que e o que a juncao tira do texto.
        """
        head, body, comment = _without_the_diagram_comment(self.text, raw_text[segment.raw_offset : segment.end_offset])
        # Longe do bloco, o comentario precisa dizer de que PDF ele e: ele passa a ser a unica
        # ancora deste diagrama no texto, e dois livros com a mesma pagina e o mesmo numero de
        # diagrama escreviam ali comentarios iguais (`diagram_text.with_pdf_in_origin`).
        comment = with_pdf_in_origin(comment, segment.headers.get("Site", ""))
        if as_variation:
            self.text = f"{head[:at]} {DIAGRAM_MARK}{comment} ( {body.strip()} ){head[at:]}"
        else:
            self.text = f"{head[:at]} {DIAGRAM_MARK}{comment}{head[at:]}{body}"


def _without_the_diagram_comment(head: str, body: str) -> tuple[str, str, str]:
    """O texto de cima e o corpo sem o comentario do bloco, e esse comentario para ir com a marca.

    Dois lugares, e os mesmos dois em que o programa escreve o comentario de um bloco
    (`diagram_text._block_comment`): a **primeira** linha do corpo, que e onde o
    reconhecimento do PDF inteiro o poe, abaixo do cabecalho; e o **fim** do texto de cima,
    que e a linha acima do cabecalho, onde a leitura de uma pagina o insere e onde ele esta em
    todo projeto gravado antes da Fase 56. Abaixo primeiro: e onde ele esta nos 226 blocos que
    juntam nos quatro livros de teste.

    Procurado num lugar so, ele deixava de viajar com a marca: ficava onde o bloco estava, uma
    linha adiante dela, e `_merged_place` tem de o excluir ali para nao tomar o comentario de
    um bloco pela marca de outro. Nao escrito -- a leitura de uma pagina pode inserir so o
    cabecalho -- nao ha o que mover, e a marca entra sozinha.

    O indice do lance e do texto de cima antes do corte e continua valendo: ele aponta para um
    lance, e o `rstrip` so tira o espaco que separava o comentario do ultimo deles.
    """
    below = leading_comment(body)
    if below is not None:
        start, end = below
        # `removeprefix` pelo mesmo motivo que o `rstrip` do outro lado: sozinho na linha, o
        # comentario leva a quebra de linha dele, e nao deixa linha em branco no movetext.
        return head, body[:start] + body[end:].removeprefix("\n"), f" {body[start:end]}"
    above = trailing_comment(head)
    if above is None:
        return head, body, ""
    start, end = above
    return head[:start].rstrip() + head[end:], body, f" {head[start:end]}"


# ---------------------------------------------------------------------------
# A comparacao
# ---------------------------------------------------------------------------


def _absorb(game: _Game, raw_text: str, segment: GameSegment, reader: _Reader) -> DiagramVerdict | None:
    """Junta este segmento a `game` se ele e um diagrama que confere; o veredito, ou `None`.

    `None` e "nao e segmento de diagrama": uma partida comum, que corta como sempre
    cortou e sobre a qual nao ha veredito nenhum a dar.
    """
    diagram = segment.headers.get(DIAGRAM_TAG)
    if diagram is None:
        return None
    verdict = partial(DiagramVerdict, segment.headers.get("Site", ""), diagram)
    if segment.content_offset != segment.start_offset:
        # Uma linha separadora abriu este segmento. Juntar as duas partidas
        # engoliria a linha, e com ela o nome que ela da a partida.
        return verdict(SEPARATED)
    placement = _placement_of(segment.headers.get("FEN", ""))
    if placement is None:
        return verdict(UNREADABLE_FEN)
    main_line = reader.main_line(game)
    if not main_line:
        return verdict(NO_MOVES)
    for plies_back, move in enumerate(reversed(main_line[-MERGE_LOOKBACK_PLIES:])):
        board = _board_after(move)
        if board is None or board.board_fen() != placement:
            continue
        # Atras do fim da linha, o corpo abaixo do bloco pode ser alternativa ao lance que o
        # livro imprimiu depois da marca, e nao a continuacao da partida.
        body = raw_text[segment.raw_offset : segment.end_offset]
        alternative = plies_back > 0 and reader.body_continues_from_the_mark(
            body, board, main_line[-plies_back], main_line[-1]
        )
        game.absorb(raw_text, segment, nag_end_of(game.text, move), as_variation=alternative)
        return verdict(MERGED, plies_back, board.fen())
    return verdict(MISMATCH)


def _placement_of(fen: str) -> str | None:
    """A colocacao de pecas desta FEN, como o tabuleiro a escreve; `None` se ela nao e posicao.

    Pelo tabuleiro, e nao pelo primeiro campo do texto: o OCR escreve `8` onde o
    tabuleiro escreve `8` tambem, mas `44` e `2222` sao a mesma fileira vazia para
    o tabuleiro e strings diferentes aqui.
    """
    fen = fen.strip()
    return chess.Board(fen).board_fen() if is_valid_fen(fen) else None


def _board_after(move: MoveNode) -> chess.Board | None:
    """O tabuleiro depois deste lance; `None` se ele nao foi jogado.

    Mesma conta do `parser._compute_fen_after_move`, sem o cache dele: aqui cada
    lance e perguntado uma vez por diagrama, e nao uma vez por variante.

    O tabuleiro, e nao so a colocacao de pecas: a comparacao usa `board_fen()`, e o
    veredito leva o `fen()` inteiro -- a vez, o roque e o en passant daquele lance.
    """
    board = move.parent_board() if move.is_valid else None
    if board is None:
        return None
    if move.is_null_move:
        return board
    try:
        board.push_san(move.display_san)
    except ValueError:
        return None
    return board


def _first_move(tokens: list[Token]) -> tuple[Token | None, Token | None]:
    """O numero impresso e o token do primeiro lance da linha principal deste texto.

    Para na abertura de variante e no resultado: lance de variante nao e o lance que o livro
    joga depois do diagrama, e depois do resultado comeca outra coisa.
    """
    number: Token | None = None
    for token in tokens:
        if token.type == "MOVE_NUMBER":
            number = token
        elif token.type in MOVE_TOKEN_TYPES:
            return number, token
        elif token.type in {"VARIANT_OPEN", "RESULT"}:
            break
    return number, None


def _printed_side(number: Token | None) -> chess.Color | None:
    """De quem o livro diz que e o lance deste numero; `None` quando ele nao imprime numero.

    As reticencias decidem, como em `parser._printed_start_number`: o tokenizador so faz
    numero de `\\d+` com ponto, entao `13...` e das pretas e `13.` das brancas.
    """
    return None if number is None else (chess.BLACK if "..." in number.value else chess.WHITE)


class _Reader:
    """Le o movetext de uma partida com o parser do editor, so para consultar posicoes.

    Um `TolerantParser` so para todas as leituras: `parse` zera o estado dele, e e
    assim que `services.parse_worker.ParsePipeline` o usa. Um por diagrama custaria
    a tabela de candidatos do idioma de novo a cada leitura.
    """

    def __init__(self, locale: str) -> None:
        self._normalizer = LiveTextNormalizer()
        self._tokenizer = PGNTokenizer()
        self._parser = TolerantParser(locale=locale)

    def main_line(self, game: _Game) -> list[MoveNode]:
        """A linha principal desta partida, com a vez que o editor usa para ler esta mesma partida.

        `start_side_guessed` e o que falta para a comparacao enxergar a linha que o editor
        mostra: so com ela o parser troca a vez chutada do bloco pela que os lances impressos
        provam (`parser._deduce_start_side`). Sem ela, a partida que parte de um diagrama de
        vez chutada era lida com a vez errada, e o diagrama de baixo era recusado contra uma
        linha que ninguem ve -- por `NO_MOVES` quando nenhum lance impresso era legal para a
        vez chutada, e por `MISMATCH` quando alguns eram e a linha ia para outro lugar.

        As outras duas bandeiras de `parse` ficam de fora, e nao por esquecimento.
        `start_castling_deduced` so emite aviso, e aviso nenhum sai daqui.
        `start_fen_from_diagram` muda o numero de lance de onde a partida comeca: medido nos
        quatro livros de teste, nao move diagrama nenhum (94/108/8/17, os mesmos sem ela), e
        o veredito aqui e sobre colocacao de pecas, que numero de lance nao muda.
        """
        normalized = self._normalizer.normalize_with_mapping(game.text[game.body_start :], game.body_start)
        return self._parser.parse(
            self._tokenizer.tokenize(normalized),
            start_fen=game.start_fen,
            start_side_guessed=game.side_guessed,
        ).moves

    def body_continues_from_the_mark(
        self, body: str, at_the_mark: chess.Board, after_the_mark: MoveNode, end_of_line: MoveNode
    ) -> bool:
        """O corpo abaixo do bloco parte da posicao do diagrama, e nao de onde a linha parou.

        So se pergunta atras do fim da linha (`plies_back > 0`), que e quando as duas posicoes
        sao diferentes. A pagina extraida trouxe o bloco depois dos lances que o livro imprimiu
        ao lado do diagrama, e dai o corpo pode ser uma de duas coisas: a alternativa ao lance
        que ficou acima do bloco ("37...b4! teria ganhado mais rapido"), que parte da posicao da
        marca, ou a continuacao da partida, que parte do fim da linha.

        Mesma forma de `other_side_plays_first`: a condicao de fundo e que a **posicao da marca
        tenha de poder jogar** o primeiro lance do corpo; depois um dos dois desempates -- o
        numero impresso do corpo e o do lance que vem logo depois da marca (`37...` sobre
        `37...Rxe4`), ou o fim da linha nao joga aquele lance. Legal nos dois lugares com o
        numero de acordo com o fim da linha e continuacao, e corpo sem lance tampouco muda de
        lugar.

        Medido nos quatro livros de teste, nas 48 juncoes com `plies_back > 0`: 19 corpos so a
        posicao da marca joga, 14 so o fim da linha, 7 as duas e 8 nenhuma. Dos 7 de "as duas",
        4 trazem o numero impresso do lance de depois da marca.
        """
        number, move = _first_move(self._tokenizer.tokenize(self._normalizer.normalize_with_mapping(body, 0)))
        if move is None or not self._plays(at_the_mark, at_the_mark.turn, move.value):
            return False
        if number is not None and number.value == after_the_mark.number:
            return True
        end = _board_after(end_of_line)
        return end is None or not self._plays(end, end.turn, move.value)

    def other_side_plays_first(self, game: _Game) -> bool:
        """O primeiro lance deste texto e um lance que so o outro lado poderia estar fazendo.

        Primeiro a condicao de fundo: **o outro lado tem de poder joga-lo**. Depois um dos dois
        desempates -- o numero impresso o da ao outro lado (`13...` sobre uma posicao de
        brancas), ou a vez como foi lida nao o joga. Lance legal dos dois lados com o numero
        de acordo com a leitura nao contradiz nada, e texto sem lance tampouco.

        A condicao de fundo e o que separa um lance do outro lado de um lance que nao e
        continuacao nenhuma. Conferidos a mao, os falsos positivos eram todos deste segundo
        tipo e o numero impresso sozinho os marcava: o livro que repete embaixo do diagrama os
        lances que levaram a ele (*Meu Sistema*, pagina 19: `1.e4` sob a posicao depois de
        `4.d4`) e o que oferece ao outro lado uma continuacao a titulo de exemplo (*Hansen*,
        pagina 16: "e.g., 12.Bd2" sob "How should Black best continue?"). Nos dois, o lance
        nao se joga de lado nenhum, e a vez lida estava certa.

        So os tokens e o tabuleiro, sem passar o parser: a pergunta e sobre o primeiro lance,
        e parsear o segmento inteiro para chegar nele custaria uma leitura por diagrama.
        """
        normalized = self._normalizer.normalize_with_mapping(game.text[game.body_start :], game.body_start)
        number, move = _first_move(self._tokenizer.tokenize(normalized))
        if move is None:
            return False
        board = chess.Board(game.start_fen)
        if not self._plays(board, not board.turn, move.value):
            return False
        return _printed_side(number) == (not board.turn) or not self._plays(board, board.turn, move.value)

    def _plays(self, board: chess.Board, turn: chess.Color, san: str) -> bool:
        """Com `turn` na vez, este token e lance que se joga nesta posicao.

        SAN legal, ou leitura que o resolvedor do idioma da por boa sozinho -- o mesmo limiar
        com que o parser aplica um candidato (`parser._resolve_move_candidate`). O livro
        escreve `Cf3` e `D4xP`, e so o resolvedor sabe que lance e esse.

        Posicao que nao forma com a vez trocada responde `False`: o rei do lado que acabou de
        jogar ficaria em xeque, e isso e evidencia de que a vez lida esta **certa**.
        """
        board = board.copy(stack=False)
        board.turn = turn
        if not board.is_valid():
            return False
        try:
            board.parse_san(san)
            return True
        except ValueError:
            pass
        candidates = self._parser.resolver.resolve(san, board)
        return bool(candidates) and candidates[0].confidence >= CONFIDENCE_AUTO_APPLY
