"""O OCR de diagramas de ponta a ponta, com o modelo embutido e paginas sinteticas (R-701).

E o caminho que o adaptador (`services/diagram_ocr.py`) usa: `OcrService.recognize_page`
sobre um PDF e `recognize_image` sobre uma imagem solta. Cada pagina aqui reproduz um
formato do acervo -- imagem embutida, desenho vetorial com moldura, scan da pagina
inteira, pagina com `/Rotate`, diagrama partido em ladrilhos -- e o teste confere o que
quem chama ve: a FEN, de quem e a vez e por que, e onde o diagrama esta na pagina.

Precisa do extra `diagram-ocr` (numpy, OpenCV, PyMuPDF, torch); sem ele o arquivo inteiro
e pulado.
"""

from __future__ import annotations

import _isolation  # noqa: F401
import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("cv2")
pytest.importorskip("torch")
pymupdf = pytest.importorskip("pymupdf")

from chess_diagram_fixture import (  # noqa: E402
    board_png,
    board_rgb,
    divided_board_rgb,
    draw_vector_board,
    new_page,
    png_from_rgb,
)

from pgn_live_editor.chess_diagram_ocr.board_detection import NoBoardDetectedError  # noqa: E402
from pgn_live_editor.chess_diagram_ocr.checkpoint import BUNDLED_MODEL_SHA256, load_checkpoint  # noqa: E402
from pgn_live_editor.chess_diagram_ocr.config import ACCEPT_MIN_CONFIDENCE, DEFAULT_MODEL_PATH  # noqa: E402
from pgn_live_editor.chess_diagram_ocr.detection import detect_diagrams_in_pdf_page  # noqa: E402
from pgn_live_editor.chess_diagram_ocr.pdf_io import render_pdf_page  # noqa: E402
from pgn_live_editor.chess_diagram_ocr.provenance import ReviewReason, review_reasons  # noqa: E402
from pgn_live_editor.chess_diagram_ocr.service import OcrService, RecognitionOptions  # noqa: E402
from pgn_live_editor.services.diagram_ocr import DiagramOcrAdapter  # noqa: E402

# Rei preto em e6 e torre em d6: `64...Kd7?` e lance legal das pretas aqui.
ENDGAME = "8/8/3rk3/P7/8/1K6/8/R7"
# Abertura com pecas em todas as filas: qualquer casa trocada muda a FEN.
ITALIAN = "r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR"
# Rei preto em xeque pela torre de e7: so pode ser a vez das pretas.
BLACK_IN_CHECK = "4k3/4R3/8/8/8/8/8/4K3"
QUIET = "k3r3/8/8/8/8/8/8/4K2R"
# As duas metades de um tabuleiro dividido: cada uma tem um rei so, e juntas dariam dois
# reis pretos -- o sintoma do defeito na p. 111 do *Meu Sistema*.
SPLIT_LEFT = "1k6/1rr5/8/8/8/R7/8/8"
SPLIT_RIGHT = "7k/6p1/8/8/8/8/6P1/5R2"

DIAGRAM = pymupdf.Rect(100, 200, 300, 400)


@pytest.fixture(scope="module")
def service() -> OcrService:
    """Um servico por arquivo: o modelo e carregado na primeira leitura e reaproveitado."""
    return OcrService()


def _pdf(build) -> bytes:
    doc = pymupdf.open()
    build(new_page(doc))
    return doc.tobytes()


def _read(service: OcrService, pdf: bytes, **options):
    return service.recognize_page(pdf, 0, options=RecognitionOptions(**options))


def test_an_embedded_diagram_is_read_with_the_side_from_its_caption_move(service):
    def build(page):
        page.insert_image(DIAGRAM, stream=board_png(ENDGAME))
        page.insert_text((100, 418), "64...Kd7?", fontsize=11)

    (diagram,) = _read(service, _pdf(build))

    assert diagram.placement == ENDGAME
    assert (diagram.side_to_move, diagram.side_to_move_source, diagram.fullmove) == ("b", "caption-move", 64)
    assert diagram.detection_source == "embedded"
    assert diagram.bbox_pdf == pytest.approx(tuple(DIAGRAM))
    assert diagram.is_legal is True
    assert diagram.min_confidence >= ACCEPT_MIN_CONFIDENCE


