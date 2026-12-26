from __future__ import annotations

import unittest

import _isolation  # noqa: F401

from pgn_live_editor.core.recognition_record import (
    Reading,
    RecognitionRecord,
    ReviewAction,
    build_recognition_records,
    pending_records,
    reconcile_with_orphans,
)
from pgn_live_editor.core.review_queue import apply_batch_action


def decide(records, raw_text, action):
    return [record.decide(action) if record.raw_text == raw_text else record for record in records]


class RecognitionRecordTests(unittest.TestCase):
    def test_identity_survives_text_inserted_before_token(self):
        original = decide(build_recognition_records("1.e4 Xf6"), "Xf6", ReviewAction.IGNORED)
        target = next(record for record in original if record.raw_text == "Xf6")

        shifted = build_recognition_records("{nota nova} 1.e4 Xf6")
        reconciled = reconcile_with_orphans(shifted, original)[0]
        current = next(record for record in reconciled if record.raw_text == "Xf6")

        self.assertEqual(ReviewAction.IGNORED, current.action)
        self.assertNotEqual(target.source.start, current.source.start)
        self.assertNotEqual(target.source.document_sha256, current.source.document_sha256)

    def test_changed_token_does_not_inherit_old_decision(self):
        previous = decide(build_recognition_records("1.e4 Xf6"), "Xf6", ReviewAction.REJECTED)
        next_records = build_recognition_records("1.e4 Xg6")

        current = reconcile_with_orphans(next_records, previous)[0]

        self.assertEqual(ReviewAction.PENDING, current[-1].action)

    def test_decision_survives_change_of_neighbouring_token(self):
        previous = decide(build_recognition_records("1.e4 Xf6"), "Xf6", ReviewAction.IGNORED)

        current = reconcile_with_orphans(build_recognition_records("1.e4 Xg6 Xf6"), previous)[0]
        self.assertEqual(ReviewAction.IGNORED, current[-1].action)

    def test_context_is_evidence_not_identity(self):
        first = build_recognition_records("1.e4 Xf6")
        second = build_recognition_records("1.d4 Xf6")
        first_token = next(record for record in first if record.raw_text == "Xf6")
        second_token = next(record for record in second if record.raw_text == "Xf6")
        self.assertEqual(first_token.source_id, second_token.source_id)
        self.assertNotEqual(first_token.previous, second_token.previous)

    def test_bulk_actions_are_exact_and_pending_is_filtered(self):
        records = build_recognition_records("1.e4 Xf6")
        source_id = records[-1].source_id

        records, changed = apply_batch_action(records, {source_id}, ReviewAction.REJECTED)
        self.assertEqual(1, changed)
        self.assertEqual([], pending_records([records[-1]]))
        with self.assertRaises(ValueError):
            apply_batch_action(records, {source_id}, "silence")


class ReadingTests(unittest.TestCase):
    """O estado automatico vem do que o parser fez com o lance, e nao da forma do token (Fase 105)."""

    def states(self, text: str, readings) -> dict[str, tuple[str, str, str]]:
        records = build_recognition_records(text, readings=readings)
        return {r.raw_text: (r.action.value, r.confidence, r.rule_id) for r in records}

    def test_without_the_analysis_the_shape_of_the_token_decides(self):
        found = self.states("1.e4 e5", None)
        self.assertEqual(("pending", "low", "tokenizer"), found["e4"])
        self.assertEqual("accepted", found["e5"][0])

    def test_with_the_analysis_only_what_it_left_open_asks_for_review(self):
        found = self.states("1.e4 e5 2.Ke3 Kd4", {8 + 2: Reading(13), 14: Reading(17, cascade=True)})
        self.assertEqual(("accepted", "medium", "tokenizer"), found["e4"])
        self.assertEqual(("accepted", "high", "tokenizer"), found["e5"])
        self.assertEqual(("pending", "low", "lance-recusado"), found["Ke3"])
        self.assertEqual(("waiting", "low", "recusa-em-cascata"), found["Kd4"])

    def proposal(self, reading: Reading) -> tuple[str, tuple[str, ...]]:
        records = build_recognition_records("1.e4 e5 2.Ke3! d5", readings={10: reading})
        record = next(record for record in records if record.source.start == 10)
        self.assertEqual("Ke3!", record.raw_text)
        return record.proposal, record.candidates

    def test_a_refused_move_proposes_what_its_alert_suggests(self):
        """A mesma troca do alerta: o `!` colado, que o alerta nao cobre, fica (Fase 108)."""
        self.assertEqual(("Ke2!", ("Ke2!",)), self.proposal(Reading(13, suggestion="Ke2")))
        self.assertEqual("Ke3!", self.proposal(Reading(13))[0])

    def test_a_suggestion_for_more_text_than_the_token_is_not_proposed(self):
        """Trocar so o token deixaria o resto do trecho do alerta duplicado no texto."""
        self.assertEqual("Ke2", self.proposal(Reading(14, suggestion="Ke2"))[0])
        self.assertEqual("Ke3!", self.proposal(Reading(15, suggestion="Ke2"))[0])

    def test_an_accepted_token_of_low_confidence_was_accepted_by_someone(self):
        """O projeto antigo gravava a aceitacao sem a hora; ela nao pode sumir com a analise nova."""
        old = build_recognition_records("1. e4 Xf6")
        old[-1] = old[-1].decide(ReviewAction.ACCEPTED)
        self.assertTrue(old[-1].is_human_decision)

        fresh = build_recognition_records("1. e4 Xf6", readings={6: Reading(9)})

        self.assertEqual(ReviewAction.ACCEPTED, reconcile_with_orphans(fresh, old)[0][-1].action)

    def test_the_automatic_state_is_never_a_human_decision(self):
        readings = {10: Reading(13), 14: Reading(17, cascade=True)}
        for record in build_recognition_records("1.e4 e5 2.Ke3 Kd4", readings=readings):
            self.assertFalse(record.is_human_decision, record.raw_text)

    def test_the_waiting_state_survives_the_file(self):
        waiting = build_recognition_records("1. e4 Ke3", readings={6: Reading(9, cascade=True)})[-1]
        self.assertEqual(waiting, RecognitionRecord.from_json(waiting.to_json()))


if __name__ == "__main__":
    unittest.main()
