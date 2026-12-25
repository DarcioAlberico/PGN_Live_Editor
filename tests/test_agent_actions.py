"""As acoes do painel de alertas pedidas por um agente (Fase 83), com alertas inventados."""

from __future__ import annotations

import unittest

import _isolation  # noqa: F401

from pgn_live_editor.core.issues import (
    ACTION_ACCEPT,
    ACTION_IGNORE,
    ACTION_LEARN,
    ACTION_TO_COMMENT,
    UNRECOGNIZED_MOVE,
    Candidate,
    Issue,
)
from pgn_live_editor.core.recognition_record import ReviewAction, build_recognition_records
from pgn_live_editor.services.agent_actions import Edit, Offer, plan_actions, record_decisions

TEXT = "1. e4 e5 2. Nf3 Qz7 3. Bb5 a6\n"
START = TEXT.index("Qz7")
ALL_ACTIONS = [ACTION_ACCEPT, ACTION_IGNORE, ACTION_LEARN, ACTION_TO_COMMENT]


def issue(candidates: list[Candidate] | None = None, actions: list[str] | None = None, raw: str = "Qz7") -> Issue:
    found = [Candidate("Nc6", 0.9, "ocr", "r"), Candidate("Nf6", 0.5, "ocr", "r")] if candidates is None else candidates
    return Issue(
        "error", UNRECOGNIZED_MOVE, "m", START, START + 3, raw, found, ALL_ACTIONS if actions is None else actions
    )


ID = f"{START}:{START + 3}:{UNRECOGNIZED_MOVE}"


def plan(*actions: object, found: Issue | None = None, in_project: bool = False):
    return plan_actions(TEXT, {ID: found or issue()}, list(actions), in_project)


class AcceptTests(unittest.TestCase):
    def test_accept_writes_the_first_suggestion(self):
        result = plan({"acao": "aceitar", "id": ID})

        self.assertEqual("1. e4 e5 2. Nf3 Nc6 3. Bb5 a6\n", result.apply(TEXT))
        self.assertEqual(
            ("aceitar", ID, "Qz7 -> Nc6"), (result.done[0].kind, result.done[0].target, result.done[0].change)
        )

    def test_accept_takes_the_move_asked_for_among_the_suggestions(self):
        chosen = plan({"acao": "aceitar", "id": ID, "lance": "Nf6"})
        stranger = plan({"acao": "aceitar", "id": ID, "lance": "Bc5"})

        self.assertIn(" Nf6 ", chosen.apply(TEXT))
        self.assertIn("use 'trocar'", stranger.refused[0].reason)
        self.assertEqual([], stranger.done)

    def test_accept_writes_the_replacement_when_the_suggestion_has_one(self):
        inserted = issue([Candidate("Nc6", 0.9, "lost", "r", replacement="Nc6 4. d4")])

        result = plan({"acao": "aceitar", "id": ID}, found=inserted)

        self.assertIn(" Nc6 4. d4 3. Bb5", result.apply(TEXT))

    def test_an_alert_without_suggestion_cannot_be_accepted(self):
        result = plan({"acao": "aceitar", "id": ID}, found=issue([]))

        self.assertEqual("o alerta não tem sugestão", result.refused[0].reason)


class CommentTests(unittest.TestCase):
    def test_comment_wraps_the_excerpt_in_braces(self):
        result = plan({"acao": "comentar", "id": ID})

        self.assertEqual("1. e4 e5 2. Nf3 {Qz7} 3. Bb5 a6\n", result.apply(TEXT))
        self.assertEqual("Qz7 -> {Qz7}", result.done[0].change)

    def test_an_excerpt_that_is_already_a_comment_is_refused(self):
        text = "1. e4 {e5} 2. Nf3\n"
        start = text.index("{")
        found = Issue("error", UNRECOGNIZED_MOVE, "m", start, start + 4, "{e5}", [], [ACTION_TO_COMMENT])

        result = plan_actions(text, {"x": found}, [{"acao": "comentar", "id": "x"}], False)

        self.assertEqual("Este trecho já é um comentário.", result.refused[0].reason)


