"""Fase 96: a fila de um livro grande tem so os suspeitos, e nao perde decisao."""

from __future__ import annotations

import unittest

import _isolation  # noqa: F401

from pgn_live_editor.core.recognition_record import (
    DOUBTFUL_MOVE,
    RecognitionRecord,
    ReviewAction,
    build_recognition_records,
)
from pgn_live_editor.core.suspects import book_records, is_partial, is_suspect, reconcile_partial
from pgn_live_editor.services.parse_worker import ParsePipeline
from pgn_live_editor.ui.controllers.review import ReviewController

BOOK = (
    '[Event "A"]\n\n{ PDF livro.pdf - página 3 } 1. e4 Qz7 2. d4 Bx99 1-0\n\n'
    '=== Dois ===\n\n[Event "B"]\n\n{ PDF livro.pdf - página 4 } 1. d4 Qz7 2. c4 Qz7 0-1\n'
)


def partial(text: str) -> list[RecognitionRecord]:
    analysis = ParsePipeline()
    analysis.analyze_all(text)
    done = analysis.analyze(text)
    return book_records([(s.raw_offset, done.digests[s.index].suspects) for s in done.segments], "h")


def decide(records: list[RecognitionRecord], raw_text: str, nth: int, action=ReviewAction.REJECTED) -> None:
    index = [i for i, record in enumerate(records) if record.raw_text == raw_text][nth]
    records[index] = records[index].decide(action, at=1.0)


def decided(records: list[RecognitionRecord]) -> list[tuple[str, int, str]]:
    return [(r.raw_text, r.source.start, r.action.value) for r in records if r.is_human_decision]


class SuspectsTests(unittest.TestCase):
    def test_game_by_game_gives_the_suspects_of_the_whole_book(self):
        pipeline = ParsePipeline()
        pipeline.analyze_all(BOOK)
        whole = [record for record in ReviewController._full_records(pipeline.analyze(BOOK)) if is_suspect(record)]

        found = partial(BOOK)

        self.assertEqual(8, len(found), "dois recusados, quatro que esperam por eles e as marcas de pagina")
        self.assertEqual(
            [(r.source_id, r.raw_text, r.source.start, r.source.end, r.action) for r in whole],
            [(r.source_id, r.raw_text, r.source.start, r.source.end, r.action) for r in found],
        )

    def test_a_game_pushed_down_keeps_its_suspects_in_place(self):
        pipeline = ParsePipeline()
        pipeline.analyze_all(BOOK)
        text = "1. e4 e5 " + BOOK

        done = pipeline.analyze(text)
        done = pipeline.analyze(text, len(text))

        last = done.segments[-1]
        for record in book_records([(last.raw_offset, done.digests[last.index].suspects)], "h"):
            self.assertEqual(record.raw_text, text[record.source.start : record.source.end])

    def test_the_analysis_is_complete_only_with_every_game_read(self):
        pipeline = ParsePipeline()
        self.assertFalse(pipeline.analyze(BOOK).is_complete)
        pipeline.analyze_all(BOOK)
        self.assertTrue(pipeline.analyze(BOOK).is_complete)

    def test_the_move_read_without_certainty_is_a_suspect_with_the_same_identity(self):
        """O livro grande e o pequeno dao ao lance deduzido o mesmo registro (Fase 99)."""
        # O `Bc4` da partida C e lido com certeza; so o da D e deduzido pelos lances seguintes.
        text = (
            BOOK
            + '\n[Event "C"]\n\n1. e4 e5 2. Bc4 Nf6 1-0\n'
            + '\n[Event "D"]\n\n1. e4 e5 2. Nf3 Nc6 3. Bc4 a6 4. Bxc6 dxc6 1-0\n'
        )
        pipeline = ParsePipeline()
        pipeline.analyze_all(text)
        whole = [record for record in ReviewController._full_records(pipeline.analyze(text)) if is_suspect(record)]

        found = partial(text)

        doubts = [(r.raw_text, r.proposal, r.action) for r in found if r.interpretation == DOUBTFUL_MOVE]
        self.assertEqual([("Bc4", "Bb5", ReviewAction.PENDING)], doubts)
        self.assertEqual(
            [(r.source_id, r.interpretation, r.source.start, r.proposal) for r in whole],
            [(r.source_id, r.interpretation, r.source.start, r.proposal) for r in found],
        )
        self.assertTrue(is_partial(found))

    def test_the_move_read_without_certainty_in_a_variation_is_a_suspect_too(self):
        text = "1. e4 e5 2. Nf3 Nc6 3. d4 (3. Bc4 a6 4. Bxc6 dxc6) 3... exd4 1-0\n"

        found = [(r.raw_text, r.proposal) for r in partial(text) if r.interpretation == DOUBTFUL_MOVE]

        self.assertEqual([("Bc4", "Bb5")], found)

    def test_the_mark_glued_to_a_doubtful_move_stays_in_a_game_that_is_not_the_first(self):
        text = '[Event "A"]\n\n1.e4 e5 1-0\n\n[Event "B"]\n\n1.e4 e5 2.Nf3 Nc6 3.Bc4! a6 4.Bxc6 dxc6 1-0\n'

        found = [(r.raw_text, r.proposal) for r in partial(text) if r.interpretation == DOUBTFUL_MOVE]

        self.assertEqual([("Bc4!", "Bb5!")], found)

    def test_only_the_list_without_automatic_tokens_is_partial(self):
        self.assertTrue(is_partial(partial(BOOK)))
        self.assertFalse(is_partial(build_recognition_records(BOOK)))
        self.assertTrue(is_partial([build_recognition_records("1. e4")[1].decide(ReviewAction.REJECTED)]))


