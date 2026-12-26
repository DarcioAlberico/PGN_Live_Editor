"""Fila deterministica de revisao dos registros de reconhecimento.

Este modulo nao conhece Qt nem o editor. Ele concentra as regras que tornam
acoes em lote seguras e, por isso, pode ser usado tanto pela interface quanto
por exportadores/diagnosticos. Registros sao imutaveis: cada acao devolve a
lista nova e quantos registros mudaram.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from .recognition_record import RecognitionRecord, ReviewAction


@dataclass(frozen=True)
class ReviewFilter:
    game: int | None = None
    page: int | None = None
    rule: str = "all"
    altered: str = "all"
    action: str = "pending"


def matches(record: RecognitionRecord, criteria: ReviewFilter) -> bool:
    # Cada criterio tem um valor "sem filtro" (None ou "all") que aceita tudo.
    return (
        criteria.game in (None, record.game)
        and criteria.page in (None, record.source.page)
        and criteria.rule in ("all", record.rule_id)
        and (criteria.altered == "all" or record.altered == (criteria.altered == "yes"))
        and criteria.action in ("all", record.action.value)
    )


def filter_records(
    records: Iterable[RecognitionRecord], criteria: ReviewFilter | None = None
) -> list[RecognitionRecord]:
    criteria = criteria or ReviewFilter()
    return [record for record in records if matches(record, criteria)]


def _decide_selected(
    records: list[RecognitionRecord], source_ids: set[str], action: ReviewAction, decision: str | None = None
) -> tuple[list[RecognitionRecord], int]:
    changed = 0
    result = []
    for record in records:
        if record.source_id in source_ids:
            updated = record.decide(action, decision=decision)
            if updated != record:
                changed += 1
            record = updated
        result.append(record)
    return result, changed


def accept_identical(records: list[RecognitionRecord], source_ids: set[str]) -> tuple[list[RecognitionRecord], int]:
    """Aceita um lote so quando todas as propostas sao a mesma correcao.

    Lote misto, proposta vazia ou lote sem correcao nenhuma (proposta igual ao
    bruto) e recusado inteiro -- e a guarda contra aplicar um candidato a
    ambiguidades de OCR que nao tem nada a ver entre si. O aceito leva a
    decisao: o registro diz o que entrou no texto.
    """
    selected = [record for record in records if record.source_id in source_ids]
    proposals = {record.proposal for record in selected}
    if not selected or len(proposals) != 1 or "" in proposals or not all(r.altered for r in selected):
        return records, 0
    return _decide_selected(records, source_ids, ReviewAction.ACCEPTED, decision=proposals.pop())


def apply_batch_action(
    records: list[RecognitionRecord], source_ids: set[str], action: ReviewAction
) -> tuple[list[RecognitionRecord], int]:
    """Aplica uma acao nao destrutiva a identidades exatas."""
    action = ReviewAction(action)
    if action is ReviewAction.ACCEPTED:
        raise ValueError("aceitar em lote e `accept_identical`")
    return _decide_selected(records, source_ids, action)


def can_dismiss(record: RecognitionRecord) -> bool:
    """So se dispensa o que ainda pede uma decisao."""
    return record.action in (ReviewAction.PENDING, ReviewAction.WAITING)


def dismiss(records: list[RecognitionRecord], source_ids: set[str]) -> tuple[list[RecognitionRecord], int]:
    """Tira da fila os itens escolhidos, e so eles. O texto fica como esta."""
    ids = {record.source_id for record in records if record.source_id in source_ids and can_dismiss(record)}
    return apply_batch_action(records, ids, ReviewAction.REJECTED)


def can_restore(record: RecognitionRecord) -> bool:
    """So volta a fila o que foi dispensado dela; o aceito e o comentado mudaram o texto."""
    return record.action is ReviewAction.REJECTED


def restore(records: list[RecognitionRecord], source_ids: set[str]) -> list[RecognitionRecord]:
    """Desfaz a dispensa dos itens escolhidos; o estado de cada um e o que a proxima analise der."""
    return [r.undecided() if r.source_id in source_ids and can_restore(r) else r for r in records]
