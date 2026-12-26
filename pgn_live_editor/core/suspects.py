"""O que um livro grande precisa ter na fila de revisao, e so isso.

O inventario de `recognition_record` tem um registro por token: num livro de
7 milhoes de caracteres sao 828 mil, dos quais 1 239 pedem revisao -- os outros
nascem aceitos. Refaze-lo a cada analise trava a tela, e grava-lo leva mais de
um minuto. Aqui ficam so os **suspeitos** (o lance que o parser recusou ou leu
sem certeza) e as marcas de pagina, que dizem de onde cada um veio.

Eles saem de cada partida em separado, junto do resumo dela, na analise em
segundo plano: editar uma partida nao rele as outras.
"""

from __future__ import annotations

from bisect import bisect_right
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace

from .header_patterns import PAGE_MARK_RE
from .recognition_record import (
    DOUBTFUL_MOVE,
    Reading,
    RecognitionRecord,
    ReviewAction,
    align_records,
    build_recognition_records,
    reconcile_with_orphans,
    record_id,
)


def is_suspect(record: RecognitionRecord) -> bool:
    """Se o registro fica na fila de um livro grande sem ninguem ter decidido nada sobre ele."""
    return _wanted(record.confidence, record.raw_text)


def _wanted(confidence: str, raw_text: str) -> bool:
    return confidence == "low" or PAGE_MARK_RE.search(raw_text) is not None


def suspects_of(records: Iterable[RecognitionRecord]) -> list[RecognitionRecord]:
    return [record for record in records if is_suspect(record)]


def suspects_in(body: str, readings: Mapping[int, Reading] | None = None) -> tuple[RecognitionRecord, ...]:
    """Os suspeitos de uma partida, com posicoes relativas ao comeco dela.

    `readings`: o que o parser deixou por conferir, nas mesmas posicoes.
    """
    return tuple(build_recognition_records(body, wanted=_wanted, readings=readings))


def readings_of(records: Iterable[RecognitionRecord], offset: int = 0) -> dict[int, Reading]:
    """O que cada suspeito ainda tem por conferir, deslocado de `offset`: o caminho de volta de `suspects_in`."""
    return {
        record.source.start + offset: Reading(
            end=record.source.end + offset,
            text=record.normalized_text if record.interpretation == DOUBTFUL_MOVE else None,
            cascade=record.action is ReviewAction.WAITING,
            suggestion=record.normalized_text if record.altered else None,
        )
        for record in records
        if record.confidence == "low"
    }


def book_records(
    games: Iterable[tuple[int, Iterable[RecognitionRecord]]], document_sha256: str
) -> list[RecognitionRecord]:
    """Os suspeitos das partidas `(posicao, suspeitos)` como registros do livro.

    A identidade conta as ocorrencias no livro inteiro, e nao na partida: e a
    mesma que o inventario completo daria.
    """
    seen: Counter[tuple[str, str]] = Counter()
    records = []
    for offset, suspects in games:
        for record in suspects:
            key = (record.interpretation, record.raw_text)
            source = replace(
                record.source,
                start=record.source.start + offset,
                end=record.source.end + offset,
                document_sha256=document_sha256,
            )
            records.append(replace(record, source_id=record_id(*key, seen[key]), source=source))
            seen[key] += 1
    return records


def is_partial(records: Sequence[RecognitionRecord]) -> bool:
    """Se a lista e a de um livro grande: nenhum token que o programa aceitou sozinho."""
    return all(is_suspect(record) or record.is_human_decision for record in records)


def reconcile_partial(
    fresh: list[RecognitionRecord], previous: Sequence[RecognitionRecord], raw_text: str
) -> tuple[list[RecognitionRecord], list[RecognitionRecord]]:
    """`reconcile_with_orphans` quando um dos lados so tem os suspeitos.

    Alinhar o inventario completo com o parcial deixaria orfa quase toda
    decisao: um lado tem dezenas de tokens entre dois suspeitos, o outro nenhum.
    Alinham-se os suspeitos com os suspeitos. A decisao sobre outro token (um
    lance ilegal virado comentario, por exemplo) anda com o suspeito vizinho.
    """
    new, old = suspects_of(fresh), suspects_of(previous)
    decided, unmatched = reconcile_with_orphans(new, old)
    in_order = iter(decided)
    result = [next(in_order) if is_suspect(record) else record for record in fresh]

    # O suspeito decidido que o programa agora le com certeza continua no texto: anda como os outros.
    others = [record for record in previous if record.is_human_decision and not is_suspect(record)]
    moved, lost = _moved([*others, *unmatched], _anchors(old, new), raw_text)
    return _placed(result, moved), lost


def _anchors(old: list[RecognitionRecord], new: list[RecognitionRecord]) -> list[tuple[int, int]]:
    """Onde cada suspeito que ficou estava e esta; o comeco do texto vale por um."""
    pairs = align_records(old, new)
    return sorted([(0, 0), *((old[a].source.start, new[b].source.start) for a, b in pairs)])


def _placed(records: list[RecognitionRecord], moved: list[RecognitionRecord]) -> list[RecognitionRecord]:
    """Os decididos no lugar do registro do mesmo token, ou entre os vizinhos, na ordem do texto."""
    taken = {record.source.start for record in moved}
    kept = [record for record in records if record.source.start not in taken]
    return sorted([*kept, *moved], key=lambda record: record.source.start)


def _moved(
    records: list[RecognitionRecord], anchors: list[tuple[int, int]], raw_text: str
) -> tuple[list[RecognitionRecord], list[RecognitionRecord]]:
    """Os registros na posicao de agora, e os que nao estao mais no texto.

    O deslocamento e o do suspeito logo antes ou logo depois; so vale se o
    trecho estiver mesmo la.
    """
    moved, lost = [], []
    for record in records:
        source = record.source
        after = bisect_right(anchors, (source.start, len(raw_text)))
        for old_start, new_start in anchors[max(0, after - 1) : after + 1]:
            start, end = source.start + new_start - old_start, source.end + new_start - old_start
            if start >= 0 and raw_text[start:end] == record.raw_text:
                moved.append(replace(record, source=replace(source, start=start, end=end)))
                break
        else:
            lost.append(record)
    return moved, lost