class CarriedDecisionTests(unittest.TestCase):
    """Do inventario completo ao parcial, do parcial ao parcial e de volta."""

    def moved_by(self, old: list[RecognitionRecord], text: str, fresh: list[RecognitionRecord]) -> list:
        records, orphans = reconcile_partial(fresh, old, text)
        self.assertEqual([], orphans)
        starts = [record.source.start for record in records]
        self.assertEqual((sorted(starts), len(set(starts))), (starts, len(starts)))
        return decided(records)

    def test_the_book_that_grows_keeps_the_decision_on_the_same_token(self):
        old = build_recognition_records(BOOK)
        decide(old, "Qz7", 1)
        text = "1. e4 Qz7 " + BOOK  # um token igual entra antes

        self.assertEqual([("Qz7", BOOK.index("Qz7 2. c4") + 10, "rejected")], self.moved_by(old, text, partial(text)))

    def test_the_book_that_shrinks_keeps_it_too(self):
        old = partial(BOOK)
        decide(old, "Qz7", 2)
        text = BOOK.replace("Bx99", "d5")

        self.assertEqual(
            [("Qz7", text.rindex("Qz7"), "rejected")], self.moved_by(old, text, build_recognition_records(text))
        )

    def test_a_decision_on_a_recognized_token_moves_with_its_neighbour(self):
        for fresh_of in (partial, build_recognition_records):
            for edited in (BOOK.replace("Bx99", "Bx9 9 9"), BOOK.replace("1. d4", "1. Nf3 Nf6 2. d4")):
                with self.subTest(fresh_of.__name__, text=edited):
                    old = build_recognition_records(BOOK)
                    decide(old, "c4", 0, ReviewAction.COMMENTED)

                    found = self.moved_by(old, edited, fresh_of(edited))

                    self.assertEqual([("c4", edited.index("c4"), "commented")], found)

    def test_an_edit_between_the_neighbour_before_and_the_token_uses_the_one_after(self):
        old = build_recognition_records(BOOK)
        decide(old, "d4", 1)
        text = BOOK.replace("página 4 } 1. d4", "página 4 } texto novo 1. d4")

        self.assertEqual([("d4", text.rindex("d4"), "rejected")], self.moved_by(old, text, partial(text)))

    def test_the_decision_of_a_token_that_left_the_text_is_handed_back(self):
        old = build_recognition_records(BOOK)
        decide(old, "c4", 0)
        decide(old, "Bx99", 0)
        text = BOOK.replace("c4", "a3").replace("Bx99", "d5")

        records, orphans = reconcile_partial(partial(text), old, text)

        self.assertEqual([], decided(records))
        self.assertEqual({"c4", "Bx99"}, {record.raw_text for record in orphans})


if __name__ == "__main__":
    unittest.main()
