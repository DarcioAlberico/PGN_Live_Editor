"""Camada de serviço: o pipeline de OCR sem nenhuma dependência de interface (S-31).

**O problema.** `app_tkinter._detect_and_predict_items` e o `run_ocr_for_boards` do Streamlit
implementavam o mesmo fluxo de forma independente -- detectar, prever com orientação,
inferir o lado a jogar, conferir legalidade -- e já tinham divergido. O Streamlit não
refinava o recorte pelo contorno, não guardava a matriz por casa (então nunca poderia ter o
heatmap da S-21) e não registrava a fonte de detecção da S-12. Cada ganho de precisão das
Fases 2 e 3 precisava ser reimplementado duas vezes, e a segunda vez ficava para trás.

**O que este módulo é.** `OcrService` concentra o pipeline; os dois frontends viram
apresentação. Nada aqui importa `tkinter`, `streamlit` ou `PIL` -- o critério de aceite da
S-31 é justamente poder testá-lo sem Tk, e é o que `tests/test_service.py` faz.

**O que ele devolve.** `RecognizedDiagram` no lugar do `dict[str, Any]` que as duas UIs
passavam adiante. O dicionário não era só falta de tipo: ele obrigava cada frontend a
escolher que chaves valia a pena preencher, e foi assim que as duas leituras divergiram
sem que nada quebrasse.

**O lock não é zelo.** A S-31 aponta o defeito concreto: `reload_model()` é chamada da
thread de treino e zerava o cache do modelo enquanto uma thread de OCR podia estar usando,
e o treino **reescreve o arquivo `.pt`** que uma carga concorrente estaria lendo. Aqui a
carga e o uso do modelo acontecem sob o mesmo lock, então trocar de modelo espera o
reconhecimento em andamento terminar em vez de disputar com ele.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import chess
import cv2
import numpy as np

from .board_detection import NoBoardDetectedError, detect_boards
from .board_split import part_bbox, split_divided_board
from .config import (
    BOARD_SIZE,
    DEFAULT_MAX_BOARDS,
    DEFAULT_MODEL_PATH,
    DEFAULT_ORIENTATION_MODE,
)
from .detection import DiagramCandidate, detect_diagrams_in_pdf_page
from .fen_utils import PositionCheck, check_position, square_name
from .inference import (
    BoardPrediction,
    describe_device,
    load_model,
    predict_with_orientation,
)
from .pdf_io import render_pdf_page
from .pdf_text import DiagramContext, contexts_for_pdf_page
from .provenance import CastlingSource, DiagramProvenance
from .semantics import SideToMove, compose_fen, infer_castling_rights, infer_side_to_move

logger = logging.getLogger(__name__)

REFINE_PAD_RATIO = 0.08
"""Folga em volta do quad antes de procurar o contorno de novo.

