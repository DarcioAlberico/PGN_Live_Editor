"""Reconhecimento integral de PDF, fora do processo Qt.

A saida e JSONL: uma linha por pagina, gravada assim que a pagina termina
(R-109 do docs/ROADMAP_V3.md). Se o processo morrer na pagina 300, as 299
anteriores ja estao no arquivo e o editor as aproveita; antes o resultado so
era gravado no fim e uma queda perdia tudo.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from ..core.page_order import PageText, TextBlock, diagram_text_offset
from .diagram_ocr import DiagramOcrAdapter, DiagramRecognition
from .observability import measure
from .text_ocr import OCR_DPIS, recognize_renders, rgb_to_bgra, text_ocr_available

_NO_TEXT = PageText((), (0.0, 0.0, 0.0, 0.0), 0)
"""A pagina lida por OCR: sem camada de texto nao ha indice, e todo diagrama dela vai ao fim."""


def _ocr_page_text(page) -> tuple[str, str, str]:
    """(texto, metodo, erro) de uma pagina sem camada de texto, pelo OCR de texto.

    Falha do OCR e `ocr-failed` com o motivo, nao `no-text-layer`: o problema
    nao esta no PDF, e o usuario precisa saber disso para ir atras (S-15).
    """
    renders = []
    for dpi in OCR_DPIS:
        pixmap = page.get_pixmap(dpi=dpi, alpha=False)
        renders.append((rgb_to_bgra(pixmap.samples, pixmap.width, pixmap.height), pixmap.width, pixmap.height, dpi))
    try:
        return recognize_renders(renders).text, "ocr", ""
    except Exception as exc:  # noqa: BLE001 - uma pagina ruim nao interrompe o livro; o motivo vai junto
        return "", "ocr-failed", f"{type(exc).__name__}: {exc}"


def _page_text(page, page_text: str) -> PageText:
    """A pagina como geometria do texto dela: os blocos que formam `page_text`, e a folha.

    `get_text("blocks")` e `get_text("text")` leem a mesma pagina pelo mesmo caminho, e o
    texto do primeiro, emendado na ordem em que vem, **e** o segundo -- conferido nas 1.440
    paginas dos quatro livros do `testes-livros/`, caractere a caractere. E o que permite
    gravar a posicao do diagrama como indice no texto que o editor recebe, sem mudar uma
    letra desse texto. A promessa e do PyMuPDF e nao do programa, e quem a confere e o
    `length` do `PageText`.

    `* rotation_matrix` poe a caixa no sistema girado, que e o do `bbox_pdf` do diagrama
    (S-129); e a identidade quando a rotacao da pagina e zero.
    """
    import pymupdf as fitz

    blocks: list[TextBlock] = []
    for x0, y0, x1, y1, text, _number, block_type in page.get_text("blocks"):
        if block_type != 0:
            continue
        box = fitz.Rect(x0, y0, x1, y1) * page.rotation_matrix
        blocks.append(TextBlock((float(box.x0), float(box.y0), float(box.x1), float(box.y1)), len(text)))
    rect = page.rect
    return PageText(tuple(blocks), (float(rect.x0), float(rect.y0), float(rect.x1), float(rect.y1)), len(page_text))


def _diagram_record(result: DiagramRecognition, *, pdf_path: str, page: int, text: PageText) -> dict[str, object]:
    """O registro do diagrama com `text_offset`: onde ele entra no texto desta pagina.

    O campo fica de fora quando nao da para saber -- pagina sem camada de texto, diagrama
    sem caixa, nenhum bloco na coluna dele. E o que um JSONL de antes deste campo tambem
    tem, e o editor ja sabe o que fazer com isso: o diagrama vai para o fim da pagina.
    """
    record = result.to_record(pdf_path=pdf_path, page=page)
    offset = None if result.bbox_pdf is None else diagram_text_offset(text, result.bbox_pdf)
    if offset is not None:
        record["text_offset"] = offset
    return record


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("pdf_path", type=Path)
    parser.add_argument("--dpi", type=int, default=220)
    parser.add_argument("--start-page", type=int, default=1)
    parser.add_argument("--end-page", type=int)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)

    import pymupdf as fitz  # extra `diagram-ocr`; importado aqui para o modulo carregar sem ele

    adapter = DiagramOcrAdapter()
    diagrams_total = 0
    with (
        measure("pdf_full_recognition") as metric,
        fitz.open(str(args.pdf_path)) as document,
        args.output.open("w", encoding="utf-8") as output,
    ):
        first = max(1, args.start_page)
        last = min(len(document), args.end_page or len(document))
        total_pages = max(0, last - first + 1)
        for page_index in range(first - 1, last):
            page = document[page_index]
            page_text = page.get_text("text")
            text_method = "text-layer" if page_text.strip() else "no-text-layer"
            text_error = ""
            # A posicao do diagrama no texto so vale para a camada de texto: o texto do OCR
            # abaixo vem de outra leitura, sem posicao nenhuma, e um indice dele cairia em
            # outra frase. Lido aqui porque `page_text` pode virar o do OCR na linha seguinte.
            layout = _page_text(page, page_text) if text_method == "text-layer" else _NO_TEXT
            if not page_text.strip() and text_ocr_available():
                # Livro escaneado: o texto vem do OCR do Windows (services/text_ocr.py).
                page_text, text_method, text_error = _ocr_page_text(page)
            ocr_error = ""
            try:
                diagrams = adapter.recognize_pdf_page(args.pdf_path, page_index, dpi=args.dpi)
            except Exception as exc:  # noqa: BLE001 - uma página problemática não interrompe o livro inteiro
                diagrams = []
                ocr_error = str(exc)
            diagrams_total += len(diagrams)
            metric["pages"] = page_index - first + 2
            metric["diagrams"] = diagrams_total
            record = {
                "page": page_index + 1,
                "text": page_text,
                "text_method": text_method,
                "text_error": text_error,
                "diagrams": [
                    _diagram_record(result, pdf_path=str(args.pdf_path), page=page_index + 1, text=layout)
                    for result in diagrams
                ],
                "ocr_error": ocr_error,
            }
            output.write(json.dumps(record, ensure_ascii=False) + "\n")
            output.flush()
            os.fsync(output.fileno())
            print(
                f"PROGRESS {page_index - first + 2} {total_pages} {len(diagrams)} {diagrams_total}",
                file=sys.stderr,
                flush=True,
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