class ProjectTests(unittest.TestCase):
    def test_ignore_and_learn_go_to_the_project_and_leave_the_text(self):
        result = plan({"acao": "ignorar", "id": ID}, {"acao": "aprender", "id": ID}, in_project=True)

        self.assertEqual(TEXT, result.apply(TEXT))
        self.assertEqual((["Qz7"], [("Qz7", "Nc6")]), (result.ignored, result.learned))

    def test_learn_keeps_the_language_of_the_alert_line(self):
        """Fase 95: a regra vale no idioma em que a analise leu o alerta."""
        found = issue()
        found.locale = "en"

        result = plan({"acao": "aprender", "id": ID}, found=found, in_project=True)

        self.assertEqual(([("Qz7", "Nc6")], "en"), (result.learned, result.done[0].locale))

    def test_learn_takes_the_move_asked_for(self):
        result = plan({"acao": "aprender", "id": ID, "lance": "Nf6"}, in_project=True)

        self.assertEqual([("Qz7", "Nf6")], result.learned)

    def test_the_same_token_is_ignored_once(self):
        result = plan({"acao": "ignorar", "id": ID}, {"acao": "ignorar", "id": ID}, in_project=True)

        self.assertEqual((["Qz7"], 2), (result.ignored, len(result.done)))

    def test_outside_a_project_ignore_and_learn_are_refused(self):
        result = plan({"acao": "ignorar", "id": ID}, {"acao": "aprender", "id": ID})

        self.assertEqual([], result.done)
        self.assertTrue(all(".plez" in item.reason for item in result.refused))

    def test_an_alert_without_text_has_nothing_to_keep(self):
        result = plan({"acao": "ignorar", "id": ID}, found=issue(raw=""), in_project=True)

        self.assertEqual("o alerta não tem texto a guardar no projeto", result.refused[0].reason)


class DecisionTests(unittest.TestCase):
    """Fase 90: o que a janela guarda de cada gesto, o `aplicar` guarda tambem."""

    def test_accepting_a_reading_counts_it_as_the_window_does(self):
        counters = {"Qz7→Nc6": 1}

        _records, offers = record_decisions(plan({"acao": "aceitar", "id": ID}), [], counters, at=5.0)

        self.assertEqual(({"Qz7→Nc6": 2}, []), (counters, offers))

    def test_the_third_acceptance_offers_to_learn(self):
        counters = {"Qz7→Nc6": 2}

        _records, offers = record_decisions(plan({"acao": "aceitar", "id": ID}), [], counters, at=5.0)

        self.assertEqual([Offer("Qz7", "Nc6", 3)], offers)

    def test_past_the_third_it_does_not_offer_again(self):
        counters = {"Qz7→Nc6": 3}

        _records, offers = record_decisions(plan({"acao": "aceitar", "id": ID}), [], counters, at=5.0)

        self.assertEqual((4, []), (counters["Qz7→Nc6"], offers))

    def test_no_offer_when_the_same_list_already_learns_it(self):
        counters = {"Qz7→Nc6": 2}
        both = plan({"acao": "aceitar", "id": ID}, {"acao": "aprender", "id": ID}, in_project=True)

        _records, offers = record_decisions(both, [], counters, at=5.0)

        self.assertEqual((3, []), (counters["Qz7→Nc6"], offers))

    def test_the_move_asked_for_is_the_one_counted(self):
        counters: dict[str, int] = {}

        record_decisions(plan({"acao": "aceitar", "id": ID, "lance": "Nf6"}), [], counters, at=5.0)

        self.assertEqual({"Qz7→Nf6": 1}, counters)

    def test_inserting_a_missing_move_is_not_a_reading_to_learn(self):
        inserted = issue([Candidate("Nc6", 0.9, "lost", "r", replacement="Nc6 4. d4")])
        counters: dict[str, int] = {}

        record_decisions(plan({"acao": "aceitar", "id": ID}, found=inserted), [], counters, at=5.0)

        self.assertEqual({}, counters)

    def test_comment_and_replace_count_nothing(self):
        counters: dict[str, int] = {}
        other = plan(
            {"acao": "comentar", "id": ID}, {"acao": "trocar", "inicio": 0, "fim": 2, "trecho": "1.", "texto": "1."}
        )

        record_decisions(other, [], counters, at=5.0)

        self.assertEqual({}, counters)

    def test_ignoring_marks_the_record_of_that_token(self):
        records = build_recognition_records(TEXT)

        decided, _offers = record_decisions(plan({"acao": "ignorar", "id": ID}, in_project=True), records, {}, at=5.0)

        changed = [
            (old.raw_text, new.action, new.decided_at) for old, new in zip(records, decided, strict=True) if old != new
        ]
        self.assertEqual([("Qz7", ReviewAction.IGNORED, 5.0)], changed)
        self.assertEqual(ReviewAction.PENDING, records[[r.raw_text for r in records].index("Qz7")].action)

    def test_a_record_of_the_same_spelling_elsewhere_is_left_alone(self):
        records = build_recognition_records(TEXT + "4. Qz7\n")

        decided, _offers = record_decisions(plan({"acao": "ignorar", "id": ID}, in_project=True), records, {}, at=5.0)

        self.assertEqual(
            [ReviewAction.IGNORED, ReviewAction.PENDING], [r.action for r in decided if r.raw_text == "Qz7"]
        )

    def test_without_records_ignoring_still_works(self):
        decided, _offers = record_decisions(plan({"acao": "ignorar", "id": ID}, in_project=True), [], {}, at=5.0)

        self.assertEqual([], decided)


