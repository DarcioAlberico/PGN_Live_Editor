import _isolation  # noqa: F401

from pgn_live_editor.chess_diagram_ocr.provenance import ReviewReason
from pgn_live_editor.core.diagram_review import (
    apply_manual_fen,
    pending_records,
    record_review_reasons,
    set_review_state,
    upsert_record,
)


def _record(page=1, diagram=1, review="pending"):
    return {"pdf_path": "livro.pdf", "page": page, "diagram": diagram, "review": review}


def test_pending_records_are_unique_and_filter_accepted():
    records = [_record(), _record(), _record(2), _record(3, review="accepted")]
    assert pending_records(records) == [_record(), _record(2)]


def test_upsert_does_not_duplicate_same_source():
    records = []
    assert upsert_record(records, _record())
    assert not upsert_record(records, _record())
    assert upsert_record(records, {**_record(), "review": "accepted"})
    assert records == [{**_record(), "review": "accepted"}]


def test_review_state_is_validated_and_persisted():
    records = [_record()]
    assert set_review_state(records, ("livro.pdf", 1, 1), "accepted")
    assert records[0]["review"] == "accepted"
    try:
        set_review_state(records, ("livro.pdf", 1, 1), "unknown")
    except ValueError:
        pass
    else:
        raise AssertionError("estado inválido deveria falhar")


def test_a_manual_review_replaces_the_fen_and_makes_the_side_a_human_decision():
    record = {
        **_record(),
        "fen": "4k3/8/8/8/8/8/8/4K3 w - - 0 12",
        "side_to_move": "w",
        "side_source": "default",
        "side_conflicting": True,
        "castling": "-",
        "castling_source": "none",
        "uncertain_squares": [4],
    }

    apply_manual_fen(record, "4k3/8/8/8/8/8/8/4K3 b - - 0 12")

    assert (record["fen"], record["placement"], record["side_to_move"]) == (
        "4k3/8/8/8/8/8/8/4K3 b - - 0 12",
        "4k3/8/8/8/8/8/8/4K3",
        "b",
    )
    assert (record["side_source"], record["side_conflicting"]) == ("manual", False)
    assert (record["uncertain_squares"], record["review"]) == ([], "accepted")
    assert (record["castling"], record["castling_source"]) == ("-", "none")


def _read(**fields):
    """Um registro como o adaptador grava: leitura de maquina, com a proveniencia da R-504."""
    return {
        **_record(),
        "fen": "8/8/5N2/8/7p/8/8/5K1k w - - 0 1",
        "side_source": "legality",
        "side_conflicting": False,
        "castling": "-",
        "castling_source": "none",
        "repaired_squares": [],
        "orientation_margin": 0.9,
        "orientation_ambiguous": False,
        "min_confidence": 0.99,
        **fields,
    }


def test_a_person_who_reviewed_a_doubtful_reading_settles_it():
    """Uma regra so depois da revisao manual, venha ela do lote, do duplo clique ou da fila:
    a leitura duvidosa que a pessoa conferiu e legal sai aceita."""
    record = _read(
        min_confidence=0.41,
        side_source="default",
        # A orientacao duvidosa e o veredito da cascata, e nao mais a margem (R-601): o
        # `orientation_margin` negativo deixou de marcar sozinho, e trocar o campo aqui mantem a
        # leitura de fixture igualmente duvidosa -- cinco motivos, que e a forca do teste.
        orientation_ambiguous=True,
        orientation_margin=-0.2,
        castling="K",
        castling_source="inferred",
        repaired_squares=["e1"],
    )
    assert len(record_review_reasons(record)) == 5

    apply_manual_fen(record, "8/8/5N2/8/7p/8/8/5K1k b - - 0 1")

    assert (record_review_reasons(record), record["review"]) == ([], "accepted")


def test_a_reviewed_position_that_is_still_illegal_stays_pending():
    record = _read()

    # Preto em xeque pela torre de e1 e a vez dada as brancas.
    apply_manual_fen(record, "4k3/8/8/8/8/8/8/4R1K1 w - - 0 1")

    assert record_review_reasons(record) == [ReviewReason.ILLEGAL]
    assert (record["review"], record["is_legal"]) == ("pending", False)
    assert record["problems"]


def test_a_record_saved_before_the_provenance_keeps_only_the_rules_it_can_answer():
    """Sem origem do lado nem margem, essas regras calam; confianca e orientacao ambigua valem."""
    legacy = {**_record(review="accepted"), "fen": "8/8/5N2/8/7p/8/8/5K1k w - - 0 1", "min_confidence": 0.95}

    assert record_review_reasons(legacy) == []
    assert record_review_reasons({**legacy, "min_confidence": 0.5, "orientation_ambiguous": True}) == [
        ReviewReason.LOW_CONFIDENCE,
        ReviewReason.AMBIGUOUS_ORIENTATION,
    ]