def test_a_framed_vector_diagram_takes_number_players_and_event_from_the_caption_above(service):
    def build(page):
        page.insert_text((100, 160), "5", fontsize=11)
        page.insert_text((100, 174), "Morphy - Anderssen", fontsize=11)
        page.insert_text((100, 188), "Paris, 1858", fontsize=11)
        draw_vector_board(page, DIAGRAM, ITALIAN)

    (diagram,) = _read(service, _pdf(build))

    assert diagram.placement == ITALIAN
    assert diagram.detection_source == "contour"
    assert diagram.exercise_number == 5
    context = diagram.context
    assert (context.players, context.event, context.year) == (("Morphy", "Anderssen"), "Paris", 1858)
    assert "Morphy - Anderssen" in diagram.caption


def test_each_column_keeps_its_own_side_to_move(service):
    def build(page):
        page.insert_image(pymupdf.Rect(60, 200, 260, 400), stream=board_png(QUIET))
        page.insert_text((60, 418), "White to move", fontsize=11)
        page.insert_image(pymupdf.Rect(330, 200, 530, 400), stream=board_png(BLACK_IN_CHECK))
        page.insert_text((330, 418), "Black to move", fontsize=11)

    diagrams = _read(service, _pdf(build))

    assert [(d.placement, d.side_to_move, d.side_to_move_source) for d in diagrams] == [
        (QUIET, "w", "text"),
        (BLACK_IN_CHECK, "b", "text"),
    ]
    assert [d.context.side_to_move_evidence for d in diagrams] == ["white to move", "black to move"]


def test_without_a_caption_the_position_decides_who_moves(service):
    diagrams = _read(service, _pdf(lambda page: page.insert_image(DIAGRAM, stream=board_png(BLACK_IN_CHECK))))

    assert [(d.side_to_move, d.side_to_move_source, d.side_conflicting) for d in diagrams] == [("b", "legality", False)]


def test_a_caption_contradicted_by_the_position_loses_and_is_flagged(service):
    def build(page):
        page.insert_image(DIAGRAM, stream=board_png(BLACK_IN_CHECK))
        page.insert_text((100, 418), "White to move", fontsize=11)

    (diagram,) = _read(service, _pdf(build))

    assert (diagram.side_to_move, diagram.side_to_move_source, diagram.side_conflicting) == ("b", "legality", True)
    assert diagram.is_legal is True


def test_an_upside_down_diagram_is_turned_back_before_reading(service):
    pdf = _pdf(lambda page: page.insert_image(DIAGRAM, stream=board_png(ITALIAN), rotate=180))

    (diagram,) = _read(service, pdf)

    assert diagram.placement == ITALIAN
    assert (diagram.rotation, diagram.orientation_ambiguous) == (180, False)
    # A girada era a mais confiante, entao a margem com sinal e positiva (O-09).
    assert diagram.provenance.orientation_margin > 0


def test_an_imposed_orientation_is_obeyed_and_said(service):
    pdf = _pdf(lambda page: page.insert_image(DIAGRAM, stream=board_png(ITALIAN)))

    (diagram,) = _read(service, pdf, orientation="0")

    assert (diagram.placement, diagram.rotation) == (ITALIAN, 0)
    assert "imposta" in diagram.orientation_reason


def test_a_page_without_diagrams_says_so_with_its_own_error(service):
    pdf = _pdf(lambda page: page.insert_text((72, 100), "Only prose on this page.", fontsize=11))

    with pytest.raises(NoBoardDetectedError):
        _read(service, pdf)


def test_a_scanned_page_is_read_through_the_board_contour(service):
    def build(page):
        draw_vector_board(page, pymupdf.Rect(150, 300, 350, 500), ITALIAN)
        page.insert_text((150, 520), "Diagram 5", fontsize=11)

    original = pymupdf.open(stream=_pdf(build), filetype="pdf")
    scan = original[0].get_pixmap(dpi=150).tobytes("png")

    (diagram,) = _read(service, _pdf(lambda page: page.insert_image(page.rect, stream=scan)))

    assert (diagram.placement, diagram.detection_source) == (ITALIAN, "contour")


def test_a_landscape_scan_with_page_rotation_keeps_diagram_and_caption_together(service):
    """`/Rotate 90`: o PDF guarda imagem e texto girados, e a pagina se le de pe (S-129)."""
    doc = pymupdf.open()
    page = new_page(doc)
    page.set_rotation(90)
    page.insert_image(DIAGRAM * page.derotation_matrix, stream=board_png(ENDGAME), rotate=90)
    page.insert_text(pymupdf.Point(100, 418) * page.derotation_matrix, "64...Kd7?", fontsize=11, rotate=90)

    (diagram,) = _read(service, doc.tobytes())

    assert diagram.placement == ENDGAME
    assert diagram.bbox_pdf == pytest.approx(tuple(DIAGRAM))
    assert (diagram.side_to_move, diagram.fullmove) == ("b", 64)