Sem folga, o recorte cortaria a própria borda que o detector precisa enxergar para achar
os quatro cantos; com folga demais, ele reencontra o diagrama vizinho."""


@dataclass
class RecognizedDiagram:
    """Um diagrama e tudo que a interface precisa saber sobre ele.

    `is_legal` distingue **três** respostas -- legal, ilegal e não avaliada (`legality`
    ausente). Colapsar as duas últimas em `False` faria a interface gritar "ILEGAL" para o
    que ninguém conferiu.
    """

    index: int
    board_rgb: np.ndarray
    placement: str
    """Só o campo de peças da FEN. A vez mora em `side_to_move`, e juntá-las numa string
    é o que fazia a informação de lado a jogar se perder pelo caminho (S-17)."""

    # --- sinais por casa. Existem sem predição: um item da fila traz os agregados que a
    # --- S-22 gravou, mas não a matriz (64, 13), que custaria ~5,6 MB por livro em JSON.
    min_confidence: float = 0.0
    mean_confidence: float = 0.0
    uncertain_squares: list[int] = field(default_factory=list)
    square_confidences: list[float] = field(default_factory=list)
    changed_squares: list[int] = field(default_factory=list)
    probs: np.ndarray | None = None

    legality: PositionCheck | None = None
    """`None` significa "não avaliada", não "legal"."""

    rotation: int | None = None
    orientation_ambiguous: bool = False
    orientation_reason: str = ""

    quad: list[list[float]] | None = None
    """Os quatro cantos em pixels da página renderizada. `None` no caminho da S-12, que
    localiza por bbox em vez de por contorno -- ali quem responde "onde" é `bbox_pdf`."""

    bbox_pdf: tuple[float, float, float, float] | None = None
    """Onde o diagrama está na página, em **pontos do PDF** (S-41).

    O detector híbrido já carrega isto em cada `DiagramCandidate` desde a S-12, e
    `recognize_page` o descartava: a `RecognizedDiagram` saía sabendo *o que* leu e não
    *de onde*. Pontos, e não pixels, porque a anotação do conjunto de campo precisa
    sobreviver a uma troca de DPI -- 220 hoje, 300 amanhã, e a mesma página passaria a
    ter outro sistema de coordenadas."""

    context: DiagramContext | None = None
    detection_source: str = ""

    side_to_move: str = "w"
    side_to_move_source: str = "default"
    """`"text"`, `"legality"` e `"default"` vêm da S-17; `"manual"` e `"queue"` só a
    interface produz. Por isso é `str` e não o `SideSource` da `semantics`: o conjunto
    aqui é maior que o daquele módulo."""

    side_to_move_reason: str = ""
    side_conflicting: bool = False
    fullmove: int = 1
    """Número do lance na FEN. Vem do lance numerado da legenda; 1 quando ela não diz."""

    castling: str = "-"
    """Direitos de roque que a posicao permite, e que o `fen` leva (ver `CastlingSource`)."""

    castling_source: CastlingSource = "none"
    orientation_margin: float | None = None
    """Margem com sinal da orientacao escolhida (O-09); ver `OrientedPrediction.margin`.
    `None` quando a orientacao foi imposta: nao houve escolha a medir."""

    model_sha256: str = ""
    model_arch: str = ""
    detection_warnings: tuple[str, ...] = ()
    """O que degradou a deteccao desta pagina (O-12; ver `DiagramCandidate.warnings`), mais o
    que ha de particular neste diagrama -- hoje so ser a parte de um tabuleiro dividido (Fase 63).

    O aviso da parte mora aqui, e nao num campo novo, porque este ja chega ao registro pela
    `DiagramProvenance` e e o unico campo de texto livre do registro feito para dizer o que o
    detector sabe e o FEN nao conta. Um campo novo pediria linha em `provenance`,
    `record_fields`, no adaptador e na leitura de JSONL antigo, para o mesmo efeito."""

    prediction: BoardPrediction | None = None
    """A leitura completa, quando houve OCR. É de onde sai o tooltip das 3 classes."""

    # ------------------------------------------------------------------------ construtores

    @classmethod
    def from_prediction(
        cls,
        index: int,
        board_rgb: np.ndarray,
        prediction: BoardPrediction,
        *,
        side: SideToMove,
        rotation: int = 0,
        orientation_ambiguous: bool = False,
        orientation_reason: str = "",
        orientation_margin: float | None = None,
        quad: list[list[float]] | None = None,
        bbox_pdf: tuple[float, float, float, float] | None = None,
        context: DiagramContext | None = None,
        detection_source: str = "",
        detection_warnings: tuple[str, ...] = (),
        model_sha256: str = "",
        model_arch: str = "",
    ) -> RecognizedDiagram:
        decode = prediction.decode
        castling = infer_castling_rights(prediction.fen_board)
        diagram = cls(
            index=index,
            board_rgb=board_rgb,
            placement=prediction.fen_board,
            min_confidence=float(prediction.min_confidence),
            mean_confidence=float(prediction.mean_confidence),
            uncertain_squares=list(prediction.uncertain_squares),
            square_confidences=[float(value) for value in prediction.square_confidences],
            changed_squares=([square for square, _argmax, _final in decode.changed_squares] if decode else []),
            probs=prediction.probs,
            rotation=rotation,
            orientation_ambiguous=orientation_ambiguous,
            orientation_reason=orientation_reason,
            orientation_margin=orientation_margin,
            quad=quad,
            bbox_pdf=bbox_pdf,
            context=context,
            detection_source=detection_source,
            detection_warnings=detection_warnings,
            side_to_move="w" if side.color else "b",
            side_to_move_source=str(side.source),
            side_to_move_reason=side.reason,
            side_conflicting=side.conflicting,
            fullmove=side.fullmove,
            castling=castling,
            castling_source="inferred" if castling != "-" else "none",
            model_sha256=model_sha256,
            model_arch=model_arch,
            prediction=prediction,
        )
        # A legalidade e a do FEN que sai, e nao a de outro montado ao lado.
        diagram.legality = check_position(diagram.fen)
        return diagram

    # ------------------------------------------------------------------ leituras derivadas

    @property
    def fen(self) -> str:
        """O FEN canonico, o unico (R-504): o adaptador e o projeto levam este, sem recompor."""
        color = chess.WHITE if self.side_to_move == "w" else chess.BLACK
        return compose_fen(self.placement, color, castling=self.castling, fullmove=self.fullmove)

    @property
    def provenance(self) -> DiagramProvenance:
        """De onde saiu cada parte do `fen`, no registro que viaja ate o `.plez` (SPEC v3 6.3)."""
        return DiagramProvenance(
            fen=self.fen,
            side_source=self.side_to_move_source,
            side_conflicting=self.side_conflicting,
            castling=self.castling,
            castling_source=self.castling_source,
            repaired_squares=tuple(square_name(index) for index in self.changed_squares),
            # 4 casas decimais bastam para a revisao e cortam o registro de 64 casas pela metade.
            square_confidence={
                square_name(index): round(value, 4) for index, value in enumerate(self.square_confidences)
            },
            model_sha256=self.model_sha256,
            model_arch=self.model_arch,
            orientation_margin=self.orientation_margin,
            detection_warnings=self.detection_warnings,
        )

    @property
    def is_legal(self) -> bool | None:
        return self.legality.is_legal if self.legality is not None else None

    @property
    def is_fatal(self) -> bool | None:
        return self.legality.is_fatal if self.legality is not None else None

    @property
    def problems(self) -> tuple[str, ...]:
        return tuple(self.legality.problems) if self.legality is not None else ()

    @property
    def exercise_number(self) -> int | None:
        return self.context.exercise_number if self.context else None

    @property
    def caption(self) -> str:
        return self.context.caption if self.context else ""


@dataclass(frozen=True)
class RecognitionOptions:
    """Os parâmetros que mudam o que o OCR lê, reunidos para não viajarem soltos."""

    model_path: Path = DEFAULT_MODEL_PATH
    orientation: str = DEFAULT_ORIENTATION_MODE
    max_boards: int = DEFAULT_MAX_BOARDS
    dpi: int = 220

    refine_detected_boards: bool = False
    """Rodar o detector de contorno dentro do quad para alinhar melhor o recorte.

    Vale para imagem solta e para a página renderizada; **não** vale para candidato vindo
    da imagem embutida do PDF, que já sai alinhado pelo warp da S-12 -- ali refinar de novo
    só acrescenta erro. `recognize_page` desliga sozinha, por isso."""

    fallback_to_full_image: bool = False
    """Se nada for detectado, tratar a imagem inteira como o tabuleiro.

    Ligado no recorte de área: quem selecionou um pedaço da página com o mouse já disse
    onde está o diagrama, e recusar por não achar contorno seria ignorar essa informação."""


class OcrService:
    """O pipeline de reconhecimento, com o modelo carregado uma vez e sob lock."""

    def __init__(
        self,
        *,
        model_path: Path | None = None,
        loader: Callable[..., tuple[Any, str]] = load_model,
        confirmed_sha256: str | None = None,
    ) -> None:
        """`loader` troca de onde vem o modelo, mantendo o resto do pipeline igual.

        Serve aos testes, que não têm um `.pt` para carregar, e é o encaixe por onde a
        sessão ONNX da S-30 entra quando alguém quiser o modo rápido na interface -- ela
        já devolve o mesmo par `(modelo, dispositivo)`.

        `confirmed_sha256` é a confirmação do usuário para um modelo de fora (R-507): sem
        ela, um caminho vindo de variável de ambiente ou da interface é recusado.
        """
        self._lock = threading.RLock()
        self._loader = loader
        if confirmed_sha256:
            self._loader = lambda path: loader(path, confirmed_sha256=confirmed_sha256)
        self._model: Any = None
        self._device: str | None = None
        self._loaded_path: Path | None = None
        self._requested_path = Path(model_path) if model_path is not None else DEFAULT_MODEL_PATH

    # ------------------------------------------------------------------------------ modelo

    @property
    def model_path(self) -> Path:
        return self._requested_path

    @property
    def device(self) -> str | None:
        """Dispositivo do modelo carregado, ou `None` se ainda não há um."""
        return self._device

    @contextmanager
    def model_session(self, model_path: Path | None = None) -> Iterator[tuple[Any, str]]:
        """Empresta o modelo pela duração de um bloco, segurando o lock.

        O lock cobre o **uso**, não só a carga. É o que a S-31 pede: enquanto uma página
        está sendo reconhecida, o treino que terminou não consegue trocar o `.pt` debaixo
        dela, e duas threads não disparam duas cargas do mesmo arquivo.
        """
        with self._lock:
            yield self._ensure_model(model_path)

    def _ensure_model(self, model_path: Path | None = None) -> tuple[Any, str]:
        alvo = Path(model_path) if model_path is not None else self._requested_path
        if self._model is None or self._loaded_path != alvo:
            logger.info("Carregando modelo: %s", alvo)
            model, device = self._loader(alvo)
            self._model = model
            self._device = device
            self._loaded_path = alvo
            self._requested_path = alvo
            logger.info("Modelo carregado em %s.", describe_device(device))
        return self._model, str(self._device)

    # -------------------------------------------------------------------------------- PDF

    def render_page(self, pdf_source: Any, page_index: int, *, dpi: int) -> np.ndarray:
        return render_pdf_page(pdf_source, page_index, dpi=dpi)

    # ------------------------------------------------------------------- reconhecimento

    def recognize_page(
        self,
        pdf_source: Any,
        page_index: int,
        page_rgb: np.ndarray | None = None,
        *,
        options: RecognitionOptions,
        candidates: Sequence[DiagramCandidate] | None = None,
    ) -> list[RecognizedDiagram]:
        """Reconhece uma página de PDF pelo detector híbrido da S-12.

        É o caminho que a exportação usa. Ter a interface num detector e o PGN noutro
        recriaria, no recorte, o mesmo desencontro que a S-14 corrigiu na numeração: a tela
        mostrando um diagrama e o `[Diagram "2"]` apontando para outro.

        **`candidates` é para quem já detectou esta página** (S-501). O visualizador roda o
        detector para desenhar os retângulos sobre a folha; sem este parâmetro, mandar ler a
        mesma página roda tudo de novo -- render de imagem embutida, contorno, aparo de moldura
        --, e o log de uma sessão de verdade mostra as mesmas linhas de detecção duas vezes por
        página, uma por marcar e outra por ler.

        **E o que ele corrige é maior que o tempo.** Que o retângulo "3" da tela e o diagrama 3
        da lista sejam o mesmo objeto valia porque o detector é determinístico e recebia a mesma
        entrada -- uma coincidência de que ninguém tinha como se lembrar ao mexer no detector.
        Passando a lista adiante, a identidade passa a ser por construção.

        **Quem passa é quem promete**: os candidatos têm de ser desta página e do mesmo
        `max_boards`, porque é essa lista que numera os diagramas e é dela que sai o recorte
        lido. Conferir aqui não é possível -- um `DiagramCandidate` não carrega de que página
        veio --, e conferir pelo que ele carrega (contar caixas, comparar bbox) daria uma
        resposta que parece garantia e não é. Quem chama guarda a lista com a página ao lado; a
        janela em Qt faz isso em `_candidatos_desta_pagina`.

        **Um candidato pode render mais de um diagrama** desde a Fase 63: o tabuleiro dividido
        vira duas ou quatro leituras. O candidato `n` continua sendo o diagrama `n` -- e a
        primeira parte dele --, e as partes restantes recebem indices depois do ultimo
        candidato, de modo que nenhum diagrama ja numerado muda de numero. Ver `_plan_reads`.
        Por isso a lista devolvida pode ser mais longa que `candidates`, e o indice de um
        diagrama nao e mais a posicao dele na lista; quem precisa do retangulo de uma leitura
        usa `bbox_pdf`, que em cada parte e a sub-caixa dela.
        """
        if page_rgb is None:
            page_rgb = self.render_page(pdf_source, page_index, dpi=options.dpi)

        if candidates is None:
            candidates = detect_diagrams_in_pdf_page(pdf_source, page_index, page_rgb, max_boards=options.max_boards)
        boards = [(candidate.board_rgb, None) for candidate in candidates]
        # Mesmo contexto textual que a exportação lê (S-16): a interface mostrando um lado a
        # jogar e o PGN gravando outro seria pior que não mostrar nada.
        contexts = contexts_for_pdf_page(
            pdf_source,
            page_index,
            [c.bbox_pdf for c in candidates],
        )

        return self._predict_boards(
            image_rgb=page_rgb,
            boards=boards,
            options=options,
            contexts=contexts,
            detection_sources=[candidate.source for candidate in candidates],
            detection_warnings=[candidate.warnings for candidate in candidates],
            # O recorte embutido já vem alinhado pelo warp da S-12; refinar de novo só soma erro.
            refine=False,
            # Onde cada diagrama está na página. O detector já sabia e o serviço jogava fora
            # -- e é o que o conjunto de campo da S-41 precisa para casar com a anotação.
            bboxes_pdf=[candidate.bbox_pdf for candidate in candidates],
        )

    def recognize_image(
        self,
        image_rgb: np.ndarray,
        *,
        options: RecognitionOptions,
        boards: Sequence[tuple[np.ndarray, np.ndarray | None]] | None = None,
    ) -> list[RecognizedDiagram]:
        """Reconhece uma imagem solta: print, foto, recorte ou página já renderizada.

        `boards` permite pular a detecção quando quem chama já sabe onde está o tabuleiro
        (a caixa "a imagem já contém somente um tabuleiro" do Streamlit).
        """
        detected = (
            list(boards) if boards is not None else detect_boards(image_rgb=image_rgb, max_boards=options.max_boards)
        )
        if options.fallback_to_full_image and not detected:
            detected = [(image_rgb, None)]

        return self._predict_boards(
            image_rgb=image_rgb,
            boards=detected,
            options=options,
            contexts=[],
            detection_sources=[],
            refine=options.refine_detected_boards,
        )

    def _predict_boards(
        self,
        *,
        image_rgb: np.ndarray,
        boards: Sequence[tuple[np.ndarray, np.ndarray | None]],
        options: RecognitionOptions,
        contexts: Sequence[DiagramContext | None],
        detection_sources: Sequence[str],
        refine: bool,
        bboxes_pdf: Sequence[tuple[float, float, float, float]] = (),
        detection_warnings: Sequence[tuple[str, ...]] = (),
    ) -> list[RecognizedDiagram]:
        """O núcleo comum: prever, decidir orientação, inferir a vez, conferir legalidade."""
        if not boards:
            # `NoBoardDetectedError` e nao `ValueError` (S-125): quem chama precisa distinguir
            # "esta pagina nao tem diagrama" -- que e resposta, e a mais comum num livro -- de
            # "o reconhecimento quebrou". Com um `ValueError` generico a unica forma de separar
            # os dois era procurar a mensagem dentro do texto da excecao, e `app_tkinter` fazia
            # exatamente isso. A classe ja existia, e `run_main` mapeia as duas para o mesmo
            # codigo de saida 2, entao a CLI da S-126 nao muda de comportamento.
            raise NoBoardDetectedError("Nenhum tabuleiro foi detectado na imagem selecionada.")

        diagrams: list[RecognizedDiagram] = []
        with self.model_session(options.model_path) as (model, device):
            model_sha256, model_arch = _model_identity(model)
            for item in _plan_reads(
                boards,
                image_rgb=image_rgb,
                contexts=contexts,
                detection_sources=detection_sources,
                detection_warnings=detection_warnings,
                bboxes_pdf=bboxes_pdf,
                refine=refine,
            ):
                oriented = predict_with_orientation(
                    item.board_rgb,
                    model,
                    device,
                    mode=options.orientation,  # type: ignore[arg-type]
                )
                prediction = oriented.prediction
                side: SideToMove = infer_side_to_move(prediction.fen_board, item.context)
                diagrams.append(
                    RecognizedDiagram.from_prediction(
                        item.index,
                        item.board_rgb,
                        prediction,
                        side=side,
                        rotation=oriented.rotation,
                        orientation_ambiguous=oriented.ambiguous,
                        orientation_reason=oriented.reason,
                        # Imposta, a orientacao nao tem descartada e a margem 0 nao mede nada.
                        orientation_margin=oriented.margin if oriented.alternative is not None else None,
                        quad=item.quad.tolist() if item.quad is not None else None,
                        bbox_pdf=item.bbox_pdf,
                        context=item.context,
                        detection_source=item.detection_source,
                        detection_warnings=item.detection_warnings,
                        model_sha256=model_sha256,
                        model_arch=model_arch,
                    )
                )
        return diagrams

    # ---------------------------------------------------------------------------- dataset


@dataclass(frozen=True)
class _BoardToRead:
    """Um tabuleiro na fila do leitor, ja com tudo que a `RecognizedDiagram` dele precisa.

    Existe porque um candidato nem sempre e um diagrama: um tabuleiro dividido (Fase 63) vira
    duas ou quatro leituras. Com as seis sequencias paralelas de `_predict_boards` indexadas
    pelo mesmo `idx`, inserir uma leitura no meio exigia mexer nas seis em sincronia -- o tipo
    de costura que so quebra quando ja esta em producao.
    """

    index: int
    board_rgb: np.ndarray
    quad: np.ndarray | None
    bbox_pdf: tuple[float, float, float, float] | None
    context: DiagramContext | None
    detection_source: str
    detection_warnings: tuple[str, ...]


def _plan_reads(
    boards: Sequence[tuple[np.ndarray, np.ndarray | None]],
    *,
    image_rgb: np.ndarray,
    contexts: Sequence[DiagramContext | None],
    detection_sources: Sequence[str],
    detection_warnings: Sequence[tuple[str, ...]],
    bboxes_pdf: Sequence[tuple[float, float, float, float]],
    refine: bool,
) -> list[_BoardToRead]:
    """O que vai ser lido, em ordem de leitura, com o indice de cada leitura ja decidido.

    **Numerar as partes no fim da pagina nao e capricho.** O indice do diagrama e a identidade
    dele em tres lugares que vivem fora desta execucao: o `source_id` do registro (sha de
    `pdf_path|pagina|indice`), a chave `record_key` com que a fila de revisao reencontra o que
    ja foi revisado, e a ancora `[DiagramOCR "n"]` que o bloco do diagrama deixa no texto do
    editor. Dar a segunda parte o indice seguinte **empurraria** todos os diagramas posteriores
    da pagina para um numero novo, e cada revisao ja feita neles passaria a apontar para outro
    diagrama. Entao a primeira parte fica com o indice do candidato -- a pagina continua com o
    diagrama `n` que sempre teve -- e as outras entram depois do ultimo candidato.

    A **ordem da lista** e outra coisa: e a de leitura, com as partes de um candidato juntas,
    logo apos ele. E dela que `core/page_order.page_segments` desempata duas partes que caem no
    mesmo ponto do texto, e por isso a parte da esquerda tem de vir antes da parte da direita.
    """
    plan: list[_BoardToRead] = []
    extra = len(boards)
    for idx, (board_rgb, quad) in enumerate(boards):
        # Sem quad nao ha o que refinar: o recorte e o tabuleiro (O-06).
        if refine and quad is not None:
            board_rgb, quad = refine_board_from_quad(image_rgb, quad)
        bbox = bboxes_pdf[idx] if idx < len(bboxes_pdf) else None
        context = contexts[idx] if idx < len(contexts) else None
        source = detection_sources[idx] if idx < len(detection_sources) else ""
        warnings = detection_warnings[idx] if idx < len(detection_warnings) else ()

        parts = split_divided_board(board_rgb)
        if not parts:
            plan.append(
                _BoardToRead(
                    index=idx,
                    board_rgb=board_rgb,
                    quad=quad,
                    bbox_pdf=bbox,
                    context=context,
                    detection_source=source,
                    detection_warnings=warnings,
                )
            )
            continue

        logger.info("Candidato %d e um tabuleiro dividido: %d partes (Fase 63).", idx, len(parts))
        for order, part in enumerate(parts):
            if order:
                index = extra
                extra += 1
            else:
                index = idx
            plan.append(
                _BoardToRead(
                    index=index,
                    board_rgb=part.board_rgb,
                    # Os cantos sao os do tabuleiro inteiro, e nao os desta parte: repeti-los
                    # aqui diria que a parte ocupa a moldura toda. `None` e o que o resto do
                    # pipeline ja entende por "nao ha cantos medidos"; quem quer saber onde a
                    # parte esta le `bbox_pdf`.
                    quad=None,
                    bbox_pdf=None if bbox is None else part_bbox(bbox, part),
                    context=context,
                    detection_source=source,
                    detection_warnings=(*warnings, part.warning),
                )
            )
    return plan


def _model_identity(model: Any) -> tuple[str, str]:
    """sha256 e arquitetura do modelo carregado (R-504), como `load_model` os deixa nele.

    Vazios quando o carregador nao os registra -- um modelo falso de teste, uma sessao ONNX.
    """
    return str(getattr(model, "checkpoint_sha256", "")), str(getattr(getattr(model, "arch", None), "version", ""))


def refine_board_from_quad(
    image_rgb: np.ndarray,
    quad: np.ndarray,
    pad_ratio: float = REFINE_PAD_RATIO,
) -> tuple[np.ndarray, np.ndarray | None]:
    """Reprocura o contorno dentro da região do quad, para alinhar melhor o recorte.

    O detector de página acha *onde* está o diagrama; rodá-lo de novo numa vizinhança
    apertada acha *os cantos*, e é o alinhamento da grade 8×8 que decide se cada casa cai
    inteira dentro da sua imagem.
    """
    h, w = image_rgb.shape[:2]
    x0 = max(0, int(np.floor(np.min(quad[:, 0]))))
    y0 = max(0, int(np.floor(np.min(quad[:, 1]))))
    x1 = min(w, int(np.ceil(np.max(quad[:, 0]))))
    y1 = min(h, int(np.ceil(np.max(quad[:, 1]))))
    pad = int(max(max(1, x1 - x0), max(1, y1 - y0)) * pad_ratio)

    rx0 = max(0, x0 - pad)
    ry0 = max(0, y0 - pad)
    rx1 = min(w, x1 + pad)
    ry1 = min(h, y1 + pad)
    roi = image_rgb[ry0:ry1, rx0:rx1]
    if roi.size == 0:
        return cv2.resize(image_rgb, (BOARD_SIZE, BOARD_SIZE)), None

    refined = detect_boards(image_rgb=roi, max_boards=1, warn_on_cap=False)
    if not refined:
        return cv2.resize(image_rgb[y0:y1, x0:x1], (BOARD_SIZE, BOARD_SIZE)), quad

    refined_board, refined_quad = refined[0]
    if refined_quad is not None:
        refined_quad = refined_quad + np.array([rx0, ry0], dtype=np.float32)
    return refined_board, refined_quad
