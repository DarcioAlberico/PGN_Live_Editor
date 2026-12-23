"""De que pagina de que livro veio cada registro da fila de revisao.

A pagina esta escrita no texto: o leitor de PDF poe `{ PDF livro.pdf - página N }`
antes de cada uma, e o token e da marca que vem acima dele. A marca diz o nome do
livro, e nao a pasta: o endereco e o que a pagina ja tinha ou o do PDF aberto, se
o nome for o mesmo; sem nenhum dos dois, fica so o nome.

A marca de antes da Fase 89 (`{ PDF página N }`) nao diz o livro. Ele fica com a
pagina: passa da pagina da analise anterior para a mesma pagina da nova, e so a
pagina que nao existia antes recebe o livro aberto no momento. Assim um lance
corrigido com outro PDF aberto continua no livro dele.
"""

from __future__ import annotations

from collections import Counter
from typing import NamedTuple

from .header_patterns import PAGE_MARK_RE, book_name
from .recognition_record import RecognitionRecord, align_records


class Origin(NamedTuple):
    page: int | None = None
    pdf_path: str | None = None


class _Page(NamedTuple):
    mark: int  # indice do registro da marca
    number: int
    book: str | None  # o nome escrito na marca


def trace_origins(
    records: list[RecognitionRecord], previous: list[RecognitionRecord], opened: str | None
) -> list[Origin]:
    """A pagina da marca de cada registro, e o livro dela. Sem marca acima, sem pagina e sem livro."""
    pages = _pages(records)
    books = _inherited_books(records, pages, previous)
    return [Origin(page.number, _book(page, books.get(page), opened)) if page else Origin() for page in pages]


def _book(page: _Page, inherited: str | None, opened: str | None) -> str | None:
    if page.book is None:
        return inherited or opened
    named = (book for book in (inherited, opened) if book_name(book).lower() == page.book.lower())
    return next(named, page.book)


def _pages(records: list[RecognitionRecord]) -> list[_Page | None]:
    """A pagina de cada registro; a marca ja e da pagina que ela abre."""
    pages: list[_Page | None] = []
    current: _Page | None = None
    for index, record in enumerate(records):
        # `search`, e nao `match`: um comentario sem `}` engole a marca seguinte.
        mark = PAGE_MARK_RE.search(record.raw_text)
        if mark:
            current = _Page(index, int(mark["page"]), mark["book"])
        pages.append(current)
    return pages


def _inherited_books(
    records: list[RecognitionRecord], pages: list[_Page | None], previous: list[RecognitionRecord]
) -> dict[_Page, str | None]:
    """O livro de cada pagina que ja estava no texto.

    A pagina antiga passa para a nova de mesmo numero com que divide **mais**
    tokens, uma para uma. So a marca nao basta: com a pagina 2 de dois livros no
    texto, a de um ficaria com o livro do outro.
    """
    old_pages = _pages(previous)
    shared: Counter[tuple[_Page, _Page]] = Counter()
    for old_index, new_index in align_records(previous, records):
        old, new = old_pages[old_index], pages[new_index]
        if old and new and old.number == new.number:
            shared[old, new] += 1
    books: dict[_Page, str | None] = {}
    used: set[_Page] = set()
    for (old, new), _count in shared.most_common():
        if old not in used and new not in books:
            used.add(old)
            books[new] = previous[old.mark].source.pdf_path
    return books
