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
from pgn_live_editor.core.side_to_move import (
    SideDeclaration,
    asked_side,
    decide,
    exercise_prompt,
    fold,
    stated_side,
)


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


def test_fold_straightens_the_typographic_apostrophe():
    assert fold("White’s best move") == "white's best move"


# ------------------------------------------------- a pergunta impressa ao lado do diagrama


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("How should White continue?", chess.WHITE),
        ("How should Black best continue?", chess.BLACK),
        ("How can Black best use the open file?", chess.BLACK),
        ("Can White save the pawn on h4?", chess.WHITE),
        ("Why can’t Black take the knight?", chess.BLACK),
        ("Does Black have anything better here?", chess.BLACK),
        ("What is White’s best move?", chess.WHITE),
        ("What is Black's strongest continuation?", chess.BLACK),
        ("Which is the best plan for Black?", chess.BLACK),
        ("Como as brancas devem seguir daqui?", chess.WHITE),
        ("Como podem as pretas salvar o bispo?", chess.BLACK),
        ("Qual é o melhor lance das negras?", chess.BLACK),
        ("¿Cómo pueden las blancas ganar el peón?", chess.WHITE),
    ],
)
def test_a_question_that_names_who_plays_decides_the_side(text, expected):
    assert _side(asked_side(text)) == (expected, "question")


@pytest.mark.parametrize(
    "text",
    [
        "What did Black miss here?",
        "What did he overlook?",
        "This is a blunder - can you find the refutation?",
        "Why is this move a mistake?",
        "Which move is best, 12.Qe2 or 12.Bc2?",
        "Does this endgame hold?",
        "Does Black have a defence, and how should White punish it?",
        "As pretas podem ser salvas?",
        "O que você deve jogar e com qual resultado?",
    ],
)
def test_a_question_that_does_not_name_who_plays_decides_nothing(text):
    assert asked_side(text) is None


def test_the_statement_before_the_question_is_not_part_of_it():
    """A oração que decide é a interrogativa, e só ela."""
    text = "Black pushes forward on the queenside. How should White meet the plan?"

    found = asked_side(text)

    assert (found.color, found.evidence) == (chess.WHITE, "how should white meet the plan?")


def test_prose_about_a_variation_is_not_a_question():
    """`?` em livro de xadrez e sinal de lance ruim, e nao sinal de pergunta."""
    assert asked_side("Of course White should avoid 16.dxe5? Bxe5 17.Bxe5 and Black is fine.") is None
    assert asked_side("16.Nd5 is White's best move.") is None
    assert asked_side("As brancas podem ganhar com 23.Rd8?") is None


def test_only_the_interrogative_word_order_decides():
    """Em ingles o que marca a pergunta e a inversao: `should White`, e nao `White should`."""
    assert asked_side("What happens if White can hold the d-file?") is None
    assert _side(asked_side("What happens if it is bad -- can White hold the d-file?")) == (chess.WHITE, "question")


def test_a_hypothesis_decides_nothing():
    assert asked_side("Não está claro quando podem as pretas avançar no centro?") is None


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


def test_the_question_is_the_weakest_of_the_three_sources():
    asked = SideDeclaration(color=chess.BLACK, evidence="how should black continue?", source="question")

    assert _side(decide([asked, _text(chess.WHITE)])) == (chess.WHITE, "text")
    assert _side(decide([asked, _symbol(chess.WHITE)])) == (chess.WHITE, "symbol")
    assert _side(decide([asked])) == (chess.BLACK, "question")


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
