import _isolation  # noqa: F401

from pgn_live_editor.core.diagram_review import apply_manual_fen, pending_records, set_review_state, upsert_record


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

    apply_manual_fen(record, "4k3/8/8/8/8/8/8/4K3 b - - 0 12", legal=True, problems=())

    assert (record["fen"], record["placement"], record["side_to_move"]) == (
        "4k3/8/8/8/8/8/8/4K3 b - - 0 12",
        "4k3/8/8/8/8/8/8/4K3",
        "b",
    )
    assert (record["side_source"], record["side_conflicting"]) == ("manual", False)
    assert (record["uncertain_squares"], record["review"]) == ([], "accepted")
    assert (record["castling"], record["castling_source"]) == ("-", "none")
