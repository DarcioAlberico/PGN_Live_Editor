"""Operações puras sobre a fila de revisão de diagramas OCR."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, Literal

import chess

from ..chess_diagram_ocr.fen_utils import check_position
from ..chess_diagram_ocr.provenance import (
    SIDE_SOURCE_MANUAL,
    SIDE_SOURCE_MOVES,
    DiagramProvenance,
    ReviewReason,
    record_fen,
    review_reasons,
)
from ..chess_diagram_ocr.record_fields import as_float, as_int


def record_key(record: dict[str, Any]) -> tuple[str, int, int]:
    """Identidade de uma leitura: documento, página e índice do diagrama.

    Roda em todo registro do projeto, e por isso nunca levanta (R-903): um campo
    estragado num registro tirava do ar a fila de revisao inteira, e nao so aquele
    diagrama.
    """
    return str(record.get("pdf_path", "")), as_int(record.get("page")), as_int(record.get("diagram"))


def pending_records(records: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Devolve pendências únicas, em ordem de origem."""
    result: list[dict[str, Any]] = []
    seen: set[tuple[str, int, int]] = set()
    for record in records:
        if str(record.get("review", "pending")) != "pending":
            continue
        key = record_key(record)
        if key in seen:
            continue
        seen.add(key)
        result.append(record)
    return result


def upsert_record(records: list[dict[str, Any]], record: dict[str, Any]) -> bool:
    """Insere ou atualiza uma leitura; devolve se houve alteração."""
    key = record_key(record)
    for index, current in enumerate(records):
        if record_key(current) == key:
            if current == record:
                return False
            records[index] = dict(record)
            return True
    records.append(dict(record))
    return True


def record_review_reasons(record: Mapping[str, Any]) -> list[ReviewReason]:
    """Os motivos da politica de revisao (R-505) para um registro do projeto.

    Registro gravado antes da R-504 nao tem origem do lado nem margem de orientacao: essas
    regras calam, e valem as que ele tem (confianca, legalidade, orientacao ambigua).
    """
    return review_reasons(
        DiagramProvenance.from_record(record),
        confidence=as_float(record.get("min_confidence")),
        orientation_ambiguous=bool(record.get("orientation_ambiguous", False)),
        side_contradicted=bool(record.get("side_contradicted", False)),
    )


def apply_manual_fen(record: dict[str, Any], fen: str) -> None:
    """A posicao conferida na revisao substitui a lida, e a vez passa a ser decisao humana.

    O estado de revisao sai da mesma politica que julgou a leitura: depois da pessoa, so a
    legalidade do FEN dela ainda segura o diagrama na fila.
    """
    _apply_reviewed_fen(record, fen, SIDE_SOURCE_MANUAL)


def apply_confirmed_fen(record: dict[str, Any], fen: str) -> None:
    """A posicao a que os lances da partida chegaram substitui a lida, e a vez e a deles.

    O mesmo caminho da revisao a mao, com outra fonte: ali quem conferiu foi a pessoa, aqui
    foi a partida -- a colocacao de pecas do diagrama e exatamente a daquele lance
    (`diagram_merge`). O que se mediu da leitura deixa de valer com isso (`CONFIRMED_SOURCES`),
    e a politica da R-505 volta a julgar o registro: so a legalidade da posicao nova ainda o
    segura na fila, e uma posicao a que os lances chegam e legal.

    **A prova e so da colocacao de pecas.** A vez, o roque e o en passant vem da partida, que
    e a melhor fonte que existe para eles, e nao de uma segunda coincidencia conferida.
    """
    _apply_reviewed_fen(record, fen, SIDE_SOURCE_MOVES)


