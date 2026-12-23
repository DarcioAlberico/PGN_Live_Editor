"""O documento do PDF inteiro: o texto das paginas com os diagramas no lugar (R-106, R-601).

Sem Qt de proposito: a janela (`ui/controllers/full_pdf.py`) e a linha de comando
(`cli.py`) montam o livro pela mesma funcao.
"""

from __future__ import annotations

from ..chess_diagram_ocr.record_fields import as_int, as_sequence
from ..core.diagram_review import pending_only_for_side
from ..core.diagram_text import diagram_comment, diagram_header_block, needs_review
from ..core.header_patterns import page_mark
from ..core.page_order import page_segments


def full_pdf_document(pages: list[dict[str, object]], book: object = None) -> tuple[str, list[dict[str, object]], str]:
    """O texto, os registros de diagrama e o resumo do reconhecimento do PDF inteiro.

    As paginas chegam do subprocesso pelo `collect_pages`, que entrega de proposito o
    que ele chegou a gravar -- inclusive de uma execucao que morreu no meio. Nenhum
    campo tem tipo garantido aqui, e sao lidos pelos leitores da `record_fields`
    (R-903): uma pagina torta nao pode levar embora a entrega de todas as outras,
    depois de ate uma hora de OCR.

    Cada diagrama entra no **ponto do texto que corresponde a posicao dele na pagina**,
    pelo `text_offset` que o reconhecimento gravou (`core/page_order.py`). No livro o
    diagrama vem antes dos lances que partem dele, e o bloco `[FEN ...]` abre uma partida
    nova: escrito no fim da pagina, ele fazia os lances da pagina N serem lidos a partir
    do diagrama da pagina N-1. Diagrama sem o campo continua indo para o fim da pagina.

    O comentario do diagrama vem **depois** do bloco, e nao na linha de cima dele. O bloco
    abre partida nova, entao tudo o que esta acima dele e movetext da partida anterior: o
    aviso de "revisão necessária" de um diagrama ficava no fim da partida do diagrama
    anterior, descrevendo uma `[FEN]` que nao era a dela. Medido nos quatro livros de teste
    (1.525 diagramas): 1.525 comentarios fora da partida do proprio `[FEN]`, 0 dentro.
    Depois do bloco ele e a primeira coisa do movetext da partida que a `[FEN]` dele abre.
    """
    blocks: list[str] = []
    records: list[dict[str, object]] = []
    pending = 0
    side_only = 0
    for page in pages:
        page_number = as_int(page.get("page"))
        blocks.append(page_mark(page_number, book))
        # O texto cru, e nao o aparado: o `text_offset` do diagrama e um indice nele.
        page_text = str(page.get("text", ""))
        if not page_text.strip():
            if str(page.get("text_method", "")) == "no-text-layer":
                blocks.append("{ OCR de texto necessário nesta página: não há camada de texto no PDF. }")
            elif str(page.get("text_method", "")) == "ocr-failed":
                blocks.append(f"{{ OCR de texto falhou nesta página: {page.get('text_error', '')} }}")
            elif str(page.get("text_method", "")) == "interrupted":
                blocks.append(f"{{ Reconhecimento interrompido aqui: {page.get('ocr_error', '')} }}")
                continue
        page_records = [record for record in as_sequence(page.get("diagrams")) if isinstance(record, dict)]
        for piece, found in page_segments(page_text, page_records):
            if piece:
                blocks.append(piece)
            for record in found:
                records.append(record)
                # A mesma pergunta que escreve `[DiagramOCRReview]` duas linhas abaixo. Com a
                # regra propria daqui o resumo dizia "0 pendente(s)" ao lado de um texto que
                # pedia revisao, em todo registro com estado de revisao desconhecido.
                pending += needs_review(record)
                side_only += needs_review(record) and pending_only_for_side(record)
                blocks.append(diagram_header_block(record))
                blocks.append(diagram_comment(record, problems=False))
        # Depois do texto, como sempre: a pagina sem OCR de diagramas nao tem diagrama
        # nenhum para intercalar, e o aviso e dela inteira.
        ocr_error = str(page.get("ocr_error", "")).strip()
        if ocr_error:
            blocks.append(f"{{ OCR de diagramas indisponível nesta página: {ocr_error} }}")
        blocks.append("")
    failed_pages = sum(bool(str(page.get("ocr_error", "")).strip()) for page in pages)
    # O lado a jogar a parte (Fase 61): e a maior parte das pendencias, e nao pede que se confira
    # a leitura. A soma das duas continua sendo `needs_review`, a pergunta do `[DiagramOCRReview]`.
    reading = pending - side_only
    counts = [f"{reading} pendente(s) de revisão"] if reading else []
    counts += [f"{side_only} só pelo lado a jogar"] if side_only else []
    suffix = "".join(f", {count}" for count in counts)
    failure_suffix = f", {failed_pages} página(s) com falha de OCR" if failed_pages else ""
    summary = f"PDF inteiro carregado: {len(pages)} página(s), {len(records)} diagrama(s){suffix}{failure_suffix}."
    return "\n".join(blocks).strip(), records, summary
