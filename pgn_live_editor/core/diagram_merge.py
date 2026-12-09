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

A janela e da **linha principal**, e nao do ultimo lance lido. Medido nos quatro
livros da Fase 43 (1525 diagramas): o fim da linha principal confirma 138
diagramas; a janela de `MERGE_LOOKBACK_PLIES` meio-lances acrescenta 19, nenhum a
mais de 6 meio-lances do fim. Aceitar tambem a posicao de um lance de variante
acrescentaria 23, e 13 deles estao a oito lances ou mais do fim do texto -- dessa
distancia a coincidencia explica o encontro tão bem quanto o diagrama, e o preco
de errar e juntar duas partidas que nao eram uma.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import partial

import chess

from .diagram_text import DIAGRAM_TAG, trailing_comment
from .fen_tools import DIAGRAM_MARK, is_valid_fen, start_fen_of
from .game_splitter import GameSegment, split_games
from .normalizer import LiveTextNormalizer
from .parser import MoveNode, TolerantParser
from .text_ops import nag_end_of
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
        if _placement_after(move) == placement:
            game.absorb(raw_text, segment, nag_end_of(game.text, move))
            return verdict(MERGED, plies_back)
    return verdict(MISMATCH)


def _placement_of(fen: str) -> str | None:
    """A colocacao de pecas desta FEN, como o tabuleiro a escreve; `None` se ela nao e posicao.

    Pelo tabuleiro, e nao pelo primeiro campo do texto: o OCR escreve `8` onde o
    tabuleiro escreve `8` tambem, mas `44` e `2222` sao a mesma fileira vazia para
    o tabuleiro e strings diferentes aqui.
    """
    fen = fen.strip()
    return chess.Board(fen).board_fen() if is_valid_fen(fen) else None


def _placement_after(move: MoveNode) -> str | None:
    """A colocacao de pecas depois deste lance; `None` se ele nao foi jogado.

    Mesma conta do `parser._compute_fen_after_move`, sem o cache dele: aqui cada
    lance e perguntado uma vez por diagrama, e nao uma vez por variante.
    """
    board = move.parent_board() if move.is_valid else None
    if board is None:
        return None
    if move.is_null_move:
        return board.board_fen()
    try:
        board.push_san(move.display_san)
    except ValueError:
        return None
    return board.board_fen()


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