def mark_side_contradicted(record: dict[str, Any]) -> bool:
    """O primeiro lance do livro depois deste diagrama e do outro lado: ele volta para a fila.

    **A posicao nao muda.** O lance seguinte contradizer a vez lida diz que uma das duas
    leituras errou -- a do tabuleiro ou a do lance --, e nao qual: trocar a vez aqui seria
    escolher no escuro. O que entra no registro e o fato, e a politica da R-505 o le como le
    as outras medidas da leitura (`provenance.review_reasons`).

    So o diagrama cuja vez foi lida da pagina chega aqui; quem filtra e quem tem os lances em
    maos (`diagram_merge`, pela tag `[DiagramOCRSide]` do bloco).

    Devolve se o registro mudou. **Decisao de pessoa nao e sobreposta**, e aceite humano
    posterior fica: um registro que a pessoa aceitou com motivo na mesa nao esta onde a
    politica da leitura o poria, e e assim que ele se distingue do aceite da propria politica
    (`_undecided_by_person`).
    """
    if record.get("side_contradicted") or not _undecided_by_person(record):
        return False
    record["side_contradicted"] = True
    record["review"] = "pending" if record_review_reasons(record) else "accepted"
    return True


def _undecided_by_person(record: dict[str, Any]) -> bool:
    """Ninguem decidiu este diagrama na revisao: ele esta onde a politica da leitura o pos.

    `pending` -- e o registro sem o campo -- e a propria fila. `rejected`, `ignored` e
    `commented` sao decisoes de pessoa, como na juncao (`diagram_merge`). `accepted` e dos
    dois: a politica o escreve quando nao sobra motivo nenhum (`services/diagram_ocr`), e o
    botao da fila tambem -- mas esse foi apertado com motivo na mesa, e e o motivo de hoje
    que separa os dois casos sem um campo novo no registro.
    """
    state = str(record.get("review", "pending"))
    if state == "pending":
        return True
    return state == "accepted" and not record_review_reasons(record)


def _apply_reviewed_fen(record: dict[str, Any], fen: str, side_source: str) -> None:
    """A posicao conferida no lugar da lida, e o estado de revisao julgado de novo."""
    position = check_position(fen)
    placement, side = fen.split()[:2]
    record.update(
        placement=placement,
        fen=fen,
        side_to_move=side,
        side_source=side_source,
        side_conflicting=False,
        is_legal=position.is_legal,
        problems=list(position.problems),
        uncertain_squares=[],
    )
    record["review"] = "pending" if record_review_reasons(record) else "accepted"


def pending_only_for_side(record: Mapping[str, Any]) -> bool:
    """Pendente so porque o livro nao diz de quem e a vez: a unica pergunta que se responde em lote.

    E a maior parte da fila (956 de 1 379 nos quatro livros de teste, Fase 60), e por isso a
    fila, o resumo do PDF inteiro e o comentario do diagrama no texto a contam a parte de
    "nao sei ler isto" (Fase 61).
    """
    return str(record.get("review", "pending")) == "pending" and record_review_reasons(record) == [
        ReviewReason.SIDE_UNKNOWN
    ]


def side_decision_fen(record: dict[str, Any], side: Literal["w", "b"] | None = None) -> str | None:
    """O FEN que responde a vez de um diagrama pendente so pelo lado, para `apply_manual_fen`.

    `side` None aceita o lado da leitura; "w" ou "b" impoe a vez. None quando o diagrama tem
    outro motivo ou nao esta pendente, e quando a vez imposta deixa a posicao ilegal: o lote
    responde a pergunta do lado e nenhuma outra. O FEN sai de `chess.Board.fen()`, como no
    dialogo de revisao.
    """
    if not pending_only_for_side(record):
        return None
    board = chess.Board(record_fen(record))
    if side is not None:
        board.turn = side == "w"
    fen = board.fen()
    return fen if check_position(fen).is_legal else None


def set_review_state(records: list[dict[str, Any]], key: tuple[str, int, int], state: str) -> bool:
    """Altera apenas estados conhecidos e preserva o restante do registro."""
    if state not in {"pending", "accepted", "rejected", "commented", "ignored"}:
        raise ValueError(f"Estado de revisão inválido: {state}")
    for record in records:
        if record_key(record) == key:
            if record.get("review") == state:
                return False
            record["review"] = state
            return True
    return False
