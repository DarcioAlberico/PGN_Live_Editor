"""A porta de entrada do PDF no OCR de diagramas: abrir, emprestar, renderizar (R-701).

`pdf_io.py` so tinha cobertura de carona, pelo que o `OcrService` passa a usar. O que
faltava era teste do contrato dele, e o contrato tem tres partes:

- **Quem cria fecha; quem recebe nao fecha** (S-61). `OpenPdf` existe como tipo para que o
  pipeline de uma pagina possa receber um documento emprestado sem fechar o documento da
  varredura inteira. Um `with` que fechasse o emprestimo quebraria a pagina *seguinte*,
  longe da causa -- entao o teste confere que o documento emprestado continua lendo
  paginas depois do bloco, e que emprestar nao abre nada de novo.
- **A conferencia de intervalo mora no `open_page`**, com a mensagem que diz quantas
  paginas o documento tem. Era essa mensagem que estava copiada em tres modulos.
- **`render_pdf_page` devolve um array proprio e gravavel** (H, W, 3), nao uma view
  somente-leitura sobre o buffer do `Pixmap`, que morre com ele.

As paginas sao PDFs minimos escritos na unha pelo `tests/pdf_fixture.py` (Helvetica
base-14, MediaBox 612x792), entao a altura e a largura do render sao previsiveis a partir
do DPI. Precisa do extra `diagram-ocr` (numpy, PyMuPDF); sem ele o arquivo e pulado, como
nos outros testes de `chess_diagram_ocr/`.
"""

from __future__ import annotations

import _isolation  # noqa: F401
import pytest

np = pytest.importorskip("numpy")
pymupdf = pytest.importorskip("pymupdf")

from pdf_fixture import write_pdf  # noqa: E402

from pgn_live_editor.chess_diagram_ocr import pdf_io  # noqa: E402
from pgn_live_editor.chess_diagram_ocr.pdf_io import (  # noqa: E402
    OpenPdf,
    open_document,
    open_page,
    render_pdf_page,
)

# O MediaBox do `pdf_fixture`, em pontos. A 72 DPI um ponto e um pixel.
PAGE_WIDTH_PT = 612
PAGE_HEIGHT_PT = 792


@pytest.fixture
def two_pages(tmp_path):
    """Um PDF de duas paginas com textos bem diferentes, para o render distinguir."""
    return write_pdf(tmp_path / "duas.pdf", [["Pagina um"], ["OUTRA PAGINA, outro texto"]])


@pytest.fixture
def locked(tmp_path):
    """O mesmo PDF, salvo com senha de leitura."""
    doc = pymupdf.open()
    doc.new_page()
    path = tmp_path / "com-senha.pdf"
    path.write_bytes(doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="dono", user_pw="leitor"))
    doc.close()
    return path


# ------------------------------------------------------------------ open_document


def test_a_pdf_opens_from_a_path_from_a_string_and_from_bytes(two_pages):
    for source in (two_pages, str(two_pages), two_pages.read_bytes()):
        with open_document(source) as doc:
            assert doc.page_count == 2


def test_the_document_it_opened_is_closed_when_the_block_ends(two_pages):
    with open_document(two_pages) as doc:
        assert not doc.is_closed
    assert doc.is_closed


def test_a_borrowed_document_is_handed_over_as_is_and_stays_open(two_pages):
    """Quem cria fecha; quem recebe nao fecha (S-61)."""
    with open_document(two_pages) as owned:
        borrowed = OpenPdf(source=two_pages, doc=owned)

        with open_document(borrowed) as handed:
            assert handed is owned

        # Se o emprestimo fosse fechado aqui, a pagina seguinte da varredura e que
        # quebraria -- e o sintoma apareceria longe da causa.
        assert not owned.is_closed
        assert owned[1].get_text()


def test_borrowing_an_open_document_opens_nothing_new(two_pages):
    """A conta de aberturas da S-61: uma por varredura, nao uma por pagina."""
    with open_document(two_pages) as owned:
        borrowed = OpenPdf(source=two_pages, doc=owned)
        before = pdf_io._opens

        for index in range(2):
            with open_page(borrowed, index):
                pass
            render_pdf_page(borrowed, index, dpi=72)

        assert pdf_io._opens == before


def test_opening_by_path_opens_the_document_once_per_call(two_pages):
    before = pdf_io._opens

    with open_document(two_pages):
        pass
    with open_document(two_pages):
        pass

    assert pdf_io._opens == before + 2


