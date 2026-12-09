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

O registro do diagrama no projeto tambem muda com isso (`accept_merged_diagrams`): a posicao
dele passa a ser a da partida naquele lance e ele sai aceito, porque a coincidencia exata da
colocacao de pecas e prova melhor do que qualquer coisa que a revisao fosse conferir ali. Com
uma excecao: decisao de pessoa nao e sobreposta.

A janela e da **linha principal**, e nao do ultimo lance lido. Medido nos quatro
livros da Fase 43 (1525 diagramas): o fim da linha principal confirma 138
diagramas; a janela de `MERGE_LOOKBACK_PLIES` meio-lances acrescenta 19, nenhum a
mais de 6 meio-lances do fim. Aceitar tambem a posicao de um lance de variante
acrescentaria 23, e 13 deles estao a oito lances ou mais do fim do texto -- dessa
distancia a coincidencia explica o encontro tão bem quanto o diagrama, e o preco
de errar e juntar duas partidas que nao eram uma.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from functools import partial
from typing import Any

import chess

from .diagram_review import apply_confirmed_fen
from .diagram_text import DIAGRAM_TAG, record_anchor, sync_reviewed_blocks, trailing_comment
from .fen_tools import DIAGRAM_MARK, is_valid_fen, start_fen_of
from .game_splitter import GameSegment, split_games
from .normalizer import LiveTextNormalizer
from .parser import MoveNode, TolerantParser
from .text_ops import apply_edits, nag_end_of
from .tokenizer import PGNTokenizer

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
    (`side_to_move`, `font_diagram.deduced_castling`). `accept_merged_diagrams` a leva ao
    registro do projeto, que ate aqui ficava com o FEN chutado do bloco que saiu do texto.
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
        if verdict is not None:
            verdicts.append(verdict)
            if verdict.reason == MERGED:
                continue
        done.append(game.text)
        game = _Game.of(text, segment)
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


def accept_merged_diagrams(
    text: str, records: list[dict[str, Any]], verdicts: Iterable[DiagramVerdict]
) -> DiagramAcceptance:
    """Aceita o registro de cada diagrama que os lances da partida confirmaram.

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

    `records` e mudado no lugar, como `diagram_review.upsert_record`. O texto devolvido e o
    recebido com o comentario de cada marca dizendo o que o registro dela diz.
    """
    by_anchor: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for record in records:
        by_anchor.setdefault(record_anchor(record), []).append(record)
    changes: list[tuple[dict[str, Any], dict[str, Any]]] = []
    accepted: list[dict[str, Any]] = []
    kept: list[dict[str, Any]] = []
    for verdict in verdicts:
        if verdict.reason != MERGED:
            continue
        # Dois registros com a mesma ancora (o mesmo nome de PDF em pastas diferentes): nada
        # no texto diz de qual deles e a marca, como em `diagram_text.sync_reviewed_blocks`.
        found = by_anchor.get((verdict.site, verdict.diagram), [])
        if len(found) != 1:
            continue
        record = found[0]
        if str(record.get("review", _UNDECIDED)) != _UNDECIDED:
            kept.append(record)
            # O texto convertido traz o bloco como a leitura o escreveu, e a decisao veio
            # depois dele: o comentario e comparado com o do registro pendente, que e o que
            # ele diz, e passa a dizer o que o registro diz hoje.
            changes.append(({**record, "review": _UNDECIDED}, record))
            continue
        before = dict(record)
        apply_confirmed_fen(record, verdict.fen)
        if record != before:
            accepted.append(record)
            changes.append((before, record))
    sync = sync_reviewed_blocks(text, changes)
    return DiagramAcceptance(apply_edits(text, sync.edits), tuple(accepted), tuple(kept))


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

    @classmethod
    def of(cls, raw_text: str, segment: GameSegment) -> _Game:
        return cls(
            raw_text[segment.start_offset : segment.end_offset],
            segment.raw_offset - segment.start_offset,
            start_fen_of(segment.headers),
        )

    def absorb(self, raw_text: str, segment: GameSegment, at: int) -> None:
        """O bloco de cabecalho do diagrama sai, `{[#]}` entra em `at` com o comentario, o corpo no fim.

        O comentario vai junto da marca, e nao fica onde o bloco estava. Ele e a unica coisa
        que diz de que diagrama a marca e -- e a ancora pela qual a revisao reconhece que
        este diagrama ja tem lugar no texto (`diagram_text.place_in_text`) -- e ali ele
        tambem passa a estar ao lado do lance que leva a posicao, e nao ate dez meio-lances
        adiante, onde a pagina extraida por acaso trouxe o bloco.
        """
        body = raw_text[segment.raw_offset : segment.end_offset]
        head, comment = _without_trailing_comment(self.text)
        self.text = f"{head[:at]} {DIAGRAM_MARK}{comment}{head[at:]}{body}"


def _without_trailing_comment(text: str) -> tuple[str, str]:
    """O texto sem o comentario de diagrama que o termina, e esse comentario para ir com a marca.

    O comentario esta no fim porque e a linha de cima do bloco, que e onde o editor o
    escreve. Nao escrito -- a leitura de uma pagina pode inserir so o cabecalho -- nao ha o
    que mover, e a marca entra sozinha. O indice do lance e de antes do corte e continua
    valendo: o `rstrip` so tira o espaco que separava o comentario do ultimo lance.
    """
    span = trailing_comment(text)
    if span is None:
        return text, ""
    start, end = span
    return text[:start].rstrip() + text[end:], f" {text[start:end]}"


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
        if board is not None and board.board_fen() == placement:
            game.absorb(raw_text, segment, nag_end_of(game.text, move))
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
        normalized = self._normalizer.normalize_with_mapping(game.text[game.body_start :], game.body_start)
        return self._parser.parse(self._tokenizer.tokenize(normalized), start_fen=game.start_fen).moves