class LearnWithoutAlertTests(unittest.TestCase):
    """Fase 93: a terceira aceitacao pode levar a ultima ocorrencia, e o "aprender" fica sem alerta."""

    @staticmethod
    def learn(*actions: object, accepted: tuple[str, ...] = ("Bh5→Bb5",), in_project: bool = True):
        return plan_actions(TEXT, {ID: issue()}, list(actions), in_project, accepted=accepted)

    def test_a_correction_the_project_accepted_is_learned_by_its_text(self):
        result = self.learn({"acao": "aprender", "texto": "Bh5", "lance": "Bb5"})

        self.assertEqual(([], [("Bh5", "Bb5")], TEXT), (result.refused, result.learned, result.apply(TEXT)))
        self.assertEqual("", result.done[0].locale, "sem alerta, nao ha linha que diga o idioma")
        self.assertEqual(
            ("aprender", "Bh5", "dicionário: 'Bh5' -> 'Bb5'"),
            (result.done[0].kind, result.done[0].target, result.done[0].change),
        )

    def test_a_correction_never_accepted_is_refused(self):
        result = self.learn({"acao": "aprender", "texto": "Bh5", "lance": "Bc4"})

        self.assertEqual(([], "Bh5"), (result.done, result.refused[0].target))
        self.assertIn("'Bh5' -> 'Bc4' não foi aceito neste projeto", result.refused[0].reason)

    def test_an_acceptance_earlier_in_the_list_counts(self):
        result = self.learn({"acao": "aceitar", "id": ID}, {"acao": "aprender", "texto": "Qz7", "lance": "Nc6"})

        self.assertEqual(([], [("Qz7", "Nc6")]), (result.refused, result.learned))

    def test_an_acceptance_later_in_the_list_does_not(self):
        result = self.learn({"acao": "aprender", "texto": "Qz7", "lance": "Nc6"}, {"acao": "aceitar", "id": ID})

        self.assertEqual(([1], []), ([item.number for item in result.refused], result.learned))

    def test_inserting_a_missing_move_is_no_acceptance_to_learn(self):
        inserted = issue([Candidate("Nc6", 0.9, "lost", "r", replacement="Nc6 4. d4")])
        actions = [{"acao": "aceitar", "id": ID}, {"acao": "aprender", "texto": "Qz7", "lance": "Nc6"}]

        result = plan_actions(TEXT, {ID: inserted}, actions, True)

        self.assertEqual([2], [item.number for item in result.refused])

    def test_outside_a_project_it_is_refused(self):
        result = self.learn({"acao": "aprender", "texto": "Bh5", "lance": "Bb5"}, in_project=False)

        self.assertIn(".plez", result.refused[0].reason)

    def test_only_learning_goes_without_an_alert(self):
        texts = {"texto": "Bh5", "lance": "Bb5"}
        result = self.learn({"acao": "aceitar", **texts}, {"acao": "ignorar", **texts})

        self.assertEqual(([], []), (result.done, result.learned))
        self.assertEqual(2, sum("o alerta None não existe" in item.reason for item in result.refused))

    def test_the_move_is_required(self):
        result = self.learn({"acao": "aprender", "texto": "Bh5"})

        self.assertEqual("falta o campo 'lance' (texto)", result.refused[0].reason)

    def test_learning_it_in_the_same_list_stops_the_offer(self):
        counters = {"Qz7→Nc6": 2}
        both = self.learn({"acao": "aceitar", "id": ID}, {"acao": "aprender", "texto": "Qz7", "lance": "Nc6"})

        _records, offers = record_decisions(both, [], counters, at=5.0)

        self.assertEqual((3, []), (counters["Qz7→Nc6"], offers))


