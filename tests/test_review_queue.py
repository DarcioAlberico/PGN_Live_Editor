from dataclasses import replace

import _isolation  # noqa: F401

from pgn_live_editor.core.recognition_record import RecognitionRecord, RecordSource, ReviewAction
from pgn_live_editor.core.review_queue import (
    ReviewFilter,
    accept_identical,
    apply_batch_action,
    dismiss,
    filter_records,
    matches,
    restore,
)


def _record(source_id, *, decision="Nf3", rule="ocr", action=ReviewAction.PENDING, game=0, page=2):
    return RecognitionRecord(
        source_id=source_id,
        raw_text="Nf8",
        normalized_text="Nf8",
        interpretation="MOVE_CANDIDATE",
        confidence="low",
        source=RecordSource(0, 3, page=page),
        action=action,
        decision=decision,
        rule_id=rule,
        game=game,
    )


def test_filters_by_game_page_rule_and_altered():
    records = [_record("a"), _record("b", game=1, page=3, decision="Bc4")]
    found = filter_records(records, ReviewFilter(game=1, page=3, rule="ocr", altered="yes"))
    assert [item.source_id for item in found] == ["b"]


def test_accept_identical_is_atomic_for_mixed_proposals():
    records = [_record("a"), _record("b", decision="Bc4")]
    updated, changed = accept_identical(records, {"a", "b"})
    assert changed == 0
    assert all(item.action is ReviewAction.PENDING for item in updated)


def test_accept_identical_and_comment_preserve_source():
    records = [_record("a"), _record("b")]
    records, changed = accept_identical(records, {"a", "b"})
    assert changed == 2
    records, changed = apply_batch_action(records, {"a"}, ReviewAction.COMMENTED)
    assert changed == 1
    assert records[0].comment_text == "Nf8"


def test_dismiss_only_touches_the_chosen_items_still_to_decide():
    records = [
        _record("a"),
        _record("b", action=ReviewAction.ACCEPTED),
        _record("c", action=ReviewAction.WAITING),
        _record("d"),
    ]
    records, changed = dismiss(records, {"a", "b", "c"})
    assert changed == 2
    assert [item.action.value for item in records] == ["rejected", "accepted", "rejected", "pending"]


def test_restore_only_undoes_the_dismissal_of_the_chosen_items():
    actions = {"a": "rejected", "b": "rejected", "c": "accepted", "d": "ignored"}
    records = [replace(_record(name, action=action), decided_at=1.0) for name, action in actions.items()]

    restored = restore(records, {"a", "c", "d"})

    assert restored[1:] == records[1:]
    assert restored[0] == _record("a"), "sem a hora da decisao, e com a proposta que ja tinha"


def test_each_criterion_alone_rejects_a_record_that_differs_only_there():
    record = _record("a", game=1, page=3)
    assert matches(record, ReviewFilter(action="all"))
    rejecting = [
        ReviewFilter(game=2, action="all"),
        ReviewFilter(page=4, action="all"),
        ReviewFilter(rule="other", action="all"),
        ReviewFilter(altered="no", action="all"),
        ReviewFilter(action="accepted"),
    ]
    assert [matches(record, criteria) for criteria in rejecting] == [False] * len(rejecting)
    unaltered = _record("b", decision=None)
    assert matches(unaltered, ReviewFilter(altered="no"))
    assert not matches(unaltered, ReviewFilter(altered="yes"))