def test_a_password_protected_file_is_refused_by_name_with_a_way_out(locked):
    with pytest.raises(ValueError) as refusal:
        with open_document(locked):
            pass

    message = str(refusal.value)
    assert locked.name in message
    assert "senha" in message
    # A recusa tem de dizer o que fazer: nenhum caminho deste programa pede senha.
    assert "sem senha" in message


def test_a_password_protected_pdf_in_memory_is_refused_without_a_file_name(locked):
    with pytest.raises(ValueError, match="recebido em memória"):
        with open_document(locked.read_bytes()):
            pass


# ---------------------------------------------------------------------- OpenPdf


def test_an_open_pdf_answers_the_page_count_and_hands_over_pages(two_pages):
    with open_document(two_pages) as doc:
        borrowed = OpenPdf(source=two_pages, doc=doc)

        assert borrowed.page_count == 2
        assert borrowed.page(0).number == 0
        assert borrowed.page(1).number == 1


# -------------------------------------------------------------------- open_page


def test_the_page_asked_for_comes_with_the_document_around_it(two_pages):
    with open_page(two_pages, 1) as (doc, page):
        assert doc.page_count == 2
        assert page.number == 1
        assert "OUTRA" in page.get_text()


@pytest.mark.parametrize("page_index", [-1, 2, 99])
def test_a_page_outside_the_document_is_refused_saying_how_many_there_are(two_pages, page_index):
    with pytest.raises(ValueError) as refusal:
        with open_page(two_pages, page_index):
            pass

    message = str(refusal.value)
    assert str(page_index) in message
    # A faixa na mensagem e o que faltava no erro do PyMuPDF.
    assert "(0..1)" in message


def test_a_single_page_document_says_the_range_is_zero_to_zero(tmp_path):
    one = write_pdf(tmp_path / "uma.pdf", [["so uma"]])

    with pytest.raises(ValueError, match=r"\(0\.\.0\)"):
        with open_page(one, 1):
            pass


# --------------------------------------------------------------- render_pdf_page


def test_a_rendered_page_is_an_rgb_array_the_caller_owns_and_can_write(two_pages):
    image = render_pdf_page(two_pages, 0, dpi=72)

    assert image.shape == (PAGE_HEIGHT_PT, PAGE_WIDTH_PT, 3)
    assert image.dtype == np.uint8
    assert image.flags.writeable
    # Proprio, nao uma view sobre o buffer do `Pixmap`, que morre junto com ele.
    assert image.base is None
    image[0, 0] = (1, 2, 3)
    assert tuple(image[0, 0]) == (1, 2, 3)


def test_the_dpi_scales_the_rendered_page(two_pages):
    assert render_pdf_page(two_pages, 0, dpi=144).shape == (2 * PAGE_HEIGHT_PT, 2 * PAGE_WIDTH_PT, 3)
    assert render_pdf_page(two_pages, 0, dpi=36).shape == (PAGE_HEIGHT_PT // 2, PAGE_WIDTH_PT // 2, 3)


def test_the_default_dpi_is_the_one_the_pipeline_was_calibrated_for(two_pages):
    """220 DPI: trocar o padrao muda o tamanho do tabuleiro que o modelo recebe."""
    expected = round(PAGE_HEIGHT_PT * 220 / 72), round(PAGE_WIDTH_PT * 220 / 72), 3
    assert render_pdf_page(two_pages, 0).shape == expected


def test_each_page_renders_its_own_content(two_pages):
    first = render_pdf_page(two_pages, 0, dpi=72)
    second = render_pdf_page(two_pages, 1, dpi=72)

    assert first.shape == second.shape
    assert not np.array_equal(first, second)
    # Texto preto sobre papel branco: a pagina nao e uma folha em branco.
    assert first.min() == 0
    assert first.max() == 255


def test_rendering_from_a_path_survives_the_document_being_closed(two_pages):
    """O `Pixmap` e lido depois do `with`, entao o render nao pode depender do documento."""
    from_path = render_pdf_page(two_pages, 0, dpi=72)

    with open_document(two_pages) as doc:
        from_borrowed = render_pdf_page(OpenPdf(source=two_pages, doc=doc), 0, dpi=72)

    assert np.array_equal(from_path, from_borrowed)


def test_rendering_a_page_outside_the_document_is_refused_before_any_drawing(two_pages):
    with pytest.raises(ValueError, match=r"\(0\.\.1\)"):
        render_pdf_page(two_pages, 7)
