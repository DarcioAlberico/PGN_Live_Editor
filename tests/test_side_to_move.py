"""Vocabulario de "quem joga" compartilhado pelo OCR de diagramas e pela importacao (R-506).

O achado que motivou o modulo e o O-01: `□` e o sinal Informator de lance unico (`$7` na
`nag_table`), e o OCR o lia como "brancas jogam" em qualquer legenda -- `Black to move □`
saia brancas. Aqui o simbolo so decide na pergunta de exercicio que ocupa a linha inteira.
"""

import _isolation  # noqa: F401
import chess
import pytest

from pgn_live_editor.core.book_import import convert_book_text
from pgn_live_editor.core.nag_table import NAG_TABLE
from pgn_live_editor.core.side_to_move import SideDeclaration, decide, exercise_prompt, fold, stated_side


def _side(declaration: SideDeclaration | None) -> tuple[chess.Color, str] | None:
    return None if declaration is None else (declaration.color, declaration.source)


# ------------------------------------------------------------------ frases por idioma


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Brancas jogam", chess.WHITE),
        ("31: Jogada das pretas **", chess.BLACK),
        ("É a vez das brancas", chess.WHITE),
        ("As negras jogam e ganham", chess.BLACK),
        ("White to move", chess.WHITE),
        ("Black to play and win", chess.BLACK),
        ("Weiß am Zug", chess.WHITE),
        ("Am Zug: Schwarz", chess.BLACK),
        ("Juegan las blancas", chess.WHITE),
        ("Juegan negras", chess.BLACK),
        ("Trait aux blancs", chess.WHITE),
        ("Les noirs jouent", chess.BLACK),
    ],
)
def test_each_language_states_the_side_in_words(text, expected):
    assert _side(stated_side(text)) == (expected, "text")


@pytest.mark.parametrize(
    "text",
    [
        "White won the game after a long endgame",
        "Se as brancas jogarem 32 f2xg2, elas perdem",
        "If White plays 20.Nd3 the position collapses",
        "11: Brancas jogam 12: Pretas jogam",
    ],
)
def test_hypotheses_and_contradictions_state_nothing(text):
    assert stated_side(text) is None


def test_prose_counts_only_when_the_statement_opens_the_line():
    assert _side(stated_side("White to play - Do you like having pieces", opening_only=True)) == (chess.WHITE, "text")
    assert stated_side("it was possible for White to play 20.Nd3", opening_only=True) is None


def test_the_evidence_is_the_phrase_that_decided():
    assert stated_side("12: Pretas jogam ***").evidence == "pretas jogam"


def test_fold_drops_accents_case_spacing_and_dashes():
    assert fold("Weiß  am   ZUG") == "weiss am zug"
    assert fold("Morphy – De Riviere") == "morphy - de riviere"


# --------------------------------------------------------- simbolo so no formato ancorado


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("□ 1.?", chess.WHITE),
        ("■ 1...?", chess.BLACK),
        ("  □1.?  ", chess.WHITE),
        ("◻ 1.?", chess.WHITE),
        ("◼ 1...?", chess.BLACK),
    ],
)
def test_the_exercise_prompt_decides_by_its_square(line, expected):
    assert _side(exercise_prompt(line)) == (expected, "symbol")


@pytest.mark.parametrize("line", ["23...Rxe5□", "Black to move □", "◻ 12", "■ 13", "□ only move", "□ 1.? Nf3", "□"])
def test_a_square_outside_the_exercise_prompt_decides_nothing(line):
    assert exercise_prompt(line) is None


def test_black_to_move_beside_the_only_move_sign_is_black():
    """O aceite do O-01: a frase decide, o `□` e anotacao."""
    assert _side(stated_side("Black to move □")) == (chess.BLACK, "text")
    assert stated_side("23...Rxe5□") is None


def _nag_glyphs() -> list[str]:
    return sorted({glyph for nag in NAG_TABLE for glyph in (nag.glyph, *nag.aliases)})


@pytest.mark.parametrize("glyph", _nag_glyphs())
def test_no_annotation_glyph_decides_the_side_outside_the_exercise_prompt(glyph):
    for line in (glyph, f"23...Rxe5{glyph}", f"{glyph} 12", f"12 {glyph}", f"{glyph} 1.? Nf3"):
        assert exercise_prompt(line) is None, line
        assert stated_side(line) is None, line
    assert _side(stated_side(f"Black to move {glyph}")) == (chess.BLACK, "text")


def test_only_move_is_the_one_annotation_glyph_that_can_open_an_exercise_prompt():
    assert {glyph for glyph in _nag_glyphs() if exercise_prompt(f"{glyph} 1.?") is not None} == {"□"}


# ------------------------------------------------------------------------- precedencia


def _text(color: chess.Color) -> SideDeclaration:
    return SideDeclaration(
        color=color, evidence="black to move" if color == chess.BLACK else "white to move", source="text"
    )


def _symbol(color: chess.Color) -> SideDeclaration:
    return SideDeclaration(color=color, evidence="□ 1.?" if color == chess.WHITE else "■ 1...?", source="symbol")


def test_explicit_text_beats_the_symbol():
    assert _side(decide([_symbol(chess.WHITE), _text(chess.BLACK)])) == (chess.BLACK, "text")


def test_the_symbol_decides_when_no_phrase_does():
    assert _side(decide([_symbol(chess.BLACK)])) == (chess.BLACK, "symbol")


def test_contradictory_phrases_are_not_settled_by_a_symbol():
    assert decide([_text(chess.WHITE), _text(chess.BLACK), _symbol(chess.WHITE)]) is None


def test_nothing_declared_decides_nothing():
    assert decide([]) is None


# --------------------------------------------------------------- importacao de livro


@pytest.mark.parametrize(("prompt", "side"), [("□ 1.?", "brancas jogam"), ("■ 1...?", "pretas jogam")])
def test_the_imported_exercise_states_the_side_of_its_prompt(prompt, side):
    report = convert_book_text("\n".join(["3", "Chapter 1", prompt, "1.Bh6!"]))

    assert report.stats["exercises"] == 1
    assert f"Exercício 3 — Chapter 1 — {side}" in report.text


def test_a_move_with_the_only_move_sign_is_not_an_exercise():
    report = convert_book_text("23...Rxe5□ 24.Rf1")

    assert report.stats["exercises"] == 0
    assert "jogam" not in report.text