def test_a_diagram_stored_as_two_image_strips_is_read_as_one(service):
    image = board_rgb(ITALIAN)

    def build(page):
        page.insert_image(pymupdf.Rect(100, 200, 300, 300), stream=png_from_rgb(image[:120]))
        page.insert_image(pymupdf.Rect(100, 300, 300, 400), stream=png_from_rgb(image[120:]))

    diagrams = _read(service, _pdf(build))

    assert [d.placement for d in diagrams] == [ITALIAN]
    assert diagrams[0].bbox_pdf == pytest.approx(tuple(DIAGRAM))


def test_white_margin_and_frame_inside_the_embedded_image_are_trimmed(service):
    board = board_rgb(ITALIAN)
    padded = np.full((board.shape[0] + 60, board.shape[1] + 60, 3), 255, np.uint8)
    padded[30:-30, 30:-30] = board
    padded[27:29, 27:-27] = padded[-29:-27, 27:-27] = 0
    padded[27:-27, 27:29] = padded[27:-27, -29:-27] = 0

    pdf = _pdf(lambda page: page.insert_image(pymupdf.Rect(100, 200, 330, 430), stream=png_from_rgb(padded)))

    assert [d.placement for d in _read(service, pdf)] == [ITALIAN]


def test_candidates_already_detected_are_the_ones_read(service):
    """S-501: o visualizador detecta para desenhar e passa a lista; o "3" da tela e o 3 lido."""

    def build(page):
        page.insert_image(pymupdf.Rect(60, 200, 260, 400), stream=board_png(QUIET))
        page.insert_image(pymupdf.Rect(330, 200, 530, 400), stream=board_png(ITALIAN))

    pdf = _pdf(build)
    page_rgb = render_pdf_page(pdf, 0, dpi=220)
    candidates = detect_diagrams_in_pdf_page(pdf, 0, page_rgb, max_boards=12)

    diagrams = service.recognize_page(pdf, 0, page_rgb, options=RecognitionOptions(), candidates=candidates[1:])

    assert [(d.index, d.placement, d.bbox_pdf) for d in diagrams] == [(0, ITALIAN, candidates[1].bbox_pdf)]


# ------------------------------------------------------------------- proveniencia (R-504)


def test_the_adapter_hands_over_the_service_fen_without_rebuilding_it(service, tmp_path):
    """O-03: o FEN do editor e o do servico -- vez da legenda e numero do lance inclusive."""

    def build(page):
        page.insert_image(DIAGRAM, stream=board_png(ENDGAME))
        page.insert_text((100, 418), "64...Kd7?", fontsize=11)

    book = tmp_path / "livro.pdf"
    book.write_bytes(_pdf(build))

    (served,) = service.recognize_page(book, 0, options=RecognitionOptions())
    (adapted,) = DiagramOcrAdapter().recognize_pdf_page(book, 0)

    assert adapted.fen == served.fen == f"{ENDGAME} b - - 0 64"
    assert adapted.provenance == served.provenance


def test_each_reading_says_where_its_fen_came_from(service):
    (diagram,) = _read(service, _pdf(lambda page: page.insert_image(DIAGRAM, stream=board_png(BLACK_IN_CHECK))))
    provenance = diagram.provenance
    recorded_arch = load_checkpoint(DEFAULT_MODEL_PATH).arch_version

    assert provenance.fen == diagram.fen == f"{BLACK_IN_CHECK} b - - 0 1"
    assert (provenance.side_source, provenance.side_conflicting) == ("legality", False)
    assert (provenance.castling, provenance.castling_source) == ("-", "none")
    assert (provenance.model_sha256, provenance.model_arch) == (BUNDLED_MODEL_SHA256, recorded_arch)
    assert len(provenance.square_confidence) == 64
    assert min(provenance.square_confidence.values()) == pytest.approx(diagram.min_confidence, abs=1e-4)
    assert provenance.detection_warnings == ()


def test_the_castling_the_position_allows_goes_into_the_fen(service):
    """Rei e torres nas casas de origem dao o direito, e o registro diz que ele foi deduzido.

    Sem ele o `-` negava um direito que a posicao sustenta, e todo `O-O` que o livro joga logo
    depois do diagrama saia ilegal. Quem le o registro sabe de onde o direito veio e a fila o
    manda conferir (`provenance.castling_deduced`).
    """
    (diagram,) = _read(service, _pdf(lambda page: page.insert_image(DIAGRAM, stream=board_png(ITALIAN))))

    assert diagram.fen.split()[2] == "KQkq"
    assert (diagram.provenance.castling, diagram.provenance.castling_source) == ("KQkq", "inferred")
    assert diagram.provenance.fen == diagram.fen