class ReplaceTests(unittest.TestCase):
    def test_replace_changes_the_excerpt_it_was_told_about(self):
        start = TEXT.index("Bb5")

        result = plan({"acao": "trocar", "inicio": start, "fim": start + 3, "trecho": "Bb5", "texto": "Bc4"})

        self.assertEqual("1. e4 e5 2. Nf3 Qz7 3. Bc4 a6\n", result.apply(TEXT))
        self.assertEqual((f"{start}:{start + 3}", "Bb5 -> Bc4"), (result.done[0].target, result.done[0].change))

    def test_replace_is_refused_when_the_excerpt_changed(self):
        result = plan({"acao": "trocar", "inicio": 0, "fim": 2, "trecho": "9.", "texto": "1."})

        self.assertEqual("o trecho mudou: lá está '1.', não '9.'", result.refused[0].reason)

    def test_replace_outside_the_text_is_refused(self):
        for start, end in ((-1, 2), (3, 2), (0, len(TEXT) + 1)):
            with self.subTest(start=start, end=end):
                result = plan({"acao": "trocar", "inicio": start, "fim": end, "trecho": "", "texto": "x"})

                self.assertIn("fora do texto", result.refused[0].reason)

    def test_a_replace_at_the_very_end_is_an_insertion(self):
        end = len(TEXT)

        result = plan({"acao": "trocar", "inicio": end, "fim": end, "trecho": "", "texto": "1-0\n"})

        self.assertEqual(TEXT + "1-0\n", result.apply(TEXT))

    def test_fields_of_the_wrong_type_are_refused(self):
        broken = (
            ({"inicio": True, "fim": 2, "trecho": "1.", "texto": "x"}, "'inicio' (número)"),
            ({"inicio": 0, "fim": "2", "trecho": "1.", "texto": "x"}, "'fim' (número)"),
            ({"inicio": 0, "fim": 2, "texto": "x"}, "'trecho' (texto)"),
            ({"inicio": 0, "fim": 2, "trecho": "1."}, "'texto' (texto)"),
        )
        for fields, expected in broken:
            with self.subTest(fields=fields):
                result = plan({"acao": "trocar", **fields})

                self.assertIn(expected, result.refused[0].reason)


class GuardTests(unittest.TestCase):
    def test_an_alert_that_is_gone_is_refused(self):
        result = plan({"acao": "aceitar", "id": "1:2:X"})

        self.assertEqual(("aceitar", "1:2:X"), (result.refused[0].kind, result.refused[0].target))
        self.assertIn("não existe na análise", result.refused[0].reason)

    def test_an_action_the_alert_does_not_offer_is_refused(self):
        result = plan({"acao": "comentar", "id": ID}, found=issue(actions=[ACTION_ACCEPT]))

        self.assertEqual("o alerta não aceita 'comentar'", result.refused[0].reason)

    def test_unknown_actions_and_non_objects_are_refused_by_number(self):
        result = plan({"acao": "apagar", "id": ID}, "aceitar", {"acao": "aceitar", "id": ID})

        self.assertEqual([1, 2], [item.number for item in result.refused])
        self.assertIn("ação desconhecida: 'apagar'", result.refused[0].reason)
        self.assertEqual(
            ("", "", "a ação não é um objeto JSON"),
            (result.refused[1].kind, result.refused[1].target, result.refused[1].reason),
        )
        self.assertEqual([3], [item.number for item in result.done])

    def test_a_second_edit_on_the_same_excerpt_is_refused(self):
        result = plan({"acao": "aceitar", "id": ID}, {"acao": "comentar", "id": ID})

        self.assertEqual("mexe no mesmo trecho da ação 1", result.refused[0].reason)
        self.assertEqual("1. e4 e5 2. Nf3 Nc6 3. Bb5 a6\n", result.apply(TEXT))

    def test_edits_apply_in_any_order_given(self):
        # A troca de antes muda o tamanho do texto: aplicada primeiro, moveria a de depois.
        knight = TEXT.index("Nf3")
        result = plan(
            {"acao": "aceitar", "id": ID},
            {"acao": "trocar", "inicio": knight, "fim": knight + 3, "trecho": "Nf3", "texto": "Nf3!?"},
        )

        self.assertEqual("1. e4 e5 2. Nf3!? Nc6 3. Bb5 a6\n", result.apply(TEXT))


class EditTests(unittest.TestCase):
    def test_overlap(self):
        self.assertTrue(Edit(2, 5, "").overlaps(Edit(4, 8, "")))
        self.assertTrue(Edit(4, 8, "").overlaps(Edit(2, 5, "")))
        self.assertTrue(Edit(3, 3, "").overlaps(Edit(3, 6, "")), "duas mudancas no mesmo ponto")
        self.assertFalse(Edit(2, 5, "").overlaps(Edit(5, 8, "")), "vizinhas nao colidem")
        self.assertFalse(Edit(5, 8, "").overlaps(Edit(2, 5, "")))
        self.assertFalse(Edit(5, 5, "").overlaps(Edit(2, 5, "")), "insercao no fim do outro trecho")


if __name__ == "__main__":
    unittest.main()