def test_a_well_read_diagram_whose_side_nothing_declares_reaches_the_editor_pending(service, tmp_path):
    """O-02 de ponta a ponta: leitura boa, as duas vezes legais e nada no PDF diz de quem e a vez."""
    book = tmp_path / "livro.pdf"
    book.write_bytes(_pdf(lambda page: page.insert_image(DIAGRAM, stream=board_png(ENDGAME))))

    (adapted,) = DiagramOcrAdapter().recognize_pdf_page(book, 0)

    assert adapted.provenance.side_source == "default"
    assert adapted.review_reasons == [ReviewReason.SIDE_UNKNOWN]
    assert adapted.to_record(pdf_path=str(book), page=1)["review"] == "pending"


def test_an_imposed_orientation_has_no_margin_to_judge(service):
    """Imposta, a orientacao nao foi escolhida: margem `None`, e a politica nao a acusa."""
    (diagram,) = _read(
        service, _pdf(lambda page: page.insert_image(DIAGRAM, stream=board_png(ENDGAME))), orientation="0"
    )

    reasons = review_reasons(diagram.provenance, confidence=diagram.min_confidence, orientation_ambiguous=False)

    assert diagram.provenance.orientation_margin is None
    assert reasons == [ReviewReason.SIDE_UNKNOWN]


def test_a_page_whose_images_cannot_be_listed_says_why_it_fell_back_to_the_contour(service, monkeypatch):
    """O-12: a queda para o contorno chega ao resultado com o motivo."""

    def broken(_page, *_args, **_kwargs):
        raise RuntimeError("xref quebrado")

    pdf = _pdf(lambda page: draw_vector_board(page, DIAGRAM, ITALIAN))
    monkeypatch.setattr(pymupdf.Page, "get_image_info", broken)

    (diagram,) = _read(service, pdf)

    assert diagram.detection_source == "contour"
    (warning,) = diagram.provenance.detection_warnings
    assert "xref quebrado" in warning and "contorno" in warning


def test_diagrams_cut_by_the_page_limit_are_reported_on_the_ones_kept(service):
    def build(page):
        page.insert_image(pymupdf.Rect(60, 200, 260, 400), stream=board_png(QUIET))
        page.insert_image(pymupdf.Rect(330, 200, 530, 400), stream=board_png(ITALIAN))

    (diagram,) = _read(service, _pdf(build), max_boards=1)

    (warning,) = diagram.provenance.detection_warnings
    assert "1 candidato(s)" in warning and "limite de 1" in warning


def test_a_divided_board_is_read_as_one_diagram_per_half(service):
    """Fase 63: cada metade vira um diagrama, com as casas da outra vazias.

    Lido inteiro, o recorte sai com dois reis pretos e uma posicao que nao existe. A prova e
    que cada metade volta com **as pecas dela**, e so com elas, e que o registro diz que
    aquilo e meio tabuleiro -- do contrario quem revisa veria so "falta um rei".
    """
    imagem = divided_board_rgb([SPLIT_LEFT, SPLIT_RIGHT], axis="vertical")
    pdf = _pdf(lambda page: page.insert_image(DIAGRAM, stream=png_from_rgb(imagem)))

    esquerda, direita = _read(service, pdf)

    assert (esquerda.placement, direita.placement) == (SPLIT_LEFT, SPLIT_RIGHT)
    # A caixa de cada parte e a metade da do candidato, que e o que poe as duas em ordem no texto.
    assert esquerda.bbox_pdf == pytest.approx((100.0, 200.0, 200.0, 400.0))
    assert direita.bbox_pdf == pytest.approx((200.0, 200.0, 300.0, 400.0))
    for diagram, lado in ((esquerda, "da esquerda"), (direita, "da direita")):
        (warning,) = diagram.provenance.detection_warnings
        assert warning == f"Tabuleiro dividido: esta leitura e a parte {lado}, com as outras casas vazias."


def test_the_extra_halves_are_numbered_after_the_last_candidate_of_the_page(service):
    """O indice e a identidade do diagrama no registro, na fila e na ancora do texto (Fase 63).

    Numerar a segunda metade como diagrama 1 empurraria o diagrama 1 da pagina para o 2, e
    toda revisao ja feita nele passaria a apontar para outro diagrama.
    """

    def build(page):
        page.insert_image(
            pymupdf.Rect(60, 200, 260, 400),
            stream=png_from_rgb(divided_board_rgb([SPLIT_LEFT, SPLIT_RIGHT], axis="vertical")),
        )
        page.insert_image(pymupdf.Rect(330, 200, 530, 400), stream=board_png(ENDGAME))

    diagrams = _read(service, _pdf(build))

    # Ordem de leitura na lista, identidade no indice: o tabuleiro inteiro continua sendo o 1.
    assert [(d.index, d.placement) for d in diagrams] == [
        (0, SPLIT_LEFT),
        (2, SPLIT_RIGHT),
        (1, ENDGAME),
    ]


def test_a_password_protected_pdf_is_refused_before_reading():
    doc = pymupdf.open()
    new_page(doc).insert_text((72, 100), "secret", fontsize=11)
    locked = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="dono", user_pw="leitor")

    with pytest.raises(ValueError, match="senha"):
        OcrService().recognize_page(locked, 0, options=RecognitionOptions())


def test_a_page_outside_the_document_is_refused():
    pdf = _pdf(lambda page: page.insert_text((72, 100), "one page", fontsize=11))

    with pytest.raises(ValueError):
        OcrService().recognize_page(pdf, 3, options=RecognitionOptions())


# ------------------------------------------------------------------------- imagem solta


def _photo_of_a_page(placement: str) -> np.ndarray:
    """Uma pagina fotografada: fundo branco, o diagrama com moldura no meio."""
    page = np.full((900, 700, 3), 255, np.uint8)
    page[200:520, 150:470] = board_rgb(placement, size=320)
    page[196:199, 146:474] = page[521:524, 146:474] = 0
    page[196:524, 146:149] = page[196:524, 471:474] = 0
    return page


@pytest.mark.parametrize("refine", [False, True])
def test_a_loose_image_is_searched_for_the_board(service, refine):
    diagrams = service.recognize_image(
        _photo_of_a_page(ITALIAN), options=RecognitionOptions(refine_detected_boards=refine)
    )

    assert [d.placement for d in diagrams] == [ITALIAN]
    assert diagrams[0].quad is not None
    assert diagrams[0].side_to_move_source == "default"


def test_a_board_the_caller_already_cropped_skips_detection(service):
    board = board_rgb(ENDGAME)

    diagrams = service.recognize_image(board, options=RecognitionOptions(), boards=[(board, None)])

    assert [(d.placement, d.quad) for d in diagrams] == [(ENDGAME, None)]


def test_refining_a_crop_without_a_quad_reads_the_crop_and_not_the_page(service):
    # Sem quad nao ha o que refinar: a pagina inteira nao pode tomar o lugar do recorte (O-06).
    page = _photo_of_a_page(ITALIAN)
    crop = board_rgb(ENDGAME)

    diagrams = service.recognize_image(
        page, options=RecognitionOptions(refine_detected_boards=True), boards=[(crop, None)]
    )

    assert [(d.placement, d.quad) for d in diagrams] == [(ENDGAME, None)]


def test_an_area_without_a_board_is_refused_or_sent_to_review(service):
    """A area em branco nao produz posicao aceita -- e o motivo mudou de mecanismo (R-601).

    Antes a leitura saia com os dois reis que o decodificador inventava, e a confianca da casa
    reparada (<= 0,5 por construcao, S-132) e que a barrava no gate. Agora o decodificador nao
    inventa rei sem indicio: a leitura e `8/8/8/8/8/8/8/8` com confianca 0,99999, e o que a
    manda para a fila e a **ilegalidade** -- `MISSING_KING`, com os problemas em texto dizendo
    "falta o rei branco", "falta o rei preto" e "tabuleiro vazio". A promessa do teste e a
    mesma e a resposta e mais honesta: nao e uma posicao de que o programa duvida, e nao ha
    posicao ali.
    """
    blank = np.full((300, 300, 3), 255, np.uint8)

    with pytest.raises(NoBoardDetectedError):
        service.recognize_image(blank, options=RecognitionOptions())

    # Quem recortou a area ja disse onde esta o tabuleiro: le, mas nada ali vira posicao.
    (diagram,) = service.recognize_image(blank, options=RecognitionOptions(fallback_to_full_image=True))
    assert diagram.placement == "8/8/8/8/8/8/8/8"
    assert diagram.is_legal is False
    assert ReviewReason.MISSING_KING in review_reasons(
        diagram.provenance, confidence=diagram.min_confidence, orientation_ambiguous=diagram.orientation_ambiguous
    )


def test_a_missing_model_is_refused_instead_of_inventing_a_position(tmp_path):
    missing = tmp_path / "piece_classifier.pt"
    board = board_rgb(ENDGAME)

    with pytest.raises(FileNotFoundError, match="piece_classifier.pt"):
        OcrService().recognize_image(board, options=RecognitionOptions(model_path=missing), boards=[(board, None)])
